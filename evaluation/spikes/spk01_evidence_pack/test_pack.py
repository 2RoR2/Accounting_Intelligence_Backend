"""Database-free checks of the SPK-01 prototype on a synthetic snapshot. Run explicitly (the suite does not collect
this folder):

    .venv\\Scripts\\python -m pytest evaluation/spikes/spk01_evidence_pack/test_pack.py -q -p no:cacheprovider
"""
from __future__ import annotations

import sys
import time
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]

import verify
from openpyxl import Workbook, load_workbook
from pack import build_pack

AS_OF = date(2026, 12, 31)
START = date(2026, 12, 1)


def synthetic(lines=20, outside=3, book_only=2):
    """A snapshot shaped like pack.snapshot's, consistent the way the report's figures are."""
    opening = Decimal("1000.00")
    statement, book, statement_only, report_book_only = [], [], [], []
    book.append({"journalId": "j-open", "date": START - timedelta(days=1), "description": "Opening funds",
                 "sourceType": "manual", "sourceId": "", "amount": opening, "onStatement": "Excluded",
                 "why": "Opening balance entry"})
    for n in range(1, lines + 1):
        amount = (Decimal(n * 137 % 900 + 11) / 4 * (1 if n % 3 else -1)).quantize(Decimal("0.01"))
        when = START + timedelta(days=n % 28)
        booked = n > outside
        statement.append({"id": f"b-{n}", "date": when, "description": f"Line {n}", "reference": f"R{n}",
                          "amount": amount, "status": "matched" if booked else "imported",
                          "inBooks": "Yes" if booked else "No",
                          "how": f"Same date and amount: journal j-{n}" if booked else "Not in the books",
                          "importId": "i-1", "sourceRow": n, "fileSha256": "a" * 64})
        if booked:
            book.append({"journalId": f"j-{n}", "date": when, "description": f"Line {n}", "sourceType": "manual",
                         "sourceId": "", "amount": amount, "onStatement": "Yes",
                         "why": f"Same date and amount: statement row {n}"})
        else:
            statement_only.append({"bankTransactionId": f"b-{n}", "date": when, "description": f"Line {n}",
                                   "reference": f"R{n}", "amount": amount, "status": "imported"})
    for n in range(1, book_only + 1):
        amount = Decimal(f"-{n * 101}.25")
        book.append({"journalId": f"c-{n}", "date": AS_OF, "description": f"Cheque {n}", "sourceType": "manual",
                     "sourceId": "", "amount": amount, "onStatement": "No", "why": "Not on the statement"})
        report_book_only.append({"journalId": f"c-{n}", "date": AS_OF, "description": f"Cheque {n}",
                                 "sourceType": "manual", "amount": amount})
    closing = opening + sum(r["amount"] for r in statement)
    book_balance = sum(r["amount"] for r in book)
    so_total = sum((r["amount"] for r in statement_only), Decimal("0.00"))
    bo_total = sum((r["amount"] for r in report_book_only), Decimal("0.00"))
    summary = {"statementBalance": closing, "bookBalance": book_balance, "statementOnlyTotal": so_total,
               "bookOnlyTotal": bo_total, "adjustedStatementBalance": closing + bo_total,
               "adjustedBookBalance": book_balance + so_total,
               "difference": closing + bo_total - book_balance - so_total, "statementLines": lines,
               "clearedLines": lines - outside, "clearedByDateAndAmount": lines - outside}
    checks = [{"key": "reconciles", "label": "Adjusted statement balance equals adjusted book balance",
               "passed": summary["difference"] == 0, "expected": summary["adjustedBookBalance"],
               "actual": summary["adjustedStatementBalance"], "difference": summary["difference"]}]
    report = {"report": "bank-reconciliation", "title": "Bank reconciliation", "currency": "MYR", "asOf": AS_OF,
              "bankAccountRef": "TEST-001", "bankAccountName": "Test bank",
              "account": {"accountId": "a-1", "code": "1010", "name": "Bank - Current Account"},
              "statementSource": {"source": "period-closing", "periodId": "p-1", "startsOn": START, "endsOn": AS_OF},
              "coverageFrom": START, "summary": summary, "statementOnly": statement_only, "bookOnly": report_book_only,
              "checks": checks, "note": "Synthetic."}
    return {"tenant": "t-1", "company": {"name": "Synthetic Test Sdn. Bhd."}, "report": report,
            "statementLines": statement, "bookEntries": book,
            "period": {"id": "p-1", "starts_on": START, "ends_on": AS_OF, "opening_balance": opening,
                       "closing_balance": closing},
            "imports": [{"importId": "i-1", "sha256": "a" * 64, "rows": lines}]}


def test_every_figure_in_the_pack_equals_the_report():
    snap = synthetic()
    pack = build_pack(snap)
    found = verify.check(snap, pack.pdf, pack.xlsx)
    assert len(found) > 40
    assert [f for f in found if not f["agrees"]] == []


def test_the_same_snapshot_gives_the_same_bytes_later():
    snap = synthetic()
    first = build_pack(snap)
    time.sleep(2.1)  # a save time would show up in the workbook's zip entries and document properties
    second = build_pack(deepcopy(snap))
    assert first.pdf == second.pdf and first.xlsx == second.xlsx


def test_a_figure_that_differs_from_the_report_is_caught():
    snap = synthetic()
    pack = build_pack(snap)
    changed = deepcopy(snap)
    changed["report"]["summary"]["bookBalance"] += Decimal("1.00")
    wrong = [f for f in verify.check(changed, pack.pdf, pack.xlsx) if not f["agrees"]]
    assert "Balance per books" in {f["figure"] for f in wrong}
    assert any(f["where"].startswith("workbook Summary!B") for f in wrong)
    assert any(f["where"] == "page, reconciliation" for f in wrong)


def test_a_long_exception_list_stays_on_one_page_and_points_at_the_workbook():
    snap = synthetic(lines=120, outside=40, book_only=15)
    pack = build_pack(snap)
    rows = verify.page_rows(pack.pdf)
    assert any(r[0][1] == "and 41 more on the workbook's Exceptions sheet" for r in rows)
    assert [f for f in verify.check(snap, pack.pdf, pack.xlsx) if not f["agrees"]] == []


def test_the_evaluator_reads_date_and_text_criteria():
    wb = Workbook()
    ws = wb.active
    ws.title = "Lines"
    for r, (when, amount, flag) in enumerate(((date(2026, 1, 1), 10, "No"), (date(2026, 1, 2), 5.5, "Yes"),
                                              (date(2026, 1, 3), -2.25, "No")), 2):
        ws.cell(row=r, column=1, value=when)
        ws.cell(row=r, column=2, value=amount)
        ws.cell(row=r, column=3, value=flag)
    ws["E1"] = date(2026, 1, 1)
    ws["F1"] = "=SUMIFS(B:B,A:A,\">\"&E1)"
    ws["F2"] = "=SUMIFS(B:B,C:C,\"No\")+COUNT(B:B)"
    ws["F3"] = "=F1=3.25"
    out = BytesIO()
    wb.save(out)
    ev = verify.Evaluator(load_workbook(BytesIO(out.getvalue())))
    assert ev.cell("Lines", 6, 1) == Decimal("3.25")
    assert ev.cell("Lines", 6, 2) == Decimal("10.75")
    assert ev.cell("Lines", 6, 3) is True
