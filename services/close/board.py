"""The close board: the steps of a month-end, each with an owner, a status and proof (AG-34, docs/specs/AG-34.md).

One row of ``close_steps`` per step of an open accounting period. Statuses:

| status | meaning |
|---|---|
| ``open`` | something is still to do: the check fails, the period has not ended, or an earlier step is not done |
| ``ready`` | nothing stands in the way; it waits for a person's signature (or the Close agent, see below) |
| ``done`` | signed by a person, or ticked by the Close agent on a passing check and a current evidence pack |
| ``off`` | the check does not run here (``AI_ASSIST`` off) or does not apply; it neither blocks nor counts |

Rules this module keeps, whoever calls:

- A coded step is done only while its check passes. ``refresh`` reopens it, with the reason, as soon as it does not.
- The agent ticks only a coded step whose task has an evidence pack, through the runner and a lane that is off until a
  local admin switches it on. The pack must be of the same company, period and bank account, reviewed, and still equal
  to the books (``proof`` works its input hash out again). A pack that shows a difference is not reviewed.
- A person may sign over a pack that shows a difference, with a note that says why (``note_reason``).
- Steps of kind ``person`` are signed by a person. So is a step a person reopened: the agent does not tick it again.
- No step is done before the period has ended, and none changes once the period is closed.
- Nothing here signs off or closes a period, or writes to the ledger. ``service.sign_off`` is unchanged.
- Every change of a step's status has an entry in the agent log, in the name of who made it: the person, the agent, or
  the system when the board's own rule moved it.

``view`` works the board out again from the books each time it is read and writes nothing, so between two daily runs it
never shows a step as done that the books no longer support.

Locks, in ``policy_store.LOCK_ORDER``: the company's log lock, then the period's row, then the step's row.
"""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from typing import Any

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from services.agents import ledger
from services.agents.config import AGENT_ROLE, AGENTS
from services.close import sources, templates
from services.close.common import Period, day_label

log = logging.getLogger(__name__)

AGENT = "close"
JOB_TYPE = "close.board"  # services/agents/jobs/close_board.py
ACTION = "close.complete_step"  # services/agents/actions/close_board.py
SUBJECT = "close_step"
PEOPLE = ("local_admin", "accountant")
OPEN, READY, DONE, OFF = "open", "ready", "done", "off"
MAX_TEXT = 500

# Why a done step was reopened by the board's own rule.
CHECK_FAILED, CHECK_OFF, PROOF_CHANGED = "check_failed", "check_off", "proof_changed"
EARLIER_STEP, NOT_ENDED, NEEDS_PERSON = "earlier_step_open", "period_not_ended", "person_reopened"
WORDS = {
    CHECK_FAILED: "The check no longer passes.", CHECK_OFF: "The check no longer runs for this period.",
    PROOF_CHANGED: "The evidence pack no longer matches the books.",
    EARLIER_STEP: "An earlier step is no longer done.", NOT_ENDED: "The period has not ended.",
}


class BoardRefusal(HTTPException):
    """A refused step. The caller's transaction rolls back, so nothing is written."""

    def __init__(self, status: int, code: str, message: str, why: str | None = None):
        super().__init__(status, message)
        self.code, self.message, self.why = code, message, why


# ------------------------------------------------------------------------------------------------ the rules (pure)

@dataclass(frozen=True)
class Settled:
    status: str
    reopened: str | None = None  # the reason code, when a done step stops being done


def settle_check(row: Mapping, check: Mapping | None, *, ended: bool, proven: Callable[[], bool]) -> Settled:
    """The status of a coded step from its check now. ``proven`` is asked only for a step an agent ticked."""
    done = row["status"] == DONE
    result = check["status"] if check else OFF
    if result == OFF:
        return Settled(OFF, CHECK_OFF if done else None)
    if result != "pass":
        return Settled(OPEN, CHECK_FAILED if done else None)
    if not ended:
        return Settled(OPEN, NOT_ENDED if done else None)
    if not done:
        return Settled(READY)
    if row["done_by_role"] == AGENT_ROLE and not proven():
        return Settled(READY, PROOF_CHANGED)
    return Settled(DONE)


