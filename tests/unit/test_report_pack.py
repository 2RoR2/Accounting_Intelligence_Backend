"""Report pack logic that needs no database: period rules, checks, export sheets and the PDF."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from fastapi import HTTPException
from pypdf import PdfReader

import main  # noqa: F401  (registers the routes before the report modules import their helpers)
from services.routes.reporting import report_pack

D = Decimal


@pytest.mark.parametrize("start,end,previous", [
    ((2026, 11, 1), (2026, 11, 30), ((2026, 10, 1), (2026, 10, 31))),
    ((2026, 3, 1), (2026, 3, 31), ((2026, 2, 1), (2026, 2, 28))),
    ((2026, 1, 1), (2026, 3, 31), ((2025, 10, 1), (2025, 12, 31))),
    ((2026, 11, 1), (2026, 11, 23), ((2026, 10, 9), (2026, 10, 31))),  # part month: the same number of days before
    ((2026, 11, 10), (2026, 11, 10), ((2026, 11, 9), (2026, 11, 9))),
])
def test_previous_period(start, end, previous):
    assert report_pack.previous_period(date(*start), date(*end)) == (date(*previous[0]), date(*previous[1]))


@pytest.mark.parametrize("start,end,last_year", [
    ((2026, 11, 1), (2026, 11, 30), ((2025, 11, 1), (2025, 11, 30))),
    ((2024, 2, 1), (2024, 2, 29), ((2023, 2, 1), (2023, 2, 28))),
    ((2024, 2, 29), (2024, 2, 29), ((2023, 2, 28), (2023, 2, 28))),
    ((2025, 3, 1), (2025, 3, 31), ((2024, 3, 1), (2024, 3, 31))),
])
def test_same_period_last_year(start, end, last_year):
    assert report_pack.same_period_last_year(date(*start), date(*end)) == (date(*last_year[0]), date(*last_year[1]))


def test_check_and_percent():
    passed = report_pack._check("k", "Label", D("10.00"), D("10.00"))
    assert passed == {"key": "k", "label": "Label", "passed": True, "expected": D("10.00"), "actual": D("10.00"),
                      "difference": D("0.00")}
    failed = report_pack._check("k", "Label", D("10.00"), D("9.99"))
    assert not failed["passed"] and failed["difference"] == D("-0.01")
    assert not report_pack._check("k", "Unknown", None, D("1"))["passed"]
    assert report_pack._percent(D("25"), D("200")) == 12.5
    assert report_pack._percent(D("1"), D("0")) is None
    assert report_pack._change(D("150"), D("100")) == {"change": D("50"), "changePercent": 50.0}
    assert report_pack._change(D("50"), D("-100"))["changePercent"] == 150.0
    assert report_pack._change(D("5"), D("0"))["changePercent"] is None


@pytest.mark.parametrize("value", ["2026-1", "2026-13", "26-11", "", None, "2026-11-01"])
def test_month_code_rejects_bad_input(value):
    with pytest.raises(HTTPException) as error:
        report_pack._month_code(value, "toMonth")
    assert error.value.status_code == 422


def _sales_report():
    return {"report": "sales-by-customer", "title": "Sales by customer", "partyLabel": "Customer", "fromDate": date(2026, 11, 1),
            "toDate": date(2026, 11, 30), "previous": {"fromDate": date(2026, 10, 1), "toDate": date(2026, 10, 31)},
            "note": "Amounts exclude recorded tax.",
            "rows": [{"name": "Kuini Office Works", "count": 3, "amount": D("1200.00"), "sharePercent": 80.0,
                      "previousAmount": D("1000.00"), "change": D("200.00"), "changePercent": 20.0},
                     {"name": "Other sales (no customer named)", "count": 1, "amount": D("300.00"), "sharePercent": 20.0,
                      "previousAmount": D("0.00"), "change": D("300.00"), "changePercent": None}],
            "totals": {"count": 4, "amount": D("1500.00"), "previousAmount": D("1000.00"), "change": D("500.00"),
                       "changePercent": 50.0},
            "checks": [report_pack._check("ties", "Total sales equals the profit and loss", D("1500.00"), D("1500.00"))]}


def test_by_contact_sheet_and_pdf():
    report = _sales_report()
    sheet = report_pack._by_contact_sheet(report)
    assert sheet.headers[0] == "Customer" and sheet.headers[4] == "Previous (2026-10-01 to 2026-10-31)"
    assert sheet.rows[-1] == ("Total", 4, D("1500.00"), 100.0, D("1000.00"), D("500.00"), 50.0)
    pdf = report_pack.render_report_pdf("KNT Trading Sdn. Bhd.", sheet, report["checks"])
    assert pdf.startswith(b"%PDF-")
    text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    for expected in ("Sales by customer", "KNT Trading Sdn. Bhd.", "Kuini Office Works", "1500.00", "80.0%",
                     "Pass: Total sales equals the profit and loss", "Recorded tax only"):
        assert expected in text, expected


def test_pdf_paginates_long_reports_and_repeats_the_header():
    rows = [(f"{4000 + i}", f"Account {i}", "expense", D(f"{i}.00"), D("0.00")) for i in range(150)]
    sheet = report_pack.Sheet("Trial balance", "As of 2026-11-30", ("Code", "Account", "Type", "Debit", "Credit"), rows)
    reader = PdfReader(BytesIO(report_pack.render_report_pdf("Co", sheet, [])))
    assert len(reader.pages) >= 3
    assert all("Debit" in page.extract_text() for page in reader.pages[:3])
    assert "Page 1 of" in reader.pages[0].extract_text()


def test_comparative_and_cash_flow_sheet_lines():
    values = {"current": D("10"), "previous": D("8"), "lastYear": D("5")}
    line = {**values, **report_pack._comparison(values)}
    assert (line["changeVsPrevious"], line["changeVsPreviousPercent"]) == (D("2"), 25.0)
    assert (line["changeVsLastYear"], line["changeVsLastYearPercent"]) == (D("5"), 100.0)
    report = {"fromDate": date(2026, 11, 1), "toDate": date(2026, 11, 30), "note": "n",
              "previous": {"fromDate": date(2026, 10, 1), "toDate": date(2026, 10, 31)},
              "lastYear": {"fromDate": date(2025, 11, 1), "toDate": date(2025, 11, 30)},
              "sections": [{"label": "Sales", "accounts": [{"code": "4000", "name": "Sales", **line}], "total": line}],
              "totals": {"income": line, "expenses": line, "netProfit": line}}
    sheet = report_pack._comparative_sheet(report)
    assert len(sheet.headers) == 10 and sheet.rows[-1][2] == "Net profit"
    flow = {"fromDate": date(2026, 11, 1), "toDate": date(2026, 11, 30), "note": "n", "openingBalance": D("100.00"),
            "rows": [{"label": "Receipts from customers", "moneyIn": D("50.00"), "moneyOut": D("0.00"),
                      "net": D("50.00"), "count": 2}],
            "totals": {"moneyIn": D("50.00"), "moneyOut": D("0.00"), "net": D("50.00")}, "closingBalance": D("150.00")}
    rows = report_pack._cash_flow_sheet(flow).rows
    assert rows[0][0] == "Opening cash and bank balance"
    assert rows[-1] == ("Closing cash and bank balance", None, None, D("150.00"), None)


def test_list_sheet_groups_rows_and_adds_subtotals():
    from services.routes.reporting import list_reports
    columns = [list_reports.col("documentNumber", "Number"), list_reports.col("total", "Total", "money")]
    sections = [list_reports._section("Kuini", [{"documentNumber": "SO-1", "total": D("10.00")},
                                                {"documentNumber": "SO-2", "total": D("5.00")}], columns),
                list_reports._section("Belian", [{"documentNumber": "SO-3", "total": D("7.50")}], columns)]
    report = list_reports._report("sales-orders-by-customer", "Sales orders by customer", "sales", "Basis.", columns,
                                  sections, {"fromDate": date(2026, 11, 1), "toDate": date(2026, 11, 30), "contact": "ku"},
                                  party="Customer")
    assert report["totals"] == {"total": D("22.50")} and report["count"] == 3
    sheet = list_reports._list_sheet(report)
    assert sheet.headers == ("Customer", "Number", "Total")
    assert sheet.rows == [("Kuini", "SO-1", D("10.00")), ("Kuini", "SO-2", D("5.00")), ("Kuini", "Total Kuini", D("15.00")),
                          ("Belian", "SO-3", D("7.50")), ("Belian", "Total Belian", D("7.50")), ("", "Total", D("22.50"))]
    assert "contains 'ku'" in sheet.dates and sheet.note == "Basis."
    assert report_pack.render_report_pdf("Co", sheet, []).startswith(b"%PDF-")


def test_contact_filter_takes_wildcards_literally():
    from services.routes.reporting import list_reports
    assert list_reports._like(None) is None
    assert list_reports._like("50%_off") == r"%50\%\_off%"
