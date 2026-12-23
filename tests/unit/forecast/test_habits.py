"""Days late: N11's rule (FC-01, services/forecast/habits.py)."""
from datetime import date
from fractions import Fraction

from services.forecast import habits
from services.forecast.habits import Spread, learn


def _spread(q1, median, q3):
    return Spread(Fraction(q1), Fraction(median), Fraction(q3))


def test_five_settled_items_use_the_partys_own_median_and_an_outlier_does_not_move_it():
    learned = learn([("A", d) for d in (10, 20, 20, 21, 90)] + [("B", 0)] * 5)
    assert learned.of("A") == habits.Habit(_spread(20, 20, 21), "own", 5, _spread(20, 20, 21))


def test_one_to_four_settled_items_blend_with_the_company_figure():
    settled = [("B", 0)] * 9
    one = learn([("A", 30), *settled]).of("A")
    assert (one.basis, one.settled, one.used.median, one.own.median) == ("blend", 1, Fraction(30, 6), 30)
    four = learn([("A", 30)] * 4 + settled).of("A")
    assert (four.basis, four.settled, four.used.median) == ("blend", 4, Fraction(4 * 30, 9))


def test_no_history_uses_the_company_figure_and_an_empty_book_uses_the_due_date():
    assert learn([("B", 12)] * 5).of("new") == habits.Habit(_spread(12, 12, 12), "company", 0)
    assert learn([]).of("new") == habits.Habit(habits.ON_TIME, "none", 0)


def test_items_without_a_party_count_company_wide_only():
    learned = learn([(None, 8), (None, 8), ("A", 8)])
    assert learned.settled == 3 and set(learned.by_party) == {"A"} and learned.of(None).basis == "company"


def test_early_payment_moves_a_date_earlier_and_halves_round_to_even():
    early = learn([("A", -6)] * 5).of("A")
    assert habits.expected_date(date(2026, 6, 10), early) == date(2026, 6, 4)
    assert habits.moved(date(2026, 6, 10), Fraction(5, 2)) == date(2026, 6, 12)
    assert habits.moved(date(2026, 6, 10), Fraction(7, 2)) == date(2026, 6, 14)


def test_the_blend_keeps_the_quartiles_in_order():
    learned = learn([("A", 40), ("A", 2)] + [("B", d) for d in (-3, 0, 5, 9, 30)])
    used = learned.of("A").used
    assert used.q1 <= used.median <= used.q3


def test_the_basis_counts_each_party_once():
    learned = learn([("A", 1)] * 5 + [("B", 1)])
    assert habits.basis(["A", "A", "B", "C", None], learned) == {"own": 1, "blend": 1, "company": 2, "none": 0}
