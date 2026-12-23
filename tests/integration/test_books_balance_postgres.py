"""LED-02: the five books-balance checks, on the three demo companies and with errors planted. Synthetic data only.

Each company is seeded once (three months, September to November 2026). A planted error runs inside a transaction
that is rolled back, so the next test sees clean books. Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from datetime import date
from decimal import Decimal as D
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row
from test_evidence_packs_postgres import MIGRATIONS, SCHEMA

import main
from ai.synthetic.sme_books import books_for
from database.schema_compatibility import apply_migrations
from services.admin.demo_company import HEADERS, _remote_destination
from services.close.books_balance import BALANCES, CANNOT, DIFFERS, build_books_balance
from services.close.common import resolve_period

pytestmark = pytest.mark.runtime_defaults
CODES = ("TKK", "EHB", "CDA")
KEYS = ["debits-equal-credits", "payables-control", "receivables-control", "bank-balance", "opening-continuity"]
PASSWORD = "FixtureTeam!2026"  # synthetic, this test only
URL = "/api/close/{}/books-balance"


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("These tests require a disposable loopback PostgreSQL database")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = "test_led02_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch, folder = pytest.MonkeyPatch(), tmp_path_factory.mktemp("led02")
    for key, value in {"DATABASE_URL": target, "APP_ENV": "development", "DB_POOL_SIZE": "0", "S3_BUCKET": "",
                       "DOCUMENT_STORAGE_PATH": str(folder / "objects"),
                       "AUTH_SECRET": "synthetic-auth-secret-for-books-balance-tests"}.items():
        patch.setenv(key, value)

    @contextmanager
    def connect(autocommit=False):
        with psycopg.connect(target, row_factory=dict_row, autocommit=autocommit) as db:
            yield db

    try:
        with connect() as db:
            apply_migrations(db, SCHEMA, MIGRATIONS)
        from services.admin import company_seed

        seeding, tenants = company_seed.require_target(False), {}
        for code in CODES:
            books = books_for(code)
            company_seed.seed(seeding, books, folder / code, PASSWORD)
            with connect() as db:
                tenants[code] = company_seed.find_company(db, books)["id"]
        with connect() as db:
            super_admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (NULL,'LED Super Admin','super.led02@example.test','super_admin','active',false)
                RETURNING *""").fetchone()
        yield {"connect": connect, "tenants": tenants, "super_admin": super_admin,
               "client": TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)}
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


class Books:
    """One company's checks, inside one transaction that is rolled back at the end."""

    def __init__(self, db, tenant):
        self.db, self.tenant = db, tenant

    def checks(self, code="2026-10"):
        found = build_books_balance(self.db, self.tenant, resolve_period(self.db, self.tenant, code))
        return {check["key"]: check for check in found["checks"]}

    def states(self, code="2026-10"):
        return {key: check["state"] for key, check in self.checks(code).items()}

    def one(self, statement, *params):
        return self.db.execute(statement, params).fetchone()

    def account(self, code):
        return self.one("SELECT id FROM ledger_accounts WHERE tenant_id=%s AND code=%s", self.tenant, code)["id"]

    def admin(self):
        return self.one("SELECT id FROM users WHERE tenant_id=%s AND role='local_admin' LIMIT 1", self.tenant)["id"]

    def reconciliation(self, ends_on, assignment):
        self.db.execute(f"UPDATE bank_reconciliation_periods SET {assignment} WHERE tenant_id=%s AND ends_on=%s",
                        (self.tenant, ends_on))

    def journal(self, when, lines, *, source_type="manual", source_id=None, reverses=None):
        """A posted journal written directly, past the database's balance rule when the lines do not balance."""
        admin = self.admin()
        self.db.execute("SET LOCAL session_replication_role = replica")
        period = self.one("""SELECT id FROM accounting_periods WHERE tenant_id=%s AND starts_on<=%s AND ends_on>=%s
            ORDER BY starts_on LIMIT 1""", self.tenant, when, when)["id"]
        journal = self.one("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
            journal_date,description,posted_by,status,posted_at,reversed_journal_id)
            VALUES (%s,%s,%s,%s,%s,%s,'Planted',%s,'posted',now(),%s) RETURNING id""", self.tenant, period,
                           uuid.uuid4().hex, source_type, source_id, when, admin, reverses)["id"]
        for number, (account, debit, credit) in enumerate(lines, 1):
            self.db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,line_number,account_id,debit,credit)
                VALUES (%s,%s,%s,%s,%s,%s)""", (self.tenant, journal, number, self.account(account), debit, credit))
        self.db.execute("SET LOCAL session_replication_role = origin")
        return journal


