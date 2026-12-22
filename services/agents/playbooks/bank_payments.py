"""The Bank agent and the payment of a confirmed match (AG-26, docs/specs/AG-26.md).

The bank page asks for a run when a match is confirmed without its payment, or when a line is matched to several records
(``queue``). One job looks at one bank line. The payment has already left the bank; the agent only records it.

What a run does:
- lane ``bank.payment`` off, nothing left to post, a payment of the line reversed before, or a journal that could not be
  posted now: nothing is written;
- the lane in shadow: one shadow proposal;
- the lane live and every fact passed (tier 2): the agent stores ``bank.post_matched_payment`` and runs it through the
  runner as itself, which checks the plan, the caps, the stops and the lane's owner again;
- the lane live and anything else: one live tier 3 proposal, which a local admin approves or rejects. Its evidence
  (``why``) says what kept it from the lane.

The same allocations are proposed once. After the agent's action ran, failed or was rejected they stay with people. A
later allocation of the same line gets its own proposal, and names the open one it replaces.

Before it looks at the line, a run writes the pause of each match lane whose match a person has undone
(``facts/bank_payments.py``), so that people see it.
"""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from services.agents import ledger
from services.agents.facts import bank_payments as facts
from services.agents.lanes import bank_payment as lane

log = logging.getLogger(__name__)

JOB_TYPE = "bank.payment"
AGENT = "bank"
ACTION = lane.ACTION
SUBJECT = "bank_transaction"
FINISHED = ("executed", "failed", "rejected")  # after one of these, the allocations it covered stay with people
SOURCE_PAUSE_REASON = ("A person undid a match this lane had made. Its payments wait for a local admin until the lane "
                       "is restarted here.")


def _enabled() -> bool:
    from services.agents import dispatcher
    return dispatcher.enabled()


def _connect():
    from database.connection import connect
    return connect()


def queue(db, tenant_id, line_id, cause_id, created_by=None) -> bool:
    """Ask for a run for one bank line, in the caller's transaction. ``cause_id`` is the decision or allocation that
    asked: a key per line alone would lose a change made while an earlier job for the line still runs. Returns whether a
    job was added: never with ``AGENTS`` off, and never without an active Bank agent."""
    if not _enabled():
        return False
    row = db.execute("""INSERT INTO agent_jobs(tenant_id, agent_key, job_type, subject_type, subject_id, dedupe_key,
            created_by)
        SELECT u.tenant_id, %s, %s, %s, %s, %s, %s FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
        WHERE u.tenant_id=%s AND u.role='agent' AND u.agent_key=%s AND u.status='active'
        ON CONFLICT DO NOTHING RETURNING id""",
                     (AGENT, JOB_TYPE, SUBJECT, str(line_id), f"{JOB_TYPE}:{line_id}:{cause_id}", created_by,
                      tenant_id, AGENT)).fetchone()
    return row is not None


def _actor(db, tenant_id) -> dict | None:
    row = db.execute("""SELECT u.* FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
        WHERE u.tenant_id=%s AND u.role='agent' AND u.agent_key=%s AND u.status='active'""",
                     (tenant_id, AGENT)).fetchone()
    return dict(row) if row else None


def _mode(db, tenant_id) -> str:
    from services.agents import policy_store
    return (policy_store.snapshot(db, tenant_id)["lanes"].get(lane.NAME) or {}).get("mode") or "off"


# ------------------------------------------------------------------------------------------------ an undone match

def _undone_sources(db, tenant_id) -> list[str]:
    """The match lanes with a match a person has undone since the last restart, and no pause here yet."""
    used = [row["lane"] for row in db.execute("""SELECT DISTINCT a.lane FROM agent_actions a
        WHERE a.tenant_id=%s AND a.action=%s AND a.mode='live' AND a.lane IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM agent_lane_state s WHERE s.tenant_id=a.tenant_id AND s.paused
              AND s.lane=%s || a.lane)
        ORDER BY a.lane""", (tenant_id, facts.MATCH_ACTION, facts.SOURCE_PREFIX)).fetchall()]
    return [name for name in used if facts.source_suspended(db, tenant_id, name)]


