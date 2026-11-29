"""Accountant-grade exports shared by every report: one Excel writer and one PDF template.

Excel (the working-paper format): a title block (company, report, period, currency, generated date and user), a bold
filled header row frozen in place, column widths that fit the figures, amounts as numbers in `#,##0.00;(#,##0.00)`,
percentages as `0.0%`, account codes kept as text without Excel's "number stored as text" warning, bold totals with a
top rule (and a double bottom rule on grand totals), the report's checks on a "Checks" sheet, and print setup (A4, fit
to width, header row repeated). The Monthly Accounting Pack keeps its compact layout (title row, note row, header) so
the people and tests that read it by position still can, with the same cell formatting.

PDF (to send to the owner, client or auditor): letterhead from the company settings, title, period, currency, an
"Unaudited management report" note, the table with right-aligned amounts and negatives in parentheses, single and
double rules on totals, the checks, a Prepared / Reviewed / Approved sign-off block, and "Page x of y" with the
generated date and user on every page. Landscape when the table has more than six numeric columns. It uses the
dependency-free writer in services/routes/erp/pdf.py.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from services.routes.erp.pdf import PdfCanvas

MONEY_FORMAT = "#,##0.00;(#,##0.00)"
PERCENT_FORMAT = "0.0%"
COUNT_FORMAT = "#,##0"
DATE_FORMAT = "yyyy-mm-dd"
UNAUDITED = "Unaudited management report"
MALAYSIA = timezone(timedelta(hours=8))  # Malaysia keeps UTC+8 all year

HEADER_FILL = PatternFill("solid", fgColor="DCE6F1")
THIN = Side(style="thin", color="000000")
DOUBLE = Side(style="double", color="000000")
GRAND_LABELS = {"total", "net profit", "total liabilities and equity", "difference", "closing cash and bank balance",
                "adjusted book balance", "adjusted statement balance", "total assets"}
TOTAL_PREFIXES = ("total", "net profit", "net movement", "subtotal", "closing", "adjusted", "difference")


@dataclass
class ExportMeta:
    """Who and what an export is for: printed in the title block, the PDF letterhead and the page footers."""
    company: dict
    currency: str = "MYR"
    generated_by: str = ""
    generated_at: datetime = field(default_factory=lambda: datetime.now(MALAYSIA))

    @property
    def company_name(self):
        return self.company.get("name") or ""

    def generated(self):
        when = self.generated_at.astimezone(MALAYSIA).strftime("%d %b %Y %H:%M")
        return f"Generated {when}" + (f" by {self.generated_by}" if self.generated_by else "")


# ---------------------------------------------------------------- shared cell rules

def is_percent_column(header):
    return "%" in str(header)


def row_role(row):
    """'grand', 'total' or None, from the label in the row's first three cells ("Total sales", "Net profit")."""
    for value in row[:3]:
        if isinstance(value, str) and value.strip():
            label = value.strip().lower()
            if label in GRAND_LABELS or label.startswith("total ("):
                return "grand"
            if label.startswith(TOTAL_PREFIXES):
                return "total"
    return None


@dataclass
class Layout:
    """A sheet as it is printed: the rows and, for each, its role ('heading', 'account', 'total', 'grand' or None)."""
    name: str
    dates: str
    headers: tuple
    rows: list
    note: str | None
    roles: list


def management_layout(sheet):
    """The management-accounts layout for statements whose first column is "Section" (profit and loss, balance sheet,
    comparative P&L): a bold heading row per section, the accounts under it without the repeated section name, then
    the section total. Figures and totals are the same rows; other sheets keep their rows."""
    roles = [row_role(row) for row in sheet.rows]
    if not sheet.headers or str(sheet.headers[0]).strip().lower() != "section":
        return Layout(sheet.name, sheet.dates, tuple(sheet.headers), list(sheet.rows), sheet.note, roles)
    width = len(sheet.headers) - 1
    rows, out_roles, current = [], [], None
    for row in sheet.rows:
        section, rest = row[0], tuple(row[1:])
        role = row_role(rest)
        if section and section != current:
            current = section
            if role is None:  # a section with accounts: its heading comes first
                rows.append((section,) + (None,) * (width - 1))
                out_roles.append("heading")
        elif not section:
            current = None
        rows.append(rest)
        out_roles.append(role or ("account" if section else None))
    return Layout(sheet.name, sheet.dates, tuple(sheet.headers[1:]), rows, sheet.note, out_roles)


