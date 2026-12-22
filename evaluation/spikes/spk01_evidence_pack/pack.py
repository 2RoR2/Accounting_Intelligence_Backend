"""SPK-01 prototype: a one-page PDF and an Excel working paper for one bank reconciliation.

Throwaway spike code: the application never imports this folder. EVD-01 builds the real engine.

`snapshot` reads everything inside the caller's transaction (run_spike.py opens it REPEATABLE READ, READ ONLY):
the existing `report_pack.bank_reconciliation` report, plus the statement lines and bank-ledger entries it is built
from, so the pack can show every line and why it did or did not clear. The report does not return that per-line
trace, so `_trace` repeats the report's own queries and pairing and then insists the result equals the report's
exception lists. Every query filters by the company (`tenant_id`).

`build_pack` is a pure function of the snapshot: no clock, no randomness, no model. The workbook's tie-outs are
live formulas over the line sheets; the page prints the workbook's SHA-256.
"""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MONEY_FORMAT = "#,##0.00;(#,##0.00)"
DATE_FORMAT = "yyyy-mm-dd"
ZERO = Decimal("0.00")
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
HEADER_FILL = PatternFill("solid", fgColor="DCE6F1")
PAGE_EXCEPTIONS = 14  # rows of exceptions the one page shows before pointing at the workbook

# Summary rows: (report summary key, label). The workbook writes one formula per row; verify.py reads them back.
SUMMARY = (
    ("statementBalance", "Balance per bank statement"),
    ("bookOnlyTotal", "Add book entries not on the statement"),
    ("adjustedStatementBalance", "Adjusted statement balance"),
    ("bookBalance", "Balance per books"),
    ("statementOnlyTotal", "Add statement lines not in the books"),
    ("adjustedBookBalance", "Adjusted book balance"),
    ("difference", "Difference"),
)
COUNTS = (
    ("statementLines", "Statement lines up to the cut-off"),
    ("clearedLines", "Statement lines in the books"),
    ("clearedByDateAndAmount", "Cleared by same date and amount"),
)
NOT_CHECKED = (
    ("The statement balance is the reconciliation period a person entered; it is not checked against the bank's "
    "own closing balance on the statement file."),
    "Lines cleared by the same date and amount are pairings the report makes; no person or document confirmed them.",
    "Opening balance entries and reversed pairs are left out as reconciling items, as the report leaves them out.",
    "Source documents (receipts, vouchers, bills) behind each journal are not opened or compared here.",
)


class PackError(Exception):
    """The pack cannot be built faithfully (for example its trace disagrees with the report)."""


@dataclass(frozen=True)
class Pack:
    pdf: bytes
    xlsx: bytes
    input_sha256: str
    workbook_sha256: str
    pdf_sha256: str


# ---------------------------------------------------------------- snapshot

