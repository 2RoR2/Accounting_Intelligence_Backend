"""The runner: the one way an action is proposed, decided and executed (plan 5.4, 5.5, 5.10, 5.11).

    propose(db, actor, name, arguments)      -> the agent_actions row (tier from the company's policy)
    decide(db, person, action_id, decision)  -> Outcome; an approval runs the action at once
    execute_as_agent(db, agent, action_id)   -> Outcome; only on a stored tier 1 or tier 2 decision, and no stop

The tier comes from ``policy_store.evaluate`` (AG-38): the company's policy snapshot and the facts its lanes need,
worked out from the database for the stored arguments. With no lane live for the action, that is tier 3. What the
policy reads from the proposal is its stored arguments and, for an agent, its agent key: never a fact, an amount, a
date or a currency the caller supplies.

Hard rules, applied whatever the policy answers:

1. Only an agent or a company person (local admin, accountant) proposes; an agent never proposes a ``config`` action.
2. Only a person decides: never an agent, the system or a Super Admin.
3. The person deciding is not the proposer and holds one of the action's roles (the matching route's role rule).
4. An agent runs an action only on a stored tier 1 or tier 2 decision that names a policy row and a lane, in live
   mode, and only an action it proposed itself. When it runs, no stop is in force (``policy_store.stopped``: the
   company's stop switch or a platform hold, the agent paused, the review batch missing or overdue, the lane no
   longer live): a decision taken before a stop does not run after it. And it still fits the lane's limit and daily
   caps beside what was decided before it (``policy_store.cap_reached``), also when two workers run at once. And its
   supplier or customer is not one the company excluded, in the lists as they are now (``policy_store.contact_excluded``).
   The lane must be for that action. The one exception is a step the lane covers (AG-16): the agent the lane names
   runs it, and only beside the lane's own posting, decided for the same record in the same run and still pending.
5. A ``never`` proposal cannot be approved.
6. A shadow row (``mode='shadow'``) is a record of what an agent would have done. No one approves, rejects or runs
   it (AG-11, docs/specs/AG-11.md).
7. An agent posts to the ledger only from inside its own run of a tier 2 decision (AG-42). ``_execute`` names the
   action it is carrying out (``carrying_out``); the posting code asks ``posting_authority``, which reads that action
   again from the log and answers for one journal, for the action's own subject.

Every decision and every execution runs under an advisory lock per action (``agent_action:<id>``) held until the
transaction ends, so two approvals of one action are taken one after the other. Every lock is taken in the order
``policy_store.LOCK_ORDER`` names, and the record's rows last. An action with a plan has its record
locked first (``SUBJECT_LOCKS``, the row its own run locks first, held until the transaction ends); then its plan is
worked out again and its hash compared with the stored one, so what was approved cannot change before it runs. An
action runs inside a savepoint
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

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError

from services.agents import lanes as lane_registry
from services.agents import ledger, policy_store
from services.agents.config import AGENT_ROLE
from services.agents.registry import PERSON_ROLES, Action, Registry, default_registry
from services.bank.match_lock import CONFIRM_LINES

log = logging.getLogger(__name__)

LOCK_PREFIX = "agent_action:"
SUBJECT_LOCK_PREFIX = "agent_subject:"
DECISIONS = ("approved", "rejected")
STATUSES = ("pending", "approved", "rejected", "executed", "failed")
AGENT_RUNNABLE_TIERS = ("tier1", "tier2")

# The row each subject's own run locks first, by subject type: locked before the plan check, in the same order as
# the route the action calls, so the check and the run see one state. A bank match locks its bank line and the other
# lines its confirmation changes, as ``decide_match`` does.
SUBJECT_LOCKS = {
    "document": "SELECT id FROM documents WHERE id=%s AND tenant_id=%s FOR UPDATE",
    "reconciliation_candidate": CONFIRM_LINES,
    "bank_transaction": "SELECT id FROM bank_transactions WHERE id=%s AND tenant_id=%s FOR UPDATE",
    "inbound_message": "SELECT id FROM inbound_messages WHERE id=%s AND tenant_id=%s FOR UPDATE",
    "journal": "SELECT id FROM journal_headers WHERE id=%s AND tenant_id=%s FOR UPDATE",
}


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

def policy_inputs(actor: Mapping, stored: Mapping) -> dict:
    """What the policy and the facts read for one proposal: its stored arguments and, for an agent, its key. Nothing
    the caller supplies besides the arguments, so no fact, amount, date or currency can be passed in."""
    inputs = dict(stored)
    inputs.pop("agent_key", None)
    if actor.get("role") == AGENT_ROLE and actor.get("agent_key"):
        inputs["agent_key"] = actor["agent_key"]
    return inputs


def propose(db, actor: Mapping, name: str, arguments: Mapping | None = None, *, registry: Registry | None = None,
            evidence=None, mode: str = "live", run_id=None) -> dict:
    """Validate and store one proposal. The tier, lane and reasons come from the company's policy
    (``policy_store.evaluate``); with no lane live for the action that is tier 3, as before AG-38."""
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
    proposal = plan_hash = None
    if action.plan is not None:
        # A plan may lock its record, and an agent's run takes the log's lock before its record: the same order here.
        ledger.lock(db, actor.get("tenant_id"))
        proposal, plan_hash = action.plan(db, actor, args)
    decision = policy_store.evaluate(db, actor.get("tenant_id"), action, policy_inputs(actor, stored),
                                     registry=registry)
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


# ------------------------------------------------------------------------------------------------ posting (AG-42)

POSTING_REFUSED = "Only a company admin can make a document ready (post it)."  # the words the posting code always used


@dataclass(frozen=True)
class Posting:
    """What one ledger action may post: a journal of this source, for this subject, in these words."""
    subject_type: str
    source_type: str
    words: str


# The only actions an agent posts with. ``document.approve_and_post`` and ``journal.reverse`` are not here and never
# will be (plan 4.1); a new ledger action adds itself together with the rule that ties its journal to its subject.
POSTINGS: Mapping[str, Posting] = {
    "document.post_bill": Posting("document", "document", "approved bills"),
    "bank.post_matched_payment": Posting("bank_transaction", "settlement", "confirmed payments"),
    "bank.record_charge": Posting("bank_transaction", "erp_document", "bank charges"),
}


@dataclass(eq=False)
class _Execution:
    """The agent's action being carried out now. It holds names, not rights: every right is read from the log."""
    db: Any = field(repr=False)
    tenant_id: str
    agent_id: str
    action_id: str
    open: bool = True
    document_id: str | None = None  # the money document this run made from its own bank line
    spent: bool = False  # its one journal has been asked for


