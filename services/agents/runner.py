"""The runner: the one way an action is proposed, decided and executed (plan 5.4, 5.5, 5.10, 5.11).

    propose(db, actor, name, arguments)      -> the agent_actions row (tier from policy.decide)
    decide(db, person, action_id, decision)  -> Outcome; an approval runs the action at once
    execute_as_agent(db, agent, action_id)   -> Outcome; only on a stored tier 1 or tier 2 decision

Hard rules, applied whatever the policy answers:

1. Only an agent or a company person (local admin, accountant) proposes; an agent never proposes a ``config`` action.
2. Only a person decides: never an agent, the system or a Super Admin.
3. The person deciding is not the proposer and holds one of the action's roles (the matching route's role rule).
4. An agent runs an action only on a stored tier 1 or tier 2 decision that names a policy row and a lane, in live
   mode, and only an action it proposed itself.
5. A ``never`` proposal cannot be approved.
6. A shadow row (``mode='shadow'``) is a record of what an agent would have done. No one approves, rejects or runs
   it (AG-11, docs/specs/AG-11.md).

Every decision and every execution runs under an advisory lock per action (``agent_action:<id>``) held until the
transaction ends, so two approvals of one action are taken one after the other. An action runs inside a savepoint
and its ``executed`` event is written in the same transaction as its own writes: both are kept or neither is. If
``executed`` is already there, the stored result is returned and nothing runs again. The unique index
``uq_agent_action_events_executed`` (AG-03) refuses a second ``executed`` row as a last line of defence.

A process that dies mid-run commits nothing, so the same request sent again finds the proposal undecided and runs it
once. An exception raised by the action is caught, its savepoint rolled back and a ``failed`` event written: the
caller commits that and reports the failure. ``failed`` is final; a person proposes again.

Refusals are ``RunnerRefusal`` with a reason code; the routes turn them into the security refusal shape. A refusal
writes nothing: it is raised inside the transaction, which rolls back.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError

from services.agents import ledger, policy
from services.agents.config import AGENT_ROLE
from services.agents.registry import PERSON_ROLES, Action, Registry, default_registry

LOCK_PREFIX = "agent_action:"
DECISIONS = ("approved", "rejected")
STATUSES = ("pending", "approved", "rejected", "executed", "failed")
AGENT_RUNNABLE_TIERS = ("tier1", "tier2")


class RunnerRefusal(Exception):
    """A refused step. Nothing was written. ``why`` goes to the server log only."""

    def __init__(self, status: int, code: str, message: str, *, why: str | None = None):
        super().__init__(f"{code}: {message}")
        self.status, self.code, self.message, self.why = status, code, message, why


@dataclass(frozen=True)
class Outcome:
    action: Mapping
    status: str  # rejected, executed or failed
    event: Mapping | None = None
    result: Any = None
    already: bool = False  # executed earlier: the stored result is returned and nothing ran
    error_code: str | None = None


# ------------------------------------------------------------------------------------------------ reading

def status_of(events) -> str:
    """The status of an action, derived from its events (never stored)."""
    types = {event["event_type"] for event in events}
    for status in ("executed", "failed", "rejected", "approved"):
        if status in types:
            return status
    return "pending"


def _lock(db, action_id) -> None:
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK_PREFIX + str(action_id),))


def load(db, tenant_id, action_id) -> tuple[dict, list[dict]]:
    """One proposal of one company and its events. Another company's id is not found, as a missing one is."""
    if tenant_id is None:
        raise RunnerRefusal(403, "AGENT_ACTION_COMPANY_REQUIRED", "A company workspace is required.",
                            why="no_tenant")
    row = db.execute("SELECT * FROM agent_actions WHERE id=%s AND tenant_id=%s", (action_id, tenant_id)).fetchone()
    if not row:
        raise RunnerRefusal(404, "AGENT_ACTION_NOT_FOUND", "This proposal was not found.", why="no_row_in_company")
    events = db.execute("""SELECT * FROM agent_action_events WHERE tenant_id=%s AND action_id=%s ORDER BY seq""",
                        (tenant_id, action_id)).fetchall()
    return dict(row), [dict(event) for event in events]


# ------------------------------------------------------------------------------------------------ propose

