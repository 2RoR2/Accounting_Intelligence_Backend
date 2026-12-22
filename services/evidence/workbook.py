"""The Excel working paper: every line, the exceptions, the source of each figure, and tie-outs as live formulas.

Text that came from a bank file or a document is always written as text, never as a formula. The saved bytes depend on
the input alone: no clock, no random name, and a fixed time on every entry of the zip.
"""
from __future__ import annotations

import re
import zipfile
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.drawing.image import Image as SheetImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from services.evidence import PackError
from services.evidence.templates import bank_reconciliation as template

MONEY_FORMAT = "#,##0.00;(#,##0.00)"
DATE_FORMAT = "yyyy-mm-dd"
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
HEADER_FILL = PatternFill("solid", fgColor="DCE6F1")
HIGHLIGHT = PatternFill("solid", fgColor="FFF2CC")  # exceptions and low scores, and nothing else
BOLD, WRAP = Font(bold=True), Alignment(wrap_text=True, vertical="top")
MAX_TEXT = 32_767       # Excel's limit for one cell
PICTURE_WIDTH = 620     # pixels on the sheet
ROW_PIXELS = 20         # the default row height
UNKNOWN = "Not known"
SUMMARY_HEADER = 5

PAGE_WORDS = {
    "limit": "not drawn: this pack draws a limited number of pages, exceptions and low scores first. Open it in the app",
    "unavailable": "not drawn: the original file could not be opened",
    "changed": "NOT DRAWN: the stored file is not the file that was read (its SHA-256 differs)",
    "unreadable": "not drawn: the original file could not be turned into a picture",
}


def _put(sheet, row, col, value, *, money=False, formula=False, bold=False, fill=None):
    cell = sheet.cell(row=row, column=col)
    if value is None:
        return cell
    if isinstance(value, str) and not formula:
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)[:MAX_TEXT]
        cell.data_type = "s"  # openpyxl reads a leading "=" as a formula and "#N/A" as an error; imported text is neither
    else:
        cell.value = value
    if money:
        cell.number_format = MONEY_FORMAT
    elif isinstance(value, date):
        cell.number_format = DATE_FORMAT
    if bold:
        cell.font = BOLD
    if fill is not None:
        cell.fill = fill
    return cell


def _table(sheet, headers, rows, *, money=(), widths=(), marked=()):
    """A header row and `rows`; `marked` holds the indexes of the rows to highlight."""
    marked = set(marked)
    for col, header in enumerate(headers, 1):
        _put(sheet, 1, col, header, bold=True, fill=HEADER_FILL)
    for index, values in enumerate(rows):
        for col, value in enumerate(values, 1):
            _put(sheet, index + 2, col, value, money=col in money, fill=HIGHLIGHT if index in marked else None)
    for col, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(col)].width = width
    sheet.freeze_panes = "A2"
    if rows:
        sheet.auto_filter.ref = sheet.dimensions


def render_workbook(snap, pages, input_hash: str) -> bytes:
    """`pages` are the source pages of `pack.draw_pages`, each with its status and, when drawn, its picture."""
    report, figures = snap["report"], template.figures(snap)
    book = Workbook()
    summary = book.active
    summary.title = "Summary"
    sheets = {name: book.create_sheet(name) for name in (
        "Exceptions", "Statement lines", "Book entries", "Checks", "Sources", "Source pages", "Basis", "Re-perform")}

    found = template.exceptions(report)
    _table(sheets["Exceptions"], ("Side", "Date", "Description", "Reference or source", "Amount",
                                  "Bank line or journal id"), found, money=(5,), widths=(28, 12, 40, 18, 14, 38),
           marked=range(len(found)))
    _lines(sheets["Statement lines"], snap)
    _entries(sheets["Book entries"], snap)
    _table(sheets["Checks"], ("Check", "Expected", "Actual", "Difference", "Passed"),
           [(c["label"], c["expected"], c["actual"], c["difference"], "Yes" if c["passed"] else "No")
            for c in report["checks"]], money=(2, 3, 4), widths=(70, 16, 16, 14, 8),
           marked=[n for n, c in enumerate(report["checks"]) if not c["passed"]])
    _sources(sheets["Sources"], snap)
    _source_pages(sheets["Source pages"], snap, pages)
    at = _basis(sheets["Basis"], snap, input_hash)
    results = _summary(summary, snap, figures, at)
    for row, text in enumerate(template.REPERFORM, 1):
        _put(sheets["Re-perform"], row, 1, text, bold=row == 1)
    sheets["Re-perform"].column_dimensions["A"].width = 130

    book.properties.creator = book.properties.lastModifiedBy = "AccordAI evidence pack"
    out = BytesIO()
    book.save(out)
    return _normalise_zip(out.getvalue(), report["asOf"], results)


