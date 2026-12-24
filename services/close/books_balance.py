"""Books-balance checks (LED-02, docs/specs/LED-02.md): do one company's books agree for a month? Reads only.

| key                  | left side                         | right side                                          |
|----------------------|-----------------------------------|-----------------------------------------------------|
| debits-equal-credits | debit balances                    | credit balances                                     |
| payables-control     | payables account in the ledger    | open supplier bills                                 |
| receivables-control  | receivables account in the ledger | open customer invoices                              |
| bank-balance         | bank account in the ledger        | statement closing balance, with the unmatched lines |
| opening-continuity   | where the last period closed      | where this period opens                             |

Each answers "balances", "differs" or "cannot be checked yet" with the reason. Missing evidence is never shown as
zero: both figures are then empty. A "hint" says what may explain a difference; a "reason" only says what is missing.
Every sum is the reports' own (ringgit only, a reversed journal and its reversal
each on its own date), so entries in another currency are left out of both sides and the check says how many.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from services.close.common import Period, day_label, plural, table_exists
from services.routes.accounting.journal_sources import JOURNAL_CURRENCY
from services.routes.reporting import financial, report_pack

BALANCES, DIFFERS, CANNOT = "balances", "differs", "cannot be checked yet"
ZERO = Decimal("0.00")
BOOKS_HINT = ("Either an entry was dated into that month after the reconciliation, or the balance was typed in wrongly "
              "or before the month's last postings.")
SIDES = ("left", "right")


def _line(left: Decimal | None, right: Decimal | None, *, reason: str | None = None, hint: str | None = None,
          **extra) -> dict:
    """One comparison. A reason means the evidence is missing: neither figure is shown."""
    if reason:
        left = right = None
    state = CANNOT if reason else (BALANCES if left == right else DIFFERS)
    return {"state": state, "left": left, "right": right, "reason": reason,
            "hint": hint if state == DIFFERS else None, **extra}


def _figures(labels, amounts) -> list[dict]:
    return [{"label": label, "amount": amount} for label, amount in zip(labels, amounts)]


def _check(key: str, title: str, labels: tuple[str, str], lines: list[dict], *, note: str | None = None,
           detailed: bool = False) -> dict:
    """The check over its comparisons: one difference makes it differ, so two accounts never offset each other."""
    states = {line["state"] for line in lines}
    state = DIFFERS if DIFFERS in states else CANNOT if CANNOT in states else BALANCES
    known = [line for line in lines if line["state"] != CANNOT]
    show = state != CANNOT
    amounts = [sum((line[side] for line in known), ZERO) if show else None for side in SIDES]
    reasons = list(dict.fromkeys(line["reason"] for line in lines if line["reason"]))
    found = {"key": key, "title": title, "state": state, "figures": _figures(labels, amounts),
             "difference": sum((abs(line["left"] - line["right"]) for line in known), ZERO) if show else None,
             "reason": " ".join(reasons) if state == CANNOT else None,
             "hint": " ".join(dict.fromkeys(line["hint"] for line in lines if line["hint"])) or None, "note": note}
    if detailed:
        found["lines"] = [
            {**{name: value for name, value in line.items() if name not in (*SIDES, "labels")},
             "figures": _figures(line.get("labels", labels), [line[side] for side in SIDES])}
            for line in lines]
    return found


LEFT_OUT_LINES = f"""{financial.POSTED_LINES}
        WHERE j.tenant_id=%(tenant)s AND j.status IN ('posted','reversed') AND j.journal_date<=%(end)s
          AND COALESCE({JOURNAL_CURRENCY},'MYR')<>'MYR'
          AND (%(accounts)s::uuid[] IS NULL OR l.account_id=ANY(%(accounts)s::uuid[]))"""


def left_out(db, tenant, end, accounts: list | None = None) -> str | None:
    """'2 posted entries in another currency are left out', for these accounts (None: every account), if any are."""
    count = db.execute(f"SELECT count(DISTINCT j.id) AS n {LEFT_OUT_LINES}",
                       {"tenant": tenant, "end": end, "accounts": accounts}).fetchone()["n"]
    if not count:
        return None
    return (f"{plural(count, 'posted entry', 'posted entries')} in another currency "
            f"{'is' if count == 1 else 'are'} left out")


def left_out_balances(db, tenant, end, accounts: list) -> list[dict]:
    """What the left-out entries come to (debit minus credit) by account and currency, where that is not zero."""
    return db.execute(f"""SELECT l.account_id, COALESCE({JOURNAL_CURRENCY},'MYR') AS currency,
            SUM(l.debit - l.credit) AS balance {LEFT_OUT_LINES}
        GROUP BY 1, 2 HAVING SUM(l.debit - l.credit) <> 0 ORDER BY 1, 2""",
                      {"tenant": tenant, "end": end, "accounts": accounts}).fetchall()


def _foreign_note(db, tenant, end, accounts: list | None = None) -> str | None:
    """How many posted entries in another currency the sums leave out, for these accounts (None: every account)."""
    count = left_out(db, tenant, end, accounts)
    return count and f"{count} of both sides; the books are compared in ringgit."


def _balances_by_account(db, tenant, end) -> dict:
    return {str(row["account_id"]): row for row in financial._account_balances(db, tenant, end)}


def _net(row) -> Decimal:
    return row["debit"] - row["credit"] if row else ZERO


# ------------------------------------------------------------------------------------------------ 1 to 3

def debits_equal_credits(db, tenant, period: Period, balances: dict) -> dict:
    nets = [_net(row) for row in balances.values()]
    line = _line(sum((n for n in nets if n > 0), ZERO), sum((-n for n in nets if n < 0), ZERO),
                 reason=None if balances else f"Nothing is posted up to {day_label(period.ends_on)}.")
    return _check("debits-equal-credits", "Debits equal credits", ("Debit balances", "Credit balances"), [line],
                  note=_foreign_note(db, tenant, period.ends_on))


CONTROLS = {
    "payables": ("payables-control", "Payables account equals the open supplier bills", "payable",
                 ("Payables account in the ledger", "Open supplier bills"), -1),
    "receivables": ("receivables-control", "Receivables account equals the open customer invoices", "receivable",
                    ("Receivables account in the ledger", "Open customer invoices"), 1),
}


def control_account(db, tenant, period: Period, balances: dict, report_type: str) -> dict:
    key, title, purpose, labels, sign = CONTROLS[report_type]
    account = report_pack._control_account(db, tenant, purpose)
    if not account:
        return _check(key, title, labels, [_line(None, None, reason=f"No {report_type} account is set for posting.")])
    row = balances.get(str(account))
    items = financial._ageing(db, tenant, period.ends_on, report_type)
    reason = None
    if row is None and not items["rows"]:
        reason = f"Nothing is posted to the {report_type} account or open up to {day_label(period.ends_on)}."
    line = _line(sign * _net(row), items["totals"]["total"], reason=reason)
    return _check(key, title, labels, [line], note=_foreign_note(db, tenant, period.ends_on, [account]))


# ------------------------------------------------------------------------------------------------ 4 and 5

BANK_LABELS = ("Bank balance in the ledger", "Statement balance with the unmatched lines")
CONTINUITY_LABELS = ("Where the last period closed", "Where this period opens")
NO_STATEMENT = "No bank statement has been imported yet."


def _masked(ref: str) -> str:
    return "…" + ref[-4:] if len(ref) > 4 else ref


def _statement_accounts(db, tenant) -> list[dict]:
    if not (table_exists(db, "bank_imports") and table_exists(db, "bank_reconciliation_periods")):
        return []
    return report_pack.bank_accounts(db, tenant)


def _mapping_problem(account: dict, accounts: list[dict]) -> str | None:
    """Why the account's ledger balance cannot be told apart, if it cannot."""
    if not account["accountId"]:
        return f"Statement account {_masked(account['bankAccountRef'])} has no ledger account to book to."
    if sum(1 for other in accounts if other["accountId"] == account["accountId"]) > 1:
        return (f"Two statement accounts book to the same ledger account {account['accountCode']}. "
                "Link each to its own in the bank accounts list.")
    return None


