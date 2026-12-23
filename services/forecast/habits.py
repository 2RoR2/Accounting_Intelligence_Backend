"""How many days after the due date a customer or supplier is usually settled (N11's rule, SPK-04's arithmetic).

- five or more settled items: the party's own median and quartiles;
- one to four: a blend with the company-wide figure, ``(n * own + K * company) / (n + K)``;
- none: the company-wide figure;
- nothing settled in the whole company: zero, so the expected line equals the committed line.

Customers and suppliers are learned apart: "company-wide" means every customer, or every supplier. Days are exact
fractions, never floats, and round half to even only when a date is moved. No money passes through this module.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

OWN_MIN = 5
K = 5  # N11 leaves K open; SPK-04 used 5 (recommended default, for the owner to confirm)
BASES = ("own", "blend", "company", "none")


@dataclass(frozen=True)
class Spread:
    q1: Fraction
    median: Fraction
    q3: Fraction


ON_TIME = Spread(Fraction(0), Fraction(0), Fraction(0))


@dataclass(frozen=True)
class Habit:
    used: Spread  # the days late that move an item
    basis: str  # own | blend | company | none
    settled: int  # the party's own settled items
    own: Spread | None = None  # what the party's own history says, before any blend


@dataclass(frozen=True)
class Habits:
    company: Spread | None
    by_party: dict[Hashable, Habit]
    settled: int

    def of(self, party: Hashable) -> Habit:
        habit = self.by_party.get(party)
        if habit is not None:
            return habit
        if self.company is None:
            return Habit(ON_TIME, "none", 0)
        return Habit(self.company, "company", 0)


def quartiles(values: Iterable[int]) -> Spread:
    """Median and inclusive quartiles. One value is its own quartiles."""
    points = sorted(Fraction(value) for value in values)
    if len(points) == 1:
        return Spread(points[0], points[0], points[0])
    q1, middle, q3 = statistics.quantiles(points, n=4, method="inclusive")
    return Spread(q1, middle, q3)


def _blend(own: Spread, company: Spread, n: int) -> Spread:
    def mix(mine: Fraction, theirs: Fraction) -> Fraction:
        return (n * mine + K * theirs) / (n + K)
    return Spread(mix(own.q1, company.q1), mix(own.median, company.median), mix(own.q3, company.q3))


def learn(settled: Iterable[tuple[Hashable | None, int]]) -> Habits:
    """The habits behind ``(party, days late)`` pairs of settled items. A pair with no party counts company-wide only."""
    late: dict[Hashable, list[int]] = defaultdict(list)
    every: list[int] = []
    for party, days in settled:
        every.append(days)
        if party is not None:
            late[party].append(days)
    if not every:
        return Habits(None, {}, 0)
    company = quartiles(every)
    by_party = {}
    for party, values in late.items():
        own, n = quartiles(values), len(values)
        by_party[party] = (Habit(own, "own", n, own) if n >= OWN_MIN
                           else Habit(_blend(own, company, n), "blend", n, own))
    return Habits(company, by_party, len(every))


def moved(due_on: date, days: Fraction) -> date:
    return due_on + timedelta(days=round(days))


def expected_date(due_on: date, habit: Habit) -> date:
    return moved(due_on, habit.used.median)


def basis(parties: Iterable[Hashable | None], habits: Habits) -> dict[str, int]:
    """How many of the parties with open items rest on each rule."""
    counts = dict.fromkeys(BASES, 0)
    for party in set(parties):
        counts[habits.of(party).basis] += 1
    return counts
