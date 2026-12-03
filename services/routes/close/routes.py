"""Month-end close assistant endpoints (services/close). Contract: docs/api/close-assistant.md.

GET  /api/close                    the suggested period's close (same body as below)
GET  /api/close/{period}           checks + score + missing documents + request list + sign-off state
POST /api/close/{period}/sign-off  local admin only; closes the accounting period when every blocking check passes

The GETs work with AI_ASSIST off (the deterministic checklist and bank-based missing documents); AI_ASSIST adds the
recurring-bill and Fraud Shield parts. They run in a READ ONLY transaction. The POST writes two audit rows and the
period status, through the ledger's existing period close.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from main import *
from services.close import service

ROLES = {'local_admin', 'accountant'}


class SignOffInput(BaseModel):
    note: str | None = Field(default=None, max_length=500)


def _user(request: Request, roles=ROLES):
    user = require_workspace_user(request, roles)
    if not user.get('tenant_id'):
        raise HTTPException(403, 'A company workspace is required.')
    return user


def get_close_current(request: Request, asOf: date | None = None):
    user = _user(request)
    with connect() as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        return service.build_close(db, user, None, today=asOf)


def get_close(period: str, request: Request, asOf: date | None = None):
    user = _user(request)
    with connect() as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        return service.build_close(db, user, period, today=asOf)


def sign_off_close(period: str, request: Request, data: SignOffInput | None = None):
    user = _user(request, {'local_admin'})
    with connect() as db:
        return service.sign_off(db, user, period, data.note if data else None)


def register(router, handlers):
    router.add_api_route('/api/close', get_close_current, methods=['GET'])
    router.add_api_route('/api/close/{period}', get_close, methods=['GET'])
    router.add_api_route('/api/close/{period}/sign-off', sign_off_close, methods=['POST'])