def _without_statement(db, tenant, balances: dict, accounts: list[dict]) -> list[dict]:
    """Ledger bank accounts that hold money and have no statement: their balance has nothing to be compared with.
    These are the bank posting account and the bank-account entries with an account number (cash in hand has none)."""
    listed = [report_pack._control_account(db, tenant, "bank")]
    if table_exists(db, "erp_catalog_entries"):
        listed += [row["ledger_account_id"] for row in db.execute(
            """SELECT ledger_account_id FROM erp_catalog_entries WHERE tenant_id=%s AND kind='bank-account'
                AND ledger_account_id IS NOT NULL AND COALESCE(btrim(data->>'accountNumber'),'')<>''""",
            (tenant,)).fetchall()]
    covered = {account["accountId"] for account in accounts}
    rows = (balances.get(account) for account in dict.fromkeys(str(a) for a in listed if a) if account not in covered)
    return [row for row in rows if _net(row)]


def _statement_line(db, tenant, period: Period, account: dict, accounts: list[dict]) -> dict:
    ref = account["bankAccountRef"]
    about = {"bankAccountRef": ref, "label": f"{account['name']} {_masked(ref)}"}
    reason = _mapping_problem(account, accounts)
    if not reason and not db.execute("""SELECT 1 FROM bank_reconciliation_periods WHERE tenant_id=%s
            AND bank_account_ref=%s AND ends_on=%s""", (tenant, ref, period.ends_on)).fetchone():
        latest = db.execute("""SELECT max(ends_on) AS day FROM bank_reconciliation_periods WHERE tenant_id=%s
            AND bank_account_ref=%s AND ends_on<%s""", (tenant, ref, period.ends_on)).fetchone()["day"]
        reason = (f"No statement closing balance is entered for account {_masked(ref)} at "
                  f"{day_label(period.ends_on)}." + (f" The latest one is at {day_label(latest)}." if latest else ""))
    if not reason:
        odd = db.execute("""SELECT count(*) AS n FROM bank_transactions t
            JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
            WHERE t.tenant_id=%s AND i.status='confirmed' AND i.source_bank_account_ref=%s AND t.status<>'ignored'
              AND (t.posted_date IS NULL OR (t.posted_date<=%s AND (t.signed_amount_decimal IS NULL
                   OR COALESCE(t.currency,'MYR')<>'MYR')))""", (tenant, ref, period.ends_on)).fetchone()["n"]
        if odd:
            reason = (f"{plural(odd, 'statement line')} of account {_masked(ref)} cannot be added up (no date, "
                      "no amount or another currency).")
    if reason:
        return _line(None, None, reason=reason, **about)
    found = report_pack.bank_reconciliation(db, tenant, period.ends_on, ref)["summary"]
    expected = found["statementBalance"] + found["bookOnlyTotal"] - found["statementOnlyTotal"]
    return _line(found["bookBalance"], expected, **about, statementBalance=found["statementBalance"],
                 bookOnlyTotal=found["bookOnlyTotal"], statementOnlyTotal=found["statementOnlyTotal"])


