"""The daily batch, reviewed by risk: tier 2's "person on the loop" (plan 4.5 item 6, 5.9, 5.10; AG-17,
docs/specs/AG-17.md).

Each company day (Asia/Kuala_Lumpur) on which agents ran tier 2 actions live gets one ``agent_review_batches`` row,
prepared once that day is over. It lists every item, each in one of three parts:

1. ``risk``: picked by the rules of ``services/agents/facts/batches.py``;
2. ``random``: a sample of the rest, drawn by the Controls agent. Per lane the draw takes ``ceil(n / k)`` items, where
   k is the lane's rate (its start rate while the lane is in its first live items, then ``sampleOneIn``) and never
   more than the platform floor ``sampleFloorOneIn``. The seed is stored on the batch, and each drawn or picked item
   gets a ``sampled`` event in the agent log, written by the Controls agent;
3. ``rest``: not selected, listed with totals. Any item can still be opened and flagged.

A reviewer (an accountant or a local admin) marks items fine or flags them, then closes the batch once every item of
parts 1 and 2 is marked. A mark is a ``reviewed`` or ``flagged`` event by that person. A flag:

- puts the lane on full review: its next 20 items, run after the flag, are all picked (``agent_lane_state``);
- steps the supplier down (AG-12 reads the person's ``flagged`` event, ``services/agents/levels.py``);
- for an item that posted a journal, makes a reversal request: a ``journal.reverse`` proposal by the Controls agent
  (``services/agents/actions/journals.py``), tier 3 by the never list, which only a local admin can approve. It runs
  the existing reversal as that admin.

Two reversals in 30 days of journals one lane posted pause that lane until a local admin restarts it. Reversals before
the lane's last restart are not counted again. A batch still open after the company's lapse (2 working days by
default) stops tier 2: ``policy_store.batch_state`` reports it overdue and ``policy.decide`` answers tier 3; a day
with no batch at all stops it too, from 12:00 noon on the next calendar day (AG-26). The close check "Agent postings reviewed" blocks period sign-off while a batch in
the period is open or missing (``services/close/checks.py``).

Every query filters by the company. A refusal is a ``BatchRefusal`` with a status, a reason code and a message.
"""
from __future__ import annotations

import json
import logging
import math
import random
import secrets
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal

from services.agents import ledger, policy, policy_store
from services.agents.facts import batches as facts
from services.agents.principals import agent_actor

log = logging.getLogger(__name__)

CONTROLS = "controls"
REVIEW_ROLES = frozenset({"local_admin", "accountant"})
VERDICTS = ("fine", "flagged")
PARTS = ("risk", "random", "rest")
FULL_REVIEW_ITEMS = 20  # 5.9: a flag puts the lane on full review for its next 20 items
REVERSALS_TO_PAUSE = 2  # 5.9: two reversals in 30 days in one lane pause it
REVERSAL_WINDOW = timedelta(days=30)
REVERSAL_PAUSE_REASON = "Two reversals in 30 days in this lane (AG-17). A local admin restarts it."
LOCK_PREFIX = "agent_batch:"
REASON_MAX = 500


class BatchRefusal(Exception):
    def __init__(self, status: int, code: str, message: str, why: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.why = status, code, message, why


def _lock(db, tenant_id) -> None:
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK_PREFIX + str(tenant_id),))


def _now(db, at=None) -> datetime:
    return db.execute("SELECT COALESCE(%s::timestamptz, now()) AS now", (at,)).fetchone()["now"]


def _today(db, at=None) -> date:
    return db.execute("SELECT (COALESCE(%s::timestamptz, now()) AT TIME ZONE %s)::date AS today",
                      (at, policy_store.ZONE)).fetchone()["today"]


def _day_end(db, day: date) -> datetime:
    return db.execute("SELECT ((%s::date + 1)::timestamp AT TIME ZONE %s) - interval '1 microsecond' AS at",
                      (day, policy_store.ZONE)).fetchone()["at"]


# ------------------------------------------------------------------------------------------------ the sample rate

def start_figures(lane, settings: Mapping) -> tuple[int, int]:
    """(rate while the lane is new, how many items count as new), from the company's settings."""
    if lane is not None and lane.start_sample == "small_receipt":
        return int(settings["smallReceiptSampleOneIn"]), int(settings["smallReceiptItems"])
    return int(settings["newLaneSampleOneIn"]), int(settings["newLaneItems"])