_execution: ContextVar[_Execution | None] = ContextVar("agent_execution", default=None)


@contextmanager
def carrying_out(db, actor: Mapping, row: Mapping) -> Iterator[None]:
    """Name the action being carried out, for ``posting_authority``. Only ``_execute`` opens it, around the action's
    own code. For a person nothing is opened; and an agent's run that is open stays open under a person's name, so
    an agent's code cannot post by having a person's approval run inside it."""
    if actor.get("role") != AGENT_ROLE:
        yield
        return
    execution = _Execution(db, str(actor.get("tenant_id")), str(actor.get("id")), str(row["id"]))
    token = _execution.set(execution)
    try:
        yield
    finally:
        execution.open = False  # a copy of the context, in a thread or a callback, is dead with the run
        _execution.reset(token)


@dataclass(frozen=True)
class PostingAuthority:
    """The logged decision an agent posts under, and the sentence the history shows."""
    action_id: str
    lane: str
    lane_owner_id: str
    policy_version: int
    note: str

    def details(self) -> dict:
        """For the audit row of the post."""
        return {"agentPosting": {"note": self.note, "actionId": self.action_id, "lane": self.lane,
                                 "laneOwnerId": self.lane_owner_id, "policyVersion": self.policy_version}}


def _same_id(one, other) -> bool:
    try:
        return UUID(str(one)) == UUID(str(other))
    except ValueError:
        return False


def _own_source(db, execution: _Execution, row: Mapping, posting: Posting, source_type, source_id, *,
                journal: bool) -> bool:
    """Whether what is about to be posted is the subject the action was logged for. ``journal``: the journal writer
    asks, so the source must be the journal's own kind, not the bank line it comes from."""
    if row["subject_type"] != posting.subject_type or not row["subject_id"]:
        return False
    allowed = {posting.source_type} if journal else {posting.source_type, posting.subject_type}
    if source_type not in allowed:
        return False
    if source_type == posting.subject_type:  # the posting code names the document or the bank line itself
        return _same_id(source_id, row["subject_id"])
    if source_type == "erp_document":  # made in this run, from the action's own bank line
        return execution.document_id is not None and _same_id(source_id, execution.document_id)
    if source_type == "settlement" and _same_id(source_id, source_id):
        settlement = db.execute("SELECT source_type,source_id FROM settlements WHERE id=%s AND tenant_id=%s",
                                (str(source_id), row["tenant_id"])).fetchone()
        return bool(settlement and settlement["source_type"] == "bank_import"
                    and _same_id(settlement["source_id"], row["subject_id"]))
    return False