def settle(rows: Sequence[Mapping], checks: Mapping[str, Mapping], *, ended: bool,
           proven: Callable[[Mapping], bool]) -> dict[str, Settled]:
    """Every step's status now, by key. The final review comes last: it needs every other blocking step done."""
    result: dict[str, Settled] = {}
    for row in rows:
        if row["kind"] == "check":
            result[row["step_key"]] = settle_check(row, checks.get(row["step_key"]), ended=ended,
                                                   proven=partial(proven, row))
        elif row["step_key"] != templates.FINAL_REVIEW:
            done = row["status"] == DONE
            result[row["step_key"]] = (Settled(DONE if done else READY) if ended
                                       else Settled(OPEN, NOT_ENDED if done else None))
    earlier = all(result[row["step_key"]].status in (DONE, OFF) for row in rows
                  if row["blocking"] and row["step_key"] != templates.FINAL_REVIEW)
    for row in rows:
        if row["step_key"] == templates.FINAL_REVIEW:
            done = row["status"] == DONE
            if ended and earlier:
                result[row["step_key"]] = Settled(DONE if done else READY)
            else:
                result[row["step_key"]] = Settled(OPEN, (NOT_ENDED if not ended else EARLIER_STEP) if done else None)
    return result


def next_step(rows: Sequence[Mapping], key: str) -> Mapping | None:
    """The first step after ``key`` that is not done and not off."""
    after = next(row["position"] for row in rows if row["step_key"] == key)
    waiting = [row for row in rows if row["status"] in (OPEN, READY) and row["step_key"] != key
               and (row["position"], row["step_key"]) > (after, key)]
    return min(waiting, key=lambda row: (row["position"], row["step_key"]), default=None)


def metrics(rows: Sequence[Mapping], period: Period) -> dict:
    """The package's measure: days from the period's end to ready (every blocking step done), and what was reopened."""
    needed = [row for row in rows if row["blocking"] and row["status"] != OFF]
    ready = bool(needed) and all(row["status"] == DONE for row in needed)
    ready_on = max(row["done_on"] for row in needed) if ready else None
    return {"ready": ready, "readyOn": ready_on.isoformat() if ready_on else None,
            "daysFromPeriodEndToReady": (ready_on - period.ends_on).days if ready_on else None,
            "stepsReopened": sum(1 for row in rows if row["reopened_count"]),
            "reopenings": sum(row["reopened_count"] for row in rows),
            "stepsDone": sum(1 for row in rows if row["status"] == DONE),
            "stepsCounted": sum(1 for row in rows if row["status"] != OFF)}


# ------------------------------------------------------------------------------------------------ reading the books

def company_today(db, tenant_id) -> date:
    from services.routes.home import lanes
    return lanes.company_today(db, tenant_id)


def _reader(tenant_id) -> dict:
    """Who the board reads the checks as when no person asked: every document counts, as it does for an admin."""
    return {"id": None, "tenant_id": tenant_id, "role": "system"}


def run_checks(db, user: Mapping, period: Period, today: date, environ=None) -> dict[str, dict]:
    """The close assistant's own checks for the period, by key, in their order."""
    from services.close import checks, missing, service
    from services.insights import fraud
    tenant_id, ai = user["tenant_id"], service.ai_enabled(environ)
    ctx = fraud.load_documents(db, user)
    items = missing.missing_documents(db, tenant_id, period, ctx, today, ai=ai)
    return {check["key"]: check for check in checks.run_checks(db, tenant_id, period, ctx, items, ai=ai)}


PACK_COLUMNS = """id, template, bank_account_ref, ledger_account_id, period_end, version, input_sha256, review_status,
    agent_key, action_id, built_by, created_at"""


def proof(db, tenant_id, period: Period, template: str | None) -> list[dict] | None:
    """The packs that prove this task now, one per bank account, or None. Each must be the account's newest pack for
    the period's last day, reviewed, and equal to the books as they are now."""
    if template != "bank_reconciliation":
        return None
    found = []
    for _ref, row in _newest_packs(db, tenant_id, period, template):
        if not row or row["review_status"] != "reviewed" or not _still_true(db, tenant_id, row):
            return None
        found.append(dict(row))
    return found or None


def _newest_packs(db, tenant_id, period: Period, template: str):
    """(bank account, its newest pack for the period's last day or None), for every account with a confirmed import."""
    accounts = [row["ref"] for row in db.execute("""SELECT DISTINCT source_bank_account_ref AS ref FROM bank_imports
        WHERE tenant_id=%s AND status='confirmed' ORDER BY 1""", (tenant_id,)).fetchall()]
    for ref in accounts:
        yield ref, db.execute(f"""SELECT {PACK_COLUMNS} FROM evidence_packs WHERE tenant_id=%s AND template=%s
            AND bank_account_ref=%s AND period_end=%s ORDER BY created_at DESC, version DESC LIMIT 1""",
                              (tenant_id, template, ref, period.ends_on)).fetchone()


