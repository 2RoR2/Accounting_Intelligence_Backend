"""Report pack logic that needs no database: period rules, checks, export sheets and the PDF."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from fastapi import HTTPException
from pypdf import PdfReader

import main  # noqa: F401  (registers the routes before the report modules import their helpers)
from services.routes.reporting import exports, report_pack

D = Decimal
META = exports.ExportMeta(company={"name": "KNT Trading Sdn. Bhd.", "registrationNumber": "202601012345",
                                   "address": "Lot 1, Jalan Contoh\n93350 Kuching"},
                          generated_by="Aina Accountant",
                          generated_at=exports.datetime(2026, 11, 29, 14, 5, tzinfo=exports.MALAYSIA))


@pytest.mark.parametrize("start,end,previous", [
    ((2026, 11, 1), (2026, 11, 30), ((2026, 10, 1), (2026, 10, 31))),
    ((2026, 3, 1), (2026, 3, 31), ((2026, 2, 1), (2026, 2, 28))),
    ((2026, 1, 1), (2026, 3, 31), ((2025, 10, 1), (2025, 12, 31))),
    # A month to date compares with the same days of the month before.
    ((2026, 11, 1), (2026, 11, 29), ((2026, 10, 1), (2026, 10, 29))),
    ((2026, 11, 1), (2026, 11, 23), ((2026, 10, 1), (2026, 10, 23))),
    ((2026, 3, 1), (2026, 3, 30), ((2026, 2, 1), (2026, 2, 28))),  # held to February's last day
    ((2024, 3, 1), (2024, 3, 30), ((2024, 2, 1), (2024, 2, 29))),  # leap year
    ((2026, 5, 1), (2026, 5, 31), ((2026, 4, 1), (2026, 4, 30))),  # whole month, 31st to 30th
    ((2026, 1, 1), (2026, 1, 15), ((2025, 12, 1), (2025, 12, 15))),  # across the year end
    # Any other range moves back by its own length.
    ((2026, 11, 10), (2026, 11, 10), ((2026, 11, 9), (2026, 11, 9))),
    ((2026, 11, 5), (2026, 11, 20), ((2026, 10, 20), (2026, 11, 4))),
])
def test_previous_period(start, end, previous):
    assert report_pack.previous_period(date(*start), date(*end)) == (date(*previous[0]), date(*previous[1]))


@pytest.mark.parametrize("start,end,last_year", [
    ((2026, 11, 1), (2026, 11, 30), ((2025, 11, 1), (2025, 11, 30))),
    ((2024, 2, 1), (2024, 2, 29), ((2023, 2, 1), (2023, 2, 28))),
    ((2024, 2, 29), (2024, 2, 29), ((2023, 2, 28), (2023, 2, 28))),
    ((2025, 3, 1), (2025, 3, 31), ((2024, 3, 1), (2024, 3, 31))),
    ((2026, 11, 1), (2026, 11, 29), ((2025, 11, 1), (2025, 11, 29))),  # month to date: the same days last year
])
def test_same_period_last_year(start, end, last_year):
    assert report_pack.same_period_last_year(date(*start), date(*end)) == (date(*last_year[0]), date(*last_year[1]))


def test_period_labels_say_which_days_are_compared():
    label = report_pack.period_label
    assert label(date(2026, 11, 1), date(2026, 11, 30)) == "November 2026"
    assert label(date(2026, 7, 1), date(2026, 9, 30)) == "July to September 2026"
    assert label(date(2025, 12, 1), date(2026, 1, 31)) == "December 2025 to January 2026"
    assert label(date(2026, 11, 1), date(2026, 11, 29)) == "November 2026 to date (1-29 Nov)"
    assert label(date(2026, 10, 1), date(2026, 10, 29), compared=True) == "October 2026, same days (1-29 Oct)"
    assert label(date(2026, 11, 5), date(2026, 11, 20)) == "5 Nov 2026 to 20 Nov 2026"
    assert label(date(2026, 11, 5), date(2026, 11, 5)) == "5 Nov 2026"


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
            "toDate": date(2026, 11, 30),
            "previous": {"fromDate": date(2026, 10, 1), "toDate": date(2026, 10, 31), "label": "October 2026"},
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
    assert sheet.headers[0] == "Customer" and sheet.headers[4] == "Previous: October 2026"
    assert sheet.rows[-1] == ("Total", 4, D("1500.00"), 100.0, D("1000.00"), D("500.00"), 50.0)
    pdf = exports.pdf_report(META, sheet, report["checks"], title="Sales by customer", period="November 2026")
    assert pdf.startswith(b"%PDF-")
    text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    for expected in ("Sales by customer", "KNT Trading Sdn. Bhd.", "Registration no. 202601012345", "November 2026",
                     "Currency: MYR", "Unaudited management report", "Kuini Office Works", "1,500.00", "80.0%",
                     "Pass: Total sales equals the profit and loss", "Prepared by", "Reviewed by", "Approved by",
                     "Name: Aina Accountant", "Page 1 of 1", "Generated 29 Nov 2026 14:05 by Aina Accountant"):
        assert expected in text, expected


def test_pdf_paginates_long_reports_and_repeats_the_header():
    rows = [(f"{4000 + i}", f"Account {i}", "expense", D(f"{i}.00"), D("0.00")) for i in range(150)]
    sheet = report_pack.Sheet("Trial balance", "As of 2026-11-30", ("Code", "Account", "Type", "Debit", "Credit"), rows)
    reader = PdfReader(BytesIO(exports.pdf_report(META, sheet)))
    pages = len(reader.pages)
    assert pages >= 3
    assert all("Debit" in page.extract_text() for page in reader.pages[:3])
    assert f"Page 1 of {pages}" in reader.pages[0].extract_text()
    assert f"Page {pages} of {pages}" in reader.pages[-1].extract_text() and "Approved by" in reader.pages[-1].extract_text()


def test_comparative_and_cash_flow_sheet_lines():
    values = {"current": D("10"), "previous": D("8"), "lastYear": D("5")}
    line = {**values, **report_pack._comparison(values)}
    assert (line["changeVsPrevious"], line["changeVsPreviousPercent"]) == (D("2"), 25.0)
    assert (line["changeVsLastYear"], line["changeVsLastYearPercent"]) == (D("5"), 100.0)
    report = {"fromDate": date(2026, 11, 1), "toDate": date(2026, 11, 30), "note": "n",
              "periodLabel": "November 2026", "previous": {"label": "October 2026"},
              "lastYear": {"label": "November 2025"},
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
    assert exports.pdf_report(META, sheet).startswith(b"%PDF-")


def test_contact_filter_takes_wildcards_literally():
    from services.routes.reporting import list_reports
    assert list_reports._like(None) is None
    assert list_reports._like("50%_off") == r"%50\%\_off%"


def _pnl_sheet():
    rows = [("Trading income", "4000", "Sales - Goods sold to trade customers", D("12500.00"), 62.5),
            ("Trading income", "", "Total Trading income", D("12500.00"), 62.5),
            ("Expenses", "6110", "Electricity", D("-180.40"), None),
            ("", "", "Net profit", D("12319.60"), None)]
    return report_pack.Sheet("Profit and loss", "2026-11-01 to 2026-11-29", ("Section", "Code", "Account", "Amount",
                                                                           "Share %"), rows, "Amounts exclude recorded tax.")


def test_excel_export_is_a_working_paper():
    from openpyxl import load_workbook

    checks = [report_pack._check("ties", "Net profit equals the profit and loss", D("12319.60"), D("12319.60"))]
    content = exports.xlsx_report(META, _pnl_sheet(), checks, title="Profit and loss", period="November 2026 to date (1-29 Nov)")
    book = load_workbook(BytesIO(content))
    assert book.sheetnames == ["Profit and loss", "Checks"]
    ws = book["Profit and loss"]
    # Title block: company, report, period and currency, who generated it, the note.
    assert ws["A1"].value == "KNT Trading Sdn. Bhd. (202601012345)" and ws["A1"].font.bold
    assert ws["A2"].value == "Profit and loss"
    assert ws["A3"].value == "November 2026 to date (1-29 Nov) | Currency: MYR"
    assert ws["A4"].value == "Generated 29 Nov 2026 14:05 by Aina Accountant | Unaudited management report"
    assert ws["A5"].value == "Amounts exclude recorded tax."
    # Header row: bold, filled, frozen beneath; repeated on every printed page. No repeated Section column.
    assert [c.value for c in ws[6]] == ["Code", "Account", "Amount", "Share %"]
    assert all(c.font.bold and c.fill.fgColor.rgb.endswith("DCE6F1") for c in ws[6])
    assert ws.freeze_panes == "A7" and ws.print_title_rows == "$6:$6"
    # Management layout: a bold heading per section, its accounts indented, then the section total.
    assert [tuple(c.value for c in ws[r]) for r in range(7, 13)] == [
        ("Trading income", None, None, None),
        ("4000", "Sales - Goods sold to trade customers", 12500, 0.625),
        (None, "Total Trading income", 12500, 0.625),
        ("Expenses", None, None, None),
        ("6110", "Electricity", -180.4, None),
        (None, "Net profit", 12319.6, None)]
    assert ws["A7"].font.bold and ws["A10"].font.bold and ws["B8"].alignment.indent == 1
    values = [c.value for row in ws.iter_rows(min_row=7) for c in row]
    assert values.count("Trading income") == 1 and values.count("Expenses") == 1
    # Codes stay text; amounts are numbers in the accountant's format; percentages are real percentages.
    assert ws["A8"].value == "4000" and ws["A8"].data_type == "s"
    assert ws["C8"].number_format == "#,##0.00;(#,##0.00)" and ws["C11"].number_format == "#,##0.00;(#,##0.00)"
    assert ws["D8"].number_format == "0.0%"
    # Totals: bold with a top rule; the net profit also has a double bottom rule.
    assert ws["B9"].font.bold and ws["C9"].border.top.style == "thin" and (ws["C9"].border.bottom is None or ws["C9"].border.bottom.style is None)
    assert ws["C12"].font.bold and ws["C12"].border.top.style == "thin" and ws["C12"].border.bottom.style == "double"
    assert not ws["C8"].font.bold
    # Column widths fit the longest account name and the amounts (no "Sales - Goo"); headings do not widen the codes.
    assert ws.column_dimensions["B"].width >= len("Sales - Goods sold to trade customers")
    assert ws.column_dimensions["C"].width >= len("12,500.00") and ws.column_dimensions["A"].width < 12
    # Print setup: A4, fit to one page wide. Footer: two short lines on the left, the page on the right, no centre.
    assert str(ws.page_setup.paperSize) == ws.PAPERSIZE_A4 and ws.page_setup.fitToWidth == 1
    assert ws.sheet_properties.pageSetUpPr.fitToPage
    assert ws.oddFooter.left.text == ("KNT Trading Sdn. Bhd. | Profit and loss | November 2026 to date (1-29 Nov)\n"
                                      "Generated 29 Nov 2026 14:05 by Aina Accountant | Unaudited management report")
    assert ws.oddFooter.right.text == "Page &P of &N" and not ws.oddFooter.center.text
    # Checks sheet.
    rows = [tuple(c.value for c in row) for row in book["Checks"].iter_rows(min_row=3, max_row=4)]
    assert rows == [("Check", "Result", "Expected", "Shown", "Difference"),
                    ("Net profit equals the profit and loss", "Pass", 12319.6, 12319.6, 0)]
    # No "number stored as text" warnings for the codes.
    import zipfile
    xml = zipfile.ZipFile(BytesIO(content)).read("xl/worksheets/sheet1.xml").decode()
    assert '<ignoredErrors><ignoredError sqref="A1:D12" numberStoredAsText="1"/></ignoredErrors>' in xml
    assert xml.index("<ignoredErrors>") > xml.index("<pageSetup")


def test_pack_layout_keeps_its_rows_and_gets_the_same_formatting():
    from openpyxl import load_workbook

    book = load_workbook(BytesIO(exports.xlsx_pack("KNT", [_pnl_sheet()], META)))
    ws = book["Profit and loss"]
    assert ws["A1"].value == "KNT | Profit and loss | 2026-11-01 to 2026-11-29"
    assert ws["A2"].value == "Amounts exclude recorded tax." and ws["A3"].value == "Section"
    assert ws["D4"].value == 12500 and ws["D4"].number_format == "#,##0.00;(#,##0.00)" and ws.freeze_panes == "A4"


def test_wide_reports_print_landscape():
    from pypdf import PdfReader as Reader

    headers = ("Account", *[f"M{i}" for i in range(12)], "Total")
    sheet = report_pack.Sheet("Expenses by month", "Dec 2025 to Nov 2026", headers,
                              [("6110 Electricity", *[D("180.40")] * 12, D("2164.80")), ("Total", *[D("180.40")] * 12, D("2164.80"))])
    page = Reader(BytesIO(exports.pdf_report(META, sheet))).pages[0]
    assert float(page.mediabox.width) > float(page.mediabox.height)
    assert exports.money_text(D("-1234.5")) == "(1,234.50)" and exports.money_text(D("0")) == "0.00"


def test_footer_doubles_ampersands_and_keeps_lines_short():
    from openpyxl import load_workbook

    meta = exports.ExportMeta(company={"name": "Tan & Sons Hardware Trading Company Sendirian Berhad (Kuching Branch)"},
                              generated_by="Aina", generated_at=META.generated_at)
    ws = load_workbook(BytesIO(exports.xlsx_report(meta, _pnl_sheet(), title="Profit and loss"))).active
    first = ws.oddFooter.left.text.split("\n")[0]
    assert first.startswith("Tan && Sons Hardware Trading Company S...") and len(first) < 110


def test_pdf_prints_each_section_heading_once():
    text = PdfReader(BytesIO(exports.pdf_report(META, _pnl_sheet(), title="Profit and loss"))).pages[0].extract_text()
    lines = [line.strip() for line in text.splitlines()]
    assert lines.count("Trading income") == 1 and lines.count("Expenses") == 1
    assert "Total Trading income" in text and "Net profit" in text and "12,319.60" in text and "(180.40)" in text
    assert "Section" not in lines[0:30]


def test_sheets_without_sections_keep_their_rows():
    sheet = report_pack.Sheet("Trial balance", "As of 2026-11-30", ("Code", "Account", "Debit"), [("4000", "Sales", D("1.00"))])
    layout = exports.management_layout(sheet)
    assert layout.headers == sheet.headers and layout.rows == sheet.rows and layout.roles == [None]
