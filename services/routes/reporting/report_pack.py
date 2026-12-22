"""Report pack: the reports accountants use most, each with its own tie-out checks.

Every figure comes from posted MYR journals through the existing report queries (account balances, profit and loss,
balance sheet, posted income and expense by contact, cash and bank accounts). Nothing here posts, estimates or
calculates tax: recorded tax is only what posted documents carried. Each report returns rows, totals and a `checks`
list, where a check names the two figures it compares, so a reader (or the Ask panel) can see why a total is right.

Exports: `format=xlsx` (openpyxl, the Monthly Accounting Pack's writer), `format=csv`, and `format=pdf` (the
dependency-free PDF writer the sales documents and statements of account already use).
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder

from main import _uuid_or_422, connect
from services.routes.accounting.journal_sources import OPENING_JOURNAL
from services.routes.erp.common import money
from services.routes.erp.posting import DEFAULT_CODES, PURPOSE_TYPES
from services.routes.reporting import business_summary, financial
from services.routes.reporting.financial import (
    POSTED_JOURNALS,
    POSTED_LINES,
    ZERO,
    Sheet,
)

CURRENCY = "MYR"
GRID_MONTHS = 12
LINKED_ID_LIMIT = 50


# ---------------------------------------------------------------- shared helpers

def _check(key, label, expected, actual):
    """A tie-out: two figures that must agree. `difference` is actual - expected."""
    if expected is None or actual is None:
        return {"key": key, "label": label, "passed": False, "expected": expected, "actual": actual,
                "difference": None}
    difference = actual - expected
    return {"key": key, "label": label, "passed": difference == ZERO, "expected": expected, "actual": actual,
            "difference": difference}


def _percent(part, whole):
    if not whole:
        return None
    return float(round(Decimal(part) / Decimal(whole) * 100, 1))


def _change(current, previous):
    return {"change": current - previous, "changePercent": _percent(current - previous, abs(previous))}


def _month_end(day):
    return day.replace(day=monthrange(day.year, day.month)[1])


def _shift_month(first, months):
    return business_summary._shift_month(first, months)


def _whole_months(start, end):
    """The number of calendar months start..end covers when it is whole months, else None."""
    if start.day != 1 or end != _month_end(end):
        return None
    return (end.year - start.year) * 12 + end.month - start.month + 1


def _month_to_date(start, end):
    """A month to date: from the 1st to a day before the month's end, in one month (1-29 Nov)."""
    return start.day == 1 and (start.year, start.month) == (end.year, end.month) and end != _month_end(end)


def _same_days(first, day):
    """Day `day` of the month starting `first`, held to the month's last day (31 Mar -> 28 or 29 Feb)."""
    return first.replace(day=min(day, monthrange(first.year, first.month)[1]))


def previous_period(start, end):
    """The period to compare with: whole months move back by the same number of months; a month to date compares with
    the same days of the month before (1-29 Nov with 1-29 Oct, as accountants and Insights do); any other range moves
    back by its own length in days."""
    months = _whole_months(start, end)
    if months:
        return _shift_month(start, -months), start - timedelta(days=1)
    if _month_to_date(start, end):
        first = _shift_month(start, -1)
        return first, _same_days(first, end.day)
    days = (end - start).days + 1
    return start - timedelta(days=days), start - timedelta(days=1)


def _year_before(day):
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)


def same_period_last_year(start, end):
    """The same months a year earlier; a month to date or other range, the same days a year earlier."""
    months = _whole_months(start, end)
    if months:
        first = _year_before(start)
        return first, _month_end(_shift_month(first, months - 1))
    return _year_before(start), _year_before(end)


MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December")


def _day(day):
    return f"{day.day} {MONTH_NAMES[day.month - 1][:3]}"


def period_label(start, end, *, compared=False):
    """How a period reads on screen and in exports: "November 2026", "July to September 2026",
    "November 2026 to date (1-29 Nov)", or for the comparison "October 2026, same days (1-29 Oct)"."""
    months = _whole_months(start, end)
    if months == 1:
        return f"{MONTH_NAMES[start.month - 1]} {start.year}"
    if months:
        first = MONTH_NAMES[start.month - 1] + ("" if start.year == end.year else f" {start.year}")
        return f"{first} to {MONTH_NAMES[end.month - 1]} {end.year}"
    if _month_to_date(start, end):
        month = f"{MONTH_NAMES[start.month - 1]} {start.year}"
        days = f"1-{end.day} {MONTH_NAMES[end.month - 1][:3]}"
        return f"{month}, same days ({days})" if compared else f"{month} to date ({days})"
    if start == end:
        return f"{_day(start)} {start.year}"
    return f"{_day(start)} {start.year} to {_day(end)} {end.year}"


def _period(start, end, *, compared=False):
    return {"fromDate": start, "toDate": end, "label": period_label(start, end, compared=compared)}


def _month_code(value, name="month"):
    if not value:
        raise HTTPException(422, f"Enter {name} in YYYY-MM format.")
    try:
        year, number = (int(part) for part in value.split("-"))
        first = date(year, number, 1)
    except (ValueError, TypeError):
        raise HTTPException(422, f"{name} must be in YYYY-MM format.") from None
    if value != f"{first:%Y-%m}":
        raise HTTPException(422, f"{name} must be in YYYY-MM format.")
    return first


