"""The facts of the ``bank.payment`` lane (AG-26, docs/specs/AG-26.md).

Each fact takes only ``bankTransactionId`` from its inputs and reads the rest from the database, for one company. Each is
a list of problems, and passes when that list is empty: a missing row or an unknown value is a problem, and an error
fails the fact (``policy_store.gather_facts``). ``why`` gives the same problems as codes, for the proposal a person reads.

- ``payment_one_full_bill``: the line pays exactly one bill, in full, and nothing else pays that bill. The bill is
  approved and posted, and no payment of this line was ever posted.
- ``payment_match_trusted``: people made the match; or the Bank agent did, live, inside a match lane that meets AG-12's
  threshold on this company's live evidence and is not suspended here.
- ``payment_line_not_flagged``: the amount check of the bank page gives an answer, and the answer is not a flag.

**A suspended source.** When a person undoes a match an agent made, the payment lane takes no more matches of that lane
until a local admin restarts it. This is worked out from the undo itself, so it holds from the moment the undo is
committed. The playbook also writes it as a pause under ``source_key(lane)``, which people see and a local admin lifts.
The match lane itself goes on.

The callers hold ``policy_store.share_sources``: an undo waits for them, or is seen by them.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from decimal import Decimal
from uuid import UUID

log = logging.getLogger(__name__)

MATCH_ACTION = "bank.confirm_match"
SOURCE_PREFIX = "bank.payment.source."  # agent_lane_state.lane: matches of the lane named after it are not paid here
LEDGER_CURRENCY = "MYR"
NOT_FOUND = "not_found"

# The allocations of a settlement that count: active, and not undone by a later row.
_EFFECTIVE = """l.status='active' AND NOT EXISTS (SELECT 1 FROM settlement_allocations undo
    WHERE undo.tenant_id=l.tenant_id AND undo.reverses_allocation_id=l.id)"""


def _routes():
    """The bank route module, with the application loaded first (a route module imported before it is a cycle)."""
    import main  # noqa: F401
    from services.routes.bank import routes as bank
    return bank


def _line(db, tenant_id, line_id):
    try:
        wanted = UUID(str(line_id))
    except ValueError:
        return None
    return db.execute("""SELECT t.*, i.source_bank_account_ref FROM bank_transactions t
        JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE t.id=%s AND t.tenant_id=%s AND i.status='confirmed'""", (wanted, tenant_id)).fetchone()


def _allocations(db, tenant_id, line) -> list[Mapping]:
    return db.execute(f"""SELECT l.id, l.record_id, l.amount, l.created_by FROM settlements s
        JOIN settlement_allocations l ON l.settlement_id=s.id AND l.tenant_id=s.tenant_id
        WHERE s.tenant_id=%s AND s.source_type='bank_import' AND s.source_id=%s AND {_EFFECTIVE}
        ORDER BY l.created_at, l.id""", (tenant_id, line["id"])).fetchall()


# ------------------------------------------------------------------------------------------------ one bill, in full

def _bill_problems(db, tenant_id, line_id) -> list[str]:
    line = _line(db, tenant_id, line_id)
    if line is None:
        return [NOT_FOUND]
    found = []
    amount = abs(line["signed_amount_decimal"] or Decimal(0))
    if line["direction"] != "money_out":
        found.append("money_in")
    if (line["currency"] or "").strip() != LEDGER_CURRENCY:
        found.append("not_myr")
    if line["posted_date"] is None:
        found.append("no_date")
    if line["recorded_document_id"] is not None:
        found.append("recorded_as_document")
    settlement = db.execute("""SELECT id, amount, status, direction, currency FROM settlements
        WHERE tenant_id=%s AND source_type='bank_import' AND source_id=%s""", (tenant_id, line["id"])).fetchone()
    allocations = _allocations(db, tenant_id, line)
    if settlement is None or not allocations:
        return [*found, "not_matched"]
    if (settlement["status"] != "recorded" or settlement["amount"] != amount
            or settlement["direction"] != line["direction"] or settlement["currency"] != line["currency"]):
        found.append("settlement_differs")
    if db.execute("""SELECT 1 FROM journal_headers WHERE tenant_id=%s AND source_type='settlement' AND source_id=%s
            AND status IN ('posted','reversed') LIMIT 1""", (tenant_id, settlement["id"])).fetchone():
        found.append("paid_before")
    if sum(item["amount"] for item in allocations) != amount:
        found.append("partial")
    elif line["status"] != "matched":
        found.append("not_matched")
    if len(allocations) > 1:
        return [*found, "split"]
    return [*found, *_record_problems(db, tenant_id, allocations[0])]


def _record_problems(db, tenant_id, allocation) -> list[str]:
    from services.routes.home.lanes import OPEN_ITEM_KINDS
    found = []
    if db.execute(f"""SELECT 1 FROM settlement_allocations l WHERE l.tenant_id=%s AND l.record_id=%s AND l.id<>%s
            AND {_EFFECTIVE} LIMIT 1""", (tenant_id, allocation["record_id"], allocation["id"])).fetchone():
        found.append("many_to_one")
    bill = db.execute("""SELECT r.document_id, r.is_current, r.validation_status, r.category, r.currency,
            COALESCE(r.amount_due, r.total_amount) AS due, d.kind, d.excluded_at
        FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
        WHERE r.id=%s AND r.tenant_id=%s""", (allocation["record_id"], tenant_id)).fetchone()
    if bill is None:
        return [*found, NOT_FOUND]
    if not bill["is_current"] or bill["validation_status"] != "passed":
        found.append("bill_not_current")
    if bill["category"] != "accounts_payable" or bill["kind"] not in OPEN_ITEM_KINDS["accounts_payable"]:
        found.append("not_a_bill")
    if (bill["currency"] or "").strip() != LEDGER_CURRENCY:
        found.append("not_myr")
    if bill["excluded_at"] is not None:
        found.append("set_aside")
    if bill["due"] != allocation["amount"] and "partial" not in found:
        found.append("partial")
    return [*found, *_posting_problems(db, tenant_id, bill["document_id"], allocation["amount"])]


def _posting_problems(db, tenant_id, document_id, amount) -> list[str]:
    """The bill is in the ledger, and its journal owes the supplier this amount."""
    from services.routes.erp import posting
    account = posting.scanned_control_account(db, tenant_id, document_id, "payable")
    if account is None:
        return ["bill_not_posted"]
    owed = db.execute("""SELECT COALESCE(sum(l.credit), 0) AS credit FROM journal_lines l
        WHERE l.tenant_id=%s AND l.account_id=%s AND l.journal_id=(SELECT j.id FROM journal_headers j
            WHERE j.tenant_id=%s AND j.source_type='document' AND j.source_id=%s AND j.status='posted'
            ORDER BY j.posted_at DESC, j.id DESC LIMIT 1)""",
                      (tenant_id, account, tenant_id, document_id)).fetchone()
    return [] if owed["credit"] == amount else ["bill_journal_differs"]


# ------------------------------------------------------------------------------------------------ who made the match

def source_key(lane: str) -> str:
    """The pause that says: the payment lane takes no matches of ``lane``. A local admin lifts it as any lane pause."""
    return SOURCE_PREFIX + lane


def source_proven(lane: str, details: Iterable[Mapping]) -> bool:
    """AG-12's threshold (``shadow.meets_threshold``) over these counted outcomes of the lane's own proposals."""
    import main  # noqa: F401
    from services.routes.agents import shadow
    return shadow.meets_threshold(lane, shadow._tally(details))


def _evidence(db, tenant_id, lane: str) -> list[Mapping]:
    """This company's counted live outcomes for one match lane, as the shadow report reads them."""
    return [row["detail"] for row in db.execute("""SELECT e.detail FROM agent_action_events e
        JOIN agent_actions a ON a.id=e.action_id AND a.tenant_id=e.tenant_id
        WHERE e.tenant_id=%s AND e.event_type='outcome_recorded' AND a.mode='shadow' AND a.action=%s
          AND e.detail->>'counted'='true' AND e.detail->>'evidence'='live'
          AND jsonb_exists(e.detail->'lanes', %s)""", (tenant_id, MATCH_ACTION, lane)).fetchall()]


