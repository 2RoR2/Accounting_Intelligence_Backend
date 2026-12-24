"""The email intake settings API (plan 5.15; MAIL-03, docs/MAIL_INTAKE.md).

GET  /api/agents/intake            the company's intake address, mode and waiting mail    (local admin, accountant)
POST /api/agents/intake/code       replace the address's code; the old address stops      (local admin)
POST /api/agents/intake/retry      have messages that failed too often tried once more    (local admin)
PUT  /api/agents/intake/mode       who may send documents by email; more senders need a
                                   fresh code while FRESH_CODE_REQUIRED is on             (local admin)
GET  /api/agents/intake/messages   the latest messages and what became of them            (local admin, accountant)

A Super Admin is refused, with or without a support session, as on the other agent routes. Every query filters by the
caller's company, and every refusal has a reason code and the request ID.
"""
from __future__ import annotations

import os
from typing import Annotated, Literal

from fastapi import Body, Query, Request
from pydantic import BaseModel, ConfigDict, ValidationError

from main import connect, require_workspace_user, tenant_scope
from security import step_up
from security.refusals import refuse
from services.intake import enabled, filing

READ_ROLES = frozenset({"local_admin", "accountant"})
ADMIN_ROLES = frozenset({"local_admin"})
JsonBody = Annotated[dict | None, Body()]  # read as a plain object, then validated after the role check


class ModeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["staff_only", "staff_and_known_suppliers"]


def _caller(request: Request, roles) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED",
                     "The email intake settings are open to the company's own users only.",
                     why="no_company_for_this_user")
    if user["role"] not in roles:
        raise refuse(request, 403, "AGENT_POLICY_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def _view(db, tenant_id) -> dict:
    row = filing.ensure_address(db, tenant_id)
    # Without a mailbox the default address is a made-up one, so none is shown.
    try:
        mailbox = filing.intake_address() if os.getenv("MAIL_INTAKE_ADDRESS", "").strip() else None
    except ValueError:
        mailbox = None
    waiting = db.execute("""SELECT count(*) FILTER (WHERE reason = 'stopped') AS stopped,
        count(*) FILTER (WHERE reason = 'failed') AS failed FROM mail_deferred WHERE tenant_id=%s""",
                         (tenant_id,)).fetchone()
    return {"on": enabled(), "address": filing.company_address(row["intake_code"], mailbox) if mailbox else None,
            "mode": row["mode"], "waiting": {"stopped": waiting["stopped"], "failed": waiting["failed"]}}


def get_intake(request: Request):
    person = _caller(request, READ_ROLES)
    with connect() as db:
        return _view(db, person["tenant_id"])


def replace_intake_code(request: Request):
    person = _caller(request, ADMIN_ROLES)
    with connect() as db:
        filing.replace_code(db, person)
        return _view(db, person["tenant_id"])


def retry_failed_messages(request: Request):
    person = _caller(request, ADMIN_ROLES)
    with connect() as db:
        count = filing.retry_failed(db, person)
        return {**_view(db, person["tenant_id"]), "retrying": count}


def set_intake_mode(request: Request, data: JsonBody = None):
    person = _caller(request, ADMIN_ROLES)
    try:
        body = ModeInput.model_validate(data or {})
    except ValidationError:
        raise refuse(request, 422, "INTAKE_MODE_UNKNOWN", "Choose staff_only or staff_and_known_suppliers.",
                     why="invalid_body:mode") from None
    try:
        with connect() as db:
            filing.act(db, person, "intake.set_mode", {"mode": body.mode},
                       fresh_code=lambda why: step_up.require(db, request, person, why))
            return _view(db, person["tenant_id"])
    except filing.IntakeRefusal as exc:
        raise refuse(request, exc.status, exc.code, exc.message, why=exc.code.lower()) from None


def list_intake_messages(request: Request, limit: int = Query(50, ge=1, le=200)):
    person = _caller(request, READ_ROLES)
    with connect() as db:
        rows = db.execute("""SELECT m.*, COALESCE((SELECT jsonb_agg(jsonb_build_object(
                'filename', a.filename, 'sizeBytes', a.size_bytes, 'outcome', a.outcome, 'reason', a.reason,
                'documentId', a.document_id) ORDER BY a.position)
              FROM inbound_attachments a WHERE a.message_id = m.id AND a.tenant_id = m.tenant_id), '[]') AS files
            FROM inbound_messages m WHERE m.tenant_id=%s ORDER BY m.received_at DESC, m.id LIMIT %s""",
                          (person["tenant_id"], limit)).fetchall()
    return {"items": [{
        "id": str(row["id"]), "receivedAt": row["received_at"].isoformat(), "from": row["from_address"],
        "fromName": row["from_name"], "subject": row["subject"], "sizeBytes": row["size_bytes"],
        "senderChecks": row["sender_checks"], "senderKind": row["sender_kind"], "outcome": row["outcome"],
        "reason": row["reason"], "decision": row["decision"],
        "proposalId": str(row["proposal_id"]) if row["proposal_id"] else None,
        # The text helps a person decide on a held message; it is plain text, never HTML.
        "bodyText": row["body_text"] if row["outcome"] == "held" and row["decision"] is None else None,
        "attachments": row["files"]} for row in rows]}


def register(router, handlers):
    router.add_api_route("/api/agents/intake", get_intake, methods=["GET"])
    router.add_api_route("/api/agents/intake/code", replace_intake_code, methods=["POST"])
    router.add_api_route("/api/agents/intake/retry", retry_failed_messages, methods=["POST"])
    router.add_api_route("/api/agents/intake/mode", set_intake_mode, methods=["PUT"])
    router.add_api_route("/api/agents/intake/messages", list_intake_messages, methods=["GET"])
