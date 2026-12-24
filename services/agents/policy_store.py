"""Autonomy settings (plan 4.7, 5.5, 5.11; AG-05, docs/specs/AG-05.md): the platform ceilings, each company's
settings and lanes, the stop switch and pauses, the review-batch state, and the snapshot ``policy.decide`` reads.

- **Platform row** (``autonomy_policies`` with no company, seeded by AG-03): the amount ceiling, the small-items
  ceiling and the lowest sample rate. Only a Super Admin saves a version. A loosened figure takes effect 24 hours
  after the version is saved and is written to ``audit_logs`` at once (for SEC-05); a tightened one takes effect at
  once (decided 17 December).
- **Company rows**: the company's figures and lanes. Every change is a new version made by a local admin. With no row
  the company runs on the 4.7 demo defaults and every lane is off. A figure outside the platform ceilings is refused.
- **Stops** (``agent_lane_state``): ``*`` is the company's stop switch, a lane's name pauses the lane, and
  ``agent.<agent_key>`` pauses one agent. An accountant or a local admin sets one; only a local admin lifts it, with
  a reason. A Super Admin's platform hold in force (``platform_holds``, RBAC-03) counts as the stop switch; it is a
  layer read by ``stops()`` and never written to these rows.
- **Two people above RM X** is ``validation_rules.approval_limit_amount`` (4.8); no second setting exists.
- **The readers a lane was confirmed with** (AG-38): confirming a lane live records the readers in use, those that
  read the company's documents of the last ``READERS_DAYS`` days, in the lane's entry (``readers``). The fact
  ``model_unchanged`` compares a document's readers with them (``settings.confirmedModels`` in the snapshot the facts
  read): the readers every live lane of the action was confirmed with. A lane switched to shadow records them too, and
  they are used only while no lane of the action is live (AG-26).
- **A stop and an agent's run are taken one after the other** (AG-38): a pause, and switching a lane off, take the
  company's stop lock; placing a platform hold takes the hold lock; ``stopped()`` reads the stops under both, shared.
  An action an agent runs after a stop is refused, and a stop set while an agent's run is in progress waits for that
  run to finish. ``LOCK_ORDER`` is the one order in which these and the other locks are taken.
- **What is in force is read by the clock** (``clock_timestamp()``), never by ``now()``, which is the moment the
  transaction began: a version saved while this transaction waited for a lock would be missed.

- **A change that gives more power** (RBAC-05): switching a lane live, raising ``amountLimit`` or ``smallItemsLimit``,
  and raising or clearing the two-person amount call ``fresh_code(why)`` after every other check, under the policy
  lock and before the first write. The routes pass ``security.step_up.require``. A raise is measured against the
  figure in force once the lock is held.

- **A lane goes live on evidence** (FIXES-17A2, ``services/agents/evidence.py``): enough of its proposals decided by this
  company's people, and none decided differently. It is read under the policy lock and the outcome job's lock.

Every query filters by the company, except those on the one platform row. A refusal is a ``PolicyRefusal`` with a
status, a reason code and a message; the routes add the request ID.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException

from services.agents import evidence, policy
from services.agents import lanes as lane_registry
from services.agents.facts.policy import FactContext

log = logging.getLogger(__name__)

ZONE = "Asia/Kuala_Lumpur"  # the company day (Sarawak and the peninsula share UTC+8, no summer time)
RAISE_WAIT = "24 hours"
PLATFORM_KEYS = ("amountCeiling", "smallItemsCeiling", "sampleFloorOneIn")
PLATFORM_MAX_MONEY = Decimal("1000000.00")
PLATFORM_MAX_ONE_IN = 1000
APPROVAL_LIMIT_MAX = Decimal("999999999999.99")  # validation_rules.approval_limit_amount is NUMERIC(14,2)
DEFAULT_EXCLUDED = ("entertainment", "gifts_donations", "fines_penalties", "owner_director_account",
                    "first_time_merchant")
DEFAULT_SETTINGS: Mapping = {
    "amountLimit": Decimal("1000.00"), "smallItemsLimit": Decimal("100.00"), "sampleOneIn": 10,
    "newLaneSampleOneIn": 5, "newLaneItems": 50, "smallReceiptSampleOneIn": 3, "smallReceiptItems": 100,
    "dailyCapItems": 20, "dailyCapValue": Decimal("5000.00"), "messagesPerDay": 20, "reviewLapseDays": 2,
    "excludedReceiptTypes": DEFAULT_EXCLUDED,
    "excludedSupplierIds": (), "excludedCustomerIds": (), "receiptPaidFromAccountId": None,
}
SETTING_KEYS = tuple(DEFAULT_SETTINGS)
MAX_LAPSE_DAYS = 5
MIN_START_ITEMS = {"newLaneItems": 50, "smallReceiptItems": 100}
MAX_COUNT = 10000
MAX_EXCLUDED = 30
MAX_EXCLUDED_CONTACTS = 200  # in each list
CONTACT_TABLES = {"excludedSupplierIds": ("vendors", "supplier"), "excludedCustomerIds": ("customers", "customer")}
RECEIPT_ACCOUNT = "receiptPaidFromAccountId"
SAMPLE_KEYS = ("sampleOneIn", "newLaneSampleOneIn", "smallReceiptSampleOneIn")
RECEIPT_TYPE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
AGENT_KEY = re.compile(r"^[a-z][a-z_]{0,31}$")  # agent_actions.agent_key
MODES = ("off", "shadow", "live")
SET_STOP_ROLES = frozenset({"local_admin", "accountant"})
ADMIN_ROLES = frozenset({"local_admin"})
NOTE_MAX = 2000
READERS_DAYS = 30
HOLD_LOCK = "platform_holds"
STOP_LOCK = "agent_stops:"
POLICY_LOCK = "autonomy_policies:"
SOURCE_LOCK = "bank_payment_sources:"
# The one order of the agents' advisory locks (docs/specs/AG-38.md, "The lock order"). A transaction takes the ones it
# needs from left to right and never goes back, so two of them cannot wait for each other:
#   the platform hold, the company's stops, its policy versions, its recorded outcomes, its review batch, one action,
#   its agent log;
# then the rows of the record, in the order of the route that does the same by hand (``runner.lock_subject``).
# A run, a claim and a job take the first two shared; a hold and a stop take theirs exclusive. A tier 2 run takes the
# third shared too (``share_policy``, AG-42); a save of the settings or a lane takes it exclusive. A job's own lock
# (``agent_bank_shadow:`` and the like) comes after the first two and before the action. The payee check's lock
# (``payee_check:``, SEC-06) comes after the document's row, and nothing that holds it takes one of these.
LOCK_ORDER = (HOLD_LOCK, STOP_LOCK, POLICY_LOCK, SOURCE_LOCK, evidence.LOCK, "agent_batch:", "agent_action:", "agent_log:")
# Of a lane's entry: its count of evidence.
COUNT_KEYS = ("evidenceSince", "evidenceReaders", "earlierDisagreements", "restartNote")
STOP_LANE_UNKNOWN = "stop:lane_unknown"
FRESH_CODE_LIMITS = ("amountLimit", "smallItemsLimit")  # raising one asks for a fresh code (RBAC-05)
STOP_LANE_PREFIX = "stop:lane_"  # + lane_status's reason: paused, off, shadow, owner_left, unconfirmed


class PolicyRefusal(Exception):
    """A request the settings refuse: an HTTP status, a reason code, words for the person and a log detail."""

    def __init__(self, status: int, code: str, message: str, why: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.why = status, code, message, why


class PolicyUnavailable(Exception):
    """The policy cannot be read (no platform row in force, or a stored value that does not parse)."""


# ---------------------------------------------------------------------------------------------------------------
# Values


def _refuse_input(field: str, message: str):
    return PolicyRefusal(422, "AGENT_POLICY_INVALID", message, why=f"invalid:{field}")


def _count(value, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise _refuse_input(field, f"{field} must be a whole number.")
    try:
        number = int(str(value).strip())
    except ValueError:
        raise _refuse_input(field, f"{field} must be a whole number.") from None
    return number


def _amount(value, field: str) -> Decimal:
    amount = policy.money(value)
    if amount is None:
        raise _refuse_input(field, f"{field} must be an amount in ringgit with at most two decimals.")
    return amount


def _note(note) -> str | None:
    if note is None:
        return None
    if not isinstance(note, str) or len(note) > NOTE_MAX:
        raise _refuse_input("note", f"A note is text of at most {NOTE_MAX} characters.")
    return note.strip() or None


def _reason(reason) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise PolicyRefusal(422, "AGENT_POLICY_REASON_REQUIRED", "Give a reason.", why="reason_missing")
    if len(reason) > NOTE_MAX:
        raise _refuse_input("reason", f"A reason is at most {NOTE_MAX} characters.")
    return reason.strip()


def settings_from(raw: Mapping | None) -> dict:
    """Stored company settings over the defaults. A stored value that does not parse makes the policy unavailable."""
    settings = dict(DEFAULT_SETTINGS)
    for key, value in (raw or {}).items():
        if key in policy.MONEY_SETTINGS:
            amount = policy.money(value)
            if amount is None:
                raise PolicyUnavailable(f"stored setting {key} does not parse")
            settings[key] = amount
        elif key in policy.COUNT_SETTINGS:
            if isinstance(value, bool) or not isinstance(value, int):
                raise PolicyUnavailable(f"stored setting {key} does not parse")
            settings[key] = value
        elif key == "excludedReceiptTypes":
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise PolicyUnavailable("stored excluded receipt types do not parse")
            settings[key] = tuple(value)
        elif key in policy.CONTACT_SETTINGS:
            ids = [_id_text(item) for item in value] if isinstance(value, list) else [None]
            if None in ids:
                raise PolicyUnavailable(f"stored setting {key} does not parse")
            settings[key] = tuple(ids)
        elif key == RECEIPT_ACCOUNT:
            settings[key] = _id_text(value)
            if value is not None and settings[key] is None:
                raise PolicyUnavailable(f"stored setting {key} does not parse")
    return settings


def settings_json(settings: Mapping) -> dict:
    out: dict = {}
    for key in SETTING_KEYS:
        value = settings[key]
        if key in policy.MONEY_SETTINGS:
            out[key] = policy.money_text(value)
        elif key == "excludedReceiptTypes" or key in policy.CONTACT_SETTINGS:
            out[key] = list(value)
        elif key == RECEIPT_ACCOUNT:
            out[key] = value
        else:
            out[key] = int(value)
    return out


def _platform_from(row) -> dict:
    raw = row["settings"] or {}
    try:
        values = {"amountCeiling": policy.money(raw["amountCeiling"]),
                  "smallItemsCeiling": policy.money(raw["smallItemsCeiling"]),
                  "sampleFloorOneIn": raw["sampleFloorOneIn"]}
    except KeyError as missing:
        raise PolicyUnavailable(f"platform setting {missing} is missing") from None
    if values["amountCeiling"] is None or values["smallItemsCeiling"] is None or isinstance(
            values["sampleFloorOneIn"], bool) or not isinstance(values["sampleFloorOneIn"], int):
        raise PolicyUnavailable("a platform setting does not parse")
    return {"id": str(row["id"]), "version": row["version"], **values, "effectiveFrom": row["effective_from"],
            "createdAt": row["created_at"], "note": row["note"]}


def _platform_values(platform: Mapping) -> dict:
    return {key: platform[key] for key in PLATFORM_KEYS}


def _platform_json(values: Mapping) -> dict:
    return {"amountCeiling": policy.money_text(values["amountCeiling"]),
            "smallItemsCeiling": policy.money_text(values["smallItemsCeiling"]),
            "sampleFloorOneIn": int(values["sampleFloorOneIn"])}


def _uuid_text(value) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        return None


def _id_text(value) -> str | None:
    """An id sent or stored as text, in its usual form. Anything else is None."""
    return _uuid_text(value) if isinstance(value, str) else None


def _time(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


# ---------------------------------------------------------------------------------------------------------------
# Reading


def _lock(db, scope: str) -> None:
    """Serialise the versions of one policy (the platform's, or one company's) inside the transaction."""
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (POLICY_LOCK + scope,))


def _clock(db):
    """The time now, not the time this transaction began (``now()``)."""
    return db.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def active_platform(db, at=None) -> dict:
    """The platform version in force: the highest one whose effective_from has passed."""
    row = db.execute("""SELECT * FROM autonomy_policies WHERE tenant_id IS NULL
                        AND effective_from <= COALESCE(%s::timestamptz, clock_timestamp())
                        ORDER BY version DESC LIMIT 1""",
                     (at,)).fetchone()
    if not row:
        raise PolicyUnavailable("no platform policy is in force")
    return _platform_from(row)


def _latest_platform(db) -> dict:
    row = db.execute("SELECT * FROM autonomy_policies WHERE tenant_id IS NULL ORDER BY version DESC LIMIT 1").fetchone()
    if not row:
        raise PolicyUnavailable("no platform policy is saved")
    return _platform_from(row)


def active_company(db, tenant_id, at=None):
    """The company's version in force at ``at``, or now by the clock (see the module's text)."""
    return db.execute("""SELECT * FROM autonomy_policies WHERE tenant_id=%s
                         AND effective_from <= COALESCE(%s::timestamptz, clock_timestamp())
                         ORDER BY version DESC LIMIT 1""",
                      (tenant_id, at)).fetchone()


def _company_state(db, tenant_id, at=None):
    row = active_company(db, tenant_id, at)
    if not row:
        return None, dict(DEFAULT_SETTINGS), {}
    lanes = row["lanes"] or {}
    if not isinstance(lanes, dict) or not all(isinstance(entry, dict) for entry in lanes.values()):
        raise PolicyUnavailable("stored lanes do not parse")
    return row, settings_from(row["settings"]), {name: dict(entry) for name, entry in lanes.items()}


def _next_company_version(db, tenant_id) -> int:
    row = db.execute("SELECT COALESCE(max(version), 0) + 1 AS next FROM autonomy_policies WHERE tenant_id=%s",
                     (tenant_id,)).fetchone()
    return row["next"]


def platform_holds_in_force(db, tenant_id) -> list[dict]:
    """RBAC-03 (docs/specs/RBAC-03.md): the Super Admin's holds in force over this company, its own and the one on
    every company. A hold is a layer: it is read here and changes none of the company's rows. If the table cannot be
    read, ``PolicyUnavailable`` is raised and nothing runs (fail closed)."""
    try:
        with db.transaction():  # a savepoint, so a failed read leaves the caller's transaction usable
            rows = db.execute("""SELECT h.id, h.tenant_id, h.created_at FROM platform_holds h
                WHERE h.event = 'placed' AND (h.tenant_id = %s OR h.tenant_id IS NULL)
                  AND NOT EXISTS (SELECT 1 FROM platform_holds l WHERE l.event = 'lifted' AND l.hold_id = h.id)
                ORDER BY h.created_at, h.id""", (tenant_id,)).fetchall()
    except Exception as exc:
        log.warning("PLATFORM_HOLD_UNREADABLE tenant=%s", tenant_id, exc_info=True)
        raise PolicyUnavailable("The platform holds cannot be read.") from exc
    return [{"id": str(row["id"]), "scope": "company" if row["tenant_id"] else "all",
             "placedAt": _time(row["created_at"])} for row in rows]


def stops(db, tenant_id) -> dict:
    """The company's stop switch and pauses. A platform hold in force (RBAC-03) counts as the stop switch."""
    rows = db.execute("""SELECT lane, paused_reason, paused_by, paused_at FROM agent_lane_state
                         WHERE tenant_id=%s AND paused ORDER BY lane""", (tenant_id,)).fetchall()
    keys = [row["lane"] for row in rows]
    held = platform_holds_in_force(db, tenant_id)
    return {
        "company": policy.COMPANY_STOP in keys or bool(held),
        "platformHolds": held,
        "agents": frozenset(key[len(policy.AGENT_PAUSE_PREFIX):] for key in keys
                            if key.startswith(policy.AGENT_PAUSE_PREFIX)),
        "lanes": frozenset(key for key in keys
                           if key != policy.COMPANY_STOP and not key.startswith(policy.AGENT_PAUSE_PREFIX)),
        "details": [{"key": row["lane"], "reason": row["paused_reason"], "pausedBy": _uuid_text(row["paused_by"]),
                     "pausedAt": _time(row["paused_at"])} for row in rows],
    }


