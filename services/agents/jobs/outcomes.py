"""AG-12: the nightly outcome job (plan 4.4 point 10, 5.6, 5.9; docs/specs/AG-12.md).

Found by folder (AG-08): the tick queues this job once a day for each company with an active Controls agent user, only
while ``AGENTS`` is on. A run compares each shadow proposal that has no outcome yet with what a person has since done,
and appends one ``outcome_recorded`` event to it (AG-04's log, hash-chained). Then it works out the supplier levels
again (``services/agents/levels.py``). It writes only ``agent_action_events`` and ``agent_supplier_levels``; nothing
changes a document, a record, a journal, a lane, a tier or a mode.

**The outcome rule each lane names.** The lanes that will act on these proposals (5.5) take their evidence from the
proposal's own outcome rule, named here in one place (``LANE_RULES``), because AG-05's lane file has no field for it
and no lane is registered yet:

- ``bills.posted_as_proposed`` (AG-10's ``bills.shadow_chain``; lanes ``bill.prepare``, ``bill.known_supplier``,
  ``bill.recurring``). Decided when a person posted the bill or set it aside. Agreed only when a person posted it,
  the content revision is still the proposed one, no field was edited, the posted journal's plan hash equals the
  proposal's (same date, accounts and amounts), and that posting has not been reversed. A proposal for an older revision of a document that has a newer
  proposal is ``superseded`` and not counted.
- ``bank.same_record`` (AG-11's ``bank.confirm_match``; lanes ``bank.match.reference``, ``bank.match.unique``).
  Decided when a person matched the line (a confirmed match or an active payment allocation), coded it, recorded it
  as a money document, or ignored it. Agreed when the person matched the line to exactly the record the agent
  picked, or, when the agent picked none, did not match it to a record.
- ``bank.payment_as_proposed`` (AG-26's ``bank.post_matched_payment``; lane ``bank.payment``). Decided when a person
  posted the payment of the proposed allocations, or undid one of them first. Agreed when the posted journal has the
  proposed date, accounts and amounts and was not reversed. A proposal whose allocations a newer one covers too is
  ``superseded``.

An outcome is **counted** only when the decision was a person's (an agent's own step never counts, 4.4 point 4) and
came after the proposal. ``wouldBeAutomatic`` is true when a lane passed: it gave a step tier 1 or 2, or it is in
shadow and nothing but its mode failed (the engine's reason ``shadow:<lane>``, AG-26). Each outcome records its evidence
kind (``live`` or ``replay``, ``levels.evidence_kind``).

**Decided proposals are read first** (``DECIDED``, AG-26). A run reads ``LIMIT`` proposals; an open one never gets an
outcome, so in the order they were written enough open ones would hide every later decision for good.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal

JOB_TYPE = "agents.outcomes"
AGENT = "controls"
EVERY = timedelta(days=1)  # nightly: one run per company per UTC day (08:00 in Kuching)

BILLS_ACTION = "bills.shadow_chain"
BANK_ACTION = "bank.confirm_match"
PAYMENT_ACTION = "bank.post_matched_payment"
BILLS_RULE = "bills.posted_as_proposed"
BANK_RULE = "bank.same_record"
PAYMENT_RULE = "bank.payment_as_proposed"
RULES_BY_ACTION = {BILLS_ACTION: BILLS_RULE, BANK_ACTION: BANK_RULE, PAYMENT_ACTION: PAYMENT_RULE}
LANE_RULES = {  # plan 5.5: the lane, and the outcome rule its shadow evidence is judged by
    "bank.match.reference": BANK_RULE, "bank.match.unique": BANK_RULE,
    "bank.payment": PAYMENT_RULE,
    "bill.prepare": BILLS_RULE, "bill.known_supplier": BILLS_RULE, "bill.recurring": BILLS_RULE,
}
SHADOW_REASON = "shadow:"  # policy.decide: only the mode of the lane named after it kept the action with a person
PEOPLE = ("local_admin", "accountant")
LIMIT = 1000  # proposals compared per company per run; the rest wait for the next night
EVENT = "outcome_recorded"

# Decisions.
POSTED, SET_ASIDE, SUPERSEDED = "posted", "set_aside", "superseded"
MATCHED, CODED, RECORDED, IGNORED = "matched", "coded", "recorded", "ignored"
UNMATCHED = "unmatched"
# Differences between the proposal and what the person did.
REVISION_CHANGED = "revision_changed"
FIELDS_EDITED = "fields_edited"
JOURNAL_DIFFERS = "journal_differs"
POSTING_REVERSED = "posting_reversed"
NO_JOURNAL_PROPOSED = "no_journal_proposed"
NOT_POSTED = "not_posted"
OTHER_RECORD = "other_record"
NOT_MATCHED = "not_matched"
MATCHED_WITHOUT_PICK = "matched_without_pick"
MATCH_UNDONE = "match_undone"
# Why an outcome is not counted.
NOT_A_PERSON = "not_a_person"
DECIDED_BEFORE_PROPOSAL = "decided_before_proposal"
NEWER_PROPOSAL = "newer_proposal"
# Skips.
AGENTS_OFF = "agents_off"
STOPPED = "stopped"

log = logging.getLogger(__name__)


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _person(db, tenant_id, user_id) -> bool:
    if user_id is None:
        return False
    row = db.execute("SELECT role FROM users WHERE id=%s AND tenant_id=%s", (user_id, tenant_id)).fetchone()
    return bool(row) and row["role"] in PEOPLE


def _counted(decided_by_person: bool, decided_at, proposed_at) -> tuple[bool, str | None]:
    if not decided_by_person:
        return False, NOT_A_PERSON
    if decided_at is not None and decided_at < proposed_at:
        return False, DECIDED_BEFORE_PROPOSAL
    return True, None


def _passed(step: Mapping) -> dict[str, str]:
    """The lane that gave this step its tier, or the lanes in shadow that would have, with the tier each has live."""
    from services.agents import lanes
    if step.get("lane"):
        return {step["lane"]: step["tier"]}
    names = [str(reason).removeprefix(SHADOW_REASON) for reason in step.get("reasons") or []
             if str(reason).startswith(SHADOW_REASON)]
    return {name: lanes.registry()[name].tier for name in names if name in lanes.registry()}


def lanes_of(row: Mapping) -> dict[str, str]:
    """The lanes that passed for this proposal, live or in shadow, with their tier (empty when none did)."""
    if row["action"] == BILLS_ACTION:
        found: dict[str, str] = {}
        for step in (row.get("proposal") or {}).get("steps") or []:
            found.update(_passed(step))
        return found
    return _passed(row)


def would_be_automatic(row: Mapping) -> bool:
    return bool(lanes_of(row))


# ------------------------------------------------------------------------------------------------ bills

_EDITED = """EXISTS (SELECT 1 FROM field_predictions p
    JOIN raw_extractions e ON e.id=p.extraction_id AND e.document_id=p.document_id AND e.is_current
    WHERE p.document_id=d.id AND (p.corrected_by IS NOT NULL OR p.corrected_at IS NOT NULL
        OR EXISTS (SELECT 1 FROM field_corrections c WHERE c.field_prediction_id=p.id)))"""


def _journal_hash(db, tenant_id, journal: Mapping) -> str:
    import main  # noqa: F401 - the erp routes import main's shared helpers; load it first (as AG-10 does)
    from services.routes.erp import documents as erp
    lines = db.execute("""SELECT account_id, debit, credit FROM journal_lines
        WHERE journal_id=%s AND tenant_id=%s ORDER BY line_number""", (journal["id"], tenant_id)).fetchall()
    return erp._scanned_plan_hash(journal["journal_date"],
                                  ((line["account_id"], line["debit"], line["credit"]) for line in lines))


def bills_outcome(db, tenant_id, row: Mapping) -> dict | None:
    """The person's decision on a Bills agent proposal, compared with it; None while nobody has decided."""
    proposal = row["proposal"] or {}
    revision = proposal.get("contentRevision")
    # Who set it aside is in the audit log (documents keeps no column for it): the latest 'document.excluded'.
    document = db.execute(f"""SELECT d.id, d.content_revision, d.excluded_at, x.user_id AS excluded_by,
            {_EDITED} AS edited
        FROM documents d
        LEFT JOIN LATERAL (SELECT l.user_id FROM audit_logs l WHERE l.tenant_id=d.tenant_id
            AND l.action='document.excluded' AND l.resource=d.id::text ORDER BY l.created_at DESC LIMIT 1) x ON TRUE
        WHERE d.tenant_id=%s AND d.id=%s::uuid""", (tenant_id, row["subject_id"])).fetchone()
    if document is None:
        return None
    newer = db.execute("""SELECT 1 FROM agent_actions a WHERE a.tenant_id=%s AND a.action=%s AND a.mode='shadow'
        AND a.subject_type='document' AND a.subject_id=%s AND (a.proposal->>'contentRevision')::int > %s LIMIT 1""",
                       (tenant_id, BILLS_ACTION, row["subject_id"], int(revision or 0))).fetchone()
    journal = db.execute("""SELECT j.id, j.journal_date, j.posted_by, COALESCE(j.posted_at, j.created_at) AS at,
            EXISTS (SELECT 1 FROM journal_headers rv WHERE rv.tenant_id=j.tenant_id AND rv.reversed_journal_id=j.id)
            AS reversed
        FROM journal_headers j WHERE j.tenant_id=%s AND j.source_type='document' AND j.source_id=%s::uuid
          AND j.status IN ('posted','reversed')
        ORDER BY COALESCE(j.posted_at, j.created_at), j.id LIMIT 1""", (tenant_id, row["subject_id"])).fetchone()
    base = {"rule": BILLS_RULE, "contentRevision": revision,
            "vendorId": (proposal.get("supplier") or {}).get("id"),
            "proposedAccountId": (proposal.get("account") or {}).get("accountId")}
    if newer is not None and (journal is not None or document["excluded_at"] is not None):
        return {**base, "decision": SUPERSEDED, "counted": False, "notCounted": NEWER_PROPOSAL, "agreed": None,
                "differences": [], "decidedAt": None, "decidedBy": None, "accountId": None}
    if journal is not None:
        differences = []
        if document["content_revision"] != revision:
            differences.append(REVISION_CHANGED)
        if document["edited"]:
            differences.append(FIELDS_EDITED)
        if not proposal.get("planHash"):
            differences.append(NO_JOURNAL_PROPOSED)
        elif _journal_hash(db, tenant_id, journal) != proposal["planHash"]:
            differences.append(JOURNAL_DIFFERS)
        if journal["reversed"]:  # posted, then undone by a reversal: never agreement
            differences.append(POSTING_REVERSED)
        counted, why = _counted(_person(db, tenant_id, journal["posted_by"]), journal["at"], row["created_at"])
        agreed = not differences
        return {**base, "decision": POSTED, "counted": counted, "notCounted": why, "agreed": agreed,
                "differences": differences, "decidedAt": _iso(journal["at"]),
                "decidedBy": str(journal["posted_by"]) if journal["posted_by"] else None,
                "accountId": base["proposedAccountId"] if agreed else None}
    if document["excluded_at"] is not None:
        counted, why = _counted(_person(db, tenant_id, document["excluded_by"]), document["excluded_at"],
                                row["created_at"])
        return {**base, "decision": SET_ASIDE, "counted": counted, "notCounted": why, "agreed": False,
                "differences": [NOT_POSTED], "decidedAt": _iso(document["excluded_at"]),
                "decidedBy": str(document["excluded_by"]) if document["excluded_by"] else None, "accountId": None}
    return None


