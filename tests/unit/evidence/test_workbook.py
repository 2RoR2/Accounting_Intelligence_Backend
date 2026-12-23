"""EVD-01: the Excel working paper, opened from its bytes, with its live formulas worked out by a second reader."""
from __future__ import annotations

import re
import zipfile
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from evidence_reading import Evaluator
from evidence_sample import (
    BILL,
    FORMULA_TEXT,
    changed,
    no_statement_balance,
    picture,
    snapshot,
)
from openpyxl import load_workbook

from services.evidence.pack import PackError
from services.evidence.workbook import render_workbook

HASH = "1" * 64


def _pages():
    return [{"documentId": BILL, "page": 1, "status": "drawn", "image": picture(100, 140, kind="JPEG")},
            {"documentId": BILL, "page": 2, "status": "unavailable", "image": None}]


def _book(snap=None, pages=None):
    return load_workbook(BytesIO(render_workbook(snap or snapshot(), _pages() if pages is None else pages, HASH)))


def _table(sheet):
    rows = list(sheet.iter_rows(values_only=True))
    return [dict(zip(rows[0], row)) for row in rows[1:]]


def _summary(book):
    sheet, reader = book["Summary"], Evaluator(book)
    return {sheet.cell(r, 5).value: (sheet.cell(r, 2).value, reader.cell("Summary", 2, r), sheet.cell(r, 3).value,
                                     reader.cell("Summary", 4, r))
            for r in range(6, sheet.max_row + 1) if sheet.cell(r, 5).value}


def test_the_sheets():
    assert _book().sheetnames == ["Summary", "Exceptions", "Statement lines", "Book entries", "Checks", "Sources",
                                  "Source pages", "Basis", "Re-perform"]


def test_every_tie_out_is_a_live_formula_that_gives_the_reports_figure():
    found = _summary(_book())
    figures = snapshot()["report"]["summary"]
    assert set(found) == set(figures)
    for key, (formula, value, report, agrees) in found.items():
        assert str(formula).startswith("="), key
        assert value == Decimal(str(report)) == Decimal(figures[key]), key
        assert agrees is True, key


def test_changing_a_line_changes_the_tie_out():
    book = _book()
    book["Statement lines"]["E3"] = -65.21
    found = _summary(book)
    assert found["statementOnlyTotal"][1] == Decimal("284.79") and found["statementOnlyTotal"][3] is False
    assert found["difference"][1] == Decimal("0.01")


@pytest.mark.parametrize("source,starts,ends,opening,closing", [
    # A period that closes before the cut-off: the lines after it are added. 1,684.70 less the last line's 350.00.
    ("period-closing", date(2026, 11, 1), date(2026, 11, 29), "0.00", "1334.70"),
    # A period still open on the cut-off: its opening balance and its lines, the 20 November line included.
    ("period-opening", date(2026, 11, 20), date(2026, 12, 31), "1414.70", "0.00")])
def test_the_statement_balance_formula_follows_the_period(source, starts, ends, opening, closing):
    snap = snapshot()
    snap["period"].update(startsOn=starts, endsOn=ends, openingBalance=Decimal(opening), closingBalance=Decimal(closing))
    snap["report"]["statementSource"].update(source=source, startsOn=starts, endsOn=ends)
    formula, value, _, agrees = _summary(_book(snap))["statementBalance"]
    assert "SUMIFS" in formula and value == Decimal("1684.70") and agrees is True


def test_an_unknown_statement_balance_stays_unknown():
    found = _summary(_book(no_statement_balance()))
    for key in ("statementBalance", "adjustedStatementBalance", "difference"):
        assert found[key][0] == "Not known" and found[key][2] is None and found[key][3] != "TRUE"
    assert found["bookBalance"][1] == Decimal("999.90")


def test_the_saved_results_show_in_a_viewer_that_does_not_recalculate():
    data = render_workbook(snapshot(), _pages(), HASH)
    shown = load_workbook(BytesIO(data), data_only=True)["Summary"]
    values = {shown.cell(r, 5).value: (shown.cell(r, 2).value, shown.cell(r, 4).value) for r in range(6, 16)}
    assert values["difference"] == (0, True) and values["bookBalance"] == (999.9, True)
    assert values["statementLines"] == (6, True)


def test_every_line_and_entry_is_listed_with_why_it_cleared():
    book = _book()
    lines, entries = _table(book["Statement lines"]), _table(book["Book entries"])
    assert [r["In books"] for r in lines] == ["Yes", "No", "Yes", "Yes", "Yes", "No"]
    assert [r["Amount"] for r in lines] == [-120.1, -65.2, 300, 300, -80, 350]
    assert "20000000-0000-4000-8000-000000000003" in lines[2]["How it cleared"]
    assert "20000000-0000-4000-8000-000000000004" in lines[3]["How it cleared"]
    assert [r["On statement"] for r in entries] == ["Excluded", "Yes", "Yes", "Yes", "Yes", "Excluded", "Excluded", "No"]
    assert entries[2]["Why"] == "Same date and amount: statement row 3"


