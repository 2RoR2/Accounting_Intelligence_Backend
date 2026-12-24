"""EVD-01: the figures and entries of a stored pack, read back from its workbook."""
from __future__ import annotations

from decimal import Decimal as D
from io import BytesIO

import pytest
from evidence_sample import (
    BARE,
    BILL,
    FORMULA_TEXT,
    journal_id,
    line_id,
    no_statement_balance,
    snapshot,
)
from openpyxl import load_workbook

from services.evidence import PackError, PackRefusal
from services.evidence.figures import read_difference, read_figures
from services.evidence.templates import bank_reconciliation as template
from services.evidence.workbook import render_workbook

IDS = {"BILL-ONE": BILL, "BARE": BARE}  # what the pack's own document_ids give; the hidden one is not among them


def _read(snap=None, figure=None, limit=100, offset=0, ids=IDS):
    return read_figures(render_workbook(snap or snapshot(), [], "0" * 64), ids, figure, limit, offset)


def _items(figure, **kwargs):
    return _read(figure=figure, **kwargs)["entries"]["items"]


def test_the_seven_figures_are_the_reports_and_name_what_makes_them_up():
    found = _read()
    summary = snapshot()["report"]["summary"]
    assert [(f["key"], f["label"]) for f in found["figures"]] == list(template.SUMMARY)
    assert {f["key"]: f["amount"] for f in found["figures"]} == {k: f"{summary[k]:.2f}" for k, _ in template.SUMMARY}
    assert found["entries"] is None
    by_key = {f["key"]: f for f in found["figures"]}
    assert by_key["statementBalance"]["start"] == {"label": "Period closing balance", "amount": "1684.70"}
    assert {k: (f["entryType"], f["entryCount"]) for k, f in by_key.items()} == {
        "statementBalance": ("statementLine", 0), "bookOnlyTotal": ("bookEntry", 1),
        "adjustedStatementBalance": (None, 0), "bookBalance": ("bookEntry", 8),
        "statementOnlyTotal": ("statementLine", 2), "adjustedBookBalance": (None, 0), "difference": (None, 0)}
    assert by_key["difference"]["sumOf"] == [{"key": "adjustedStatementBalance", "sign": 1},
                                             {"key": "adjustedBookBalance", "sign": -1}]


@pytest.mark.parametrize("period,count,start", [
    ({"endsOn": 5, "closingBalance": "814.70"}, 4, "814.70"),            # closing balance plus the later lines
    ({"startsOn": 9, "openingBalance": "814.70"}, 4, "814.70")])         # opening balance plus the lines from its day
def test_every_figure_is_its_start_and_its_entries_or_the_sum_of_others(period, count, start):
    snap = snapshot()
    kind = "period-closing" if "endsOn" in period else "period-opening"
    for key, value in period.items():
        snap["period"][key] = snap["period"][key].replace(day=value) if isinstance(value, int) else D(value)
    snap["report"]["statementSource"]["source"] = kind
    found = _read(snap)
    amounts = {f["key"]: D(f["amount"]) for f in found["figures"]}
    assert (found["figures"][0]["entryCount"], found["figures"][0]["start"]["amount"]) == (count, start)
    for f in found["figures"]:
        if f["sumOf"]:
            total = sum(part["sign"] * amounts[part["key"]] for part in f["sumOf"])
        else:
            total = sum((D(i["amount"]) for i in _read(snap, f["key"])["entries"]["items"]),
                        D((f["start"] or {"amount": 0})["amount"]))
        assert total == amounts[f["key"]], f["key"]


def test_statement_lines_say_how_they_cleared():
    lines = _items("statementLines")
    assert [(i["id"], i["cleared"], i["exception"]) for i in lines] == [
        (line_id(1), "yes", False), (line_id(2), "no", True), (line_id(3), "yes", False), (line_id(4), "yes", False),
        (line_id(5), "yes", False), (line_id(6), "no", True)]
    assert lines[0]["why"] == f"Linked journal {journal_id(2)}"
    assert _items("statementOnlyTotal") == [
        {"type": "statementLine", "id": line_id(2), "date": "2026-11-05", "description": FORMULA_TEXT, "reference": "REF2",
         "sourceType": None, "amount": "-65.20", "cleared": "no", "why": "Not in the books", "exception": True,
         "documents": [], "documentNote": None}, lines[5]]


