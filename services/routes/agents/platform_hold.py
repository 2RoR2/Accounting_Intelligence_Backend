"""The platform hold (plan 15.5 rule 4, 9.2 RBAC-03; docs/specs/RBAC-03.md).

GET  /api/agents/policy/platform/lanes                  configured mode counts and platform holds    (Super Admin)
GET  /api/agents/policy/platform/holds                  the holds, newest first, in force or lifted   (Super Admin)
POST /api/agents/policy/platform/holds                  place a hold on one company or on all, reason (Super Admin)
POST /api/agents/policy/platform/holds/lift            lift one hold by its id, with a reason        (Super Admin)

A hold stops automatic actions for the held companies at once, with no deploy: ``policy_store.stops`` counts a hold
in force as the company's stop switch, so from the next tick every playbook skips the company and ``policy.decide``
answers tier 3 (``stop:company``). It can only lower a tier. It is a layer: placing and lifting write
``platform_holds`` and ``audit_logs`` and nothing else, so the company's settings, lanes and own pauses are never
touched and lifting gives back exactly what the company had chosen. A Super Admin lifts only a platform hold; the
company's own stop switch and pauses stay with its users (the company routes in ``policy.py`` refuse a Super Admin).

Placing and lifting are written to each held company's ``audit_logs`` as ``agent_policy.paused`` / ``.resumed`` with
the key ``*``, the rows SEC-05's "stop switch used" rule reads (services/alerts/rules.py). A hold on every company
writes one row for each active company. Every refusal has a reason code and the request ID.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from typing import Annotated, Literal

import psycopg
from fastapi import Body, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from main import connect, require_workspace_user
from security.refusals import refuse, request_id
from services.agents import lanes as lane_registry
from services.agents import policy
from services.agents.policy_store import HOLD_LOCK, PolicyRefusal

PLATFORM_ROLE = "super_admin"
PLACED, RESUMED = "agent_policy.paused", "agent_policy.resumed"  # SEC-05's stop-switch rows
REASON_MAX = 2000
LIST_LIMIT = 200
JsonBody = Annotated[dict | None, Body()]  # read as a plain object, then validated after the role check


class HoldInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["company", "all"]
    tenantId: uuid.UUID | None = None
    reason: str = Field(min_length=1, max_length=REASON_MAX)


class LiftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    holdId: uuid.UUID
    reason: str = Field(min_length=1, max_length=REASON_MAX)


# ------------------------------------------------------------------------------------------------ the store

def _require(user: Mapping) -> None:
    if user.get("role") != PLATFORM_ROLE:
        raise PolicyRefusal(403, "AGENT_POLICY_ROLE", "Only the platform admin places or lifts a platform hold.",
                            why=f"role:{user.get('role')}")


def _reason(reason) -> str:
    text = reason.strip() if isinstance(reason, str) else ""
    if not text:
        raise PolicyRefusal(422, "AGENT_POLICY_REASON_REQUIRED", "Give a reason.", why="reason_missing")
    if len(text) > REASON_MAX:
        raise PolicyRefusal(422, "AGENT_POLICY_INVALID", f"A reason is at most {REASON_MAX} characters.",
                            why="reason_too_long")
    return text


def _lock(db) -> None:
    """One writer at a time, so two Super Admins cannot place the same hold twice or lift one twice. An agent's run
    holds this lock shared (``policy_store.share_stops``, first in ``policy_store.LOCK_ORDER``), so a hold waits for the
    runs in progress and every later run sees it (AG-38)."""
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (HOLD_LOCK,))


def _held_companies(db, tenant_id) -> list:
    """The companies a hold covers, for their audit rows: one company, or every active company."""
    if tenant_id is not None:
        return [tenant_id]
    return [row["id"] for row in db.execute("SELECT id FROM tenants WHERE status = 'active' ORDER BY id")]


def _audit(db, user: Mapping, companies, action: str, hold: Mapping, reason: str, request: str | None) -> int:
    details = json.dumps({"key": policy.COMPANY_STOP, "platformHold": str(hold["id"]),
                          "scope": "company" if hold["tenant_id"] else "all", "reason": reason,
                          "request_id": request or "-"}, sort_keys=True)
    for company in companies:
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                      VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                   (company, user["id"], user.get("name") or "Platform admin", PLATFORM_ROLE, action,
                    f"platform_holds:{hold['id']}", details))
    return len(companies)


def _in_force(db, tenant_id):
    return db.execute("""SELECT h.* FROM platform_holds h
        WHERE h.event = 'placed' AND h.tenant_id IS NOT DISTINCT FROM %s
          AND NOT EXISTS (SELECT 1 FROM platform_holds l WHERE l.event = 'lifted' AND l.hold_id = h.id)
        ORDER BY h.created_at LIMIT 1""", (tenant_id,)).fetchone()


def _hold_json(row: Mapping) -> dict:
    def text(value):
        return None if value is None else str(value)

    def when(value):
        return None if value is None else value.isoformat()

    return {"id": str(row["id"]), "scope": "company" if row["tenant_id"] else "all",
            "tenantId": text(row["tenant_id"]), "companyName": row.get("company_name"), "reason": row["reason"],
            "placedBy": text(row["actor_id"]), "placedAt": when(row["created_at"]),
            "inForce": row.get("lifted_id") is None, "liftedBy": text(row.get("lifted_by")),
            "liftedAt": when(row.get("lifted_at")), "liftReason": row.get("lift_reason")}


def place(db, user: Mapping, scope: str, tenant_id, reason, request: str | None = None) -> dict:
    """Place a hold on one company (``scope='company'`` with its id) or on every company (``scope='all'``)."""
    _require(user)
    reason = _reason(reason)
    if scope not in ("company", "all"):
        raise PolicyRefusal(422, "AGENT_POLICY_INVALID", "The scope is company or all.", why="scope")
    if scope == "company" and tenant_id is None:
        raise PolicyRefusal(422, "AGENT_POLICY_INVALID", "Name the company to hold.", why="tenant_missing")
    if scope == "all" and tenant_id is not None:
        raise PolicyRefusal(422, "AGENT_POLICY_INVALID", "A hold on every company names no company.",
                            why="tenant_with_all")
    _lock(db)
    if tenant_id is not None and not db.execute("SELECT 1 FROM tenants WHERE id = %s", (tenant_id,)).fetchone():
        raise PolicyRefusal(404, "PLATFORM_HOLD_COMPANY_UNKNOWN", "No company has that id.", why="tenant_unknown")
    if _in_force(db, tenant_id):
        raise PolicyRefusal(409, "PLATFORM_HOLD_IN_FORCE", "A hold on that scope is already in force.",
                            why="hold_in_force")
    row = db.execute("""INSERT INTO platform_holds(event, tenant_id, reason, actor_id)
                        VALUES ('placed', %s, %s, %s) RETURNING *""", (tenant_id, reason, user["id"])).fetchone()
    written = _audit(db, user, _held_companies(db, tenant_id), PLACED, row, reason, request)
    return {**_hold_json(row), "auditRows": written}


def lift(db, user: Mapping, hold_id, reason, request: str | None = None) -> dict:
    """Lift one platform hold. Only a platform hold: the company's own stop switch and pauses are not touched."""
    _require(user)
    reason = _reason(reason)
    try:
        hold_uuid = uuid.UUID(str(hold_id))
    except ValueError:
        raise PolicyRefusal(404, "PLATFORM_HOLD_UNKNOWN", "No platform hold has that id.", why="hold_id") from None
    _lock(db)
    held = db.execute("SELECT * FROM platform_holds WHERE id = %s AND event = 'placed'", (hold_uuid,)).fetchone()
    if not held:
        raise PolicyRefusal(404, "PLATFORM_HOLD_UNKNOWN", "No platform hold has that id.", why="hold_unknown")
    if db.execute("SELECT 1 FROM platform_holds WHERE event = 'lifted' AND hold_id = %s", (hold_uuid,)).fetchone():
        raise PolicyRefusal(409, "PLATFORM_HOLD_NOT_IN_FORCE", "That hold is already lifted.", why="already_lifted")
    lifted = db.execute("""INSERT INTO platform_holds(event, hold_id, tenant_id, reason, actor_id)
                           VALUES ('lifted', %s, %s, %s, %s) RETURNING *""",
                        (hold_uuid, held["tenant_id"], reason, user["id"])).fetchone()
    written = _audit(db, user, _held_companies(db, held["tenant_id"]), RESUMED, held, reason, request)
    return {**_hold_json({**held, "lifted_id": lifted["id"], "lifted_by": lifted["actor_id"],
                          "lifted_at": lifted["created_at"], "lift_reason": reason}), "auditRows": written}


