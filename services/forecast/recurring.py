"""Regular supplier bills that are not billed yet (N11): expected dates and amounts for the thirteen weeks.

The pattern is the one ``services/close/missing.py`` uses for its missing recurring bills: a supplier billed in each of
three months in a row; the usual day is the median day and the usual amount the median amount of the first bill of each
month. Two things differ because this looks forward: there is no grace period, and every month the thirteen weeks touch
is filled. The three months end with the current month when the supplier has already billed it, otherwise with the month
before. A month with any bill from the supplier, reviewed or not, is never filled again. MYR only.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median

from services.close.common import month_bounds, previous_months
from services.close.missing import LOOKBACK_MONTHS, Bill

CENT = Decimal("0.01")


@dataclass(frozen=True)
class ExpectedBill:
    id: str
    party_key: str  # the normalised supplier name
    name: str
    expected_on: date
    amount: Decimal
    months: tuple[str, ...]  # the months the pattern rests on


def _months(start: date, end: date) -> list[tuple[int, int]]:
    months, year, month = [], start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def expected_bills(bills: Iterable[Bill], today: date, last_day: date) -> list[ExpectedBill]:
    """The bills still to come between ``today``'s month and ``last_day``. One whose usual day passed this month is kept
    on that past day; the engine puts it in the first week, as it does with every past date."""
    by_party: dict[str, dict[tuple[int, int], Bill]] = defaultdict(dict)
    for bill in sorted(bills, key=lambda b: (b.when, b.href)):
        by_party[bill.party_key].setdefault((bill.when.year, bill.when.month), bill)  # the first bill of each month
    this_month = (today.year, today.month)
    before = previous_months(today, LOOKBACK_MONTHS)
    found = []
    for party_key, history in by_party.items():
        months = [this_month, *before[:-1]] if this_month in history else before
        if not all(month in history for month in months):
            continue
        recent = [history[month] for month in months]
        amounts = [Decimal(bill.total) for bill in recent if bill.total is not None]
        if not amounts or any(bill.currency != "MYR" for bill in recent):
            continue
        amount = Decimal(median(amounts)).quantize(CENT)
        if amount <= 0:
            continue
        day = int(median(bill.when.day for bill in recent))
        for year, month in _months(today, last_day):
            if (year, month) in history:
                continue
            expected_on = date(year, month, min(day, month_bounds(year, month)[1].day))
            if expected_on > last_day:
                continue
            code = f"{year:04d}-{month:02d}"
            digest = hashlib.sha256(f"FORECAST|{party_key}|{code}".encode()).hexdigest()[:20]
            found.append(ExpectedBill(f"recurring:{digest}", party_key, recent[0].name, expected_on, amount,
                                      tuple(f"{y:04d}-{m:02d}" for y, m in reversed(months))))
    found.sort(key=lambda bill: (bill.expected_on, bill.name, bill.id))
    return found