def note_reason(db, tenant_id, period: Period, template: str | None) -> str | None:
    """Why a person who signs this task must write a note, or None: a bank account's newest pack for the period shows a
    difference, or does not know it. Read from the stored pack, whatever its label says. No pack asks for no note."""
    from services.evidence import PackError, figures
    from services.evidence.templates.bank_reconciliation import ringgit
    if template != "bank_reconciliation":
        return None
    reasons = []
    for ref, row in _newest_packs(db, tenant_id, period, template):
        if not row:
            continue
        stored = db.execute("SELECT workbook FROM evidence_packs WHERE tenant_id=%s AND id=%s", (tenant_id, row["id"]),
                            binary=True).fetchone()  # as text a file takes twice the memory
        try:
            difference = figures.read_difference(stored["workbook"])
        except PackError:
            log.warning("The stored workbook of evidence pack %s cannot be read.", row["id"])
            reasons.append(f"The newest evidence pack for {ref} cannot be read.")
            continue
        if difference is None:
            reasons.append(f"The newest evidence pack for {ref} does not know the statement balance.")
        elif difference != 0:
            reasons.append(f"The newest evidence pack for {ref} shows a difference of {ringgit(difference)}.")
    return " ".join(reasons) or None


def _still_true(db, tenant_id, row: Mapping) -> bool:
    """Whether a pack built now, by the same person for the same action, would have the same input.

    The hash covers the snapshot and which source pages were drawn. With no stored paths ``draw_pages`` opens no file
    and marks each page it would have drawn "unavailable". A pack that could not draw one of its pages therefore does
    not match, and the step stays with a person."""
    from services.evidence import PackRefusal, pack
    builder = db.execute("SELECT id, tenant_id, role, name FROM users WHERE id=%s AND tenant_id=%s",
                         (row["built_by"], tenant_id)).fetchone()
    if not builder:
        return False
    try:
        snap, _paths = pack.TEMPLATES[row["template"]].collect(
            db, builder, row["period_end"], bank_account_ref=row["bank_account_ref"],
            account_id=row["ledger_account_id"], action_id=row["action_id"] if row["agent_key"] else None)
    except PackRefusal:
        return False
    pages = [{"documentId": page["documentId"], "page": page["page"],
              "status": "drawn" if page["status"] == "unavailable" else page["status"]}
             for page in pack.draw_pages(snap, {}, None)]
    return hashlib.sha256(pack.canonical({"snapshot": snap, "pages": pages})).hexdigest() == row["input_sha256"]


# ------------------------------------------------------------------------------------------------ rows

PERIOD_COLUMNS = "id, period_code, starts_on, ends_on, status"


def _period(row: Mapping) -> Period:
    return Period(row["period_code"], row["starts_on"], row["ends_on"], row["status"], str(row["id"]))


def lock_period(db, tenant_id, period_id) -> Period | None:
    row = db.execute(f"SELECT {PERIOD_COLUMNS} FROM accounting_periods WHERE id=%s AND tenant_id=%s FOR UPDATE",
                     (period_id, tenant_id)).fetchone()
    return _period(row) if row else None


def open_periods(db, tenant_id) -> list[Period]:
    return [_period(row) for row in db.execute(f"""SELECT {PERIOD_COLUMNS} FROM accounting_periods
        WHERE tenant_id=%s AND status='open' ORDER BY starts_on""", (tenant_id,)).fetchall()]


def _rows(db, tenant_id, period: Period, *, lock: bool = False) -> list[dict]:
    return [dict(row) for row in db.execute("""SELECT * FROM close_steps WHERE tenant_id=%s AND period_id=%s
        ORDER BY position, step_key""" + (" FOR UPDATE" if lock else ""), (tenant_id, period.id)).fetchall()]


def _wanted(checks: Mapping[str, Mapping]) -> list[templates.Step]:
    """The template's steps, and one for each check that applies now and is optional or newer than the template."""
    extra = [templates.step_for(key, check) for key, check in checks.items()]
    return [step for step in templates.STEPS if not step.optional] + [step for step in extra if step.optional]


def _new_row(period: Period, step: templates.Step) -> dict:
    """A step nobody has touched: what ``ensure_board`` stores, and what ``view`` shows before it has."""
    return {"id": None, "step_key": step.key, "kind": step.kind, "position": step.position, "blocking": step.blocking,
            "owner_role": step.owner, "due_on": period.ends_on + timedelta(days=step.due), "status": OPEN,
            "check_status": None, "check_detail": None, "check_count": None, "checked_at": None, "pack_ids": [],
            "done_by": None, "done_by_role": None, "done_at": None, "done_on": None, "revision": 0,
            "reopened_count": 0, "reopened_at": None, "reopen_reason": None, "needs_person": False}