def source_suspended(db, tenant_id, lane: str) -> bool:
    """Since the last restart, a person undid a match this lane had confirmed: by reversing the match, or by reversing
    the allocation the agent made for it. Read from those rows, not from the pause the playbook writes later."""
    return db.execute("""WITH restart AS (
            SELECT COALESCE(max(created_at), '-infinity'::timestamptz) AS at FROM audit_logs
            WHERE tenant_id=%(t)s AND action='agent_policy.resumed' AND resource=%(key)s),
        made AS (
            SELECT c.id, c.bank_transaction_id, c.record_id, a.actor_id FROM agent_actions a
            JOIN reconciliation_candidates c ON c.tenant_id=a.tenant_id AND c.id::text=a.subject_id
            WHERE a.tenant_id=%(t)s AND a.action=%(action)s AND a.mode='live' AND a.lane=%(lane)s
              AND a.subject_type='reconciliation_candidate'
              AND EXISTS (SELECT 1 FROM agent_action_events e WHERE e.tenant_id=a.tenant_id AND e.action_id=a.id
                  AND e.event_type='executed'))
        SELECT EXISTS (SELECT 1 FROM made
            JOIN reconciliation_decisions d ON d.tenant_id=%(t)s AND d.candidate_id=made.id AND d.decision='reversed'
            JOIN users u ON u.id=d.reviewer_id AND u.role<>'agent', restart WHERE d.confirmed_at > restart.at)
        OR EXISTS (SELECT 1 FROM made
            JOIN settlements s ON s.tenant_id=%(t)s AND s.source_type='bank_import'
                AND s.source_id=made.bank_transaction_id
            JOIN settlement_allocations l ON l.tenant_id=s.tenant_id AND l.settlement_id=s.id
                AND l.record_id=made.record_id AND l.created_by=made.actor_id AND l.status='active'
            JOIN settlement_allocations undo ON undo.tenant_id=l.tenant_id AND undo.reverses_allocation_id=l.id
            JOIN users u ON u.id=undo.created_by AND u.role<>'agent', restart WHERE undo.created_at > restart.at)
        AS undone""", {"t": tenant_id, "key": f"agent_lane_state:{source_key(lane)}", "lane": lane,
                       "action": MATCH_ACTION}).fetchone()["undone"]