def snapshot(db, tenant, as_of, ref=None, account_id=None):
    """Everything the pack shows, read with the caller's connection. Call inside one read-only transaction."""
    import main  # noqa: F401  (loads the application in the order report_pack expects)
    from services.routes.accounting.journal_sources import OPENING_JOURNAL
    from services.routes.erp.documents import _company_for_print
    from services.routes.reporting import report_pack
    from services.routes.reporting.financial import POSTED_JOURNALS, POSTED_LINES

    report = report_pack.bank_reconciliation(db, tenant, as_of, ref, account_id)
    ref, ledger = report["bankAccountRef"], report["account"]["accountId"]
    lines = db.execute("""SELECT t.id,t.import_id,t.source_row,t.posted_date,t.description,t.reference,
            t.signed_amount_decimal AS amount,t.status,i.source_hash,i.row_count
        FROM bank_transactions t JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE t.tenant_id=%s AND i.status='confirmed' AND i.source_bank_account_ref=%s AND t.posted_date<=%s
            AND t.signed_amount_decimal IS NOT NULL
        ORDER BY t.posted_date,t.source_row,t.id""", (tenant, ref, as_of)).fetchall()
    links = db.execute("""SELECT t.id AS bank_id,j.id AS journal_id FROM bank_transactions t
            JOIN settlements s ON s.tenant_id=t.tenant_id AND s.source_type='bank_import' AND s.source_id=t.id
            JOIN journal_headers j ON j.tenant_id=t.tenant_id AND j.source_type='settlement' AND j.source_id=s.id
            WHERE t.tenant_id=%(tenant)s AND t.id=ANY(%(ids)s)
        UNION
        SELECT t.id,h.journal_id FROM bank_transactions t
            JOIN erp_document_headers h ON h.tenant_id=t.tenant_id AND h.id=t.recorded_document_id
            WHERE t.tenant_id=%(tenant)s AND t.id=ANY(%(ids)s) AND h.journal_id IS NOT NULL
        ORDER BY 1,2""", {"tenant": tenant, "ids": [row["id"] for row in lines]}).fetchall()
    entries = db.execute(f"""SELECT j.id AS journal_id,j.journal_date,j.source_type,j.source_id,
            MIN(j.description) AS description,SUM(l.debit-l.credit) AS amount,bool_or({OPENING_JOURNAL}) AS opening,
            bool_or(j.source_type='reversal' OR EXISTS (SELECT 1 FROM journal_headers undo WHERE undo.tenant_id=j.tenant_id
                AND undo.reversed_journal_id=j.id AND undo.status='posted' AND undo.journal_date<=%(end)s)) AS reversed
        {POSTED_LINES}
        WHERE {POSTED_JOURNALS} AND l.account_id=%(account)s AND j.journal_date<=%(end)s
        GROUP BY j.id,j.journal_date,j.source_type,j.source_id
        ORDER BY j.journal_date,j.id""", {"tenant": tenant, "account": ledger, "end": as_of}).fetchall()
    period = None
    if report["statementSource"] and report["statementSource"].get("periodId"):
        period = db.execute("""SELECT id,starts_on,ends_on,opening_balance,closing_balance
            FROM bank_reconciliation_periods WHERE tenant_id=%s AND id=%s""",
                            (tenant, report["statementSource"]["periodId"])).fetchone()
    statement, book = _trace(report, lines, links, entries)
    imports = sorted({(str(r["import_id"]), r["source_hash"], r["row_count"]) for r in lines})
    return {"tenant": str(tenant), "company": _company_for_print(db, tenant), "report": report,
            "statementLines": statement, "bookEntries": book, "period": period and dict(period),
            "imports": [{"importId": i, "sha256": h, "rows": n} for i, h, n in imports]}


