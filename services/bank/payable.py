"""Whether an approved record is still owed as far as the books know (FIXES-17A1).

A bill whose journal was reversed and not posted again has no payable to settle, so it is not offered as a bank match and
no lane confirms one. A record never posted stays a match (it may be posted after), and so does one posted again.
"""
from __future__ import annotations


def record_payable(alias: str = "r") -> str:
    """SQL predicate: the record ``alias`` has a posted journal, or none of its journals was reversed."""
    journal = (f"SELECT 1 FROM journal_headers bill WHERE bill.tenant_id={alias}.tenant_id "
               f"AND bill.source_type IN ('document','adjustment') AND bill.source_id={alias}.document_id")
    return f"(EXISTS ({journal} AND bill.status='posted') OR NOT EXISTS ({journal} AND bill.status='reversed'))"


def not_payable(db, tenant_id, record_ids) -> set[str]:
    """Which of these records are not, as text ids."""
    ids = [str(record_id) for record_id in record_ids]
    if not ids:
        return set()
    return {str(row["id"]) for row in db.execute(
        f"""SELECT r.id FROM standardised_records r
            WHERE r.tenant_id=%s AND r.id=ANY(%s::uuid[]) AND NOT {record_payable('r')}""", (tenant_id, ids)).fetchall()}