def source_problem(db, tenant_id, lane: str) -> str | None:
    """Why the payment lane takes no matches of this lane now, or None."""
    from services.agents import lanes
    if lane not in {item.name for item in lanes.for_action(MATCH_ACTION)}:
        return f"source_unknown:{lane}"
    if source_suspended(db, tenant_id, lane):
        return f"source_suspended:{lane}"
    if not source_proven(lane, _evidence(db, tenant_id, lane)):
        return f"source_below_threshold:{lane}"
    return None


def _match_problems(db, tenant_id, line_id) -> list[str]:
    line = _line(db, tenant_id, line_id)
    if line is None:
        return [NOT_FOUND]
    allocations = _allocations(db, tenant_id, line)
    if not allocations:
        return ["not_matched"]
    found: list[str] = []
    for allocation in allocations:
        found += _maker_problems(db, tenant_id, line, allocation)
    return found


def _maker_problems(db, tenant_id, line, allocation) -> list[str]:
    """Who made this match: the latest confirming decision for the pair, if there is one, and the allocation's maker."""
    decision = db.execute("""SELECT d.reviewer_id, c.id AS candidate_id FROM reconciliation_candidates c
        JOIN reconciliation_decisions d ON d.candidate_id=c.id AND d.tenant_id=c.tenant_id AND d.decision='confirmed'
        WHERE c.tenant_id=%s AND c.bank_transaction_id=%s AND c.record_id=%s
        ORDER BY d.confirmed_at DESC, d.id DESC LIMIT 1""", (tenant_id, line["id"], allocation["record_id"])).fetchone()
    makers = {str(allocation["created_by"])} | ({str(decision["reviewer_id"])} if decision else set())
    roles = {str(row["id"]): row["role"] for row in db.execute(
        "SELECT id, role FROM users WHERE tenant_id=%s AND id=ANY(%s::uuid[])", (tenant_id, sorted(makers))).fetchall()}
    if any(roles.get(maker) not in ("local_admin", "accountant", "agent") for maker in makers):
        return ["match_maker_unknown"]
    agents = sorted(maker for maker in makers if roles[maker] == "agent")
    if not agents:
        return []
    source = decision and db.execute("""SELECT a.lane FROM agent_actions a
        WHERE a.tenant_id=%s AND a.action=%s AND a.mode='live' AND a.subject_type='reconciliation_candidate'
          AND a.subject_id=%s AND a.actor_id::text=ANY(%s) AND a.lane IS NOT NULL
          AND EXISTS (SELECT 1 FROM agent_action_events e WHERE e.tenant_id=a.tenant_id AND e.action_id=a.id
              AND e.event_type='executed')
        ORDER BY a.seq DESC LIMIT 1""", (tenant_id, MATCH_ACTION, str(decision["candidate_id"]), agents)).fetchone()
    if not source:
        return ["match_not_in_the_agent_log"]
    problem = source_problem(db, tenant_id, source["lane"])
    return [problem] if problem else []