# ------------------------------------------------------------------------------------------------ bank

_MATCHED = """
        SELECT c.record_id, d.reviewer_id AS actor, d.confirmed_at AS at FROM reconciliation_candidates c
        JOIN LATERAL (SELECT * FROM reconciliation_decisions x WHERE x.candidate_id=c.id AND x.tenant_id=c.tenant_id
            ORDER BY x.confirmed_at DESC, x.id DESC LIMIT 1) d ON d.decision='confirmed'
        WHERE c.tenant_id={tenant} AND c.bank_transaction_id={line}::uuid AND c.status='confirmed'
        UNION ALL
        SELECT l.record_id, l.created_by AS actor, l.created_at AS at FROM settlements s
        JOIN settlement_allocations l ON l.settlement_id=s.id AND l.tenant_id=s.tenant_id AND l.status='active'
        WHERE s.tenant_id={tenant} AND s.source_type='bank_import' AND s.source_id={line}::uuid AND s.status='recorded'
          AND NOT EXISTS (SELECT 1 FROM settlement_allocations undo WHERE undo.tenant_id=l.tenant_id
              AND undo.reverses_allocation_id=l.id)"""


def _matched_records(db, tenant_id, line_id) -> list[Mapping]:
    """The records a person or agent matched this line to: confirmed matches and active payment allocations."""
    return db.execute(_MATCHED.format(tenant="%(t)s", line="%(line)s") + " ORDER BY at",
                      {"t": tenant_id, "line": str(line_id)}).fetchall()


