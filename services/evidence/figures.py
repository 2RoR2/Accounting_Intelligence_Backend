"""The figures of a stored pack and the entries behind each one, read back from its workbook (EVD-01).

The stored workbook is the only source, so an answer cannot disagree with the pack, whatever happened to the books
since. Rows are read one at a time, only the page asked for is kept, and the pictures are never opened. Columns are
found by their heading. Every figure is added up again on the way; a workbook that does not add up is refused.
"""
from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from services.evidence import PackError, PackRefusal
from services.evidence.templates.bank_reconciliation import SUMMARY

LINES, ENTRIES = "statementLine", "bookEntry"
HEADINGS = {"Summary": ("Report key", "Item", "Report figure"),
            "Statement lines": ("Bank line id", "Date", "Description", "Reference", "Amount", "In books", "How it cleared"),
            "Book entries": ("Journal id", "Date", "Description", "Source type", "Amount", "On statement", "Why"),
            "Sources": ("Journals", "Document", "File name", "Note", "File SHA-256")}
ALL_LINES = "statementLines"  # not one of the seven: every line, cleared or not
SHEETS = {LINES: ("Statement lines", "Bank line id", "In books", "How it cleared", "Reference"),
          ENTRIES: ("Book entries", "Journal id", "On statement", "Why", None)}
SUMS: dict[str, tuple[tuple[str, int], ...]] = {
    "adjustedStatementBalance": (("statementBalance", 1), ("bookOnlyTotal", 1)),
    "adjustedBookBalance": (("bookBalance", 1), ("statementOnlyTotal", 1)),
    "difference": (("adjustedStatementBalance", 1), ("adjustedBookBalance", -1))}
KEYS = (*(key for key, _ in SUMMARY), ALL_LINES)
CENT, ZERO = Decimal("0.01"), Decimal("0.00")
NO_MATCH = "This document can no longer be matched to one in the app"
_reading = threading.Lock()  # one workbook in memory at a time: the smallest server has 512 MB


def read_figures(content: bytes, document_ids: dict[str, str], figure: str | None, limit: int, offset: int) -> dict:
    """{"figures", "entries"} of a workbook made by `workbook.render_workbook`.

    `document_ids` gives the id of each document code among the pack's own documents. `entries` is None without `figure`.
    """
    with _reading, closing(_open(content)) as book:
        stored = {row["Report key"]: row for row in _rows(book, "Summary")}
        if [key for key, _ in SUMMARY if key not in stored]:
            raise PackError("The stored workbook's Summary sheet lacks a figure.")
        amounts = {key: _money(stored[key]["Report figure"]) for key, _ in SUMMARY}
        start, first_day, after = _start(book) if amounts["statementBalance"] is not None else (None, None, False)
        entry_type = {"statementBalance": LINES if start else None, "bookOnlyTotal": ENTRIES, "bookBalance": ENTRIES,
                      "statementOnlyTotal": LINES, ALL_LINES: LINES}
        if figure and not entry_type.get(figure):
            raise PackRefusal(422, "EVIDENCE_FIGURE_HAS_NO_ENTRIES",
                              "This figure has no entries of its own: it is made of other figures, or it is not known.")

        def belongs(kind: str, row: dict) -> Iterator[str]:
            if kind == ENTRIES:
                yield "bookBalance"
                if row["On statement"] == "No":
                    yield "bookOnlyTotal"
                return
            yield ALL_LINES
            if row["In books"] == "No":
                yield "statementOnlyTotal"
            if first_day and (_day(row["Date"]) > first_day if after else _day(row["Date"]) >= first_day):
                yield "statementBalance"

        counts, totals = dict.fromkeys(entry_type, 0), dict.fromkeys(entry_type, ZERO)
        items: list[dict[str, Any]] = []
        for kind, (sheet, *_) in SHEETS.items():
            for row in _rows(book, sheet):
                amount = _money(row["Amount"]) or ZERO
                for key in belongs(kind, row):
                    if key == figure and offset <= counts[key] < offset + limit:
                        items.append(_item(kind, row, amount))
                    counts[key] += 1
                    totals[key] += amount
        if start:
            totals["statementBalance"] += start[1]
        _check(amounts, totals)
        if figure and entry_type[figure] == ENTRIES:
            _add_documents(book, items, document_ids)
    figures = [{"key": key, "label": stored[key]["Item"], "amount": _text(amounts[key]),
                "start": {"label": start[0], "amount": _text(start[1])} if start and key == "statementBalance" else None,
                "entryType": entry_type.get(key), "entryCount": counts[key] if entry_type.get(key) else 0,
                "sumOf": [{"key": part, "sign": sign} for part, sign in SUMS.get(key, ())]} for key, _ in SUMMARY]
    entries = {"figure": figure, "entryType": entry_type[figure], "total": counts[figure], "limit": limit, "offset": offset,
               "items": items} if figure else None
    return {"figures": figures, "entries": entries}


