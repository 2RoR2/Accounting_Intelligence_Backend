"""Supplier levels and the evidence kind (plan 4.4 points 4, 7 and 15, 5.9; AG-12, docs/specs/AG-12.md).

**Evidence kind.** Replay evidence comes from seeded or labelled demo data; live evidence from a company's own
accountants (4.4 point 15). An outcome is replay when its company is a demo company (a document of it was stored by a
seed script: its extraction's ``mode`` is a fixture mode) or when its own item is marked as replay (an AG-13 replay
document, or a bank import AG-13 made). Everything else is live. The report keeps the two apart, and only live
outcomes count towards a lane's gate.

**Supplier level** (5.9) is computed, never granted. A supplier qualifies (level 1) when, on its last 3 bills in a row
that have an outcome, people approved and posted exactly what the Bills agent had proposed, with no field edited. Only
outcomes the nightly job recorded as counted are read, so a bill an agent posted, a shadow row alone, or history from
before shadow mode never counts (4.4 point 4). Only outcomes of the company's own evidence kind count, so a replay
document never lifts a real company's supplier.

**Step-downs marked AG-12 in 5.9.** The supplier returns to level 0 until 3 fresh agreeing bills, decided after the
event, when:
- a person flags or undoes an agent's live action on one of its documents, or reverses a journal an agent posted.
  A payment counts too (AG-16): every supplier whose bills the bank line was matched to when it was posted steps down,
  also when the match is undone later;
- the supplier's details are edited (the contact audit does not say which field changed, so any edit counts:
  ``contact.supplier_updated``);
- Fraud Shield flags a bank account change (``FS-BANK-CHANGE``) on one of its documents.

Levels are records. Nothing here changes a lane, a tier or a mode; ``agent_supplier_levels`` is read by the
``supplier_level`` fact (``services/agents/facts/levels.py``) and shown in the shadow report. The nightly job stores
them; the fact also works one supplier's level out again (``fresh``), so a step-down counts at once. Every query
filters by the company.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

log = logging.getLogger(__name__)

LIVE = "live"
REPLAY = "replay"
# raw_extractions.raw_json->>'mode' written by the seed scripts (services/admin/knt_seed.py, company_seed.py) and by
# AG-13's replay (evaluation/agents/runner.py). A real upload's extraction carries none of these.
FIXTURE_MODES = ("knt_gold_fixture", "company_pack_fixture", "ag13_replay")
REPLAY_IMPORT_PREFIX = "ag13"  # bank_imports.mapping_version of AG-13's replay statements

LEVEL_ACTION = "document.approve_under_policy"  # the action the level unlocks (the bill.known_supplier lane, AG-16)
STREAK = 3
QUALIFIED, NOT_QUALIFIED = 1, 0
OUTCOMES_ACTION = "bills.shadow_chain"  # AG-10's proposal; its outcomes are what a level counts

# Level reasons (agent_supplier_levels.reason): a code, then ':' details.
THREE_IN_A_ROW = "three_in_a_row"
STREAK_SO_FAR = "streak"
LAST_BILL_DIFFERED = "last_bill_differed"
STEPPED_DOWN = "stepped_down"
SUPPLIER_INACTIVE = "supplier_inactive"
CHECK_UNAVAILABLE = "check_unavailable"
# Step-down events.
AGENT_POSTING_REVERSED = "agent_posting_reversed"
AGENT_ACTION_FLAGGED = "agent_action_flagged"
SUPPLIER_EDITED = "supplier_edited"
BANK_ACCOUNT_CHANGED = "bank_account_changed"
SUPPLIER_EDIT_AUDIT = "contact.supplier_updated"
BANK_CHANGE_FLAG = "FS-BANK-CHANGE"
READER_ROLE = "local_admin"  # Fraud Shield reads every document of the company as a local admin would


# ------------------------------------------------------------------------------------------------ evidence kind

def evidence_kind(db, tenant_id) -> str:
    """``replay`` for a demo company (a document of it was stored by a seed script), else ``live``."""
    row = db.execute("""SELECT EXISTS (SELECT 1 FROM documents d
            JOIN raw_extractions re ON re.document_id=d.id
            WHERE d.tenant_id=%s AND (re.raw_json->>'mode' = ANY(%s) OR re.raw_json->>'evidence' = 'replay'))
        AS demo""", (tenant_id, list(FIXTURE_MODES))).fetchone()
    return REPLAY if row["demo"] else LIVE


def document_is_replay(db, tenant_id, document_id) -> bool:
    row = db.execute("""SELECT EXISTS (SELECT 1 FROM documents d
            JOIN raw_extractions re ON re.document_id=d.id
            WHERE d.tenant_id=%s AND d.id=%s::uuid
              AND (re.raw_json->>'mode' = ANY(%s) OR re.raw_json->>'evidence' = 'replay')) AS marked""",
                     (tenant_id, str(document_id), list(FIXTURE_MODES))).fetchone()
    return bool(row["marked"])


def bank_line_is_replay(db, tenant_id, line_id) -> bool:
    row = db.execute("""SELECT EXISTS (SELECT 1 FROM bank_transactions t
            JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
            WHERE t.tenant_id=%s AND t.id=%s::uuid AND i.mapping_version LIKE %s) AS marked""",
                     (tenant_id, str(line_id), REPLAY_IMPORT_PREFIX + "%")).fetchone()
    return bool(row["marked"])


# ------------------------------------------------------------------------------------------------ outcomes read

@dataclass(frozen=True)
class Outcome:
    """One counted outcome of a Bills agent proposal, as the nightly job recorded it."""
    vendor_id: str
    agreed: bool
    decided_at: datetime | None
    seq: int
    account_id: str | None
    evidence: str


def bill_outcomes(db, tenant_id, evidence: str) -> dict[str, list[Outcome]]:
    """The counted outcomes of the Bills agent's proposals, per supplier, oldest decision first."""
    rows = db.execute("""SELECT e.seq, e.detail FROM agent_action_events e
        JOIN agent_actions a ON a.id=e.action_id AND a.tenant_id=e.tenant_id
        WHERE e.tenant_id=%s AND e.event_type='outcome_recorded' AND a.action=%s AND a.mode='shadow'
        ORDER BY e.seq""", (tenant_id, OUTCOMES_ACTION)).fetchall()
    found: dict[str, list[Outcome]] = {}
    for row in rows:
        detail = row["detail"] or {}
        if not detail.get("counted") or detail.get("evidence") != evidence or not detail.get("vendorId"):
            continue
        decided = detail.get("decidedAt")
        found.setdefault(str(detail["vendorId"]), []).append(Outcome(
            vendor_id=str(detail["vendorId"]), agreed=detail.get("agreed") is True,
            decided_at=datetime.fromisoformat(decided) if decided else None, seq=row["seq"],
            account_id=detail.get("accountId"), evidence=detail["evidence"]))
    for items in found.values():
        items.sort(key=lambda item: (item.decided_at is None, item.decided_at or datetime.min, item.seq))
    return found


