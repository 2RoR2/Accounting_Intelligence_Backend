"""The Bank agent in shadow mode (plan 5.7, 8 phase 2; AG-11, docs/specs/AG-11.md).

For each line of a confirmed statement that is still waiting to be matched, the agent stores one shadow proposal in
the agent log (AG-03's ``agent_actions``, mode ``shadow``): every open record of the line's amount with its labels
(``services/agents/facts/bank.py``), the record it would pick, and the tier, lane and reasons AG-05's ``decide()``
gives under the company's policy now. No model runs, and nothing changes: no match is confirmed, no candidate is
saved, no journal is written. The agent never runs a shadow proposal (the runner runs only live ones for an agent);
note that AG-04's ``runner.decide`` does not yet refuse a person's approval of one (docs/specs/AG-11.md, known gap).

The dispatcher finds this playbook by folder (AG-08). ``queue()`` adds a job for one company; with ``AGENTS`` off it
adds nothing, and ``run()`` returns before reading anything. A run covers every open line of the company that has no
proposal yet, up to ``MAX_LINES_PER_RUN`` (the rest go to a follow-on job), so a job for one import also catches up
on any line an earlier run missed. One proposal per line: a line that already has one is never proposed again.

The proposal is the action ``bank.confirm_match`` with the bank line as its subject: the agent's question is which
record the line pays, and a line with no clear record still gets its one proposal (with no record picked, tier 3).
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from services.agents import ledger
from services.agents.facts import bank as facts

log = logging.getLogger(__name__)

JOB_TYPE = "bank.shadow"
AGENT = "bank"
ACTION = "bank.confirm_match"
SUBJECT = "bank_transaction"
MODE = "shadow"
MAX_LINES_PER_RUN = 200
MAX_CANDIDATES = 20  # stored per proposal, best first; the count of all of them is stored too
LOCK = "agent_bank_shadow:"


# ------------------------------------------------------------------------------------------------ queueing

def _enabled() -> bool:
    from services.agents import dispatcher
    return dispatcher.enabled()


def queue(db, tenant_id, *, import_id=None, created_by=None, key: str | None = None) -> bool:
    """Ask for a run for one company, for example when a person confirms a statement import. Returns whether a
    job was added: never with ``AGENTS`` off, never without an active Bank agent, and never twice while one for
    the same key is waiting or running."""
    if not _enabled():
        return False
    key = key or (f"{JOB_TYPE}@import:{import_id}" if import_id else f"{JOB_TYPE}@company")
    subject = ("bank_import", str(import_id)) if import_id else (None, None)
    row = db.execute("""INSERT INTO agent_jobs(tenant_id, agent_key, job_type, subject_type, subject_id, dedupe_key,
            created_by)
        SELECT u.tenant_id, %s, %s, %s, %s, %s, %s FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
        WHERE u.tenant_id=%s AND u.role='agent' AND u.agent_key=%s AND u.status='active'
        ON CONFLICT DO NOTHING RETURNING id""",
                     (AGENT, JOB_TYPE, *subject, key, created_by, tenant_id, AGENT)).fetchone()
    return row is not None


# ------------------------------------------------------------------------------------------------ one line

def _hash(value) -> str:
    text = json.dumps(ledger.canonical(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _date(value) -> str | None:
    return value.isoformat() if value else None


def build(line, found: list[facts.Candidate]) -> tuple[dict, dict, dict]:
    """The arguments, the proposal and the evidence for one line. Ids, dates, amounts and labels only: the line's
    description and the parties' names stay in their own tables."""
    chosen, why = facts.choose(found)
    amount = f"{abs(line['signed_amount_decimal']):.2f}"
    arguments = {"bankTransactionId": str(line["id"]),
                 "recordId": chosen.record_id if chosen else None,
                 "candidateId": chosen.candidate_id if chosen else None,
                 "expectedRevision": chosen.revision if chosen else None}
    proposal = {
        "bankLine": {"id": str(line["id"]), "importId": str(line["import_id"]), "postedDate": _date(line["posted_date"]),
                     "direction": line["direction"], "amount": amount, "currency": (line["currency"] or "").strip(),
                     "hasReference": bool(line.get("reference"))},
        "match": chosen.as_dict() if chosen else None,
        "why": why,  # best, tie, no_basis or no_candidate
        "candidates": [item.as_dict() for item in found[:MAX_CANDIDATES]],
        "candidateCount": len(found),
        "postsJournal": False,
    }
    evidence = {"labels": list(facts.LABELS), "modelCalls": 0,
                "source": "services/agents/facts/bank.py (score_candidate and the exact bank rule, read only)"}
    return arguments, proposal, evidence


def _inputs(line, arguments: dict) -> dict:
    """What decide() and the bank facts read for this line."""
    return {"amount": f"{abs(line['signed_amount_decimal']):.2f}", "agent_key": AGENT,
            "currency": (line["currency"] or "").strip(), "date": _date(line["posted_date"]),
            **{key: value for key, value in arguments.items() if value is not None}}