def _control_account(db, tenant, purpose):
    """The posting account for a purpose, found as the existing reports find it (setting, then the default code)."""
    return db.execute("""SELECT COALESCE(
            (SELECT account_id FROM erp_posting_accounts WHERE tenant_id=%(tenant)s AND purpose=%(purpose)s),
            (SELECT id FROM ledger_accounts WHERE tenant_id=%(tenant)s AND code=%(code)s
                AND account_type=%(account_type)s)) AS id""",
                      {"tenant": tenant, "purpose": purpose, "code": DEFAULT_CODES[purpose],
                       "account_type": PURPOSE_TYPES[purpose]}).fetchone()["id"]


# ---------------------------------------------------------------- 7. trial balance

def trial_balance(db, tenant, as_of):
    """Net debit or credit balance of every account with posted entries by `as_of` (income and expense accounts are
    cumulative, as in the Monthly Accounting Pack's trial balance sheet)."""
    rows, gross_debit, gross_credit = [], ZERO, ZERO
    for row in financial._account_balances(db, tenant, as_of):
        gross_debit += row["debit"]
        gross_credit += row["credit"]
        net = row["debit"] - row["credit"]
        if net == ZERO:
            continue
        rows.append({**financial._account(row), "accountType": row["account_type"],
                     "debit": net if net > 0 else ZERO, "credit": -net if net < 0 else ZERO})
    totals = {"debit": sum((r["debit"] for r in rows), ZERO), "credit": sum((r["credit"] for r in rows), ZERO),
              "grossDebit": gross_debit, "grossCredit": gross_credit}
    balance = financial._balance_sheet(db, tenant, as_of)
    checks = [
        _check("debits-equal-credits", "Total debit balances equal total credit balances", totals["debit"], totals["credit"]),
        _check("posted-debits-equal-credits", "Posted debits equal posted credits", gross_debit, gross_credit),
        _check("balance-sheet-balances", "Balance sheet: assets equal liabilities plus equity",
               balance["totalAssets"], balance["totalLiabilitiesAndEquity"]),
    ]
    return {"report": "trial-balance", "title": "Trial balance", "currency": CURRENCY, "asOf": as_of,
            "rows": rows, "totals": totals, "checks": checks,
            "note": "Income and expense accounts show their balance since the books began."}


def _trial_balance_sheet(report):
    rows = [(r["code"], r["name"], r["accountType"], r["debit"], r["credit"]) for r in report["rows"]]
    rows.append(("", "Total", "", report["totals"]["debit"], report["totals"]["credit"]))
    return Sheet("Trial balance", f"As of {report['asOf']}", ("Code", "Account", "Type", "Debit", "Credit"), rows,
                 report["note"])


# ---------------------------------------------------------------- 1 and 2. sales by customer, purchases by supplier

CONTACT_REPORTS = {
    "sales-by-customer": ("income", "Sales by customer", "Customer", "totalIncome", "Total sales"),
    "purchases-by-supplier": ("expense", "Purchases and expenses by supplier", "Supplier", "totalExpenses",
                              "Total purchases and expenses"),
}


def by_contact(db, tenant, start, end, report_key):
    """Posted income or expense by the party on the source document, this period against the period before."""
    kind, title, party, pnl_key, pnl_label = CONTACT_REPORTS[report_key]
    before = previous_period(start, end)
    current = business_summary._by_contact(db, tenant, start, end, kind)
    previous = {r["name"]: r for r in business_summary._by_contact(db, tenant, *before, kind)}
    total = sum((r["amount"] for r in current), ZERO)
    previous_total = sum((r["amount"] for r in previous.values()), ZERO)
    rows = []
    for r in current:
        prior = previous.pop(r["name"], None)
        prior_amount = prior["amount"] if prior else ZERO
        rows.append({"name": r["name"], "named": r["named"], "amount": r["amount"], "count": r["entries"],
                     "sharePercent": _percent(r["amount"], total), "previousAmount": prior_amount,
                     **_change(r["amount"], prior_amount)})
    # Parties that only appear in the period before stay visible, at zero now.
    for r in previous.values():
        rows.append({"name": r["name"], "named": r["named"], "amount": ZERO, "count": 0,
                     "sharePercent": _percent(ZERO, total), "previousAmount": r["amount"], **_change(ZERO, r["amount"])})
    rows.sort(key=lambda r: (not r["named"], -r["amount"], -r["previousAmount"], r["name"].lower()))
    pnl = financial._profit_and_loss(db, tenant, start, end)
    pnl_before = financial._profit_and_loss(db, tenant, *before)
    totals = {"amount": total, "count": sum(r["count"] for r in rows), "previousAmount": previous_total,
              **_change(total, previous_total), "parties": sum(1 for r in rows if r["named"] and r["amount"])}
    checks = [
        _check("ties-to-profit-and-loss", f"{pnl_label} equals the profit and loss", pnl[pnl_key], total),
        _check("previous-ties-to-profit-and-loss", f"Previous period {pnl_label.lower()} equals its profit and loss",
               pnl_before[pnl_key], previous_total),
    ]
    return {"report": report_key, "title": title, "currency": CURRENCY, "partyLabel": party, **_period(start, end),
            "previous": _period(*before, compared=True), "periodLabel": period_label(start, end),
            "rows": rows, "totals": totals, "checks": checks,
            "note": "Amounts exclude recorded tax. Entries with no named party are shown as their own line."}


