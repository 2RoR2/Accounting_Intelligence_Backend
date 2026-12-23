"""The close board (AG-34, docs/specs/AG-34.md).

GET  /api/agents/close-board                                   one period's board (?period=, default the one to close next)
POST /api/agents/close-board/{period}/steps/{step_key}/sign    a person signs a step
POST /api/agents/close-board/{period}/steps/{step_key}/reopen  a person reopens a done step, with a reason

An accountant or a local admin of the company. The final review is a local admin's. A Super Admin is refused, with or
without a support session, as on the other agent routes. The GET reads only and works with every agent off. Signing a
step never closes the period: that stays with ``POST /api/close/{period}/sign-off``.
"""
from __future__ import annotations

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse
from services.close import board
from services.close.common import list_periods, resolve_period, suggested_period

ROLES = frozenset({"local_admin", "accountant"})


class SignInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expectedRevision: int = Field(ge=0)
    note: str | None = Field(default=None, max_length=board.MAX_TEXT)


class ReopenInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expectedRevision: int = Field(ge=0)
    reason: str = Field(max_length=board.MAX_TEXT)


def _caller(request: Request) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED", "The close board is open to the company's own users only.",
                     why="no_company_for_this_user")
    if user["role"] not in ROLES:
        raise refuse(request, 403, "CLOSE_BOARD_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def _resolve(request: Request, db, tenant_id, code: str):
    try:
        return resolve_period(db, tenant_id, code)
    except HTTPException as exc:
        raise refuse(request, exc.status_code, "CLOSE_PERIOD_NOT_FOUND", str(exc.detail)) from None


def get_close_board(request: Request, period: str | None = None):
    person = _caller(request)
    tenant_id = person["tenant_id"]
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        chosen = (_resolve(request, db, tenant_id, period) if period
                  else suggested_period(db, tenant_id, board.company_today(db, tenant_id)))
        return {**board.view(db, person, chosen), "periods": [item.dto() for item in list_periods(db, tenant_id)]}


def _change(request: Request, period: str, change) -> dict:
    """Run one change and answer with the board after it. A refusal raises inside the transaction, which rolls back."""
    person = _caller(request)
    with connect() as db:
        chosen = _resolve(request, db, person["tenant_id"], period)
        if chosen.id is None:
            raise refuse(request, 409, "CLOSE_NO_PERIOD",
                         f"There is no accounting period for {chosen.label}. Create one in the ledger first.")
        try:
            change(db, person, chosen.id)
        except board.BoardRefusal as exc:
            raise refuse(request, exc.status_code, exc.code, exc.message, why=exc.why) from None
        return board.view(db, person, chosen)


def sign_close_step(period: str, step_key: str, data: SignInput, request: Request):
    return _change(request, period, lambda db, person, period_id: board.sign(
        db, person, period_id, step_key, expected_revision=data.expectedRevision, note=data.note))


def reopen_close_step(period: str, step_key: str, data: ReopenInput, request: Request):
    return _change(request, period, lambda db, person, period_id: board.reopen(
        db, person, period_id, step_key, expected_revision=data.expectedRevision, reason=data.reason))


def register(router, handlers):
    base = "/api/agents/close-board"
    router.add_api_route(base, get_close_board, methods=["GET"])
    router.add_api_route(base + "/{period}/steps/{step_key}/sign", sign_close_step, methods=["POST"])
    router.add_api_route(base + "/{period}/steps/{step_key}/reopen", reopen_close_step, methods=["POST"])
