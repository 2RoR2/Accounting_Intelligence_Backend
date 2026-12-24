"""The Bank agent: shadow proposals for every open line (AG-11), and live matches inside a lane (AG-15).

Plan 5.7 and 8, phase 2; docs/specs/AG-11.md, docs/specs/AG-15.md and docs/specs/AG-25.md.

For each line of a confirmed statement that is still waiting to be matched, the agent works out:
- every open record of the line's amount, with its labels (``services/agents/facts/bank.py``);
- the record it would pick;
- the tier, lane and reasons AG-05's ``decide()`` gives under the company's policy now.

No model runs. Then one of two things happens.

**Shadow (AG-11), the default.** The agent stores one shadow proposal in the agent log (AG-03's ``agent_actions``,
mode ``shadow``), and nothing changes:
- no match is confirmed;
- no candidate is saved;
- no journal is written.

No one can run a shadow proposal: the runner refuses an agent's run, and a person's approval or rejection, with
``AGENT_ACTION_SHADOW``. The proposal is the action ``bank.confirm_match`` with the bank line as its subject. The
agent's question is which record the line pays; a line with no clear record still gets its one proposal, with no
record picked, at tier 3.

**Live (AG-15).** The agent acts only when all of these hold:
- ``decide()`` answers tier 1 or 2 through a lane registered for ``bank.confirm_match``, whichever lane that is
  (``bank.match.reference`` or ``bank.match.unique`` today). A lane is live only after a local admin switches it on, and never while the
  company is stopped or the Bank agent is paused;
- the matching rules stored a candidate for the line and record, and it is still proposed;
- the exact rule matches the pair when run again now;
- the line's reconciliation period is not completed.

``bank.match.unique`` (AG-25) is for lines the exact rule cannot match, so it has its own step in place of the stored
candidate and the exact rule: ``bank_match_unique.prepare`` works the lane's facts out again under lock and stores the
candidate. That, the action and its log row share one savepoint: a refusal or a failed action leaves none of them.

Then the agent stores a live ``bank.confirm_match`` (the AG-07 action, with its plan and plan hash), and runs it
through the runner as itself (``runner.execute_as_agent``). That checks again that the decision is a stored tier 1
or 2 decision under a policy and a lane. It confirms the match, posts no journal, and writes the ``executed`` event
in the same transaction.

The match then shows in Activity (``GET /api/agents/actions``) with its undo: an accountant or local admin reverses it
with a reason through the existing reverse-match decision (plan 5.10).

If any of the playbook's own checks fails, or the runner refuses, the line gets its shadow proposal as before. The
evidence of that proposal names the check (``notActed``).

The dispatcher finds this playbook by folder (AG-08). ``queue()`` adds a job for one company; with ``AGENTS`` off it
adds nothing, and ``run()`` returns before reading anything. A run covers every open line of the company that has no
proposal yet, up to ``MAX_LINES_PER_RUN``; the rest go to a follow-on job, so a job for one import also catches up
on any line an earlier run missed.

One proposal per line, shadow or live. A line that already has one is never proposed again. So:
- a match a person reverses is never confirmed again by the agent;
- a line proposed in shadow before a lane went live stays with the person.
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
LIVE = "live"
LIVE_SUBJECT = "reconciliation_candidate"  # the AG-07 action's own subject
# Why a line the policy would let through was not acted on (the shadow proposal's evidence, ``notActed``).
NO_STORED_CANDIDATE = "no_stored_candidate"
CANDIDATE_NOT_PROPOSED = "candidate_not_proposed"
EXACT_RULE_NOT_MET = "exact_rule_not_met"
PERIOD_COMPLETED = "reconciliation_period_completed"
FAILED = "failed:"  # and the action's error code, when its live row was rolled back with it (AG-25)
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
    """The company's policy snapshot now, or None when it cannot be loaded (then the proposal is tier 3, as
    ``policy_store.evaluate`` answers)."""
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


# ------------------------------------------------------------------------------------------------ acting (AG-15)

def runnable(decision) -> bool:
    """The policy lets the agent act: tier 1 or 2, under a policy row, through a lane registered for this action.
    Which lane does not matter here: a later match lane needs no code in this playbook."""
    from services.agents import lanes, runner
    if decision.tier not in runner.AGENT_RUNNABLE_TIERS or not decision.lane or not decision.policy:
        return False
    return any(lane.name == decision.lane for lane in lanes.for_action(ACTION))


def not_ready(db, tenant_id, line, chosen: facts.Candidate | None) -> str | None:
    """Why the agent cannot confirm this match now, or None. These are what every match lane needs, read again now:
    the matching rules' own candidate (which the action confirms), still proposed; the exact rule matching the pair
    when run now (a candidate a person added by hand, under any name, is never confirmed by the agent); and the
    line's reconciliation period not completed (the database's own test, ``bank_period_completed``)."""
    if chosen is None or chosen.candidate_id is None:
        return NO_STORED_CANDIDATE
    stored = db.execute("""SELECT status FROM reconciliation_candidates
        WHERE id=%s AND tenant_id=%s AND bank_transaction_id=%s AND record_id=%s""",
                        (chosen.candidate_id, tenant_id, line["id"], chosen.record_id)).fetchone()
    if not stored or stored["status"] != "proposed":
        return CANDIDATE_NOT_PROPOSED
    # The AG-11 facts module's read-only run of the bank routes' exact rule (amount, currency, direction and
    # reference: _eligible_records and _matching_records), for this one line, now.
    if (str(line["id"]), chosen.record_id) not in facts._exact(db, tenant_id, [line]):
        return EXACT_RULE_NOT_MET
    if db.execute("SELECT bank_period_completed(%s, %s, %s) AS done",
                  (tenant_id, line["import_id"], line["posted_date"])).fetchone()["done"]:
        return PERIOD_COMPLETED
    return None


def act(db, actor, action, chosen: facts.Candidate, decision, evidence: dict, run_id):
    """Store the live ``bank.confirm_match`` with its plan and run it as the agent. Returns the runner's outcome."""
    from services.agents import runner
    args = action.args.model_validate({"candidateId": chosen.candidate_id, "expectedRevision": chosen.revision})
    proposal, plan_hash = action.plan(db, actor, args)
    row = ledger.append_action(
        db, actor, action=ACTION, effect_class=action.effect_class, tier=decision.tier, mode=LIVE,
        subject=(action.subject_type or LIVE_SUBJECT, str(action.subject(args))),
        arguments=ledger.canonical(args.model_dump(mode="json")), proposal=proposal, evidence=evidence,
        lane=decision.lane, lane_owner_id=decision.lane_owner_id, reasons=decision.reasons, policy=decision.policy,
        run_id=run_id, plan_hash=plan_hash)
    return runner.execute_as_agent(db, actor, row["id"])