def _lines(sheet, snap):
    rows = []
    for number, line in enumerate(snap["statementLines"], 1):
        rows.append((number, line["date"], line["description"], line["reference"], line["amount"], line["status"],
                     *template.line_words(line), line["id"], line["importId"], line["sourceRow"], line["fileSha256"]))
    _table(sheet, ("Row", "Date", "Description", "Reference", "Amount", "Bank page status", "In books",
                   "How it cleared", "Bank line id", "Import id", "Source row", "Statement file SHA-256"), rows,
           money=(5,), widths=(6, 12, 36, 16, 14, 14, 10, 60, 38, 38, 10, 66),
           marked=[n for n, line in enumerate(snap["statementLines"]) if line["cleared"] == "none"])


def _entries(sheet, snap):
    row_of = {line["id"]: line["sourceRow"] for line in snap["statementLines"]}
    rows = [(number, entry["date"], entry["description"], entry["sourceType"], entry["amount"],
             *template.entry_words(entry, row_of), entry["journalId"], entry["sourceId"])
            for number, entry in enumerate(snap["bookEntries"], 1)]
    _table(sheet, ("Row", "Date", "Description", "Source type", "Amount", "On statement", "Why", "Journal id",
                   "Source id"), rows, money=(5,), widths=(6, 12, 40, 16, 14, 13, 44, 38, 38),
           marked=[n for n, entry in enumerate(snap["bookEntries"]) if entry["state"] == "not-on-statement"])


def _sources(sheet, snap):
    """Where each figure was read: document, page and box. Every entry without a document says so."""
    rows, marked, explained = [], [], set()
    for doc in snap["documents"]:
        explained |= {link["journalId"] for link in doc["journals"]}
        journals = ", ".join(link["journalId"] for link in doc["journals"])
        used = "; ".join(f"{link['amount']:,.2f}" for link in doc["journals"] if link["amount"] is not None)
        head = (journals, used, doc["code"], doc["fileName"], "Outside" if doc["outside"] else "Company")
        if not doc["visible"] or not doc["figures"]:
            note = ("Not shown: the person who asked for this pack may not open this document" if not doc["visible"]
                    else "Nothing has been read from this document")
            rows.append((*head, *[None] * 7, note, doc["sha256"]))
            continue
        for figure in doc["figures"]:
            box, size, low = figure["box"], figure["pageSize"], template.is_low(figure)
            if low:
                marked.append(len(rows))
            notes = [] if box else ["No box was stored for this figure"]
            if figure["corrected"]:
                notes.append("A person corrected this value; the box shows what the page was read as")
            rows.append((*head, figure["label"], figure["value"], figure["readText"], figure["page"],
                         ", ".join(_plain(box[side]) for side in "ltrb") if box else None,
                         f"{_plain(size['width'])} x {_plain(size['height'])} {(figure['units'] or '').replace('_', ' ')}".strip()
                         if box else None,
                         figure["score"], "; ".join(notes) or None, doc["sha256"],
                         "No score" if figure["score"] is None else "Yes" if low else "No"))
    for typed in snap["typedDocuments"]:
        explained.add(typed["journalId"])
        rows.append((typed["journalId"], None, typed["number"], None, "Company", *[None] * 7,
                     f"A {typed['type'].replace('-', ' ')} typed in the app: there is no scanned page", None))
    for entry in snap["bookEntries"]:
        if entry["journalId"] not in explained:
            rows.append((entry["journalId"], None, None, None, "Company", *[None] * 7, _no_document(entry), None))
    _table(sheet, ("Journals", "Amounts used", "Document", "File name", "From", "Figure", "Value used", "Read as",
                   "Page", "Box (left, top, right, bottom)", "Page size", "Score", "Note", "File SHA-256", "Low score"),
           rows, widths=(40, 14, 18, 28, 10, 20, 26, 26, 6, 26, 24, 8, 60, 66, 10), marked=marked)