@contextmanager
def planted(world, code="TKK"):
    with world["connect"]() as db:
        try:
            yield Books(db, world["tenants"][code])
        finally:
            db.rollback()


def only_differs(books, key, code="2026-10"):
    states = books.states(code)
    assert states[key] == DIFFERS, books.checks(code)[key]
    assert [other for other, state in states.items() if state == DIFFERS] == [key], states


# ------------------------------------------------------------------------------------------- the demo companies

@pytest.mark.parametrize("code", CODES)
def test_the_demo_companies_balance_where_the_evidence_exists(world, code):
    """Each pack closes September, reconciles October, and its November statement stops on the 23rd."""
    expected = {"2026-09": [BALANCES] * 4 + [CANNOT], "2026-10": [BALANCES] * 5,
                "2026-11": [BALANCES] * 3 + [CANNOT] * 2}
    with planted(world, code) as books:
        for month, states in expected.items():
            checks = books.checks(month)
            assert list(checks) == KEYS
            assert [c["state"] for c in checks.values()] == states, (month, checks)
            for check in checks.values():
                assert len(check["figures"]) == 2
                if check["state"] == CANNOT:
                    assert check["reason"] and [f["amount"] for f in check["figures"]] == [None, None]
                    assert check["difference"] is None
                else:
                    assert check["reason"] is None and check["difference"] == D("0.00")
        assert "23 Nov 2026" in books.checks("2026-11")["bank-balance"]["reason"]
        assert "not closed" in books.checks("2026-11")["opening-continuity"]["reason"]


def test_a_completed_reconciliation_also_counts_as_where_the_month_closed(world):
    with planted(world) as books:
        books.reconciliation(date(2026, 10, 31), "status='completed', signed_off_at=now(), signed_off_by="
                             f"'{books.admin()}'")
        assert books.states("2026-11")["opening-continuity"] == BALANCES


# ------------------------------------------------------------------------------------------- planted errors

def test_an_unbalanced_line_turns_only_debits_and_credits(world):
    with planted(world) as books:
        books.journal(date(2026, 10, 10), [("6000", D("0.01"), D(0))])
        only_differs(books, "debits-equal-credits")
        assert books.checks()["debits-equal-credits"]["difference"] == D("0.01")


def test_a_payable_with_no_bill_turns_only_the_payables_check(world):
    with planted(world) as books:
        books.journal(date(2026, 10, 10), [("6000", D("75.00"), D(0)), ("2000", D(0), D("75.00"))])
        only_differs(books, "payables-control")
        check = books.checks()["payables-control"]
        assert check["figures"][0]["amount"] - check["figures"][1]["amount"] == D("75.00")


def test_a_receivable_with_no_invoice_turns_only_the_receivables_check(world):
    with planted(world) as books:
        books.journal(date(2026, 10, 10), [("1100", D("75.00"), D(0)), ("4000", D(0), D("75.00"))])
        only_differs(books, "receivables-control")


def test_a_wrong_statement_closing_turns_only_the_bank_check(world):
    with planted(world) as books:
        books.reconciliation(date(2026, 10, 31), "closing_balance=closing_balance+10")
        only_differs(books, "bank-balance")


@pytest.mark.parametrize("column,ends_on", [("opening_balance", date(2026, 10, 31)),
                                            ("closing_balance", date(2026, 9, 30)),
                                            ("book_balance", date(2026, 9, 30))])