def working_days_after(day: date, today: date) -> int:
    """Monday to Friday after ``day`` up to and including ``today``. Public holidays count as working days, so a
    lapse is reached no later than intended."""
    count, current = 0, day
    while current < today:
        current += timedelta(days=1)
        if current.weekday() < 5:
            count += 1
    return count


def batch_state(db, tenant_id, lapse_days: int, at=None) -> dict:
    """The daily review batch (5.10). A day before today with tier 2 items executed live needs a closed batch: with
    no batch row at all it is missing from 12:00 on the next calendar day (AG-26: the batch job starts at 08:00, so a
    day counted from midnight stopped every lane each morning); with an open one it is overdue after ``lapse_days``
    working days. ``unreviewedDays`` lists the day from midnight."""
    clock = db.execute("""SELECT local::date AS today, (local - interval '12 hours')::date AS due_before
        FROM (SELECT %s::timestamptz AT TIME ZONE %s AS local) moment""", (at or _clock(db), ZONE)).fetchone()
    today = clock["today"]
    rows = db.execute("""
        WITH days AS (
            SELECT DISTINCT (e.created_at AT TIME ZONE %(zone)s)::date AS day
            FROM agent_action_events e
            JOIN agent_actions a ON a.id = e.action_id AND a.tenant_id = e.tenant_id
            WHERE e.tenant_id = %(tenant)s AND e.event_type = 'executed' AND a.tier = 'tier2' AND a.mode = 'live')
        SELECT d.day, b.status FROM days d
        LEFT JOIN agent_review_batches b ON b.tenant_id = %(tenant)s AND b.batch_date = d.day
        WHERE d.day < %(today)s AND b.status IS DISTINCT FROM 'closed'
        ORDER BY d.day""", {"zone": ZONE, "tenant": tenant_id, "today": today}).fetchall()
    missing = [row["day"] for row in rows if row["status"] is None and row["day"] < clock["due_before"]]
    overdue = [row["day"] for row in rows if row["status"] == "open"
               and working_days_after(row["day"], today) >= lapse_days]
    return {"missing": bool(missing), "overdue": bool(overdue), "today": today.isoformat(),
            "unreviewedDays": [row["day"].isoformat() for row in rows]}


