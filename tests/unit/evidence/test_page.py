"""EVD-01: the one-page PDF, read back from its bytes."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from evidence_reading import page_rows
from evidence_sample import changed, no_statement_balance, snapshot

from services.evidence.page import PAGE_EXCEPTIONS, render_page

INPUT, WORKBOOK = "1" * 64, "2" * 64


def _rows(snap):
    return [[text for _, text, _ in row] for row in page_rows(render_page(snap, INPUT, WORKBOOK))]


def _text(snap):
    return "\n".join(" | ".join(row) for row in _rows(snap))


def _with_exceptions(count):
    snap = snapshot()
    snap["report"]["statementOnly"] = [{"bankTransactionId": str(n), "date": date(2026, 11, 5), "description": f"Line {n}",
                                        "reference": "", "amount": Decimal("1.00"), "status": "imported"}
                                       for n in range(count)]
    snap["report"]["bookOnly"] = []
    return snap


def test_the_sections_come_in_order_with_the_exceptions_first():
    text = _text(snapshot())
    places = [text.index(part) for part in (
        "Difference", "Exceptions (3)", "On statement, not in books", "In books, not on statement", "Reconciliation\n",
        "Balance per bank statement", "Not checked by this pack", "Evidence from outside the company", "Prepared by",
        "Reviewed by", "Input snapshot SHA-256", "Workbook SHA-256")]
    assert places == sorted(places)


def test_the_figures_are_the_reports():
    rows = {row[0]: row[-1] for row in _rows(snapshot())}
    assert rows["Balance per bank statement"] == "1,684.70"
    assert rows["Add book entries not on the statement"] == "(400.00)"
    assert rows["Balance per books"] == "999.90"
    assert rows["Add statement lines not in the books"] == "284.80"
    assert rows["Adjusted book balance"] == rows["Adjusted statement balance"] == "1,284.70"
    assert "Reconciles. Checks passed" in _text(snapshot())


def test_it_names_the_agent_and_says_a_review_is_pending():
    text = _text(snapshot())
    assert "Prepared by: Bank agent (agent log action 7" in text
    assert "Reviewed by: Review pending" in text and "nobody has signed off this period" in text


def test_it_names_a_real_reviewer():
    text = _text(changed(review={"status": "reviewed", "reviewer": "Aina Accountant", "reviewedOn": date(2026, 12, 1),
                                 "reason": "signed off this bank period in the app"}))
    assert "Reviewed by: Aina Accountant, 2026-12-01" in text and "pending" not in text.lower()


def test_without_an_agent_action_it_does_not_claim_one():
    text = _text(changed(agent=None))
    assert "Prepared by: Code, on a person's request. No agent action" in text


def test_it_prints_both_hashes_and_says_no_model_was_called():
    text = _text(snapshot())
    assert f"Input snapshot SHA-256 {INPUT}" in text and f"Workbook SHA-256 {WORKBOOK}" in text
    assert "No AI model was called" in text


def test_outside_evidence_is_the_bank_file_and_the_suppliers_documents_only():
    text = _text(snapshot())
    section = text[text.index("Evidence from outside the company"):text.index("Prepared by")]
    assert "a" * 64 in section
    # bill-one and hidden are supplier documents; bare is the company's own.
    assert "2 supplier documents linked" in section and "1 of them not shown" in section


def test_a_long_list_points_at_the_workbook():
    text = _text(_with_exceptions(PAGE_EXCEPTIONS + 5))
    assert f"Exceptions ({PAGE_EXCEPTIONS + 5})" in text and "and 5 more on the workbook's Exceptions sheet" in text


def test_the_fullest_page_still_fits_on_one():
    snap = _with_exceptions(PAGE_EXCEPTIONS + 100)
    snap["report"]["checks"] = snap["report"]["checks"] * 2
    snap["imports"] = snap["imports"] * 9
    snap["company"]["name"] = "A very long company name " * 20
    snap["report"]["bankAccountName"] = "A very long bank account name " * 20
    snap["review"]["reason"] = "the books now show a different balance from the one that was signed off " * 4
    snap["agent"]["name"] = "A very long agent name " * 10
    assert len(page_rows(render_page(snap, INPUT, WORKBOOK))) > 40


def test_no_exceptions_is_said_in_words():
    assert "No exceptions" in _text(_with_exceptions(0))


def test_an_unknown_statement_balance_is_not_shown_as_zero():
    text = _text(no_statement_balance())
    assert "not known" in text and "Cannot be reconciled: no statement balance" in text
    assert "Reconciles " not in text


def test_a_difference_is_not_called_reconciled():
    snap = snapshot()
    snap["report"]["summary"]["difference"] = Decimal("-0.01")
    text = _text(snap)
    assert "Does not reconcile" in text and "(0.01)" in text


def test_characters_the_page_cannot_print_are_announced():
    assert "cannot print" not in _text(snapshot())
    assert "cannot print" in _text(changed(company={"name": "\u53e4\u664b Trading", "registrationNumber": "1"}))


@pytest.mark.parametrize("edit", ["same", "other"])
def test_the_same_snapshot_gives_the_same_bytes(edit):
    one, two = render_page(snapshot(), INPUT, WORKBOOK), render_page(snapshot(), INPUT if edit == "same" else WORKBOOK, WORKBOOK)
    assert (one == two) is (edit == "same")