def ensure_board(db, tenant_id, period: Period, checks: Mapping[str, Mapping] | None = None) -> list[str]:
    """Add the steps the period does not have yet, under the caller's locks. Returns their keys."""
    added = []
    for step in _wanted(checks or {}):
        new = _new_row(period, step)
        row = db.execute("""INSERT INTO close_steps(tenant_id, period_id, step_key, kind, position, blocking, owner_role,
                due_on) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (tenant_id, period_id, step_key) DO NOTHING RETURNING id""",
                         (tenant_id, period.id, step.key, step.kind, step.position, step.blocking, step.owner,
                          new["due_on"])).fetchone()
        if row:
            added.append(step.key)
    if added:
        _log(db, ledger.system_actor(tenant_id), "close.open_board", ("accounting_period", period.id),
             {"periodId": period.id, "periodCode": period.code, "steps": added}, None)
    return added


def _log(db, actor: Mapping, action: str, subject: tuple[str, Any], arguments: Mapping,
         reason: str | None) -> str:
    """One entry and its ``executed`` event, for a change its actor made directly (the agent's tick has its own, from
    the runner)."""
    entry = ledger.append_action(db, actor, action=action, effect_class="status", tier="tier1", subject=subject,
                                 arguments=arguments)
    ledger.append_event(db, actor, action_id=entry["id"], event_type="executed", reason=reason, detail=arguments)
    return str(entry["id"])


def _change(period: Period, row: Mapping, status: str, **more) -> dict:
    return {"periodCode": period.code, "stepKey": row["step_key"], "from": row["status"], "to": status,
            "revision": row["revision"], **more}


def _set_status(db, tenant_id, period: Period, row: dict, status: str, actor: Mapping, *, code: str | None = None,
                words: str | None = None, action: str = "close.update_step", needs_person: bool = False) -> None:
    """Move a step to a status other than done. From done this is a reopening: counted, with its reason."""
    reopening = row["status"] == DONE
    if reopening:
        row["revision"] += 1
        row["reopened_count"] += 1
        row["reopen_reason"] = words
    _log(db, actor, action, (SUBJECT, str(row["id"])), _change(period, row, status, why=code, reopened=reopening), words)
    row.update(status=status, done_by=None, done_by_role=None, done_at=None, done_on=None, pack_ids=[],
               needs_person=row["needs_person"] or needs_person)
    db.execute("""UPDATE close_steps SET status=%s, done_by=NULL, done_by_role=NULL, done_at=NULL, done_on=NULL,
            pack_ids='{}', revision=%s, reopened_count=%s, reopen_reason=%s, needs_person=%s,
            reopened_at=CASE WHEN %s THEN clock_timestamp() ELSE reopened_at END, updated_at=clock_timestamp()
        WHERE id=%s AND tenant_id=%s""",
               (status, row["revision"], row["reopened_count"], row["reopen_reason"], row["needs_person"], reopening,
                row["id"], tenant_id))


def _mark_done(db, tenant_id, period: Period, rows: list[dict], row: dict, actor: Mapping, today: date,
               packs: Sequence[Mapping]) -> None:
    """Record who, when and the proof, and queue the next step's job in the same transaction."""
    ids = [item["id"] for item in packs]
    changed = db.execute("""UPDATE close_steps SET status='done', done_by=%s, done_by_role=%s, done_at=clock_timestamp(),
            done_on=%s, pack_ids=%s::uuid[], revision=revision+1, updated_at=clock_timestamp()
        WHERE id=%s AND tenant_id=%s AND status<>'done' RETURNING *""",
                         (actor["id"], actor["role"], today, ids, row["id"], tenant_id)).fetchone()
    if not changed:
        raise BoardRefusal(409, "CLOSE_STEP_CHANGED", "This step has changed. Load the board again.", "already_done")
    row.update(changed)
    enqueue_next(db, tenant_id, period, rows, row, created_by=actor["id"])


def enqueue_next(db, tenant_id, period: Period, rows: Sequence[Mapping], done: Mapping, *, created_by=None) -> bool:
    """Queue the next step's job, once per time ``done`` turned done: its revision is in the key, and a key that has a
    row in any status is not used again. Nothing is queued with ``AGENTS`` off or without an active Close agent."""
    from services.agents import dispatcher
    following = next_step(rows, done["step_key"])
    if following is None or not dispatcher.enabled():
        return False
    key = f"{JOB_TYPE}@{period.id}:{following['step_key']}:{done['step_key']}:{done['revision']}"
    row = db.execute("""INSERT INTO agent_jobs(tenant_id, agent_key, job_type, subject_type, subject_id, payload,
            dedupe_key, created_by)
        SELECT u.tenant_id, %(agent)s, %(type)s, %(subject)s, %(step)s, %(payload)s, %(key)s, %(by)s
        FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
        WHERE u.tenant_id=%(tenant)s AND u.role='agent' AND u.agent_key=%(agent)s AND u.status='active'
          AND NOT EXISTS (SELECT 1 FROM agent_jobs j WHERE j.tenant_id=%(tenant)s AND j.dedupe_key=%(key)s)
        ON CONFLICT DO NOTHING RETURNING id""",
                     {"tenant": tenant_id, "agent": AGENT, "type": JOB_TYPE, "subject": SUBJECT,
                      "step": str(following["id"]), "key": key, "by": created_by,
                      "payload": Jsonb({"periodId": str(period.id), "stepKey": following["step_key"],
                                        "after": done["step_key"], "revision": done["revision"]})}).fetchone()
    return row is not None


