"""What customers owe the company and what the company owes: one definition for every page (audit 29 Nov, #7).

The primary figure is the posted balance of the receivables / payables control account at the as-of date: the open
invoices or bills from the ageing, net of receipts, payments and credits posted on account and not yet allocated to
one of them. It is the figure on the balance sheet. The Dashboard, the Business summary and Insights all show this
figure via ``owed_position``; a page that shows another slice (overdue only, due in the next 30 days) labels it.

Read only. Nothing here posts or re-derives accounting.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from services.routes.home.lanes import POSTED_JOURNAL_FOR_RECORD
from services.routes.reporting import financial
from services.routes.reporting.financial import ZERO

OVERDUE_LIMIT = 10
DEFINITION = "posted_control_account"
SIDES = {
    "receivables": {"items": "invoices", "settled": "receipts and credits", "one": "an invoice",
                    "paid": "received"},
    "payables": {"items": "bills", "settled": "payments and credits", "one": "a bill",
                 "paid": "paid"},
}


def _day(value: date) -> str:
    return f"{value.day} {value:%b %Y}"


def _rm(value: Decimal) -> str:
    return f"RM {value:,.2f}"


def account_balances(db, tenant, as_of: date) -> dict:
    """Posted debit-minus-credit per ledger account at ``as_of`` (the balance sheet's figures)."""
    return {row["account_id"]: row["debit"] - row["credit"] for row in financial._account_balances(db, tenant, as_of)}


def control_balance(db, tenant, balances: dict, report_type: str) -> Decimal:
    """The receivables or payables control account's posted balance, found as the ageing finds the account."""
    _, _, purpose = financial.AGEING_TYPES[report_type]
    account = db.execute("""SELECT COALESCE(
            (SELECT account_id FROM erp_posting_accounts WHERE tenant_id=%(tenant)s AND purpose=%(purpose)s),
            (SELECT id FROM ledger_accounts WHERE tenant_id=%(tenant)s AND code=%(code)s
                AND account_type=%(account_type)s)) AS id""",
                         {"tenant": tenant, "purpose": purpose, "code": financial.DEFAULT_CODES[purpose],
                          "account_type": financial.PURPOSE_TYPES[purpose]}).fetchone()["id"]
    net = balances.get(account, ZERO)
    return net if report_type == "receivables" else -net


def _unposted(db, tenant, rows: list[dict]) -> Decimal:
    """Approved scanned open items with no posted journal yet: in the ageing, not yet in the control account."""
    scanned = {r["itemId"]: r["outstanding"] for r in rows if r["source"] == "scanned" and r.get("itemId")}
    if not scanned:
        return ZERO
    found = db.execute(f"""SELECT r.id FROM standardised_records r
        WHERE r.tenant_id=%s AND r.id=ANY(%s::uuid[]) AND NOT {POSTED_JOURNAL_FOR_RECORD}""",
                       (tenant, list(scanned))).fetchall()
    return sum((scanned[str(row["id"])] for row in found), ZERO)


def basis_text(report_type: str, as_of: date) -> str:
    side = SIDES[report_type]
    return (f"Posted balance at {_day(as_of)}, as on the balance sheet: posted {side['items']} less "
            f"{side['settled']} not yet allocated to {side['one']}.")


def owed_side(db, tenant, as_of: date, report_type: str, balances: dict | None = None) -> tuple[dict, list[dict]]:
    """The primary figure for one side, with the ageing it comes from, and the largest overdue items."""
    if balances is None:
        balances = account_balances(db, tenant, as_of)
    side = SIDES[report_type]
    report = financial._ageing(db, tenant, as_of, report_type, ids=True)
    control = control_balance(db, tenant, balances, report_type)
    overdue = [r for r in report["rows"] if r["bucket"] != "current"]
    rows = [{"contactName": r["contactName"], "documentNumber": r["documentNumber"],
             "documentDate": r["documentDate"], "dueDate": r["dueDate"], "outstanding": r["outstanding"],
             "daysOverdue": (as_of - (r["dueDate"] or r["documentDate"])).days}
            for r in overdue]
    rows.sort(key=lambda r: (-r["outstanding"], -r["daysOverdue"], r["documentNumber"] or ""))
    open_items = report["totals"]["total"]
    # The open items differ from the control account by approved scans not yet posted and by what was posted on
    # account and not yet allocated to an invoice or bill. Both are shown, not hidden.
    unposted = _unposted(db, tenant, report["rows"])
    unallocated = open_items - control
    on_account = unallocated - unposted
    parts = []
    if unposted:
        parts.append(f"less {_rm(unposted)} approved but not yet posted")
    if on_account > ZERO:
        parts.append(f"less {_rm(on_account)} {side['paid']} on account, not yet allocated")
    elif on_account < ZERO:
        parts.append(f"plus {_rm(-on_account)} posted and not in the ageing")
    note = f"Open {side['items']} {_rm(open_items)} " + " and ".join(parts) + "." if parts else None
    totals = {"total": control, "openItems": open_items, "unallocated": unallocated,
              "unposted": unposted, "onAccount": on_account,
              "overdue": sum((r["outstanding"] for r in overdue), ZERO),
              "overdueCount": len(overdue), "openCount": len(report["rows"]),
              "buckets": {bucket: report["totals"][bucket] for bucket in report["buckets"]},
              "asOf": as_of, "definition": DEFINITION, "basis": basis_text(report_type, as_of), "note": note,
              "overdueBasis": f"Open {side['items']} past their due date at {_day(as_of)} (ageing)."}
    return totals, rows[:OVERDUE_LIMIT]


def owed_position(db, tenant, as_of: date, balances: dict | None = None) -> dict:
    """Both sides at ``as_of``: ``{"asOf", "receivables", "payables"}``, each as ``owed_side`` totals."""
    if balances is None:
        balances = account_balances(db, tenant, as_of)
    return {"asOf": as_of,
            "receivables": owed_side(db, tenant, as_of, "receivables", balances)[0],
            "payables": owed_side(db, tenant, as_of, "payables", balances)[0]}