# ------------------------------------------------------------------------------------------------ one run

def _connect():
    from database.connection import connect
    return connect()


def _policy(db, tenant_id):
    """The company's policy snapshot once per run, or None when it cannot be loaded (then every proposal is tier 3,
    as ``policy_store.evaluate`` answers)."""
    from services.agents import policy_store
    try:
        with db.transaction():
            return policy_store.snapshot(db, tenant_id)
    except Exception:  # a policy that cannot be read only ever means "a person decides"
        log.warning("BANK_SHADOW_POLICY_UNAVAILABLE tenant=%s", tenant_id, exc_info=True)
        return None


def _decide(db, tenant_id, action, inputs: dict, snapshot):
    from services.agents import policy, policy_store
    if snapshot is None:
        return policy.decide(action, {}, None)
    return policy.decide(action, policy_store.gather_facts(db, tenant_id, action, inputs, snapshot), snapshot)


def process(tenant_id, *, job: dict | None = None, connect: Callable | None = None) -> dict:
    """One run for one company: one shadow proposal for each open line that has none yet. Returns the counts."""
    from services.agents.registry import default_registry
    connect = connect or _connect
    action = default_registry().action(ACTION)
    if action is None:
        raise RuntimeError(f"{ACTION} is not registered")
    with connect() as db, db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK + str(tenant_id),))
        actor = db.execute("""SELECT u.* FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
            WHERE u.tenant_id=%s AND u.role='agent' AND u.agent_key=%s AND u.status='active'""",
                           (tenant_id, AGENT)).fetchone()
        if not actor:
            return {"proposed": 0, "already": 0, "remaining": 0, "skipped": "no_company_agent"}
        everyone = facts.open_lines(db, tenant_id)
        done = {row["subject_id"] for row in db.execute("""SELECT DISTINCT subject_id FROM agent_actions
            WHERE tenant_id=%s AND agent_key=%s AND action=%s AND mode=%s AND subject_type=%s
              AND subject_id=ANY(%s)""", (tenant_id, AGENT, ACTION, MODE, SUBJECT,
                                           [str(line["id"]) for line in everyone])).fetchall()}
        waiting = [line for line in everyone if str(line["id"]) not in done]
        batch, rest = waiting[:MAX_LINES_PER_RUN], waiting[MAX_LINES_PER_RUN:]
        if not batch:
            return {"proposed": 0, "already": len(done), "remaining": 0}
        run = db.execute("""INSERT INTO agent_runs(tenant_id, agent_key, agent_user_id, job_id, trigger_kind,
                subject_type, subject_id, mode)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                         (tenant_id, AGENT, actor["id"], job and job.get("id"), f"job:{JOB_TYPE}",
                          job and job.get("subject_type"), job and job.get("subject_id"), MODE)).fetchone()
        book = facts.load(db, tenant_id, batch, everyone)
        snapshot = _policy(db, tenant_id)
        tiers: dict[str, int] = {}
        for line in batch:
            found = facts.candidates(book, line)
            arguments, proposal, evidence = build(line, found)
            decision = _decide(db, tenant_id, action, _inputs(line, arguments), snapshot)
            ledger.append_action(
                db, dict(actor), action=ACTION, effect_class=action.effect_class, tier=decision.tier, mode=MODE,
                subject=(SUBJECT, str(line["id"])), arguments=arguments, proposal=proposal, evidence=evidence,
                lane=decision.lane, lane_owner_id=decision.lane_owner_id, reasons=decision.reasons,
                policy=decision.policy, run_id=run["id"], plan_hash=_hash(proposal))
            tiers[decision.tier] = tiers.get(decision.tier, 0) + 1
        if rest:
            queue(db, tenant_id, key=f"{JOB_TYPE}@continue:{run['id']}")
        db.execute("""UPDATE agent_runs SET status='succeeded', finished_at=%s WHERE id=%s AND tenant_id=%s""",
                   (datetime.now(UTC), run["id"], tenant_id))
    outcome = {"proposed": len(batch), "already": len(done), "remaining": len(rest), "tiers": tiers,
               "run": str(run["id"])}
    log.info("BANK_SHADOW tenant=%s proposed=%d already=%d remaining=%d", tenant_id, outcome["proposed"],
             outcome["already"], outcome["remaining"])
    return outcome


def run(job: dict) -> dict:
    """The dispatcher's entry point. With ``AGENTS`` off it reads nothing and stores nothing."""
    if not _enabled():
        log.info("BANK_SHADOW_OFF tenant=%s", job.get("tenant_id"))
        return {"proposed": 0, "already": 0, "remaining": 0, "skipped": "agents_off"}
    return process(job["tenant_id"], job=job)