# ------------------------------------------------------------------------------------------------ bringing it up to date

def _sync(db, tenant_id, period: Period, today: date, environ=None) -> tuple[list[dict], dict[str, dict]]:
    """Under the period's lock: add missing steps, run the checks, and move every step to where the books put it."""
    checks = run_checks(db, _reader(tenant_id), period, today, environ) if period.starts_on <= today else {}
    ensure_board(db, tenant_id, period, checks)
    rows = _rows(db, tenant_id, period, lock=True)
    if checks:
        _settle_rows(db, tenant_id, period, rows, checks, today)
    return rows, checks


def _settle_rows(db, tenant_id, period: Period, rows: list[dict], checks: Mapping[str, Mapping], today: date) -> None:
    system = ledger.system_actor(tenant_id)
    settled = settle(rows, checks, ended=today > period.ends_on, proven=lambda row: _proof_holds(db, tenant_id, period, row))
    for row in rows:
        new, check = settled[row["step_key"]], checks.get(row["step_key"])
        if new.status != row["status"]:
            words = WORDS.get(new.reopened) if new.reopened else None
            if new.reopened == CHECK_FAILED and check:
                words = f"{words} {check['detail']}"[:2000]
            _set_status(db, tenant_id, period, row, new.status, system, code=new.reopened, words=words)
        if row["kind"] == "check":
            result = (check["status"], check["detail"][:2000], check["count"]) if check else (OFF, None, None)
            row.update(zip(("check_status", "check_detail", "check_count"), result, strict=True))
            db.execute("""UPDATE close_steps SET check_status=%s, check_detail=%s, check_count=%s,
                checked_at=clock_timestamp() WHERE id=%s AND tenant_id=%s""", (*result, row["id"], tenant_id))


def _proof_holds(db, tenant_id, period: Period, row: Mapping) -> bool:
    current = proof(db, tenant_id, period, templates.step_for(row["step_key"]).pack)
    return current is not None and {str(item["id"]) for item in current} == {str(item) for item in row["pack_ids"]}


def refresh(db, tenant_id, period_id, *, only: str | None = None, today: date | None = None, environ=None) -> dict:
    """Bring one open period's board up to date, and let the Close agent tick what its lane allows: every step in the
    daily run, or the one a targeted job names. The caller holds the stop locks (``policy_store.share_stops``)."""
    ledger.lock(db, tenant_id)
    period = lock_period(db, tenant_id, period_id)
    if period is None or period.status != "open":
        return {"period": period and period.code, "skipped": "period_not_open"}
    today = today or company_today(db, tenant_id)
    rows, checks = _sync(db, tenant_id, period, today, environ)
    ticked = []
    for row in rows:
        if (row["kind"] == "check" and row["status"] == READY and not row["needs_person"] and only in (None, row["step_key"])
                and templates.step_for(row["step_key"]).pack and _tick(db, tenant_id, row)):
            ticked.append(row["step_key"])
    if ticked:
        rows = _rows(db, tenant_id, period, lock=True)
        _settle_rows(db, tenant_id, period, rows, checks, today)
    return {"period": period.code, "ticked": ticked, **metrics(rows, period)}


def _tick(db, tenant_id, row: Mapping) -> bool:
    """Ask the policy, and run ``close.complete_step`` as the Close agent if its lane lets it. With the lane off (as it
    ships) nothing is proposed and the step waits for a person."""
    from services.agents import policy_store, runner
    from services.agents.principals import agent_actor
    from services.agents.registry import default_registry
    action = default_registry().action(ACTION)
    if action is None:
        raise RuntimeError(f"{ACTION} is not registered")
    agent = agent_actor(db, tenant_id, AGENT)
    arguments = {"stepId": str(row["id"]), "expectedRevision": row["revision"]}
    decision = policy_store.evaluate(db, tenant_id, action, runner.policy_inputs(agent, arguments))
    if decision.tier not in runner.AGENT_RUNNABLE_TIERS or not decision.lane:
        return False
    try:
        with db.transaction():
            proposal = runner.propose(db, agent, ACTION, arguments)
            return runner.execute_as_agent(db, agent, proposal["id"]).status == "executed"
    except runner.RunnerRefusal as refused:  # a stop, a cap or a changed policy: the step waits, nothing is kept
        log.warning("CLOSE_AGENT_NOT_ACTED tenant=%s step=%s code=%s why=%s", tenant_id, row["id"], refused.code,
                    refused.why)
        return False


