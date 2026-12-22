"""The one-page PDF: the result, the exceptions first, the reconciliation, what was not checked, and the hashes."""
from __future__ import annotations

from decimal import Decimal

from services.evidence import PackError
from services.evidence.templates import bank_reconciliation as template
from services.routes.erp.pdf import PdfCanvas

PAGE_EXCEPTIONS = 12  # exceptions the page shows before it points at the workbook
PAGE_FILES = 4
LEFT, RIGHT, FLOOR = 40, 555, 772
WIDTH = RIGHT - LEFT


def money_text(value) -> str:
    amount = Decimal(value).quantize(Decimal("0.01"))
    text = f"{abs(amount):,.2f}"
    return f"({text})" if amount < 0 else text


class _Page:
    def __init__(self, title):
        self.canvas = PdfCanvas(title=title)
        self.replaced = False  # a character the built-in font cannot print was shown as "?"
        self.y = 50

    def write(self, x, text, size=8.0, *, room=None, bold=False, align="left"):
        text = " ".join(str(text).split())
        if room is not None and self.canvas.text_width(text, size, bold) > room:
            while text and self.canvas.text_width(text + "...", size, bold) > room:
                text = text[:-1]
            text += "..."
        try:
            text.encode("cp1252")
        except UnicodeEncodeError:
            self.replaced = True
        self.canvas.text(x, self.y, text, size, bold, align)

    def heading(self, text, gap):
        self.y += gap
        self.write(LEFT, text, 10, bold=True)

    def rule(self, gap, width=0.5):
        self.y += gap
        self.canvas.line(LEFT, self.y, RIGHT, self.y, width)


def render_page(snap, input_hash: str, workbook_hash: str) -> bytes:
    report, figures = snap["report"], snap["report"]["summary"]
    company = snap["company"].get("name") or ""
    page = _Page(f"Bank reconciliation evidence pack {company}".strip())
    canvas = page.canvas

    page.write(LEFT, company, 13, room=300, bold=True)
    page.write(RIGHT, template.TITLE, 11, bold=True, align="right")
    page.y += 14
    page.write(LEFT, f"{report['bankAccountName']} ({report['bankAccountRef']}), ledger {report['account']['code']} "
                     f"{report['account']['name']}", 8.5, room=WIDTH)
    page.y += 11
    page.write(LEFT, f"As of {report['asOf']}. Currency {report['currency']}. Statement balance from "
                     f"{template.statement_source(snap)[1]}", 8.5, room=WIDTH)
    page.rule(7, 1)

    _result(page, report, figures)
    _exceptions(page, template.exceptions(report))
    _reconciliation(page, report, figures)

    page.heading("Not checked by this pack", 18)
    page.y += 3
    texts = [part for item in template.NOT_CHECKED for part in canvas.wrap("- " + item, WIDTH - 16, 8)]
    canvas.rect(LEFT, page.y, WIDTH, 8 + 10 * len(texts))
    for part in texts:
        page.y += 10
        page.write(LEFT + 8, part)

    _outside(page, snap)
    _signatures(page, snap)
    if page.y > FLOOR or canvas.page_count != 1:
        raise PackError("The evidence page no longer fits on one page.")

    page.y = 774
    page.rule(0)
    for text in (f"Input snapshot SHA-256 {input_hash}", f"Workbook SHA-256 {workbook_hash}",
                 (f"Built by code from the books as of {report['asOf']}. No AI model was called. The same books give the "
                  "same bytes. Unaudited working paper.")):
        page.y += 10
        page.write(LEFT, text, 6.5)
    if page.replaced:
        page.y += 10
        page.write(LEFT, "Some characters cannot print on this page and show as ?. The workbook has them.", 6.5)
    return canvas.to_bytes()


