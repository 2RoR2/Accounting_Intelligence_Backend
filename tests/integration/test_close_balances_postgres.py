"""The close checks' ledger balances when a journal has been reversed (AG-17 follow-up). Synthetic data only.

A reversed journal and its reversal are two entries, each on its own date, as in the general ledger and the balance
sheet. The sum used to leave the original out and keep the reversal, so the amount was taken off twice.

The company, its November bank month (book balance 1,129.90) and the disposable database come from EVD-01's test.
Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest
from test_evidence_packs_postgres import Company, world  # noqa: F401 (world is a fixture)

from services.close import checks
from services.close.common import Period
from services.routes.reporting import financial

pytestmark = pytest.mark.runtime_defaults
NOVEMBER = Period("2026-11", date(2026, 11, 1), date(2026, 11, 30), "open", None)
DECEMBER = Period("2026-12", date(2026, 12, 1), date(2026, 12, 31), "open", None)


class Books(Company):
    def __init__(self, world):  # noqa: F811
        super().__init__(world)
        with self.connect() as db:
            self.db = db
            self.suspense = self.one("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type,statement,
                normal_balance) VALUES (%s,'1990','Suspense Account','asset','balance_sheet','debit') RETURNING id""",
                                     self.id)

    def post(self, account, when, amount, reverses=None):
        """A posted journal on the account, against expenses."""
        bank, self.bank = self.bank, account
        try:
            with self.connect() as db:
                self.db = db
                return self.journal(when, "Synthetic entry", amount, "reversal" if reverses else "manual",
                                    reverses, reverses)
        finally:
            self.bank = bank

    def reverse(self, journal):
        """The app's own reversal, dated like the original."""
        response = self.world["client"].post(f"/api/ledger/journals/{journal}/reverse", headers=self.headers("local_admin"))
        assert response.status_code in (200, 201), response.text

    def reverse_on(self, journal, account, when, amount):
        """A reversal on a later date, which the routes do not make today but the ledger allows."""
        self.post(account, when, amount, journal)
        with self.connect() as db:
            db.execute("UPDATE journal_headers SET status='reversed' WHERE id=%s AND tenant_id=%s", (journal, self.id))

    def suspense_empty(self, period=NOVEMBER):
        with self.connect() as db:
            return checks.suspense_empty(db, self.id, period)

    def bank_cash_positive(self, period=NOVEMBER):
        with self.connect() as db:
            return checks.bank_cash_positive(db, self.id, period)

    def balances(self, end):
        """(close checks, balance sheet) of the bank and the suspense account at the date."""
        with self.connect() as db:
            close = {row["id"]: row["balance"] for bank, names in ((True, checks.BANK_OR_CASH), (False, checks.SUSPENSE))
                     for row in checks._ledger_balances(db, self.id, end, names, bank_accounts=bank)}
            report = {row["account_id"]: row["debit"] - row["credit"]
                      for row in financial._account_balances(db, self.id, end)}
        return [tuple(found.get(account, D(0)) for account in (self.bank, self.suspense)) for found in (close, report)]


@pytest.fixture
def books(world):  # noqa: F811
    return Books(world)


def test_posted_and_reversed_inside_the_period_is_zero(books):
    books.reverse(books.post(books.suspense, date(2026, 11, 12), "200.00"))
    close, report = books.balances(NOVEMBER.ends_on)
    assert close == report == (D("1129.90"), D("0.00"))


def test_an_empty_suspense_account_passes_after_a_reversal(books):
    books.reverse(books.post(books.suspense, date(2026, 11, 12), "200.00"))
    assert books.suspense_empty()["status"] == "pass"


def test_a_reversal_does_not_hide_what_is_left_in_suspense(books):
    books.post(books.suspense, date(2026, 11, 5), "200.00")
    books.reverse(books.post(books.suspense, date(2026, 11, 12), "200.00"))
    found = books.suspense_empty()
    assert (found["status"], found["count"]) == ("fail", 1) and found["evidence"][0]["value"] == "RM 200.00"


def test_a_reversed_deposit_does_not_put_the_bank_below_zero(books):
    books.reverse(books.post(books.bank, date(2026, 11, 12), "2000.00"))
    found = books.bank_cash_positive()
    assert found["status"] == "pass" and found["evidence"][0]["value"] == "RM 1,129.90"


def test_a_reversed_payment_does_not_hide_a_bank_below_zero(books):
    books.post(books.bank, date(2026, 11, 5), "-2000.00")
    books.reverse(books.post(books.bank, date(2026, 11, 12), "-1000.00"))
    found = books.bank_cash_positive()
    assert (found["status"], found["count"]) == ("fail", 1) and found["evidence"][0]["value"] == "-RM 870.10"


def test_reversed_after_the_period_the_original_still_counts_at_its_end(books):
    journal = books.post(books.suspense, date(2026, 11, 12), "200.00")
    books.reverse_on(journal, books.suspense, date(2026, 12, 2), "-200.00")
    assert books.suspense_empty()["evidence"][0]["value"] == "RM 200.00"
    assert books.suspense_empty(DECEMBER)["status"] == "pass"
    for end, suspense in ((date(2026, 11, 30), "200.00"), (date(2026, 12, 1), "200.00"), (date(2026, 12, 31), "0.00")):
        close, report = books.balances(end)
        assert close == report and close[1] == D(suspense)