# An action's amount for the daily value cap: the ``amount`` argument, or the bank line's amount in the stored plan,
# which the action worked out from the database (a match's arguments name no amount), or the bill's total that the Bills
# playbook writes in the evidence of its own submissions (AG-28; no other row's evidence counts), or the debits of a
# bill's journal in the stored plan (AG-26; no amount if one figure is not the posting code's text). The largest of them.
_AMOUNT = """GREATEST(
        CASE WHEN a.arguments->>'amount' ~ '^[0-9]{1,12}(\\.[0-9]{1,2})?$' THEN (a.arguments->>'amount')::numeric END,
        CASE WHEN a.proposal->'bankLine'->>'amount' ~ '^-?[0-9]{1,12}(\\.[0-9]{1,2})?$'
             THEN abs((a.proposal->'bankLine'->>'amount')::numeric) END,
        CASE WHEN a.lane = 'bill.prepare' AND a.agent_key = 'bills' AND a.action = 'document.submit_for_review'
              AND a.evidence->>'amount' ~ '^[0-9]{1,12}(\\.[0-9]{1,2})?$' THEN (a.evidence->>'amount')::numeric END,
        CASE WHEN a.action = 'document.post_bill' AND jsonb_typeof(a.proposal->'lines') = 'array' THEN (
            SELECT CASE WHEN bool_and(COALESCE(l.item->>'debit', '') ~ '^[0-9]{1,12}\\.[0-9]{2}$'
                                  AND COALESCE(l.item->>'credit', '') ~ '^[0-9]{1,12}\\.[0-9]{2}$')
                        THEN sum(CASE WHEN l.item->>'debit' ~ '^[0-9]{1,12}\\.[0-9]{2}$'
                                      THEN (l.item->>'debit')::numeric END) END
            FROM jsonb_array_elements(a.proposal->'lines') AS l(item)) END)"""


def usage(db, tenant_id, at=None, *, before: Mapping | None = None) -> dict:
    """Today's automatic decisions per lane: how many, and the sum of their amounts (``_AMOUNT``).

    A lane's figure counts the action it is registered for, so the covered steps of one bill are one item (AG-26); a
    lane that is no longer registered counts them all. ``*posted`` is what all tier 2 posting lanes used together.
    With ``before`` (an ``agent_actions`` row about to run) it is what that row's run has to fit beside: the other
    actions decided today ahead of it, and those that ran today whenever they were decided."""
    params = {"zone": ZONE, "tenant": tenant_id, "at": at or _clock(db)}
    start = "((%(at)s::timestamptz AT TIME ZONE %(zone)s)::date::timestamp AT TIME ZONE %(zone)s)"
    counted = f"a.created_at >= {start} AND a.created_at < {start} + interval '1 day'"
    if before is not None:
        params.update(id=before["id"], seq=before["seq"])
        counted = f"""a.id <> %(id)s AND (({counted} AND a.seq < %(seq)s) OR EXISTS (
            SELECT 1 FROM agent_action_events e WHERE e.tenant_id = a.tenant_id AND e.action_id = a.id
              AND e.event_type = 'executed' AND e.created_at >= {start}
              AND e.created_at < {start} + interval '1 day'))"""
    rows = db.execute(f"""
        SELECT a.lane, a.action, a.tier, count(*) AS items, COALESCE(sum({_AMOUNT}), 0) AS value
        FROM agent_actions a
        WHERE a.tenant_id = %(tenant)s AND a.lane IS NOT NULL AND a.mode = 'live' AND a.tier IN ('tier1', 'tier2')
          AND {counted}
        GROUP BY a.lane, a.action, a.tier""", params).fetchall()
    lanes = lane_registry.registry()

    def total(chosen) -> dict:
        return {"items": sum(row["items"] for row in chosen),
                "value": policy.money(sum((row["value"] for row in chosen), Decimal(0))) or Decimal("0.00")}
    found = {name: total([row for row in rows if row["lane"] == name
                          and (name not in lanes or lanes[name].action == row["action"])])
             for name in sorted({row["lane"] for row in rows})}
    found["*messages"] = {"items": sum(row["items"] for row in rows if row["action"].startswith("message.")),
                          "value": Decimal("0.00")}
    found["*posted"] = total([row for row in rows if policy.is_posting(row["tier"], row["action"])])
    return found


def _stored_plan_hash(action_name: str, proposal) -> str | None:
    """The hash of a posting's stored plan, by the function its action hashed it with. None if it cannot be read."""
    try:
        if action_name == "document.post_bill":
            import main  # noqa: F401  (the route modules import from main, so it is loaded first)
            from services.routes.erp import documents
            return documents._scanned_plan_hash(date.fromisoformat(proposal["journalDate"]), [
                (line["accountId"], line["debit"], line["credit"]) for line in proposal["lines"]])
        if action_name in ("bank.post_matched_payment", "bank.record_charge"):
            from services.agents.actions import bank
            return bank._hash(proposal) if proposal else None
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None
    return None


def cap_reached(db, tenant_id, row: Mapping) -> str | None:
    """Why this decided action no longer fits its lane's limit and daily caps, or None. Read when the agent runs it,
    under the company's log lock: every decision is written under that lock, so two workers that decided at once are
    counted one after the other here.

    A posting is checked twice more (AG-26). The amount is read from the stored plan, so that plan must be the one its
    ``plan_hash`` names. And the two-person amount is read again: it may have been lowered since the decision."""
    definition = lane_registry.registry().get(row["lane"])
    if definition is None:
        return "lane_unknown"
    if definition.action != row["action"]:
        return "lane_action"  # it would run without being counted
    posting = policy.is_posting(row["tier"], row["action"])
    if posting and (not row["plan_hash"] or _stored_plan_hash(row["action"], row["proposal"]) != row["plan_hash"]):
        return "stored_plan"
    at = _clock(db)
    _version, settings, _lanes = _company_state(db, tenant_id, at)
    amount = policy.money(db.execute(f"SELECT {_AMOUNT} AS amount FROM agent_actions a WHERE a.id=%s AND a.tenant_id=%s",
                                     (row["id"], tenant_id)).fetchone()["amount"])
    if posting and not policy.below_two_people(amount, approval_limit(db, tenant_id)):
        return "two_people"
    fits, why = policy.limit_status(definition, {"settings": settings, "platform": active_platform(db, at),
                                                 "usage": usage(db, tenant_id, at, before=row)}, amount)
    return None if fits else why