def posting_authority(db, user: Mapping, source_type: str, source_id, *, document_id=None,
                      spend: bool = False) -> PostingAuthority | None:
    """Asked by the posting code before it writes, and before it says that something is posted already.

    A person gets None: their own role rule applies, unchanged. An agent gets the logged decision it posts under, or
    today's 403. The decision is read here, from ``agent_actions``: nothing in the arguments, the actor or the caller
    says what the agent may do. It must be the action the runner is carrying out on this connection, still undecided,
    live, tier 2, in a registered lane for that action, with nothing stopped; its lane's owner must still be the lane's
    owner and an active local admin, and that row stays locked until the transaction ends.

    ``source_type`` and ``source_id`` are the journal's, or the subject itself (``document``, ``bank_transaction``).
    ``document_id`` ties the money document this run made from the action's bank line to the run. ``spend`` is the journal
    writer's: one run asks for one journal, once."""
    execution = _execution.get()
    is_agent = user.get("role") == AGENT_ROLE
    if not is_agent and execution is None:
        return None

    def refuse(why: str):
        log.warning("AGENT_POSTING_REFUSED tenant=%s actor=%s action=%s why=%s", user.get("tenant_id"), user.get("id"),
                    execution.action_id if execution else None, why)
        return HTTPException(403, POSTING_REFUSED)

    if execution is None or not execution.open:
        raise refuse("no_action_running")
    if not is_agent or str(user.get("id")) != execution.agent_id or str(user.get("tenant_id")) != execution.tenant_id:
        raise refuse("another_actor")
    if db is not execution.db:
        raise refuse("another_connection")
    if execution.spent:
        raise refuse("already_posted")
    try:
        row, events = load(db, user["tenant_id"], execution.action_id)
    except RunnerRefusal as missing:
        raise refuse(missing.why or missing.code) from None
    posting = POSTINGS.get(row["action"])
    lane = lane_registry.registry().get(row["lane"]) if row["lane"] else None
    if (status_of(events) != "pending" or row["actor_role"] != AGENT_ROLE or not _same_id(row["actor_id"], user["id"])
            or row["mode"] != "live" or row["tier"] != "tier2" or row["effect_class"] != "ledger"
            or row["policy_id"] is None or row["lane_owner_id"] is None):
        raise refuse(f"decision:{row['tier']},{row['mode']},{row['effect_class']},{status_of(events)}")
    if posting is None or lane is None or lane.action != row["action"] or lane.tier != "tier2":
        raise refuse(f"lane:{row['lane']} action:{row['action']}")
    if not _own_source(db, execution, row, posting, source_type, source_id, journal=spend):
        raise refuse(f"another_subject:{source_type}")
    owner = db.execute("""SELECT id,name FROM users WHERE id=%s AND tenant_id=%s AND role='local_admin'
        AND status='active' FOR SHARE""", (row["lane_owner_id"], row["tenant_id"])).fetchone()
    if owner is None:
        raise refuse("lane_owner_left")
    stops = policy_store.stopped(db, row["tenant_id"], agent_key=row["agent_key"], lane=row["lane"])
    if stops:
        raise refuse(",".join(stops))
    if not _same_id(policy_store.lane_owner(db, row["tenant_id"], row["lane"]), owner["id"]):
        raise refuse("lane_owner_changed")
    if document_id is not None:
        if posting.source_type != "erp_document" or execution.document_id not in (None, str(document_id)):
            raise refuse("another_document")
        # Made by this agent in this transaction (created_at is its now()), with the bank line's own details.
        if not db.execute("""SELECT 1 FROM erp_document_headers d JOIN bank_transactions b ON b.tenant_id=d.tenant_id
            WHERE d.id=%s AND d.tenant_id=%s AND b.id=%s AND d.created_by=%s AND d.created_at=now()
              AND d.document_type=replace(b.direction,'_','-') AND d.document_date=b.posted_date
              AND d.total_amount=abs(b.signed_amount_decimal)""",
                          (document_id, row["tenant_id"], row["subject_id"], user["id"])).fetchone():
            raise refuse("document_not_made_from_this_line")
        execution.document_id = str(document_id)
    execution.spent = spend
    return PostingAuthority(
        str(row["id"]), row["lane"], str(owner["id"]), row["policy_version"],
        f"Posted by the {row['actor_name']} under the lane for {posting.words}, owned by {owner['name']}, "
        f"policy version {row['policy_version']}")


# ------------------------------------------------------------------------------------------------ execute

