"""SPK-05 prototype: one user, several companies, by changing the sign-in dependency only.

Throwaway code. Nothing here is imported by the application. ``install(main)`` is called by the spike
harness on a throwaway local database, after ``main`` is imported; it never edits a production file.

What it adds, on the spike database only:

- ``spk05_firm_assignments(user_id, tenant_id, role)``: which companies a firm user may work in, and the
  role they hold in each (FIRM-01's "firm members" and "the firm's clients", folded into one table).
- ``spk05_active_company(session_id, tenant_id)``: the one active company of a signed-in session. It is
  keyed by the web session, so a refresh keeps it and a new sign-in starts without one.
- ``POST /api/spk05/active-company`` and ``GET /api/spk05/companies``: switch and list, through the normal
  middleware (origin and ``X-Requested-With`` checks apply).

What it wraps: ``main.session_user``, the one function every route reaches to learn who is signed in.
``require_workspace_user`` looks ``session_user`` up in ``main``'s globals at call time, so replacing
``main.session_user`` covers every route that calls ``require_workspace_user`` (directly or through
``erp_user`` and the per-module ``_user`` helpers) and the support-session middleware. A few modules
call ``session_user`` directly through their own ``from main import *`` copy; ``install`` replaces those
copies too and returns their names, so the report can say how many there are. In production the same
change is one edit to the body of ``session_user`` in ``main.py``; no copy needs to change.
"""
from __future__ import annotations

import sys
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

SPIKE_DDL = """
CREATE TABLE IF NOT EXISTS spk05_firm_assignments (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('local_admin', 'accountant')),
    PRIMARY KEY (user_id, tenant_id)
);
CREATE TABLE IF NOT EXISTS spk05_active_company (
    session_id UUID PRIMARY KEY REFERENCES web_sessions(session_id) ON DELETE CASCADE,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    chosen_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

REFUSAL_NO_COMPANY = "ACTIVE_COMPANY_REQUIRED"
REFUSAL_NOT_ASSIGNED = "COMPANY_NOT_ASSIGNED"


def create_tables(db) -> None:
    db.execute(SPIKE_DDL)


def _session_id(main, request: Request):
    """The web session of the request. session_user has already validated the token."""
    claims = main.decode_access_token(request.cookies.get(main.ACCESS, ""))
    return claims["jti"]


def _refuse(code: str, message: str):
    raise HTTPException(403, {"code": code, "message": message})


def make_session_user(main, original):
    """Return a session_user that sets the company from the session's active company."""

    def session_user(db, request):
        user = original(db, request)
        if user["role"] == "super_admin":
            return user  # support sessions stay as they are (SEC-03's concern, not firm mode's)
        assignments = db.execute(
            "SELECT tenant_id, role FROM spk05_firm_assignments WHERE user_id=%s", (user["id"],)).fetchall()
        if not assignments:
            return user  # a single-company user is unchanged
        active = db.execute(
            """SELECT a.tenant_id, f.role, t.tenant_code, t.name AS tenant_name, t.status AS tenant_status
                 FROM spk05_active_company a
                 JOIN spk05_firm_assignments f ON f.user_id=%s AND f.tenant_id=a.tenant_id
                 JOIN tenants t ON t.id=a.tenant_id
                WHERE a.session_id=%s""",
            (user["id"], _session_id(main, request))).fetchone()
        if not active:
            # Fail closed. Leaving tenant_id as it is, or setting it to None, would be unsafe: 27 queries
            # read "tenant_id IS NULL OR tenant_id = ..." and would return every company's rows.
            _refuse(REFUSAL_NO_COMPANY, "Choose one of your companies first.")
        if active["tenant_status"] != "active":
            _refuse(REFUSAL_NOT_ASSIGNED, "That company is not active.")
        scoped = dict(user)
        scoped.update(tenant_id=active["tenant_id"], role=active["role"], tenant_code=active["tenant_code"],
                      tenant_name=active["tenant_name"], tenant_status=active["tenant_status"],
                      home_tenant_id=user["tenant_id"],
                      firm_companies=[str(row["tenant_id"]) for row in assignments])
        return scoped

    session_user.__spk05_wrapped__ = original
    return session_user


class ActiveCompanyInput(BaseModel):
    tenantId: str


def make_router(main) -> APIRouter:
    router = APIRouter()

    def _signed_in(db, request):
        # The original lookup: a firm user without an active company must still be able to choose one.
        return main.session_user.__spk05_wrapped__(db, request)

    @router.get("/api/spk05/companies")
    def companies(request: Request):
        with main.connect() as db:
            user = _signed_in(db, request)
            rows = db.execute("""SELECT t.id, t.tenant_code, t.name, f.role FROM spk05_firm_assignments f
                JOIN tenants t ON t.id=f.tenant_id WHERE f.user_id=%s ORDER BY t.name""", (user["id"],)).fetchall()
        return [{"tenantId": str(r["id"]), "tenantCode": r["tenant_code"], "name": r["name"], "role": r["role"]}
                for r in rows]

    @router.post("/api/spk05/active-company")
    def choose(data: ActiveCompanyInput, request: Request):
        try:
            tenant_id = uuid.UUID(data.tenantId)
        except ValueError:
            _refuse(REFUSAL_NOT_ASSIGNED, "You are not assigned to that company.")
        with main.connect() as db:
            user = _signed_in(db, request)
            allowed = db.execute("""SELECT 1 FROM spk05_firm_assignments f JOIN tenants t ON t.id=f.tenant_id
                WHERE f.user_id=%s AND f.tenant_id=%s AND t.status='active'""", (user["id"], tenant_id)).fetchone()
            if not allowed:
                _refuse(REFUSAL_NOT_ASSIGNED, "You are not assigned to that company.")
            db.execute("""INSERT INTO spk05_active_company(session_id, tenant_id) VALUES (%s,%s)
                ON CONFLICT (session_id) DO UPDATE SET tenant_id=EXCLUDED.tenant_id, chosen_at=now()""",
                       (_session_id(main, request), tenant_id))
        return {"tenantId": str(tenant_id)}

    return router


def install(main) -> list[str]:
    """Wrap session_user everywhere it is bound; add the spike routes. Returns the rebound module names."""
    original = main.session_user
    if getattr(original, "__spk05_wrapped__", None):
        raise RuntimeError("SPK-05 wrapper is already installed")
    wrapped = make_session_user(main, original)
    rebound = []
    for name, module in list(sys.modules.items()):
        if module is not None and getattr(module, "session_user", None) is original:
            module.session_user = wrapped
            rebound.append(name)
    main.app.include_router(make_router(main))
    return sorted(rebound)
