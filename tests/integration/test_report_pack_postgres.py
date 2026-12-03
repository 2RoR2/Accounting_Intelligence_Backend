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
from pypdf import PdfReader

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
        report = accountant.get(f"{BASE}/{path}", params=params).json()
        book = load_workbook(BytesIO(workbook.content))
        sheet = book.worksheets[0]
        assert sheet["A1"].value.startswith(report["company"]) and sheet["A2"].value == report["title"]
        assert sheet["A4"].value.startswith("Generated ") and "by pack-accountant" in sheet["A4"].value
        assert book.sheetnames[-1] == "Checks" and sheet.freeze_panes == "A7"
        pdf = accountant.get(f"{BASE}/{path}", params={**params, "format": "pdf"})
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-"), path
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.headers["content-disposition"].endswith('.pdf"')
        text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
        for expected in (report["company"], report["title"], "Unaudited management report", "Page 1 of",
                         "Prepared by", "Reviewed by", "Approved by", "Name: pack-accountant"):
            assert expected in text, (path, expected)
        assert accountant.get(f"{BASE}/{path}", params={**params, "format": "csv"}).status_code == 200


# ---------------------------------------------------------------- list reports

LISTS = "/api/reports/lists"


def test_list_reports_tie_to_the_ageing_and_the_documents(knt):
    from services.routes.reporting import list_reports
    tenant, start, end = knt["tenant"], date(2026, 9, 1), date(2026, 11, 23)
    with knt["connect"]() as db:
        receivables = financial._ageing(db, tenant, end, "receivables")
        payables = financial._ageing(db, tenant, end, "payables")
        reports = {key: list_reports.list_report(db, tenant, key, *((end, None) if kind == "ageing" else (start, end, None)))
                   for key, kind in list_reports.LIST_REPORTS.items()}
        typed = {row["document_type"]: (row["n"], row["total"]) for row in db.execute(
            """SELECT document_type,count(*) AS n,sum(total_amount) AS total FROM erp_document_headers
               WHERE tenant_id=%s AND status='ready' AND document_date BETWEEN %s AND %s GROUP BY 1""",
            (tenant, start, end)).fetchall()}
        orders = db.execute("""SELECT count(*) AS n,sum(total_amount) AS total FROM erp_document_headers
            WHERE tenant_id=%s AND document_type='sales-order' AND status NOT IN ('void','draft')
              AND document_date BETWEEN %s AND %s""", (tenant, start, end)).fetchone()
    for report in reports.values():
        _all_pass(report)
        assert report["basis"] and report["count"] == sum(len(s["rows"]) for s in report["sections"])
    # Ageing: summary and detail are the existing ageing, and both tie to the control account.
    for kind, ageing in (("receivables", receivables), ("payables", payables)):
        summary, detail = reports[f"aged-{kind}-summary"], reports[f"aged-{kind}-detail"]
        assert summary["totals"]["total"] == detail["totals"]["total"] == ageing["totals"]["total"] > ZERO
        assert {b: summary["totals"][b] for b in financial.BUCKETS} == {b: ageing["totals"][b] for b in financial.BUCKETS}
        assert detail["count"] == len(ageing["rows"]) and len(summary["sections"][0]["rows"]) == len(detail["sections"])
        assert [c["key"] for c in summary["checks"]] == ["buckets-add-up", "ties-to-control-account"]
    # Typed documents are all counted; KNT's scanned documents are supplier bills.
    invoices = reports["invoice-summary"]
    assert (invoices["count"], invoices["totals"]["total"]) == typed["invoice"]
    assert invoices["totals"]["subtotal"] + invoices["totals"]["tax"] == invoices["totals"]["total"]
    assert ZERO < invoices["totals"]["outstanding"] <= receivables["totals"]["total"]
    bills = reports["bill-summary"]
    assert {row["source"] for row in bills["sections"][0]["rows"]} == {"Typed", "Scanned"}
    assert bills["count"] > typed["bill"][0] and bills["totals"]["total"] > typed["bill"][1]
    assert (reports["sales-credit-note-summary"]["count"], reports["sales-credit-note-summary"]["totals"]["total"]) == typed["credit-note"]
    payments = reports["sales-payment-summary"]
    assert (payments["count"], payments["totals"]["amount"]) == typed["payment"]
    assert payments["totals"]["allocated"] + payments["totals"]["unallocated"] == payments["totals"]["amount"]
    purchases = reports["purchase-payment-summary"]
    assert {row["source"] for row in purchases["sections"][0]["rows"]} == {"Typed payment", "Bank match"}
    by_customer = reports["sales-orders-by-customer"]
    assert (by_customer["count"], by_customer["totals"]["total"]) == (orders["n"], orders["total"])
    assert all(section["label"] for section in by_customer["sections"])
    assert sum((s["totals"]["total"] for s in by_customer["sections"]), ZERO) == by_customer["totals"]["total"]