def bank_outcome(db, tenant_id, row: Mapping) -> dict | None:
    """The person's decision on a Bank agent proposal, compared with it; None while the line is still open."""
    proposal = row["proposal"] or {}
    picked = (proposal.get("match") or {}).get("recordId")
    line = db.execute("""SELECT t.id, t.status, t.recorded_document_id, h.created_at AS recorded_at,
            h.created_by AS recorded_by
        FROM bank_transactions t
        LEFT JOIN erp_document_headers h ON h.id=t.recorded_document_id AND h.tenant_id=t.tenant_id
        WHERE t.tenant_id=%s AND t.id=%s::uuid""", (tenant_id, row["subject_id"])).fetchone()
    if line is None:
        return None
    vendor_record = picked
    base = {"rule": BANK_RULE, "proposedRecordId": picked}
    matched = _matched_records(db, tenant_id, line["id"])
    if matched:
        records = sorted({str(item["record_id"]) for item in matched})
        actor, at = matched[-1]["actor"], matched[-1]["at"]
        agreed = picked is not None and records == [str(picked)]
        differences = [] if agreed else [MATCHED_WITHOUT_PICK if picked is None else OTHER_RECORD]
        decision, decided_by, decided_at = MATCHED, actor, at
        person = all(_person(db, tenant_id, item["actor"]) for item in matched)
        vendor_record = picked or records[0]
        extra = {"matchedRecordIds": records}
    else:
        coding = db.execute("""SELECT user_id, created_at FROM current_bank_coding
            WHERE tenant_id=%s AND bank_transaction_id=%s::uuid""", (tenant_id, line["id"])).fetchone()
        if coding is not None:
            decision, decided_by, decided_at = CODED, coding["user_id"], coding["created_at"]
            person = _person(db, tenant_id, decided_by)
        elif line["recorded_document_id"] is not None:
            decision, decided_by, decided_at = RECORDED, line["recorded_by"], line["recorded_at"]
            person = _person(db, tenant_id, decided_by)
        elif line["status"] == "ignored":
            # bank_transactions keeps no actor for "ignore"; only a person's screen sets it today.
            decision, decided_by, decided_at, person = IGNORED, None, None, True
        else:
            return None
        agreed = picked is None
        differences = [] if agreed else [NOT_MATCHED]
        extra = {"matchedRecordIds": []}
    vendor = None
    if vendor_record:
        found = db.execute("SELECT vendor_id FROM standardised_records WHERE tenant_id=%s AND id=%s::uuid",
                           (tenant_id, str(vendor_record))).fetchone()
        vendor = str(found["vendor_id"]) if found and found["vendor_id"] else None
    counted, why = _counted(person, decided_at, row["created_at"])
    return {**base, **extra, "decision": decision, "counted": counted, "notCounted": why, "agreed": agreed,
            "differences": differences, "decidedAt": _iso(decided_at),
            "decidedBy": str(decided_by) if decided_by else None, "vendorId": vendor, "accountId": None}