def _trace(report, lines, links, entries):
    """Why each statement line and each book entry is, or is not, a reconciling item: the report's own rules."""
    journals_of = {}
    for link in links:
        journals_of.setdefault(link["bank_id"], set()).add(link["journal_id"])
    in_books = {e["journal_id"] for e in entries}
    linked = set().union(*journals_of.values()) if journals_of else set()
    coverage = report["coverageFrom"]
    open_book = [e for e in entries if e["journal_id"] not in linked and not e["opening"] and not e["reversed"]
                 and e["journal_date"] >= coverage and e["amount"] != ZERO]
    statement, paired = [], {}
    for line in lines:
        found = sorted(str(j) for j in journals_of.get(line["id"], set()) & in_books)
        if found:
            in_book, how = "Yes", "Linked journal " + ", ".join(found)
        else:
            twin = next((e for e in open_book if line["status"] == "matched" and e["journal_date"] == line["posted_date"]
                         and e["amount"] == line["amount"]), None)
            if twin is not None:
                open_book.remove(twin)
                paired[twin["journal_id"]] = line
                in_book, how = "Yes", f"Same date and amount: journal {twin['journal_id']}"
            else:
                in_book, how = "No", "Not in the books"
        statement.append({"id": str(line["id"]), "date": line["posted_date"], "description": line["description"] or "",
                          "reference": line["reference"] or "", "amount": line["amount"], "status": line["status"],
                          "inBooks": in_book, "how": how, "importId": str(line["import_id"]),
                          "sourceRow": line["source_row"], "fileSha256": line["source_hash"]})
    still_open = {e["journal_id"] for e in open_book}
    book = []
    for e in entries:
        if e["journal_id"] in still_open:
            on, why = "No", "Not on the statement"
        elif e["opening"]:
            on, why = "Excluded", "Opening balance entry"
        elif e["reversed"]:
            on, why = "Excluded", "Reversed by the cut-off"
        elif e["journal_date"] < coverage:
            on, why = "Excluded", "Before the first statement line"
        elif e["amount"] == ZERO:
            on, why = "Excluded", "Nets to zero on this account"
        elif e["journal_id"] in paired:
            on, why = "Yes", f"Same date and amount: statement row {paired[e['journal_id']]['source_row']}"
        else:
            on, why = "Yes", "Linked to a statement line"
        book.append({"journalId": str(e["journal_id"]), "date": e["journal_date"], "description": e["description"] or "",
                     "sourceType": e["source_type"], "sourceId": str(e["source_id"]) if e["source_id"] else "",
                     "amount": e["amount"], "onStatement": on, "why": why})
    mine = sorted(r["id"] for r in statement if r["inBooks"] == "No")
    if mine != sorted(r["bankTransactionId"] for r in report["statementOnly"]):
        raise PackError("The traced statement lines not in the books differ from the report's.")
    if sorted(r["journalId"] for r in book if r["onStatement"] == "No") != sorted(r["journalId"] for r in report["bookOnly"]):
        raise PackError("The traced book entries not on the statement differ from the report's.")
    return statement, book


