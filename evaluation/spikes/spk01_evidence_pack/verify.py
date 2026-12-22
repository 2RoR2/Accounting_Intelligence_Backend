"""SPK-01 measure 1, by code: every figure in the pack equals the reconciliation report's figure.

Nothing here trusts the pack builder. The workbook is opened from its bytes and its live formulas are worked out by
the small evaluator below (the formulas pack.py writes: + - = &, SUM, SUMIFS, COUNT, COUNTIFS over cell and
whole-column ranges). The page is read back from the PDF's content stream: every text run with its position, grouped
into rows. Each figure is then compared with the report dict that `report_pack.bank_reconciliation` returned.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string
from pack import (
    COUNTS,
    PAGE_EXCEPTIONS,
    SUMMARY,
    canonical,
    exceptions,
    money_text,
    sha256,
)

CENT = Decimal("0.01")


# ---------------------------------------------------------------- a small formula evaluator

TOKEN = re.compile(r"""\s*(?:
    (?P<str>"[^"]*")
  | (?P<func>[A-Z]+)\(
  | (?P<ref>(?:(?:'[^']+'|[A-Za-z_]\w*)!)?(?:\$?[A-Z]+:\$?[A-Z]+|\$?[A-Z]+\$?\d+(?::\$?[A-Z]+\$?\d+)?))
  | (?P<num>\d+(?:\.\d+)?)
  | (?P<op>[-+&=,()])
)""", re.VERBOSE)
CELL = re.compile(r"\$?([A-Z]+)\$?(\d*)")


@dataclass(frozen=True)
class Range:
    sheet: str
    col1: int
    row1: int | None
    col2: int
    row2: int | None


class FormulaError(Exception):
    pass


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    return None


def _day(value):
    if isinstance(value, datetime):
        return value.date()
    return value


class Evaluator:
    def __init__(self, workbook):
        self.wb = workbook
        self.memo = {}

    def cell(self, sheet, col, row):
        key = (sheet, col, row)
        if key not in self.memo:
            self.memo[key] = None  # a cycle reads as empty
            value = self.wb[sheet].cell(row=row, column=col).value
            if isinstance(value, str) and value.startswith("="):
                value = _Formula(self, sheet, value[1:]).run()
            self.memo[key] = value
        return self.memo[key]

    def values(self, rng):
        ws = self.wb[rng.sheet]
        first, last = (rng.row1, rng.row2) if rng.row1 is not None else (1, ws.max_row)
        for col in range(rng.col1, rng.col2 + 1):
            for row in range(first, last + 1):
                yield self.cell(rng.sheet, col, row)


class _Formula:
    """Recursive descent over one formula's tokens."""

    def __init__(self, ev, sheet, text):
        self.ev, self.sheet, self.text = ev, sheet, text
        self.tokens = [m for m in TOKEN.finditer(text) if m.group(0).strip()]
        if "".join(m.group(0) for m in self.tokens).replace(" ", "") != text.replace(" ", ""):
            raise FormulaError(f"cannot read formula ={text}")
        self.at = 0

    def run(self):
        left = self.concat()
        if self.peek("="):
            self.take()
            left = _same(left, self.concat())
        if self.at != len(self.tokens):
            raise FormulaError(f"trailing text in ={self.text}")
        return left

    def peek(self, op):
        if self.at >= len(self.tokens):
            return None
        m = self.tokens[self.at]
        return m if m.group("op") == op else None

    def take(self):
        m = self.tokens[self.at]
        self.at += 1
        return m

    def concat(self):
        left = self.add()
        while self.peek("&"):
            self.take()
            left = _join(left, self.add())
        return left

    def add(self):
        left = self.atom()
        while self.peek("+") or self.peek("-"):
            op = self.take().group("op")
            right = self.atom()
            a, b = _number(left) or Decimal(0), _number(right) or Decimal(0)
            left = a + b if op == "+" else a - b
        return left

    def atom(self):
        m = self.take()
        if m.group("num"):
            return Decimal(m.group("num"))
        if m.group("str"):
            return m.group("str")[1:-1]
        if m.group("op") == "-":
            return -(_number(self.atom()) or Decimal(0))
        if m.group("op") == "(":
            value = self.concat()
            self.take()
            return value
        if m.group("ref"):
            return self.ref(m.group("ref"))
        if m.group("func"):
            args = []
            while not self.peek(")"):
                args.append(self.concat())
                if self.peek(","):
                    self.take()
            self.take()
            return self.call(m.group("func"), args)
        raise FormulaError(f"unexpected {m.group(0)!r} in ={self.text}")

    def ref(self, text):
        sheet = self.sheet
        if "!" in text:
            sheet, text = text.rsplit("!", 1)
            sheet = sheet.strip("'")
        parts = text.split(":")
        (c1, r1), (c2, r2) = [CELL.fullmatch(p).groups() for p in (parts[0], parts[-1])]
        col1, col2 = column_index_from_string(c1), column_index_from_string(c2)
        if len(parts) == 1:
            return self.ev.cell(sheet, col1, int(r1))
        return Range(sheet, col1, int(r1) if r1 else None, col2, int(r2) if r2 else None)

    def call(self, name, args):
        values = self.ev.values
        if name == "SUM":
            return sum((n for n in map(_number, values(args[0])) if n is not None), Decimal(0))
        if name == "COUNT":
            return Decimal(sum(1 for v in values(args[0]) if _number(v) is not None))
        if name == "SUMIFS":
            total = Decimal(0)
            for amount, tested in zip(values(args[0]), values(args[1])):
                if _number(amount) is not None and _meets(tested, args[2]):
                    total += _number(amount)
            return total
        if name == "COUNTIFS":
            return Decimal(sum(1 for tested in values(args[0]) if _meets(tested, args[1])))
        raise FormulaError(f"function {name} is not supported")


def _join(left, right):
    if isinstance(left, str) and left in (">", ">=", "<", "<=", "=", "<>") and not isinstance(right, str):
        return (left, right)
    return f"{left}{right}"


def _same(a, b):
    na, nb = _number(a), _number(b)
    if na is not None and nb is not None:
        return na == nb
    return _day(a) == _day(b)


def _meets(value, criterion):
    if isinstance(criterion, tuple):
        op, target = criterion
    else:
        found = re.match(r"(>=|<=|<>|>|<|=)?(.*)", str(criterion))
        op, target = found.group(1), found.group(2)
        if op is None:
            if isinstance(value, str):
                return fnmatch.fnmatchcase(value.lower(), target.lower())
            try:
                return _number(value) is not None and _number(value) == Decimal(target)
            except ArithmeticError:
                return False
    value, target = _day(value), _day(target)
    if isinstance(target, date) != isinstance(value, date):
        return False
    if not isinstance(target, date):
        value, target = _number(value), _number(target)
        if value is None or target is None:
            return False
    return {">": value > target, ">=": value >= target, "<": value < target, "<=": value <= target,
            "=": value == target, "<>": value != target}[op]


# ---------------------------------------------------------------- reading the page back

RUN = re.compile(rb"BT /F(\d) ([\d.]+) Tf (-?[\d.]+) (-?[\d.]+) Td \(((?:\\.|[^\\)])*)\) Tj ET")


def _unescape(raw: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] == 0x5C:
            octal = re.match(rb"[0-7]{3}", raw[i + 1:i + 4])
            if octal:
                out.append(int(octal.group(0), 8))
                i += 4
                continue
            out.append(raw[i + 1])
            i += 2
            continue
        out.append(raw[i])
        i += 1
    return out.decode("cp1252")


def page_rows(pdf: bytes):
    """Text runs of page 1 as rows (top to bottom), each a list of (x, text, bold), left to right."""
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(pdf))
    if len(reader.pages) != 1:
        raise AssertionError(f"the pack page has {len(reader.pages)} pages")
    content = reader.pages[0].get_contents().get_data()
    rows = {}
    for font, _size, x, y, raw in RUN.findall(content):
        rows.setdefault(round(float(y), 1), []).append((float(x), _unescape(raw), font == b"2"))
    return [sorted(rows[y]) for y in sorted(rows, reverse=True)]


# ---------------------------------------------------------------- the comparison

def _agree(found, figure, where, pack_value, report_value):
    if isinstance(pack_value, Decimal) or isinstance(report_value, Decimal):
        ok = (pack_value is not None and report_value is not None
              and Decimal(pack_value).quantize(CENT) == Decimal(report_value).quantize(CENT))
    else:
        ok = pack_value == report_value
    found.append({"figure": figure, "where": where, "pack": str(pack_value), "report": str(report_value), "agrees": ok})


def check(snap, pdf: bytes, xlsx: bytes):
    """Every figure the pack shows, next to the report's. Returns a list of comparisons."""
    report, s = snap["report"], snap["report"]["summary"]
    found = []

    # Workbook: open the bytes, work out the formulas.
    wb = load_workbook(BytesIO(xlsx))
    ev = Evaluator(wb)
    summary = wb["Summary"]
    keys = {summary.cell(row=r, column=5).value: r for r in range(1, summary.max_row + 1)}
    counts = dict(COUNTS)
    for key, label in SUMMARY + COUNTS:
        r = keys.get(key)
        want = Decimal(s[key]) if key in counts else s[key]
        if r is None:
            _agree(found, label, "workbook Summary", None, want)
            continue
        _agree(found, label, f"workbook Summary!B{r} (formula)", ev.cell("Summary", 2, r), want)
        _agree(found, label, f"workbook Summary!C{r} (report figure)", _number(summary.cell(row=r, column=3).value),
               want)
        _agree(found, label, f"workbook Summary!D{r} (agrees cell)", ev.cell("Summary", 4, r), True)
    exc = wb["Exceptions"]
    expected = exceptions(report)
    rows = [[exc.cell(row=r, column=c).value for c in range(1, 7)] for r in range(2, exc.max_row + 1)]
    _agree(found, "exception count", "workbook Exceptions", len(rows), len(expected))
    for n, (row, want) in enumerate(zip(rows, expected), 1):
        _agree(found, f"exception {n} amount", "workbook Exceptions", _number(row[4]), want[4])
        _agree(found, f"exception {n} date", "workbook Exceptions", _day(row[1]), want[1])
        _agree(found, f"exception {n} id", "workbook Exceptions", row[5], want[5])
    checks = wb["Checks"]
    for n, c in enumerate(report["checks"], 2):
        for col, key in ((2, "expected"), (3, "actual"), (4, "difference")):
            if c[key] is not None:
                _agree(found, f"check '{c['key']}' {key}", "workbook Checks",
                       _number(checks.cell(row=n, column=col).value), c[key])
        _agree(found, f"check '{c['key']}' passed", "workbook Checks", checks.cell(row=n, column=5).value,
               "Yes" if c["passed"] else "No")

    # Page: read the text runs back.
    lines = page_rows(pdf)

    def row_starting(label, nth=0):
        hits = [row for row in lines if row[0][1] == label]
        return hits[nth] if len(hits) > nth else None

    for key, label in SUMMARY:
        row = row_starting(label, 1 if key == "difference" else 0)  # the result box also starts with "Difference"
        _agree(found, label, "page, reconciliation", row[-1][1] if row else None,
               money_text(s[key]) if s[key] is not None else "")
    box = row_starting("Difference", 0)
    _agree(found, "Difference", "page, result box", box[1][1] if box else None, money_text(s["difference"]))
    line_counts = (f"Statement lines {s['statementLines']}, in the books {s['clearedLines']} "
                   f"({s['clearedByDateAndAmount']} by same date and amount), not in the books "
                   f"{s['statementLines'] - s['clearedLines']}; book entries not on the statement {len(report['bookOnly'])}")
    _agree(found, "line counts", "page, result box", any(r[0][1] == line_counts for r in lines), True)
    heading = next((r for r in lines if r[0][1].startswith("Exceptions (")), None)
    _agree(found, "exception count", "page", heading[0][1] if heading else None, f"Exceptions ({len(expected)})")
    shown = [row for row in lines if row[0][1] in ("On statement, not in books", "In books, not on statement")]
    _agree(found, "exception rows shown", "page", len(shown), min(len(expected), PAGE_EXCEPTIONS))
    for n, (row, want) in enumerate(zip(shown, expected), 1):
        _agree(found, f"exception {n} amount", "page", row[-1][1], money_text(want[4]))
        _agree(found, f"exception {n} date", "page", row[1][1], str(want[1]))
    for c in report["checks"]:
        prefix = ("Passed: " if c["passed"] else "FAILED: ") + c["label"][:40]
        _agree(found, f"check '{c['key']}'", "page", any(r[0][1].startswith(prefix) for r in lines), True)
    hashes = {r[0][1].split(" ")[0]: r[0][1].rsplit(" ", 1)[-1] for r in lines
              if r[0][1].startswith(("Input snapshot SHA-256 ", "Workbook SHA-256 "))}
    _agree(found, "workbook SHA-256", "page footer", hashes.get("Workbook"), sha256(xlsx))
    _agree(found, "input snapshot SHA-256", "page footer", hashes.get("Input"), sha256(canonical(snap)))
    return found
