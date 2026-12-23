"""The autonomy settings API (plan 4.7, 5.5, 5.11; AG-05, docs/specs/AG-05.md).

GET  /api/agents/policy                              settings, lanes, stops, ceilings, batch state  (local admin, accountant)
GET  /api/agents/policy/versions                     the company's saved versions                   (local admin, accountant)
PUT  /api/agents/policy/settings                     the company's figures                          (local admin)
PUT  /api/agents/policy/lanes/{lane}                 off, shadow, or live with confirmed figures    (local admin)
PUT  /api/agents/policy/two-people                   validation_rules.approval_limit_amount         (local admin)
POST /api/agents/policy/stop                         the company's stop switch, with a reason       (local admin, accountant)
POST /api/agents/policy/stop/lift                    lift it, with a reason                         (local admin)
POST /api/agents/policy/lanes/{lane}/pause           pause one lane, with a reason                  (local admin, accountant)
POST /api/agents/policy/lanes/{lane}/resume          lift that pause, with a reason                 (local admin)
POST /api/agents/policy/agents/{agent_key}/pause     pause one agent, with a reason                 (local admin, accountant)
POST /api/agents/policy/agents/{agent_key}/resume    lift that pause, with a reason                 (local admin)
GET  /api/agents/policy/platform                     the platform ceilings, in force and pending    (Super Admin)
PUT  /api/agents/policy/platform                     save new platform ceilings                     (Super Admin)

The company routes refuse a Super Admin, also inside a support session (as AG-04's: no support session binds a
company under ``/api/agents``). The role check answers before the body is read, so a body is validated inside the
handler. Every query filters by the caller's company. Every refusal has a reason code and the request ID.

Switching a lane live, raising a limit, and raising or clearing the two-person amount need an authenticator code from
the last five minutes when ``FRESH_CODE_REQUIRED`` is on (RBAC-05, ``security/step_up.py``). Stopping never does.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import Body, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from main import connect, require_workspace_user, tenant_scope
from security import step_up
from security.refusals import refuse
from services.agents import policy_store
from services.agents.policy_store import PolicyRefusal, PolicyUnavailable

READ_ROLES = frozenset({"local_admin", "accountant"})
ADMIN_ROLES = policy_store.ADMIN_ROLES
STOP_ROLES = policy_store.SET_STOP_ROLES
JsonBody = Annotated[dict | None, Body()]  # read as a plain object, then validated after the role check


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: dict[str, Any]
    expectedPolicyId: str | None = None
    note: str | None = Field(default=None, max_length=2000)


class LaneInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["off", "shadow", "live"]
    confirm: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=2000)


class TwoPeopleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: str | int | None
    note: str | None = Field(default=None, max_length=2000)


class ReasonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=2000)


def _caller(request: Request, roles) -> dict:
    """The signed-in person, with the company every query is filtered by (SEC-03)."""
    user = require_workspace_user(request)
    tenant = tenant_scope(user)
    if tenant is None:
        raise refuse(request, 403, "SUPER_ADMIN_NOT_ALLOWED",
                     "The autonomy settings are open to the company's own users only.", why="no_company_for_this_user")
    if user["role"] not in roles:
        raise refuse(request, 403, "AGENT_POLICY_ROLE", "Your role cannot do this.", why=f"route_role:{user['role']}")
    return {**user, "tenant_id": tenant}


def _platform_admin(request: Request) -> dict:
    user = require_workspace_user(request)
    if user["role"] != "super_admin":
        raise refuse(request, 403, "AGENT_POLICY_ROLE", "Only the platform admin edits the platform ceilings.",
                     why=f"route_role:{user['role']}")
    return user


def _read(request: Request, model: type[BaseModel], data):
    try:
        return model.model_validate(data if data is not None else {})
    except ValidationError as exc:
        fields = ",".join(".".join(str(part) for part in error["loc"]) for error in exc.errors()) or "body"
        raise refuse(request, 422, "AGENT_POLICY_INVALID", "The request is not valid.",
                     why=f"invalid_body:{fields}") from None


def _run(request: Request, work):
    """Run ``work(db)`` in one transaction; a refusal rolls it back and answers with its code and the request ID."""
    try:
        with connect() as db:
            return work(db)
    except PolicyRefusal as exc:
        raise refuse(request, exc.status, exc.code, exc.message, why=exc.why) from None
    except PolicyUnavailable:
        raise refuse(request, 503, "AGENT_POLICY_UNAVAILABLE",
                     "The autonomy policy cannot be read, so nothing runs automatically.",
                     why="policy_unavailable") from None


def _fresh_code(request: Request, person: dict, db):
    return lambda why: step_up.require(db, request, person, why)


def get_policy(request: Request):
    person = _caller(request, READ_ROLES)
    return _run(request, lambda db: policy_store.view(db, person["tenant_id"]))


def list_policy_versions(request: Request):
    person = _caller(request, READ_ROLES)
    return _run(request, lambda db: {"items": policy_store.company_versions(db, person["tenant_id"])})


def save_policy_settings(request: Request, data: JsonBody = None):
    person = _caller(request, ADMIN_ROLES)
    body = _read(request, SettingsInput, data)
    return _run(request, lambda db: policy_store.save_settings(db, person, person["tenant_id"], body.settings,
                                                               body.note,
                                                               expected_policy_id=body.expectedPolicyId,
                                                               fresh_code=_fresh_code(request, person, db)))


def set_policy_lane(lane: str, request: Request, data: JsonBody = None):
    person = _caller(request, ADMIN_ROLES)
    body = _read(request, LaneInput, data)
    return _run(request, lambda db: policy_store.set_lane(db, person, person["tenant_id"], lane, body.mode,
                                                          body.confirm, body.note,
                                                          fresh_code=_fresh_code(request, person, db)))


def set_policy_two_people(request: Request, data: JsonBody = None):
    person = _caller(request, ADMIN_ROLES)
    body = _read(request, TwoPeopleInput, data)
    return _run(request, lambda db: policy_store.set_two_people(db, person, person["tenant_id"], body.amount,
                                                                body.note,
                                                                fresh_code=_fresh_code(request, person, db)))


def _pause(request: Request, data, kind: str, name: str | None = None):
    person = _caller(request, STOP_ROLES)
    body = _read(request, ReasonInput, data)

    def work(db):
        key = policy_store.stop_key(kind, name)
        result = policy_store.pause(db, person, person["tenant_id"], key, body.reason)
        return {**result, "policy": policy_store.view(db, person["tenant_id"])}

    return _run(request, work)


def _lift(request: Request, data, kind: str, name: str | None = None):
    person = _caller(request, ADMIN_ROLES)
    body = _read(request, ReasonInput, data)

    def work(db):
        key = policy_store.stop_key(kind, name)
        result = policy_store.lift(db, person, person["tenant_id"], key, body.reason)
        return {**result, "policy": policy_store.view(db, person["tenant_id"])}

    return _run(request, work)


def stop_agents(request: Request, data: JsonBody = None):
    return _pause(request, data, "company")


def lift_agent_stop(request: Request, data: JsonBody = None):
    return _lift(request, data, "company")


def pause_policy_lane(lane: str, request: Request, data: JsonBody = None):
    return _pause(request, data, "lane", lane)


def resume_policy_lane(lane: str, request: Request, data: JsonBody = None):
    return _lift(request, data, "lane", lane)


def pause_agent(agent_key: str, request: Request, data: JsonBody = None):
    return _pause(request, data, "agent", agent_key)


def resume_agent(agent_key: str, request: Request, data: JsonBody = None):
    return _lift(request, data, "agent", agent_key)


def get_platform_policy(request: Request):
    _platform_admin(request)
    return _run(request, policy_store.platform_view)


def save_platform_policy(request: Request, data: JsonBody = None):
    user = _platform_admin(request)
    body = _read(request, SettingsInput, data)
    return _run(request, lambda db: policy_store.save_platform(db, user, body.settings, body.note))


def register(router, handlers):
    router.add_api_route("/api/agents/policy", get_policy, methods=["GET"])
    router.add_api_route("/api/agents/policy/versions", list_policy_versions, methods=["GET"])
    router.add_api_route("/api/agents/policy/settings", save_policy_settings, methods=["PUT"])
    router.add_api_route("/api/agents/policy/lanes/{lane}", set_policy_lane, methods=["PUT"])
    router.add_api_route("/api/agents/policy/two-people", set_policy_two_people, methods=["PUT"])
    router.add_api_route("/api/agents/policy/stop", stop_agents, methods=["POST"])
    router.add_api_route("/api/agents/policy/stop/lift", lift_agent_stop, methods=["POST"])
    router.add_api_route("/api/agents/policy/lanes/{lane}/pause", pause_policy_lane, methods=["POST"])
    router.add_api_route("/api/agents/policy/lanes/{lane}/resume", resume_policy_lane, methods=["POST"])
    router.add_api_route("/api/agents/policy/agents/{agent_key}/pause", pause_agent, methods=["POST"])
    router.add_api_route("/api/agents/policy/agents/{agent_key}/resume", resume_agent, methods=["POST"])
    router.add_api_route("/api/agents/policy/platform", get_platform_policy, methods=["GET"])
    router.add_api_route("/api/agents/policy/platform", save_platform_policy, methods=["PUT"])