def propose(db, actor: Mapping, name: str, arguments: Mapping | None = None, *, registry: Registry | None = None,
            facts: Mapping | None = None, evidence=None, mode: str = "live", run_id=None) -> dict:
    """Validate and store one proposal. The tier comes from ``policy.decide``; today that is always tier 3."""
    registry = registry or default_registry()
    action = registry.action(name)
    if action is None:
        raise RunnerRefusal(409, "AGENT_ACTION_UNKNOWN", "This action is not available.", why=f"unregistered:{name}")
    role = actor.get("role")
    if role == AGENT_ROLE:
        if action.effect_class == "config":
            raise RunnerRefusal(403, "AGENT_ACTION_NEVER_AN_AGENT", "An agent cannot propose this action.",
                                why="config_by_agent")
    elif role not in PERSON_ROLES:
        raise RunnerRefusal(403, "AGENT_ACTION_PROPOSER", "Only an agent or a company user proposes an action.",
                            why=f"proposer_role:{role}")
    try:
        args = action.args.model_validate(dict(arguments or {}))
    except ValidationError as exc:
        raise RunnerRefusal(422, "AGENT_ACTION_ARGUMENTS", "The action's arguments are not valid.",
                            why=f"invalid_arguments:{exc.error_count()}") from None
    stored = ledger.canonical(args.model_dump(mode="json"))
    if ledger.mask_arguments(stored) != stored:
        raise RunnerRefusal(422, "AGENT_ACTION_ARGUMENTS", "The action's arguments are not valid.",
                            why="argument_would_be_masked")
    proposal, plan_hash = action.plan(db, actor, args) if action.plan else (None, None)
    decision = policy.decide(action, dict(facts or {}), None)
    subject = ((action.subject_type, str(action.subject(args)))
               if action.subject is not None and action.subject_type is not None else None)
    return ledger.append_action(
        db, actor, action=action.name, effect_class=action.effect_class, tier=decision.tier, mode=mode,
        subject=subject, arguments=stored, proposal=proposal, evidence=evidence, lane=decision.lane,
        lane_owner_id=decision.lane_owner_id, reasons=decision.reasons, policy=decision.policy, run_id=run_id,
        plan_hash=plan_hash)


# ------------------------------------------------------------------------------------------------ decide

def can_decide(person: Mapping, row: Mapping, action: Action | None, status: str) -> bool:
    """Whether this person may approve this proposal now (for the list's ``canDecide``)."""
    return (person.get("role") in PERSON_ROLES and action is not None and person["role"] in action.roles
            and str(person.get("id")) != str(row.get("actor_id")) and status in ("pending", "approved")
            and row.get("tier") != "never" and row.get("mode") == "live")


def _check_person(person: Mapping, row: Mapping, action: Action | None, decision: str) -> None:
    if action is None:
        # The action was removed from the registry. Its roles are unknown: only a local admin may reject it.
        if decision == "rejected" and person["role"] == "local_admin":
            return
        raise RunnerRefusal(409, "AGENT_ACTION_UNKNOWN", "This action is no longer available.",
                            why=f"unregistered:{row['action']}")
    if person["role"] not in action.roles:
        raise RunnerRefusal(403, "AGENT_ACTION_ROLE", "Your role cannot decide this action.",
                            why=f"role:{person['role']} not in {sorted(action.roles)}")
    if str(person["id"]) == str(row["actor_id"]):
        raise RunnerRefusal(403, "AGENT_ACTION_OWN_PROPOSAL", "You cannot decide your own proposal.",
                            why="approver_is_proposer")


def decide(db, person: Mapping, action_id, decision: str, reason: str | None = None, *,
           registry: Registry | None = None) -> Outcome:
    """Approve or reject. An approval runs the action in the same transaction; see the module docstring."""
    if decision not in DECISIONS:
        raise ValueError(f"Unknown decision: {decision}")
    if person.get("role") not in PERSON_ROLES or not person.get("id"):
        raise RunnerRefusal(403, "AGENT_ACTION_DECIDER", "Only a company user can decide an action.",
                            why=f"decider_role:{person.get('role')}")
    registry = registry or default_registry()
    with db.transaction():
        _lock(db, action_id)
        row, events = load(db, person.get("tenant_id"), action_id)
        if row["mode"] != "live":  # checked under the action's lock, before any event is written
            raise RunnerRefusal(409, "AGENT_ACTION_SHADOW",
                                "This is a shadow record of what an agent would do. It cannot be approved or rejected.",
                                why=f"mode:{row['mode']}")
        action = registry.action(row["action"])
        _check_person(person, row, action, decision)
        status = status_of(events)
        if status == "executed" and decision == "approved":
            approval = next((e for e in events if e["event_type"] == "approved"), None)
            if approval and str(approval["actor_id"]) == str(person["id"]):  # the approver's own retry
                done = next(e for e in events if e["event_type"] == "executed")
                return Outcome(row, "executed", done, (done["detail"] or {}).get("result"), already=True)
        if status == "failed":
            raise RunnerRefusal(409, "AGENT_ACTION_NOT_APPROVABLE", "This action failed. Propose it again.",
                                why="already_failed")
        retry = status == "approved" and decision == "approved"
        if status != "pending" and not retry:
            raise RunnerRefusal(409, "AGENT_ACTION_ALREADY_DECIDED", "This proposal has already been decided.",
                                why=f"status:{status}")
        if decision == "approved" and row["tier"] == "never":
            raise RunnerRefusal(409, "AGENT_ACTION_NOT_APPROVABLE", "This action can never be approved.",
                                why="tier_never")
        if not retry:
            event = ledger.append_event(db, person, action_id=row["id"], event_type=decision,
                                        reason=(reason or None) and str(reason)[:2000])
            if decision == "rejected":
                return Outcome(row, "rejected", event)
        if action is None:  # unreachable: _check_person lets an unregistered action through only to be rejected
            raise RunnerRefusal(409, "AGENT_ACTION_UNKNOWN", "This action is no longer available.",
                                why=f"unregistered:{row['action']}")
        return _execute(db, person, row, action)