def numeric_columns(sheet):
    """Columns holding figures: any amount, count or percentage in them, or a percentage header (a change % column
    can be empty when the earlier period had nothing)."""
    return [is_percent_column(sheet.headers[i]) or any(isinstance(row[i], (Decimal, float, int)) and not isinstance(row[i], bool)
                                                       for row in sheet.rows if i < len(row))
            for i in range(len(sheet.headers))]


def money_text(value):
    """1,234.56 and (1,234.56): the accountant's way of showing a negative."""
    amount = Decimal(value).quantize(Decimal("0.01"))
    text = f"{abs(amount):,.2f}"
    return f"({text})" if amount < 0 else text


def cell_text(value, header=""):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, Decimal):
        return money_text(value)
    if isinstance(value, float):
        return f"{value:.1f}%" if is_percent_column(header) else f"{value:,.1f}"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return str(value)


def _sheet_title(name, used):
    title = re.sub(r"[\\/*?:\[\]]", " ", name).strip()[:31] or "Report"
    base, n = title, 2
    while title in used:
        suffix = f" ({n})"
        title, n = base[:31 - len(suffix)] + suffix, n + 1
    used.add(title)
    return title


# ---------------------------------------------------------------- Excel

class _SheetWriter:
    """Writes one sheet and keeps count of its rows itself (it never asks openpyxl for max_row)."""

    def __init__(self, ws, columns):
        self.ws = ws
        self.columns = columns
        self.row = 0
        self.widths = [8] * columns

    def put(self, column, value, *, number_format=None, font=None, as_date=False):
        cell = self.ws.cell(self.row, column + 1)
        if isinstance(value, datetime):
            value = value.isoformat(timespec="minutes")
        elif isinstance(value, date) and not as_date:
            value = value.isoformat()
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"
        if number_format:
            cell.number_format = number_format
        if font:
            cell.font = font
        return cell

    def measure(self, column, text, cap=60):
        if column < self.columns:
            self.widths[column] = max(self.widths[column], min(cap, len(text) + 2))


def _write_table(writer, sheet, *, real_dates):
    numeric = numeric_columns(sheet)
    roles = getattr(sheet, "roles", None) or [row_role(row) for row in sheet.rows]
    writer.row += 1
    header_row = writer.row
    for i, header in enumerate(sheet.headers):
        cell = writer.put(i, header, font=Font(bold=True))
        cell.fill = HEADER_FILL
        cell.border = Border(bottom=THIN)
        cell.alignment = Alignment(horizontal="right" if numeric[i] else "left", vertical="center")
        writer.measure(i, str(header), cap=40)
    for row, role in zip(sheet.rows, roles):
        writer.row += 1
        if role == "heading":  # the section name, bold, running across the empty cells beside it
            writer.put(0, row[0], font=Font(bold=True))
            continue
        for i, value in enumerate(row):
            header = sheet.headers[i] if i < len(sheet.headers) else ""
            number_format = None
            if isinstance(value, Decimal):
                number_format = MONEY_FORMAT
            elif isinstance(value, float):
                value, number_format = (value / 100, PERCENT_FORMAT) if is_percent_column(header) else (value, "0.0")
            elif isinstance(value, int) and not isinstance(value, bool):
                number_format = COUNT_FORMAT
            elif isinstance(value, date) and not isinstance(value, datetime) and real_dates:
                number_format = DATE_FORMAT
            cell = writer.put(i, value, number_format=number_format, as_date=real_dates,
                              font=Font(bold=True) if role in ("total", "grand") else None)
            if role == "account" and i > 0 and not numeric[i] and value is not None:
                cell.alignment = Alignment(indent=1)
            if role in ("total", "grand") and i < len(numeric) and numeric[i] and row[i] is not None:
                cell.border = Border(top=THIN, bottom=DOUBLE if role == "grand" else None)
            writer.measure(i, cell_text(row[i], header))
    return header_row


def _footer_text(text, limit):
    """Header/footer text for Excel: '&' starts a field code there, so it is doubled; long parts are shortened."""
    text = str(text or "")
    if len(text) > limit:
        text = text[:limit - 3].rstrip() + "..."
    return text.replace("&", "&&")


