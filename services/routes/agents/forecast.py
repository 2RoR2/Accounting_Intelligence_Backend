"""The thirteen-week cash projection (plan N11; FC-01, docs/specs/FC-01.md).

GET /api/agents/forecast    two weekly lines, the first low week, item rows, basis and an explanation
    ?minimumCash=5000.00    optional; without it there is no low-week warning
    ?wording=ai             ask for AI wording of the explanation (default: template, with no model call)

Read only: one repeatable-read, read-only snapshot, nothing stored. No agent is involved, so an agent stop or hold
does not change it. For the company's local admin and accountant. A Super Admin is refused, with or without a support
session, as on the other ``/api/agents`` routes. Every refusal has a reason code and the request ID.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Query, Request
from fastapi.encoders import jsonable_encoder

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse
from services.forecast import engine
from services.routes.erp.common import money

READ_ROLES = frozenset({"local_admin", "accountant"})
MinimumCash = Annotated[Decimal | None, Query(alias="minimumCash", ge=0, max_digits=14, decimal_places=2,
                                              allow_inf_nan=False)]


def _caller(request: Request) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if user["role"] == "super_admin" or tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED", "The forecast is open to the company's own users only.",
                     why="no_company_for_this_user")
    if user["role"] not in READ_ROLES:
        raise refuse(request, 403, "FORECAST_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def get_forecast(request: Request, minimum_cash: MinimumCash = None, wording: Literal["template", "ai"] = "template"):
    person = _caller(request)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        report = engine.build_forecast(db, person, minimum_cash)
    # The snapshot is closed before any model call, so a slow provider never holds a database connection.
    report["explanation"] = engine.explain(report, person, use_ai=wording == "ai")
    report["generatedAt"] = engine.generated_at()
    return jsonable_encoder(report, custom_encoder={Decimal: money})


def register(router, handlers):
    router.add_api_route("/api/agents/forecast", get_forecast, methods=["GET"])