# ------------------------------------------------------------------------------------------------ the agent's tick

def provable(db, tenant_id, step_id) -> bool:
    """The lane's fact: this step's check passes now and a current, reviewed pack proves it."""
    row = db.execute("SELECT * FROM close_steps WHERE id=%s AND tenant_id=%s", (step_id, tenant_id)).fetchone()
    if not row or row["kind"] != "check" or row["needs_person"]:
        return False
    found = db.execute(f"SELECT {PERIOD_COLUMNS} FROM accounting_periods WHERE id=%s AND tenant_id=%s",
                       (row["period_id"], tenant_id)).fetchone()
    if not found:
        return False
    period = _period(found)
    today = company_today(db, tenant_id)
    if period.status != "open" or today <= period.ends_on:
        return False
    packs = proof(db, tenant_id, period, templates.step_for(row["step_key"]).pack)
    if not packs:
        return False
    check = run_checks(db, _reader(tenant_id), period, today).get(row["step_key"])
    return check is not None and check["status"] == "pass"


def complete(db, actor: Mapping, step_id, expected_revision: int) -> dict:
    """What ``close.complete_step`` does, for the agent or a person who approves its proposal. Everything is read again
    under the locks: a coded step, unchanged, in an open period that has ended, its check passing and its pack current."""
    tenant_id = actor["tenant_id"]
    ledger.lock(db, tenant_id)
    found = db.execute("SELECT period_id FROM close_steps WHERE id=%s AND tenant_id=%s", (step_id, tenant_id)).fetchone()
    period = lock_period(db, tenant_id, found["period_id"]) if found else None
    if period is None:
        raise BoardRefusal(404, "CLOSE_STEP_NOT_FOUND", "This step was not found.")
    _check_period(period, today := company_today(db, tenant_id))
    rows = _rows(db, tenant_id, period, lock=True)
    row = next(item for item in rows if str(item["id"]) == str(step_id))
    if row["kind"] != "check":
        raise BoardRefusal(403, "CLOSE_STEP_NEEDS_PERSON", "Only a person signs this step.", "kind:person")
    if row["needs_person"]:
        raise BoardRefusal(409, "CLOSE_STEP_NEEDS_PERSON", "A person reopened this step, so a person signs it.",
                           NEEDS_PERSON)
    if row["revision"] != expected_revision or row["status"] == DONE:
        raise BoardRefusal(409, "CLOSE_STEP_CHANGED", "This step has changed. Load the board again.")
    check = run_checks(db, _reader(tenant_id), period, today).get(row["step_key"])
    _check_passes(check)
    packs = proof(db, tenant_id, period, templates.step_for(row["step_key"]).pack)
    if not packs:
        raise BoardRefusal(409, "CLOSE_STEP_NO_PROOF", "No current evidence pack proves this step.")
    db.execute("UPDATE close_steps SET check_status='pass' WHERE id=%s AND tenant_id=%s", (row["id"], tenant_id))
    _mark_done(db, tenant_id, period, rows, row, actor, today, packs)
    return {"periodCode": period.code, "stepKey": row["step_key"], "revision": row["revision"],
            "packIds": [str(item["id"]) for item in packs]}


def _check_period(period: Period, today: date) -> None:
    if period.status != "open":
        raise BoardRefusal(409, "CLOSE_PERIOD_CLOSED", f"{period.label} is closed, so its steps cannot change.")
    if today <= period.ends_on:
        raise BoardRefusal(409, "CLOSE_PERIOD_NOT_ENDED",
                           f"{period.label} ends on {day_label(period.ends_on)}. Its steps can be signed after that.")


def _check_passes(check: Mapping | None) -> None:
    if check is None or check["status"] == OFF:
        raise BoardRefusal(409, "CLOSE_STEP_CHECK_OFF", "This check does not run for the period, so there is nothing "
                                                        "to sign.")
    if check["status"] != "pass":
        raise BoardRefusal(409, "CLOSE_STEP_CHECK_FAILS", f"This check does not pass yet: {check['detail']}")


# ------------------------------------------------------------------------------------------------ what a person does

def may_sign(user: Mapping, row: Mapping) -> bool:
    """A local admin signs any step. An accountant signs any but a local admin's own (the final review)."""
    return user["role"] == "local_admin" or (user["role"] == "accountant" and row["owner_role"] != "local_admin")


