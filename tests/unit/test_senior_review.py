"""Senior review checks without a database: each detector fires on its case and stays quiet on the near miss."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

import main  # noqa: F401  (route modules import main first, as the app does)
from services.anomalies import config, detectors, review
from services.anomalies.detectors import Balance, Books, Line, Posting

NOV = (date(2026, 11, 1), date(2026, 11, 30))
D = Decimal


def bill(number, day, amount, account=('5050', 'Packaging Materials'), party='sup-1', kind='bill', doc_day=None):
    return Posting(key=f'typed:{number}', kind=kind, number=number, party_key=party, party='Sejingkat Packaging',
                   document_date=doc_day or day, ledger_date=day, total=D(amount), href=f'purchases/{number}?type=bill',
                   lines=(Line(account[0], account[1], 'expense', debit=D(amount)),
                          Line('2000', 'Trade Payables', 'liability', credit=D(amount))))


def history(count=6, amount='1100.00', start=date(2026, 9, 1)):
    return [bill(f'H{n}', start + timedelta(days=7 * n), amount) for n in range(count)]


# ------------------------------------------------------------------ 1. amount


def test_amount_far_above_the_median_is_flagged_with_the_median_and_count():
    bills = history() + [bill('BIG', date(2026, 11, 17), '4620.00')]
    [found] = detectors.amount_outliers(bills, *NOV)
    assert found['check'] == 'SR-AMOUNT' and found['severity'] == 'medium'
    assert found['comparison']['usual'] == '1100.00' and found['comparison']['outOf'] == 6
    assert found['comparison']['ratio'] == '4.2'
    assert 'median (MYR 1,100.00) of their last 6 posted bills' in found['reason']
    assert len(found['comparison']['history']) == 6 and found['record']['href'] == 'purchases/BIG?type=bill'


def test_amount_five_times_usual_is_high():
    [found] = detectors.amount_outliers(history() + [bill('HUGE', date(2026, 11, 17), '6000.00')], *NOV)
    assert found['severity'] == 'high'


def test_amount_negative_cases():
    # Only 3x (not above), too little history, small sum, another supplier's history, outside the period.
    assert detectors.amount_outliers(history() + [bill('X', date(2026, 11, 17), '3300.00')], *NOV) == []
    assert detectors.amount_outliers(history(2) + [bill('X', date(2026, 11, 17), '9000.00')], *NOV) == []
    assert detectors.amount_outliers(history(6, '100.00') + [bill('X', date(2026, 11, 17), '450.00')], *NOV) == []
    assert detectors.amount_outliers(history() + [bill('X', date(2026, 11, 17), '9000.00', party='sup-2')], *NOV) == []
    assert detectors.amount_outliers(history() + [bill('X', date(2026, 10, 17), '9000.00')], *NOV) == []


# ------------------------------------------------------------------ 2. account


def test_account_differs_from_the_suppliers_history():
    bills = history(9) + [bill('ODD', date(2026, 11, 19), '1105.00', account=('6100', 'Rent of Premises'))]
    [found] = detectors.account_changes(bills, *NOV)
    assert found['check'] == 'SR-ACCOUNT'
    assert '9 of their last 9 posted bills went to 5050 Packaging Materials; none went to 6100' in found['reason']
    current = [a for a in found['comparison']['accounts'] if a['current']]
    assert current == [{'code': '6100', 'name': 'Rent of Premises', 'count': 0, 'current': True}]


def test_account_negative_cases():
    usual = bill('SAME', date(2026, 11, 19), '1105.00')
    assert detectors.account_changes(history(9) + [usual], *NOV) == []
    odd = bill('ODD', date(2026, 11, 19), '1105.00', account=('6100', 'Rent'))
    assert detectors.account_changes(history(3) + [odd], *NOV) == []  # too little history
    mixed = history(4) + [bill(f'R{n}', date(2026, 10, 1 + n), '900.00', account=('6100', 'Rent')) for n in range(3)]
    assert detectors.account_changes(mixed + [odd], *NOV) == []  # 6100 is a regular account for them


# ------------------------------------------------------------------ 3. round numbers


def test_round_expense_above_the_threshold_is_low():
    [found] = detectors.round_amounts([bill('TA', date(2026, 11, 12), '5000.00', account=('6190', 'Professional Fees'))], *NOV)
    assert found['severity'] == 'low' and found['comparison']['amount'] == '5000.00'


def test_round_negative_cases():
    assert detectors.round_amounts([bill('A', date(2026, 11, 12), '4000.00')], *NOV) == []   # below the threshold
    assert detectors.round_amounts([bill('B', date(2026, 11, 12), '5000.50')], *NOV) == []   # not round
    assert detectors.round_amounts([bill('C', date(2026, 11, 12), '5500.00')], *NOV) == []   # not a multiple of 1000
    income = Posting('typed:I', 'invoice', 'I', None, None, date(2026, 11, 12), date(2026, 11, 12), D('6000'), 'x',
                     lines=(Line('4000', 'Sales', 'income', credit=D('6000')),))
    assert detectors.round_amounts([income], *NOV) == []


# ------------------------------------------------------------------ 4. dates


def payment(number, day, amount='1118.40', party='sup-1', targets=(), kind='purchase-payment'):
    return Posting(key=f'typed:{number}', kind=kind, number=number, party_key=party, party='Sejingkat Packaging',
                   document_date=day, ledger_date=day, total=D(amount), href=f'purchases/{number}?type={kind}',
                   targets=frozenset(targets))


def test_weekend_and_holiday_payments_and_far_dated_bills():
    sunday = payment('PV-1', date(2026, 11, 15))
    holiday = payment('PV-2', date(2026, 9, 16))  # Malaysia Day, a Wednesday
    late = bill('LATE', date(2026, 11, 20), '300.00', doc_day=date(2026, 9, 1))
    found = detectors.unusual_dates([sunday, late], *NOV, config.holidays({}))
    assert {f['record']['number'] for f in found} == {'PV-1', 'LATE'}
    assert next(f for f in found if f['record']['number'] == 'LATE')['comparison']['gapDays'] == 80
    [hol] = detectors.unusual_dates([holiday], date(2026, 9, 1), date(2026, 9, 30), config.holidays({}))
    assert hol['comparison']['holiday'] == 'Malaysia Day'


def test_dates_negative_cases():
    weekday = payment('PV-3', date(2026, 11, 18))
    saturday_bill = bill('SAT', date(2026, 11, 14), '300.00')  # suppliers date bills on any day
    close = bill('NEAR', date(2026, 11, 20), '300.00', doc_day=date(2026, 10, 20))
    small = payment('MO-1', date(2026, 11, 22), amount='8.00', kind='money-out')  # a Sunday bank charge
    assert detectors.unusual_dates([weekday, saturday_bill, close, small], *NOV, config.holidays({})) == []


def test_extra_holidays_come_from_the_environment():
    extra = config.holidays({'SENIOR_REVIEW_HOLIDAYS': '2026-11-18:Company day, nonsense'})
    [found] = detectors.unusual_dates([payment('PV-4', date(2026, 11, 18))], *NOV, extra)
    assert found['comparison']['holiday'] == 'Company day'


# ------------------------------------------------------------------ 5. balances


def test_customer_credit_and_supplier_debit_balances():
    found = detectors.wrong_side_balances([Balance('c1', 'customer', 'Bako Hardware', D('-500.00')),
                                           Balance('s1', 'supplier', 'Sejingkat', D('-20.00')),
                                           Balance('c2', 'customer', 'Normal', D('900.00')),
                                           Balance('c3', 'customer', 'Rounding', D('-0.50'))], '2026-11')
    assert [(f['record']['party'], f['comparison']['side']) for f in found] == [('Bako Hardware', 'customer'),
                                                                                  ('Sejingkat', 'supplier')]
    assert 'credit balance of MYR 500.00' in found[0]['title'] and found[0]['record']['href'] == 'contacts/c1'
    assert 'debit balance' in found[1]['title']


# ------------------------------------------------------------------ 6. duplicate payments


def test_same_amount_to_same_supplier_within_the_window():
    [found] = detectors.duplicate_payments([payment('PV-A', date(2026, 11, 20)), payment('PV-B', date(2026, 11, 26))], *NOV)
    assert found['severity'] == 'high' and found['comparison']['days'] == 6
    assert found['comparison']['first']['number'] == 'PV-A' and not found['comparison']['sameBill']
    [same] = detectors.duplicate_payments([payment('PV-A', date(2026, 11, 20), targets={'b1'}),
                                           payment('PV-B', date(2026, 11, 21), targets={'b1'})], *NOV)
    assert same['comparison']['sameBill'] and 'same bill' in same['reason']


def test_duplicate_payment_negative_cases():
    far = [payment('PV-A', date(2026, 11, 1)), payment('PV-B', date(2026, 11, 20))]          # 19 days apart
    other = [payment('PV-A', date(2026, 11, 20)), payment('PV-B', date(2026, 11, 22), party='sup-2')]
    amount = [payment('PV-A', date(2026, 11, 20)), payment('PV-B', date(2026, 11, 22), amount='1118.41')]
    before = [payment('PV-A', date(2026, 10, 2)), payment('PV-B', date(2026, 10, 5))]         # both before November
    for case in (far, other, amount, before):
        assert detectors.duplicate_payments(case, *NOV) == []


# ------------------------------------------------------------------ 7. manual journals


def journal(lines, number='JV-1', day=date(2026, 11, 27)):
    return Posting(key=f'typed:{number}', kind='journal-entry', number=number, party_key=None, party=None,
                   document_date=day, ledger_date=day, total=D('3000'), href=f'ledger?section=journals&q=J-{number}',
                   lines=tuple(lines))


def test_manual_journal_to_bank_or_suspense():
    to_bank = journal([Line('1010', 'Bank', 'asset', debit=D('3000'), bank=True),
                       Line('4110', 'Other Income', 'income', credit=D('3000'))])
    to_suspense = journal([Line('1900', 'Suspense', 'asset', debit=D('3000'), suspense=True),
                           Line('4110', 'Other Income', 'income', credit=D('3000'))], 'JV-2')
    found = detectors.manual_bank_journals([to_bank, to_suspense], *NOV)
    assert [f['record']['number'] for f in found] == ['JV-1', 'JV-2']
    assert 'a bank or cash account' in found[0]['reason'] and 'a suspense account' in found[1]['reason']
    assert [line['flag'] for line in found[0]['comparison']['lines']] == ['bank', None]


def test_manual_journal_negative_cases():
    accrual = journal([Line('6100', 'Rent', 'expense', debit=D('3000')), Line('2020', 'Accrued', 'liability', credit=D('3000'))])
    old = journal([Line('1010', 'Bank', 'asset', debit=D('3000'), bank=True)], day=date(2026, 10, 30))
    assert detectors.manual_bank_journals([accrual, old], *NOV) == []


# ------------------------------------------------------------------ all together


def test_run_all_orders_by_severity_and_ids_are_stable():
    books = Books(bills=history() + [bill('BIG', date(2026, 11, 17), '4620.00')],
                  payments=[payment('PV-A', date(2026, 11, 20)), payment('PV-B', date(2026, 11, 26))],
                  expenses=[bill('TA', date(2026, 11, 12), '5000.00')])
    first = detectors.run_all(books, *NOV, '2026-11', {})
    again = detectors.run_all(books, *NOV, '2026-11', {})
    assert [f['severity'] for f in first] == ['high', 'medium', 'low']
    assert [f['id'] for f in first] == [f['id'] for f in again]
    assert all(review.ID_PATTERN.match(f['id']) and f['period'] == '2026-11' for f in first)


def test_inbox_item_carries_the_decision_actions_and_the_comparison():
    [found] = detectors.amount_outliers(history() + [bill('BIG', date(2026, 11, 17), '4620.00')], *NOV)
    found['period'] = '2026-11'
    entry = review._inbox_item(found)
    assert entry['kind'] == 'SENIOR_REVIEW' and entry['id'] == found['id']
    assert [a['label'] for a in entry['actions']] == ['Open record', 'Looks fine', 'Needs follow-up']
    assert entry['actions'][1]['path'] == f"/api/review/anomalies/{found['id']}/decision"
    assert entry['actions'][1]['body'] == {'decision': 'looks_fine', 'period': '2026-11'}
    assert entry['review']['comparison']['type'] == 'amount' and entry['evidence'][-1]['label'] == 'Next step'


def test_period_validation():
    with pytest.raises(review.ReviewError):
        review.resolve_period(None, 't', 'November', date(2026, 11, 29))


def test_record_links_open_a_page_that_exists():
    """Audit 2026-11-29: a typed journal entry linked to bank-entries/<id>?type=journal-entry, which the app refuses
    ("This document type is unavailable in this section"). Journals open in the ledger instead."""
    from services.anomalies import books
    assert books._href('bill', 'b1') == 'purchases/b1?type=bill'
    assert books._href('money-out', 'm1') == 'bank-entries/m1?type=money-out'
    assert books._href('journal-entry', 'd1', 'j1') == 'ledger?section=journals&q=j1'
    assert books._href('journal-entry', 'd1') == 'ledger?section=journals'
    assert books.journal_href('j2') == 'ledger?section=journals&q=j2'