def _finish_sheet(writer, sheet, header_row, meta, report_title, *, landscape=None, period=None):
    ws = writer.ws
    for i, width in enumerate(writer.widths):
        ws.column_dimensions[get_column_letter(i + 1)].width = width
    ws.freeze_panes = f"A{header_row + 1}"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    wide = sum(numeric_columns(sheet)) > 6 if landscape is None else landscape
    ws.page_setup.orientation = "landscape" if wide else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{header_row}:{header_row}"
    ws.page_margins.left = ws.page_margins.right = 0.5
    # Everything on the left in two short lines, the page number on the right, nothing in the centre (a centre footer
    # overlaps a long left one in Excel's print preview).
    first = " | ".join(_footer_text(part, limit) for part, limit in (
        (meta.company_name if meta else "", 40), (report_title, 40), (period or sheet.dates, 40)) if part)
    second = f"{_footer_text(meta.generated(), 60)} | {UNAUDITED}" if meta else UNAUDITED
    ws.oddFooter.left.text = f"{first}\n{second}"
    ws.oddFooter.left.size = 8
    ws.oddFooter.center.text = None
    ws.oddFooter.right.text = "Page &P of &N"
    ws.oddFooter.right.size = 8
    return f"A1:{get_column_letter(max(1, len(sheet.headers)))}{max(1, writer.row)}"


def _ignore_numbers_as_text(content, ranges):
    """Tell Excel that numbers kept as text (account codes, document numbers) are meant to be text: no green
    triangles. openpyxl 3.1 cannot write <ignoredErrors>, so it is added to each sheet's XML, in schema order."""
    source = zipfile.ZipFile(BytesIO(content))
    output = BytesIO()
    later = ("<drawing", "<legacyDrawing", "<picture", "<oleObjects", "<controls", "<webPublishItems",
             "<tableParts", "<extLst", "</worksheet>")
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            match = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            if match and int(match.group(1)) <= len(ranges):
                xml = data.decode("utf-8")
                at = min(found for found in (xml.find(tag) for tag in later) if found >= 0)
                block = (f'<ignoredErrors><ignoredError sqref="{ranges[int(match.group(1)) - 1]}" '
                         'numberStoredAsText="1"/></ignoredErrors>')
                data = (xml[:at] + block + xml[at:]).encode("utf-8")
            target.writestr(item, data)
    return output.getvalue()


def xlsx_report(meta, sheet, checks=(), *, title=None, period=None):
    """One report as a workbook: the report sheet (named after the report) and, when it has any, a Checks sheet."""
    workbook = Workbook()
    ws = workbook.active
    used = set()
    report_title = title or sheet.name
    ws.title = _sheet_title(report_title, used)
    period = period or sheet.dates
    sheet = management_layout(sheet)
    writer = _SheetWriter(ws, max(1, len(sheet.headers)))
    registration = meta.company.get("registrationNumber")
    lines = [(meta.company_name + (f" ({registration})" if registration else ""), Font(bold=True, size=14)),
             (report_title, Font(bold=True, size=12)),
             (f"{period} | Currency: {meta.currency}", None),
             (f"{meta.generated()} | {UNAUDITED}", Font(italic=True, color="555555")),
             (sheet.note or "", Font(italic=True, color="555555"))]
    for text, font in lines:
        writer.row += 1
        if text:
            writer.put(0, text, font=font)
    header_row = _write_table(writer, sheet, real_dates=True)
    ranges = [_finish_sheet(writer, sheet, header_row, meta, report_title, period=period)]
    if checks:
        _checks_sheet(workbook, meta, checks, used, report_title, ranges, period)
    output = BytesIO()
    workbook.save(output)
    return _ignore_numbers_as_text(output.getvalue(), ranges)


def _checks_sheet(workbook, meta, checks, used, report_title, ranges, period=None):
    from services.routes.reporting.financial import Sheet

    rows = [(check["label"], "Pass" if check["passed"] else "Needs a look", check["expected"], check["actual"],
             check["difference"]) for check in checks]
    sheet = Sheet("Checks", "", ("Check", "Result", "Expected", "Shown", "Difference"), rows)
    ws = workbook.create_sheet(_sheet_title("Checks", used))
    writer = _SheetWriter(ws, 5)
    for text, font in ((f"{report_title}: how the figures tie out", Font(bold=True, size=12)),
                       ("Each check compares two figures that must agree.", Font(italic=True, color="555555"))):
        writer.row += 1
        writer.put(0, text, font=font)
    header_row = _write_table(writer, sheet, real_dates=True)
    ranges.append(_finish_sheet(writer, sheet, header_row, meta, f"{report_title} - checks", landscape=False,
                                period=period))