def _error_detail(exc: Exception) -> tuple[str, dict]:
    if isinstance(exc, HTTPException):
        message = exc.detail if isinstance(exc.detail, str) else None
        return f"HTTP_{exc.status_code}", {"status": exc.status_code, "message": (message or "")[:500]}
    return type(exc).__name__[:100], {}


def _names_its_subject(row: Mapping, action: Action, args) -> bool:
    """Whether the row's arguments name the record it is filed under. The log stores the two separately."""
    if action.subject is None or action.subject_type is None:
        return True
    return (row["subject_type"], str(row["subject_id"])) == (action.subject_type, str(action.subject(args)))


def lock_subject(db, actor: Mapping, row: Mapping) -> None:
    """Lock the action's record until the transaction ends. The savepoint only lets a malformed id fail safely: a
    released savepoint keeps its row locks (only a rolled-back one lets them go). Refused when the record is not the
    company's. A subject type with no table here (a synthetic test action) is locked by name instead: every agent
    run and approval of that subject then waits for this one; an action with no subject has its own lock only."""
    subject_type, subject_id = row.get("subject_type"), row.get("subject_id")
    if not subject_type or not subject_id:
        return
    statement = SUBJECT_LOCKS.get(subject_type)
    if statement is None:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                   (f"{SUBJECT_LOCK_PREFIX}{actor['tenant_id']}:{subject_type}:{subject_id}",))
        return
    try:
        with db.transaction():
            found = db.execute(statement, (str(row["subject_id"]), actor["tenant_id"])).fetchone()
    except Exception:  # noqa: BLE001 - an id the table cannot read is a record that is not found
        found = None
    if not found:
        raise RunnerRefusal(409, "AGENT_ACTION_PLAN_CHANGED",
                            "What this action would do has changed since it was proposed. Review it again.",
                            why="subject_not_found")


def check_plan(db, actor: Mapping, row: Mapping, action: Action, args, stored_hash) -> None:
    """The stored plan hash reaches the action: under its record's lock, the plan is worked out again and its hash
    compared with the one stored when the action was proposed. A difference refuses the run, and nothing is written."""
    plan = action.plan
    if plan is None:  # an action with no plan has no hash to check
        return
    lock_subject(db, actor, row)
    _, plan_hash = plan(db, actor, args)
    if not stored_hash or plan_hash != stored_hash:
        raise RunnerRefusal(409, "AGENT_ACTION_PLAN_CHANGED",
                            "What this action would do has changed since it was proposed. Review it again.",
                            why="plan_hash_differs")


def _execute(db, actor: Mapping, row: Mapping, action: Action) -> Outcome:
    """Run one approved or agent-decided action, under the action's lock, in the caller's transaction. The log's lock
    comes before the record's rows (an approval's own event has taken it already)."""
    ledger.lock(db, row["tenant_id"])
    try:
        args = action.args.model_validate(row["arguments"])
    except ValidationError:
        raise RunnerRefusal(409, "AGENT_ACTION_UNKNOWN", "This action has changed since it was proposed.",
                            why="stored_arguments_invalid") from None
    if not _names_its_subject(row, action, args):
        raise RunnerRefusal(409, "AGENT_ACTION_SUBJECT", "This action is filed under another record.",
                            why="arguments_name_another_subject")
    if action.plan is not None:
        check_plan(db, actor, row, action, args, row["plan_hash"])
    if actor.get("role") == AGENT_ROLE:  # with the record's row locked: a person may still act for an excluded contact
        excluded = policy_store.contact_excluded(db, row["tenant_id"], args.model_dump(mode="json"))
        if excluded:
            raise RunnerRefusal(409, "AGENT_ACTION_CONTACT_EXCLUDED",
                                "Records of this supplier or customer go to a person, so this action waits for one.",
                                why=excluded)
    try:
        with db.transaction(), carrying_out(db, actor, row):
            # An account or a setting has no lock, so it can change after check_plan: an action that writes a journal
            # compares the stored hash again with what it is about to write.
            result = (action.run(db, actor, args, row["plan_hash"]) if action.run_checks_plan
                      else action.run(db, actor, args))
            stored = None if result is None else ledger.mask_arguments(ledger.canonical(result))
    except Exception as exc:  # noqa: BLE001 -- any failure of the action becomes a "failed" event; a crash (BaseException) is not caught
        code, detail = _error_detail(exc)
        event = ledger.append_event(db, actor, action_id=row["id"], event_type="failed", reason=code,
                                    detail={"error": code, **detail})
        return Outcome(row, "failed", event, error_code=code)
    event = ledger.append_event(db, actor, action_id=row["id"], event_type="executed", detail={"result": stored})
    return Outcome(row, "executed", event, stored)


