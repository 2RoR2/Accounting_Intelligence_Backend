"""Test helpers that read an evidence pack back without trusting the code that wrote it (EVD-01).

`Evaluator` works out the workbook's live formulas from the saved bytes; `page_rows` reads every text run of the PDF
with its position. Both come from SPK-01's `verify.py`, with ROUND added.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO

from openpyxl.utils import column_index_from_string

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
        if name == "ROUND":
            return (_number(args[0]) or Decimal(0)).quantize(Decimal(1).scaleb(-int(args[1])), ROUND_HALF_UP)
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