# ------------------------------------------------------------------------------------------------ the amount check

def _flag_problems(db, tenant_id, line_id) -> list[str]:
    """The saved answer of the detector in use, or else its read-only calculation. "Not enough history" is an answer."""
    line = _line(db, tenant_id, line_id)
    if line is None:
        return [NOT_FOUND]
    bank = _routes()
    saved = db.execute("""SELECT status, is_anomaly FROM bank_transaction_anomalies
        WHERE bank_transaction_id=%s AND tenant_id=%s AND detector_version=%s""",
                       (line["id"], tenant_id, bank.BANK_ANOMALY_DETECTOR_VERSION)).fetchone()
    if saved:
        return ["flagged"] if saved["is_anomaly"] or saved["status"] == "anomaly" else []
    result = bank._calculate_bank_transaction_anomaly(db, line, line["source_bank_account_ref"])
    if result is None:
        return ["amount_not_checked"]
    return ["flagged"] if result["isAnomaly"] or result["status"] == "anomaly" else []


# ------------------------------------------------------------------------------------------------ the facts

_CHECKS = {"payment_one_full_bill": _bill_problems, "payment_match_trusted": _match_problems,
           "payment_line_not_flagged": _flag_problems}


def payment_one_full_bill(ctx) -> bool:
    return not _bill_problems(ctx.db, ctx.tenant_id, ctx.inputs.get("bankTransactionId"))


def payment_match_trusted(ctx) -> bool:
    return not _match_problems(ctx.db, ctx.tenant_id, ctx.inputs.get("bankTransactionId"))


def payment_line_not_flagged(ctx) -> bool:
    return not _flag_problems(ctx.db, ctx.tenant_id, ctx.inputs.get("bankTransactionId"))


def why(db, tenant_id, line_id) -> list[str]:
    """Every problem of the three facts, once each and in their order. A check that breaks is a problem of its own."""
    found: list[str] = []
    for name, check in _CHECKS.items():
        try:
            with db.transaction():
                found += check(db, tenant_id, line_id)
        except Exception:
            log.warning("BANK_PAYMENT_CHECK_FAILED tenant=%s line=%s fact=%s", tenant_id, line_id, name, exc_info=True)
            found.append(f"error:{name}")
    return list(dict.fromkeys(found))


FACTS = {"payment_one_full_bill": payment_one_full_bill, "payment_match_trusted": payment_match_trusted,
         "payment_line_not_flagged": payment_line_not_flagged}