class _Failed(Exception):
    """The action of a ``bank.match.unique`` line failed: its savepoint, with the candidate it stored, rolls back."""


def _try_to_act(db, tenant_id, actor, action, line, chosen, decision, proposal: dict, evidence: dict, run_id):
    """Act on one line if the policy and the checks allow it. Returns (outcome or None, why not or None). A refusal
    or an argument the action does not accept writes nothing (its savepoint rolls back)."""
    from pydantic import ValidationError

    from services.agents import runner
    from services.agents.facts import bank_unique
    from services.agents.lanes import bank_match_unique
    if not runnable(decision):
        return None, None
    unique = decision.lane == bank_match_unique.NAME
    why = None if unique else not_ready(db, tenant_id, line, chosen)
    if why is not None:
        return None, why
    live_evidence = {**evidence, "bankLine": proposal["bankLine"], "match": proposal["match"], "why": proposal["why"],
                     "candidateCount": proposal["candidateCount"],
                     "checks": {"storedCandidate": True, "exactRuleNow": True, "reconciliationPeriodOpen": True}}
    try:
        with db.transaction():
            if unique:
                chosen = bank_match_unique.prepare(db, tenant_id, line, chosen)
                live_evidence |= {"match": chosen.as_dict(), "thresholds": bank_unique.thresholds(), "checks": {
                    "factsUnderLock": True, "storedCandidate": True, "reconciliationPeriodOpen": True}}
            outcome = act(db, actor, action, chosen, decision, live_evidence, run_id)
            if unique and outcome.status != "executed":
                raise _Failed(outcome.error_code or outcome.status)
            return outcome, None
    except bank_match_unique.NotReady as not_now:
        return None, not_now.why
    except _Failed as failed:
        log.warning("BANK_AGENT_ACTION_FAILED tenant=%s line=%s code=%s", tenant_id, line["id"], failed)
        return None, f"{FAILED}{failed}"
    except runner.RunnerRefusal as refused:
        log.warning("BANK_AGENT_NOT_ACTED tenant=%s line=%s code=%s why=%s", tenant_id, line["id"], refused.code,
                    refused.why)
        return None, f"refused:{refused.code}"
    except ValidationError:
        return None, "refused:arguments"