# ------------------------------------------------------------------------------------------------ bank payments

# The payment journals of a line that cover one of the proposed allocations ({ids}, an array of text). The two prefixes
# are the posting's own (accounting.BANK_PAYMENT_KEY_PREFIX and BANK_ALLOCATION_SOURCE_PREFIX); a journal with another
# key is from before them and covers the whole settlement.
_PAYMENT = """SELECT j.id, j.status, j.journal_date, j.posted_by, COALESCE(j.posted_at, j.created_at) AS at
    FROM settlements s JOIN journal_headers j ON j.tenant_id=s.tenant_id AND j.source_type='settlement'
        AND j.source_id=s.id AND j.status IN ('posted','reversed')
    WHERE s.tenant_id={tenant} AND s.source_type='bank_import' AND s.source_id={line}::uuid
      AND (NOT starts_with(j.idempotency_key, 'bank-payment:') OR EXISTS (SELECT 1 FROM journal_lines pl
          WHERE pl.tenant_id=j.tenant_id AND pl.journal_id=j.id AND starts_with(pl.source_field, 'bank-allocation:')
            AND substr(pl.source_field, 17)=ANY({ids})))"""
_UNDONE = """SELECT u.created_by, u.created_at AS at FROM settlement_allocations u
    WHERE u.tenant_id={tenant} AND u.reverses_allocation_id::text=ANY({ids})"""