def sample_one_in(lane, settings: Mapping, platform: Mapping, *, new: bool) -> int:
    """The 1-in-k rate of the random draw for one lane: the lane's figure, never fewer checks than the platform floor."""
    rate = start_figures(lane, settings)[0] if new else int(settings["sampleOneIn"])
    return max(1, min(rate, int(platform["sampleFloorOneIn"])))


def draw(items: list, one_in: int, seed: str, key: str) -> list:
    """``ceil(n / one_in)`` of the items, chosen by a generator seeded with the batch seed and the group's key."""
    if not items:
        return []
    count = math.ceil(len(items) / one_in)
    chooser = random.Random(f"{seed}:{key}")  # a recorded, reproducible audit sample, not a secret
    return sorted(chooser.sample(items, count), key=lambda item: item.seq)


# ------------------------------------------------------------------------------------------------ full review

def _full_review_state(db, tenant_id) -> dict[str, dict]:
    """Lanes on full review: how many items remain, and since when (the latest person's flag in that lane)."""
    rows = db.execute("""SELECT s.lane, s.full_review_remaining,
            (SELECT max(e.created_at) FROM agent_action_events e
             JOIN agent_actions a ON a.id = e.action_id AND a.tenant_id = e.tenant_id
             WHERE e.tenant_id = s.tenant_id AND a.lane = s.lane AND e.event_type = 'flagged'
               AND e.actor_role IN ('local_admin', 'accountant')) AS since
        FROM agent_lane_state s WHERE s.tenant_id = %s AND s.full_review_remaining > 0""", (tenant_id,)).fetchall()
    return {row["lane"]: {"remaining": row["full_review_remaining"], "since": row["since"]} for row in rows}


def _set_full_review(db, person: Mapping, tenant_id, lane: str, reason: str) -> None:
    db.execute("""INSERT INTO agent_lane_state(tenant_id, lane, full_review_remaining, full_review_reason, updated_by,
                                               updated_at)
                  VALUES (%s, %s, %s, %s, %s, now())
                  ON CONFLICT (tenant_id, lane) DO UPDATE
                  SET full_review_remaining = GREATEST(agent_lane_state.full_review_remaining,
                                                       EXCLUDED.full_review_remaining),
                      full_review_reason = EXCLUDED.full_review_reason, updated_by = EXCLUDED.updated_by,
                      updated_at = now()""",
               (tenant_id, lane, FULL_REVIEW_ITEMS, reason[:2000], person["id"]))


# ------------------------------------------------------------------------------------------------ preparing

def _days_to_prepare(db, tenant_id, today: date) -> list[date]:
    rows = db.execute("""SELECT DISTINCT (e.created_at AT TIME ZONE %(zone)s)::date AS day
        FROM agent_action_events e JOIN agent_actions a ON a.id = e.action_id AND a.tenant_id = e.tenant_id
        WHERE e.tenant_id = %(tenant)s AND e.event_type = 'executed' AND a.tier = 'tier2' AND a.mode = 'live'
          AND (e.created_at AT TIME ZONE %(zone)s)::date < %(today)s
          AND NOT EXISTS (SELECT 1 FROM agent_review_batches b
                          WHERE b.tenant_id = %(tenant)s AND b.batch_date = (e.created_at AT TIME ZONE %(zone)s)::date)
        ORDER BY day""", {"zone": policy_store.ZONE, "tenant": tenant_id, "today": today}).fetchall()
    return [row["day"] for row in rows]


def prepare(db, tenant_id, *, at=None, seed: str | None = None) -> list[dict]:
    """Prepare the batch of every finished day that has tier 2 items and no batch yet; check the reversal pauses.
    Returns the batches prepared now. Safe to run again: a day's batch is made once."""
    _lock(db, tenant_id)
    snap = policy_store.snapshot(db, tenant_id)  # PolicyUnavailable: nothing is prepared, so tier 2 stays stopped
    made = [build(db, tenant_id, day, snap, seed=seed) for day in _days_to_prepare(db, tenant_id, _today(db, at))]
    pause_after_reversals(db, tenant_id, at=at)
    return made


