"""Report pack on the KNT demo books: every report ties out to the existing reports, stays in its company,
and an empty period or an empty company returns zero rows with passing checks."""
import os
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from psycopg import sql
from psycopg.rows import dict_row

import main
from ai.synthetic.knt_pack import MONTHS
from database.schema_compatibility import apply_migrations
from security.authentication import create_access_token
from services.admin.demo_company import _remote_destination
from services.admin.knt_reset import reset
from services.admin.knt_seed import locked_database
from services.admin.knt_tally import tally
from services.routes.reporting import business_summary, financial, report_pack

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
ZERO = Decimal("0.00")
BASE = "/api/reports/financial"
NOVEMBER = {"fromDate": "2026-11-01", "toDate": "2026-11-23"}


@pytest.fixture(scope="module")
def knt(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("KNT tests require a disposable loopback PostgreSQL database")
    name = "test_report_pack_" + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in (("DATABASE_URL", target), ("APP_ENV", "development"), ("S3_BUCKET", ""), ("DB_POOL_SIZE", "0"),
                       ("AUTH_SECRET", "synthetic-auth-secret-for-report-pack-tests"),
                       ("DOCUMENT_STORAGE_PATH", str(tmp_path_factory.mktemp("objects")))):
        patch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with locked_database() as connect:
            reset(connect, tmp_path_factory.mktemp("pack"), "FixtureDemo!2026")
            with connect() as db:
                tenant = db.execute("SELECT id FROM tenants WHERE tenant_code='KNT'").fetchone()["id"]
                other = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
                    VALUES ('Empty Report Co.','EMPTY-1','empty@example.test') RETURNING id""").fetchone()["id"]
                users = {label: db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
                        VALUES (%s,%s,%s,%s,'active') RETURNING *""",
                                           (company, label, f"{label}@example.test", role)).fetchone()
                         for company, role, label in ((tenant, "accountant", "pack-accountant"),
                                                      (other, "local_admin", "outsider"))}
                books = tally(db)
            for module in (main, financial, report_pack):
                patch.setattr(module, "connect", connect)
            yield {"connect": connect, "tenant": tenant, "other": other, "users": users, "tally": books}
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def _all_pass(report):
    failed = [c for c in report["checks"] if not c["passed"]]
    assert not failed, failed


def _client(knt, label):
    with knt["connect"]() as db:
        session_id, _, _ = main.issue_session(db, knt["users"][label])
    token = create_access_token(str(knt["users"][label]["id"]), session_id)
    return TestClient(main.app, cookies={main.ACCESS: token}, headers={"X-Requested-With": "AccountingIntelligence"})


@pytest.mark.parametrize("month", list(MONTHS))
def test_each_report_ties_out_for_each_knt_month(knt, month):
    cutoff, tenant = MONTHS[month], knt["tenant"]
    start = cutoff.replace(day=1)
    expected = next(row for row in knt["tally"] if row[0] == cutoff)
    with knt["connect"]() as db:
        pnl = financial._profit_and_loss(db, tenant, start, cutoff)
        whole_month = financial._profit_and_loss(db, tenant, start, report_pack._month_end(start))
        tb = report_pack.trial_balance(db, tenant, cutoff)
        sales = report_pack.by_contact(db, tenant, start, cutoff, "sales-by-customer")
        purchases = report_pack.by_contact(db, tenant, start, cutoff, "purchases-by-supplier")
        grid = report_pack.expenses_by_month(db, tenant, start)
        comparative = report_pack.comparative_profit_and_loss(db, tenant, start, cutoff)
        cash = report_pack.cash_flow(db, tenant, start, cutoff)
        summary = business_summary.build_summary(db, tenant, start=start, end=cutoff)
        bank = report_pack.bank_reconciliation(db, tenant, cutoff)
    for report in (tb, sales, purchases, grid, comparative, cash, bank):
        _all_pass(report)
    # Trial balance: debits equal credits and each account shows its net on one side only.
    assert tb["totals"]["debit"] == tb["totals"]["credit"] > ZERO
    assert all((r["debit"] == ZERO) != (r["credit"] == ZERO) for r in tb["rows"])
    assert next(r for r in tb["rows"] if r["code"] == "1010")["debit"] == expected[5]
    # Sales and purchases by party: totals are the profit and loss; shares add up to about 100%.
    assert sales["totals"]["amount"] == pnl["totalIncome"] > ZERO
    assert purchases["totals"]["amount"] == pnl["totalExpenses"] > ZERO
    assert abs(sum(r["sharePercent"] or 0 for r in sales["rows"]) - 100) < 1
    assert [r["name"] for r in sales["rows"] if r["named"] and r["amount"]][:5] == [
        r["name"] for r in summary["topCustomers"]]
    assert sales["totals"]["change"] == sales["totals"]["amount"] - sales["totals"]["previousAmount"]
    # 12-month grid ending this month: the last column is the whole month's profit and loss expenses.
    assert grid["months"][-1] == month and len(grid["months"]) == 12
    assert grid["totals"]["months"][-1] == whole_month["totalExpenses"]
    assert all(sum(row["months"], ZERO) == row["total"] for row in grid["rows"])
    # Comparative: this period column is the profit and loss and the tally; change is current minus previous.
    net = comparative["totals"]["netProfit"]
    assert net["current"] == pnl["netProfit"] == expected[2]
    assert net["changeVsPrevious"] == net["current"] - net["previous"]
    # Cash flow: money in and out equal the business summary's; closing cash ties to the balance sheet.
    assert cash["totals"]["moneyIn"] == summary["month"]["cashIn"]
    assert cash["totals"]["moneyOut"] == summary["month"]["cashOut"]
    assert cash["closingBalance"] == summary["month"]["position"]["bank"]["total"]
    assert next(r for r in cash["rows"] if r["key"] == "receipts")["net"] > ZERO
    assert next(r for r in cash["rows"] if r["key"] == "payments")["net"] < ZERO
    # Bank reconciliation: statement and books agree once the listed unmatched items are added.
    s = bank["summary"]
    assert s["statementBalance"] is not None and s["difference"] == ZERO
    assert s["adjustedBookBalance"] == s["bookBalance"] + sum((r["amount"] for r in bank["statementOnly"]), ZERO)
    assert s["bookBalance"] == expected[5]