def approval_limit(db, tenant_id) -> Decimal | None:
    row = db.execute("SELECT approval_limit_amount FROM validation_rules WHERE tenant_id=%s", (tenant_id,)).fetchone()
    return policy.money(row["approval_limit_amount"]) if row and row["approval_limit_amount"] is not None else None


def _active_local_admins(db, tenant_id, ids) -> set[str]:
    wanted = sorted({text for text in (_uuid_text(value) for value in ids) if text})
    if not wanted:
        return set()
    rows = db.execute("""SELECT id FROM users WHERE tenant_id=%s AND id = ANY(%s::uuid[])
                         AND role='local_admin' AND status='active'""", (tenant_id, wanted)).fetchall()
    return {str(row["id"]) for row in rows}


def snapshot(db, tenant_id, at=None) -> dict:
    """Everything ``policy.decide`` reads for one company, as plain values. Raises ``PolicyUnavailable``. One moment
    for all of it: ``at``, or now by the clock."""
    at = at or _clock(db)
    platform = active_platform(db, at)
    row, settings, lane_state = _company_state(db, tenant_id, at)
    owners = _active_local_admins(db, tenant_id, [entry.get("owner") for entry in lane_state.values()])
    lanes = {name: {**entry, "owner": _uuid_text(entry.get("owner")),
                    "ownerActive": _uuid_text(entry.get("owner")) in owners}
             for name, entry in lane_state.items()}
    ref = row or {"id": platform["id"], "version": platform["version"]}
    return {
        "id": str(ref["id"]), "version": int(ref["version"]), "source": "company" if row else "defaults",
        "platform": platform, "settings": settings, "lanes": lanes, "definitions": lane_registry.registry(),
        "stops": stops(db, tenant_id), "batch": batch_state(db, tenant_id, int(settings["reviewLapseDays"]), at),
        "approvalLimit": approval_limit(db, tenant_id), "usage": usage(db, tenant_id, at),
    }


def readers_in_use(db, tenant_id, days: int = READERS_DAYS) -> list[str]:
    """The readers of the company's current extractions of the last ``days`` days, as ``model_unchanged`` names a
    field's reader: its ``model_name`` when a model read it, else its ``model_version`` (the lite reader's version for
    a field found by rules). Fields a person typed are left out, as the fact leaves them out."""
    rows = db.execute("""SELECT DISTINCT COALESCE(NULLIF(BTRIM(p.model_name), ''), NULLIF(BTRIM(p.model_version), ''))
            AS reader
        FROM field_predictions p
        JOIN raw_extractions e ON e.id=p.extraction_id AND e.document_id=p.document_id AND e.is_current
        JOIN documents d ON d.id=p.document_id AND d.tenant_id=%s AND d.excluded_at IS NULL
        WHERE p.extraction_method <> 'MANUAL_CORRECTION' AND e.created_at >= now() - (%s * interval '1 day')""",
                      (tenant_id, int(days))).fetchall()
    return sorted({row["reader"] for row in rows if row["reader"]})


def confirmed_readers(snap: Mapping, action_name: str) -> list[str] | None:
    """The readers every live lane of the action was confirmed with, or None when one names none (deny by default:
    a document then fails ``model_unchanged``). One list of facts serves all of an action's lanes, so a reader passes
    only if each live lane was confirmed with it.

    With no live lane for the action, the readers its lanes in shadow were switched to shadow with (AG-26): without
    them a lane in shadow could never collect evidence. It cannot run anything: ``lane_on`` fails for each of them."""
    entries = [snap["lanes"].get(name) or {} for name, lane in snap["definitions"].items() if lane.action == action_name]
    found = []
    for entry in ([entry for entry in entries if entry.get("mode") == "live"]
                  or [entry for entry in entries if entry.get("mode") == "shadow"]):
        readers = entry.get("readers")
        if not isinstance(readers, list) or not readers or not all(isinstance(item, str) and item for item in readers):
            return None
        found.append(set(readers))
    if not found:
        return None
    return sorted(set.intersection(*found)) or None


def _facts_snapshot(snap: Mapping, action_name: str) -> Mapping:
    """The snapshot the facts of one action read: the company's with the readers its lanes were confirmed with."""
    readers = confirmed_readers(snap, action_name)
    if readers is None:
        return snap
    return {**snap, "settings": {**snap["settings"], "confirmedModels": readers}}


def gather_facts(db, tenant_id, action, inputs: Mapping, snap: Mapping, *, registry=None) -> dict:
    """The value of each fact the action's live and shadow lanes need, plus the inputs ``decide`` reads. A lane that is
    off can decide nothing, so a fact only it needs is not worked out (FIXES-17A2). A fact that is not
    registered is left out (so it fails); one that raises an error is logged and counts as failed. ``registry`` is
    the action registry whose facts are used (the default registry when None)."""
    from services.agents.registry import default_registry
    facts = {key: inputs[key] for key in policy.INPUTS if key in inputs}
    functions = (registry or default_registry()).facts
    needed = sorted({name for lane in snap["definitions"].values() if lane.action == action.name
                     and not policy.switched_off(lane, snap) for name in lane.facts})
    fact_snap = _facts_snapshot(snap, action.name)
    for name in needed:
        function = functions.get(name)
        if function is None:
            continue
        try:
            with db.transaction():
                value = function(FactContext(db=db, tenant_id=tenant_id, snapshot=fact_snap, lane=None,
                                             inputs=inputs))
        except Exception:  # a broken fact never lets an action through
            log.warning("agent fact %s failed for action %s", name, action.name, exc_info=True)
            value = False
        facts[name] = value is True
    if policy.contacts_excluded(snap["settings"]):  # for every lane, and never from a registry a caller passes in
        facts[policy.CONTACT_FACT] = _contact_problem(db, tenant_id, snap["settings"], inputs) is None
    return facts


def _contact_problem(db, tenant_id, settings: Mapping, inputs: Mapping) -> str | None:
    """``contacts.problem``, with a check that breaks counted as a problem."""
    from services.agents.facts import contacts
    try:
        with db.transaction():
            return contacts.problem(db, tenant_id, settings, inputs)
    except Exception:
        log.warning("the excluded contacts could not be checked for company %s", tenant_id, exc_info=True)
        return contacts.UNAVAILABLE


def contact_excluded(db, tenant_id, inputs: Mapping) -> str | None:
    """Why an agent may not carry out this action now because of an excluded contact, or None. ``inputs`` are the
    action's stored arguments; the lists are read again, by the clock, so one saved after the decision counts."""
    try:
        _row, settings, _lanes = _company_state(db, tenant_id)
    except PolicyUnavailable:
        from services.agents.facts import contacts
        return contacts.UNAVAILABLE
    return _contact_problem(db, tenant_id, settings, inputs) if policy.contacts_excluded(settings) else None


def receipt_account(db, tenant_id) -> str | None:
    """The account the company's receipts are paid from unless a person names another, or None when none is saved."""
    return _company_state(db, tenant_id)[1][RECEIPT_ACCOUNT]


def evaluate(db, tenant_id, action, inputs: Mapping | None = None, *, at=None, registry=None) -> policy.Decision:
    """Decide one action for one company. If the policy or a fact cannot be loaded, nothing runs automatically."""
    inputs = dict(inputs or {})
    try:
        with db.transaction():
            snap = snapshot(db, tenant_id, at)
            facts = gather_facts(db, tenant_id, action, inputs, snap, registry=registry)
    except Exception:
        log.warning("agent policy could not be loaded for company %s", tenant_id, exc_info=True)
        return policy.decide(action, {}, None)
    return policy.decide(action, facts, snap)