def pause_undone_sources(db, tenant_id, actor) -> list[str]:
    """Write the pause of each such lane, with its audit row, as a lane's own pause is written. The facts do not wait
    for it. The stop lock, exclusive, is what every pause takes; nothing is locked when there is nothing to write."""
    from services.agents import policy_store
    if not _undone_sources(db, tenant_id):
        return []
    policy_store._stop_lock(db, tenant_id, shared=False)
    written = _undone_sources(db, tenant_id)
    for name in written:
        key = facts.source_key(name)
        db.execute("""INSERT INTO agent_lane_state(tenant_id, lane, paused, paused_reason, paused_by, paused_at,
                                                   updated_by, updated_at)
                      VALUES (%s, %s, TRUE, %s, %s, now(), %s, now())
                      ON CONFLICT (tenant_id, lane) DO UPDATE SET paused=TRUE, paused_reason=EXCLUDED.paused_reason,
                          paused_by=EXCLUDED.paused_by, paused_at=now(), updated_by=EXCLUDED.updated_by,
                          updated_at=now()""", (tenant_id, key, SOURCE_PAUSE_REASON, actor["id"], actor["id"]))
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                      VALUES (%s,%s,%s,'agent','agent_policy.paused',%s,%s)""",
                   (tenant_id, actor["id"], actor["name"], f"agent_lane_state:{key}",
                    json.dumps({"key": key, "reason": SOURCE_PAUSE_REASON})))
        log.warning("BANK_PAYMENT_SOURCE_PAUSED tenant=%s lane=%s", tenant_id, name)
    return written


# ------------------------------------------------------------------------------------------------ one line

def _lock_records(db, tenant_id, line_id):
    """The line, its settlement and its journals, in the payment route's order; then the posted journals of its bills,
    shared: a person's reversal of a bill comes wholly before the facts are read, or after the payment. Returns the
    line and the settlement, or None for either."""
    from fastapi import HTTPException
    bank = facts._routes()
    try:
        line = bank._lock_statement_line(db, tenant_id, str(line_id))
    except HTTPException:
        return None, None
    settlement = bank._existing_bank_settlement(db, line, lock=True)
    if settlement is None:
        return line, None
    db.execute("""SELECT id FROM journal_headers WHERE tenant_id=%s AND source_type='settlement' AND source_id=%s
        ORDER BY posted_at DESC, id DESC FOR UPDATE""", (tenant_id, settlement["id"])).fetchall()
    db.execute("""SELECT j.id FROM journal_headers j WHERE j.tenant_id=%s AND j.source_type='document'
          AND j.status='posted' AND j.source_id IN (SELECT r.document_id FROM settlement_allocations l
              JOIN standardised_records r ON r.id=l.record_id AND r.tenant_id=l.tenant_id
              WHERE l.tenant_id=%s AND l.settlement_id=%s)
        ORDER BY j.id FOR SHARE""", (tenant_id, tenant_id, settlement["id"])).fetchall()
    return line, settlement


def _earlier(db, tenant_id, line_id) -> list[dict]:
    """What the agent proposed for this line before, with the status of each and the allocations it covered."""
    from services.agents import runner
    rows = db.execute("""SELECT a.id, a.mode, a.plan_hash, a.proposal, ARRAY(SELECT e.event_type
                FROM agent_action_events e WHERE e.tenant_id=a.tenant_id AND e.action_id=a.id) AS events
        FROM agent_actions a WHERE a.tenant_id=%s AND a.agent_key=%s AND a.action=%s AND a.subject_type=%s
          AND a.subject_id=%s ORDER BY a.seq""", (tenant_id, AGENT, ACTION, SUBJECT, str(line_id))).fetchall()
    return [{**row, "status": runner.status_of([{"event_type": kind} for kind in row["events"]]),
             "covers": {item["id"] for item in (row["proposal"] or {}).get("allocations") or []}} for row in rows]


def pay(db, tenant_id, line_id, *, job: dict | None = None) -> dict:
    """Look at one line and act, in the caller's transaction. Locks in ``policy_store.LOCK_ORDER``, then the records."""
    from services.agents import policy_store, runner
    from services.agents.actions import bank as actions
    from services.agents.registry import default_registry
    from services.routes.accounting import routes as accounting

    action = default_registry().action(ACTION)
    if action is None or action.plan is None:
        raise RuntimeError(f"{ACTION} is not registered with a plan")
    policy_store.share_stops(db, tenant_id)
    policy_store.share_policy(db, tenant_id)
    policy_store.share_sources(db, tenant_id)
    ledger.lock(db, tenant_id)
    actor, mode = _actor(db, tenant_id), _mode(db, tenant_id)
    if actor is None:
        return {"result": "no_company_agent"}
    if mode == "off":
        return {"result": "lane_off"}
    line, settlement = _lock_records(db, tenant_id, line_id)
    if line is None:
        return {"result": "not_found"}
    pending = accounting.unposted_bank_allocations(db, tenant_id, settlement["id"]) if settlement else []
    if not pending:
        return {"result": "nothing_pending"}
    if actions._payment_reversed_before(db, tenant_id, line["id"]):
        return {"result": "reversed_before"}
    args = action.args.model_validate({"bankTransactionId": str(line["id"])})
    proposal, plan_hash = action.plan(db, actor, args)
    if not (proposal.get("journal") or {}).get("canPost"):
        return {"result": "cannot_post"}

    waiting = {str(row["id"]) for row in pending}
    earlier = _earlier(db, tenant_id, line["id"])
    if any(waiting <= row["covers"] for row in earlier if row["mode"] == "live" and row["status"] in FINISHED):
        return {"result": "already_decided"}
    if any(row["plan_hash"] == plan_hash for row in earlier if row["mode"] == "shadow" or row["status"] == "pending"):
        return {"result": "already_proposed"}

    decision = policy_store.evaluate(db, tenant_id, action, {
        "amount": f"{abs(line['signed_amount_decimal']):.2f}", "agent_key": AGENT,
        "currency": (line["currency"] or "").strip(), "date": line["posted_date"] and line["posted_date"].isoformat(),
        "bankTransactionId": str(line["id"])})
    evidence = {"why": facts.why(db, tenant_id, line["id"]), "modelCalls": 0,
                "source": "services/agents/facts/bank_payments.py",
                "replaces": [str(row["id"]) for row in earlier
                             if row["mode"] == "live" and row["status"] == "pending"]}
    stored_mode = "live" if mode == "live" else "shadow"
    run_id = db.execute("""INSERT INTO agent_runs(tenant_id, agent_key, agent_user_id, job_id, trigger_kind,
            subject_type, subject_id, mode) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (tenant_id, AGENT, actor["id"], job and job.get("id"), f"job:{JOB_TYPE}", SUBJECT,
                         str(line["id"]), stored_mode)).fetchone()["id"]

    def store(**decided):
        return ledger.append_action(
            db, actor, action=ACTION, effect_class=action.effect_class, mode=stored_mode,
            subject=(SUBJECT, str(line["id"])), arguments=ledger.canonical(args.model_dump(mode="json")),
            proposal=proposal, reasons=decision.reasons, policy=decision.policy, run_id=run_id, plan_hash=plan_hash,
            **decided)

    result = None
    if stored_mode == "live" and decision.tier == "tier2" and decision.lane == lane.NAME:
        try:
            with db.transaction():
                row = store(tier=decision.tier, lane=decision.lane, lane_owner_id=decision.lane_owner_id,
                            evidence=evidence)
                result = runner.execute_as_agent(db, actor, row["id"]).status
        except runner.RunnerRefusal as refused:  # a cap, a stop: the savepoint took the row back
            log.warning("BANK_PAYMENT_NOT_ACTED tenant=%s line=%s code=%s why=%s", tenant_id, line["id"], refused.code,
                        refused.why)
            evidence = {**evidence, "notActed": f"refused:{refused.code}"}
    if result is None:  # a person decides
        store(tier="tier3", evidence=evidence)
        result = "proposed"
    db.execute("UPDATE agent_runs SET status='succeeded', finished_at=%s WHERE id=%s AND tenant_id=%s",
               (datetime.now(UTC), run_id, tenant_id))
    return {"result": result, "run": str(run_id), "mode": stored_mode}


def run(job: dict) -> dict:
    """The dispatcher's entry point. With ``AGENTS`` off it reads nothing and stores nothing."""
    if not _enabled():
        return {"result": "agents_off"}
    tenant_id = job["tenant_id"]
    with _connect() as db, db.transaction():
        if _mode(db, tenant_id) == "off":
            return {"result": "lane_off"}
        actor = _actor(db, tenant_id)
        if actor is not None:
            pause_undone_sources(db, tenant_id, actor)
    with _connect() as db, db.transaction():
        outcome = pay(db, tenant_id, job["subject_id"], job=job)
    log.info("BANK_PAYMENT tenant=%s line=%s result=%s", tenant_id, job["subject_id"], outcome["result"])
    return outcome