def test_a_wrong_opening_turns_only_the_continuity_check(world, column, ends_on):
    with planted(world) as books:
        books.reconciliation(ends_on, f"{column}={column}+10")
        only_differs(books, "opening-continuity")


def test_an_entry_back_dated_into_a_closed_month_turns_continuity(world):
    with planted(world, "CDA") as books:
        books.journal(date(2026, 9, 30), [("1010", D("5.00"), D(0)), ("4000", D(0), D("5.00"))])
        assert books.states("2026-10")["opening-continuity"] == DIFFERS


def test_only_a_differing_books_line_carries_the_hint(world):
    with planted(world) as books:
        check = books.checks()["opening-continuity"]
        assert check["hint"] is None and [line["hint"] for line in check["lines"]] == [None, None]
        books.reconciliation(date(2026, 9, 30), "book_balance=book_balance+10")
        check = books.checks()["opening-continuity"]
        statement, saved = check["lines"]
        assert statement["hint"] is None and saved["figures"][0]["label"] == "Book balance entered in that reconciliation"
        assert "dated into that month" in saved["hint"] and "typed in wrongly" in saved["hint"]
        assert check["hint"] == saved["hint"] and check["reason"] is None


# ------------------------------------------------------------------------------- reversals and other currencies

def test_a_posted_and_reversed_journal_changes_nothing(world):
    with planted(world) as books:
        before = books.checks()
        lines = [("1010", D("500.00"), D(0)), ("2000", D(0), D("500.00"))]
        journal = books.journal(date(2026, 10, 12), lines)
        books.journal(date(2026, 10, 12), [(account, credit, debit) for account, debit, credit in lines],
                      source_type="reversal", reverses=journal)
        books.db.execute("SET LOCAL session_replication_role = replica")
        books.db.execute("UPDATE journal_headers SET status='reversed' WHERE id=%s AND tenant_id=%s",
                         (journal, books.tenant))
        after = books.checks()
        assert {key: c["state"] for key, c in after.items()} == {key: c["state"] for key, c in before.items()}
        for key in ("payables-control", "bank-balance"):
            assert after[key]["figures"] == before[key]["figures"]


def test_a_non_myr_bill_is_left_out_of_both_sides_and_said_so(world):
    with planted(world) as books:
        before = books.checks()["payables-control"]
        assert before["note"] is None
        admin = books.admin()
        books.db.execute("SET LOCAL session_replication_role = replica")
        document = books.one("""INSERT INTO documents(document_code,tenant_id,owner_id,original_filename,kind,category,storage_path,
            mime_type,file_size_bytes,file_hash_sha256,status) VALUES (%s,%s,%s,'usd.png','bill','accounts_payable',
            'synthetic/usd.png','image/png',1,%s,'completed') RETURNING id""", uuid.uuid4().hex, books.tenant, admin,
                             uuid.uuid4().hex * 2)["id"]
        books.db.execute("""INSERT INTO standardised_records(record_code,document_id,tenant_id,category,currency,
            total_amount,invoice_date,snapshot) VALUES (%s,%s,%s,'accounts_payable','USD',200,%s,'{}')""",
                         (uuid.uuid4().hex, document, books.tenant, date(2026, 10, 10)))
        books.journal(date(2026, 10, 10), [("6000", D("200.00"), D(0)), ("2000", D(0), D("200.00"))],
                      source_type="document", source_id=document)
        check = books.checks()["payables-control"]
        assert check["state"] == BALANCES and check["figures"] == before["figures"]
        assert "another currency" in check["note"]


# ----------------------------------------------------------------------------------------------- missing evidence