def read_difference(content: bytes) -> Decimal | None:
    """The difference a stored pack shows, exactly as it was written, or None when its statement balance is not known."""
    with _reading, closing(_open(content)) as book:
        shown = {row["Report key"]: row["Report figure"] for row in _rows(book, "Summary")}
    if "difference" not in shown:
        raise PackError("The stored workbook's Summary sheet lacks its difference.")
    value = shown["difference"]
    return None if value is None else Decimal(str(value))


def _open(content: bytes):
    try:
        return load_workbook(BytesIO(content), read_only=True)
    except (BadZipFile, KeyError, InvalidFileException) as exc:
        raise PackError("The stored file is not a workbook.") from exc


def _rows(book, sheet: str) -> Iterator[dict]:
    """The rows under the heading row, each as {heading: value}. A sheet without its headings is refused."""
    heads: list | None = None
    for values in book[sheet].iter_rows(values_only=True) if sheet in book.sheetnames else ():
        if heads is None:
            heads = list(values) if set(HEADINGS[sheet]) <= set(values) else None
        elif any(value is not None for value in values):
            yield dict(zip(heads, values, strict=False))
    if heads is None:
        raise PackError(f"The stored workbook's {sheet} sheet does not have the expected headings.")


def _start(book) -> tuple[tuple[str, Decimal], date, bool]:
    """((label, amount), day, after): the period balance the statement balance starts from, and which lines are added."""
    basis = {row[0]: row[1] for row in book["Basis"].iter_rows(max_col=2, values_only=True)}
    closing_balance = "closing balance" in str(basis.get("Statement balance source"))
    label, day = (("Period closing balance", "Period ends on") if closing_balance
                  else ("Period opening balance", "Period starts on"))
    amount = _money(basis.get(label))
    if amount is None or basis.get(day) is None:
        raise PackError(f"The stored workbook's Basis sheet has no {label}.")
    return (label, amount), _day(basis[day]), closing_balance


def _check(amounts, totals) -> None:
    known = {**amounts, **{key: totals[key] for key in amounts if key in totals and amounts[key] is not None}}
    for key, parts in SUMS.items():
        if amounts[key] is not None:
            known[key] = sum((sign * known[part] for part, sign in parts), ZERO)
    wrong = sorted(key for key in amounts if known[key] != amounts[key])
    if wrong:
        raise PackError("The stored workbook's rows do not add up to: " + ", ".join(wrong))


def _item(kind: str, row: dict, amount: Decimal) -> dict[str, Any]:
    _, id_, cleared, why, reference = SHEETS[kind]
    return {"type": kind, "id": row[id_], "date": _day(row["Date"]).isoformat(), "description": row["Description"],
            "reference": row[reference] if reference else None,
            "sourceType": row["Source type"] if kind == ENTRIES else None, "amount": _text(amount),
            "cleared": str(row[cleared]).lower(), "why": row[why], "exception": row[cleared] == "No",
            "documents": [], "documentNote": None}


def _add_documents(book, items, document_ids) -> None:
    """Each entry's documents from the Sources sheet, once each, or its stored words when there is none."""
    by_journal = {item["id"]: item for item in items}
    for row in _rows(book, "Sources"):
        found = [by_journal[journal] for journal in re.split(r",\s*", row["Journals"] or "") if journal in by_journal]
        if not found:
            continue
        if not row["File SHA-256"]:  # typed in the app, or no document at all
            for item in found:
                item.update(reference=row["Document"], documentNote=row["Note"])
            continue
        code = row["Document"]
        id_ = document_ids.get(code)
        hidden = str(row["Note"]).startswith("Not shown")
        document = {"id": id_, "code": code, "fileName": None if hidden else row["File name"],
                    "note": None if id_ else row["Note"] if hidden else NO_MATCH}
        for item in found:
            if document not in item["documents"]:
                item["documents"].append(document)


def _money(value) -> Decimal | None:
    """Excel keeps numbers as binary fractions; two places bring back the amount that was written."""
    return None if value is None else Decimal(str(value)).quantize(CENT)


def _text(amount: Decimal | None) -> str | None:
    return None if amount is None else f"{amount:.2f}"


def _day(value) -> date:
    return value.date() if isinstance(value, datetime) else value