def payment_outcome(db, tenant_id, row: Mapping) -> dict | None:
    """What people did with the payment the Bank agent proposed; None while it is neither posted nor undone."""
    proposal = row["proposal"] or {}
    ids = [item["id"] for item in proposal.get("allocations") or []]
    values = {"t": tenant_id, "line": row["subject_id"], "ids": ids}
    names = {"tenant": "%(t)s", "line": "%(line)s", "ids": "%(ids)s::text[]"}
    journal = db.execute(_PAYMENT.format(**names) + " ORDER BY at, j.id LIMIT 1", values).fetchone()
    undone = None if journal else db.execute(_UNDONE.format(**names) + " ORDER BY at LIMIT 1", values).fetchone()
    if journal is None and undone is None:
        return None
    vendor = db.execute("""SELECT r.vendor_id FROM settlement_allocations l
        JOIN standardised_records r ON r.id=l.record_id AND r.tenant_id=l.tenant_id
        WHERE l.tenant_id=%(t)s AND l.id::text=ANY(%(ids)s::text[]) AND r.vendor_id IS NOT NULL
        ORDER BY l.created_at, l.id LIMIT 1""", values).fetchone()
    base = {"rule": PAYMENT_RULE, "allocationIds": ids, "vendorId": str(vendor["vendor_id"]) if vendor else None,
            "accountId": None}
    newer = db.execute("""SELECT 1 FROM agent_actions a WHERE a.tenant_id=%s AND a.action=%s AND a.mode='shadow'
          AND a.subject_id=%s AND a.seq > (SELECT seq FROM agent_actions WHERE id=%s AND tenant_id=%s)
          AND a.proposal->'allocations' @> (SELECT COALESCE(jsonb_agg(jsonb_build_object('id', x)), '[]'::jsonb)
              FROM unnest(%s::text[]) x) LIMIT 1""",
                       (tenant_id, PAYMENT_ACTION, row["subject_id"], row["id"], tenant_id, ids)).fetchone()
    if newer is not None:
        return {**base, "decision": SUPERSEDED, "counted": False, "notCounted": NEWER_PROPOSAL, "agreed": None,
                "differences": [], "decidedAt": None, "decidedBy": None}
    if journal is not None:
        decision, person, at = POSTED, journal["posted_by"], journal["at"]
        differences = [] if _payment_as_proposed(db, tenant_id, journal, proposal.get("journal") or {}) \
            else [JOURNAL_DIFFERS]
        if journal["status"] == "reversed":
            differences.append(POSTING_REVERSED)
    else:
        decision, person, at, differences = UNMATCHED, undone["created_by"], undone["at"], [MATCH_UNDONE]
    counted, why = _counted(_person(db, tenant_id, person), at, row["created_at"])
    return {**base, "decision": decision, "counted": counted, "notCounted": why, "agreed": not differences,
            "differences": differences, "decidedAt": _iso(at), "decidedBy": str(person) if person else None}