def test_the_exceptions_sheet_lists_each_one_highlighted():
    sheet = _book()["Exceptions"]
    rows = _table(sheet)
    assert [(r["Side"], r["Amount"]) for r in rows] == [("On statement, not in books", -65.2),
                                                       ("On statement, not in books", 350),
                                                       ("In books, not on statement", -400)]
    book = _book()
    assert sheet["A2"].fill.fgColor.rgb == "00FFF2CC"
    assert book["Statement lines"]["A3"].fill.fgColor.rgb == "00FFF2CC"  # not in the books
    assert book["Statement lines"]["A2"].fill.fill_type is None  # an ordinary line


def test_imported_text_never_becomes_a_formula():
    book = _book()
    cell = book["Statement lines"]["C3"]
    assert cell.value == FORMULA_TEXT and cell.data_type == "s"
    for sheet in book.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f" or sheet.title == "Summary", (sheet.title, cell.coordinate)
    assert _book(changed(company={"name": "Bell\x07 Trading", "registrationNumber": "#N/A"}))["Summary"]["A2"].value == "Bell Trading"


def test_the_source_of_each_figure_names_the_document_page_and_box():
    rows = _table(_book()["Sources"])
    total = next(r for r in rows if r["Document"] == "BILL-ONE" and r["Figure"] == "Total")
    assert (total["Value used"], total["Page"], total["Box (left, top, right, bottom)"], total["Page size"],
            total["Score"]) == ("520.10", 1, "700, 1200, 900, 1240", "1000 x 1400 pixels", 0.41)
    assert total["Low score"] == "Yes" and total["File SHA-256"] == BILL[-1] * 64
    assert "20000000-0000-4000-8000-000000000008" in total["Journals"]
    assert next(r for r in rows if r["Figure"] == "Supplier")["Low score"] == "No"


def test_a_figure_with_no_document_box_or_access_says_which():
    rows = _table(_book()["Sources"])
    bare = next(r for r in rows if r["Document"] == "BARE")
    assert bare["Page"] is None and bare["Note"] == "No box was stored for this figure" and bare["Low score"] == "No score"
    hidden = next(r for r in rows if r["Document"] == "HIDDEN")
    assert hidden["Value used"] is None and "may not open" in hidden["Note"]
    manual = {r["Journals"]: r["Note"] for r in rows if r["Document"] is None}
    assert "entered by hand" in manual["20000000-0000-4000-8000-000000000001"]
    typed = next(r for r in rows if r["Document"] == "OR-0004")
    assert "typed in the app" in typed["Note"]


def test_drawn_pages_are_pictures_and_the_others_are_explained():
    data = render_workbook(snapshot(), _pages(), HASH)
    with zipfile.ZipFile(BytesIO(data)) as archive:
        media = [n for n in archive.namelist() if n.startswith("xl/media/")]
        assert len(media) == 1 and archive.read(media[0]) == _pages()[0]["image"]
    sheet = _book()["Source pages"]
    assert len(sheet._images) == 1
    text = " ".join(str(c) for row in sheet.iter_rows(values_only=True) for c in row if c)
    assert "BILL-ONE, page 1" in text and "BILL-ONE, page 2: not drawn" in text and "could not be opened" in text


def test_the_basis_sheet_names_the_agent_the_review_and_the_hash():
    facts = {row[0]: row[1] for row in _book()["Basis"].iter_rows(values_only=True)}
    assert facts["Prepared by"] == "Bank agent (agent log action 7, bank.confirm_match)"
    assert facts["Review"] == "Review pending: nobody has signed off this period"
    assert facts["Input snapshot SHA-256"] == HASH and facts["AI models called"] == "None"


def test_the_same_input_gives_the_same_bytes_and_carries_no_clock():
    first, second = render_workbook(snapshot(), _pages(), HASH), render_workbook(snapshot(), _pages(), HASH)
    assert first == second
    with zipfile.ZipFile(BytesIO(first)) as archive:
        assert {item.date_time for item in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}
        core = archive.read("docProps/core.xml").decode()
    assert set(re.findall(r"\d{4}-\d\d-\d\dT[\d:]+Z", core)) == {"2026-11-30T00:00:00Z"}


def test_a_workbook_that_disagrees_with_the_report_is_not_made():
    snap = snapshot()
    snap["report"]["summary"]["bookBalance"] = Decimal("999.91")
    with pytest.raises(PackError):
        render_workbook(snap, [], HASH)


def test_an_empty_statement_still_ties():
    snap = snapshot()
    snap.update(statementLines=[], bookEntries=[], documents=[], typedDocuments=[], imports=[])
    zero = Decimal("0.00")
    snap["period"].update(closingBalance=zero)
    report = snap["report"]
    report.update(statementOnly=[], bookOnly=[])
    report["summary"] = {k: (0 if k in ("statementLines", "clearedLines", "clearedByDateAndAmount") else zero)
                         for k in report["summary"]}
    assert all(agrees is True for *_, agrees in _summary(_book(snap, [])).values())