def test_empty_books_cannot_be_checked_and_show_no_zero(world):
    with planted(world) as books:
        tenant = books.one("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
            VALUES ('LED Empty','led-empty','led-empty@example.test',10) RETURNING id""")["id"]
        checks = Books(books.db, tenant).checks()
        assert [c["state"] for c in checks.values()] == [CANNOT] * 5
        for check in checks.values():
            assert check["reason"] and [f["amount"] for f in check["figures"]] == [None, None]


def test_no_statement_closing_balance_cannot_be_checked(world):
    with planted(world) as books:
        books.db.execute("DELETE FROM bank_reconciliation_periods WHERE tenant_id=%s AND ends_on=%s",
                         (books.tenant, date(2026, 10, 31)))
        check = books.checks()["bank-balance"]
        assert check["state"] == CANNOT and "closing balance" in check["reason"]
        assert [f["amount"] for f in check["figures"]] == [None, None]


def test_two_statement_accounts_on_one_ledger_account_cannot_be_checked(world):
    with planted(world) as books:
        books.db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,status) VALUES (%s,'999-SECOND',%s,'csv','led-v1',%s,'confirmed')""",
                         (books.tenant, uuid.uuid4().hex * 2, books.admin()))
        check = books.checks()["bank-balance"]
        assert check["state"] == CANNOT and "same ledger account" in check["reason"]


# -------------------------------------------------------------------------------------------------- the route

def session(world, user_id):
    sid = str(uuid.uuid4())
    with world["connect"]() as db:
        db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
            VALUES (%s,%s,%s,now()+interval '2 hours')""", (sid, uuid.uuid4().hex, user_id))
    return {**HEADERS, "Cookie": f"{main.ACCESS}={main.create_access_token(str(user_id), sid)}"}


def get(world, user_id, period="2026-10", headers=None):
    return world["client"].get(URL.format(period), headers={**session(world, user_id), **(headers or {})})


def person(world, code, role):
    with world["connect"]() as db:
        return db.execute("SELECT id FROM users WHERE tenant_id=%s AND role=%s LIMIT 1",
                          (world["tenants"][code], role)).fetchone()["id"]


@pytest.mark.parametrize("role", ["local_admin", "accountant"])
def test_the_route_answers_the_companys_own_people(world, role):
    response = get(world, person(world, "TKK", role))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["period"]["code"] == "2026-10" and [c["key"] for c in body["checks"]] == KEYS
    assert body["checks"][0]["state"] == "balances" and body["currency"] == "MYR"


def test_another_company_only_ever_sees_its_own_books(world):
    mine = get(world, person(world, "TKK", "accountant")).json()["checks"]
    theirs = get(world, person(world, "EHB", "accountant")).json()["checks"]
    assert mine[0]["figures"] != theirs[0]["figures"]


def test_a_super_admin_is_refused_with_and_without_a_support_session(world):
    admin = world["super_admin"]["id"]
    refused = get(world, admin)
    assert refused.status_code == 403 and refused.json()["detail"]["requestId"]
    with world["connect"]() as db:
        support = db.execute("""INSERT INTO support_sessions(tenant_id,admin_id,reason,expires_at)
            VALUES (%s,%s,'synthetic test',now()+interval '1 hour') RETURNING id""",
                             (world["tenants"]["TKK"], admin)).fetchone()["id"]
    supported = get(world, admin, headers={"X-Support-Session": str(support)})
    assert supported.status_code == 403 and supported.json()["detail"]["code"] == "SUPER_ADMIN_NOT_ALLOWED"


def test_nobody_signed_in_is_refused(world):
    assert world["client"].get(URL.format("2026-10"), headers=HEADERS).status_code == 401


def test_bad_periods(world):
    user = person(world, "TKK", "accountant")
    assert get(world, user, "nope-not-a-period").status_code == 404
    assert get(world, user, "bad%20code").status_code == 422


def test_the_route_writes_nothing(world):
    with world["connect"]() as db:
        before = db.execute("SELECT count(*) AS n FROM audit_logs").fetchone()["n"]
    assert get(world, person(world, "TKK", "accountant")).status_code == 200
    with world["connect"]() as db:
        assert db.execute("SELECT count(*) AS n FROM audit_logs").fetchone()["n"] == before