def _stop_lock(db, tenant_id, *, shared: bool) -> None:
    """The company's stop lock: exclusive for a stop, shared for an agent's run, held until the transaction ends."""
    function = "pg_advisory_xact_lock_shared" if shared else "pg_advisory_xact_lock"
    db.execute(f"SELECT {function}(hashtextextended(%s, 0))", (STOP_LOCK + str(tenant_id),))


def share_stops(db, tenant_id) -> None:
    """What an agent's run, a job's claim and an acting job take first: the platform hold lock, then the company's
    stop lock, both shared and kept until the transaction ends. A hold or a stop waits for them; one that was there
    first has been committed, and is read, once this returns."""
    db.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended(%s, 0))", (HOLD_LOCK,))
    _stop_lock(db, tenant_id, shared=True)


def share_policy(db, tenant_id) -> None:
    """What an agent's tier 2 run takes after ``share_stops``: the company's policy lock, shared and kept until the
    transaction ends. The settings, the lane and its owner that the run posts under cannot be replaced before it
    commits: a save waits for the run, and a save that came first is read by it (AG-42)."""
    db.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended(%s, 0))", (POLICY_LOCK + str(tenant_id),))


def share_sources(db, tenant_id) -> None:
    """What the payment job takes before it asks who made a match (AG-26), shared and kept until the transaction ends."""
    db.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended(%s, 0))", (SOURCE_LOCK + str(tenant_id),))


def undo_match(db, tenant_id) -> None:
    """What a person's undo of a match takes first, before any record. It waits for a payment that has read the
    matches already, and a payment after it sees the undo (AG-26)."""
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (SOURCE_LOCK + str(tenant_id),))


def lane_owner(db, tenant_id, lane: str) -> str | None:
    """Who owns the lane now, in the company's version in force; None when the company never switched it."""
    _, _, lanes = _company_state(db, tenant_id)
    return _uuid_text((lanes.get(lane) or {}).get("owner"))


def stopped(db, tenant_id, *, agent_key: str | None, lane: str | None) -> tuple[str, ...]:
    """Why an agent cannot run a decided action now, or ``()``. Read when the agent runs it, so a decision taken
    before a stop does not run after it. The same stops as ``policy.decide``: the company's stop switch or a platform
    hold, the agent paused, the review batch missing or overdue. And the lane: still registered, live, confirmed at
    today's figures, owned by an active local admin and not paused. A policy that cannot be read stops everything.

    The hold and stop locks are taken shared first (``share_stops``): a pause or a hold waits for a run in progress,
    and a run after one sees it."""
    share_stops(db, tenant_id)
    try:
        with db.transaction():
            snap = snapshot(db, tenant_id)
    except Exception:
        log.warning("AGENT_STOPS_UNREADABLE tenant=%s", tenant_id, exc_info=True)
        return (policy.POLICY_UNAVAILABLE,)
    reasons = []
    if snap["stops"]["company"]:
        reasons.append(policy.STOP_COMPANY)
    if snap["stops"]["agents"] and (not agent_key or agent_key in snap["stops"]["agents"]):
        reasons.append(policy.STOP_AGENT)
    if snap["batch"]["missing"]:
        reasons.append(policy.STOP_BATCH_MISSING)
    if snap["batch"]["overdue"]:
        reasons.append(policy.STOP_BATCH_OVERDUE)
    definition = snap["definitions"].get(lane) if lane else None
    if definition is None:
        reasons.append(STOP_LANE_UNKNOWN)
    else:
        on, why = policy.lane_status(definition, snap)
        if not on:
            reasons.append(STOP_LANE_PREFIX + (why or "off"))
    return tuple(reasons)


# ---------------------------------------------------------------------------------------------------------------
# Who may change what


def _require(user: Mapping, roles, what: str) -> None:
    if user.get("role") not in roles:
        raise PolicyRefusal(403, "AGENT_POLICY_ROLE", f"Your role cannot {what}.", why=f"role:{user.get('role')}")


def _audit(db, user: Mapping, tenant_id, action: str, resource: str, details: Mapping) -> None:
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
                  VALUES (%s,%s,%s,%s,%s,%s,%s)""",
               (tenant_id, user["id"], user.get("name") or "Workspace user", user["role"], action, resource,
                json.dumps(details, default=str, sort_keys=True)))


def lock_power_change(db, tenant_id) -> None:
    """What disabling a local admin takes first (RBAC-05): the company's stop lock, then its policy lock. It waits for
    an agent's run in progress, and the lanes the person owns cannot change until it commits."""
    _stop_lock(db, tenant_id, shared=False)
    _lock(db, str(tenant_id))


def owner_left(db, user: Mapping, tenant_id, owner_id) -> list[str]:
    """Record the live lanes a person who lost their account owned, in one audit row for the alert (SEC-05). The lanes
    are not changed: ``policy.lane_status`` reads a lane whose owner is not an active local admin as shadow."""
    try:
        with db.transaction():
            _, _, lanes = _company_state(db, tenant_id)
    except PolicyUnavailable:
        return []  # nothing runs automatically under a policy that cannot be read
    owned = sorted(name for name, entry in lanes.items()
                   if entry.get("mode") == "live" and _uuid_text(entry.get("owner")) == str(owner_id))
    if owned:
        _audit(db, user, tenant_id, "agent_policy.owner_left", f"users:{owner_id}",
               {"lanes": owned, "owner": str(owner_id)})
    return owned


def _now(db):
    return db.execute("SELECT now() AS now").fetchone()["now"]


# ---------------------------------------------------------------------------------------------------------------
# The platform row


def _platform_changes(changes: Mapping) -> dict:
    if not isinstance(changes, Mapping) or not changes:
        raise _refuse_input("settings", "Name at least one of " + ", ".join(PLATFORM_KEYS) + ".")
    unknown = sorted(set(changes) - set(PLATFORM_KEYS))
    if unknown:
        raise _refuse_input("settings", f"Only {', '.join(PLATFORM_KEYS)} are platform ceilings; not {unknown}.")
    clean: dict = {}
    for key, value in changes.items():
        if key == "sampleFloorOneIn":
            number = _count(value, key)
            if not 1 <= number <= PLATFORM_MAX_ONE_IN:
                raise _refuse_input(key, f"{key} is between 1 and {PLATFORM_MAX_ONE_IN}.")
            clean[key] = number
        else:
            amount = _amount(value, key)
            if not Decimal(0) < amount <= PLATFORM_MAX_MONEY:
                raise _refuse_input(key, f"{key} is above zero and at most {PLATFORM_MAX_MONEY}.")
            clean[key] = amount
    return clean


def _insert_platform(db, user, version: int, values: Mapping, note: str | None, wait: bool):
    return db.execute("""INSERT INTO autonomy_policies(tenant_id, version, settings, note, created_by, effective_from)
                         VALUES (NULL, %s, %s::jsonb, %s, %s, now() + %s::interval) RETURNING *""",
                      (version, json.dumps(_platform_json(values)), note, user["id"],
                       RAISE_WAIT if wait else "0 seconds")).fetchone()


def save_platform(db, user: Mapping, changes: Mapping, note=None) -> dict:
    """Save new platform ceilings (Super Admin only). A tightened figure applies at once; a loosened one (a higher
    ceiling, or fewer checks) applies 24 hours after its version is saved and is logged at once. A later save
    replaces a pending raise, and its own wait starts again."""
    _require(user, {"super_admin"}, "change the platform ceilings")
    clean, note = _platform_changes(changes), _note(note)
    _lock(db, "platform")
    latest, in_force = _latest_platform(db), active_platform(db)
    base, now_values = _platform_values(latest), _platform_values(in_force)
    target = {**base, **clean}
    if target["smallItemsCeiling"] > target["amountCeiling"]:
        raise _refuse_input("smallItemsCeiling", "The small-items ceiling cannot be above the amount ceiling.")
    if target == base:
        raise PolicyRefusal(409, "AGENT_POLICY_NO_CHANGE", "Those are the ceilings already saved.", why="no_change")
    at_once = {key: min(target[key], now_values[key]) for key in PLATFORM_KEYS}
    raised = {key: {"from": now_values[key], "to": target[key]} for key in PLATFORM_KEYS
              if target[key] > now_values[key]}
    saved, version = [], latest["version"]
    if at_once != now_values or latest["version"] != in_force["version"]:
        version += 1
        saved.append(_insert_platform(db, user, version, at_once, note, wait=False))
    if target != at_once:
        version += 1
        saved.append(_insert_platform(db, user, version, target, note, wait=True))
    _audit(db, user, None, "agent_policy.platform_saved", "autonomy_policies:platform",
           {"versions": [row["version"] for row in saved], "requested": _platform_json(target), "note": note})
    if raised:
        pending = saved[-1]
        _audit(db, user, None, "agent_policy.platform_raised", "autonomy_policies:platform",
               {"version": pending["version"], "effectiveFrom": pending["effective_from"],
                "raised": {key: {"from": str(change["from"]), "to": str(change["to"])}
                           for key, change in raised.items()}})
    return platform_view(db)