def _payment_as_proposed(db, tenant_id, journal: Mapping, proposed: Mapping) -> bool:
    lines = db.execute("SELECT account_id, debit, credit FROM journal_lines WHERE journal_id=%s AND tenant_id=%s",
                       (journal["id"], tenant_id)).fetchall()
    written = sorted((str(line["account_id"]), Decimal(line["debit"]), Decimal(line["credit"])) for line in lines)
    planned = sorted((str(line["accountId"]), Decimal(line["debit"]), Decimal(line["credit"]))
                     for line in proposed.get("lines") or [])
    return _iso(journal["journal_date"]) == proposed.get("journalDate") and written == planned


RULES: dict[str, Callable[..., dict | None]] = {BILLS_ACTION: bills_outcome, BANK_ACTION: bank_outcome,
                                                PAYMENT_ACTION: payment_outcome}
_PROPOSED_IDS = "ARRAY(SELECT x->>'id' FROM jsonb_array_elements(COALESCE(a.proposal->'allocations', '[]')) x)"

# When each rule above has an answer, as a condition on the proposal ``a``. Only the order of reading depends on it: if
# the two ever differed, a proposal would be read later, not lost.
DECIDED = {
    BILLS_ACTION: """EXISTS (SELECT 1 FROM documents d WHERE d.tenant_id=a.tenant_id AND d.id=a.subject_id::uuid
        AND (d.excluded_at IS NOT NULL OR EXISTS (SELECT 1 FROM journal_headers j WHERE j.tenant_id=a.tenant_id
            AND j.source_type='document' AND j.source_id=d.id AND j.status IN ('posted','reversed'))))""",
    BANK_ACTION: f"""EXISTS (SELECT 1 FROM bank_transactions t WHERE t.tenant_id=a.tenant_id AND t.id=a.subject_id::uuid
        AND (t.status='ignored' OR t.recorded_document_id IS NOT NULL
            OR EXISTS (SELECT 1 FROM current_bank_coding b WHERE b.tenant_id=a.tenant_id AND b.bank_transaction_id=t.id)
            OR EXISTS ({_MATCHED.format(tenant="a.tenant_id", line="a.subject_id")})))""",
    PAYMENT_ACTION: " OR ".join(
        f"EXISTS ({sql.format(tenant='a.tenant_id', line='a.subject_id', ids=_PROPOSED_IDS)})"
        for sql in (_PAYMENT, _UNDONE)),
}
DECIDED_SQL = "CASE a.action " + " ".join(f"WHEN '{action}' THEN ({sql})" for action, sql in DECIDED.items()) + \
    " ELSE false END"


# ------------------------------------------------------------------------------------------------ the run