# ------------------------------------------------------------------------------------------------ step-downs

def _later(found: dict[str, tuple[datetime, str]], vendor_id, when, code) -> None:
    if vendor_id is None or when is None:
        return
    key = str(vendor_id)
    if key not in found or when > found[key][0]:
        found[key] = (when, code)


def _agent_postings_reversed(db, tenant_id, found) -> None:
    rows = db.execute("""SELECT r.vendor_id, rv.created_at AS at FROM journal_headers j
        JOIN users u ON u.id=j.posted_by AND u.tenant_id=j.tenant_id AND u.role='agent'
        JOIN journal_headers rv ON rv.tenant_id=j.tenant_id AND rv.reversed_journal_id=j.id
        JOIN standardised_records r ON r.tenant_id=j.tenant_id AND r.document_id=j.source_id AND r.is_current
        WHERE j.tenant_id=%s AND j.source_type='document' AND r.vendor_id IS NOT NULL""", (tenant_id,)).fetchall()
    for row in rows:
        _later(found, row["vendor_id"], row["at"], AGENT_POSTING_REVERSED)


def _agent_actions_flagged(db, tenant_id, found) -> None:
    rows = db.execute("""SELECT r.vendor_id, e.created_at AS at FROM agent_action_events e
        JOIN agent_actions a ON a.id=e.action_id AND a.tenant_id=e.tenant_id
        JOIN standardised_records r ON r.tenant_id=a.tenant_id AND r.document_id::text=a.subject_id AND r.is_current
        WHERE e.tenant_id=%s AND a.mode='live' AND a.subject_type='document'
          AND e.event_type IN ('flagged','undone') AND e.actor_role IN ('local_admin','accountant')
          AND r.vendor_id IS NOT NULL""", (tenant_id,)).fetchall()
    for row in rows:
        _later(found, row["vendor_id"], row["at"], AGENT_ACTION_FLAGGED)


