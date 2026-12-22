"""The agent log: append-only and hash-chained, one chain per company and table (plan 5.6 and 5.10).

``agent_actions`` holds one row per proposed action and ``agent_action_events`` what happened to it. Neither can
be changed or removed (the ``AGENT_LOG_APPEND_ONLY`` trigger). Each row stores ``seq`` (1, 2, 3, ... per company),
``prev_hash`` (the previous row's ``row_hash``; 64 zeros for the first) and its own ``row_hash``.

``row_hash`` is the SHA-256 of a canonical JSON text, so that a script outside Postgres can recompute it (AG-22):

    {"row": {<each field of HASHED_FIELDS[table]>: <value>}, "table": <table>}

with keys sorted, no spaces, UTF-8 and no ASCII escaping. Values: UUIDs as text; times in UTC as
``YYYY-MM-DDTHH:MM:SS.ffffffZ``; dates as ``YYYY-MM-DD``; decimals as text; a whole-number float as an integer; JSON
columns as stored. The JSON columns are stored exactly as hashed, so reading a row back gives the same text.

The field list is fixed per table. A later package that adds a column to a log table either leaves it out of the
hash or adds a new list for new rows; changing a list would make every older row fail verification.

Appending takes the company's lock, reads the last row, computes the hash and inserts, inside one transaction (or
a savepoint when the caller already has one). The ``agent_log_chain_guard`` trigger takes the same lock and refuses
a row that does not follow the company's last row (``AGENT_LOG_CHAIN_BROKEN``).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from services.agents.config import AGENT_ROLE

GENESIS_HASH = "0" * 64
LOCK_PREFIX = "agent_log:"  # the chain guard trigger builds the same key: 'agent_log:' || tenant_id::text

ACTIONS = "agent_actions"
EVENTS = "agent_action_events"
HASHED_FIELDS = {
    ACTIONS: ("id", "tenant_id", "seq", "prev_hash", "run_id", "actor_id", "actor_role", "actor_name", "agent_key",
              "action", "effect_class", "mode", "subject_type", "subject_id", "arguments", "proposal", "evidence",
              "tier", "lane", "lane_owner_id", "reasons", "policy_id", "policy_version", "plan_hash", "created_at"),
    EVENTS: ("id", "tenant_id", "seq", "prev_hash", "action_id", "event_type", "actor_id", "actor_role",
             "actor_name", "reason", "detail", "created_at"),
}
JSON_FIELDS = frozenset({"arguments", "proposal", "evidence", "reasons", "detail"})

EFFECT_CLASSES = ("read", "draft", "status", "ledger", "external", "config")  # plan 5.4
TIERS = ("tier1", "tier2", "tier3", "never")
MODES = ("shadow", "live")
EVENT_TYPES = ("approved", "rejected", "executed", "sent", "failed", "sampled", "reviewed", "flagged", "undone",
               "expired", "outcome_recorded", "pack_built")  # plan 5.6; pack_built: EVD-01
LOG_ROLES = ("local_admin", "accountant", AGENT_ROLE, "system")  # never super_admin: the platform never decides

# Argument keys whose values are personal data. A log row can never be edited, so they are masked before it is
# written (plan 5.10). Matched on the key with case and punctuation removed, as a substring.
SENSITIVE_KEY_PARTS = ("email", "phone", "mobile", "address", "nric", "icnumber", "passport", "bankaccount",
                       "accountnumber", "iban", "card", "password", "secret", "token", "apikey")
MASKED = "[masked]"


class LedgerError(ValueError):
    """An entry that cannot be written: wrong actor, unknown value, or a value with no canonical form."""


# ------------------------------------------------------------------------------------------------ canonical form

def canonical(value):
    """The value as plain JSON types, in the one form that is hashed and stored."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise LedgerError("A log value cannot be NaN or infinite.")
        return int(value) if value.is_integer() else value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise LedgerError("A log value cannot be NaN or infinite.")
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise LedgerError("A log time must carry its time zone.")
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise LedgerError("JSON object keys in the log must be text.")
        return {key: canonical(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [canonical(item) for item in value]
    raise LedgerError(f"A {type(value).__name__} has no canonical form in the log.")


def row_hash(table: str, row: Mapping) -> str:
    """SHA-256 of the canonical text of the row's hashed fields."""
    fields = HASHED_FIELDS[table]
    text = json.dumps({"table": table, "row": {field: canonical(row.get(field)) for field in fields}},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def mask_arguments(value):
    """A copy with the values of personal-data keys replaced by ``[masked]``, at any depth."""
    if isinstance(value, Mapping):
        out = {}
        for key, item in value.items():
            plain = re.sub(r"[^a-z0-9]", "", str(key).lower())
            out[key] = MASKED if any(part in plain for part in SENSITIVE_KEY_PARTS) else mask_arguments(item)
        return out
    if isinstance(value, (list, tuple)):
        return [mask_arguments(item) for item in value]
    return value


# ------------------------------------------------------------------------------------------------ actors

def system_actor(tenant_id) -> dict:
    """The actor for a step no person or agent took, such as an expiry."""
    return {"id": None, "tenant_id": tenant_id, "role": "system", "name": "System"}


def _actor_columns(actor: Mapping) -> dict:
    role = actor.get("role")
    if role not in LOG_ROLES:
        raise LedgerError(f"A {role or 'missing'} role cannot write to a company's agent log.")
    if actor.get("tenant_id") is None:
        raise LedgerError("The actor has no company.")
    if role == "system":
        if actor.get("id") is not None:
            raise LedgerError("The system actor has no user id.")
    elif actor.get("id") is None:
        raise LedgerError("The actor has no user id.")
    agent_key = actor.get("agent_key") if role == AGENT_ROLE else None
    if role == AGENT_ROLE and not agent_key:
        raise LedgerError("An agent actor carries its agent_key.")
    name = str(actor.get("name") or role).strip()[:200] or role
    return {"tenant_id": UUID(str(actor["tenant_id"])), "actor_id": actor.get("id"), "actor_role": role,
            "actor_name": name, "agent_key": agent_key}


# ------------------------------------------------------------------------------------------------ append

def lock(db, tenant_id) -> None:
    """The company's log lock, which every append takes, kept until the transaction ends. A run takes it before its
    record's row (``policy_store.LOCK_ORDER``); under it no other decision is written, so a daily cap can be counted."""
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK_PREFIX + str(tenant_id),))


def _append(db, table: str, values: dict) -> dict:
    tenant_id = values["tenant_id"]
    with db.transaction(), db.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK_PREFIX + str(tenant_id),))
        last = cur.execute(sql.SQL("SELECT seq, row_hash FROM {} WHERE tenant_id=%s ORDER BY seq DESC LIMIT 1")
                           .format(sql.Identifier(table)), (tenant_id,)).fetchone()
        row = {field: None for field in HASHED_FIELDS[table]}
        row.update(values)
        row.update(id=uuid4(), seq=(last["seq"] + 1) if last else 1,
                   prev_hash=last["row_hash"] if last else GENESIS_HASH,
                   created_at=datetime.now(UTC))
        for field in JSON_FIELDS & row.keys():
            row[field] = canonical(row[field])
        row["row_hash"] = row_hash(table, row)
        columns = list(HASHED_FIELDS[table]) + ["row_hash"]
        params = [Jsonb(row[c]) if c in JSON_FIELDS and row[c] is not None else row[c] for c in columns]
        return cur.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
            sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns)),
            sql.SQL(",").join(sql.Placeholder() * len(columns))), params).fetchone()


