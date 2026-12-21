"""The daily batch API (plan 5.10; AG-17, docs/specs/AG-17.md).

GET  /api/agents/batches                                  the company's batches, newest first (?status=, ?limit=)
POST /api/agents/batches/prepare                          prepare every finished day's batch not made yet
GET  /api/agents/batches/{batch_id}                       one batch in its three parts
POST /api/agents/batches/{batch_id}/items/{action_id}     mark one item fine or flagged (a flag needs a reason)
POST /api/agents/batches/{batch_id}/close                 close the batch once every selected item is marked

An accountant or a local admin, for every route. A Super Admin is refused, with or without a support session, as on
the other agent routes. The role is checked before the body is read. The draw is made by the Controls agent, not by
the caller: preparing only starts it. Every query filters by the caller's company; another company's batch answers
404 like a missing one. Every refusal has a reason code and the request ID.
"""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import Query, Request
from pydantic import BaseModel, ConfigDict, Field

from main import connect, require_workspace_user, tenant_scope
from security.refusals import refuse
from services.agents import batches
from services.agents.policy_store import PolicyUnavailable

ROLES = batches.REVIEW_ROLES


class MarkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["fine", "flagged"]
    reason: str | None = Field(default=None, max_length=batches.REASON_MAX)


def _caller(request: Request) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED", "The daily batch is open to the company's own users only.",
                     why="no_company_for_this_user")
    if user["role"] not in ROLES:
        raise refuse(request, 403, "AGENT_ACTION_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def _refused(request: Request, exc: Exception):
    if isinstance(exc, batches.BatchRefusal):
        return refuse(request, exc.status, exc.code, exc.message, why=exc.why)
    return refuse(request, 503, "AGENT_POLICY_UNAVAILABLE",
                  "The autonomy policy cannot be read, so nothing runs automatically.", why="policy_unavailable")


def list_review_batches(request: Request, status: Literal["open", "closed"] | None = None,
                        limit: int = Query(60, ge=1, le=200)):
    person = _caller(request)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        try:
            return batches.list_batches(db, person["tenant_id"], status, limit)
        except PolicyUnavailable as exc:
            raise _refused(request, exc) from None


def prepare_review_batches(request: Request):
    person = _caller(request)
    with connect() as db:
        try:
            made = batches.prepare(db, person["tenant_id"])
        except PolicyUnavailable as exc:
            raise _refused(request, exc) from None
        return {"prepared": [batches.summary(row) for row in made]}


def get_review_batch(batch_id: UUID, request: Request):
    person = _caller(request)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        try:
            return batches.view(db, person["tenant_id"], batch_id)
        except (batches.BatchRefusal, PolicyUnavailable) as exc:
            raise _refused(request, exc) from None


def mark_review_item(batch_id: UUID, action_id: UUID, request: Request, data: MarkInput):
    person = _caller(request)
    with connect() as db:
        try:
            return batches.mark(db, person, person["tenant_id"], batch_id, action_id, data.decision, data.reason)
        except (batches.BatchRefusal, PolicyUnavailable) as exc:
            raise _refused(request, exc) from None


def close_review_batch(batch_id: UUID, request: Request):
    person = _caller(request)
    with connect() as db:
        try:
            return batches.close(db, person, person["tenant_id"], batch_id)
        except (batches.BatchRefusal, PolicyUnavailable) as exc:
            raise _refused(request, exc) from None


def register(router, handlers):
    router.add_api_route("/api/agents/batches", list_review_batches, methods=["GET"])
    router.add_api_route("/api/agents/batches/prepare", prepare_review_batches, methods=["POST"])
    router.add_api_route("/api/agents/batches/{batch_id}", get_review_batch, methods=["GET"])
    router.add_api_route("/api/agents/batches/{batch_id}/items/{action_id}", mark_review_item, methods=["POST"])
    router.add_api_route("/api/agents/batches/{batch_id}/close", close_review_batch, methods=["POST"])