def _person_step(db, user: Mapping, period_id, step_key: str, expected_revision: int, environ):
    """The board brought up to date under its locks, and the step the person names. A refusal rolls all of it back."""
    if user.get("role") not in PEOPLE or not user.get("id"):
        raise BoardRefusal(403, "CLOSE_STEP_NEEDS_PERSON", "Only a person of the company can do this.",
                           f"role:{user.get('role')}")
    tenant_id = user["tenant_id"]
    ledger.lock(db, tenant_id)
    period = lock_period(db, tenant_id, period_id)
    if period is None:
        raise BoardRefusal(404, "CLOSE_PERIOD_NOT_FOUND", "No accounting period has that code.")
    today = company_today(db, tenant_id)
    _check_period(period, today)
    rows, checks = _sync(db, tenant_id, period, today, environ)
    row = next((item for item in rows if item["step_key"] == step_key), None)
    if row is None:
        raise BoardRefusal(404, "CLOSE_STEP_NOT_FOUND", "This step was not found.")
    if not may_sign(user, row):
        raise BoardRefusal(403, "CLOSE_STEP_ROLE", "Only a local admin can sign or reopen this step.",
                           f"role:{user['role']}")
    if row["revision"] != expected_revision:
        raise BoardRefusal(409, "CLOSE_STEP_CHANGED", "This step has changed. Load the board again.",
                           f"revision:{row['revision']}")
    return period, today, rows, checks, row


def sign(db, user: Mapping, period_id, step_key: str, *, expected_revision: int, note: str | None = None,
         environ=None) -> None:
    """A person signs a step, in their own name. A coded step's check must pass now; the final review needs every other
    blocking step done. Over a pack that shows a difference the person writes a note. This never closes the period."""
    period, today, rows, checks, row = _person_step(db, user, period_id, step_key, expected_revision, environ)
    if row["status"] == DONE:
        raise BoardRefusal(409, "CLOSE_STEP_ALREADY_DONE", "This step is already done.")
    if row["kind"] == "check":
        _check_passes(checks.get(step_key))
    if row["status"] != READY:
        raise BoardRefusal(409, "CLOSE_STEP_NOT_READY", "Finish the other steps before the final review.", EARLIER_STEP)
    template, words = templates.step_for(step_key).pack, _text(note)
    why = note_reason(db, user["tenant_id"], period, template)
    if why and not words:
        raise BoardRefusal(409, "CLOSE_NOTE_REQUIRED", f"{why} Write a note that says why you sign this step.")
    packs = proof(db, user["tenant_id"], period, template) or []
    _log(db, user, "close.sign_step", (SUBJECT, str(row["id"])),
         _change(period, row, DONE, packIds=[str(item["id"]) for item in packs], **({"noteReason": why} if why else {})),
         words)
    _mark_done(db, user["tenant_id"], period, rows, row, user, today, packs)
    _settle_rows(db, user["tenant_id"], period, rows, checks, today)


def reopen(db, user: Mapping, period_id, step_key: str, *, expected_revision: int, reason: str, environ=None) -> None:
    """A person reopens a done step, with a reason. The agent does not tick it again. A final review that rested on the
    step reopens with it."""
    words = _text(reason)
    if not words:
        raise BoardRefusal(422, "CLOSE_REASON_REQUIRED", "Enter a reason for reopening this step.")
    period, today, rows, checks, row = _person_step(db, user, period_id, step_key, expected_revision, environ)
    if row["status"] != DONE:
        raise BoardRefusal(409, "CLOSE_STEP_NOT_DONE", "Only a step that is done can be reopened.")
    _set_status(db, user["tenant_id"], period, row, READY, user, code="person", words=words, action="close.reopen_step",
                needs_person=True)
    _settle_rows(db, user["tenant_id"], period, rows, checks, today)


def _text(value: str | None) -> str | None:
    return (value or "").strip()[:MAX_TEXT] or None


# ------------------------------------------------------------------------------------------------ the board as it is read