def platform_view(db) -> dict:
    rows = db.execute("SELECT * FROM autonomy_policies WHERE tenant_id IS NULL ORDER BY version DESC").fetchall()
    now = _now(db)
    in_force = active_platform(db)

    def item(row):
        values = _platform_from(row)
        return {"id": values["id"], "version": values["version"], **_platform_json(values),
                "effectiveFrom": _time(row["effective_from"]), "savedAt": _time(row["created_at"]),
                "note": row["note"], "pending": row["effective_from"] > now,
                "inForce": values["version"] == in_force["version"]}

    return {"inForce": item(next(row for row in rows if row["version"] == in_force["version"])),
            "pending": [item(row) for row in rows if row["effective_from"] > now
                        and row["version"] > in_force["version"]],
            "versions": [item(row) for row in rows]}


# ---------------------------------------------------------------------------------------------------------------
# A company's settings and lanes


def _settings_changes(changes: Mapping) -> dict:
    if not isinstance(changes, Mapping) or not changes:
        raise _refuse_input("settings", "Name at least one setting to change.")
    unknown = sorted(set(changes) - set(SETTING_KEYS))
    if unknown:
        raise _refuse_input("settings", f"Unknown settings: {unknown}.")
    clean: dict = {}
    for key, value in changes.items():
        if key in policy.MONEY_SETTINGS:
            clean[key] = _amount(value, key)
        elif key == "excludedReceiptTypes":
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise _refuse_input(key, "Excluded receipt types are a list of names.")
            types = [item.strip().lower() for item in value]
            if any(not RECEIPT_TYPE.fullmatch(item) for item in types) or len(set(types)) != len(types):
                raise _refuse_input(key, "A receipt type is a lower-case name with underscores, listed once.")
            if len(types) > MAX_EXCLUDED:
                raise _refuse_input(key, f"At most {MAX_EXCLUDED} excluded receipt types.")
            clean[key] = tuple(types)
        elif key in policy.CONTACT_SETTINGS:
            ids = [_id_text(item) for item in value] if isinstance(value, list) else [None]
            if None in ids or len(set(ids)) != len(ids):
                raise _refuse_input(key, f"{key} is a list of contact ids, each listed once.")
            if len(ids) > MAX_EXCLUDED_CONTACTS:
                raise _refuse_input(key, f"At most {MAX_EXCLUDED_CONTACTS} contacts can be excluded in each list.")
            clean[key] = tuple(sorted(ids))
        elif key == RECEIPT_ACCOUNT:
            clean[key] = _id_text(value)
            if value is not None and clean[key] is None:
                raise _refuse_input(key, f"{key} is an account id, or null for none.")
        else:
            clean[key] = _count(value, key)
    return clean


def _outside(field: str, message: str) -> PolicyRefusal:
    return PolicyRefusal(422, "AGENT_POLICY_OUTSIDE_CEILING", message, why=f"outside:{field}")


def _validate_settings(target: Mapping, before: Mapping, platform: Mapping, note: str | None) -> None:
    """A company figure must sit inside the platform ceilings in force now and the 4.7 platform caps."""
    if not Decimal(0) < target["amountLimit"] <= platform["amountCeiling"]:
        raise _outside("amountLimit", f"The amount limit must be above zero and at most the platform ceiling of RM "
                                      f"{platform['amountCeiling']}.")
    if not Decimal(0) < target["smallItemsLimit"] <= platform["smallItemsCeiling"]:
        raise _outside("smallItemsLimit", f"The small-items limit must be above zero and at most the platform "
                                          f"ceiling of RM {platform['smallItemsCeiling']}.")
    if target["smallItemsLimit"] > target["amountLimit"]:
        raise _outside("smallItemsLimit", "The small-items limit cannot be above the amount limit.")
    for key in SAMPLE_KEYS:
        if not 1 <= target[key] <= platform["sampleFloorOneIn"]:
            raise _outside(key, f"{key} must check at least 1 in {platform['sampleFloorOneIn']} items (the platform "
                                f"floor); a company may check more, never fewer.")
    for key, least in MIN_START_ITEMS.items():
        if not least <= target[key] <= MAX_COUNT:
            raise _outside(key, f"{key} is between {least} and {MAX_COUNT}.")
    if not 1 <= target["dailyCapItems"] <= policy.HARD_DAILY_ITEMS:
        raise _outside("dailyCapItems", f"The daily cap is between 1 and {policy.HARD_DAILY_ITEMS} items per lane.")
    if not Decimal(0) < target["dailyCapValue"] <= policy.HARD_DAILY_VALUE:
        raise _outside("dailyCapValue", f"The daily total is above zero and at most RM {policy.HARD_DAILY_VALUE}.")
    if not 1 <= target["messagesPerDay"] <= policy.HARD_MESSAGES_PER_DAY:
        raise _outside("messagesPerDay", f"Automatic messages are between 1 and {policy.HARD_MESSAGES_PER_DAY} a day.")
    if not 1 <= target["reviewLapseDays"] <= MAX_LAPSE_DAYS:
        raise _outside("reviewLapseDays", f"The review lapse is between 1 and {MAX_LAPSE_DAYS} working days.")
    removed = [name for name in DEFAULT_EXCLUDED
               if name in before["excludedReceiptTypes"] and name not in target["excludedReceiptTypes"]]
    if removed and not note:
        raise PolicyRefusal(422, "AGENT_POLICY_NOTE_REQUIRED",
                            f"Removing a default excluded receipt type ({', '.join(removed)}) needs a note of the "
                            "reason.", why="excluded_type_removed_without_note")


def _check_references(db, tenant_id, target: Mapping, before: Mapping) -> None:
    """What the changed settings name must be this company's: contacts (inactive ones too) and the receipts' account,
    by the posting code's own rule. An id saved earlier is not checked again, so it never blocks another change."""
    for key, (table, word) in CONTACT_TABLES.items():
        added = sorted(set(target[key]) - set(before[key]))
        if added and db.execute(f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s AND id=ANY(%s::uuid[])",
                                (tenant_id, added)).fetchone()["n"] != len(added):
            raise PolicyRefusal(422, "AGENT_POLICY_CONTACT_UNKNOWN", f"Choose a {word} from this company's list.",
                                why=f"contact_unknown:{key}")
    if target[RECEIPT_ACCOUNT] and target[RECEIPT_ACCOUNT] != before[RECEIPT_ACCOUNT]:
        import main  # noqa: F401  (the route modules import from main, so it is loaded first)
        from services.routes.erp import posting
        try:
            posting.receipt_paid_from_account(db, tenant_id, target[RECEIPT_ACCOUNT])
        except HTTPException as refused:
            raise PolicyRefusal(422, "AGENT_POLICY_ACCOUNT_INVALID", str(refused.detail),
                                why="receipt_account_invalid") from None


def _check_version(db, tenant_id, row, clean: Mapping, expected) -> None:
    """A list is sent whole, so one built on an older version would take off a contact another person just excluded.
    It is saved only on top of the version it was read from (``policyId``); the other settings may name it too."""
    if expected is None:
        if any(key in clean for key in policy.CONTACT_SETTINGS):
            raise PolicyRefusal(422, "AGENT_POLICY_VERSION_REQUIRED",
                                "Send the policyId these lists were read with as expectedPolicyId.",
                                why="expected_policy_missing")
        return
    wanted = _id_text(expected)
    if wanted is None:
        raise _refuse_input("expectedPolicyId", "expectedPolicyId is the policyId the settings were read with.")
    if wanted != str(row["id"] if row else active_platform(db)["id"]):
        raise PolicyRefusal(409, "AGENT_POLICY_VERSION_CHANGED",
                            "Someone changed the settings since you opened them. Read them again.",
                            why="another_version_in_force")


