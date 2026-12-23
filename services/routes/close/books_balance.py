"""GET /api/close/{period}/books-balance: the five books-balance checks (LED-02, docs/specs/LED-02.md). Reads only.

An accountant or a local admin, for their own company. A Super Admin is refused, with or without a support session.
Every refusal has a reason code and the request ID.
"""
from __future__ import annotations

from fastapi import Request

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse
from services.close.books_balance import build_books_balance
from services.close.common import resolve_period

ROLES = {"local_admin", "accountant"}


def _company(request: Request):
    user = require_workspace_user(request)
    if user["role"] not in ROLES:  # the only other signed-in role is the Super Admin
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED", "The books-balance checks are open to the company's own "
                     "accountants and administrator only.", why=f"route_role:{user['role']}")
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "COMPANY_REQUIRED", "A company workspace is required.",
                     why="no_company_for_this_user")
    return tenant


def get_books_balance(period: str, request: Request):
    tenant = _company(request)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return build_books_balance(db, tenant, resolve_period(db, tenant, period))


def register(router, handlers):
    router.add_api_route("/api/close/{period}/books-balance", get_books_balance, methods=["GET"])