# The suppliers a bank line's payment covered: the settlement's allocations made by the time the agent posted it. An
# undone allocation keeps its row, so undoing the match does not hide the supplier.
_PAID = """JOIN settlement_allocations sa ON sa.tenant_id=s.tenant_id AND sa.settlement_id=s.id
        JOIN standardised_records r ON r.tenant_id=sa.tenant_id AND r.id=sa.record_id AND r.vendor_id IS NOT NULL"""


def _agent_payments_reversed(db, tenant_id, found) -> None:
    rows = db.execute(f"""SELECT r.vendor_id, rv.created_at AS at FROM journal_headers j
        JOIN users u ON u.id=j.posted_by AND u.tenant_id=j.tenant_id AND u.role='agent'
        JOIN journal_headers rv ON rv.tenant_id=j.tenant_id AND rv.reversed_journal_id=j.id
        JOIN settlements s ON s.tenant_id=j.tenant_id AND s.id=j.source_id
        {_PAID} AND sa.created_at <= j.created_at
        WHERE j.tenant_id=%s AND j.source_type='settlement'""", (tenant_id,)).fetchall()
    for row in rows:
        _later(found, row["vendor_id"], row["at"], AGENT_POSTING_REVERSED)


def _agent_payments_flagged(db, tenant_id, found) -> None:
    rows = db.execute(f"""SELECT r.vendor_id, e.created_at AS at FROM agent_action_events e
        JOIN agent_actions a ON a.id=e.action_id AND a.tenant_id=e.tenant_id
        LEFT JOIN agent_action_events done ON done.tenant_id=a.tenant_id AND done.action_id=a.id
            AND done.event_type='executed'
        JOIN settlements s ON s.tenant_id=a.tenant_id AND s.source_type='bank_import' AND s.source_id::text=a.subject_id
        {_PAID} AND sa.created_at <= COALESCE(done.created_at, e.created_at)
        WHERE e.tenant_id=%s AND a.mode='live' AND a.subject_type='bank_transaction'
          AND e.event_type IN ('flagged','undone') AND e.actor_role IN ('local_admin','accountant')""",
                      (tenant_id,)).fetchall()
    for row in rows:
        _later(found, row["vendor_id"], row["at"], AGENT_ACTION_FLAGGED)


def _suppliers_edited(db, tenant_id, found) -> None:
    rows = db.execute("""SELECT details, created_at FROM audit_logs
        WHERE tenant_id=%s AND action=%s""", (tenant_id, SUPPLIER_EDIT_AUDIT)).fetchall()
    for row in rows:
        try:
            vendor_id = json.loads(row["details"] or "{}").get("id")
        except (TypeError, ValueError, AttributeError):
            vendor_id = None
        if vendor_id is None:  # an edit that names no supplier could be any of them: the conservative reading
            raise ValueError("A supplier edit in the audit log names no supplier.")
        _later(found, vendor_id, row["created_at"], SUPPLIER_EDITED)