def _by_contact_sheet(report):
    rows = [(r["name"], r["count"], r["amount"], r["sharePercent"], r["previousAmount"], r["change"], r["changePercent"])
            for r in report["rows"]]
    t = report["totals"]
    rows.append(("Total", t["count"], t["amount"], 100.0 if t["amount"] else None, t["previousAmount"], t["change"],
                 t["changePercent"]))
    previous = report["previous"]
    # Excel sheet names stop at 31 characters.
    name = "Sales by customer" if report["report"] == "sales-by-customer" else "Purchases by supplier"
    return Sheet(name, financial._date_title(report),
                 (report["partyLabel"], "Entries", "Amount", "Share %",
                  f"Previous: {previous['label']}", "Change", "Change %"),
                 rows, report["note"])


# ---------------------------------------------------------------- 3. expenses by account, 12-month grid

def expenses_by_month(db, tenant, last_month_first):
    """Posted expense by account for the twelve months ending with `last_month_first`'s month."""
    first = _shift_month(last_month_first, -(GRID_MONTHS - 1))
    end = _month_end(last_month_first)
    months = [f"{_shift_month(first, i):%Y-%m}" for i in range(GRID_MONTHS)]
    data = db.execute(f"""SELECT l.account_id,a.code,a.name,a.report_section,to_char(j.journal_date,'YYYY-MM') AS month,
            SUM(l.debit-l.credit) AS amount
        {POSTED_LINES}
        WHERE {POSTED_JOURNALS} AND a.account_type='expense'
            AND j.journal_date BETWEEN %(start)s AND %(end)s AND NOT ({OPENING_JOURNAL})
        GROUP BY l.account_id,a.code,a.name,a.report_section,month
        ORDER BY a.code""", {"tenant": tenant, "start": first, "end": end}).fetchall()
    accounts = {}
    for row in data:
        account = accounts.setdefault(row["account_id"], {
            **financial._account(row), "section": row["report_section"] or "Expenses",
            "months": dict.fromkeys(months, ZERO), "total": ZERO})
        account["months"][row["month"]] += row["amount"]
        account["total"] += row["amount"]
    rows = [{**a, "months": [a["months"][m] for m in months]} for a in accounts.values()
            if any(a["months"].values())]
    month_totals = [sum((r["months"][i] for r in rows), ZERO) for i in range(GRID_MONTHS)]
    grand = sum(month_totals, ZERO)
    year_pnl = financial._profit_and_loss(db, tenant, first, end)
    checks = [_check("year-ties-to-profit-and-loss", "Twelve-month total equals the profit and loss expenses",
                     year_pnl["totalExpenses"], grand)]
    for index, month in enumerate(months):
        month_first = _shift_month(first, index)
        pnl = financial._profit_and_loss(db, tenant, month_first, _month_end(month_first))
        checks.append(_check(f"month-{month}", f"{month} total equals that month's profit and loss expenses",
                             pnl["totalExpenses"], month_totals[index]))
    return {"report": "expenses-by-month", "title": "Expenses by account (12 months)", "currency": CURRENCY,
            "fromDate": first, "toDate": end, "months": months, "rows": rows,
            "totals": {"months": month_totals, "total": grand,
                       "average": (grand / GRID_MONTHS).quantize(Decimal("0.01"))},
            "checks": checks, "note": "Amounts exclude recorded tax."}


def _expenses_sheet(report):
    rows = [(r["code"], r["name"], *r["months"], r["total"]) for r in report["rows"]]
    rows.append(("", "Total", *report["totals"]["months"], report["totals"]["total"]))
    return Sheet("Expenses by month", financial._date_title(report), ("Code", "Account", *report["months"], "Total"),
                 rows, report["note"])


# ---------------------------------------------------------------- 4. comparative profit and loss

COMPARE_KEYS = ("current", "previous", "lastYear")


def _comparison(values):
    current, previous, last_year = (values[key] for key in COMPARE_KEYS)
    return {"changeVsPrevious": current - previous,
            "changeVsPreviousPercent": _percent(current - previous, abs(previous)),
            "changeVsLastYear": current - last_year,
            "changeVsLastYearPercent": _percent(current - last_year, abs(last_year))}