def _waiting(db, tenant_id, limit: int, since=None) -> list[Mapping]:
    """The proposals with no outcome, the decided ones first (``DECIDED``), then in the order they were written."""
    return db.execute(f"""SELECT a.id, a.action, a.subject_type, a.subject_id, a.tier, a.lane, a.reasons, a.proposal,
            a.created_at
        FROM agent_actions a
        WHERE a.tenant_id=%s AND a.mode='shadow' AND a.action = ANY(%s)
          AND (%s::timestamptz IS NULL OR a.created_at>=%s::timestamptz)
          AND NOT EXISTS (SELECT 1 FROM agent_action_events e WHERE e.tenant_id=a.tenant_id AND e.action_id=a.id
              AND e.event_type=%s)
        ORDER BY {DECIDED_SQL} DESC, a.seq LIMIT %s""", (tenant_id, list(RULES), since, since, EVENT, limit)).fetchall()


def _evidence(db, tenant_id, row: Mapping, company: str) -> str:
    from services.agents import levels
    if company == levels.REPLAY:
        return levels.REPLAY
    if row["action"] == BILLS_ACTION and levels.document_is_replay(db, tenant_id, row["subject_id"]):
        return levels.REPLAY
    if row["action"] in (BANK_ACTION, PAYMENT_ACTION) and levels.bank_line_is_replay(db, tenant_id, row["subject_id"]):
        return levels.REPLAY
    return levels.LIVE


def _detail(db, tenant_id, row: Mapping, company: str) -> dict | None:
    """The outcome event of one proposal, or None while nobody has decided it."""
    outcome = RULES[row["action"]](db, tenant_id, row)
    return outcome and {**outcome, "evidence": _evidence(db, tenant_id, row, company), "proposalTier": row["tier"],
                        "wouldBeAutomatic": would_be_automatic(row), "lanes": lanes_of(row)}


def unrecorded(db, tenant_id, *, since=None, limit: int = LIMIT) -> list[tuple[Mapping, dict]]:
    """What the next run would record, for proposals written since then. Writes nothing (``evidence.read``)."""
    from services.agents import levels
    company = levels.evidence_kind(db, tenant_id)
    found = ((row, _detail(db, tenant_id, row, company)) for row in _waiting(db, tenant_id, limit, since))
    return [(row, detail) for row, detail in found if detail is not None]


def record(db, tenant_id, *, limit: int = LIMIT) -> dict:
    """Append one outcome event to each decided shadow proposal that has none. Returns the counts."""
    from services.agents import evidence, ledger, levels
    evidence.lock(db, tenant_id)
    company = levels.evidence_kind(db, tenant_id)
    recorded = waiting = 0
    for row in _waiting(db, tenant_id, limit):
        detail = _detail(db, tenant_id, row, company)
        if detail is None:
            waiting += 1
            continue
        ledger.append_event(db, ledger.system_actor(tenant_id), action_id=row["id"], event_type=EVENT,
                            reason=detail["decision"], detail=detail)
        recorded += 1
    return {"recorded": recorded, "waiting": waiting, "evidence": company}


def _stopped(db, tenant_id) -> bool:
    """The company's stop switch, a platform hold over it, or this agent paused (``policy_store.stops``)."""
    from services.agents import policy_store
    stops = policy_store.stops(db, tenant_id)
    return stops["company"] or AGENT in stops["agents"]


def process(db, tenant_id, *, limit: int = LIMIT) -> dict:
    from services.agents import levels, policy_store
    policy_store.share_stops(db, tenant_id)  # a stop or a hold waits for this run, and this run sees one set before it
    if _stopped(db, tenant_id):
        return {"recorded": 0, "skipped": STOPPED}
    result = record(db, tenant_id, limit=limit)
    return {**result, **levels.refresh(db, tenant_id), "at": datetime.now(UTC).isoformat()}


def _connect():
    from database.connection import connect
    return connect()


def run(job: dict) -> dict:
    """The dispatcher's entry point. With ``AGENTS`` off it reads and writes nothing."""
    from services.agents import dispatcher
    if not dispatcher.enabled():
        return {"recorded": 0, "skipped": AGENTS_OFF}
    with _connect() as db, db.transaction():
        return process(db, job["tenant_id"])
