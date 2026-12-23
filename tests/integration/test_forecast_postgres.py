"""The thirteen-week forecast on real books (FC-01): parity with today's projection, settled history, company
isolation, one read-only snapshot and speed. Disposable local PostgreSQL only; all data is synthetic."""
import os
import time
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main
from database.schema_compatibility import apply_migrations
from security.authentication import create_access_token
from services.admin.demo_company import _remote_destination
from services.admin.knt_reset import reset
from services.admin.knt_seed import locked_database
from services.forecast import engine, rows
from services.insights import commentary, overview
from services.routes.home.lanes import company_today
from services.routes.reporting import financial

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
FORECAST = "/api/agents/forecast"
D = Decimal


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("Forecast tests require a disposable loopback PostgreSQL database")
    name = "test_forecast_" + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in (("DATABASE_URL", target), ("APP_ENV", "development"), ("S3_BUCKET", ""), ("DB_POOL_SIZE", "0"),
                       ("AI_ASSIST", "off"), ("AUTH_SECRET", "synthetic-auth-secret-for-forecast-tests-" + uuid4().hex),
                       ("DOCUMENT_STORAGE_PATH", str(tmp_path_factory.mktemp("objects")))):
        patch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with locked_database() as connect:
            reset(connect, tmp_path_factory.mktemp("pack"), "FixtureDemo!2026")
            yield connect
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def client_for(connect, user):
    with connect() as db:
        session_id, _, _ = main.issue_session(db, user)
    return TestClient(main.app, cookies={main.ACCESS: create_access_token(str(user["id"]), session_id)},
                      headers={"X-Requested-With": "AccountingIntelligence"})


