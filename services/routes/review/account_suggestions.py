"""Suggested expense account on the review page, behind AI_ASSIST (default off). Logic: services/review/account_suggestions.

GET  /api/documents/{document_id}/account-suggestions        read only: the account this supplier's posted bills used
POST /api/documents/{document_id}/account-suggestions/apply  a person applies one of the suggested accounts

Accountants (their own or assigned documents) and local admins of the document's company. With AI_ASSIST off both
answer 403 AI_ASSIST_OFF and nothing else runs; the review page then shows nothing.

Applying is the same edit as choosing the supplier's default expense account on its contact page
(vendors.default_expense_account_id): a scanned bill posts to that account (posting.plan_for_scanned), so this bill
and the supplier's other unposted bills post there. No posting rule changes and nothing is posted here. The edit is
recorded twice on the audit log, in the same transaction: as the usual contact edit, and as
ai.account_suggestion_applied with the account, confidence and reasons (no document text).
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from main import connect, require_workspace_user
from services.assistant.config import enabled
from services.review import account_suggestions as logic
from services.review.readiness import _required_row, _value, fields_by_key

OFF = {'code': 'AI_ASSIST_OFF', 'message': 'AI suggestions are turned off on this server.'}
APPLIED_ACTION = 'ai.account_suggestion_applied'
ROLES = {'accountant', 'local_admin'}


class ApplyInput(BaseModel):
    accountId: str = Field(min_length=1, max_length=64)


def _user(request: Request):
    if not enabled():
        raise HTTPException(403, OFF)
    return require_workspace_user(request, ROLES)


def _document(db, user, document_id):
    try:
        document_id = str(uuid.UUID(str(document_id)))
    except ValueError:
        raise HTTPException(404, 'Document not found.') from None
    scope = ' AND (d.owner_id=%s OR d.assigned_to=%s)' if user['role'] == 'accountant' else ''
    params = [user['id'], user['id']] if scope else []
    document = db.execute('SELECT d.* FROM documents d WHERE d.id=%s AND d.tenant_id=%s' + scope,
                          [document_id, user['tenant_id'], *params]).fetchone()
    if not document:
        raise HTTPException(404, 'Document not found.')
    return document


def _supplier_value(db, document):
    fields = db.execute("""SELECT fp.* FROM field_predictions fp JOIN raw_extractions re
            ON re.id=fp.extraction_id AND re.is_current=true WHERE fp.document_id=%s""", (document['id'],)).fetchall()
    row = _required_row(document, fields_by_key(fields), 'supplier')
    found = _value(row) if row is not None else None
    return None if found is None else str(found)


def get_account_suggestions(document_id: str, request: Request):
    user = _user(request)
    with connect() as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        document = _document(db, user, document_id)
        return logic.suggestions(db, user['tenant_id'], document, _supplier_value(db, document))


def apply_account_suggestion(document_id: str, data: ApplyInput, request: Request):
    from services.routes.erp.common import audit
    from services.routes.erp.posting import ledger_account
    user = _user(request)
    with connect() as db:
        document = _document(db, user, document_id)
        before = logic.suggestions(db, user['tenant_id'], document, _supplier_value(db, document))
        offered = [entry for entry in [before['suggestion'], *before['alternatives']] if entry]
        chosen = next((entry for entry in offered if entry['accountId'] == data.accountId), None)
        if chosen is None:
            raise HTTPException(409, 'That account is no longer suggested for this bill. Refresh the page.')
        vendor = db.execute('SELECT id,vendor_name,default_expense_account_id FROM vendors WHERE id=%s AND tenant_id=%s FOR UPDATE',
                            (before['supplier']['id'], user['tenant_id'])).fetchone()
        account = ledger_account(db, user['tenant_id'], chosen['accountId'], expected='expense', label='supplier default')
        if vendor['default_expense_account_id'] == account['id']:
            return {**before, 'applied': False}  # already the default: nothing to change or record
        previous = before['currentAccount']
        db.execute('UPDATE vendors SET default_expense_account_id=%s, updated_at=now() WHERE id=%s AND tenant_id=%s',
                   (account['id'], vendor['id'], user['tenant_id']))
        audit(db, user, 'contact.supplier_updated', 'vendors',
              {'id': str(vendor['id']), 'name': vendor['vendor_name'], 'defaultExpenseAccount': account['code'],
               'via': 'account_suggestion'})
        audit(db, user, APPLIED_ACTION, str(document['id']),
              {'supplierId': str(vendor['id']), 'accountId': str(account['id']), 'accountCode': account['code'],
               'accountName': account['name'], 'previousAccountCode': previous['code'] if previous else None,
               'previousSource': previous['source'] if previous else None, 'confidence': chosen['confidence'],
               'reasons': chosen['reasons'], 'usedOn': chosen['usedOn'], 'outOf': before['outOf'],
               'contentRevision': document['content_revision']})
        after = logic.suggestions(db, user['tenant_id'], document, _supplier_value(db, document))
    return {**after, 'applied': True}


def register(router):
    router.add_api_route('/api/documents/{document_id}/account-suggestions', get_account_suggestions, methods=['GET'])
    router.add_api_route('/api/documents/{document_id}/account-suggestions/apply', apply_account_suggestion,
                         methods=['POST'])
