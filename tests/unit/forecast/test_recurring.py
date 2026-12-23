"""Regular bills not billed yet (FC-01, services/forecast/recurring.py)."""
from datetime import date
from decimal import Decimal

from services.close.missing import Bill
from services.forecast.recurring import expected_bills

TODAY = date(2026, 12, 23)
END = date(2027, 3, 23)


def _bill(when, total="1200.00", party="sinar rent", currency="MYR", href="purchases/1"):
    return Bill(party, party.title(), when, None if total is None else Decimal(total), currency, href, "B-1")


def _rent(*days, **kw):
    return [_bill(day, **kw) for day in days]


def _dates(bills, today=TODAY, end=END):
    return [bill.expected_on for bill in expected_bills(bills, today, end)]


def test_a_supplier_billed_this_month_is_expected_in_the_next_months_only():
    bills = _rent(date(2026, 10, 5), date(2026, 11, 5), date(2026, 12, 5))
    assert _dates(bills) == [date(2027, 1, 5), date(2027, 2, 5), date(2027, 3, 5)]


def test_a_supplier_not_billed_yet_this_month_is_expected_this_month_too_even_when_its_day_passed():
    bills = _rent(date(2026, 9, 5), date(2026, 10, 5), date(2026, 11, 5))
    assert _dates(bills)[0] == date(2026, 12, 5)
    bills = _rent(date(2026, 9, 28), date(2026, 10, 28), date(2026, 11, 28))
    assert _dates(bills) == [date(2026, 12, 28), date(2027, 1, 28), date(2027, 2, 28)]  # 28 March is past week 13


def test_february_uses_its_last_day():
    bills = _rent(date(2026, 10, 31), date(2026, 11, 30), date(2026, 12, 31))
    assert date(2027, 2, 28) in _dates(bills)


def test_a_missing_month_is_no_pattern():
    assert _dates(_rent(date(2026, 9, 5), date(2026, 11, 5), date(2026, 12, 5))) == []
    assert _dates(_rent(date(2026, 11, 5), date(2026, 12, 5))) == []


def test_a_bill_already_dated_in_a_later_month_is_not_added_again():
    bills = _rent(date(2026, 10, 5), date(2026, 11, 5), date(2026, 12, 5), date(2027, 1, 4))
    assert _dates(bills) == [date(2027, 2, 5), date(2027, 3, 5)]


def test_two_copies_of_a_months_bill_count_once_and_the_amount_is_the_median():
    bills = (_rent(date(2026, 10, 5), total="100.00") + _rent(date(2026, 11, 5), total="110.00")
             + _rent(date(2026, 12, 5), date(2026, 12, 5), total="900.00"))
    found = expected_bills(bills, TODAY, END)
    assert len(found) == 3 and {bill.amount for bill in found} == {Decimal("110.00")}
    assert found[0].months == ("2026-10", "2026-11", "2026-12")
    assert len({bill.id for bill in found}) == 3 and found == expected_bills(reversed(bills), TODAY, END)


def test_foreign_currency_and_unknown_amounts_are_left_out():
    days = (date(2026, 10, 5), date(2026, 11, 5), date(2026, 12, 5))
    assert _dates(_rent(*days, currency="USD")) == [] and _dates(_rent(*days, total=None)) == []
