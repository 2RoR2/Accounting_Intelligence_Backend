"""The ``bank.match.unique`` lane (plan 5.5; AG-25, docs/specs/AG-25.md): the Bank agent confirms a bank match that
is unique by amount, date and name, at tier 1, when the statement gives no reference to match by.

| Lane | What runs | Tier | Facts beyond ``lane_on`` | Limit |
|---|---|---|---|---|
| ``bank.match.unique`` | ``bank.confirm_match`` (a status change; no journal) | 1 | the seven of ``services/agents/facts/bank_unique.py`` | None |

The matching rules store a candidate only for an exact reference, and the action confirms a stored candidate. So this
lane has one step of its own, ``prepare``: under the locks of everything the confirmation reads or changes, it works
the facts out again and stores the candidate. The Bank playbook calls it inside the savepoint of the confirmation, so a
refusal at any point leaves nothing behind.

Like every lane it is off for every company until a local admin switches it on and confirms its figures
(``policy_store.set_lane``). Nothing in this package switches it on. Zero wrong matches in the replay is required before
the switch may be offered.
"""
from __future__ import annotations

from dataclasses import replace

from services.agents.lanes import Lane

NAME = "bank.match.unique"
ACTION = "bank.confirm_match"
FACTS = ("bank_amount_unique", "bank_date_near", "bank_payee_agrees", "bank_no_rival", "bank_record_payable",
         "bank_number_not_another", "bank_period_not_completed")
REASON_CODES = ("EXACT_AMOUNT", "CURRENCY_MATCH", "DIRECTION_MATCH", "UNIQUE_AMOUNT", "DATE_NEAR", "PAYEE_AGREES")

LANES = (
    Lane(name=NAME, action=ACTION, tier="tier1", facts=FACTS, limit=None, start_sample="new_lane",
         description="Confirm a bank match that is the only one for its amount, near the invoice or due date, with a "
                     "payee name that agrees, when nothing else could explain the payment. Posts no journal; a person "
                     "reverses it with a reason."),
)

# Why the lane did not confirm a line its facts let through (the shadow proposal's evidence, ``notActed``).
NO_MATCH = "no_match"
ROW_BUSY = "row_busy"  # a person, or another request, is working on the line, the record or its journal
LINES_CHANGED = "lines_changed"
CHANGED = "facts_changed"
DECIDED_BEFORE = "candidate_decided_before"
OTHER_CANDIDATE = "other_candidate_proposed"

# Every bank line the confirmation will change: this one, and those with a proposed suggestion for the same record. The
# order is AG-38's (services/bank/match_lock.py), taken here before the candidate exists.
_LINES = """SELECT b.id FROM bank_transactions b WHERE b.tenant_id=%(t)s AND (b.id=%(line)s OR EXISTS (
        SELECT 1 FROM reconciliation_candidates c WHERE c.tenant_id=b.tenant_id AND c.bank_transaction_id=b.id
          AND c.record_id=%(record)s AND c.status='proposed'))
    ORDER BY b.id"""


class NotReady(Exception):
    """The match cannot be confirmed now. ``why`` goes to the shadow proposal."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def prepare(db, tenant_id, line, chosen):
    """Lock, check again and store the candidate the action confirms. Returns ``chosen`` with its candidate id, or raises
    ``NotReady``. Call it inside a savepoint.

    No row lock waits: a run keeps the locks of the lines it confirmed earlier, so waiting here for a person who waits for
    one of those would be a deadlock, whatever the order. The person's work goes on; the line stays with a person."""
    from psycopg.errors import LockNotAvailable

    from services.agents import ledger
    from services.agents.facts import bank_unique
    from services.agents.facts.policy import FactContext

    if chosen is None:
        raise NotReady(NO_MATCH)
    keys = {"t": tenant_id, "line": line["id"], "record": chosen.record_id}
    ledger.lock(db, tenant_id)  # the last advisory lock of policy_store.LOCK_ORDER, before any row
    try:
        locked = [row["id"] for row in db.execute(_LINES + " FOR UPDATE OF b NOWAIT", keys).fetchall()]
        record = db.execute("""SELECT document_id FROM standardised_records WHERE id=%(record)s AND tenant_id=%(t)s
            FOR UPDATE NOWAIT""", keys).fetchone()
        if record is None:
            raise NotReady(NO_MATCH)
        # A reversal takes its journal's row, so it waits until this match is saved, or was first and is read below.
        db.execute("""SELECT id FROM journal_headers WHERE tenant_id=%s AND source_type IN ('document','adjustment')
            AND source_id=%s ORDER BY id FOR SHARE NOWAIT""", (tenant_id, record["document_id"])).fetchall()
    except LockNotAvailable:
        raise NotReady(ROW_BUSY) from None
    # A suggestion for this record needs the record's lock, so from here the set of lines cannot grow.
    if [row["id"] for row in db.execute(_LINES, keys).fetchall()] != locked:
        raise NotReady(LINES_CHANGED)
    ctx = FactContext(db=db, tenant_id=tenant_id, snapshot={},
                      inputs={"bankTransactionId": str(line["id"]), "recordId": chosen.record_id})
    if not all(bank_unique.FACTS[name](ctx) for name in FACTS):
        raise NotReady(CHANGED)
    stored = db.execute("""SELECT id, record_id, status FROM reconciliation_candidates
        WHERE tenant_id=%(t)s AND bank_transaction_id=%(line)s""", keys).fetchall()
    if len(locked) > 1 or any(row["status"] == "proposed" and str(row["record_id"]) != chosen.record_id
                              for row in stored):  # another line for this record, or another record for this line
        raise NotReady(OTHER_CANDIDATE)
    own = next((row for row in stored if str(row["record_id"]) == chosen.record_id), None)
    if own is not None and own["status"] != "proposed":
        raise NotReady(DECIDED_BEFORE)
    if own is None:
        from psycopg.types.json import Jsonb
        own = db.execute("""INSERT INTO reconciliation_candidates
                (tenant_id, bank_transaction_id, record_id, reason_codes, proposed_by)
            VALUES (%s, %s, %s, %s, 'rules') RETURNING id""",
                         (tenant_id, line["id"], chosen.record_id, Jsonb(list(REASON_CODES)))).fetchone()
    return replace(chosen, candidate_id=str(own["id"]))