def holds(db, limit: int = LIST_LIMIT) -> list[dict]:
    rows = db.execute("""SELECT h.*, t.name AS company_name, l.id AS lifted_id, l.actor_id AS lifted_by,
                                l.created_at AS lifted_at, l.reason AS lift_reason,
                                placer.name AS placed_by_name, lifter.name AS lifted_by_name
                         FROM platform_holds h
                         LEFT JOIN tenants t ON t.id = h.tenant_id
                         LEFT JOIN platform_holds l ON l.event = 'lifted' AND l.hold_id = h.id
                         LEFT JOIN users placer ON placer.id = h.actor_id
                         LEFT JOIN users lifter ON lifter.id = l.actor_id
                         WHERE h.event = 'placed'
                         ORDER BY h.created_at DESC, h.id DESC LIMIT %s""", (limit,)).fetchall()
    return [{**_hold_json(row), "placedByName": row["placed_by_name"], "liftedByName": row["lifted_by_name"]}
            for row in rows]


def platform_lanes(db) -> list[dict]:
    """Read configured modes and holds in one snapshot, independent of execution stops."""
    rows = db.execute("""
        WITH active_policy AS (
            SELECT DISTINCT ON (tenant_id) tenant_id, lanes
            FROM autonomy_policies WHERE effective_from <= now()
            ORDER BY tenant_id, version DESC
        ), held AS (
            SELECT DISTINCT h.tenant_id FROM platform_holds h
            WHERE h.event = 'placed' AND NOT EXISTS (
                SELECT 1 FROM platform_holds l WHERE l.event = 'lifted' AND l.hold_id = h.id
            )
        )
        SELECT t.id, t.name, p.lanes,
               (h.tenant_id IS NOT NULL OR EXISTS (SELECT 1 FROM held WHERE tenant_id IS NULL)) AS held
        FROM tenants t
        LEFT JOIN active_policy p ON p.tenant_id = t.id
        LEFT JOIN held h ON h.tenant_id = t.id
        WHERE t.status = 'active' ORDER BY t.name, t.id
    """).fetchall()
    definitions = lane_registry.registry()
    items = []
    for row in rows:
        counts = {"off": 0, "shadow": 0, "live": 0}
        configured = row["lanes"] or {}
        for name in definitions:
            mode = (configured.get(name) or {}).get("mode") or "off"
            counts[mode] += 1
        items.append({"tenantId": str(row["id"]), "companyName": row["name"], "held": row["held"],
                      "lanes": counts})
    return items