def comparative_profit_and_loss(db, tenant, start, end):
    """This period, the period before and the same period last year, each the existing profit and loss."""
    periods = {"current": (start, end), "previous": previous_period(start, end),
               "lastYear": same_period_last_year(start, end)}
    reports = {key: financial._profit_and_loss(db, tenant, *dates) for key, dates in periods.items()}
    types = {str(row["id"]): row["account_type"] for row in db.execute(
        "SELECT id,account_type FROM ledger_accounts WHERE tenant_id=%s AND account_type IN ('income','expense')",
        (tenant,)).fetchall()}
    sections = {}
    for key, report in reports.items():
        for section in report["sections"]:
            for account in section["accounts"]:
                kind = types.get(account["accountId"], "expense")
                target = sections.setdefault((kind, section["label"]), {
                    "key": section["label"], "label": section["label"], "kind": kind, "accounts": {}})
                row = target["accounts"].setdefault(account["accountId"], {
                    "accountId": account["accountId"], "code": account["code"], "name": account["name"],
                    **dict.fromkeys(COMPARE_KEYS, ZERO)})
                row[key] += account["amount"]
    out = []
    for section in sections.values():
        accounts = sorted(section["accounts"].values(), key=lambda r: r["code"])
        for row in accounts:
            row.update(_comparison(row))
        totals = {key: sum((r[key] for r in accounts), ZERO) for key in COMPARE_KEYS}
        out.append({"key": section["key"], "label": section["label"], "kind": section["kind"], "accounts": accounts,
                    "total": {**totals, **_comparison(totals)}})
    out.sort(key=lambda s: (s["kind"] != "income", min((a["code"] for a in s["accounts"]), default="")))

    def line(name):
        values = {key: reports[key][name] for key in COMPARE_KEYS}
        return {**values, **_comparison(values)}

    totals = {"income": line("totalIncome"), "expenses": line("totalExpenses"), "netProfit": line("netProfit")}
    checks = []
    for key, label in (("current", "This period"), ("previous", "Previous period"), ("lastYear", "Same period last year")):
        section_net = sum((s["total"][key] if s["kind"] == "income" else -s["total"][key] for s in out), ZERO)
        checks.append(_check(f"{key}-sections-tie", f"{label}: sections add up to net profit",
                             reports[key]["netProfit"], section_net))
    return {"report": "comparative-profit-and-loss", "title": "Comparative profit and loss", "currency": CURRENCY,
            **_period(start, end), "periodLabel": period_label(start, end),
            "previous": _period(*periods["previous"], compared=True),
            "lastYear": _period(*periods["lastYear"], compared=True), "sections": out, "totals": totals, "checks": checks,
            "note": "Profit figures exclude recorded tax. Change compares this period with each earlier period."}


def _comparative_sheet(report):
    def values(t):
        return (t["current"], t["previous"], t["lastYear"], t["changeVsPrevious"], t["changeVsPreviousPercent"],
                t["changeVsLastYear"], t["changeVsLastYearPercent"])

    rows = []
    for section in report["sections"]:
        rows += [(section["label"], a["code"], a["name"], *values(a)) for a in section["accounts"]]
        rows.append((section["label"], "", f"Total {section['label']}", *values(section["total"])))
    for key, label in (("income", "Total income"), ("expenses", "Total expenses"), ("netProfit", "Net profit")):
        rows.append(("", "", label, *values(report["totals"][key])))
    p, y = report["previous"], report["lastYear"]
    return Sheet("Comparative P&L", financial._date_title(report),
                 ("Section", "Code", "Account", f"This period: {report['periodLabel']}", f"Previous: {p['label']}",
                  f"Last year: {y['label']}", "Change vs previous", "Change %",
                  "Change vs last year", "Change %"), rows, report["note"])


# ---------------------------------------------------------------- 5. cash flow summary (direct method)

CASH_GROUPS = (
    ("receipts", "Receipts from customers", "Entries whose other side is receivables or income."),
    ("payments", "Payments to suppliers and for expenses", "Entries whose other side is payables or an expense."),
    ("tax", "Recorded tax paid or refunded", "Entries whose other side is a recorded tax account."),
    ("financing", "Owner and financing", "Entries whose other side is equity or another liability (capital, loans)."),
    ("other", "Other movements", "Entries against other accounts, such as asset purchases."),
    ("opening", "Opening balances entered", "Opening balance entries dated in this period."),
)


def _cash_balance(db, tenant, as_of, ids):
    if not ids:
        return ZERO
    row = db.execute(f"""SELECT COALESCE(SUM(l.debit-l.credit),0) AS balance {POSTED_LINES}
        WHERE {POSTED_JOURNALS} AND j.journal_date<=%(end)s AND l.account_id=ANY(%(cash)s)""",
                     {"tenant": tenant, "end": as_of, "cash": ids}).fetchone()
    return ZERO + row["balance"]