def build(db, tenant_id, day: date, snap: Mapping, *, seed: str | None = None) -> dict:
    """Make one day's batch: the three parts, the draw and the ``sampled`` events. The caller holds the lock."""
    existing = db.execute("SELECT * FROM agent_review_batches WHERE tenant_id=%s AND batch_date=%s",
                          (tenant_id, day)).fetchone()
    if existing:
        return dict(existing)
    settings, platform, definitions = snap["settings"], snap["platform"], snap["definitions"]
    everything = facts.history(db, tenant_id, _day_end(db, day))
    items = [item for item in everything if item.day == day]
    start_items = {name: start_figures(lane, settings)[1] for name, lane in definitions.items()}
    default_start = int(settings["newLaneItems"])
    new_matches = frozenset(facts.new_lane_matches(db, tenant_id, start_items, default_start))
    reviews = _full_review_state(db, tenant_id)
    used_full_review: dict[str, int] = {}
    seed = seed or secrets.token_hex(16)

    risk: dict[str, list[str]] = {}
    rest: dict[tuple[str, bool], list] = {}
    for item in items:
        lane_key = item.lane or ""
        lane = definitions.get(lane_key)
        limit = None
        if lane is not None and lane.limit:
            limit = policy.money(settings["amountLimit" if lane.limit == "amount" else "smallItemsLimit"])
        review = reviews.get(lane_key)
        on_full_review = bool(review and (review["since"] is None or item.executed_at > review["since"])
                              and used_full_review.get(lane_key, 0) < review["remaining"])
        if on_full_review:
            used_full_review[lane_key] = used_full_review.get(lane_key, 0) + 1
        start = start_items.get(lane_key, default_start)
        rules = facts.risk_rules(item, facts.RuleContext(lane=lane, limit=limit, start_items=start,
                                                         full_review=on_full_review, new_matches=new_matches))
        if rules:
            risk[item.action_id] = rules
        else:
            new = item.lane_position <= start
            rest.setdefault((lane_key, new), []).append(item)

    drawn: dict[str, int] = {}
    groups: list[dict] = []
    for (lane_name, new), group in sorted(rest.items()):
        one_in = sample_one_in(definitions.get(lane_name), settings, platform, new=new)
        key = f"{lane_name}:{'new' if new else 'settled'}:{one_in}"
        chosen = draw(group, one_in, seed, key)
        for item in chosen:
            drawn[item.action_id] = one_in
        groups.append({"lane": lane_name, "newLane": new, "oneIn": one_in, "items": len(group),
                       "drawn": len(chosen), "platformFloorOneIn": int(platform["sampleFloorOneIn"])})

    selection = []
    for item in items:
        picked = risk.get(item.action_id)
        part = "risk" if picked else ("random" if item.action_id in drawn else "rest")
        selection.append({**item.json(), "part": part, "rules": picked or [],
                          **({"oneIn": drawn[item.action_id]} if part == "random" else {}),
                          "verdict": None, "reviewedBy": None, "reviewedAt": None, "reason": None,
                          "reversalActionId": None})
    total = sum((item.amount or Decimal("0.00") for item in items), Decimal("0.00"))
    counts = {"posted": len(items), "risk": len(risk), "random": len(drawn),
              "rest": len(items) - len(risk) - len(drawn), "value": policy.money_text(total),
              "selectedOverPosted": round((len(risk) + len(drawn)) / len(items), 4) if items else 0,
              "draw": groups, "drawnBy": CONTROLS, "fine": 0, "flagged": 0, "firstDecisionAt": None,
              "reviewSeconds": None}
    row = db.execute("""INSERT INTO agent_review_batches(tenant_id, batch_date, status, counts, selection, draw_seed)
                        VALUES (%s, %s, 'open', %s::jsonb, %s::jsonb, %s) RETURNING *""",
                     (tenant_id, day, json.dumps(counts), json.dumps(selection), seed)).fetchone()
    controls = agent_actor(db, tenant_id, CONTROLS)
    for entry in selection:
        if entry["part"] == "rest":
            continue
        detail = {"batchId": str(row["id"]), "batchDate": day.isoformat(), "part": entry["part"],
                  "rules": entry["rules"]}
        if entry["part"] == "random":
            detail.update(seed=seed, oneIn=entry["oneIn"])
        ledger.append_event(db, controls, action_id=entry["actionId"], event_type="sampled", detail=detail)
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                  VALUES (%s,%s,%s,'agent','agent_batch.prepared',%s,%s)""",
               (tenant_id, controls["id"], controls["name"], f"agent_review_batches:{row['id']}",
                json.dumps({"date": day.isoformat(), "seed": seed, "posted": counts["posted"],
                            "risk": counts["risk"], "random": counts["random"], "draw": groups})))
    for lane_name, used in used_full_review.items():
        db.execute("""UPDATE agent_lane_state SET full_review_remaining = GREATEST(full_review_remaining - %s, 0),
                          updated_by = %s, updated_at = now() WHERE tenant_id = %s AND lane = %s""",
                   (used, controls["id"], tenant_id, lane_name))
    return dict(row)


# ------------------------------------------------------------------------------------------------ reading

def _batch(db, tenant_id, batch_id, *, lock: bool = False) -> dict:
    row = db.execute(f"SELECT * FROM agent_review_batches WHERE id=%s AND tenant_id=%s{' FOR UPDATE' if lock else ''}",
                     (batch_id, tenant_id)).fetchone()
    if not row:
        raise BatchRefusal(404, "AGENT_BATCH_NOT_FOUND", "This batch was not found.", why="no_batch_in_company")
    return dict(row)


def _time(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def summary(row: Mapping, overdue_days: set[str] | frozenset = frozenset()) -> dict:
    return {"id": str(row["id"]), "date": row["batch_date"].isoformat(), "status": row["status"],
            "counts": row["counts"], "drawSeed": row["draw_seed"], "createdAt": _time(row["created_at"]),
            "closedAt": _time(row["closed_at"]), "closedBy": str(row["closed_by"]) if row["closed_by"] else None,
            "overdue": row["status"] == "open" and row["batch_date"].isoformat() in overdue_days}


def _settings(db, tenant_id) -> dict:
    row = policy_store.active_company(db, tenant_id)
    return policy_store.settings_from(row["settings"]) if row else dict(policy_store.DEFAULT_SETTINGS)


def _overdue_days(db, tenant_id) -> set[str]:
    settings = _settings(db, tenant_id)
    today = _today(db)
    rows = db.execute("SELECT batch_date FROM agent_review_batches WHERE tenant_id=%s AND status='open'",
                      (tenant_id,)).fetchall()
    return {row["batch_date"].isoformat() for row in rows
            if policy_store.working_days_after(row["batch_date"], today) >= int(settings["reviewLapseDays"])}


def list_batches(db, tenant_id, status: str | None = None, limit: int = 60) -> dict:
    rows = db.execute("""SELECT * FROM agent_review_batches WHERE tenant_id=%s AND (%s::text IS NULL OR status=%s::text)
                         ORDER BY batch_date DESC LIMIT %s""", (tenant_id, status, status, limit)).fetchall()
    overdue = _overdue_days(db, tenant_id)
    state = policy_store.batch_state(db, tenant_id, int(_settings(db, tenant_id)["reviewLapseDays"]))
    return {"items": [summary(row, overdue) for row in rows], "missing": state["missing"],
            "overdue": state["overdue"], "unreviewedDays": state["unreviewedDays"]}


def view(db, tenant_id, batch_id) -> dict:
    """One batch in its three parts. The rest is one collapsed list with totals."""
    row = _batch(db, tenant_id, batch_id)
    selection = row["selection"] or []
    rest = [entry for entry in selection if entry["part"] == "rest"]
    value = sum((policy.money(entry["amount"]) or Decimal("0.00") for entry in rest), Decimal("0.00"))
    return {**summary(row, _overdue_days(db, tenant_id)),
            "picked": [entry for entry in selection if entry["part"] == "risk"],
            "sample": [entry for entry in selection if entry["part"] == "random"],
            "notSelected": {"items": len(rest), "value": policy.money_text(value), "list": rest},
            "toMark": sum(1 for entry in selection if entry["part"] != "rest" and not entry["verdict"])}


# ------------------------------------------------------------------------------------------------ reviewing

def _person(person: Mapping) -> None:
    if person.get("role") not in REVIEW_ROLES or not person.get("id"):
        raise BatchRefusal(403, "AGENT_BATCH_ROLE", "Only an accountant or a local admin reviews the batch.",
                           why=f"role:{person.get('role')}")


def _reversal_request(db, tenant_id, entry: Mapping, reason: str, batch_date: str) -> str | None:
    """A ``journal.reverse`` proposal by the Controls agent for a flagged item that posted a journal still posted."""
    from services.agents import runner
    journal = entry.get("journalId")
    if not journal:
        return None
    row = db.execute("""SELECT status FROM journal_headers WHERE id=%s AND tenant_id=%s""",
                     (journal, tenant_id)).fetchone()
    if not row or row["status"] != "posted":
        return None
    controls = agent_actor(db, tenant_id, CONTROLS)
    text = f"Flagged in the daily batch of {batch_date}: {reason}"[:REASON_MAX]
    proposal = runner.propose(db, controls, "journal.reverse",
                              {"journalId": journal, "flaggedActionId": entry["actionId"], "reason": text},
                              evidence={"batchDate": batch_date, "flaggedActionId": entry["actionId"]})
    return str(proposal["id"])


def mark(db, person: Mapping, tenant_id, batch_id, action_id, verdict: str, reason: str | None = None) -> dict:
    """Mark one item of an open batch fine or flagged. A fine item may still be flagged later; a flag is final."""
    _person(person)
    if verdict not in VERDICTS:
        raise BatchRefusal(422, "AGENT_BATCH_VERDICT", "Mark the item fine or flagged.", why=f"verdict:{verdict}")
    reason = (reason or "").strip()
    if verdict == "flagged" and not reason:
        raise BatchRefusal(422, "AGENT_BATCH_REASON_REQUIRED", "Say what is wrong with the item.",
                           why="flag_without_reason")
    if len(reason) > REASON_MAX:
        raise BatchRefusal(422, "AGENT_BATCH_REASON_REQUIRED", f"A reason is at most {REASON_MAX} characters.",
                           why="reason_too_long")
    _lock(db, tenant_id)
    row = _batch(db, tenant_id, batch_id, lock=True)
    if row["status"] != "open":
        raise BatchRefusal(409, "AGENT_BATCH_CLOSED", "This batch is closed.", why="batch_closed")
    selection = row["selection"] or []
    entry = next((item for item in selection if item["actionId"] == str(action_id)), None)
    if entry is None:
        raise BatchRefusal(404, "AGENT_BATCH_ITEM_NOT_FOUND", "This item is not in the batch.", why="no_item")
    if entry["verdict"] == "flagged" or entry["verdict"] == verdict:
        raise BatchRefusal(409, "AGENT_BATCH_ITEM_DECIDED", "This item is already marked.",
                           why=f"verdict:{entry['verdict']}")
    detail = {"batchId": str(row["id"]), "batchDate": row["batch_date"].isoformat(), "part": entry["part"]}
    if verdict == "fine":
        ledger.append_event(db, person, action_id=entry["actionId"], event_type="reviewed",
                            detail={**detail, "verdict": "fine"})
    else:
        ledger.append_event(db, person, action_id=entry["actionId"], event_type="flagged", reason=reason,
                            detail={**detail, "verdict": "flagged"})
        if entry.get("lane"):
            _set_full_review(db, person, tenant_id, entry["lane"],
                             f"Flagged in the daily batch of {detail['batchDate']} (action {entry['actionId']}).")
        entry["reversalActionId"] = _reversal_request(db, tenant_id, entry, reason, detail["batchDate"])
    now = _now(db)
    previous = entry["verdict"]
    entry.update(verdict=verdict, reviewedBy=str(person["id"]), reviewedAt=now.isoformat(),
                 reason=reason or None)
    counts = dict(row["counts"] or {})
    if previous:
        counts[previous] = max(0, int(counts.get(previous) or 0) - 1)
    counts[verdict] = int(counts.get(verdict) or 0) + 1
    counts["firstDecisionAt"] = counts.get("firstDecisionAt") or now.isoformat()
    db.execute("""UPDATE agent_review_batches SET selection=%s::jsonb, counts=%s::jsonb,
                      reviewer_id=COALESCE(reviewer_id, %s) WHERE id=%s AND tenant_id=%s""",
               (json.dumps(selection), json.dumps(counts), person["id"], row["id"], tenant_id))
    return {"item": entry, "batch": view(db, tenant_id, batch_id)}


def close(db, person: Mapping, tenant_id, batch_id) -> dict:
    """Close the batch once every picked and sampled item is marked."""
    _person(person)
    _lock(db, tenant_id)
    row = _batch(db, tenant_id, batch_id, lock=True)
    if row["status"] != "open":
        raise BatchRefusal(409, "AGENT_BATCH_CLOSED", "This batch is already closed.", why="batch_closed")
    waiting = [entry["actionId"] for entry in row["selection"] or [] if entry["part"] != "rest" and not entry["verdict"]]
    if waiting:
        raise BatchRefusal(409, "AGENT_BATCH_UNMARKED", f"Mark the {len(waiting)} remaining selected item(s) first.",
                           why=f"unmarked:{len(waiting)}")
    now = _now(db)
    counts = dict(row["counts"] or {})
    started = counts.get("firstDecisionAt")
    counts["reviewSeconds"] = (round((now - datetime.fromisoformat(started)).total_seconds())
                               if started else 0)
    db.execute("""UPDATE agent_review_batches SET status='closed', closed_at=%s, closed_by=%s,
                      reviewer_id=COALESCE(reviewer_id, %s), counts=%s::jsonb WHERE id=%s AND tenant_id=%s""",
               (now, person["id"], person["id"], json.dumps(counts), row["id"], tenant_id))
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                  VALUES (%s,%s,%s,%s,'agent_batch.closed',%s,%s)""",
               (tenant_id, person["id"], person.get("name") or "Workspace user", person["role"],
                f"agent_review_batches:{row['id']}",
                json.dumps({"date": row["batch_date"].isoformat(), "flagged": counts.get("flagged", 0),
                            "fine": counts.get("fine", 0), "reviewSeconds": counts["reviewSeconds"]})))
    return view(db, tenant_id, batch_id)