def _result(page, report, figures):
    page.y += 8
    top = page.y
    page.canvas.rect(LEFT, top, WIDTH, 38, fill_gray=0.93, stroke=False)
    page.y = top + 17
    page.write(LEFT + 8, "Difference", 10, bold=True)
    difference = figures["difference"]
    if difference is None:
        shown, verdict = "not known", "Cannot be reconciled: no statement balance"
    else:
        shown = money_text(difference)
        verdict = "Reconciles" if difference == 0 else "Does not reconcile"
    passed = sum(1 for check in report["checks"] if check["passed"])
    page.write(LEFT + 150, shown, 14, bold=True, align="right")
    page.write(RIGHT - 8, f"{verdict}. Checks passed: {passed} of {len(report['checks'])}", 9, bold=True, align="right")
    page.y = top + 31
    page.write(LEFT + 8, f"Statement lines {figures['statementLines']}, in the books {figures['clearedLines']} "
               f"({figures['clearedByDateAndAmount']} by same date and amount), not in the books "
               f"{figures['statementLines'] - figures['clearedLines']}; book entries not on the statement "
               f"{len(report['bookOnly'])}")
    page.y = top + 38


def _exceptions(page, rows):
    page.heading(f"Exceptions ({len(rows)})", 14)
    page.y += 6
    page.canvas.rect(LEFT, page.y, WIDTH, 13, fill_gray=0.88, stroke=False)
    page.y += 9.5
    for x, name in ((LEFT + 3, "Side"), (LEFT + 124, "Date"), (LEFT + 180, "Description"), (LEFT + 394, "Reference")):
        page.write(x, name, 7.5, bold=True)
    page.write(RIGHT - 3, "Amount", 7.5, bold=True, align="right")
    page.y += 3.5
    if not rows:
        page.y += 11
        page.write(LEFT + 3, "No exceptions: every statement line is in the books and every entry is on the statement.")
    for side, when, description, reference, amount, _ in rows[:PAGE_EXCEPTIONS]:
        page.y += 11
        page.write(LEFT + 3, side, 7.5, room=118)
        page.write(LEFT + 124, when, 7.5)
        page.write(LEFT + 180, description, 7.5, room=208)
        page.write(LEFT + 394, reference, 7.5, room=60)
        page.write(RIGHT - 3, money_text(amount), 7.5, align="right")
    if len(rows) > PAGE_EXCEPTIONS:
        page.y += 11
        page.write(LEFT + 3, f"and {len(rows) - PAGE_EXCEPTIONS} more on the workbook's Exceptions sheet", 7.5, bold=True)
    page.rule(8)


def _reconciliation(page, report, figures):
    page.heading("Reconciliation", 16)
    for key, label in template.SUMMARY:
        page.y += 12
        bold = key in ("adjustedStatementBalance", "adjustedBookBalance", "difference")
        page.write(LEFT + 3, label, 8.5, bold=bold)
        page.write(LEFT + 330, "not known" if figures[key] is None else money_text(figures[key]), 8.5, bold=bold,
                   align="right")
        if key in ("adjustedStatementBalance", "adjustedBookBalance"):
            page.canvas.line(LEFT + 250, page.y - 9, LEFT + 332, page.y - 9)
    for check in report["checks"]:
        page.y += 12
        page.write(LEFT + 3, ("Passed: " if check["passed"] else "FAILED: ") + check["label"], room=WIDTH - 6,
                   bold=not check["passed"])


def _outside(page, snap):
    page.heading("Evidence from outside the company", 26)
    imports = snap["imports"]
    for item in imports[:PAGE_FILES]:
        page.y += 11
        page.write(LEFT + 3, f"Bank statement file, import {item['importId'][:8]}, {item['rows']} rows, SHA-256 "
                             f"{item['sha256']}", 7)
    if len(imports) > PAGE_FILES:
        page.y += 11
        page.write(LEFT + 3, f"and {len(imports) - PAGE_FILES} more files on the workbook's Basis sheet", 7)
    received = [d for d in snap["documents"] if d["outside"]]
    hidden = sum(not d["visible"] for d in received)
    page.y += 11
    page.write(LEFT + 3, f"{len(received)} supplier document{'' if len(received) == 1 else 's'} linked to these entries, "
               "as uploaded or emailed in" + (f"; {hidden} of them not shown to the person who asked" if hidden else "")
               + ". See the Sources sheet.", 7)
    page.y += 11
    page.write(LEFT + 3, "Everything else (journals, links, periods, the company's own documents) is the company's own "
                         "books.", 7)


def _signatures(page, snap):
    page.y += 20
    page.write(LEFT, "Prepared by: " + template.prepared_by(snap), 8.5, room=WIDTH, bold=True)
    page.y += 12
    page.write(LEFT, "Reviewed by: " + template.review_words(snap), 8.5, room=WIDTH, bold=True)