def _no_document(entry):
    if entry["state"] == "opening":
        return "Opening balance entered by hand: no source document is linked"
    if entry["sourceType"] == "reversal":
        return "Reversal of an earlier journal: see that journal"
    if entry["sourceType"] == "manual":
        return "Journal entered by hand: no source document is linked"
    return "No source document is linked to this journal"


def _plain(number):
    return f"{float(number):.1f}".removesuffix(".0")


def _source_pages(sheet, snap, pages):
    _put(sheet, 1, 1, "Source pages, with the box each figure was read from", bold=True)
    _put(sheet, 2, 1, "A blue outline marks a figure. Yellow marks a figure read with a low score "
                      f"(under {template.LOW_SCORE}).")
    codes = {doc["id"]: doc for doc in snap["documents"]}
    row = 4
    for item in pages:
        doc = codes[item["documentId"]]
        title = f"{doc['code']}, page {item['page']}"
        if item["status"] != "drawn":
            _put(sheet, row, 1, f"{title}: {PAGE_WORDS[item['status']]}")
            row += 2
            continue
        _put(sheet, row, 1, title, bold=True)
        _put(sheet, row + 1, 1, f"{doc['fileName']}   SHA-256 {doc['sha256']}")
        picture = SheetImage(BytesIO(item["image"]))
        scale = PICTURE_WIDTH / picture.width
        picture.width, picture.height = PICTURE_WIDTH, round(picture.height * scale)
        sheet.add_image(picture, f"A{row + 2}")
        row += 2 + picture.height // ROW_PIXELS + 2
    if not pages:
        _put(sheet, row, 1, "No page to draw: no linked document that this person may open has a stored box.")
    sheet.column_dimensions["A"].width = 100


def _basis(sheet, snap, input_hash):
    """What the pack stands on. Returns the cell of each label, for the summary's formulas."""
    report, period = snap["report"], snap["period"] or {}
    facts = [("Company", snap["company"].get("name") or ""),
             ("Registration number", snap["company"].get("registrationNumber") or ""),
             ("Bank account", f"{report['bankAccountName']} ({report['bankAccountRef']})"),
             ("Ledger account", f"{report['account']['code']} {report['account']['name']}"),
             ("As of", report["asOf"]),
             ("First statement line (reconciling items start here)", report["coverageFrom"]),
             ("Statement balance source", template.statement_source(snap)[1]),
             ("Reconciliation period id", period.get("id")),
             ("Period starts on", period.get("startsOn")),
             ("Period ends on", period.get("endsOn")),
             ("Period opening balance", period.get("openingBalance")),
             ("Period closing balance", period.get("closingBalance")),
             ("Prepared by", template.prepared_by(snap)),
             ("Review", template.review_words(snap)),
             ("AI models called", "None"),
             ("Input snapshot SHA-256", input_hash),
             ("Template", f"{snap['template']} version {snap['templateVersion']}")]
    facts += [(f"Statement file {n} SHA-256 (import {item['importId']}, {item['rows']} rows)", item["sha256"])
              for n, item in enumerate(snap["imports"], 1)]
    facts += [(f"Not checked {n}", text) for n, text in enumerate(template.NOT_CHECKED, 1)]
    at = {}
    for row, (label, value) in enumerate(facts, 1):
        _put(sheet, row, 1, label, bold=True)
        _put(sheet, row, 2, value, money=isinstance(value, Decimal))
        at[label] = f"Basis!B{row}"
    sheet.column_dimensions["A"].width = 60
    sheet.column_dimensions["B"].width = 90
    return at