def _bank_changes(db, tenant_id, vendors: Iterable[Mapping], found) -> None:
    from services.insights import fraud
    by_name: dict[str, list[str]] = {}
    for vendor in vendors:
        key = fraud.normalize_vendor_name(vendor["vendor_name"] or "")  # the name key Fraud Shield groups by
        if key:
            by_name.setdefault(key, []).append(str(vendor["id"]))
    if not by_name:
        return
    ctx = fraud.load_documents(db, {"tenant_id": tenant_id, "role": READER_ROLE, "id": None})
    for doc in ctx.docs:
        if doc.category != "accounts_payable" or doc.party_key not in by_name:
            continue
        if any(item.get("code") == BANK_CHANGE_FLAG for item in fraud.detect_bank_change(doc, ctx)):
            for vendor_id in by_name[doc.party_key]:
                _later(found, vendor_id, doc.uploaded_at, BANK_ACCOUNT_CHANGED)


def step_downs(db, tenant_id, vendors: Iterable[Mapping]) -> dict[str, tuple[datetime, str]]:
    """The latest step-down event per supplier: (when, code). Raises when a source cannot be read."""
    vendors = list(vendors)
    found: dict[str, tuple[datetime, str]] = {}
    _agent_postings_reversed(db, tenant_id, found)
    _agent_actions_flagged(db, tenant_id, found)
    _agent_payments_reversed(db, tenant_id, found)
    _agent_payments_flagged(db, tenant_id, found)
    _suppliers_edited(db, tenant_id, found)
    _bank_changes(db, tenant_id, vendors, found)
    return found


# ------------------------------------------------------------------------------------------------ the level

def level_for(outcomes: list[Outcome], step_down: tuple[datetime, str] | None, active: bool,
              evidence: str) -> tuple[int, str]:
    """(level, reason) for one supplier. Pure: the outcomes are oldest first."""
    if not active:
        return NOT_QUALIFIED, SUPPLIER_INACTIVE
    fresh = outcomes
    if step_down is not None:
        when, code = step_down
        fresh = [item for item in outcomes if item.decided_at is not None and item.decided_at > when]
    last = fresh[-STREAK:]
    if len(last) == STREAK and all(item.agreed for item in last):
        return QUALIFIED, f"{THREE_IN_A_ROW}:{evidence}"
    if step_down is not None and len(fresh) < STREAK:
        when, code = step_down
        streak = _streak(fresh)
        return NOT_QUALIFIED, f"{STEPPED_DOWN}:{code}:{when.date().isoformat()}:{streak}_of_{STREAK}"
    if fresh and not fresh[-1].agreed:
        return NOT_QUALIFIED, f"{LAST_BILL_DIFFERED}:{evidence}"
    return NOT_QUALIFIED, f"{STREAK_SO_FAR}:{_streak(fresh)}_of_{STREAK}:{evidence}"


def _streak(outcomes: list[Outcome]) -> int:
    count = 0
    for item in reversed(outcomes):
        if not item.agreed:
            break
        count += 1
    return min(count, STREAK)


def qualifying_account(outcomes: list[Outcome]) -> str | None:
    """The account the last 3 agreeing bills posted to, when it is one account; else None."""
    last = outcomes[-STREAK:]
    accounts = {item.account_id for item in last}
    if len(last) < STREAK or len(accounts) != 1:
        return None
    return next(iter(accounts))


def _vendors(db, tenant_id) -> list[Mapping]:
    return db.execute("SELECT id, vendor_name, is_active FROM vendors WHERE tenant_id=%s ORDER BY id",
                      (tenant_id,)).fetchall()


def _stored(db, tenant_id) -> dict[str, Mapping]:
    rows = db.execute("SELECT vendor_id, level, reason FROM agent_supplier_levels WHERE tenant_id=%s AND action=%s",
                      (tenant_id, LEVEL_ACTION)).fetchall()
    return {str(row["vendor_id"]): row for row in rows}