def bank_balance(db, tenant, period: Period, balances: dict, accounts: list[dict]) -> dict:
    lines = [_statement_line(db, tenant, period, account, accounts) for account in accounts]
    lines += [_line(None, None, bankAccountRef=None, label=f"{row['code']} {row['name']}",
                    reason=f"No bank statement is imported for ledger account {row['code']} {row['name']}.")
              for row in _without_statement(db, tenant, balances, accounts)]
    if not lines:
        lines = [_line(None, None, reason=NO_STATEMENT, bankAccountRef=None, label=None)]
    ledger_ids = [a["accountId"] for a in accounts if a["accountId"]]
    note = _foreign_note(db, tenant, period.ends_on, ledger_ids) if ledger_ids else None
    return _check("bank-balance", "Bank account in the ledger equals the statement", BANK_LABELS, lines, note=note,
                  detailed=True)


def _closed_reconciliation(db, tenant, ref: str, end) -> tuple[dict | None, str | None]:
    """(the reconciliation that ends on `end` and was closed, else why there is none). Closed means signed off as
    completed, or its month's accounting period is closed: an open one is still being worked on."""
    row = db.execute("""SELECT r.closing_balance, r.book_balance, r.status, EXISTS(SELECT 1 FROM accounting_periods p
            WHERE p.tenant_id=r.tenant_id AND p.status='closed' AND r.ends_on BETWEEN p.starts_on AND p.ends_on) AS locked
        FROM bank_reconciliation_periods r
        WHERE r.tenant_id=%s AND r.bank_account_ref=%s AND r.ends_on=%s
        ORDER BY r.starts_on LIMIT 1""", (tenant, ref, end)).fetchone()
    if not row:
        return None, f"No reconciliation of account {_masked(ref)} ends on {day_label(end)}."
    if row["status"] != "completed" and not row["locked"]:
        return None, (f"The last period is not closed: the reconciliation of account {_masked(ref)} to "
                      f"{day_label(end)} is not completed and that month is not closed.")
    return row, None