def cash_flow(db, tenant, start, end):
    """Money in and out of the cash and bank accounts, entry by entry, grouped by the other side of each entry (direct
    method). A transfer between two cash or bank accounts nets to nothing and is left out."""
    cash = business_summary._cash_accounts(db, tenant)
    ids = [row["account_id"] for row in cash]
    receivable, payable = _control_account(db, tenant, "receivable"), _control_account(db, tenant, "payable")
    tax_ids = [a for a in (_control_account(db, tenant, "tax_output"), _control_account(db, tenant, "tax_input")) if a]
    groups = {key: {"key": key, "label": label, "description": description, "moneyIn": ZERO, "moneyOut": ZERO,
                    "net": ZERO, "count": 0, "journalIds": []} for key, label, description in CASH_GROUPS}
    if ids:
        other_side = "l.account_id<>ALL(%(cash)s)"
        moves = db.execute(f"""SELECT j.id,MIN(j.journal_date) AS journal_date,
                SUM(l.debit-l.credit) FILTER (WHERE l.account_id=ANY(%(cash)s)) AS net,
                bool_or({OPENING_JOURNAL}) AS opening,
                bool_or({other_side} AND (l.account_id=%(receivable)s OR a.account_type='income')) AS customer,
                bool_or({other_side} AND (l.account_id=%(payable)s OR a.account_type='expense')) AS supplier,
                bool_or({other_side} AND l.account_id=ANY(%(tax)s)) AS tax,
                bool_or({other_side} AND l.account_id<>ALL(%(tax)s) AND l.account_id IS DISTINCT FROM %(payable)s
                    AND a.account_type IN ('equity','liability')) AS financing
            {POSTED_LINES}
            WHERE {POSTED_JOURNALS} AND j.journal_date BETWEEN %(start)s AND %(end)s
            GROUP BY j.id
            HAVING COALESCE(SUM(l.debit-l.credit) FILTER (WHERE l.account_id=ANY(%(cash)s)),0)<>0
            ORDER BY journal_date,j.id""", {"tenant": tenant, "start": start, "end": end, "cash": ids,
                                             "receivable": receivable, "payable": payable, "tax": tax_ids}).fetchall()
        for move in moves:
            key = ("opening" if move["opening"] else "receipts" if move["customer"] else "payments" if move["supplier"]
                   else "tax" if move["tax"] else "financing" if move["financing"] else "other")
            group, net = groups[key], move["net"]
            group["moneyIn" if net > 0 else "moneyOut"] += abs(net)
            group["net"] += net
            group["count"] += 1
            if len(group["journalIds"]) < LINKED_ID_LIMIT:
                group["journalIds"].append(str(move["id"]))
    opening = _cash_balance(db, tenant, start - timedelta(days=1), ids)
    closing = _cash_balance(db, tenant, end, ids)
    rows = [g for g in groups.values() if g["count"] or g["key"] in ("receipts", "payments")]
    net = sum((g["net"] for g in rows), ZERO)
    balance = financial._balance_sheet(db, tenant, end)
    cash_ids = {str(account) for account in ids}
    sheet_cash = sum((a["amount"] for s in balance["sections"] if s["key"] == "assets" for a in s["accounts"]
                      if a["accountId"] in cash_ids), ZERO)
    checks = [
        _check("movement-explains-balance", "Opening cash plus net movement equals closing cash", opening + net, closing),
        _check("closing-ties-to-balance-sheet", "Closing cash equals the balance sheet's cash and bank accounts",
               sheet_cash, closing),
    ]
    return {"report": "cash-flow", "title": "Cash flow summary", "currency": CURRENCY, **_period(start, end),
            "accounts": [{"accountId": str(a["account_id"]), "code": a["code"],
                          "name": a["catalog_name"] or a["ledger_name"]} for a in cash],
            "openingBalance": opening, "rows": rows,
            "totals": {"moneyIn": sum((g["moneyIn"] for g in rows), ZERO),
                       "moneyOut": sum((g["moneyOut"] for g in rows), ZERO), "net": net},
            "closingBalance": closing, "checks": checks,
            "note": "Direct method from cash and bank account entries. Each entry is grouped by its other side; "
                    "transfers between cash and bank accounts are left out."}


def _cash_flow_sheet(report):
    rows = [("Opening cash and bank balance", None, None, report["openingBalance"], None)]
    rows += [(g["label"], g["moneyIn"], g["moneyOut"], g["net"], g["count"]) for g in report["rows"]]
    t = report["totals"]
    rows.append(("Net movement", t["moneyIn"], t["moneyOut"], t["net"], None))
    rows.append(("Closing cash and bank balance", None, None, report["closingBalance"], None))
    return Sheet("Cash flow", financial._date_title(report), ("Line", "Money in", "Money out", "Net", "Entries"),
                 rows, report["note"])


# ---------------------------------------------------------------- 6. bank reconciliation

def bank_accounts(db, tenant):
    """Statement accounts (the bank account reference on confirmed imports) and the ledger account each one books to:
    the bank-account catalog entry with that account number, code or name, else the bank posting account."""
    refs = db.execute("""SELECT i.source_bank_account_ref AS ref,MIN(t.posted_date) AS first_line,
            MAX(t.posted_date) AS last_line,COUNT(t.id) AS lines
        FROM bank_imports i LEFT JOIN bank_transactions t ON t.import_id=i.id AND t.tenant_id=i.tenant_id
        WHERE i.tenant_id=%s AND i.status='confirmed' GROUP BY 1 ORDER BY 1""", (tenant,)).fetchall()
    fallback = _control_account(db, tenant, "bank")
    out = []
    for row in refs:
        catalog = db.execute("""SELECT name,ledger_account_id FROM erp_catalog_entries
            WHERE tenant_id=%s AND kind='bank-account' AND ledger_account_id IS NOT NULL
              AND lower(btrim(%s)) IN (lower(btrim(data->>'accountNumber')),lower(btrim(code)),lower(btrim(name)))
            ORDER BY is_active DESC,created_at LIMIT 1""", (tenant, row["ref"])).fetchone()
        account_id = catalog["ledger_account_id"] if catalog else fallback
        ledger = db.execute("SELECT code,name FROM ledger_accounts WHERE tenant_id=%s AND id=%s",
                            (tenant, account_id)).fetchone() if account_id else None
        out.append({"bankAccountRef": row["ref"],
                    "name": catalog["name"] if catalog else (ledger["name"] if ledger else row["ref"]),
                    "accountId": str(account_id) if account_id else None, "accountCode": ledger["code"] if ledger else None,
                    "firstLine": row["first_line"], "lastLine": row["last_line"], "lines": row["lines"]})
    return out


