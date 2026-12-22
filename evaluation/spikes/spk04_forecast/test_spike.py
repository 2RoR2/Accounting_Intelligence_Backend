"""Checks of the spike's own code. Not collected by ``pytest tests``; run them by path:

    .venv\\Scripts\\python -m pytest evaluation/spikes/spk04_forecast/test_spike.py -q -p no:cacheprovider
"""
from __future__ import annotations

from datetime import date, timedelta

from evaluation.spikes.spk04_forecast import backtest, forecast, ledger

ORIGIN = date(2026, 6, 1)  # a Monday


def test_the_same_seed_gives_the_same_ledger_and_another_seed_does_not():
    a, b, c = ledger.generate(404), ledger.generate(404), ledger.generate(405)
    assert a.invoices == b.invoices
    assert a.invoices != c.invoices


def test_the_ledger_has_twelve_months_about_40_customers_and_the_planted_habits():
    book = ledger.generate()
    assert len(book.customers) == 40
    assert {c.habit for c in book.customers.values()} == {"on_time", "late_20", "erratic", "new"}
    assert min(i.issued_on for i in book.invoices) >= ledger.START
    assert max(i.issued_on for i in book.invoices) <= ledger.END
    late_20 = [i.days_late for i in book.invoices if book.habit_of(i.customer_id) == "late_20"]
    assert all(18 <= d <= 22 for d in late_20)
    on_time = [i.days_late for i in book.invoices if book.habit_of(i.customer_id) == "on_time"]
    assert all(-3 <= d <= 2 for d in on_time)
    new = [c for c in book.customers.values() if c.habit == "new"]
    assert all(c.joins_on.month >= 7 for c in new)


def test_own_median_with_five_settled_invoices():
    habits = forecast.learn([("A", d) for d in (10, 20, 20, 21, 90)] + [("B", 0)] * 5)
    assert habits.of("A") == forecast.Habit(20.0, "own", 5, 20.0, 21.0)


def test_fewer_than_five_blend_with_the_company_median():
    habits = forecast.learn([("A", 30)] + [("B", 0)] * 9)
    assert habits.company_median == 0.0
    assert habits.of("A").basis == "blend"
    assert habits.of("A").days == (1 * 30 + 5 * 0) / (1 + 5)


def test_no_history_uses_the_company_median_and_an_empty_book_uses_the_due_date():
    assert forecast.learn([("B", 12)] * 5).of("new").days == 12
    assert forecast.learn([("B", 12)] * 5).of("new").basis == "company"
    assert forecast.learn([]).of("new") == forecast.Habit(0.0, "none", 0)


def test_the_changed_rule_pulls_thin_history_toward_the_due_date_and_ignores_small_lateness():
    settled = [("A", 30), ("C", 2), ("C", 2), ("C", 2), ("C", 2), ("C", 2)] + [("B", 20)] * 9
    habits = forecast.learn(settled, rule=forecast.BOTH)
    assert habits.of("A").days == 30 / 6
    assert habits.of("C").days == 0.0  # own median 2 is inside the 3-day dead band
    assert habits.of("new") == forecast.Habit(0.0, "due", 0)


def test_overdue_items_go_to_the_first_week_and_far_items_drop_off():
    assert forecast.week_of(ORIGIN, ORIGIN - timedelta(days=40)) == 0
    assert forecast.week_of(ORIGIN, ORIGIN + timedelta(days=6)) == 0
    assert forecast.week_of(ORIGIN, ORIGIN + timedelta(days=7)) == 1
    assert forecast.week_of(ORIGIN, ORIGIN + timedelta(days=7 * 13)) is None


def test_expected_moves_an_item_by_the_customers_usual_lateness():
    habits = forecast.learn([("A", 14)] * 5)
    item = forecast.OpenItem("A", ORIGIN + timedelta(days=1), 100)
    assert forecast.committed([item], ORIGIN)[0] == 100
    assert forecast.expected([item], habits, ORIGIN)[2] == 100


def test_the_miss_is_absolute_error_over_actual_and_the_direction_is_signed():
    tally = backtest.Tally()
    tally.add([100, 0], [0, 100], range(2))
    assert tally.figures() == {"miss": 2.0, "direction": 0.0, "actualCents": 100}
    early = backtest.Tally()
    early.add([150], [100], range(1))
    assert early.figures()["direction"] == 0.5


def test_the_cut_puts_paid_invoices_in_history_and_unpaid_ones_open():
    paid = ledger.Invoice("1", "A", ORIGIN - timedelta(days=60), ORIGIN - timedelta(days=30), 100,
                          ORIGIN - timedelta(days=20))
    still_open = ledger.Invoice("2", "A", ORIGIN - timedelta(days=10), ORIGIN + timedelta(days=20), 100,
                                ORIGIN + timedelta(days=25))
    future = ledger.Invoice("3", "A", ORIGIN + timedelta(days=1), ORIGIN + timedelta(days=31), 100, None)
    settled, open_items = backtest.cut([paid, still_open, future], ORIGIN)
    assert settled == [("A", 10)]
    assert open_items == [still_open]
