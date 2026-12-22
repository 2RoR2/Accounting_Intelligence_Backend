"""Back-test of the committed and expected lines on a generated ledger (SPK-04).

The starting week (the origin) is rolled through the twelve months, one Monday at a time. At each origin the books
are cut: invoices paid before the origin are history, invoices issued before it and not yet paid are open. Both
lines forecast the open invoices' receipts for thirteen weeks; the actual is when those same invoices were paid.

The miss at a horizon of h weeks is N11's measure over the first h weekly buckets of every origin, pooled:
``sum |forecast - actual| / sum actual``. It survives weeks with no cash. The direction is
``sum (forecast - actual) / sum actual``: above zero, the line put more cash into those weeks than arrived (it was
too early); below zero, too late.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import forecast
from .ledger import Invoice, Ledger

HORIZONS = (1, 4, 13)
LINES = ("committed", "expected")
SEGMENTS = ("all", "on_time", "late_20", "erratic", "new")


def mondays(start: date, end: date) -> list[date]:
    day = start + timedelta(days=(7 - start.weekday()) % 7)
    out = []
    while day <= end:
        out.append(day)
        day += timedelta(days=7)
    return out


@dataclass
class Tally:
    abs_miss: int = 0
    signed: int = 0
    actual: int = 0

    def add(self, line: list[int], actual: list[int], weeks: range) -> None:
        for w in weeks:
            self.abs_miss += abs(line[w] - actual[w])
            self.signed += line[w] - actual[w]
            self.actual += actual[w]

    def figures(self) -> dict[str, float | None]:
        if not self.actual:
            return {"miss": None, "direction": None, "actualCents": 0}
        return {"miss": round(self.abs_miss / self.actual, 4), "direction": round(self.signed / self.actual, 4),
                "actualCents": self.actual}


@dataclass
class Result:
    # tallies[(segment, line, horizon, kind)] where kind is "through" (weeks 1..h) or "alone" (week h only)
    tallies: dict[tuple[str, str, int, str], Tally] = field(default_factory=lambda: defaultdict(Tally))
    by_quarter: dict[tuple[int, str], Tally] = field(default_factory=lambda: defaultdict(Tally))
    by_origin: list[dict] = field(default_factory=list)
    with_new_sales: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))

    def figures(self, segment: str, line: str, horizon: int, kind: str = "through") -> dict[str, float | None]:
        return self.tallies[(segment, line, horizon, kind)].figures()


def cut(invoices: list[Invoice], origin: date) -> tuple[list[tuple[str, int]], list[Invoice]]:
    settled = [(inv.customer_id, inv.days_late) for inv in invoices
               if inv.paid_on is not None and inv.paid_on < origin]
    open_items = [inv for inv in invoices
                  if inv.issued_on < origin and (inv.paid_on is None or inv.paid_on >= origin)]
    return settled, open_items  # type: ignore[return-value]


def actual_line(invoices: list[Invoice], origin: date, weeks: int = forecast.WEEKS) -> list[int]:
    line = [0] * weeks
    for inv in invoices:
        if inv.paid_on is None or inv.paid_on < origin:
            continue
        week = (inv.paid_on - origin).days // 7
        if week < weeks:
            line[week] += inv.amount_cents
    return line


def run(ledger: Ledger, origins: list[date] | None = None, k: int = forecast.K,
        own_min: int = forecast.OWN_MIN, rule: forecast.Rule | None = None) -> Result:
    start = min(inv.issued_on for inv in ledger.invoices)
    last_issue = max(inv.issued_on for inv in ledger.invoices)
    origins = origins or mondays(start, last_issue)
    result = Result()
    for origin in origins:
        settled, open_invoices = cut(ledger.invoices, origin)
        habits = forecast.learn(settled, own_min=own_min, k=k, rule=rule)
        quarter = (origin.month - 1) // 3 + 1
        row: dict = {"origin": origin.isoformat(), "open": len(open_invoices), "settled": len(settled),
                     "basis": None}
        for segment in SEGMENTS:
            chosen = [inv for inv in open_invoices
                      if segment == "all" or ledger.habit_of(inv.customer_id) == segment]
            items = [forecast.OpenItem(inv.customer_id, inv.due_on, inv.amount_cents) for inv in chosen]
            actual = actual_line(chosen, origin)
            lines = {"committed": forecast.committed(items, origin), "expected": forecast.expected(items, habits, origin)}
            for name, line in lines.items():
                for h in HORIZONS:
                    result.tallies[(segment, name, h, "through")].add(line, actual, range(h))
                    result.tallies[(segment, name, h, "alone")].add(line, actual, range(h - 1, h))
                if segment == "all":
                    result.by_quarter[(quarter, name)].add(line, actual, range(4))
                    week4 = Tally()
                    week4.add(line, actual, range(4))
                    row[name] = week4.figures()
                    if origin + timedelta(days=7 * forecast.WEEKS) <= last_issue + timedelta(days=1):
                        everything = actual_line(ledger.invoices, origin)
                        result.with_new_sales[name].add(line, everything, range(4))
            if segment == "all":
                row["basis"] = forecast.basis(items, habits)
        result.by_origin.append(row)
    return result


def reduction(result: Result, segment: str = "all", horizon: int = 4) -> float | None:
    committed = result.figures(segment, "committed", horizon)["miss"]
    expected = result.figures(segment, "expected", horizon)["miss"]
    if not committed or expected is None:
        return None
    return round(1 - expected / committed, 4)