def _statement_balance(db, tenant, ref, as_of):
    """The bank's balance at `as_of` from the reconciliation periods entered for this account: the latest period's
    closing balance plus the statement lines after it, or a period's opening balance plus its lines up to `as_of`."""
    period = db.execute("""SELECT * FROM bank_reconciliation_periods WHERE tenant_id=%s AND bank_account_ref=%s
        AND ends_on<=%s ORDER BY ends_on DESC LIMIT 1""", (tenant, ref, as_of)).fetchone()
    if period:
        base, after, source = period["closing_balance"], period["ends_on"] + timedelta(days=1), "period-closing"
    else:
        period = db.execute("""SELECT * FROM bank_reconciliation_periods WHERE tenant_id=%s AND bank_account_ref=%s
            AND starts_on<=%s ORDER BY starts_on DESC LIMIT 1""", (tenant, ref, as_of)).fetchone()
        if not period:
            return None, None
        base, after, source = period["opening_balance"], period["starts_on"], "period-opening"
    moved = db.execute("""SELECT COALESCE(SUM(t.signed_amount_decimal),0) AS amount FROM bank_transactions t
        JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE t.tenant_id=%s AND i.status='confirmed' AND i.source_bank_account_ref=%s
          AND t.posted_date BETWEEN %s AND %s""", (tenant, ref, after, as_of)).fetchone()["amount"]
    return base + moved, {"source": source, "periodId": str(period["id"]), "startsOn": period["starts_on"],
                          "endsOn": period["ends_on"]}


def bank_reconciliation(db, tenant, as_of, ref=None, account_id=None, statement_balance=None, *, trace=False):
    """Statement balance against book balance for one bank account at `as_of`, with every unmatched item listed.

    `trace` adds every statement line and book entry with how it cleared, for the evidence pack (EVD-01)."""
    accounts = bank_accounts(db, tenant)
    if ref is None:
        if not accounts:
            raise HTTPException(404, "No bank statement has been imported yet.")
        ref = accounts[0]["bankAccountRef"]
    chosen = next((a for a in accounts if a["bankAccountRef"] == ref), None)
    if chosen is None:
        raise HTTPException(404, "No confirmed bank statement uses that bank account.")
    ledger_id = account_id or chosen["accountId"]
    ledger = db.execute("SELECT id,code,name FROM ledger_accounts WHERE tenant_id=%s AND id=%s",
                        (tenant, ledger_id)).fetchone() if ledger_id else None
    if not ledger:
        raise HTTPException(422, "Choose the ledger account (accountId) this bank account books to.")
    first = db.execute("""SELECT starts_on,opening_balance FROM bank_reconciliation_periods
        WHERE tenant_id=%s AND bank_account_ref=%s ORDER BY starts_on LIMIT 1""", (tenant, ref)).fetchone()
    # Reconciling items start at the first statement line: what the books held before it is the statement's opening
    # balance (often a manual opening entry dated on the first period's first day), checked as one figure below.
    coverage = chosen["firstLine"] or as_of + timedelta(days=1)
    lines = db.execute("""SELECT t.id,t.posted_date,t.description,t.reference,t.signed_amount_decimal AS amount,t.status,
            t.source_row,t.import_id,i.source_hash
        FROM bank_transactions t JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE t.tenant_id=%s AND i.status='confirmed' AND i.source_bank_account_ref=%s AND t.posted_date<=%s
            AND t.signed_amount_decimal IS NOT NULL
        ORDER BY t.posted_date,t.source_row,t.id""", (tenant, ref, as_of)).fetchall()
    # A statement line is in the books through the journal of the payment it posted (settlement) or of the money
    # document it recorded (receipt, payment voucher, money in or out).
    links = db.execute("""SELECT t.id AS bank_id,j.id AS journal_id FROM bank_transactions t
            JOIN settlements s ON s.tenant_id=t.tenant_id AND s.source_type='bank_import' AND s.source_id=t.id
            JOIN journal_headers j ON j.tenant_id=t.tenant_id AND j.source_type='settlement' AND j.source_id=s.id
            WHERE t.tenant_id=%(tenant)s AND t.id=ANY(%(ids)s)
        UNION
        SELECT t.id,h.journal_id FROM bank_transactions t
            JOIN erp_document_headers h ON h.tenant_id=t.tenant_id AND h.id=t.recorded_document_id
            WHERE t.tenant_id=%(tenant)s AND t.id=ANY(%(ids)s) AND h.journal_id IS NOT NULL""",
                       {"tenant": tenant, "ids": [row["id"] for row in lines]}).fetchall()
    journals_of = {}
    for link in links:
        journals_of.setdefault(link["bank_id"], set()).add(link["journal_id"])
    entries = db.execute(f"""SELECT j.id AS journal_id,j.journal_date,j.source_type,j.source_id,MIN(j.description) AS description,
            SUM(l.debit-l.credit) AS amount,bool_or({OPENING_JOURNAL}) AS opening,
            bool_or(j.source_type='reversal' OR EXISTS (SELECT 1 FROM journal_headers undo WHERE undo.tenant_id=j.tenant_id
                AND undo.reversed_journal_id=j.id AND undo.status='posted' AND undo.journal_date<=%(end)s)) AS reversed
        {POSTED_LINES}
        WHERE {POSTED_JOURNALS} AND l.account_id=%(account)s AND j.journal_date<=%(end)s
        GROUP BY j.id,j.journal_date,j.source_type,j.source_id
        ORDER BY j.journal_date,j.id""", {"tenant": tenant, "account": ledger["id"], "end": as_of}).fetchall()
    book_balance = sum((e["amount"] for e in entries), ZERO)
    in_books = {e["journal_id"] for e in entries}
    linked = set().union(*journals_of.values()) if journals_of else set()
    # Book entries the statement can show: from the first statement line, not opening balances, and not a journal
    # reversed by the cutoff (it and its reversal cancel out).
    open_book = [e for e in entries if e["journal_id"] not in linked and not e["opening"] and not e["reversed"]
                 and e["journal_date"] >= coverage and e["amount"] != ZERO]
    statement_only, twins = [], {}
    for line in lines:
        if journals_of.get(line["id"], set()) & in_books:
            continue
        # A line the bank page shows as matched, booked by an entry with no recorded link: pair it by date and amount.
        twin = next((e for e in open_book if line["status"] == "matched" and e["journal_date"] == line["posted_date"]
                     and e["amount"] == line["amount"]), None)
        if twin is not None:
            open_book.remove(twin)
            twins[line["id"]] = twin["journal_id"]
            continue
        statement_only.append({"bankTransactionId": str(line["id"]), "date": line["posted_date"],
                               "description": line["description"], "reference": line["reference"],
                               "amount": line["amount"], "status": line["status"]})
    book_only = [{"journalId": str(e["journal_id"]), "date": e["journal_date"], "description": e["description"],
                  "sourceType": e["source_type"], "amount": e["amount"]} for e in open_book]
    if statement_balance is None:
        statement_balance, source = _statement_balance(db, tenant, ref, as_of)
    else:
        source = {"source": "entered"}
    statement_only_total = sum((r["amount"] for r in statement_only), ZERO)
    book_only_total = sum((r["amount"] for r in book_only), ZERO)
    adjusted_statement = statement_balance + book_only_total if statement_balance is not None else None
    adjusted_book = book_balance + statement_only_total
    checks = [_check("reconciles", "Adjusted statement balance equals adjusted book balance", adjusted_book,
                     adjusted_statement)]
    if first and first["starts_on"] <= coverage <= as_of:
        before = sum((e["amount"] for e in entries if e["journal_date"] < coverage), ZERO)
        checks.append(_check("opening-agrees", "Book balance before the first statement line equals the statement's "
                             "opening balance", first["opening_balance"], before))
    summary = {"statementBalance": statement_balance, "bookBalance": book_balance,
               "statementOnlyTotal": statement_only_total, "bookOnlyTotal": book_only_total,
               "adjustedStatementBalance": adjusted_statement, "adjustedBookBalance": adjusted_book,
               "difference": (adjusted_statement - adjusted_book) if adjusted_statement is not None else None,
               "statementLines": len(lines), "clearedLines": len(lines) - len(statement_only),
               "clearedByDateAndAmount": len(twins)}
    found = {"report": "bank-reconciliation", "title": "Bank reconciliation", "currency": CURRENCY, "asOf": as_of,
            "bankAccountRef": ref, "bankAccountName": chosen["name"],
            "account": {"accountId": str(ledger["id"]), "code": ledger["code"], "name": ledger["name"]},
            "statementSource": source, "coverageFrom": coverage, "summary": summary,
            "statementOnly": statement_only, "bookOnly": book_only, "checks": checks,
            "note": "Statement lines not in the books are added to the book balance; book entries not on the statement "
                    "are added to the statement balance. Opening balance entries and reversed pairs are not "
                    "reconciling items."}
    if trace:
        found["trace"] = _trace(lines, entries, journals_of, twins, coverage)
    return found


