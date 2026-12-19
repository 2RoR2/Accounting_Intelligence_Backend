"""The approvals API for agent proposals (plan 5.12 "Needs you"; AG-04, docs/specs/AG-04.md).

GET  /api/agents/actions                       the company's proposals, newest first (?status=, ?limit=)
GET  /api/agents/actions/{action_id}           one proposal and its events
POST /api/agents/actions/{action_id}/approve   approve and run it on the server, once
POST /api/agents/actions/{action_id}/reject    reject it, with a reason

Reads: a local admin or an accountant. Decisions: the same, narrowed by the action's own roles, never the
proposer. A Super Admin is refused, also inside a support session: ``/api/agents`` is not one of the support-session
prefixes in ``main.py`` (``PROTECTED_FINANCIAL_PREFIXES``), so no session binds a company here (follow-up in the spec). Every query filters by the caller's
company; another company's id answers 404 like a missing one. Every refusal has a reason code and the request ID.
"""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import Query, Request
from pydantic import BaseModel, ConfigDict, Field

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse
from services.agents import runner
from services.agents.registry import default_registry

READ_ROLES = frozenset({"local_admin", "accountant"})
DECIDE_ROLES = frozenset({"local_admin", "accountant"})
STATUS_SQL = """CASE WHEN bool_or(e.event_type='executed') THEN 'executed'
                     WHEN bool_or(e.event_type='failed') THEN 'failed'
                     WHEN bool_or(e.event_type='rejected') THEN 'rejected'
                     WHEN bool_or(e.event_type='approved') THEN 'approved'
                     ELSE 'pending' END"""


class ApproveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=2000)


class RejectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=2000)


def _caller(request: Request, roles) -> dict:
    """The signed-in person, with the company every query is filtered by (SEC-03)."""
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        # The platform's own code for "a Super Admin may not use this route", which the RBAC-01 walk knows.
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED", "Agent proposals are open to the company's own users only.",
                     why="no_company_for_this_user")
    if user["role"] not in roles:
        raise refuse(request, 403, "AGENT_ACTION_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def _time(value):
    return value.isoformat() if value is not None else None


def _actor(row) -> dict:
    return {"id": str(row["actor_id"]) if row["actor_id"] else None, "name": row["actor_name"],
            "role": row["actor_role"], **({"agentKey": row["agent_key"]} if "agent_key" in row else {})}


def _api(row, status: str, person) -> dict:
    action = default_registry().action(row["action"])
    return {
        "id": str(row["id"]), "seq": row["seq"], "action": row["action"],
        "description": action.description if action else None, "undo": action.undo if action else None,
        "effectClass": row["effect_class"], "mode": row["mode"], "tier": row["tier"], "lane": row["lane"],
        "reasons": row["reasons"], "status": status, "proposedBy": _actor(row),
        "subject": {"type": row["subject_type"], "id": row["subject_id"]} if row["subject_type"] else None,
        "arguments": row["arguments"], "proposal": row["proposal"], "evidence": row["evidence"],
        "planHash": row["plan_hash"], "policyVersion": row["policy_version"], "createdAt": _time(row["created_at"]),
        "canDecide": runner.can_decide(person, row, action, status),
    }


def _event(row) -> dict:
    return {"id": str(row["id"]), "seq": row["seq"], "type": row["event_type"], "actor": _actor(row),
            "reason": row["reason"], "detail": row["detail"], "createdAt": _time(row["created_at"])}


def _detail(db, person, action_id) -> dict:
    row, events = runner.load(db, person["tenant_id"], action_id)
    return {**_api(row, runner.status_of(events), person), "events": [_event(e) for e in events]}


def _refused(request: Request, exc: runner.RunnerRefusal):
    return refuse(request, exc.status, exc.code, exc.message, why=exc.why)


def list_agent_actions(request: Request,
                       status: Literal["pending", "approved", "rejected", "executed", "failed"] | None = None,
                       limit: int = Query(50, ge=1, le=200)):
    person = _caller(request, READ_ROLES)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        rows = db.execute(f"""SELECT a.*, s.status FROM agent_actions a
            CROSS JOIN LATERAL (SELECT {STATUS_SQL} AS status FROM agent_action_events e
                                WHERE e.tenant_id=a.tenant_id AND e.action_id=a.id) s
            WHERE a.tenant_id=%s AND (%s::text IS NULL OR s.status=%s::text)
            ORDER BY a.seq DESC LIMIT %s""", (person["tenant_id"], status, status, limit)).fetchall()
    return {"items": [_api(row, row["status"], person) for row in rows]}


def get_agent_action(action_id: UUID, request: Request):
    person = _caller(request, READ_ROLES)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        try:
            return _detail(db, person, action_id)
        except runner.RunnerRefusal as exc:
            raise _refused(request, exc) from None


def _decide(request: Request, action_id: UUID, decision: str, reason: str | None):
    person = _caller(request, DECIDE_ROLES)
    with connect() as db:
        try:
            outcome = runner.decide(db, person, action_id, decision, reason)
        except runner.RunnerRefusal as exc:
            raise _refused(request, exc) from None
        if outcome.status == "failed":
            db.commit()  # keep the approval and the failed event; the action's own writes were rolled back
            raise refuse(request, 422, "AGENT_ACTION_FAILED",
                         "The action failed and changed nothing. Propose it again if it is still needed.",
                         why=f"action_error:{outcome.error_code}")
        body = _detail(db, person, action_id)
    return {"action": body, "status": outcome.status, "result": outcome.result,
            "alreadyExecuted": outcome.already}


def approve_agent_action(action_id: UUID, request: Request, data: ApproveInput | None = None):
    return _decide(request, action_id, "approved", data.reason if data else None)


def reject_agent_action(action_id: UUID, request: Request, data: RejectInput):
    return _decide(request, action_id, "rejected", data.reason)


def register(router, handlers):
    router.add_api_route("/api/agents/actions", list_agent_actions, methods=["GET"])
    router.add_api_route("/api/agents/actions/{action_id}", get_agent_action, methods=["GET"])
    router.add_api_route("/api/agents/actions/{action_id}/approve", approve_agent_action, methods=["POST"])
    router.add_api_route("/api/agents/actions/{action_id}/reject", reject_agent_action, methods=["POST"])