def _summary(sheet, snap, figures, at):
    """The tie-outs as live formulas beside the report's figures. Returns {cell: result} to save with the formulas."""
    report = snap["report"]
    _put(sheet, 1, 1, "Bank reconciliation evidence pack", bold=True)
    _put(sheet, 2, 1, snap["company"].get("name") or "")
    _put(sheet, 3, 1, f"{report['bankAccountName']} ({report['bankAccountRef']}) as of {report['asOf']}, "
                      f"{report['currency']}")
    for col, text in enumerate(("Item", "Pack (live formula)", "Report figure", "Agrees", "Report key"), 1):
        _put(sheet, SUMMARY_HEADER, col, text, bold=True, fill=HEADER_FILL)
    rows = template.SUMMARY + template.COUNTS
    row_of = {key: SUMMARY_HEADER + 1 + n for n, (key, _) in enumerate(rows)}
    lines, entries = "'Statement lines'", "'Book entries'"
    kind, _ = template.statement_source(snap)
    # ROUND: a spreadsheet adds binary fractions, and 0.1 + 0.2 - 0.3 is not nothing there.
    formulas = {
        "statementBalance": {
            "period-closing": f"=ROUND({at['Period closing balance']}+SUMIFS({lines}!E:E,{lines}!B:B,"
                              f"\">\"&{at['Period ends on']}),2)",
            "period-opening": f"=ROUND({at['Period opening balance']}+SUMIFS({lines}!E:E,{lines}!B:B,"
                              f"\">=\"&{at['Period starts on']}),2)"}.get(kind),
        "bookOnlyTotal": f"=ROUND(SUMIFS({entries}!E:E,{entries}!F:F,\"No\"),2)",
        "adjustedStatementBalance": f"=ROUND(B{row_of['statementBalance']}+B{row_of['bookOnlyTotal']},2)",
        "bookBalance": f"=ROUND(SUM({entries}!E:E),2)",
        "statementOnlyTotal": f"=ROUND(SUMIFS({lines}!E:E,{lines}!G:G,\"No\"),2)",
        "adjustedBookBalance": f"=ROUND(B{row_of['bookBalance']}+B{row_of['statementOnlyTotal']},2)",
        "difference": f"=ROUND(B{row_of['adjustedStatementBalance']}-B{row_of['adjustedBookBalance']},2)",
        "statementLines": f"=COUNT({lines}!E:E)",
        "clearedLines": f"=COUNTIFS({lines}!G:G,\"Yes\")",
        "clearedByDateAndAmount": f"=COUNTIFS({lines}!H:H,\"Same date and amount*\")",
    }
    results = {}
    for key, label in rows:
        row, money, bold = row_of[key], (key, label) in template.SUMMARY, key == "difference"
        _put(sheet, row, 1, label, bold=bold)
        _put(sheet, row, 5, key)
        if figures[key] is None:
            _put(sheet, row, 2, UNKNOWN, bold=bold)
            continue
        _put(sheet, row, 2, formulas[key], formula=True, money=money, bold=bold)
        _put(sheet, row, 3, report["summary"][key], money=money)
        _put(sheet, row, 4, f"=B{row}=C{row}", formula=True)
        results[f"B{row}"], results[f"D{row}"] = figures[key], True  # `template.figures` has checked they agree
    _put(sheet, row_of[rows[-1][0]] + 2, 1, report["note"]).alignment = WRAP
    for col, width in zip("ABCDE", (60, 22, 18, 9, 26)):
        sheet.column_dimensions[col].width = width
    return results


def _with_results(xml: str, results) -> str:
    """Save each formula's result beside it, for viewers that do not recalculate. Excel works them out again on open."""
    for cell, value in results.items():
        kind, text = (' t="b"', "1") if value is True else ("", str(value))
        xml, count = re.subn(rf'<c r="{cell}"([^>]*?)(?: t="[a-z]+")?><f>(.*?)</f><v\s*(?:/>|></v>)',
                             rf'<c r="{cell}"\g<1>{kind}><f>\g<2></f><v>{text}</v>', xml)
        if count != 1:
            raise PackError(f"The workbook has no formula at Summary!{cell}.")
    return xml


def _normalise_zip(content: bytes, as_of: date, results) -> bytes:
    """Same input, same bytes: fixed entry times, and the cut-off date in place of the time of saving."""
    stamp = f"{datetime.combine(as_of, datetime.min.time()).isoformat()}Z"
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(content)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "docProps/core.xml":
                text = data.decode("utf-8")
                for tag in ("dcterms:created", "dcterms:modified"):
                    text = re.sub(rf"(<{tag}[^>]*>)[^<]*(</{tag}>)", rf"\g<1>{stamp}\g<2>", text)
                data = text.encode("utf-8")
            elif item.filename == "xl/worksheets/sheet1.xml":
                data = _with_results(data.decode("utf-8"), results).encode("utf-8")
            info = zipfile.ZipInfo(item.filename, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            info.create_system = 0  # the same on Windows and Linux
            target.writestr(info, data)
    return out.getvalue()