def _trace(lines, entries, journals_of, twins, coverage):
    """Every statement line and book entry of the reconciliation, with how it cleared or why it is left out."""
    in_books = {e["journal_id"] for e in entries}
    lines_of, statement_lines, book_entries = {}, [], []
    for line in lines:
        journals = sorted(journals_of.get(line["id"], set()) & in_books)
        cleared = "linked" if journals else "none"
        if not journals and line["id"] in twins:
            journals, cleared = [twins[line["id"]]], "same-date-and-amount"
        for journal in journals:
            lines_of.setdefault(journal, []).append(str(line["id"]))
        statement_lines.append({
            "id": str(line["id"]), "importId": str(line["import_id"]), "sourceRow": line["source_row"],
            "date": line["posted_date"], "description": line["description"], "reference": line["reference"],
            "amount": line["amount"], "status": line["status"], "fileSha256": line["source_hash"], "cleared": cleared,
            "journalIds": [str(journal) for journal in journals]})
    paired = set(twins.values())
    for e in entries:
        state = ("same-date-and-amount" if e["journal_id"] in paired else "linked" if e["journal_id"] in lines_of
                 else "opening" if e["opening"] else "reversed" if e["reversed"]
                 else "before-first-line" if e["journal_date"] < coverage else "zero" if e["amount"] == ZERO
                 else "not-on-statement")
        book_entries.append({
            "journalId": str(e["journal_id"]), "date": e["journal_date"], "description": e["description"],
            "sourceType": e["source_type"], "sourceId": str(e["source_id"]) if e["source_id"] else None,
            "amount": e["amount"], "state": state, "reversed": e["reversed"],
            "bankTransactionIds": lines_of.get(e["journal_id"], [])})
    return {"statementLines": statement_lines, "bookEntries": book_entries}


