"""The two receipt lines of N11, as a prototype for FC-01 (SPK-04). Arithmetic only; no model.

*Committed* puts each open invoice in the week of its recorded due date. *Expected* moves it by that customer's
usual days late. The usual days late come from settled invoices (the date the payment was allocated, less the due
date) and follow N11's rule:

- five or more settled invoices: the customer's own median;
- one to four: a blend with the company-wide median, ``(n * own + K * company) / (n + K)``;
- none: the company-wide median;
- no settled invoice in the whole company: zero, so the expected line equals the committed line.

Both lines put an item whose date is already past (overdue) in the first week, and drop an item whose date falls
after the last week. ``K`` is our own choice (N11 leaves it open).
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

OWN_MIN = 5
K = 5
WEEKS = 13


@dataclass(frozen=True)
class Habit:
    days: float  # the usual days late used to move an invoice
    basis: str  # own | blend | company | due | none
    settled: int  # how many of the customer's settled invoices it rests on
    q1: float | None = None
    q3: float | None = None


@dataclass(frozen=True)
class Habits:
    company_median: float | None
    by_customer: dict[str, Habit]
    settled: int

    def of(self, customer_id: str) -> Habit:
        habit = self.by_customer.get(customer_id)
        if habit is not None:
            return habit
        if self.company_median is None:
            return Habit(0.0, "due" if self.settled else "none", 0)
        return Habit(self.company_median, "company", 0)


def _quartiles(values: list[int]) -> tuple[float, float]:
    if len(values) < 2:
        return float(values[0]), float(values[0])
    q = statistics.quantiles(values, n=4, method="inclusive")
    return q[0], q[2]


@dataclass(frozen=True)
class Rule:
    """How the usual days late are worked out. ``N11`` is the rule as the plan writes it; the others are the two
    changes this spike tried after N11's rule failed the on-time measure (see docs/spikes/SPK-04.md)."""
    name: str
    own_min: int = OWN_MIN
    k: int = K
    prior: str = "company"  # what a customer with little or no history is pulled toward: company | due
    dead_band: float = 0.0  # a usual lateness smaller than this many days is treated as on time


N11 = Rule("N11")
DEAD_BAND = Rule("N11 + 3-day dead band", dead_band=3)
DUE_PRIOR = Rule("N11, blended toward the due date", prior="due")
BOTH = Rule("blended toward the due date + 3-day dead band", prior="due", dead_band=3)
RULES = (N11, DEAD_BAND, DUE_PRIOR, BOTH)


def learn(settled: Iterable[tuple[str, int]], own_min: int = OWN_MIN, k: int = K, rule: Rule | None = None) -> Habits:
    """Each customer's usual days late, from ``(customer_id, days_late)`` pairs of settled invoices."""
    rule = rule or Rule("N11", own_min=own_min, k=k)
    late: dict[str, list[int]] = defaultdict(list)
    every: list[int] = []
    for customer_id, days in settled:
        late[customer_id].append(days)
        every.append(days)
    if not every:
        return Habits(None, {}, 0)
    company = float(statistics.median(every))
    prior = company if rule.prior == "company" else 0.0

    def banded(days: float) -> float:
        return 0.0 if abs(days) < rule.dead_band else days

    habits: dict[str, Habit] = {}
    for customer_id, values in late.items():
        n = len(values)
        own = float(statistics.median(values))
        q1, q3 = _quartiles(values)
        if n >= rule.own_min:
            habits[customer_id] = Habit(banded(own), "own", n, q1, q3)
        else:
            habits[customer_id] = Habit(banded((n * own + rule.k * prior) / (n + rule.k)), "blend", n, q1, q3)
    return Habits(banded(prior) if rule.prior == "company" else None, habits, len(every))


def week_of(origin: date, day: date, weeks: int = WEEKS) -> int | None:
    """The 0-based week from ``origin``; past dates go to week 0, dates after the last week to None."""
    index = (day - origin).days // 7
    if index < 0:
        return 0
    return index if index < weeks else None


@dataclass(frozen=True)
class OpenItem:
    customer_id: str
    due_on: date
    amount_cents: int


def committed(items: Iterable[OpenItem], origin: date, weeks: int = WEEKS) -> list[int]:
    line = [0] * weeks
    for item in items:
        week = week_of(origin, item.due_on, weeks)
        if week is not None:
            line[week] += item.amount_cents
    return line


def expected_date(item: OpenItem, habits: Habits) -> date:
    return item.due_on + timedelta(days=round(habits.of(item.customer_id).days))


def expected(items: Iterable[OpenItem], habits: Habits, origin: date, weeks: int = WEEKS) -> list[int]:
    line = [0] * weeks
    for item in items:
        week = week_of(origin, expected_date(item, habits), weeks)
        if week is not None:
            line[week] += item.amount_cents
    return line


def basis(items: Iterable[OpenItem], habits: Habits) -> dict[str, int]:
    """The line of basis under N11's chart, as counts: settled invoices used, customers on each rule."""
    seen: dict[str, str] = {}
    for item in items:
        seen.setdefault(item.customer_id, habits.of(item.customer_id).basis)
    counts = {"settledInvoices": habits.settled, "own": 0, "blend": 0, "company": 0, "due": 0, "none": 0}
    for rule in seen.values():
        counts[rule] += 1
    return counts
