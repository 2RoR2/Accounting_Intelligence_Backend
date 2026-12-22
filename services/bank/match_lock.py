"""The bank lines a match confirmation changes, locked first and in one order (docs/specs/AG-38.md, "The lock order").

Confirming a match also sets aside the other suggestions for the same record, and reopens the bank lines those were
for. Two confirmations of one record therefore change each other's line: with only its own line locked, each held what
the other needed. Every other path that closes a line locks the line and then its suggestions, so a confirmation locks
all of its lines first, in id order, and nothing else has to change."""
from __future__ import annotations

# Parameters: the candidate's id, the company. No row when the candidate is not the company's.
CONFIRM_LINES = """SELECT b.id FROM bank_transactions b
    JOIN (SELECT DISTINCT other.bank_transaction_id AS id, other.tenant_id FROM reconciliation_candidates chosen
          JOIN reconciliation_candidates other ON other.tenant_id=chosen.tenant_id
           AND (other.id=chosen.id OR (other.record_id=chosen.record_id AND other.status='proposed'))
          WHERE chosen.id=%s AND chosen.tenant_id=%s) line ON line.id=b.id AND line.tenant_id=b.tenant_id
    ORDER BY b.id FOR UPDATE OF b"""


def lock_confirm_lines(db, tenant_id, candidate_id) -> None:
    db.execute(CONFIRM_LINES, (candidate_id, tenant_id)).fetchall()