def _bank_reconciliation_sheet(report):
    s = report["summary"]
    rows = [("Summary", "", "Balance per bank statement", s["statementBalance"]),
            ("Summary", "", "Add book entries not on the statement", s["bookOnlyTotal"]),
            ("Summary", "", "Adjusted statement balance", s["adjustedStatementBalance"]),
            ("Summary", "", "Balance per books", s["bookBalance"]),
            ("Summary", "", "Add statement lines not in the books", s["statementOnlyTotal"]),
            ("Summary", "", "Adjusted book balance", s["adjustedBookBalance"])]
    rows += [("On statement, not in books", r["date"], f"{r['description']} {r['reference'] or ''}".strip(), r["amount"])
             for r in report["statementOnly"]]
    rows += [("In books, not on statement", r["date"], r["description"], r["amount"]) for r in report["bookOnly"]]
    rows.append(("Summary", "", "Difference", s["difference"]))
    return Sheet("Bank reconciliation", f"{report['bankAccountName']} as of {report['asOf']}",
                 ("Section", "Date", "Item", "Amount"), rows, report["note"])


# ---------------------------------------------------------------- exports

def _respond(request, export_format, load, to_sheet, *args):
    """JSON, or the xlsx / pdf / csv export on the shared accountant templates (services/routes/reporting/exports.py)."""
    user = financial._user(request)
    tenant = user["tenant_id"]
    if export_format not in (None, "csv", "xlsx", "pdf"):
        raise HTTPException(422, "Choose csv, xlsx or pdf for format.")
    with connect() as db:
        # One snapshot, so every figure and check comes from the same books.
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        report = load(db, tenant, *args)
        company = financial._company_name(db, tenant)
        meta = financial.export_meta(db, user) if export_format in ("xlsx", "pdf") else None
    report["company"] = company
    report["passed"] = all(check["passed"] for check in report["checks"])
    if export_format is None:
        return jsonable_encoder(report, custom_encoder={Decimal: money})
    sheet = to_sheet(report)
    filename = sheet.name.lower().replace("&", "and").replace(" ", "-")
    return financial.export_response(meta, sheet, export_format, filename, report["checks"], title=report["title"],
                                     period=report.get("periodLabel"))


# ---------------------------------------------------------------- routes

def trial_balance_route(request: Request, asOf: str | None = None, format: str | None = None):
    return _respond(request, format, trial_balance, _trial_balance_sheet, financial._report_date(asOf, "asOf"))


def sales_by_customer_route(request: Request, fromDate: str | None = None, toDate: str | None = None,
                            format: str | None = None):
    return _respond(request, format, by_contact, _by_contact_sheet, *financial._date_range(fromDate, toDate),
                    "sales-by-customer")


def purchases_by_supplier_route(request: Request, fromDate: str | None = None, toDate: str | None = None,
                                format: str | None = None):
    return _respond(request, format, by_contact, _by_contact_sheet, *financial._date_range(fromDate, toDate),
                    "purchases-by-supplier")


def expenses_by_month_route(request: Request, toMonth: str | None = None, format: str | None = None):
    return _respond(request, format, expenses_by_month, _expenses_sheet, _month_code(toMonth, "toMonth"))


def comparative_route(request: Request, fromDate: str | None = None, toDate: str | None = None,
                      format: str | None = None):
    return _respond(request, format, comparative_profit_and_loss, _comparative_sheet,
                    *financial._date_range(fromDate, toDate))


def cash_flow_route(request: Request, fromDate: str | None = None, toDate: str | None = None, format: str | None = None):
    return _respond(request, format, cash_flow, _cash_flow_sheet, *financial._date_range(fromDate, toDate))


def bank_reconciliation_route(request: Request, asOf: str | None = None, bankAccountRef: str | None = None,
                              accountId: str | None = None, statementBalance: str | None = None,
                              format: str | None = None):
    as_of = financial._report_date(asOf, "asOf")
    account = _uuid_or_422(accountId, "account id") if accountId else None
    balance = None
    if statementBalance not in (None, ""):
        try:
            balance = Decimal(statementBalance.strip().replace(",", ""))
        except InvalidOperation:
            raise HTTPException(422, "statementBalance must be an amount such as 1234.56.") from None
        if not balance.is_finite() or abs(balance) >= Decimal("1e16"):
            raise HTTPException(422, "statementBalance must be an amount such as 1234.56.")
        balance = balance.quantize(Decimal("0.01"))
    ref = bankAccountRef.strip() if bankAccountRef and bankAccountRef.strip() else None
    return _respond(request, format, bank_reconciliation, _bank_reconciliation_sheet, as_of, ref, account, balance)


def bank_accounts_route(request: Request):
    tenant = financial._tenant(request)
    with connect() as db:
        rows = bank_accounts(db, tenant)
    return jsonable_encoder({"accounts": rows})


def register(router):
    for path, handler in (
        ("trial-balance", trial_balance_route), ("sales-by-customer", sales_by_customer_route),
        ("purchases-by-supplier", purchases_by_supplier_route), ("expenses-by-month", expenses_by_month_route),
        ("comparative-profit-and-loss", comparative_route), ("cash-flow", cash_flow_route),
        ("bank-reconciliation", bank_reconciliation_route), ("bank-accounts", bank_accounts_route),
    ):
        router.add_api_route(f"/api/reports/financial/{path}", handler, methods=["GET"])
