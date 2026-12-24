"""The workload report API (plan 7.1; AG-32, docs/specs/AG-32.md). Reads only.

GET /api/agents/workload    the company's figures as they are now, and the daily snapshots (?days=1..366, default 30)

An accountant or a local admin. A Super Admin is refused, with or without a support session, as on the other agent
routes. The figures are worked out on each request, so they read correctly with every agent off; the snapshots are
what the daily job stored and are empty until it has run.
"""
from __future__ import annotations

from fastapi import Query, Request

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse
from services.agents.jobs import workload

ROLES = frozenset({"local_admin", "accountant"})


def _caller(request: Request) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED",
                     "The workload report is open to the company's own users only.", why="no_company_for_this_user")
    if user["role"] not in ROLES:
        raise refuse(request, 403, "AGENT_ACTION_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def get_workload(request: Request, days: int = Query(30, ge=1, le=366)):
    person = _caller(request)
    tenant_id = person["tenant_id"]
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        report = workload.build(db, tenant_id)
        rows = db.execute("""SELECT report_date, computed_at, method_version,
                report->'agentWork' AS "agentWork", report->'overall' AS overall, report->'types' AS types,
                report->'lanes' AS lanes
            FROM agent_workload_reports WHERE tenant_id=%s ORDER BY report_date DESC LIMIT %s""",
                          (tenant_id, days)).fetchall()
    return {**report, "snapshots": [
        {"date": row["report_date"].isoformat(), "computedAt": row["computed_at"].isoformat(),
         "version": row["method_version"],
         **{key: row[key] for key in ("agentWork", "overall", "types", "lanes")}} for row in rows]}


def register(router, handlers):
    router.add_api_route("/api/agents/workload", get_workload, methods=["GET"])