def opening_continuity(db, tenant, period: Period, accounts: list[dict]) -> dict:
    """Two comparisons per bank account with the last period's reconciliation: the statement (its closing balance
    against this period's opening balance) and the books (its book balance against what the ledger says today about
    that same day). A person types the book balance when creating the reconciliation and no route can edit it, so the
    books line differs when an entry was dated into that month afterwards, and also when the figure was typed wrongly
    or before the month's last postings. No other account has a saved figure."""
    end = period.starts_on - timedelta(days=1)
    ledger = _balances_by_account(db, tenant, end) if accounts else {}
    lines = []
    for account in accounts:
        ref = account["bankAccountRef"]
        about = {"bankAccountRef": ref, "label": f"{account['name']} {_masked(ref)}"}
        last, reason = _closed_reconciliation(db, tenant, ref, end)
        if reason:
            lines.append(_line(None, None, reason=reason, kind=None, **about))
            continue
        opening = db.execute("""SELECT opening_balance FROM bank_reconciliation_periods WHERE tenant_id=%s
            AND bank_account_ref=%s AND starts_on=%s ORDER BY ends_on LIMIT 1""",
                             (tenant, ref, period.starts_on)).fetchone()
        lines.append(_line(
            last["closing_balance"], opening["opening_balance"] if opening else None, kind="statement", **about,
            labels=("Last statement closing balance", "This statement opening balance"),
            reason=None if opening else (f"No opening balance is entered for account {_masked(ref)} from "
                                         f"{day_label(period.starts_on)}. Start its reconciliation.")))
        lines.append(_line(
            last["book_balance"], _net(ledger.get(account["accountId"])), kind="books", **about,
            labels=("Book balance entered in that reconciliation", "Ledger balance on that day now"), hint=BOOKS_HINT,
            reason=_mapping_problem(account, accounts)))
    if not lines:
        lines = [_line(None, None, reason=NO_STATEMENT, bankAccountRef=None, label=None, kind=None)]
    return _check("opening-continuity", "The period opens where the last one closed", CONTINUITY_LABELS, lines,
                  detailed=True,
                  note="Compared for the bank accounts only: no closing figure of the other accounts is saved.")


def build_books_balance(db, tenant, period: Period) -> dict:
    """The five checks for one company and period. The caller sets the read-only transaction."""
    balances = _balances_by_account(db, tenant, period.ends_on)
    accounts = _statement_accounts(db, tenant)
    return {"period": period.dto(), "asOf": period.ends_on, "currency": "MYR", "checks": [
        debits_equal_credits(db, tenant, period, balances),
        control_account(db, tenant, period, balances, "payables"),
        control_account(db, tenant, period, balances, "receivables"),
        bank_balance(db, tenant, period, balances, accounts),
        opening_continuity(db, tenant, period, accounts),
    ]}