# ------------------------------------------------------------------------------------------------ the routes

def _platform_admin(request: Request) -> dict:
    user = require_workspace_user(request)
    if user["role"] != PLATFORM_ROLE:
        raise refuse(request, 403, "AGENT_POLICY_ROLE", "Only the platform admin places or lifts a platform hold.",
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


def list_platform_lanes(request: Request):
    _platform_admin(request)
    try:
        return _run(request, lambda db: {"items": platform_lanes(db)})
    except psycopg.Error:
        raise refuse(request, 503, "AGENT_POLICY_UNAVAILABLE", "Platform lane status is unavailable.",
                     why="platform_lanes_unreadable") from None


def list_platform_holds(request: Request):
    _platform_admin(request)
    return _run(request, lambda db: {"items": holds(db)})


def place_platform_hold(request: Request, data: JsonBody = None):
    user = _platform_admin(request)
    body = _read(request, HoldInput, data)
    rid = request_id(request)
    return _run(request, lambda db: place(db, user, body.scope, body.tenantId, body.reason, rid))


def lift_platform_hold(request: Request, data: JsonBody = None):
    user = _platform_admin(request)
    body = _read(request, LiftInput, data)
    rid = request_id(request)
    return _run(request, lambda db: lift(db, user, body.holdId, body.reason, rid))


def register(router, handlers):
    router.add_api_route("/api/agents/policy/platform/lanes", list_platform_lanes, methods=["GET"])
    router.add_api_route("/api/agents/policy/platform/holds", list_platform_holds, methods=["GET"])
    router.add_api_route("/api/agents/policy/platform/holds", place_platform_hold, methods=["POST"])
    router.add_api_route("/api/agents/policy/platform/holds/lift", lift_platform_hold, methods=["POST"])