def _begin(db, tenant_id):
    """What each transaction of a run takes first, in ``policy_store.LOCK_ORDER``: the stops (taken only when a line is
    confirmed, they would come after the log's lock), then the company's run lock."""
    from services.agents import policy_store
    policy_store.share_stops(db, tenant_id)
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK + str(tenant_id),))


def _done(db, tenant_id, ids: list[str]) -> set[str]:
    """Which of these lines have their one proposal: a shadow proposal the agent stored (subject: the line) or a live
    confirmation of one of the line's candidates (subject: the candidate), whatever became of either since."""
    return {row["line_id"] for row in db.execute("""
        SELECT subject_id AS line_id FROM agent_actions
        WHERE tenant_id=%s AND agent_key=%s AND action=%s AND mode=%s AND subject_type=%s AND subject_id=ANY(%s)
        UNION
        SELECT c.bank_transaction_id::text FROM agent_actions a
        JOIN reconciliation_candidates c ON c.tenant_id=a.tenant_id AND c.id::text=a.subject_id
        WHERE a.tenant_id=%s AND a.agent_key=%s AND a.action=%s AND a.mode=%s AND a.subject_type=%s
          AND c.bank_transaction_id::text=ANY(%s)""",
                                            (tenant_id, AGENT, ACTION, MODE, SUBJECT, ids,
                                             tenant_id, AGENT, ACTION, LIVE, LIVE_SUBJECT, ids)).fetchall()}


def _one_line(db, tenant_id, agent, action, book, line, run_id):
    """One line, in its own transaction. Returns (decision, the runner's outcome or None, why not or None), or None when
    a person, or another run, has dealt with the line since this run read it."""
    if _done(db, tenant_id, [str(line["id"])]) or not facts.open_lines(db, tenant_id, line["id"]):
        return None
    found = facts.candidates(book, line)
    arguments, proposal, evidence = build(line, found)
    # The policy, its stops and its usage are read for every line: any of them may have changed since the last one.
    decision = _decide(db, tenant_id, action, _inputs(line, arguments), _policy(db, tenant_id))
    chosen = next((item for item in found if item.record_id == arguments["recordId"]), None)
    done_live, why_not = _try_to_act(db, tenant_id, agent, action, line, chosen, decision, proposal, evidence, run_id)
    if done_live is None:
        ledger.append_action(
            db, agent, action=ACTION, effect_class=action.effect_class, tier=decision.tier, mode=MODE,
            subject=(SUBJECT, str(line["id"])), arguments=arguments, proposal=proposal,
            evidence={**evidence, "notActed": why_not} if why_not else evidence,
            lane=decision.lane, lane_owner_id=decision.lane_owner_id, reasons=decision.reasons,
            policy=decision.policy, run_id=run_id, plan_hash=_hash(proposal))
    return decision, done_live, why_not


def _finish(db, tenant_id, run_id, status: str, acted: int, error: str | None = None) -> None:
    db.execute("""UPDATE agent_runs SET status=%s, finished_at=%s, mode=%s, error_code=%s
        WHERE id=%s AND tenant_id=%s""",
               (status, datetime.now(UTC), LIVE if acted else MODE, error, run_id, tenant_id))