# ------------------------------------------------------------------------------------------------ reversal pauses

def _last_restart(db, tenant_id, lane: str):
    row = db.execute("""SELECT max(created_at) AS at FROM audit_logs WHERE tenant_id=%s AND action='agent_policy.resumed'
                        AND resource=%s""", (tenant_id, f"agent_lane_state:{lane}")).fetchone()
    return row["at"] if row else None


def lane_reversals(db, tenant_id, *, at=None) -> dict[str, int]:
    """Per lane: reversals in the last 30 days of journals its agents posted, after the lane's last restart."""
    now = _now(db, at)
    rows = db.execute(f"""SELECT a.lane, rv.id, rv.created_at FROM agent_action_events e
        JOIN agent_actions a ON a.id = e.action_id AND a.tenant_id = e.tenant_id
        JOIN journal_headers rv ON rv.tenant_id = e.tenant_id AND rv.source_type = 'reversal'
             AND e.detail->'result'->>'journalId' ~ '{facts.UUID_TEXT}'
             AND rv.reversed_journal_id = (e.detail->'result'->>'journalId')::uuid
        WHERE e.tenant_id = %s AND e.event_type = 'executed' AND a.mode = 'live' AND a.lane IS NOT NULL
          AND rv.created_at > %s AND rv.created_at <= %s""",
                      (tenant_id, now - REVERSAL_WINDOW, now)).fetchall()
    restarts: dict[str, datetime | None] = {}
    found: dict[str, set] = {}
    for row in rows:
        if row["lane"] not in restarts:
            restarts[row["lane"]] = _last_restart(db, tenant_id, row["lane"])
        since = restarts[row["lane"]]
        if since is None or row["created_at"] > since:
            found.setdefault(row["lane"], set()).add(row["id"])
    return {lane: len(ids) for lane, ids in found.items()}


