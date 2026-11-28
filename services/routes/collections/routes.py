"""Collections assistant endpoints. Contract: docs/api/collections.md.

Admin and accountant of a company workspace. The GET endpoints run in a READ ONLY transaction. The one write is
POST /notes, which adds a single audit_logs row. Nothing here sends email or messages, posts or changes a document.
AI_ASSIST only changes the wording of reminder drafts; everything else works the same with it off.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from main import connect, require_workspace_user
from services.assistant import config as assistant_config
from services.collections import notes, positions, reminders, statements
from services.routes.erp.common import money
from services.routes.home.lanes import company_today
from services.routes.reporting import financial

ROLES = {'local_admin', 'accountant'}


def _user(request: Request) -> dict:
    user = require_workspace_user(request, ROLES)
    if not user.get('tenant_id'):
        raise HTTPException(403, 'A company workspace is required.')
    return user


def _read_only(db) -> None:
    db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')


def _customer_id(value: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise HTTPException(422, 'customerId must be a customer id.') from None


def _as_of(db, tenant, value: str | None) -> date:
    return financial._report_date(value, 'asOf') if value else company_today(db, tenant)


def _encode(data):
    return jsonable_encoder(data, custom_encoder={Decimal: money})


def _require_customer(db, tenant, customer_id: str) -> dict:
    row = db.execute('SELECT id,customer_name FROM customers WHERE id=%s AND tenant_id=%s',
                     (customer_id, tenant)).fetchone()
    if not row:
        raise HTTPException(404, 'Customer not found.')
    return row


def get_collections(request: Request, asOf: str | None = None):
    user = _user(request)
    with connect() as db:
        _read_only(db)
        return _encode(positions.overview(db, user['tenant_id'], _as_of(db, user['tenant_id'], asOf)))


def _position(db, user, customer_id: str, as_of: date) -> dict:
    tenant = user['tenant_id']
    row = _require_customer(db, tenant, customer_id)
    found = positions.detail(db, tenant, customer_id, as_of)
    if found is None:  # a customer with nothing open still gets a page, with an empty position
        found = {'customerId': customer_id, 'name': row['customer_name'], 'asOf': as_of, 'invoices': [],
                 'netOverdue': Decimal('0'), 'stage': None, 'notes': []}
    return found


def get_customer(customerId: str, request: Request, asOf: str | None = None):
    user = _user(request)
    customer_id = _customer_id(customerId)
    with connect() as db:
        _read_only(db)
        return _encode(_position(db, user, customer_id, _as_of(db, user['tenant_id'], asOf)))


def get_reminder(customerId: str, request: Request, channel: Literal['email', 'whatsapp'] = 'email',
                 lang: Literal['en', 'ms'] = 'en', asOf: str | None = None):
    user = _user(request)
    customer_id = _customer_id(customerId)
    with connect() as db:
        _read_only(db)
        tenant = user['tenant_id']
        pos = _position(db, user, customer_id, _as_of(db, tenant, asOf))
        company = db.execute('SELECT name FROM tenants WHERE id=%s', (tenant,)).fetchone()['name']
    if not pos.get('stage'):
        raise HTTPException(409, {'code': 'NOTHING_OVERDUE', 'message': 'Nothing is overdue for this customer.'})
    result = reminders.draft(pos, company=company, sender=user.get('name') or company, channel=channel,
                             language=lang, ai_enabled=assistant_config.enabled(), user=user)
    start = min(i['date'] for i in pos['invoices']).replace(day=1)
    result['statement'] = {'from': start, 'to': pos['asOf'],
                           'pdfPath': f"/api/contacts/{customer_id}/statement?from={start}&to={pos['asOf']}&format=pdf"}
    return _encode(result)


class NoteInput(BaseModel):
    type: Literal['promise', 'dispute', 'reminder', 'note', 'resolved']
    amount: str | None = Field(default=None, max_length=20)
    promisedDate: str | None = Field(default=None, max_length=10)
    channel: str | None = Field(default=None, max_length=20)
    stage: str | None = Field(default=None, max_length=20)
    text: str | None = Field(default=None, max_length=2000)


def post_note(customerId: str, data: NoteInput, request: Request):
    user = _user(request)
    customer_id = _customer_id(customerId)
    with connect() as db:
        tenant = user['tenant_id']
        _require_customer(db, tenant, customer_id)
        try:
            details = notes.validate(data.model_dump(), company_today(db, tenant))
        except notes.NoteError as error:
            raise HTTPException(422, str(error)) from None
        return _encode(notes.record(db, user, customer_id, details))


def get_statements(request: Request, period: str | None = None, from_date: str | None = Query(None, alias='from'),
                   to_date: str | None = Query(None, alias='to'), format: Literal['zip', 'xlsx', 'json'] = 'zip'):
    user = _user(request)
    tenant = user['tenant_id']
    with connect() as db:
        _read_only(db)
        try:
            start, end, label = statements.period_dates(db, tenant, period, from_date, to_date)
            reports = statements.build(db, tenant, start, end)
        except statements.PeriodError as error:
            raise HTTPException(422, str(error)) from None
        from services.routes.erp.documents import _company_for_print
        company = _company_for_print(db, tenant)
    if format == 'json':
        return _encode({'fromDate': start, 'toDate': end, 'count': len(reports),
                        'customers': [{'customerId': r['contact']['id'], 'name': r['contact']['name'],
                                       'closingBalance': r['closingBalance'], 'overdue': statements._overdue(r),
                                       'reconciles': r['ageing']['reconciles']} for r in reports]})
    if format == 'xlsx':
        return financial._attachment(f'statements-{label}.xlsx', statements.as_xlsx(reports, company, start, end),
                                     financial.XLSX)
    return financial._attachment(f'statements-{label}.zip', statements.as_zip(reports, company, label),
                                 'application/zip')


def register(router, handlers=None):
    router.add_api_route('/api/collections', get_collections, methods=['GET'], tags=['Collections'])
    # Before the {customerId} routes, so "statements" is not read as a customer id.
    router.add_api_route('/api/collections/statements', get_statements, methods=['GET'], tags=['Collections'])
    router.add_api_route('/api/collections/{customerId}', get_customer, methods=['GET'], tags=['Collections'])
    router.add_api_route('/api/collections/{customerId}/reminder', get_reminder, methods=['GET'], tags=['Collections'])
    router.add_api_route('/api/collections/{customerId}/notes', post_note, methods=['POST'], status_code=201,
                         tags=['Collections'])