def _insert_company(db, user, tenant_id, version: int, settings: Mapping, lanes: Mapping, note: str | None):
    return db.execute("""INSERT INTO autonomy_policies(tenant_id, version, settings, lanes, note, created_by)
                         VALUES (%s, %s, %s::jsonb, %s::jsonb, %s, %s) RETURNING *""",
                      (tenant_id, version, json.dumps(settings_json(settings)), json.dumps(lanes, default=str),
                       note, user["id"])).fetchone()


def save_settings(db, user: Mapping, tenant_id, changes: Mapping, note=None, *, expected_policy_id=None,
                  fresh_code=None) -> dict:
    """A local admin changes the company's figures, what is excluded, or the receipts' account: a new version. A lane
    confirmed at the old figures stays off until a local admin confirms the new ones."""
    _require(user, ADMIN_ROLES, "change the autonomy settings")
    clean, note = _settings_changes(changes), _note(note)
    _lock(db, str(tenant_id))
    row, settings, lanes = _company_state(db, tenant_id)
    _check_version(db, tenant_id, row, clean, expected_policy_id)
    target = {**settings, **clean}
    _validate_settings(target, settings, active_platform(db), note)
    _check_references(db, tenant_id, target, settings)
    if target == settings:
        raise PolicyRefusal(409, "AGENT_POLICY_NO_CHANGE", "Those are the settings already saved.", why="no_change")
    if fresh_code and any(target[key] > settings[key] for key in FRESH_CODE_LIMITS):
        fresh_code("limit_raised")
    version = _next_company_version(db, tenant_id)
    _insert_company(db, user, tenant_id, version, target, lanes, note)
    _audit(db, user, tenant_id, "agent_policy.settings_saved", f"autonomy_policies:{version}",
           {"version": version, "changes": {key: settings_json(target)[key] for key in clean}, "note": note})
    return view(db, tenant_id)


def _effect_class(action_name: str) -> str:
    from services.agents.registry import default_registry
    action = default_registry().action(action_name)
    return action.effect_class if action else "ledger"


def _new_count(db, tenant_id, lane_name: str, current: Mapping, note: str | None, in_use: list[str]) -> dict:
    """A lane goes from off to shadow: its evidence is counted from now, for the readers in use now. Disagreements
    of the count that ends stay on the lane's entry, and a person says why the lane deserves a new one."""
    evidence.lock(db, tenant_id)
    ended = evidence.read(db, tenant_id, lane_name, current, in_use=in_use, unrecorded=True).disagreements
    if ended and not note:
        raise PolicyRefusal(422, "AGENT_POLICY_NOTE_REQUIRED", "A person changed or undid this lane's work in "
                            f"{ended} of its items. Add a note saying why it can start a new count.",
                            why="restart_without_note")
    earlier = int(current.get("earlierDisagreements") or 0) + ended
    kept = {"earlierDisagreements": earlier, "restartNote": note if ended else current.get("restartNote")}
    readers = {"evidenceReaders": in_use} if evidence.checks_readers(lane_name) else {}
    return {"evidenceSince": _time(_clock(db)), **readers, **(kept if earlier else {})}


def set_lane(db, user: Mapping, tenant_id, lane_name: str, mode, confirm=None, note=None, *,
             fresh_code=None) -> dict:
    """A local admin switches a lane off, to shadow, or live. Live needs ``confirm`` equal to the lane's figures now;
    the admin who confirms becomes its owner. Switching off or to shadow clears the owner and the confirmation; to
    shadow, it stores the readers in use, which the lane's evidence then belongs to.

    Live also needs the lane's evidence (``evidence.read``), each time it is confirmed. From off to shadow starts a new
    count; after a disagreement that needs a note of the reason. Switching off is never refused for evidence.

    A count belongs to the readers in use when it began, for a lane that checks them. From live to shadow the lane keeps
    its count and those readers, so a reader that came into use since does not join it."""
    _require(user, ADMIN_ROLES, "switch a lane")
    note = _note(note)
    lane = lane_registry.registry().get(lane_name) if isinstance(lane_name, str) else None
    if lane is None:
        raise PolicyRefusal(404, "AGENT_POLICY_LANE_UNKNOWN", "No lane has that name.", why="lane_not_registered")
    top, _why = policy.ceiling(lane.action, _effect_class(lane.action))
    if top in ("never", "tier3") or policy.RANK[lane.tier] > policy.RANK[top]:
        raise PolicyRefusal(409, "AGENT_POLICY_NEVER", "This action can never run without a person.",
                            why="never_list")
    if mode not in MODES:
        raise _refuse_input("mode", f"The mode is one of {', '.join(MODES)}.")
    if mode != "live":  # switching a lane off stops it: after any agent run in progress, and before the policy lock
        _stop_lock(db, tenant_id, shared=False)
    _lock(db, str(tenant_id))
    _row, settings, lanes = _company_state(db, tenant_id)
    current = lanes.get(lane.name) or {"mode": "off"}
    version = _next_company_version(db, tenant_id)
    count = {key: current.get(key) for key in COUNT_KEYS if current.get(key) is not None}
    readers = readers_in_use(db, tenant_id) if mode != "off" else []
    if evidence.checks_readers(lane.name) and evidence.count_readers(current) is not None:
        count["evidenceReaders"] = evidence.count_readers(current)
    found = None
    if mode == "live":
        figures = policy.lane_figures(lane, settings)
        if not isinstance(confirm, Mapping) or dict(confirm) != figures:
            raise PolicyRefusal(409, "AGENT_POLICY_CONFIRM_MISMATCH",
                                "Confirm the lane's limit, caps and sample rates as they stand now.",
                                why="confirmation_differs")
        platform = active_platform(db)
        if lane.limit:
            top_amount = platform["amountCeiling" if lane.limit == "amount" else "smallItemsCeiling"]
            if Decimal(figures["limit"]) > top_amount:
                raise _outside("limit", f"The lane's limit is above the platform ceiling of RM {top_amount}; lower "
                                        "the company figure first.")
        if lane.tier == "tier2":
            batch = batch_state(db, tenant_id, int(settings["reviewLapseDays"]))
            if batch["missing"] or batch["overdue"]:
                raise PolicyRefusal(409, "AGENT_POLICY_BATCH_OVERDUE",
                                    "A tier 2 lane cannot go live while the daily review batch is missing or overdue.",
                                    why="batch_missing" if batch["missing"] else "batch_overdue")
        owner = str(user["id"])
        if (current.get("mode") == "live" and current.get("owner") == owner and current.get("confirmed") == figures
                and current.get("readers") == readers):
            raise PolicyRefusal(409, "AGENT_POLICY_NO_CHANGE", "You already confirmed this lane at these figures.",
                                why="no_change")
        evidence.lock(db, tenant_id)
        found = evidence.read(db, tenant_id, lane.name, current, in_use=readers, unrecorded=True)
        if found.problem:
            raise PolicyRefusal(409, "AGENT_POLICY_EVIDENCE", found.message, why=f"evidence:{found.problem}")
        if fresh_code:
            fresh_code("lane_live")
        entry = {"mode": "live", "owner": owner, "confirmed": figures, "confirmedAt": _time(_now(db)),
                 "readers": readers, "changedInVersion": version, "evidence": found.stored(), **count}
    else:
        if (current.get("mode") or "off") == mode:
            raise PolicyRefusal(409, "AGENT_POLICY_NO_CHANGE", f"The lane is already {mode}.", why="no_change")
        if mode == "shadow" and (current.get("mode") or "off") == "off":
            count = _new_count(db, tenant_id, lane.name, current, note, readers)
        entry = {"mode": mode, "owner": None, "confirmed": None, "confirmedAt": None,
                 "readers": count.get("evidenceReaders", readers) if mode == "shadow" else None,
                 "changedInVersion": version, **count}
    _insert_company(db, user, tenant_id, version, settings, {**lanes, lane.name: entry}, note)
    _audit(db, user, tenant_id, "agent_policy.lane_set", f"agent_lane:{lane.name}",
           {"version": version, "lane": lane.name, "mode": mode, "previousMode": current.get("mode") or "off",
            "previousOwner": current.get("owner"), "owner": entry["owner"], "note": note,
            "evidence": found and found.stored(), "earlierDisagreements": entry.get("earlierDisagreements") or 0})
    return view(db, tenant_id)