def _pending_posting(db, row: Mapping, lane, registry: Registry) -> dict | None:
    """The one tier 2 row a covered step belongs to: the lane's own action by an agent, decided in the same run, for
    the same record, in the same lane, under the same owner and policy version, live, naming that record in its
    arguments, and not decided or carried out yet. Read under the log's lock, so none of it can change meanwhile."""
    found = db.execute("""SELECT id FROM agent_actions WHERE tenant_id=%(tenant_id)s AND action=%(posting)s
        AND tier='tier2' AND mode='live' AND actor_role='agent' AND run_id=%(run_id)s AND lane=%(lane)s
        AND subject_type=%(subject_type)s AND subject_id=%(subject_id)s AND policy_id=%(policy_id)s
        AND policy_version=%(policy_version)s AND lane_owner_id=%(lane_owner_id)s""",
                       {**row, "posting": lane.action}).fetchall()
    action = registry.action(lane.action)
    if len(found) != 1 or action is None:
        return None
    posting, events = load(db, row["tenant_id"], found[0]["id"])
    try:
        args = action.args.model_validate(posting["arguments"])
    except ValidationError:
        return None
    return posting if status_of(events) == "pending" and _names_its_subject(posting, action, args) else None


def _decided_in_lane(db, agent: Mapping, row: Mapping, registry: Registry) -> Mapping:
    """The row that the lane's limit and caps are checked on: this one when its action is the lane's own, or the
    posting beside it when the lane covers its action. Anything else is refused."""
    lane = lane_registry.registry()[row["lane"]]  # ``policy_store.stopped`` has refused an unknown lane
    if row["action"] == lane.action:
        return row
    by = dict(lane.covers).get(row["action"])
    posting, why = None, f"lane:{lane.name} action:{row['action']}"
    if by is not None and (row["tier"] != "tier1" or agent.get("agent_key") != by or row["agent_key"] != by):
        why = f"covered:agent:{agent.get('agent_key')}"
    elif by is not None:
        posting, why = _pending_posting(db, row, lane, registry), "covered:no_posting"
    if posting is None:
        raise RunnerRefusal(403, "AGENT_ACTION_NO_POLICY", "This action needs a person's approval.", why=why)
    return posting


def execute_as_agent(db, agent: Mapping, action_id, *, registry: Registry | None = None) -> Outcome:
    """An agent runs its own proposal, only on a stored tier 1 or tier 2 decision (hard rule 4)."""
    if agent.get("role") != AGENT_ROLE or not agent.get("id"):
        raise RunnerRefusal(403, "AGENT_ACTION_NOT_AN_AGENT", "Only an agent runs an action on a policy decision.",
                            why=f"role:{agent.get('role')}")
    registry = registry or default_registry()
    with db.transaction():
        policy_store.share_stops(db, agent.get("tenant_id"))  # first in policy_store.LOCK_ORDER
        # Read before the action's lock, to keep the lock order: a row of the log never changes. A posting takes this
        # lock, and so does a step a lane covers: a posting of its record was decided in the same run and lane.
        if db.execute("""SELECT 1 FROM agent_actions a WHERE a.id=%s AND a.tenant_id=%s AND (a.tier='tier2' OR EXISTS (
                SELECT 1 FROM agent_actions p WHERE p.tenant_id=a.tenant_id AND p.subject_type=a.subject_type
                    AND p.subject_id=a.subject_id AND p.run_id=a.run_id AND p.lane=a.lane AND p.tier='tier2'))""",
                      (action_id, agent.get("tenant_id"))).fetchone():
            policy_store.share_policy(db, agent["tenant_id"])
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
        # Before the stops are read: every decision is written under this lock, so the caps are counted one at a time,
        # and a lane paused after two reversals (``batches._pause_lane``) is read here or waits for this run.
        ledger.lock(db, row["tenant_id"])
        stops = policy_store.stopped(db, row["tenant_id"], agent_key=row.get("agent_key") or agent.get("agent_key"),
                                     lane=row["lane"])
        if stops:
            raise RunnerRefusal(409, "AGENT_ACTION_STOPPED",
                                "The agents are stopped or paused here, so this action waits for a person.",
                                why=",".join(stops))
        over = policy_store.cap_reached(db, row["tenant_id"], _decided_in_lane(db, agent, row, registry))
        if over:
            raise RunnerRefusal(409, "AGENT_ACTION_DAILY_CAP",
                                "The lane's limit or daily cap is reached, so this action waits for a person.", why=over)
        return _execute(db, agent, row, action)
