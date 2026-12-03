"""Ranking and confidence rules of the suggested expense account (services/review/account_suggestions)."""
from datetime import date

from services.review.account_suggestions import PostedBill, confidence, rank

ACCOUNTS = {'a-5000': {'code': '5000', 'name': 'Purchases'}, 'a-6200': {'code': '6200', 'name': 'Utilities'},
            'a-6300': {'code': '6300', 'name': 'Repairs'}}


def bills(*items):
    return [PostedBill(f'b{i}', day, frozenset(accounts)) for i, (day, accounts) in enumerate(items)]


def test_nine_of_nine_is_high_and_explains_itself():
    history = bills(*[(date(2026, month, 24), {'a-6200'}) for month in range(2, 11)])
    top, = rank(history, ACCOUNTS, None, 'Samarahan Steel')
    assert (top.code, top.used_on, top.confidence, top.is_default) == ('6200', 9, 'high', False)
    assert top.reasons == ['Used on 9 of the last 9 posted Samarahan Steel bills, last on 24 Oct 2026']


def test_the_most_used_account_wins_and_the_others_are_alternatives():
    history = bills((date(2026, 8, 1), {'a-6200'}), (date(2026, 9, 1), {'a-6200'}), (date(2026, 10, 1), {'a-6300'}))
    ranked = rank(history, ACCOUNTS, None, 'Seladah Utilities')
    assert [(c.code, c.used_on, c.confidence) for c in ranked] == [('6200', 2, 'medium'), ('6300', 1, 'low')]


def test_a_tie_goes_to_the_latest_use():
    history = bills((date(2026, 8, 1), {'a-6300'}), (date(2026, 10, 1), {'a-6200'}))
    assert [c.code for c in rank(history, ACCOUNTS, None, 'X')] == ['6200', '6300']


def test_only_the_last_ten_bills_count():
    old = [(date(2025, 1, day), {'a-6300'}) for day in range(1, 11)]
    new = [(date(2026, 10, day), {'a-6200'}) for day in range(1, 11)]
    ranked = rank(bills(*old, *new), ACCOUNTS, None, 'X')
    assert [(c.code, c.used_on) for c in ranked] == [('6200', 10)]


def test_supplier_default_is_marked_and_listed_even_without_history():
    top, = rank([], ACCOUNTS, 'a-5000', 'Hup Seng')
    assert (top.code, top.is_default, top.confidence) == ('5000', True, 'medium')
    assert top.reasons == ["Hup Seng's default expense account"]


def test_history_that_disagrees_with_the_default_ranks_first():
    history = bills(*[(date(2026, month, 3), {'a-6200'}) for month in (8, 9, 10)])
    ranked = rank(history, ACCOUNTS, 'a-5000', 'Seladah')
    assert [(c.code, c.confidence, c.is_default) for c in ranked] == [('6200', 'high', False), ('5000', 'medium', True)]
    assert ranked[1].reasons == ['Not used on the last 3 posted Seladah bills', "Seladah's default expense account"]


def test_inactive_or_non_expense_accounts_are_never_suggested():
    history = bills((date(2026, 10, 1), {'a-gone'}))
    assert rank(history, ACCOUNTS, 'a-gone', 'X') == []


def test_one_bill_is_low_unless_it_is_also_the_default():
    history = bills((date(2026, 10, 1), {'a-6200'}))
    assert rank(history, ACCOUNTS, None, 'X')[0].confidence == 'low'
    agreed = rank(history, ACCOUNTS, 'a-6200', 'X')[0]
    assert agreed.confidence == 'medium' and agreed.reasons[0] == 'Used on 1 of the last 1 posted X bill, last on 1 Oct 2026'


def test_confidence_thresholds():
    assert confidence(4, 5, False) == 'high'      # 80%
    assert confidence(3, 4, False) == 'medium'    # 75%
    assert confidence(2, 2, False) == 'medium'    # too few bills for high
    assert confidence(2, 5, False) == 'low'       # 40%
    assert confidence(0, 0, True) == 'medium'