def view(db, user: Mapping, period: Period, *, today: date | None = None, environ=None) -> dict:
    """The board for a person, worked out from the books now. Reads only: it can run in a READ ONLY transaction.

    A closed period shows its steps as they were left. A period with no stored board yet shows the template's steps."""
    tenant_id = user["tenant_id"]
    today = today or company_today(db, tenant_id)
    stored = _rows(db, tenant_id, period) if period.id else []
    live = period.status == "open"
    checks = run_checks(db, user, period, today, environ) if live and period.starts_on <= today else {}
    rows = list(stored)
    if live:
        have = {row["step_key"] for row in rows}
        rows += [_new_row(period, step) for step in _wanted(checks) if step.key not in have]
        rows.sort(key=lambda row: (row["position"], row["step_key"]))
    packs: dict[str, list[dict]] = {}
    notes: dict[str, str | None] = {}
    changed: dict[str, str] = {}
    if checks:
        settled = settle(rows, checks, ended=today > period.ends_on,
                         proven=lambda row: _proof_holds(db, tenant_id, period, row))
        for row in rows:
            new = settled[row["step_key"]]
            if new.reopened:
                changed[row["step_key"]] = new.reopened
                row.update(done_by=None, done_by_role=None, done_at=None, done_on=None, pack_ids=[])
            row["status"] = new.status
    for row in rows:
        if row["pack_ids"]:
            packs[row["step_key"]] = db.execute(f"SELECT {PACK_COLUMNS} FROM evidence_packs WHERE tenant_id=%s "
                                                "AND id=ANY(%s) ORDER BY bank_account_ref",
                                                (tenant_id, row["pack_ids"])).fetchall()
        elif live and row["status"] == READY:
            template = templates.step_for(row["step_key"]).pack
            packs[row["step_key"]] = proof(db, tenant_id, period, template) or []
            notes[row["step_key"]] = note_reason(db, tenant_id, period, template)
    names = {str(item["id"]): item for item in db.execute(
        "SELECT id, name, agent_key FROM users WHERE tenant_id=%s AND id=ANY(%s)",
        (tenant_id, [row["done_by"] for row in rows if row["done_by"]])).fetchall()}
    steps = [_step(user, row, checks.get(row["step_key"]), packs.get(row["step_key"], []), names, period, today,
                   changed.get(row["step_key"]), notes.get(row["step_key"])) for row in rows]
    steps.sort(key=lambda step: (not step["exception"], step["position"], step["key"]))
    return {"asOf": today.isoformat(), "period": period.dto(), "live": live,
            "steps": steps, "exceptions": [step["key"] for step in steps if step["exception"]],
            "metrics": metrics(rows, period),
            "sources": sources.load(db, tenant_id, period, today) if live else []}


def _step(user: Mapping, row: Mapping, check: Mapping | None, packs: Sequence[Mapping], names: Mapping, period: Period,
          today: date, changed: str | None, note: str | None = None) -> dict:
    live = period.status == "open"
    overdue = live and row["status"] in (OPEN, READY) and row["due_on"] < today
    failing = check["status"] == "fail" if check else row["check_status"] == "fail"
    by = names.get(str(row["done_by"]))
    signer = live and may_sign(user, row)
    waiting = None
    if live and row["status"] == READY:
        waiting = "signature"
    elif live and row["status"] == OPEN:
        waiting = "check" if failing else "period_end" if today <= period.ends_on else "earlier_steps"
    return {
        "id": str(row["id"]) if row["id"] else None, "key": row["step_key"],
        "title": check["title"] if check else templates.step_for(row["step_key"]).title,
        "kind": row["kind"], "position": row["position"], "blocking": row["blocking"], "status": row["status"],
        "owner": {"role": row["owner_role"], "agentKey": AGENT if row["owner_role"] == AGENT_ROLE else None,
                  "name": AGENTS[AGENT] if row["owner_role"] == AGENT_ROLE else row["owner_role"].replace("_", " ").capitalize()},
        "dueOn": row["due_on"].isoformat(), "overdue": overdue, "waitingFor": waiting,
        "exception": overdue or (live and row["status"] != OFF and (failing or changed is not None or (
            row["reopened_count"] > 0 and row["status"] != DONE))),
        "check": None if row["kind"] == "person" else {
            "status": check["status"] if check else row["check_status"],
            "detail": check["detail"] if check else row["check_detail"],
            "count": check["count"] if check else row["check_count"],
            "fix": check["fix"] if check else None, "evidence": check["evidence"] if check else []},
        "packs": [{"id": str(item["id"]), "template": item["template"], "version": item["version"],
                   "bankAccountRef": item["bank_account_ref"], "reviewStatus": item["review_status"],
                   "createdAt": item["created_at"].isoformat()} for item in packs],
        "doneBy": None if not row["done_by"] else {
            "kind": "agent" if row["done_by_role"] == AGENT_ROLE else "person", "role": row["done_by_role"],
            "name": by["name"] if by else None, "agentKey": by["agent_key"] if by else None},
        "doneAt": row["done_at"].isoformat() if row["done_at"] else None,
        "doneOn": row["done_on"].isoformat() if row["done_on"] else None,
        "revision": row["revision"], "reopenedCount": row["reopened_count"],
        "reopenReason": WORDS.get(changed) if changed else row["reopen_reason"],
        "changedSinceLastRun": changed, "personOnly": row["kind"] == "person" or row["needs_person"],
        "canSign": signer and row["status"] == READY, "canReopen": signer and row["status"] == DONE,
        "noteRequired": note is not None, "noteReason": note,
    }