def test_a_draft_journal_does_not_count(books):
    journal = books.post(books.suspense, date(2026, 11, 12), "200.00")
    with books.connect() as db:
        db.execute("SET LOCAL session_replication_role = replica")
        db.execute("UPDATE journal_headers SET status='draft' WHERE id=%s AND tenant_id=%s", (journal, books.id))
    assert books.suspense_empty()["status"] == "pass"


# ------------------------------------------------------------------------------------------------ other currencies
# FIXES-18C item 1: these checks count what the reports count (ringgit) and say what they left out.

LEFT_OUT = "in another currency {} left out"


def foreign(books, account, when, amount, currency="USD"):
    """A journal on the account whose source, a settlement, is in another currency."""
    value = D(amount)
    with books.connect() as db:
        books.db = db
        settlement = books.one("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,
            currency,source_type,created_by) VALUES (%s,%s,%s,%s,%s,%s,'manual_record',%s) RETURNING id""",
                               books.id, f"FX-{currency}-{amount}-{when}", when, "money_in" if value > 0 else "money_out",
                               abs(value), currency, books.admin)
        bank, books.bank = books.bank, account
        try:
            return books.journal(when, "Synthetic foreign entry", amount, "settlement", settlement)
        finally:
            books.bank = bank


def test_a_foreign_payment_does_not_put_a_ringgit_bank_below_zero(books):
    assert "currency" not in books.bank_cash_positive()["detail"]
    foreign(books, books.bank, date(2026, 11, 12), "-2000.00")
    found = books.bank_cash_positive()
    assert found["status"] == "pass" and found["evidence"][0]["value"] == "RM 1,129.90"
    assert "1 posted entry " + LEFT_OUT.format("is") in found["detail"]
    close, report = books.balances(NOVEMBER.ends_on)
    assert close == report


def test_a_foreign_deposit_does_not_hide_a_bank_below_zero_and_the_note_is_there(books):
    books.post(books.bank, date(2026, 11, 5), "-2000.00")
    foreign(books, books.bank, date(2026, 11, 12), "5000.00")
    found = books.bank_cash_positive()
    assert found["status"] == "fail" and found["evidence"][0]["value"] == "-RM 870.10"
    assert LEFT_OUT.format("is") in found["detail"]


def test_a_foreign_entry_alone_keeps_suspense_open_in_its_own_currency(books):
    foreign(books, books.suspense, date(2026, 11, 12), "200.00")
    found = books.suspense_empty()
    assert (found["status"], found["count"]) == ("fail", 1)
    assert [e["value"] for e in found["evidence"]] == ["USD 200.00"] and LEFT_OUT.format("is") in found["detail"]


def test_currencies_in_suspense_are_never_added_together(books):
    foreign(books, books.suspense, date(2026, 11, 12), "200.00")
    foreign(books, books.suspense, date(2026, 11, 13), "-200.00", "SGD")
    books.post(books.suspense, date(2026, 11, 14), "50.00")
    found = books.suspense_empty()
    assert (found["status"], found["count"]) == ("fail", 1)
    assert [e["value"] for e in found["evidence"]] == ["RM 50.00", "-SGD 200.00", "USD 200.00"]


def test_a_reversed_foreign_entry_does_not_keep_suspense_open(books):
    journal = foreign(books, books.suspense, date(2026, 11, 12), "200.00")
    books.reverse_on(journal, books.suspense, date(2026, 12, 2), "-200.00")
    assert books.suspense_empty()["status"] == "fail"   # at the end of November it is still there
    found = books.suspense_empty(DECEMBER)
    assert (found["status"], found["evidence"]) == ("pass", []) and "2 posted entries " + LEFT_OUT.format("are") in found["detail"]


def test_a_bank_account_with_no_entries_is_listed_at_zero(books):
    with books.connect() as db:
        db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type,statement,normal_balance)
            VALUES (%s,'1099','Spare Bank','asset','balance_sheet','debit')""", (books.id,))
    assert ("1099 Spare Bank", "RM 0.00") in [(e["label"], e["value"]) for e in books.bank_cash_positive()["evidence"]]


def test_the_books_balance_strip_leaves_the_same_entries_out(books):
    from services.close import books_balance

    foreign(books, books.bank, date(2026, 11, 12), "-2000.00")
    with books.connect() as db:
        strip = books_balance.debits_equal_credits(db, books.id, NOVEMBER, books_balance._balances_by_account(
            db, books.id, NOVEMBER.ends_on))
        balance = books_balance._balances_by_account(db, books.id, NOVEMBER.ends_on)[str(books.bank)]
    assert strip["state"] == "balances" and strip["note"].startswith("1 posted entry in another currency is left out")
    assert balance["debit"] - balance["credit"] == D("1129.90")