def canonical(value) -> bytes:
    """Stable JSON of the snapshot: sorted keys, decimals, dates and ids as text."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=True).encode("ascii")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def money_text(value):
    amount = Decimal(value).quantize(Decimal("0.01"))
    text = f"{abs(amount):,.2f}"
    return f"({text})" if amount < 0 else text


def exceptions(report):
    """Statement lines not in the books, then book entries not on the statement: the order the page and sheet use."""
    rows = [("On statement, not in books", r["date"], r["description"] or "", r["reference"] or "", r["amount"],
             r["bankTransactionId"]) for r in report["statementOnly"]]
    rows += [("In books, not on statement", r["date"], r["description"] or "", r["sourceType"] or "", r["amount"],
              r["journalId"]) for r in report["bookOnly"]]
    return rows


def source_text(report, period):
    source = report["statementSource"] or {}
    kind = source.get("source")
    if kind == "period-closing" and period:
        return f"period {period['starts_on']} to {period['ends_on']} closing balance, plus later lines"
    if kind == "period-opening" and period:
        return f"period from {period['starts_on']} opening balance, plus its lines"
    if kind == "entered":
        return "a balance entered for this report"
    return "no reconciliation period"


# ---------------------------------------------------------------- build

def build_pack(snap) -> Pack:
    input_hash = sha256(canonical(snap))
    xlsx = _normalise_zip(_workbook(snap, input_hash), snap["report"]["asOf"])
    workbook_hash = sha256(xlsx)
    pdf = _page(snap, input_hash, workbook_hash)
    return Pack(pdf=pdf, xlsx=xlsx, input_sha256=input_hash, workbook_sha256=workbook_hash, pdf_sha256=sha256(pdf))


def _put(ws, row, col, value, *, money=False, bold=False, when=False):
    cell = ws.cell(row=row, column=col, value=value)
    if money:
        cell.number_format = MONEY_FORMAT
    if when:
        cell.number_format = DATE_FORMAT
    if bold:
        cell.font = Font(bold=True)
    return cell


def _table(ws, headers, rows, money_cols=(), date_cols=(), widths=()):
    for c, header in enumerate(headers, 1):
        cell = _put(ws, 1, c, header, bold=True)
        cell.fill = HEADER_FILL
    for r, values in enumerate(rows, 2):
        for c, value in enumerate(values, 1):
            _put(ws, r, c, value, money=c in money_cols, when=c in date_cols)
    for c, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.freeze_panes = "A2"


def _workbook(snap, input_hash):
    report, period = snap["report"], snap["period"]
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    lines = wb.create_sheet("Statement lines")
    book = wb.create_sheet("Book entries")
    exc = wb.create_sheet("Exceptions")
    checks = wb.create_sheet("Checks")
    sources = wb.create_sheet("Sources")
    steps = wb.create_sheet("Re-perform")

    _table(lines, ("Row", "Date", "Description", "Reference", "Amount", "Bank page status", "In books",
                   "How it cleared", "Bank line id", "Import id", "Source row", "Statement file SHA-256"),
           [(n, r["date"], r["description"], r["reference"], r["amount"], r["status"], r["inBooks"], r["how"], r["id"],
             r["importId"], r["sourceRow"], r["fileSha256"]) for n, r in enumerate(snap["statementLines"], 1)],
           money_cols=(5,), date_cols=(2,), widths=(6, 12, 36, 16, 14, 14, 10, 52, 38, 38, 10, 66))
    _table(book, ("Row", "Date", "Description", "Source type", "Amount", "On statement", "Why", "Journal id",
                  "Source id"),
           [(n, r["date"], r["description"], r["sourceType"], r["amount"], r["onStatement"], r["why"], r["journalId"],
             r["sourceId"]) for n, r in enumerate(snap["bookEntries"], 1)],
           money_cols=(5,), date_cols=(2,), widths=(6, 12, 40, 16, 14, 13, 40, 38, 38))
    _table(exc, ("Side", "Date", "Description", "Reference or source", "Amount", "Bank line or journal id"),
           exceptions(report), money_cols=(5,), date_cols=(2,), widths=(28, 12, 40, 18, 14, 38))
    _table(checks, ("Check", "Expected", "Actual", "Difference", "Passed"),
           [(c["label"], c["expected"], c["actual"], c["difference"], "Yes" if c["passed"] else "No")
            for c in report["checks"]], money_cols=(2, 3, 4), widths=(70, 16, 16, 14, 8))

    # Sources: where each figure that is not a sum of lines comes from.
    source = report["statementSource"] or {}
    facts = [("Company", snap["company"].get("name") or ""),
             ("Bank account", f"{report['bankAccountName']} ({report['bankAccountRef']})"),
             ("Ledger account", f"{report['account']['code']} {report['account']['name']}"),
             ("As of", report["asOf"]),
             ("First statement line (reconciling items start here)", report["coverageFrom"]),
             ("Statement balance source", source_text(report, period)),
             ("Reconciliation period id", str(period["id"]) if period else ""),
             ("Period starts on", period["starts_on"] if period else None),
             ("Period ends on", period["ends_on"] if period else None),
             ("Period opening balance", period["opening_balance"] if period else None),
             ("Period closing balance", period["closing_balance"] if period else None),
             ("Input snapshot SHA-256", input_hash),
             ("Model calls", "None. Built by code from the books."),
             ("Built by", "SPK-01 spike script")]
    facts += [(f"Statement file {n} (import {i['importId']}, {i['rows']} rows) SHA-256", i["sha256"])
              for n, i in enumerate(snap["imports"], 1)]
    at = {}
    for r, (label, value) in enumerate(facts, 1):
        _put(sources, r, 1, label, bold=True)
        _put(sources, r, 2, value, money=isinstance(value, Decimal), when=isinstance(value, date))
        at[label] = f"Sources!B{r}"
    sources.column_dimensions["A"].width = 58
    sources.column_dimensions["B"].width = 70

    # Summary: each figure as a live formula over the line sheets, next to the report's own figure.
    titles = ("Bank reconciliation evidence pack", snap["company"].get("name") or "",
              f"{report['bankAccountName']} ({report['bankAccountRef']}) as of {report['asOf']}, MYR")
    for r, text in enumerate(titles, 1):
        _put(summary, r, 1, text, bold=r == 1)
    header = 5
    for c, text in enumerate(("Item", "Pack (live formula)", "Report figure", "Agrees", "Report key"), 1):
        _put(summary, header, c, text, bold=True).fill = HEADER_FILL
    lines_ref, book_ref = "'Statement lines'", "'Book entries'"
    kind = source.get("source")
    if kind == "period-closing" and period:
        statement = (f"={at['Period closing balance']}+SUMIFS({lines_ref}!E:E,{lines_ref}!B:B,"
                     f"\">\"&{at['Period ends on']})")
    elif kind == "period-opening" and period:
        statement = (f"={at['Period opening balance']}+SUMIFS({lines_ref}!E:E,{lines_ref}!B:B,"
                     f"\">=\"&{at['Period starts on']})")
    else:
        statement = report["summary"]["statementBalance"]
    first = header + 1
    row_of = {key: first + n for n, (key, _) in enumerate(SUMMARY + COUNTS)}
    formulas = {
        "statementBalance": statement,
        "bookOnlyTotal": f"=SUMIFS({book_ref}!E:E,{book_ref}!F:F,\"No\")",
        "adjustedStatementBalance": f"=B{row_of['statementBalance']}+B{row_of['bookOnlyTotal']}",
        "bookBalance": f"=SUM({book_ref}!E:E)",
        "statementOnlyTotal": f"=SUMIFS({lines_ref}!E:E,{lines_ref}!G:G,\"No\")",
        "adjustedBookBalance": f"=B{row_of['bookBalance']}+B{row_of['statementOnlyTotal']}",
        "difference": f"=B{row_of['adjustedStatementBalance']}-B{row_of['adjustedBookBalance']}",
        "statementLines": f"=COUNT({lines_ref}!E:E)",
        "clearedLines": f"=COUNTIFS({lines_ref}!G:G,\"Yes\")",
        "clearedByDateAndAmount": f"=COUNTIFS({lines_ref}!H:H,\"Same date and amount*\")",
    }
    for key, label in SUMMARY + COUNTS:
        r = row_of[key]
        is_money = (key, label) in SUMMARY
        _put(summary, r, 1, label, bold=key == "difference")
        _put(summary, r, 2, formulas[key], money=is_money, bold=key == "difference")
        _put(summary, r, 3, report["summary"][key], money=is_money)
        _put(summary, r, 4, f"=B{r}=C{r}")
        _put(summary, r, 5, key)
    note = first + len(SUMMARY + COUNTS) + 1
    _put(summary, note, 1, report["note"]).alignment = Alignment(wrap_text=True)
    for width, col in ((44, "A"), (20, "B"), (16, "C"), (9, "D"), (24, "E")):
        summary.column_dimensions[col].width = width

    for r, text in enumerate(REPERFORM, 1):
        _put(steps, r, 1, text, bold=r == 1)
    steps.column_dimensions["A"].width = 120

    wb.properties.creator = "SPK-01 spike"
    wb.properties.lastModifiedBy = "SPK-01 spike"
    stamp = datetime.combine(report["asOf"], datetime.min.time())
    wb.properties.created = stamp
    wb.properties.modified = stamp
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def _normalise_zip(content, as_of):
    """Same input, same bytes: fixed entry times and a fixed document date instead of the save time."""
    stamp = f"{as_of.isoformat()}T00:00:00Z"
    source = zipfile.ZipFile(BytesIO(content))
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "docProps/core.xml":
                text = data.decode("utf-8")
                for tag in ("dcterms:created", "dcterms:modified"):
                    text = re.sub(rf"(<{tag}[^>]*>)[^<]*(</{tag}>)", rf"\g<1>{stamp}\g<2>", text)
                data = text.encode("utf-8")
            info = zipfile.ZipInfo(item.filename, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            target.writestr(info, data)
    return out.getvalue()


def _page(snap, input_hash, workbook_hash):
    """The one page: result, exceptions first, the reconciliation, what was not checked, outside evidence, hashes."""
    from services.routes.erp.pdf import PdfCanvas

    report, period, s = snap["report"], snap["period"], snap["report"]["summary"]
    company = snap["company"].get("name") or ""
    canvas = PdfCanvas(title=f"Bank reconciliation evidence pack {company}".strip())
    left, right = 40, 555
    width = right - left

    def fit(text, room, size, bold=False):
        text = str(text)
        while text and canvas.text_width(text, size, bold) > room:
            text = text[:-2] + "." if len(text) > 2 else ""
        return text

    y = 50
    canvas.text(left, y, fit(company, 300, 13, True), 13, True)
    canvas.text(right, y, "Bank reconciliation - evidence pack", 11, True, "right")
    y += 14
    canvas.text(left, y, fit(f"{report['bankAccountName']} ({report['bankAccountRef']})   Ledger "
                             f"{report['account']['code']} {report['account']['name']}", width, 8.5), 8.5)
    y += 11
    canvas.text(left, y, fit(f"As of {report['asOf']}   Currency MYR   Statement balance from "
                             f"{source_text(report, period)}", width, 8.5), 8.5)
    y += 7
    canvas.line(left, y, right, y, 1)

    # Result box.
    y += 8
    passed = sum(1 for c in report["checks"] if c["passed"])
    canvas.rect(left, y, width, 38, fill_gray=0.93, stroke=False)
    canvas.text(left + 8, y + 17, "Difference", 10, True)
    shown_difference = money_text(s["difference"]) if s["difference"] is not None else "not known"
    canvas.text(left + 150, y + 17, shown_difference, 14, True, "right")
    verdict = "Reconciles" if s["difference"] == ZERO else "Does not reconcile"
    canvas.text(right - 8, y + 17, f"{verdict}   Checks passed: {passed} of {len(report['checks'])}", 9, True, "right")
    not_in_books = s["statementLines"] - s["clearedLines"]
    canvas.text(left + 8, y + 31, f"Statement lines {s['statementLines']}, in the books {s['clearedLines']} "
                f"({s['clearedByDateAndAmount']} by same date and amount), not in the books {not_in_books}; "
                f"book entries not on the statement {len(report['bookOnly'])}", 8)
    y += 52

    # Exceptions first.
    rows = exceptions(report)
    canvas.text(left, y, f"Exceptions ({len(rows)})", 10, True)
    y += 6
    canvas.rect(left, y, width, 13, fill_gray=0.88, stroke=False)
    for x, name in ((left + 3, "Side"), (left + 124, "Date"), (left + 180, "Description"), (left + 394, "Reference")):
        canvas.text(x, y + 9.5, name, 7.5, True)
    canvas.text(right - 3, y + 9.5, "Amount", 7.5, True, "right")
    y += 13
    if not rows:
        y += 11
        canvas.text(left + 3, y, "No exceptions: every statement line is in the books and every entry is on the "
                    "statement.", 8)
    for side, when, description, reference, amount, _ in rows[:PAGE_EXCEPTIONS]:
        y += 11
        canvas.text(left + 3, y, fit(side, 118, 7.5), 7.5)
        canvas.text(left + 124, y, str(when), 7.5)
        canvas.text(left + 180, y, fit(description, 208, 7.5), 7.5)
        canvas.text(left + 394, y, fit(reference, 64, 7.5), 7.5)
        canvas.text(right - 3, y, money_text(amount), 7.5, align="right")
    if len(rows) > PAGE_EXCEPTIONS:
        y += 11
        canvas.text(left + 3, y, f"and {len(rows) - PAGE_EXCEPTIONS} more on the workbook's Exceptions sheet", 7.5, True)
    y += 8
    canvas.line(left, y, right, y, 0.5)

    # The reconciliation.
    y += 16
    canvas.text(left, y, "Reconciliation", 10, True)
    for key, label in SUMMARY:
        y += 12
        bold = key in ("adjustedStatementBalance", "adjustedBookBalance", "difference")
        canvas.text(left + 3, y, label, 8.5, bold)
        canvas.text(left + 330, y, money_text(s[key]) if s[key] is not None else "", 8.5, bold, "right")
        if key in ("adjustedStatementBalance", "adjustedBookBalance"):
            canvas.line(left + 250, y - 9, left + 332, y - 9, 0.5)
    for check in report["checks"]:
        y += 12
        canvas.text(left + 3, y, fit(("Passed: " if check["passed"] else "FAILED: ") + check["label"], width - 6, 8),
                    8, not check["passed"])

    # What this pack did not check.
    y += 18
    canvas.text(left, y, "Not checked by this pack", 10, True)
    y += 3
    texts = [part for item in NOT_CHECKED for part in canvas.wrap("- " + item, width - 16, 8)]
    canvas.rect(left, y, width, 8 + 10 * len(texts), stroke=True)
    for part in texts:
        y += 10
        canvas.text(left + 8, y, part, 8)
    y += 14

    # Evidence from outside the company.
    y += 12
    canvas.text(left, y, "Evidence from outside the company", 10, True)
    shown = snap["imports"][:4]
    for item in shown:
        y += 11
        canvas.text(left + 3, y, f"Bank statement file, import {item['importId'][:8]}, {item['rows']} rows, "
                    f"SHA-256 {item['sha256']}", 7)
    if len(snap["imports"]) > len(shown):
        y += 11
        canvas.text(left + 3, y, f"and {len(snap['imports']) - len(shown)} more files on the workbook's Sources sheet", 7)
    y += 11
    canvas.text(left + 3, y, "Everything else (journals, links, periods) is the company's own books.", 7)

    # Sign-off.
    y += 22
    canvas.text(left, y, "Prepared by: SPK-01 spike script (no model called)", 8.5)
    canvas.text(left + 290, y, "Reviewed by: ______________________", 8.5)
    canvas.text(right, y, "Date: __________", 8.5, align="right")

    if y > 772 or canvas.page_count != 1:
        raise PackError("The evidence page no longer fits on one page.")
    canvas.line(left, 780, right, 780, 0.5)
    canvas.text(left, 792, f"Input snapshot SHA-256 {input_hash}", 6.5)
    canvas.text(left, 802, f"Workbook SHA-256 {workbook_hash}", 6.5)
    canvas.text(left, 812, f"Built by code from the books as of {report['asOf']}. The same books give the same bytes. "
                "Unaudited working paper.", 6.5)
    return canvas.to_bytes()


REPERFORM = (
    "Re-perform this reconciliation from the pack alone (SPK-01 measure 2; time yourself, 10 minutes or less)",
    "1. On the PDF, note the Difference, the two adjusted balances and the exceptions listed first.",
    ("2. Statement lines sheet: filter 'In books' = No and add the Amount column. It must equal 'Add statement lines "
    "not in the books'."),
    "3. Book entries sheet: add the whole Amount column. It must equal 'Balance per books'.",
    ("4. Book entries sheet: filter 'On statement' = No and add Amount. It must equal 'Add book entries not on the "
    "statement'."),
    ("5. Sources sheet: take the period closing balance and add the statement lines dated after the period's end "
    "(none when the period ends on the cut-off). It must equal 'Balance per bank statement'."),
    ("6. With a calculator: statement balance + book entries not on the statement, and book balance + statement "
    "lines not in the books. Subtract. You should reach the same Difference."),
    "7. Pick three lines marked 'Same date and amount' and confirm the journal named has the same date and amount.",
    "8. Write down your start and end time, the difference you reached, and anything you could not find in the pack.",
)