# ------------------------------------------------------------------------------------------------ execute

def _error_detail(exc: Exception) -> tuple[str, dict]:
    if isinstance(exc, HTTPException):
        message = exc.detail if isinstance(exc.detail, str) else None
        return f"HTTP_{exc.status_code}", {"status": exc.status_code, "message": (message or "")[:500]}
    return type(exc).__name__[:100], {}


def _execute(db, actor: Mapping, row: Mapping, action: Action) -> Outcome:
    """Run one approved or agent-decided action, under the action's lock, in the caller's transaction."""
    try:
        args = action.args.model_validate(row["arguments"])
    except ValidationError:
        raise RunnerRefusal(409, "AGENT_ACTION_UNKNOWN", "This action has changed since it was proposed.",
                            why="stored_arguments_invalid") from None
    if action.plan is not None:
        _, plan_hash = action.plan(db, actor, args)
        if plan_hash != row["plan_hash"]:
            raise RunnerRefusal(409, "AGENT_ACTION_PLAN_CHANGED",
                                "What this action would do has changed since it was proposed. Review it again.",
                                why="plan_hash_differs")
    try:
        with db.transaction():
            result = action.run(db, actor, args)
            stored = None if result is None else ledger.mask_arguments(ledger.canonical(result))
    except Exception as exc:  # noqa: BLE001 -- any failure of the action becomes a "failed" event; a crash (BaseException) is not caught
        code, detail = _error_detail(exc)
        event = ledger.append_event(db, actor, action_id=row["id"], event_type="failed", reason=code,
                                    detail={"error": code, **detail})
        return Outcome(row, "failed", event, error_code=code)
    event = ledger.append_event(db, actor, action_id=row["id"], event_type="executed", detail={"result": stored})
    return Outcome(row, "executed", event, stored)


def execute_as_agent(db, agent: Mapping, action_id, *, registry: Registry | None = None) -> Outcome:
    """An agent runs its own proposal, only on a stored tier 1 or tier 2 decision (hard rule 4)."""
    if agent.get("role") != AGENT_ROLE or not agent.get("id"):
        raise RunnerRefusal(403, "AGENT_ACTION_NOT_AN_AGENT", "Only an agent runs an action on a policy decision.",
                            why=f"role:{agent.get('role')}")
    registry = registry or default_registry()
    with db.transaction():
        _lock(db, action_id)
        row, events = load(db, agent.get("tenant_id"), action_id)
        status = status_of(events)
        if status == "executed":
            done = next(e for e in events if e["event_type"] == "executed")
            return Outcome(row, "executed", done, (done["detail"] or {}).get("result"), already=True)
        if str(row["actor_id"]) != str(agent["id"]):
            raise RunnerRefusal(403, "AGENT_ACTION_NO_POLICY", "An agent runs only its own proposals.",
                                why="not_the_proposer")
        if (status != "pending" or row["tier"] not in AGENT_RUNNABLE_TIERS or row["policy_id"] is None
                or not row["lane"] or row["mode"] != "live" or row["effect_class"] == "config"):
            raise RunnerRefusal(403, "AGENT_ACTION_NO_POLICY", "This action needs a person's approval.",
                                why=f"status:{status} tier:{row['tier']} lane:{row['lane']} mode:{row['mode']}")
        action = registry.action(row["action"])
        if action is None:
            raise RunnerRefusal(409, "AGENT_ACTION_UNKNOWN", "This action is no longer available.",
                                why=f"unregistered:{row['action']}")
        return _execute(db, agent, row, action)