def _save(db, tenant_id, vendor_id, level: int, reason: str) -> None:
    db.execute("""INSERT INTO agent_supplier_levels(tenant_id, vendor_id, action, level, reason, changed_by, changed_at)
        VALUES (%s, %s, %s, %s, %s, NULL, now())
        ON CONFLICT (tenant_id, vendor_id, action)
        DO UPDATE SET level=EXCLUDED.level, reason=EXCLUDED.reason, changed_by=NULL, changed_at=now()""",
               (tenant_id, vendor_id, LEVEL_ACTION, level, reason))


def compute(db, tenant_id) -> dict[str, tuple[int, str]]:
    """(level, reason) per supplier that has an outcome or a stored level. If a step-down source cannot be read,
    every supplier is level 0 with ``check_unavailable``: a gap can only send work to a person."""
    vendors = _vendors(db, tenant_id)
    stored = _stored(db, tenant_id)
    evidence = evidence_kind(db, tenant_id)
    outcomes = bill_outcomes(db, tenant_id, evidence)
    wanted = [vendor for vendor in vendors if str(vendor["id"]) in outcomes or str(vendor["id"]) in stored]
    try:
        with db.transaction():
            downs = step_downs(db, tenant_id, vendors)
    except Exception:  # an unreadable step-down source fails closed
        log.warning("AGENT_LEVELS_CHECK_UNAVAILABLE tenant=%s", tenant_id, exc_info=True)
        return {str(vendor["id"]): (NOT_QUALIFIED, CHECK_UNAVAILABLE) for vendor in wanted}
    return {str(vendor["id"]): level_for(outcomes.get(str(vendor["id"]), []), downs.get(str(vendor["id"])),
                                         bool(vendor["is_active"]), evidence)
            for vendor in wanted}


def fresh(db, tenant_id, vendor: Mapping, outcomes: list[Outcome], evidence: str) -> tuple[int, str]:
    """(level, reason) of one supplier now, from its outcomes and every step-down until this moment. Stores nothing.
    Raises when a step-down source cannot be read."""
    down = step_downs(db, tenant_id, [vendor]).get(str(vendor["id"]))
    return level_for(outcomes, down, bool(vendor["is_active"]), evidence)


def refresh(db, tenant_id) -> dict:
    """Work out every supplier's level again and store the ones that changed. Returns the counts."""
    stored = _stored(db, tenant_id)
    changed = qualified = 0
    for vendor_id, (level, reason) in compute(db, tenant_id).items():
        qualified += level >= QUALIFIED
        before = stored.get(vendor_id)
        if before is None or before["level"] != level or before["reason"] != reason:
            _save(db, tenant_id, vendor_id, level, reason)
            changed += 1
    return {"levelsChanged": changed, "qualified": qualified}


def current(db, tenant_id, vendor_id) -> Mapping | None:
    return db.execute("""SELECT level, reason, changed_at FROM agent_supplier_levels
        WHERE tenant_id=%s AND vendor_id=%s::uuid AND action=%s""",
                      (tenant_id, str(vendor_id), LEVEL_ACTION)).fetchone()


def listing(db, tenant_id) -> list[dict]:
    rows = db.execute("""SELECT l.vendor_id, v.vendor_name, l.level, l.reason, l.changed_at
        FROM agent_supplier_levels l JOIN vendors v ON v.id=l.vendor_id AND v.tenant_id=l.tenant_id
        WHERE l.tenant_id=%s AND l.action=%s ORDER BY v.vendor_name, l.vendor_id""",
                      (tenant_id, LEVEL_ACTION)).fetchall()
    return [{"supplierId": str(row["vendor_id"]), "supplierName": row["vendor_name"], "level": row["level"],
             "reason": row["reason"], "changedAt": row["changed_at"].isoformat()} for row in rows]
