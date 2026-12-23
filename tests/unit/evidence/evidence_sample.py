"""One small synthetic bank month as the snapshot an evidence pack is built from (EVD-01).

Six statement lines, eight book entries and three documents. The figures are worked out here by hand, not by the code
under test:

    statement: 1,000.00 opening + 684.70 of lines = 1,684.70 closing; less the unpresented 400.00 = 1,284.70
    books:     999.90, plus the two lines not in the books (284.80) = 1,284.70
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date
from decimal import Decimal as D
from io import BytesIO

BILL, HIDDEN, BARE = (f"00000000-0000-4000-8000-0000000000d{n}" for n in (1, 2, 3))
PERIOD = "00000000-0000-4000-8000-0000000000e1"
IMPORT = "00000000-0000-4000-8000-0000000000f1"
FORMULA_TEXT = '=HYPERLINK("http://example.test","click")'


def line_id(n):
    return f"10000000-0000-4000-8000-{n:012d}"


def journal_id(n):
    return f"20000000-0000-4000-8000-{n:012d}"


def _line(n, day, description, amount, cleared, journals=()):
    return {"id": line_id(n), "importId": IMPORT, "sourceRow": n, "date": date(2026, 11, day), "description": description,
            "reference": f"REF{n}", "amount": D(amount), "status": "matched" if cleared != "none" else "imported",
            "fileSha256": "a" * 64, "cleared": cleared, "journalIds": [journal_id(j) for j in journals]}


def _entry(n, day, description, amount, state, lines=(), source_type="settlement", reversed_=False, month=11):
    return {"journalId": journal_id(n), "date": date(2026, month, day), "description": description,
            "sourceType": source_type, "sourceId": None, "amount": D(amount), "state": state, "reversed": reversed_,
            "bankTransactionIds": [line_id(i) for i in lines]}


def _figure(key, label, value, *, page=1, box=(100, 100, 300, 130), score="0.950", read=None, corrected=False):
    return {"key": key, "label": label, "value": value, "readText": value if read is None else read,
            "score": None if score is None else D(score), "corrected": corrected, "state": "resolved", "page": page,
            "box": None if box is None else dict(zip("ltrb", box)),
            "pageSize": None if box is None else {"width": 1000, "height": 1400},
            "units": None if box is None else "pixels"}


def _document(id_, name, journals, figures, *, visible=True, outside=True):
    return {"id": id_, "code": name.upper(), "fileName": f"{name}.pdf", "kind": "bill", "category": "accounts_payable",
            "sha256": id_[-1] * 64, "outside": outside, "visible": visible,
            "journals": [{"journalId": journal_id(n), "amount": D(amount)} for n, amount in journals],
            "figures": figures if visible else []}


def snapshot():
    lines = [_line(1, 3, "Payment to Batu Supplies", "-120.10", "linked", (2,)),
             _line(2, 5, FORMULA_TEXT, "-65.20", "none"),
             _line(3, 9, "Deposit", "300.00", "same-date-and-amount", (3,)),
             _line(4, 9, "Deposit", "300.00", "same-date-and-amount", (4,)),
             _line(5, 20, "Payment to Hidden Sdn Bhd", "-80.00", "linked", (5,)),
             _line(6, 30, "Customer transfer", "350.00", "none")]
    entries = [_entry(1, 31, "Opening balance", "1000.00", "opening", source_type="manual", month=10),
               _entry(2, 3, "Batu Supplies", "-120.10", "linked", (1,)),
               _entry(3, 9, "Cash sales A", "300.00", "same-date-and-amount", (3,), "manual"),
               _entry(4, 9, "Cash sales B", "300.00", "same-date-and-amount", (4,), "manual"),
               _entry(5, 20, "Hidden Sdn Bhd", "-80.00", "linked", (5,)),
               _entry(6, 21, "Posted twice", "55.55", "reversed", source_type="manual", reversed_=True),
               _entry(7, 22, "Reversal: Posted twice", "-55.55", "reversed", source_type="reversal", reversed_=True),
               _entry(8, 28, "Cheque 700101", "-400.00", "not-on-statement", source_type="document")]
    summary = {"statementBalance": D("1684.70"), "bookBalance": D("999.90"), "statementOnlyTotal": D("284.80"),
               "bookOnlyTotal": D("-400.00"), "adjustedStatementBalance": D("1284.70"),
               "adjustedBookBalance": D("1284.70"), "difference": D("0.00"), "statementLines": 6, "clearedLines": 4,
               "clearedByDateAndAmount": 2}
    report = {"report": "bank-reconciliation", "title": "Bank reconciliation", "currency": "MYR",
              "asOf": date(2026, 11, 30), "bankAccountRef": "SYN-001", "bankAccountName": "Synthetic Bank current",
              "account": {"accountId": "00000000-0000-4000-8000-0000000000c1", "code": "1010", "name": "Bank"},
              "statementSource": {"source": "period-closing", "periodId": PERIOD, "startsOn": date(2026, 11, 1),
                                  "endsOn": date(2026, 11, 30)},
              "coverageFrom": date(2026, 11, 3), "summary": summary,
              "statementOnly": [{"bankTransactionId": r["id"], "date": r["date"], "description": r["description"],
                                 "reference": r["reference"], "amount": r["amount"], "status": r["status"]}
                                for r in lines if r["cleared"] == "none"],
              "bookOnly": [{"journalId": e["journalId"], "date": e["date"], "description": e["description"],
                            "sourceType": e["sourceType"], "amount": e["amount"]}
                           for e in entries if e["state"] == "not-on-statement"],
              "checks": [{"key": "reconciles", "label": "Adjusted statement balance equals adjusted book balance",
                          "passed": True, "expected": D("1284.70"), "actual": D("1284.70"), "difference": D("0.00")}],
              "note": "Statement lines not in the books are added to the book balance."}
    documents = [
        _document(BILL, "bill-one", [(2, "120.10"), (8, "400.00")],
                  [_figure("supplier", "Supplier", "Batu Supplies"),
                   _figure("total", "Total", "520.10", box=(700, 1200, 900, 1240), score="0.410"),
                   _figure("invoice", "Invoice number", FORMULA_TEXT, page=2)]),
        _document(HIDDEN, "hidden", [(5, "80.00")], [], visible=False),
        _document(BARE, "bare", [(3, "300.00")], [_figure("total", "Total", "300.00", box=None, page=None, score=None)],
                  outside=False)]
    return {"template": "bank_reconciliation", "templateVersion": 1, "tenantId": "00000000-0000-4000-8000-0000000000a1",
            "company": {"name": "Synthetic Trading Sdn. Bhd.", "registrationNumber": "SYN-REG-1"},
            "report": report, "statementLines": lines, "bookEntries": entries,
            "period": {"id": PERIOD, "startsOn": date(2026, 11, 1), "endsOn": date(2026, 11, 30),
                       "openingBalance": D("1000.00"), "closingBalance": D("1684.70"), "status": "open"},
            "imports": [{"importId": IMPORT, "sha256": "a" * 64, "rows": 6, "format": "csv"}],
            "agent": {"key": "bank", "name": "Bank agent", "actionId": "00000000-0000-4000-8000-0000000000b1",
                      "actionSeq": 7, "action": "bank.confirm_match"},
            "review": {"status": "pending", "reviewer": None, "reviewedOn": None,
                       "reason": "nobody has signed off this period"},
            "documents": documents, "typedDocuments": [{"journalId": journal_id(4), "type": "payment",
                                                        "number": "OR-0004"}]}


def changed(**edits):
    snap = deepcopy(snapshot())
    snap.update(edits)
    return snap


def no_statement_balance():
    snap = snapshot()
    snap["period"] = None
    report = snap["report"]
    report["statementSource"] = None
    report["summary"].update(statementBalance=None, adjustedStatementBalance=None, difference=None)
    report["checks"][0].update(passed=False, actual=None, difference=None)
    return snap


def picture(width=1000, height=1400, colour="white", kind="PNG", exif_orientation=None):
    from PIL import Image

    out = BytesIO()
    image = Image.new("RGB", (width, height), colour)
    extra = {}
    if exif_orientation:
        exif = Image.Exif()
        exif[274] = exif_orientation
        extra["exif"] = exif
    image.save(out, kind, **extra)
    return out.getvalue()