def append_action(db, actor: Mapping, *, action: str, effect_class: str, tier: str, mode: str = "live",
                  subject: tuple[str, str] | None = None, arguments: Mapping | None = None, proposal=None,
                  evidence=None, lane: str | None = None, lane_owner_id=None, reasons=(), policy: Mapping | None = None,
                  run_id=None, plan_hash: str | None = None) -> dict:
    """Write one proposed action. The company is the actor's (plan 5.4: there is no tenant argument).

    ``policy`` is the autonomy_policies row the decision was taken under (its ``id`` and ``version``).
    Arguments are masked before they are written.
    """
    if effect_class not in EFFECT_CLASSES:
        raise LedgerError(f"Unknown effect class: {effect_class}")
    if tier not in TIERS:
        raise LedgerError(f"Unknown tier: {tier}")
    if mode not in MODES:
        raise LedgerError(f"Unknown mode: {mode}")
    subject_type, subject_id = subject if subject else (None, None)
    return _append(db, ACTIONS, {
        **_actor_columns(actor), "run_id": run_id, "action": action, "effect_class": effect_class, "mode": mode,
        "subject_type": subject_type, "subject_id": None if subject_id is None else str(subject_id),
        "arguments": mask_arguments(dict(arguments or {})), "proposal": proposal,
        "evidence": {} if evidence is None else evidence, "tier": tier, "lane": lane,
        "lane_owner_id": lane_owner_id, "reasons": list(reasons),
        "policy_id": policy["id"] if policy else None, "policy_version": policy["version"] if policy else None,
        "plan_hash": plan_hash,
    })


def append_event(db, actor: Mapping, *, action_id, event_type: str, reason: str | None = None,
                 detail: Mapping | None = None) -> dict:
    """Write what happened to an action. The action must belong to the actor's company (a composite key)."""
    if event_type not in EVENT_TYPES:
        raise LedgerError(f"Unknown event type: {event_type}")
    columns = _actor_columns(actor)
    columns.pop("agent_key")
    return _append(db, EVENTS, {**columns, "action_id": action_id, "event_type": event_type,
                                "reason": reason, "detail": dict(detail or {})})


# ------------------------------------------------------------------------------------------------ verify

@dataclass(frozen=True)
class ChainReport:
    table: str
    rows: int
    ok: bool
    first_bad_seq: int | None = None
    problem: str | None = None


def verify_chain(db, tenant_id, table: str) -> ChainReport:
    """Walk one company's chain in seq order; report the first row whose seq, link or hash is wrong."""
    if table not in HASHED_FIELDS:
        raise LedgerError(f"Not a log table: {table}")
    expected_seq, expected_prev, count = 1, GENESIS_HASH, 0
    with db.cursor(row_factory=dict_row) as cur:
        cur.execute(sql.SQL("SELECT * FROM {} WHERE tenant_id=%s ORDER BY seq").format(sql.Identifier(table)),
                    (tenant_id,))
        for row in cur:
            count += 1
            if row["seq"] != expected_seq:
                return ChainReport(table, count, False, row["seq"], f"expected seq {expected_seq}")
            if row["prev_hash"] != expected_prev:
                return ChainReport(table, count, False, row["seq"], "prev_hash does not match the previous row")
            if row_hash(table, row) != row["row_hash"]:
                return ChainReport(table, count, False, row["seq"], "row_hash does not match the row")
            expected_seq, expected_prev = expected_seq + 1, row["row_hash"]
    return ChainReport(table, count, True)


def verify_company(db, tenant_id) -> list[ChainReport]:
    return [verify_chain(db, tenant_id, table) for table in HASHED_FIELDS]