def test_list_report_routes_filter_scope_and_export(knt):
    accountant, outsider = _client(knt, "pack-accountant"), _client(knt, "outsider")
    period = {"fromDate": "2026-09-01", "toDate": "2026-11-23"}
    kuini = accountant.get(f"{LISTS}/invoice-summary", params={**period, "contact": "kuini"}).json()
    assert kuini["count"] > 0 and {r["contact"] for r in kuini["sections"][0]["rows"]} == {"Kuini Office Works Sdn. Bhd."}
    assert accountant.get(f"{LISTS}/invoice-summary", params={**period, "contact": "%"}).json()["count"] == 0
    for key in ("invoice-summary", "bill-summary", "sales-payment-summary", "sales-orders-by-customer"):
        theirs = outsider.get(f"{LISTS}/{key}", params=period).json()
        assert theirs["count"] == 0 and theirs["totals"]["total" if "amount" not in theirs["totals"] else "amount"] == "0.00"
    assert outsider.get(f"{LISTS}/aged-receivables-summary", params={"asOf": "2026-11-23"}).json()["count"] == 0
    assert accountant.get(f"{LISTS}/no-such-report", params=period).status_code == 404
    assert accountant.get(f"{LISTS}/aged-payables-detail").status_code == 422
    assert accountant.get(f"{LISTS}/bill-summary", params={"fromDate": "2026-11-23", "toDate": "2026-09-01"}).status_code == 422
    for key, params in (("aged-receivables-detail", {"asOf": "2026-11-23"}), ("bill-summary", period),
                        ("delivery-orders-by-customer", period)):
        sheet = load_workbook(BytesIO(accountant.get(f"{LISTS}/{key}", params={**params, "format": "xlsx"}).content)).active
        assert sheet.max_row > 4
        pdf = accountant.get(f"{LISTS}/{key}", params={**params, "format": "pdf"})
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
        assert accountant.get(f"{LISTS}/{key}", params={**params, "format": "csv"}).status_code == 200


def test_month_to_date_compares_with_the_same_days_of_the_month_before(knt):
    """UAT bug: 1-29 Nov was compared with 3-31 Oct, so October's purchases on 1-2 Oct fell outside."""
    tenant, start, end = knt["tenant"], date(2026, 11, 1), date(2026, 11, 23)
    with knt["connect"]() as db:
        comparative = report_pack.comparative_profit_and_loss(db, tenant, start, end)
        sales = report_pack.by_contact(db, tenant, start, end, "sales-by-customer")
        october = financial._profit_and_loss(db, tenant, date(2026, 10, 1), date(2026, 10, 23))
        last_year = financial._profit_and_loss(db, tenant, date(2025, 11, 1), date(2025, 11, 23))
    assert comparative["previous"] == {"fromDate": date(2026, 10, 1), "toDate": date(2026, 10, 23),
                                       "label": "October 2026, same days (1-23 Oct)"}
    assert comparative["periodLabel"] == "November 2026 to date (1-23 Nov)"
    assert comparative["lastYear"]["label"] == "November 2025, same days (1-23 Nov)"
    assert comparative["totals"]["netProfit"]["previous"] == october["netProfit"]
    assert comparative["totals"]["netProfit"]["lastYear"] == last_year["netProfit"]
    assert sales["previous"]["fromDate"] == date(2026, 10, 1) and sales["totals"]["previousAmount"] == october["totalIncome"]
    _all_pass(comparative)
    _all_pass(sales)


def test_older_reports_export_on_the_same_templates(knt):
    accountant = _client(knt, "pack-accountant")
    for path, params, title in (("profit-and-loss", NOVEMBER, "Profit and loss"),
                                ("balance-sheet", {"asOf": "2026-11-23"}, "Balance sheet"),
                                ("ageing", {"type": "receivables", "asOf": "2026-11-23"}, "Receivables ageing"),
                                ("general-ledger", NOVEMBER, "General ledger")):
        workbook = accountant.get(f"/api/reports/financial/{path}", params={**params, "format": "xlsx"})
        assert workbook.status_code == 200, (path, workbook.text)
        sheet = load_workbook(BytesIO(workbook.content)).worksheets[0]
        assert sheet.title == title and sheet["A2"].value == title and sheet["A1"].value.startswith("Ketapang Nibong")
        money = [c for row in sheet.iter_rows(min_row=7) for c in row if isinstance(c.value, (int, float))
                 and c.number_format == "#,##0.00;(#,##0.00)"]
        assert money, path
        pdf = accountant.get(f"/api/reports/financial/{path}", params={**params, "format": "pdf"})
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf", path
        text = PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
        assert title in text and "Page 1 of" in text and "Unaudited management report" in text
    assert accountant.get("/api/reports/financial/profit-and-loss", params={**NOVEMBER, "format": "docx"}).status_code == 422