def test_book_entries_name_their_documents_or_say_why_there_is_none():
    entries = {i["id"]: i for i in _items("bookBalance")}
    assert [(i["cleared"], i["exception"]) for i in entries.values()] == [
        ("excluded", False), *[("yes", False)] * 4, *[("excluded", False)] * 2, ("no", True)]
    bill = {"id": BILL, "code": "BILL-ONE", "fileName": "bill-one.pdf", "note": None}
    assert entries[journal_id(2)]["documents"] == entries[journal_id(8)]["documents"] == [bill]  # once, not per figure
    assert entries[journal_id(3)]["documents"][0]["id"] == BARE
    hidden = entries[journal_id(5)]["documents"]
    assert hidden == [{"id": None, "code": "HIDDEN", "fileName": None,
                       "note": "Not shown: the person who asked for this pack may not open this document"}]
    typed = entries[journal_id(4)]
    assert (typed["reference"], typed["documents"]) == ("OR-0004", []) and "typed in the app" in typed["documentNote"]
    assert entries[journal_id(1)]["documentNote"].startswith("Opening balance entered by hand")
    assert entries[journal_id(2)]["documentNote"] is None


def test_a_document_whose_code_is_not_among_the_packs_own_is_not_given_an_id():
    found = _items("bookOnlyTotal", ids={})[0]["documents"]
    assert found[0]["id"] is None and found[0]["code"] == "BILL-ONE" and "no longer be matched" in found[0]["note"]


def test_the_entries_come_in_pages():
    pages = [_read(figure="bookBalance", limit=3, offset=n)["entries"] for n in (0, 3, 6, 9)]
    assert [len(p["items"]) for p in pages] == [3, 3, 2, 0] and {p["total"] for p in pages} == {8}
    assert [i["id"] for p in pages for i in p["items"]] == [journal_id(n) for n in range(1, 9)]


@pytest.mark.parametrize("figure", ["difference", "adjustedBookBalance", "adjustedStatementBalance"])
def test_a_figure_made_of_other_figures_has_no_entries(figure):
    with pytest.raises(PackRefusal) as refused:
        _read(figure=figure)
    assert (refused.value.status, refused.value.code) == (422, "EVIDENCE_FIGURE_HAS_NO_ENTRIES")


def test_without_a_statement_balance_the_amount_is_null_and_has_no_entries():
    found = _read(no_statement_balance())["figures"]
    assert [f["key"] for f in found if f["amount"] is None] == ["statementBalance", "adjustedStatementBalance", "difference"]
    assert (found[0]["start"], found[0]["entryType"]) == (None, None)
    with pytest.raises(PackRefusal):
        _read(no_statement_balance(), "statementBalance")


def test_large_amounts_and_empty_text_come_back_as_they_were():
    snap = snapshot()
    snap["bookEntries"][7].update(amount=D("-9999999999999.99"), description=None)
    snap["report"]["bookOnly"][0].update(amount=D("-9999999999999.99"))
    summary = snap["report"]["summary"]
    moved = D("-9999999999999.99") + D("400.00")
    for key in ("bookBalance", "bookOnlyTotal", "adjustedStatementBalance", "adjustedBookBalance"):
        summary[key] += moved
    assert [(i["amount"], i["description"]) for i in _items("bookOnlyTotal", snap=snap)] == [("-9999999999999.99", None)]


def test_a_workbook_whose_rows_do_not_add_up_or_whose_layout_is_unknown_is_refused():
    content = render_workbook(snapshot(), [], "0" * 64)
    for sheet, cell, value in (("Book entries", "E3", 1), ("Statement lines", "I1", "Something else")):
        book = load_workbook(BytesIO(content))
        book[sheet][cell] = value
        out = BytesIO()
        book.save(out)
        with pytest.raises(PackError):
            read_figures(out.getvalue(), IDS, None, 100, 0)


def test_the_difference_is_read_alone_and_an_unknown_one_is_not_nothing():
    assert read_difference(render_workbook(snapshot(), [], "0" * 64)) == snapshot()["report"]["summary"]["difference"]
    assert read_difference(render_workbook(no_statement_balance(), [], "0" * 64)) is None
    with pytest.raises(PackError):
        read_difference(b"not a workbook")


@pytest.mark.parametrize("amount, words", [("18000", "RM 18,000.00"), ("-0.01", "RM -0.01"), ("0.001", "RM 0.001")])
def test_a_difference_is_never_rounded_to_nothing_in_words(amount, words):
    assert template.ringgit(D(amount)) == words


def test_a_file_that_is_no_workbook_is_refused():
    with pytest.raises(PackError):
        read_figures(b"not a workbook", IDS, None, 100, 0)