def xlsx_pack(company_name, sheets, meta=None):
    """Several sheets in the compact pack layout: row 1 "Company | Sheet | dates", the note row when there is one,
    then the header and the rows. Same cell formatting as single reports; dates stay ISO text as before."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    used, ranges = set(), []
    for data in sheets:
        ws = workbook.create_sheet(_sheet_title(data.name, used))
        writer = _SheetWriter(ws, max(1, len(data.headers)))
        writer.row += 1
        writer.put(0, f"{company_name} | {data.name} | {data.dates}", font=Font(bold=True))
        if data.note:
            writer.row += 1
            writer.put(0, data.note, font=Font(italic=True, color="555555"))
        header_row = _write_table(writer, data, real_dates=False)
        ranges.append(_finish_sheet(writer, data, header_row, meta, data.name))
    output = BytesIO()
    workbook.save(output)
    return _ignore_numbers_as_text(output.getvalue(), ranges)


# ---------------------------------------------------------------- PDF

PORTRAIT = (595, 842)
LANDSCAPE = (842, 595)
MARGIN = 36
FOOTER = 52
ROW = 14


def _column_widths(canvas, headers, texts, numeric, content):
    natural = []
    for i, header in enumerate(headers):
        longest = max([canvas.text_width(row[i], 8) for row in texts] + [canvas.text_width(header, 7.5, True)])
        natural.append(min(longest, 110 if numeric[i] else 260) + 10)
    if sum(natural) > content:  # squeeze the text columns first
        fixed = sum(w for w, n in zip(natural, numeric) if n)
        flexible = sum(w for w, n in zip(natural, numeric) if not n) or 1
        room = max(content - fixed, content * 0.3)
        natural = [w if n else w * room / flexible for w, n in zip(natural, numeric)]
    if sum(natural) > content:
        return [w * content / sum(natural) for w in natural]
    text_columns = [i for i, n in enumerate(numeric) if not n] or [0]
    widest = max(text_columns, key=lambda i: natural[i])
    natural[widest] += content - sum(natural)  # spare room goes to the widest text column (the account names)
    return natural


def pdf_report(meta, sheet, checks=(), *, title=None, period=None):
    """One report on the shared PDF template (see the module docstring)."""
    title = title or sheet.name
    period = period or sheet.dates
    sheet = management_layout(sheet)
    numeric = numeric_columns(sheet)
    width, height = LANDSCAPE if sum(numeric) > 6 else PORTRAIT
    canvas = PdfCanvas(title=f"{title} {meta.company_name}".strip(), page_width=width, page_height=height)
    left, right, bottom = MARGIN, width - MARGIN, height - FOOTER
    content = right - left
    headers = [str(h) for h in sheet.headers]
    texts = [[cell_text(row[i] if i < len(row) else None, headers[i]) for i in range(len(headers))] for row in sheet.rows]
    # Section headings run across the row, so they do not widen the first column.
    widths = _column_widths(canvas, headers, [t for t, role in zip(texts, sheet.roles) if role != "heading"] or [[""] * len(headers)],
                            numeric, content)
    state = {"y": 0.0}

    def fit(text, cell_width, size, bold=False):
        while size > 6 and canvas.text_width(text, size, bold) > cell_width - 6:
            size -= 0.5
        while text and canvas.text_width(text, size, bold) > cell_width - 6:
            text = text[:-2] + "." if len(text) > 2 else ""
        return text, size

    # Long headers ("Previous: October 2026, same days (1-29 Oct)") wrap onto up to three lines instead of being cut.
    header_lines = [canvas.wrap(header, widths[i] - 6, 7.5, True)[:3] or [""] for i, header in enumerate(headers)]
    header_height = 6 + 9 * max(len(lines) for lines in header_lines)

    def header_row():
        canvas.rect(left, state["y"], content, header_height, fill_gray=0.88, stroke=False)
        x = left
        for i, lines in enumerate(header_lines):
            for n, line in enumerate(lines):
                text, size = fit(line, widths[i], 7.5, True)
                baseline = state["y"] + 10 + 9 * n
                if numeric[i]:
                    canvas.text(x + widths[i] - 3, baseline, text, size, True, "right")
                else:
                    canvas.text(x + 3, baseline, text, size, True)
            x += widths[i]
        state["y"] += header_height
        canvas.line(left, state["y"], right, state["y"], 0.75)

    def ensure(space, table=True):
        if state["y"] + space <= bottom:
            return
        canvas.new_page()
        state["y"] = MARGIN + 10
        canvas.text(left, state["y"], f"{meta.company_name} - {title} (continued)", 9, True)
        canvas.text(right, state["y"], period, 8, align="right")
        state["y"] += 10
        if table:
            header_row()

    # Letterhead and title block.
    state["y"] = MARGIN + 12
    canvas.text(left, state["y"], meta.company_name, 14, True)
    canvas.text(right, state["y"], title, 14, True, "right")
    registration = meta.company.get("registrationNumber")
    address = [line for line in str(meta.company.get("address") or "").splitlines() if line.strip()][:3]
    reach = " | ".join(x for x in (meta.company.get("phone"), meta.company.get("email")) if x)
    details = [d for d in (registration and f"Registration no. {registration}", *address, reach) if d]
    left_y = right_y = state["y"]
    for text in details[:5]:
        left_y += 10
        canvas.text(left, left_y, text, 8)
    for text in (period, f"Currency: {meta.currency}", UNAUDITED):
        right_y += 11
        canvas.text(right, right_y, text, 8.5, text == UNAUDITED, "right")
    state["y"] = max(left_y, right_y) + 8
    canvas.line(left, state["y"], right, state["y"], 1)
    state["y"] += 6
    if sheet.note:
        for part in canvas.wrap(sheet.note, content, 8):
            state["y"] += 10
            canvas.text(left, state["y"], part, 8)
        state["y"] += 6
    header_row()
    if not sheet.rows:
        state["y"] += ROW
        canvas.text(left + 3, state["y"] - 3, "Nothing to report for this period.", 8.5)
    for values, row, role in zip(texts, sheet.rows, sheet.roles):
        if role == "heading":
            ensure(ROW * 2 + 4)  # keep a heading with its first account
            state["y"] += 3
            canvas.text(left + 3, state["y"] + 10, str(row[0]), 8.5, True)
            state["y"] += ROW
            continue
        ensure(ROW + 4)
        bold = role in ("total", "grand")
        x = left
        for i, text in enumerate(values):
            indent = 8 if role == "account" and i > 0 and not numeric[i] else 0
            shown, size = fit(text, widths[i] - indent, 8, bold)
            if numeric[i]:
                canvas.text(x + widths[i] - 3, state["y"] + 10, shown, size, bold, "right")
                if bold and text:
                    canvas.line(x + 4, state["y"] + 1, x + widths[i] - 2, state["y"] + 1, 0.6)
                    if role == "grand":
                        canvas.line(x + 4, state["y"] + ROW, x + widths[i] - 2, state["y"] + ROW, 0.5)
                        canvas.line(x + 4, state["y"] + ROW + 2, x + widths[i] - 2, state["y"] + ROW + 2, 0.5)
            else:
                canvas.text(x + 3 + indent, state["y"] + 10, shown, size, bold)
            x += widths[i]
        state["y"] += ROW + (3 if role == "grand" else 0)
        if not bold:
            canvas.line(left, state["y"], right, state["y"], 0.2)

    # The checks, then the sign-off block.
    if checks:
        ensure(30, table=False)
        state["y"] += 16
        canvas.text(left, state["y"], "Checks: how the figures tie out", 9.5, True)
        for check in checks:
            line = (f"{'Pass' if check['passed'] else 'Needs a look'}: {check['label']} (expected "
                    f"{cell_text(check['expected'])}, shown {cell_text(check['actual'])})")
            for part in canvas.wrap(line, content, 8):
                ensure(12, table=False)
                state["y"] += 11
                canvas.text(left, state["y"], part, 8, not check["passed"])
    ensure(100, table=False)
    state["y"] += 26
    canvas.text(left, state["y"], "Sign-off", 9.5, True)
    state["y"] += 8
    box = content / 3
    today = meta.generated_at.astimezone(MALAYSIA).strftime("%d %b %Y")
    for i, (label, name, when) in enumerate((("Prepared by", meta.generated_by, today), ("Reviewed by", "", ""),
                                             ("Approved by", "", ""))):
        x = left + i * box
        canvas.text(x, state["y"] + 12, label, 8.5, True)
        canvas.line(x, state["y"] + 40, x + box - 18, state["y"] + 40, 0.5)
        canvas.text(x, state["y"] + 50, f"Name: {name}", 8)
        canvas.line(x, state["y"] + 66, x + box - 18, state["y"] + 66, 0.5)
        canvas.text(x, state["y"] + 76, f"Date: {when}", 8)

    total = canvas.page_count
    for index in range(total):
        canvas.set_page(index)
        canvas.line(left, height - FOOTER + 14, right, height - FOOTER + 14, 0.5)
        canvas.text(left, height - FOOTER + 26, f"{meta.company_name} | {title} | {period}", 7.5)
        canvas.text(left, height - FOOTER + 36, f"{meta.generated()} | {UNAUDITED}", 7.5)
        canvas.text(right, height - FOOTER + 26, f"Page {index + 1} of {total}", 7.5, align="right")
    return canvas.to_bytes()