class Books:
    """A new company with only what a test writes into it."""

    def __init__(self, connect):
        self.connect, code = connect, uuid4().hex[:10]
        self.tenant = self.one("INSERT INTO tenants(name,registration_number,admin_email) VALUES (%s,%s,%s) RETURNING id",
                               f"Forecast {code}", code, f"{code}@example.test")["id"]
        self.admin = self.one("""INSERT INTO users(tenant_id,name,email,role,status)
            VALUES (%s,'Admin',%s,'local_admin','active') RETURNING *""", self.tenant, f"a-{code}@example.test")
        self.today = self.read(lambda db: company_today(db, self.tenant))

    def one(self, query, *params):
        with self.connect() as db:
            cursor = db.execute(query, params)
            return cursor.fetchone() if cursor.description else None

    def read(self, work):
        with self.connect() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            return work(db)

    def day(self, days):
        return self.today + timedelta(days=days)

    def contact(self, kind, name):
        column = {"vendors": "vendor_name", "customers": "customer_name"}[kind]
        return self.one(f"INSERT INTO {kind}(tenant_id,{column}) VALUES (%s,%s) RETURNING id", self.tenant, name)["id"]

    def typed(self, kind, amount, due=None, *, party="Kedai Maju", dated=-60, vendor=None, customer=None, number=None,
              reference=None, status="ready", settlement=None):
        return self.one("""INSERT INTO erp_document_headers(tenant_id,document_type,document_number,status,vendor_id,
                customer_id,contact_name,document_date,due_date,total_amount,reference_no,settlement_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", self.tenant, kind, number or uuid4().hex[:12],
                        status, vendor, customer, party, self.day(dated), None if due is None else self.day(due), amount,
                        reference, settlement)["id"]

    def at(self, days):
        """23:30 on that day in Kuala Lumpur, which is still the afternoon in UTC."""
        return f"{self.day(days)} 23:30:00+08"

    def allocate(self, source, target, amount, days, reversed_on=None):
        self.one("""INSERT INTO erp_document_allocations(tenant_id,source_document_id,target_document_id,amount,created_at,
                status,reversed_at) VALUES (%s,%s,%s,%s,%s,%s,%s)""", self.tenant, source, target, amount, self.at(days),
                 "active" if reversed_on is None else "reversed", None if reversed_on is None else self.at(reversed_on))

    def scanned(self, amount, due=None, *, kind="bill", party="Sinar Rent", number=None, vendor=None, dated=-60):
        category = "accounts_receivable" if kind == "invoice" else "accounts_payable"
        marker = uuid4().hex
        document = self.one("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,
                mime_type,file_size_bytes,file_hash_sha256,status)
            VALUES (%s,%s,'a.pdf',%s,%s,'synthetic/none.pdf','application/pdf',100,%s,'completed') RETURNING id""",
                            self.tenant, self.admin["id"], kind, category, marker * 2)["id"]
        submission = self.one("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,content_revision)
            VALUES (%s,%s,%s,'submitted',1) RETURNING id""", document, self.tenant, self.admin["id"])["id"]
        self.one("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,
            approved_content_revision) VALUES (%s,%s,%s,%s,'approved',1)""", submission, document, self.tenant,
                 self.admin["id"])
        return self.one("""INSERT INTO standardised_records(document_id,tenant_id,category,vendor_id,supplier_name,
                buyer_name,invoice_number,invoice_date,due_date,total_amount,snapshot)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'{}') RETURNING id""", document, self.tenant, category, vendor,
                        party if kind != "invoice" else None, party if kind == "invoice" else None, number,
                        self.day(dated), None if due is None else self.day(due), amount)["id"]

    def settle(self, record, amount, days, direction="money_out"):
        settlement = self.one("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,currency,
                source_type,created_by) VALUES (%s,%s,%s,%s,%s,'MYR','manual_record',%s) RETURNING id""", self.tenant,
                              uuid4().hex, self.day(days), direction, amount, self.admin["id"])["id"]
        allocation = self.one("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,created_by,
                created_at) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""", self.tenant, settlement, record, amount,
                              self.admin["id"], self.at(days))["id"]
        return settlement, allocation

    def undo(self, settlement, record, allocation, amount, days):
        self.one("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,status,created_by,reversed_at,
                reversal_reason,reverses_allocation_id) VALUES (%s,%s,%s,%s,'reversed',%s,%s,'Undone',%s)""", self.tenant,
                 settlement, record, amount, self.admin["id"], self.at(days), allocation)

    def items(self):
        return self.read(lambda db: rows.load_items(db, self.tenant, self.today))

    def report(self, minimum=None):
        return self.read(lambda db: engine.build_forecast(db, self.admin, minimum))

    def client(self):
        return client_for(self.connect, self.admin)


@pytest.fixture
def books(world):
    return Books(world)


def same_as_todays_projection(connect, user):
    """The committed line against services/insights/overview.build_forecast, and the open items against the ageing."""
    tenant = user["tenant_id"]
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        today = company_today(db, tenant)
        projection = overview.build_forecast(db, tenant, today)
        report = engine.build_forecast(db, user)
        items = rows.load_items(db, tenant, today)
        ageing = {side: financial._ageing(db, tenant, today, kind)["rows"] for side, kind in rows.REPORTS.items()}
    ninety, line = projection["horizons"][-1], report["lines"]["committed"]
    assert ninety["date"] == report["lastDay"] == line["buckets"][-1]["to"]
    assert report["openingBalance"] == projection["openingBalance"]
    assert (line["totals"]["moneyIn"], line["totals"]["moneyOut"], line["totals"]["closingBalance"]) == (
        ninety["receivablesDue"], ninety["payablesDue"], ninety["projectedBalance"])
    undated = projection["noDueDate"]
    assert (report["noDueDate"]["moneyIn"], report["noDueDate"]["moneyOut"], report["noDueDate"]["count"]) == (
        undated["receivables"], undated["payables"], undated["receivableCount"] + undated["payableCount"])
    for side, listed in ageing.items():
        mine = sorted((i.source, i.party or "", i.number, str(i.document_date), str(i.due_on), i.outstanding)
                      for i in rows.open_items(items) if i.direction == side)
        assert mine == sorted((r["source"], r["contactName"] or "", r["documentNumber"], str(r["documentDate"]),
                               str(r["dueDate"]), r["outstanding"]) for r in listed)
    # The same dates at 30 and 60 days too, from the item rows.
    for horizon in projection["horizons"]:
        until = [r for r in report["items"] if r["dueDate"] and r["dueDate"] <= horizon["date"]]
        assert sum((r["amount"] for r in until if r["direction"] == "in"), D(0)) == horizon["receivablesDue"]
        assert sum((r["amount"] for r in until if r["direction"] == "out"), D(0)) == horizon["payablesDue"]
    return report


# ------------------------------------------------------------------------------------------------ parity

def test_the_committed_line_equals_todays_projection_on_the_demo_books(world):
    with world() as db:
        user = db.execute("""SELECT u.* FROM users u JOIN tenants t ON t.id=u.tenant_id
            WHERE t.tenant_code='KNT' AND u.role='local_admin'""").fetchone()
    report = same_as_todays_projection(world, user)
    assert report["basis"]["openInvoices"] and report["basis"]["openBills"]
    assert {row["source"] for row in report["items"]} >= {"typed", "scanned"}


def test_the_committed_line_equals_todays_projection_on_awkward_books(books):
    vendor = books.contact("vendors", "Sinar Rent")
    paid = books.typed("payment", "500.00")
    for amount, due in (("100.10", -5), ("200.20", 0), ("300.30", 90), ("400.40", 91), ("50.00", None)):
        books.typed("invoice", amount, due)
    part = books.typed("invoice", "80.00", 10)
    books.allocate(paid, part, "30.00", -1)
    books.allocate(paid, part, "20.00", -3, reversed_on=-2)
    books.typed("debit-note", "7.00", 3)
    books.typed("invoice", "999.00", 3, status="draft")
    books.typed("bill", "60.00", 20, party="Sinar Rent", vendor=vendor, reference="INV-9")
    books.scanned("60.00", 20, number=" inv-9 ")  # a copy of the typed bill: counted once
    books.scanned("61.00", 20, number="INV-9", party="Someone Else")  # the same number from another supplier: kept
    record = books.scanned("90.00", 30, number="INV-10")
    settlement, allocation = books.settle(record, "40.00", -4)
    books.undo(settlement, record, allocation, "40.00", -1)
    books.settle(record, "10.00", -1)
    books.scanned("45.00", 12, kind="invoice", party="Kedai Maju")
    report = same_as_todays_projection(books.connect, books.admin)
    outstanding = sorted(row["amount"] for row in report["items"] if row["direction"] == "out")
    assert outstanding == [D("60.00"), D("61.00"), D("80.00")]


# ------------------------------------------------------------------------------------------------ settled history

def test_lateness_is_the_last_standing_cash_allocation_on_its_local_day(books):
    payment, note = books.typed("payment", "9999.00"), books.typed("credit-note", "9999.00")
    # Paid in two parts: the last part counts. 23:30 in Kuala Lumpur is the same local day, not the UTC one.
    parts = books.typed("invoice", "100.00", -30)
    books.allocate(payment, parts, "60.00", -28)
    books.allocate(payment, parts, "40.00", -20)
    # A later part that was undone, then settled by an earlier-dated one that stands.
    undone = books.typed("invoice", "100.00", -30)
    books.allocate(payment, undone, "100.00", -25)
    books.allocate(payment, undone, "100.00", -10, reversed_on=-9)
    # Cash, then a credit note for the rest: the credit note is not cash.
    mixed = books.typed("invoice", "100.00", -30)
    books.allocate(payment, mixed, "90.00", -33)
    books.allocate(note, mixed, "10.00", -2)
    # Settled by a credit note alone, still partly open, or with no due date: no habit to learn.
    books.allocate(note, books.typed("invoice", "100.00", -30), "100.00", -1)
    books.allocate(payment, books.typed("invoice", "100.00", -30), "99.99", -1)
    books.allocate(payment, books.typed("invoice", "100.00", None), "100.00", -1)
    assert sorted(days for _, days in rows.settled_history(books.items(), "in")) == [-3, 5, 10]
    assert rows.settled_history(books.items(), "out") == []


def test_scanned_history_leaves_out_reversals_and_credit_notes_and_joins_the_typed_contact(books):
    vendor = books.contact("vendors", "Sinar Rent")
    books.typed("bill", "10.00", 5, party="Sinar Rent", vendor=vendor)
    first = books.scanned("100.00", -30, vendor=vendor)
    settlement, allocation = books.settle(first, "100.00", -5)
    books.undo(settlement, first, allocation, "100.00", -4)
    books.settle(first, "100.00", -22)
    by_name = books.scanned("50.00", -30, party="SINAR  RENT.")
    books.settle(by_name, "50.00", -18)
    credited = books.scanned("70.00", -30, vendor=vendor)
    settlement, _ = books.settle(credited, "70.00", -1)
    books.typed("purchase-credit-note", "70.00", party="Sinar Rent", vendor=vendor, settlement=settlement)
    history = rows.settled_history(books.items(), "out")
    assert sorted(days for _, days in history) == [8, 12]
    assert {party for party, _ in history} == {f"out:contact:{vendor}"}
    [supplier] = books.report()["habits"]["suppliers"]
    assert (supplier["basis"], supplier["settledItems"], supplier["openItems"]) == ("blend", 2, 1)


def test_a_regular_bill_not_billed_yet_is_added_and_one_received_but_not_reviewed_is_not(books):
    def months_back(count):
        return overview.shift_month(books.today.replace(day=1), -count)
    for back in (1, 2, 3):
        day = (months_back(back).replace(day=10) - books.today).days
        books.typed("bill", "1200.00", None, party="Sinar Rent", dated=day)
        books.typed("bill", "300.00", None, party="Tenaga", dated=day)
    books.typed("bill", "310.00", None, party="Tenaga", dated=0, status="draft")  # received, not reviewed
    regular = [row for row in books.report()["items"] if row["source"] == "recurring"]
    this_month = [row["party"] for row in regular if row["expectedDate"].month == books.today.month]
    assert this_month == ["Sinar Rent"]
    assert {row["amount"] for row in regular if row["party"] == "Tenaga"} == {D("300.00")}
    assert all(row["note"] and row["committedWeek"] is None and row["partyKey"] == "out:name:" + row["party"].lower()
               for row in regular)


# ------------------------------------------------------------------------------------------------ the route

def test_the_route_answers_with_money_as_text_and_the_low_week(books):
    late = books.typed("bill", "750.50", 8, party="Sinar Rent")
    client = books.client()
    body = client.get(FORECAST, params={"minimumCash": "0"}).json()
    committed = body["lines"]["committed"]
    assert body["kind"] == "projection" and len(committed["buckets"]) == len(body["lines"]["expected"]["buckets"]) == 13
    assert committed["buckets"][1]["moneyOut"] == "750.50" and committed["totals"]["closingBalance"] == "-750.50"
    assert committed["lowWeek"]["week"] == 2 and committed["lowWeek"]["itemIds"] == [f"typed:{late}"]
    assert body["explanation"]["fallbackReason"] == "not_requested" and "RM 750.50" in str(body["explanation"])
    assert client.get(FORECAST).json()["lines"]["committed"]["lowWeek"] is None
    again = client.get(FORECAST, params={"minimumCash": "0"}).json()
    assert {**again, "generatedAt": None} == {**body, "generatedAt": None}


@pytest.mark.parametrize("params", [{"minimumCash": value} for value in ("-1", "NaN", "Infinity", "1.005", "abc", "1e30")]
                         + [{"wording": "poem"}])
def test_a_bad_request_value_is_refused(world, params):
    books = Books(world)
    assert books.client().get(FORECAST, params=params).status_code == 422


def test_only_the_companys_own_people_read_it_and_another_company_adds_nothing(world, books):
    other = Books(world)
    other.typed("invoice", "4321.00", 5, party="Rahsia Sdn Bhd")
    mine = books.client().get(FORECAST).json()
    assert mine["items"] == [] and mine["openingBalance"] == "0.00" and "Rahsia" not in str(mine)
    assert TestClient(main.app).get(FORECAST).status_code in (401, 403)
    owner = books.one("""INSERT INTO users(name,email,role,status) VALUES ('Root',%s,'super_admin','active')
        RETURNING *""", f"{uuid4().hex}@example.test")
    refused = client_for(world, owner).get(FORECAST)
    assert refused.status_code == 403 and "SUPER_ADMIN_NOT_ALLOWED" in refused.text


def test_ai_wording_is_asked_for_after_the_snapshot_is_closed(books, monkeypatch):
    books.typed("bill", "750.50", 8)
    seen = []

    def open_transactions():
        with books.connect() as db:
            return {row["pid"] for row in db.execute("""SELECT pid FROM pg_stat_activity WHERE datname=current_database()
                AND state LIKE 'idle in transaction%%' AND pid<>pg_backend_pid()""").fetchall()}
    before = open_transactions()  # the demo seeder holds its lock in one for the whole module

    def model(system, user):
        seen.append(open_transactions())
        return {"paragraphs": [{"template": t, "factIds": []} for t in ("From {{f1}}.", "Now {{f3}}.", "Due {{f5}}.")]}, {}
    monkeypatch.setattr(commentary, "ai_enabled", lambda: True)
    monkeypatch.setattr(commentary, "call_model", model)
    commentary.clear_cache()
    body = books.client().get(FORECAST, params={"wording": "ai"}).json()["explanation"]
    commentary.clear_cache()
    assert body["fallback"] is False and "RM 750.50" in str(body["paragraphs"])
    assert seen == [before]  # one model call, and the route left no transaction open


# ------------------------------------------------------------------------------------------------ snapshot and speed

def test_a_change_made_while_it_reads_is_not_half_seen(books, monkeypatch):
    books.typed("invoice", "100.00", 5)
    before = books.report()
    load, seen = rows.load_items, []

    def load_then_change(db, tenant, today):
        books.typed("invoice", "900.00", 5)  # another connection commits before the items are read
        found = load(db, tenant, today)
        seen.append(db.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"])
        seen.append(db.execute("SHOW transaction_isolation").fetchone()["transaction_isolation"])
        return found
    monkeypatch.setattr(rows, "load_items", load_then_change)
    during = books.client().get(FORECAST).json()
    monkeypatch.undo()
    assert seen == ["on", "repeatable read"]
    assert during["lines"]["committed"]["totals"]["moneyIn"] == "100.00" == str(before["lines"]["committed"]["totals"]["moneyIn"])
    assert books.report()["lines"]["committed"]["totals"]["moneyIn"] == D("1000.00")


class Counting:
    def __init__(self, db):
        self.db, self.statements = db, 0

    def execute(self, *args, **kwargs):
        self.statements += 1
        return self.db.execute(*args, **kwargs)


def _fill(books, open_each, settled_each):
    """``open_each`` open items and ``settled_each`` settled ones of each of four kinds, 50 parties a side."""
    tenant, admin = books.tenant, books.admin["id"]
    with books.connect() as db:
        for kind, cash in (("invoice", "payment"), ("bill", "purchase-payment")):
            db.execute("""INSERT INTO erp_document_headers(tenant_id,document_type,document_number,status,contact_name,
                    document_date,due_date,total_amount,reference_no)
                SELECT %s,%s,'T-'||n,'ready','Party '||n%%50,%s::date-60-n%%200,%s::date-30+n%%130,100+n%%900,'R-'||n
                FROM generate_series(1,%s) n""", (tenant, kind, books.today, books.today, open_each + settled_each))
            source = db.execute("""INSERT INTO erp_document_headers(tenant_id,document_type,document_number,status,
                    contact_name,document_date,total_amount) VALUES (%s,%s,'PAY','ready','Party',%s,1) RETURNING id""",
                                (tenant, cash, books.day(-1))).fetchone()["id"]
            db.execute("""INSERT INTO erp_document_allocations(tenant_id,source_document_id,target_document_id,amount,created_at)
                SELECT tenant_id,%s,id,total_amount,(due_date+substr(document_number,3)::int%%20)::timestamptz
                FROM erp_document_headers WHERE tenant_id=%s AND document_type=%s AND document_number<>'PAY'
                    AND substr(document_number,3)::int>%s""", (source, tenant, kind, open_each))
            category = "accounts_receivable" if kind == "invoice" else "accounts_payable"
            db.execute("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,mime_type,
                    file_size_bytes,file_hash_sha256,status)
                SELECT %s,%s,n::text,%s,%s,'synthetic/none.pdf','application/pdf',100,md5(%s||n)||md5(n::text),'completed'
                FROM generate_series(1,%s) n""", (tenant, admin, kind, category, f"{tenant}{kind}", open_each + settled_each))
            db.execute("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,content_revision)
                SELECT id,tenant_id,%s,'submitted',1 FROM documents WHERE tenant_id=%s AND kind=%s""", (admin, tenant, kind))
            db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,
                    approved_content_revision) SELECT s.id,d.id,d.tenant_id,%s,'approved',1 FROM documents d
                JOIN review_submissions s ON s.document_id=d.id WHERE d.tenant_id=%s AND d.kind=%s""", (admin, tenant, kind))
            db.execute("""INSERT INTO standardised_records(document_id,tenant_id,category,supplier_name,buyer_name,
                    invoice_number,invoice_date,due_date,total_amount,snapshot)
                SELECT id,tenant_id,category,'Party '||original_filename::int%%50,'Party '||original_filename::int%%50,
                    'S-'||original_filename,%s::date-90,%s::date-30+original_filename::int%%130,50,'{}'
                FROM documents WHERE tenant_id=%s AND kind=%s""", (books.today, books.today, tenant, kind))
            if settled_each:
                money = db.execute("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,
                        currency,source_type,created_by) VALUES (%s,%s,%s,%s,%s,'MYR','manual_record',%s) RETURNING id""",
                                   (tenant, kind, books.day(-1), "money_in" if kind == "invoice" else "money_out",
                                    50 * settled_each, admin)).fetchone()["id"]
                db.execute("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,created_by)
                    SELECT r.tenant_id,%s,r.id,50,%s FROM standardised_records r WHERE r.tenant_id=%s AND r.category=%s
                        AND substr(r.invoice_number,3)::int>%s""", (money, admin, tenant, category, open_each))
        db.commit()
        db.execute("ANALYZE")


def _counted(books):
    def work(db):
        counting = Counting(db)
        return engine.build_forecast(counting, books.admin, D("100000.00")), counting.statements
    return books.read(work)


def test_two_thousand_open_items_take_under_two_seconds_with_a_fixed_number_of_reads(world):
    small, large = Books(world), Books(world)
    _fill(small, 5, 2)
    _fill(large, 500, 1000)
    client = large.client()
    client.get(FORECAST)
    times = []
    for _ in range(5):
        start = time.perf_counter()
        response = client.get(FORECAST, params={"minimumCash": "100000"})
        times.append(time.perf_counter() - start)
    body = response.json()
    assert body["basis"]["openInvoices"] + body["basis"]["openBills"] == 2000
    assert body["basis"]["settledInvoices"] == body["basis"]["settledBills"] == 2000
    (report, many), (_, few) = _counted(large), _counted(small)
    print(f"\n2,000 open items, 4,000 settled: {[round(t, 3) for t in times]} s through the route; {many} statements")
    assert many == few, "a query per item"
    assert len(report["items"]) >= 2000 and max(times) < 2
    same_as_todays_projection(large.connect, large.admin)
