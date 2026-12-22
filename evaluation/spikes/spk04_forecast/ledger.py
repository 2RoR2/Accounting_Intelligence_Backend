"""A generated sales ledger with planted payment habits (SPK-04).

Twelve months of invoices for about 40 customers. Each customer has one planted habit:

- ``on_time``: pays between 3 days early and 2 days late;
- ``late_20``: always about 20 days late (18 to 22);
- ``erratic``: anywhere from 5 days early to 60 days late, and a few invoices are never paid;
- ``new``: joins between July and November, with a habit of its own the books have not seen yet.

Everything comes from one ``random.Random(seed)``, so the same seed gives the same ledger. Amounts are whole
sen (integer cents). Nothing here reads or writes a database, and no model is called.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

SEED = 404
CUSTOMERS = {"on_time": 12, "late_20": 10, "erratic": 10, "new": 8}
START = date(2026, 1, 1)
END = date(2026, 12, 31)  # last day an invoice is issued; payments may fall after it
NEVER_PAID_ERRATIC = 0.03


@dataclass(frozen=True)
class Customer:
    id: str
    habit: str
    joins_on: date
    every_days: int
    terms_days: int
    typical_cents: int
    new_late_days: int = 0  # the planted lateness of a "new" customer


@dataclass(frozen=True)
class Invoice:
    id: str
    customer_id: str
    issued_on: date
    due_on: date
    amount_cents: int
    paid_on: date | None  # the date the payment was allocated; None if it never was

    @property
    def days_late(self) -> int | None:
        return None if self.paid_on is None else (self.paid_on - self.due_on).days


@dataclass
class Ledger:
    seed: int
    customers: dict[str, Customer]
    invoices: list[Invoice] = field(default_factory=list)

    def habit_of(self, customer_id: str) -> str:
        return self.customers[customer_id].habit


def _days_late(rng: random.Random, customer: Customer) -> int | None:
    if customer.habit == "on_time":
        return rng.randint(-3, 2)
    if customer.habit == "late_20":
        return 20 + rng.randint(-2, 2)
    if customer.habit == "erratic":
        if rng.random() < NEVER_PAID_ERRATIC:
            return None
        return rng.randint(-5, 60)
    return customer.new_late_days + rng.randint(-2, 2)


EVERY_DAYS = (7, 10, 14, 21, 30)


def generate(seed: int = SEED, customers: dict[str, int] | None = None, start: date = START,
             end: date = END, every_days: tuple[int, ...] = EVERY_DAYS) -> Ledger:
    rng = random.Random(seed)
    counts = customers or CUSTOMERS
    people: dict[str, Customer] = {}
    number = 0
    for habit, count in counts.items():
        for _ in range(count):
            number += 1
            joins_on = start + timedelta(days=rng.randint(0, 20))
            new_late = 0
            if habit == "new":
                joins_on = date(start.year, rng.randint(7, 11), rng.randint(1, 28))
                new_late = rng.choice([0, 7, 15, 30])
            people[f"C{number:03d}"] = Customer(
                id=f"C{number:03d}",
                habit=habit,
                joins_on=joins_on,
                every_days=rng.choice(every_days),
                terms_days=rng.choice([14, 30, 30, 30, 45, 60]),
                typical_cents=int(rng.lognormvariate(8.0, 0.8)) * 100,  # about RM 3,000, from RM 600 to RM 15,000
                new_late_days=new_late,
            )

    ledger = Ledger(seed=seed, customers=people)
    serial = 0
    for customer in people.values():
        issued = customer.joins_on
        while issued <= end:
            serial += 1
            due = issued + timedelta(days=customer.terms_days)
            late = _days_late(rng, customer)
            paid = None if late is None else max(issued, due + timedelta(days=late))
            amount = max(5_000, int(customer.typical_cents * rng.uniform(0.6, 1.4)))
            ledger.invoices.append(Invoice(f"INV{serial:05d}", customer.id, issued, due, amount, paid))
            issued += timedelta(days=max(3, customer.every_days + rng.randint(-3, 3)))
    ledger.invoices.sort(key=lambda inv: (inv.issued_on, inv.id))
    return ledger


def synthetic_book(seed: int, open_items: int, customers: int, settled_per_customer: int,
                   origin: date) -> tuple[list[Invoice], list[Invoice]]:
    """A large book for the timing check: settled invoices and open invoices at ``origin``."""
    rng = random.Random(seed)
    ids = [f"T{i:04d}" for i in range(customers)]
    settled = []
    serial = 0
    for cid in ids:
        for _ in range(rng.randint(0, settled_per_customer)):
            serial += 1
            issued = origin - timedelta(days=rng.randint(60, 400))
            due = issued + timedelta(days=30)
            paid = min(origin - timedelta(days=1), due + timedelta(days=rng.randint(-5, 40)))
            settled.append(Invoice(f"S{serial:06d}", cid, issued, due, rng.randint(5_000, 2_000_000), paid))
    items = []
    for i in range(open_items):
        issued = origin - timedelta(days=rng.randint(1, 90))
        due = issued + timedelta(days=rng.choice([14, 30, 60]))
        items.append(Invoice(f"O{i:05d}", rng.choice(ids), issued, due, rng.randint(5_000, 2_000_000), None))
    return settled, items
