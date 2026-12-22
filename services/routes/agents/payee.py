"""The bank-detail change hold over HTTP (SEC-06; docs/specs/SEC-06.md, services/controls/payee_check.py).

GET  /api/agents/payee/documents/{document_id}             is it held, the numbers to call, the calls so far
POST /api/agents/payee/documents/{document_id}/call-backs  record a call-back               (accountant, local admin)
GET  /api/agents/payee/hold                                the company's switch
PUT  /api/agents/payee/hold                                switch the hold off or on, with a reason    (local admin)
GET  /api/agents/payee/report                              the call-back rate

An accountant sees and records only for documents they own or are assigned. The caller is the signed-in person; the
number is chosen by its id, and a body that carries a number as text is refused. Every refusal has a code and the
request ID.
"""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import Body, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from main import _lock_workspace_document, connect, require_workspace_user, tenant_scope
from security.refusals import refuse, request_id
from services.controls import payee_check
from services.controls.payee_check import PayeeRefusal

ROLES = payee_check.RECORD_ROLES
MAX_DAYS = 366
JsonBody = Annotated[dict | None, Body()]  # read as a plain object, then validated after the role check


class CallBackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    numberId: uuid.UUID
    calledAt: AwareDatetime
    answeredBy: str | None = Field(default=None, max_length=200)
    result: Literal["confirmed", "not_confirmed", "no_answer"]
    expectedContentRevision: int = Field(ge=1)
    accountLast4: str = Field(pattern=r"^[0-9]{4}$")


class HoldInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    reason: str = Field(min_length=1, max_length=2000)


def _caller(request: Request, roles) -> dict:
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED",
                     "The bank account hold is open to the company's own users only.", why="no_company_for_this_user")
    if user["role"] not in roles:
        raise refuse(request, 403, "AGENT_POLICY_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def _read(request: Request, model: type[BaseModel], data):
    try:
        return model.model_validate(data if data is not None else {})
    except ValidationError as exc:
        fields = ",".join(".".join(str(part) for part in error["loc"]) for error in exc.errors()) or "body"
        raise refuse(request, 422, "PAYEE_INVALID", "The request is not valid.", why=f"invalid_body:{fields}") from None


def _run(request: Request, work):
    try:
        with connect() as db:
            return work(db)
    except PayeeRefusal as exc:
        raise refuse(request, exc.status, exc.code, exc.message, why=exc.why) from None


def _not_found(request: Request):
    return refuse(request, 404, "PAYEE_DOCUMENT_NOT_FOUND", "Document not found.", why="no_document_for_this_person")


def get_document_hold(document_id: str, request: Request):
    user = _caller(request, ROLES)
    if not payee_check.is_uuid(document_id):
        raise _not_found(request)
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        document = db.execute("""SELECT id,status,content_revision FROM documents
            WHERE id=%s AND tenant_id=%s AND excluded_at IS NULL AND (%s OR owner_id=%s OR assigned_to=%s)""",
                              (document_id, user["tenant_id"], user["role"] == "local_admin", user["id"],
                               user["id"])).fetchone()
        if not document:
            raise _not_found(request)
        return payee_check.document_state(db, user["tenant_id"], document)


def record_document_call_back(document_id: str, request: Request, data: JsonBody = None):
    user = _caller(request, ROLES)
    if not payee_check.is_uuid(document_id):
        raise _not_found(request)
    body = _read(request, CallBackInput, data)

    def work(db):
        try:
            document = _lock_workspace_document(db, document_id, user)
        except HTTPException as exc:
            if exc.status_code == 404:
                raise _not_found(request) from None
            raise PayeeRefusal(exc.status_code, "PAYEE_NOT_HELD", "This document cannot take a call-back now.",
                               why="document_refused") from None
        return payee_check.record_call_back(
            db, user, document, number_id=body.numberId, called_at=body.calledAt, answered_by=body.answeredBy,
            result=body.result, content_revision=body.expectedContentRevision, account_last4=body.accountLast4,
            request=request_id(request))
    return _run(request, work)


def get_hold(request: Request):
    user = _caller(request, ROLES)
    return _run(request, lambda db: payee_check.hold_state(db, user["tenant_id"]))


def put_hold(request: Request, data: JsonBody = None):
    user = _caller(request, payee_check.SWITCH_ROLES)
    body = _read(request, HoldInput, data)
    return _run(request, lambda db: payee_check.set_hold(db, user, body.enabled, body.reason, request_id(request)))


def get_report(request: Request, days: int = 90):
    user = _caller(request, ROLES)
    if not 1 <= days <= MAX_DAYS:
        raise refuse(request, 422, "PAYEE_INVALID", f"days is from 1 to {MAX_DAYS}.", why="days")
    return _run(request, lambda db: payee_check.report(db, user["tenant_id"], days))


def register(router, handlers):
    router.add_api_route("/api/agents/payee/documents/{document_id}", get_document_hold, methods=["GET"])
    router.add_api_route("/api/agents/payee/documents/{document_id}/call-backs", record_document_call_back,
                         methods=["POST"], status_code=201)
    router.add_api_route("/api/agents/payee/hold", get_hold, methods=["GET"])
    router.add_api_route("/api/agents/payee/hold", put_hold, methods=["PUT"])
    router.add_api_route("/api/agents/payee/report", get_report, methods=["GET"])