def set_two_people(db, user: Mapping, tenant_id, amount, note=None, *, fresh_code=None) -> dict:
    """"Two people above RM X" (4.8): writes ``validation_rules.approval_limit_amount``. Clearing it needs a note."""
    _require(user, ADMIN_ROLES, "change the two-person limit")
    note = _note(note)
    limit = None
    if amount is not None:
        limit = _amount(amount, "amount")
        if not Decimal(0) < limit <= APPROVAL_LIMIT_MAX:
            raise _refuse_input("amount", "The amount is above zero.")
    elif not note:
        raise PolicyRefusal(422, "AGENT_POLICY_NOTE_REQUIRED", "Clearing the two-person limit needs a note of the "
                                                               "reason.", why="clear_without_note")
    _lock(db, str(tenant_id))  # a run that decided under the old amount and holds this shared posts first (AG-26)
    before = approval_limit(db, tenant_id)
    if before == limit:
        raise PolicyRefusal(409, "AGENT_POLICY_NO_CHANGE", "That is the limit already saved.", why="no_change")
    if fresh_code and before is not None and (limit is None or limit > before):
        fresh_code("two_people_loosened")
    db.execute("""INSERT INTO validation_rules(tenant_id, approval_limit_amount, approval_limit_currency)
                  VALUES (%s, %s, %s)
                  ON CONFLICT (tenant_id) DO UPDATE SET approval_limit_amount=EXCLUDED.approval_limit_amount,
                      approval_limit_currency=EXCLUDED.approval_limit_currency, updated_at=now()""",
               (tenant_id, limit, "MYR" if limit is not None else None))
    _audit(db, user, tenant_id, "agent_policy.two_people_set", "validation_rules:approval_limit_amount",
           {"from": policy.money_text(before), "to": policy.money_text(limit), "note": note})
    return view(db, tenant_id)


# ---------------------------------------------------------------------------------------------------------------
# Stops and pauses


def stop_key(kind: str, name: str | None = None) -> str:
    """The agent_lane_state row for the company's stop switch, a lane's pause, or one agent's pause."""
    if kind == "company":
        return policy.COMPANY_STOP
    if kind == "lane":
        if not isinstance(name, str) or not lane_registry.LANE_NAME.fullmatch(name) or name.startswith(
                lane_registry.RESERVED_PREFIXES):
            raise _refuse_input("lane", "A lane name is dotted lower case, like bank.payment.")
        return name
    if kind == "agent":
        if not isinstance(name, str) or not AGENT_KEY.fullmatch(name):
            raise _refuse_input("agent_key", "An agent key is lower case letters and underscores.")
        return f"{policy.AGENT_PAUSE_PREFIX}{name}"
    raise ValueError(kind)


def pause(db, user: Mapping, tenant_id, key: str, reason) -> dict:
    """Set the stop switch or pause a lane or an agent: an accountant or a local admin, with a reason. A pause
    already set keeps its first reason; nothing is written again."""
    _require(user, SET_STOP_ROLES, "pause the agents")
    reason = _reason(reason)
    _stop_lock(db, tenant_id, shared=False)  # waits for an agent run in progress; a later run sees the pause
    row = db.execute("SELECT paused FROM agent_lane_state WHERE tenant_id=%s AND lane=%s FOR UPDATE",
                     (tenant_id, key)).fetchone()
    if row and row["paused"]:
        return {"key": key, "paused": True, "alreadyPaused": True}
    db.execute("""INSERT INTO agent_lane_state(tenant_id, lane, paused, paused_reason, paused_by, paused_at,
                                               updated_by, updated_at)
                  VALUES (%s, %s, TRUE, %s, %s, now(), %s, now())
                  ON CONFLICT (tenant_id, lane) DO UPDATE SET paused=TRUE, paused_reason=EXCLUDED.paused_reason,
                      paused_by=EXCLUDED.paused_by, paused_at=now(), updated_by=EXCLUDED.updated_by, updated_at=now()""",
               (tenant_id, key, reason, user["id"], user["id"]))
    _audit(db, user, tenant_id, "agent_policy.paused", f"agent_lane_state:{key}", {"key": key, "reason": reason})
    return {"key": key, "paused": True, "alreadyPaused": False}


def lift(db, user: Mapping, tenant_id, key: str, reason) -> dict:
    """Lift the stop switch or a pause: a local admin only, with a reason (kept in the audit log)."""
    _require(user, ADMIN_ROLES, "lift a stop or a pause")
    reason = _reason(reason)
    row = db.execute("""SELECT paused, paused_reason, paused_by, paused_at FROM agent_lane_state
                        WHERE tenant_id=%s AND lane=%s FOR UPDATE""", (tenant_id, key)).fetchone()
    if not row or not row["paused"]:
        raise PolicyRefusal(409, "AGENT_POLICY_NOT_PAUSED", "That is not paused.", why="not_paused")
    db.execute("""UPDATE agent_lane_state SET paused=FALSE, paused_reason=NULL, paused_by=NULL, paused_at=NULL,
                      updated_by=%s, updated_at=now() WHERE tenant_id=%s AND lane=%s""", (user["id"], tenant_id, key))
    _audit(db, user, tenant_id, "agent_policy.resumed", f"agent_lane_state:{key}",
           {"key": key, "reason": reason, "pausedReason": row["paused_reason"],
            "pausedBy": _uuid_text(row["paused_by"]), "pausedAt": _time(row["paused_at"])})
    return {"key": key, "paused": False}


# ---------------------------------------------------------------------------------------------------------------
# What a screen shows


def view(db, tenant_id) -> dict:
    snap = snapshot(db, tenant_id)
    settings, platform = snap["settings"], snap["platform"]
    in_use = readers_in_use(db, tenant_id)
    lanes = []
    for name, lane in sorted(snap["definitions"].items()):
        state = snap["lanes"].get(name) or {}
        on, why = policy.lane_status(lane, snap)
        lanes.append({"name": name, "action": lane.action, "tier": lane.tier, "facts": list(lane.facts),
                      "limit": lane.limit, "description": lane.description, "mode": state.get("mode") or "off",
                      "owner": state.get("owner"), "ownerActive": bool(state.get("ownerActive")),
                      "confirmed": state.get("confirmed"), "confirmedAt": state.get("confirmedAt"),
                      "readers": state.get("readers") or [],
                      "figures": policy.lane_figures(lane, settings), "on": on, "why": why,
                      "paused": name in snap["stops"]["lanes"],
                      "evidence": evidence.shown(evidence.read(db, tenant_id, name, state, in_use=in_use), state)})
    return {
        "version": snap["version"], "source": snap["source"], "policyId": snap["id"],
        "settings": settings_json(settings),
        "platform": {"version": platform["version"], **_platform_json(platform)},
        "lanes": lanes,
        "stops": {"company": snap["stops"]["company"], "platformHold": bool(snap["stops"]["platformHolds"]),
                  "lanes": sorted(snap["stops"]["lanes"]),
                  "agents": sorted(snap["stops"]["agents"]), "details": snap["stops"]["details"]},
        "batch": snap["batch"],
        "twoPeopleAbove": policy.money_text(snap["approvalLimit"]),
        "usage": {name: {"items": use["items"], "value": policy.money_text(use["value"])}
                  for name, use in snap["usage"].items()},
    }


def company_versions(db, tenant_id, limit: int = 50) -> list[dict]:
    rows = db.execute("""SELECT id, version, settings, lanes, note, created_by, created_at, effective_from
                         FROM autonomy_policies WHERE tenant_id=%s ORDER BY version DESC LIMIT %s""",
                      (tenant_id, limit)).fetchall()
    return [{"id": str(row["id"]), "version": row["version"], "settings": row["settings"], "lanes": row["lanes"],
             "note": row["note"], "savedBy": _uuid_text(row["created_by"]), "savedAt": _time(row["created_at"])}
            for row in rows]
