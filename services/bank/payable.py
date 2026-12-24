"""Whether an approved record is still owed as far as the books know (FIXES-17A1).

A bill whose journal was reversed and not posted again has no payable to settle, so it is not offered as a bank match and
no lane confirms one. A record never posted stays a match (it may be posted after), and so does one posted again.
A payment, a payment voucher and a credit note are not allocated to such a bill either (FIXES-18C).

A bill that an earlier payment settled in full is not offered either (FIXES-18F1): the bank line is the bank's copy of that
payment, so the line is offered the payment voucher or receipt.
"""
from __future__ import annotations

from fastapi import HTTPException

REVERSED_DETAIL = ("This bill or invoice was reversed in the ledger, so there is nothing to match the payment to. "
                   "Post it again first, or match the bank line to another record.")
REVERSED_PAYMENT = ("This document pays or credits a bill or invoice that was reversed in the ledger, so there is nothing to "
                    "settle. Post the bill or invoice again first, or take it off this document.")


def record_payable(alias: str = "r") -> str:
    """SQL predicate: the record ``alias`` has a posted journal, or none of its journals was reversed."""
    journal = (f"SELECT 1 FROM journal_headers bill WHERE bill.tenant_id={alias}.tenant_id "
               f"AND bill.source_type IN ('document','adjustment') AND bill.source_id={alias}.document_id")
    return f"(EXISTS ({journal} AND bill.status='posted') OR NOT EXISTS ({journal} AND bill.status='reversed'))"


def record_offered(alias: str = "r") -> str:
    """SQL predicate: a bank line may be offered the record ``alias``. It is payable, and earlier payments have not settled
    it in full. An undone payment counts no more, and a record nobody paid is offered whatever amount due it prints."""
    from services.routes.home.lanes import OUTSTANDING

    outstanding = OUTSTANDING.replace("r.", f"{alias}.")
    return (f"({record_payable(alias)} AND ({outstanding} > 0 "
            f"OR {outstanding} = COALESCE({alias}.amount_due, {alias}.total_amount) OR {outstanding} IS NULL))")


def refuse_reversed_records(db, tenant_id, record_ids, detail: str = REVERSED_DETAIL) -> None:
    """Raise 409 (``detail``) when a person sets money against a record that is not payable, for example from a page
    opened before the reversal. The journals are locked first, so a reversal about to commit is waited for and then seen. Take the bank
    line, the settlement and the records first."""
    ids = [str(record_id) for record_id in record_ids]
    db.execute("""SELECT j.id FROM journal_headers j JOIN standardised_records r
            ON r.tenant_id=j.tenant_id AND r.document_id=j.source_id
        WHERE j.tenant_id=%s AND j.source_type IN ('document','adjustment') AND r.id=ANY(%s::uuid[])
        ORDER BY j.id FOR SHARE OF j""", (tenant_id, ids)).fetchall()
    if not_payable(db, tenant_id, ids):
        raise HTTPException(409, detail)


def not_payable(db, tenant_id, record_ids) -> set[str]:
    """Which of these records are not, as text ids."""
    ids = [str(record_id) for record_id in record_ids]
    if not ids:
        return set()
    return {str(row["id"]) for row in db.execute(
        f"""SELECT r.id FROM standardised_records r
            WHERE r.tenant_id=%s AND r.id=ANY(%s::uuid[]) AND NOT {record_payable('r')}""", (tenant_id, ids)).fetchall()}