def process(tenant_id, *, job: dict | None = None, connect: Callable | None = None) -> dict:
    """One run for one company: one shadow proposal for each open line that has none yet. Returns the counts.

    Each line is its own transaction (FIXES-17A2). In one transaction the run kept the rows of every line it had
    confirmed while it went on to the next, and could deadlock with a person confirming a match; a stop waited for the
    whole run. A run that breaks keeps the lines it finished, and the next run takes the rest."""
    from services.agents.registry import default_registry
    connect = connect or _connect
    action = default_registry().action(ACTION)
    if action is None:
        raise RuntimeError(f"{ACTION} is not registered")
    with connect() as db:
        with db.transaction():
            _begin(db, tenant_id)
            actor = db.execute("""SELECT u.* FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
                WHERE u.tenant_id=%s AND u.role='agent' AND u.agent_key=%s AND u.status='active'""",
                               (tenant_id, AGENT)).fetchone()
            if not actor:
                return {"proposed": 0, "already": 0, "remaining": 0, "confirmed": 0, "failed": 0,
                        "skipped": "no_company_agent"}
            everyone = facts.open_lines(db, tenant_id)
            done = _done(db, tenant_id, [str(line["id"]) for line in everyone])
            waiting = [line for line in everyone if str(line["id"]) not in done]
            batch, rest = waiting[:MAX_LINES_PER_RUN], waiting[MAX_LINES_PER_RUN:]
            if job and job.get("id"):  # an earlier try of this job that the process did not live to finish
                db.execute("""UPDATE agent_runs SET status='failed', finished_at=now(), error_code='interrupted'
                    WHERE tenant_id=%s AND agent_key=%s AND job_id=%s AND status='running'""",
                           (tenant_id, AGENT, job["id"]))
            if not batch:
                return {"proposed": 0, "already": len(done), "remaining": 0, "confirmed": 0, "failed": 0}
            run = db.execute("""INSERT INTO agent_runs(tenant_id, agent_key, agent_user_id, job_id, trigger_kind,
                    subject_type, subject_id, mode)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                             (tenant_id, AGENT, actor["id"], job and job.get("id"), f"job:{JOB_TYPE}",
                              job and job.get("subject_type"), job and job.get("subject_id"), MODE)).fetchone()
            book = facts.load(db, tenant_id, batch, everyone)
        tiers: dict[str, int] = {}
        proposed = executed = failed = 0
        try:
            for line in batch:
                with db.transaction():
                    _begin(db, tenant_id)
                    result = _one_line(db, tenant_id, dict(actor), action, book, line, run["id"])
                if result is None:
                    continue
                decision, done_live, why_not = result
                tiers[decision.tier] = tiers.get(decision.tier, 0) + 1
                if done_live is None:
                    proposed += 1
                    failed += bool(why_not and why_not.startswith(FAILED))
                elif done_live.status == "executed":
                    executed += 1
                else:
                    failed += 1
            with db.transaction():
                if rest:
                    queue(db, tenant_id, key=f"{JOB_TYPE}@continue:{run['id']}")
                _finish(db, tenant_id, run["id"], "succeeded", sum(tiers.values()) - proposed)
        except Exception as error:
            if not db.broken:  # else the row stays "running" until the job's next try closes it
                with db.transaction():
                    _finish(db, tenant_id, run["id"], "failed", sum(tiers.values()) - proposed,
                            type(error).__name__[:100])
            raise
    outcome = {"proposed": proposed, "already": len(done), "remaining": len(rest), "tiers": tiers,
               "confirmed": executed, "failed": failed, "run": str(run["id"])}
    log.info("BANK_AGENT tenant=%s proposed=%d confirmed=%d failed=%d already=%d remaining=%d", tenant_id,
             outcome["proposed"], outcome["confirmed"], outcome["failed"], outcome["already"], outcome["remaining"])
    return outcome


def run(job: dict) -> dict:
    """The dispatcher's entry point. With ``AGENTS`` off it reads nothing and stores nothing."""
    if not _enabled():
        log.info("BANK_SHADOW_OFF tenant=%s", job.get("tenant_id"))
        return {"proposed": 0, "already": 0, "remaining": 0, "confirmed": 0, "failed": 0, "skipped": "agents_off"}
    return process(job["tenant_id"], job=job)