def test_empty_period_and_empty_company(knt):
    quiet = (date(2025, 1, 1), date(2025, 1, 31))
    with knt["connect"]() as db:
        for tenant in (knt["tenant"], knt["other"]):
            reports = (report_pack.by_contact(db, tenant, *quiet, "sales-by-customer"),
                       report_pack.by_contact(db, tenant, *quiet, "purchases-by-supplier"),
                       report_pack.comparative_profit_and_loss(db, tenant, *quiet),
                       report_pack.cash_flow(db, tenant, *quiet))
            for report in reports:
                _all_pass(report)
            assert reports[0]["rows"] == [] and reports[1]["rows"] == []
            assert reports[2]["sections"] == [] and reports[3]["totals"]["net"] == ZERO
        empty_grid = report_pack.expenses_by_month(db, knt["other"], date(2026, 11, 1))
        empty_tb = report_pack.trial_balance(db, knt["other"], date(2026, 11, 23))
        assert report_pack.bank_accounts(db, knt["other"]) == []
    assert empty_grid["rows"] == [] and empty_grid["totals"]["total"] == ZERO
    assert empty_tb["rows"] == [] and empty_tb["totals"]["debit"] == ZERO
    _all_pass(empty_grid)
    _all_pass(empty_tb)


def test_routes_are_tenant_scoped_and_validate_input(knt):
    accountant, outsider = _client(knt, "pack-accountant"), _client(knt, "outsider")
    own = accountant.get(f"{BASE}/sales-by-customer", params=NOVEMBER)
    assert own.status_code == 200 and own.json()["passed"] and own.json()["rows"]
    theirs = outsider.get(f"{BASE}/sales-by-customer", params=NOVEMBER).json()
    assert theirs["rows"] == [] and theirs["company"] == "Empty Report Co." and theirs["passed"]
    assert outsider.get(f"{BASE}/trial-balance", params={"asOf": "2026-11-23"}).json()["rows"] == []
    assert outsider.get(f"{BASE}/bank-accounts").json() == {"accounts": []}
    accounts = accountant.get(f"{BASE}/bank-accounts").json()["accounts"]
    assert accounts and accounts[0]["accountCode"] == "1010"
    ref = accounts[0]["bankAccountRef"]
    # The other company cannot reconcile KNT's bank account, even naming it.
    for params in ({"asOf": "2026-11-23"}, {"asOf": "2026-11-23", "bankAccountRef": ref}):
        assert outsider.get(f"{BASE}/bank-reconciliation", params=params).status_code == 404
    rec = accountant.get(f"{BASE}/bank-reconciliation", params={"asOf": "2026-11-23", "bankAccountRef": ref}).json()
    assert rec["passed"] and rec["summary"]["difference"] == "0.00"
    # An entered statement balance replaces the periods' figure, and a wrong one fails the check.
    wrong = accountant.get(f"{BASE}/bank-reconciliation", params={
        "asOf": "2026-11-23", "bankAccountRef": ref, "statementBalance": "1.00"}).json()
    assert wrong["statementSource"] == {"source": "entered"} and not wrong["passed"]
    for path, params in (("expenses-by-month", {"toMonth": "2026-13"}),
                         ("cash-flow", {"fromDate": "2026-11-30", "toDate": "2026-11-01"}),
                         ("trial-balance", {"asOf": "yesterday"}), ("sales-by-customer", {**NOVEMBER, "format": "docx"}),
                         ("bank-reconciliation", {"asOf": "2026-11-23", "statementBalance": "lots"})):
        assert accountant.get(f"{BASE}/{path}", params=params).status_code == 422, path
    assert TestClient(main.app).get(f"{BASE}/trial-balance", params={"asOf": "2026-11-23"}).status_code in {401, 403}


def test_every_report_exports_excel_pdf_and_csv(knt):
    accountant = _client(knt, "pack-accountant")
    ref = accountant.get(f"{BASE}/bank-accounts").json()["accounts"][0]["bankAccountRef"]
    for path, params in (("trial-balance", {"asOf": "2026-11-23"}), ("sales-by-customer", NOVEMBER),
                         ("purchases-by-supplier", NOVEMBER), ("expenses-by-month", {"toMonth": "2026-11"}),
                         ("comparative-profit-and-loss", NOVEMBER), ("cash-flow", NOVEMBER),
                         ("bank-reconciliation", {"asOf": "2026-11-23", "bankAccountRef": ref})):
        workbook = accountant.get(f"{BASE}/{path}", params={**params, "format": "xlsx"})
        assert workbook.status_code == 200, (path, workbook.text)
        title = load_workbook(BytesIO(workbook.content)).active["A1"].value
        assert " | " in title and title.split(" | ")[0] == accountant.get(f"{BASE}/{path}", params=params).json()["company"]
        pdf = accountant.get(f"{BASE}/{path}", params={**params, "format": "pdf"})
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-"), path
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.headers["content-disposition"].endswith('.pdf"')
        assert accountant.get(f"{BASE}/{path}", params={**params, "format": "csv"}).status_code == 200