def _pause_lane(db, tenant_id, lane: str, reversals: int) -> bool:
    controls = agent_actor(db, tenant_id, CONTROLS)
    # The agent log's lock before the lane's row (AG-16): a run holds it from before it reads the lane until it
    # commits, so the pause waits for a run in progress, and a run that starts later reads the pause.
    ledger.lock(db, tenant_id)
    current = db.execute("SELECT paused FROM agent_lane_state WHERE tenant_id=%s AND lane=%s FOR UPDATE",
                         (tenant_id, lane)).fetchone()
    if current and current["paused"]:
        return False
    db.execute("""INSERT INTO agent_lane_state(tenant_id, lane, paused, paused_reason, paused_by, paused_at,
                                               updated_by, updated_at)
                  VALUES (%s, %s, TRUE, %s, %s, now(), %s, now())
                  ON CONFLICT (tenant_id, lane) DO UPDATE SET paused=TRUE, paused_reason=EXCLUDED.paused_reason,
                      paused_by=EXCLUDED.paused_by, paused_at=now(), updated_by=EXCLUDED.updated_by, updated_at=now()""",
               (tenant_id, lane, REVERSAL_PAUSE_REASON, controls["id"], controls["id"]))
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                  VALUES (%s,%s,%s,'agent','agent_policy.paused',%s,%s)""",
               (tenant_id, controls["id"], controls["name"], f"agent_lane_state:{lane}",
                json.dumps({"key": lane, "reason": REVERSAL_PAUSE_REASON, "reversals": reversals})))
    return True


def pause_after_reversals(db, tenant_id, *, at=None, lane: str | None = None) -> list[str]:
    """Pause every lane (or the one named) with two reversals in 30 days. Returns the lanes paused now."""
    paused = []
    for name, count in sorted(lane_reversals(db, tenant_id, at=at).items()):
        if (lane is None or name == lane) and count >= REVERSALS_TO_PAUSE and _pause_lane(db, tenant_id, name, count):
            paused.append(name)
            log.warning("AGENT_LANE_PAUSED_REVERSALS tenant=%s lane=%s reversals=%s", tenant_id, name, count)
    return paused


# ------------------------------------------------------------------------------------------------ the close check

def period_state(db, tenant_id, starts_on: date, ends_on: date) -> dict:
    """For the close check: open batches and days with no batch that touch the period, and what agents posted in it.
    ``applies`` is False when no automatic tier 2 item and no batch touches the period."""
    zone = policy_store.ZONE
    open_rows = db.execute("""SELECT id, batch_date FROM agent_review_batches b
        WHERE b.tenant_id=%(t)s AND b.status='open' AND (b.batch_date BETWEEN %(s)s AND %(e)s OR EXISTS (
              SELECT 1 FROM jsonb_array_elements(b.selection) x
              WHERE x->>'journalDate' BETWEEN %(st)s AND %(et)s))
        ORDER BY batch_date""", {"t": tenant_id, "s": starts_on, "e": ends_on, "st": starts_on.isoformat(),
                                 "et": ends_on.isoformat()}).fetchall()
    item_rows = db.execute(f"""SELECT DISTINCT (e.created_at AT TIME ZONE %(z)s)::date AS day, b.id AS batch_id
        FROM agent_action_events e
        JOIN agent_actions a ON a.id = e.action_id AND a.tenant_id = e.tenant_id
        LEFT JOIN journal_headers j ON j.tenant_id = e.tenant_id
             AND e.detail->'result'->>'journalId' ~ '{facts.UUID_TEXT}'
             AND j.id = (e.detail->'result'->>'journalId')::uuid
        LEFT JOIN agent_review_batches b ON b.tenant_id = e.tenant_id
             AND b.batch_date = (e.created_at AT TIME ZONE %(z)s)::date
        WHERE e.tenant_id = %(t)s AND e.event_type = 'executed' AND a.tier = 'tier2' AND a.mode = 'live'
          AND ((e.created_at AT TIME ZONE %(z)s)::date BETWEEN %(s)s AND %(e)s
               OR j.journal_date BETWEEN %(s)s AND %(e)s)
        ORDER BY day""", {"z": zone, "t": tenant_id, "s": starts_on, "e": ends_on}).fetchall()
    closed_any = db.execute("""SELECT 1 FROM agent_review_batches WHERE tenant_id=%s AND batch_date BETWEEN %s AND %s
                               LIMIT 1""", (tenant_id, starts_on, ends_on)).fetchone()
    totals = db.execute("""SELECT a.code, a.name, sum(l.debit) AS debit, sum(l.credit) AS credit
        FROM journal_headers j JOIN users u ON u.id = j.posted_by AND u.tenant_id = j.tenant_id AND u.role = 'agent'
        JOIN journal_lines l ON l.journal_id = j.id AND l.tenant_id = j.tenant_id
        JOIN ledger_accounts a ON a.id = l.account_id AND a.tenant_id = l.tenant_id
        WHERE j.tenant_id = %s AND j.journal_date BETWEEN %s AND %s AND j.source_type <> 'reversal'
        GROUP BY a.code, a.name ORDER BY a.code""", (tenant_id, starts_on, ends_on)).fetchall()
    return {"applies": bool(item_rows or closed_any or open_rows),
            "open": [{"id": str(row["id"]), "date": row["batch_date"].isoformat()} for row in open_rows],
            "missing": sorted({row["day"].isoformat() for row in item_rows if row["batch_id"] is None}),
            "totals": [{"code": row["code"], "name": row["name"], "debit": policy.money_text(row["debit"]),
                        "credit": policy.money_text(row["credit"])} for row in totals]}

