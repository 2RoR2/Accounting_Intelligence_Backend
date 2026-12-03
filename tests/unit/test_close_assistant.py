"""Month-end close assistant pieces that need no database: recurring-bill detection, the score, the request list and
its model wording guard, period helpers and the inbox registration."""
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

import main  # noqa: F401  (route modules import main first, as the app does)
from services.close import checks, common, missing, service
from services.close.common import Period
from services.insights.fraud import Context, Doc

NOVEMBER = Period('2026-11', date(2026, 11, 1), date(2026, 11, 30), 'open', 'p-1')


class NoTables:
    """A database with none of the optional tables, so only the documents in the context are read."""

    sql = ''

    def execute(self, sql, params=None):
        self.sql = sql
        return self

    def fetchone(self):
        return {'ok': False} if 'to_regclass' in self.sql else None

    def fetchall(self):
        return []


def _bill(day: date, total: str, supplier='Kenyalang Cleaning Services', status='completed', ident=None):
    return Doc(id=ident or f'{supplier}-{day}', code=f'INVOICE_{day:%m%d}', kind='invoice',
               category='accounts_payable', status=status, uploaded_at=datetime(2026, 11, 1, tzinfo=UTC),
               counterparty=supplier, number=f'KCS-{day:%m%d}', total=Decimal(total), doc_date=day)


def _kenyalang():
    return Context([_bill(date(2026, 8, 24), '455.00'), _bill(date(2026, 9, 24), '460.00'),
                    _bill(date(2026, 10, 23), '465.00')])


def test_recurring_bill_missing_this_month_is_explained_with_its_pattern():
    [entry] = missing.recurring_items(NoTables(), 't', NOVEMBER, _kenyalang(), date(2026, 12, 2))
    assert entry['kind'] == 'recurring_bill' and entry['severity'] == 'medium' and entry['basis'] == 'Pattern'
    assert entry['reason'] == ('Kenyalang Cleaning Services billed 3 of the last 3 months (Aug, Sep, Oct) around the '
                               '24th, about RM 460.00; nothing for November yet.')
    assert entry['date'] == '2026-11-24' and entry['amount'] == '460.00' and entry['need'] == 'the November bill'
    assert [e['href'] for e in entry['evidence']] == [
        'documents/Kenyalang Cleaning Services-2026-08-24', 'documents/Kenyalang Cleaning Services-2026-09-24',
        'documents/Kenyalang Cleaning Services-2026-10-23']  # oldest first, as the reason lists the months


def test_recurring_bill_is_not_expected_before_its_usual_day_has_passed():
    assert missing.recurring_items(NoTables(), 't', NOVEMBER, _kenyalang(), date(2026, 11, 20)) == []
    assert len(missing.recurring_items(NoTables(), 't', NOVEMBER, _kenyalang(), date(2026, 11, 27))) == 1


def test_recurring_bill_needs_every_one_of_the_last_three_months_and_no_bill_this_month():
    ctx = _kenyalang()
    ctx.docs.pop(1)  # no September bill
    assert missing.recurring_items(NoTables(), 't', NOVEMBER, ctx, date(2026, 12, 2)) == []
    received = _kenyalang()
    received.docs.append(_bill(date(2026, 11, 25), '470.00', status='extracted'))  # arrived, not reviewed yet
    assert missing.recurring_items(NoTables(), 't', NOVEMBER, received, date(2026, 12, 2)) == []


def test_recurring_bill_with_varying_amounts_gives_a_range():
    ctx = Context([_bill(date(2026, 8, 3), '995.50'), _bill(date(2026, 9, 2), '6959.15'),
                   _bill(date(2026, 10, 2), '5498.90')])
    [entry] = missing.recurring_items(NoTables(), 't', NOVEMBER, ctx, date(2026, 12, 2))
    assert 'between RM 995.50 and RM 6,959.15' in entry['reason'] and 'around the 2nd' in entry['reason']


def test_missing_documents_leave_out_recurring_bills_when_ai_is_off():
    assert missing.missing_documents(NoTables(), 't', NOVEMBER, _kenyalang(), date(2026, 12, 2), ai=False) == []
    assert len(missing.missing_documents(NoTables(), 't', NOVEMBER, _kenyalang(), date(2026, 12, 2), ai=True)) == 1


@pytest.mark.parametrize('text,cash', [('ATM CASH WITHDRAWAL KCH', True), ('CDM WD 1234', True),
                                       ('Cash withdrawal counter', True), ('IBG TRF BORNEO OFFICE', False),
                                       ('Bank service charge', False), ('TARIK TUNAI ATM', True)])
def test_cash_withdrawal_wording(text, cash):
    assert bool(missing.CASH_WITHDRAWAL.search(text)) is cash


def test_score_counts_only_checks_that_ran_and_lists_blocking_failures():
    items = [checks.check('a', 'A', True, blocking=True, detail=''),
             checks.check('b', 'B', False, blocking=True, detail='', fix={'label': 'Fix', 'path': 'x'}),
             checks.check('c', 'C', False, blocking=False, detail=''),
             checks.check('d', 'D', None, blocking=True, detail='off')]
    assert [c['status'] for c in items] == ['pass', 'fail', 'fail', 'off']
    assert items[0]['fix'] is None and items[1]['fix'] == {'label': 'Fix', 'path': 'x'}
    assert checks.score(items) == {'passed': 1, 'total': 3, 'percent': 33, 'label': '1 of 3 checks pass',
                                   'blockingFailures': ['b']}


def test_ai_checks_are_off_without_ai_assist():
    assert checks.recurring_present([], NOVEMBER, ai=False)['status'] == 'off'
    assert checks.fraud_explained(NoTables(), 't', Context([]), NOVEMBER, ai=False)['status'] == 'off'


def test_documents_reviewed_counts_documents_dated_in_the_period_only():
    ctx = Context([_bill(date(2026, 11, 5), '10.00', status='extracted', ident='a'),
                   _bill(date(2026, 11, 6), '10.00', status='in_review', ident='b'),
                   _bill(date(2026, 10, 6), '10.00', status='extracted', ident='c'),
                   _bill(date(2026, 11, 7), '10.00', status='completed', ident='d')])
    result = checks.documents_reviewed(ctx, NOVEMBER)
    assert result['status'] == 'fail' and result['count'] == 2
    assert 'waiting for approval' in result['detail'] and result['fix']['path'] == 'documents?lane=to-review'


def _items():
    return [{'kind': 'cash_withdrawal', 'date': '2026-11-25', 'amount': '300.00', 'currency': 'MYR',
             'payee': 'ATM CASH WITHDRAWAL KCH', 'need': 'receipts for what the cash was spent on'},
            {'kind': 'recurring_bill', 'date': '2026-11-24', 'amount': '460.00', 'currency': 'MYR',
             'payee': 'Kenyalang Cleaning Services', 'need': 'the November bill'}]


def test_request_list_is_one_line_per_item_and_copy_only():
    result = service.request_list(_items(), NOVEMBER, 'KNT Sdn Bhd', 'Aisha')
    assert result['lines'] == ['25 Nov 2026 · RM 300.00 · ATM CASH WITHDRAWAL KCH · receipts for what the cash was '
                               'spent on',
                               'around 24 Nov 2026 · about RM 460.00 · Kenyalang Cleaning Services · the November bill']
    assert result['body'].startswith('Hi KNT Sdn Bhd team,\n\nTo close November 2026')
    assert '1. 25 Nov 2026' in result['body'] and result['body'].endswith('Aisha')
    assert result['wording'] == 'template' and 'does not send' in result['note']
    assert result['subject'] == 'Documents needed to close November 2026'
    empty = service.request_list([], NOVEMBER, 'KNT', 'Aisha')
    assert empty['count'] == 0 and empty['body'] == ''


def test_request_list_model_wording_is_used_only_when_it_keeps_placeholders_and_adds_no_digits():
    service._wording_cache.clear()
    good = {'greeting': 'Hello {{client}}! For {{period}} we are missing a few documents.',
            'closing': 'Many thanks,\n{{sender}}'}
    result = service.request_list(_items(), NOVEMBER, 'KNT', 'Aisha', use_model=True,
                                  complete=lambda *_a, **_k: (good, None))
    assert result['wording'] == 'model' and result['body'].startswith('Hello KNT! For November 2026')
    assert '25 Nov 2026 · RM 300.00' in result['body']  # the items are never reworded
    for bad in ({'greeting': 'Hi {{client}}, send 3 receipts for {{period}}', 'closing': '{{sender}}'},
                {'greeting': 'Hi {{client}} for {{period}}', 'closing': 'Thanks'},
                {'greeting': 'Hi {{client}} {{period}} see https://x.test', 'closing': '{{sender}}'},
                'not json'):
        service._wording_cache.clear()
        fallback = service.request_list(_items(), NOVEMBER, 'KNT', 'Aisha', use_model=True,
                                        complete=lambda *_a, bad=bad, **_k: (bad, None))
        assert fallback['wording'] == 'template' and fallback['body'].startswith('Hi KNT team')

    def broken(*_args, **_kwargs):
        raise RuntimeError('provider down')
    service._wording_cache.clear()
    assert service.request_list(_items(), NOVEMBER, 'KNT', 'Aisha', use_model=True,
                                complete=broken)['wording'] == 'template'


def test_request_templates_hold_no_digits_of_their_own():
    from services.insights.inbox import bind_numbers
    bind_numbers(service.GREETING + service.CLOSING, {name: '' for name in service.WORDING_PLACEHOLDERS})


def test_sign_off_state_explains_why_not():
    passing = {'blockingFailures': []}
    admin, accountant = {'role': 'local_admin'}, {'role': 'accountant'}
    assert service._sign_off_state(admin, NOVEMBER, passing) == {'allowed': True, 'reason': None}
    assert 'local admin' in service._sign_off_state(accountant, NOVEMBER, passing)['reason']
    assert 'blocking' in service._sign_off_state(admin, NOVEMBER, {'blockingFailures': ['bank_matched']})['reason']
    calendar = Period('2026-12', date(2026, 12, 1), date(2026, 12, 31), None, None)
    assert 'no accounting period' in service._sign_off_state(admin, calendar, passing)['reason']
    closed = Period('2026-11', date(2026, 11, 1), date(2026, 11, 30), 'closed', 'p-1')
    assert 'already closed' in service._sign_off_state(admin, closed, passing)['reason']


def test_period_helpers():
    assert NOVEMBER.label == 'November 2026' and NOVEMBER.month_name == 'November'
    assert Period('FY26-Q4', date(2026, 10, 1), date(2026, 12, 31), 'open', 'x').label == 'FY26-Q4'
    assert common.previous_months(date(2026, 1, 1), 3) == [(2025, 12), (2025, 11), (2025, 10)]
    assert [common.ordinal(d) for d in (1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 31)] == \
        ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '23rd', '31st']
    assert common.rm(Decimal('1284.6')) == 'RM 1,284.60' and common.rm(Decimal(-5), 'USD') == '-USD 5.00'
    assert common.sentence('account …9901 is open') == 'Account …9901 is open'


def test_period_codes_are_validated():
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        common.resolve_period(NoTables(), 't', "2026-11'; drop table x")
    assert error.value.status_code == 422
    with pytest.raises(HTTPException) as error:
        common.resolve_period(NoTables(), 't', 'not-a-period')
    assert error.value.status_code == 404
    calendar = common.resolve_period(NoTables(), 't', '2026-02')
    assert calendar.ends_on == date(2026, 2, 28) and calendar.id is None and calendar.status is None


def test_missing_document_ids_are_stable_and_kind_specific():
    assert missing.fingerprint('bank_payment', 'x') == missing.fingerprint('bank_payment', 'x')
    assert missing.fingerprint('bank_payment', 'x') != missing.fingerprint('cash_withdrawal', 'x')
    assert len(missing.fingerprint('bank_payment', 'x')) == 20


def test_inbox_registers_the_close_kinds_sort_order():
    from services.close import inbox as close_inbox
    from services.insights import inbox
    close_inbox._register_order()
    assert inbox.KIND_ORDER['CLOSE_MISSING_DOCS'] > inbox.KIND_ORDER['CLOSE_BLOCKER']
    assert inbox.KIND_ORDER['CLOSE_READY'] > inbox.KIND_ORDER['CLOSE_MISSING_DOCS']


def test_bank_line_links_name_the_period_and_the_line():
    """Audit 2026-11-29: "Match bank lines" for October opened every unmatched line of every month."""
    from datetime import date as _date
    from services.close.common import Period, unmatched_bank_lines
    october = Period('2026-10', _date(2026, 10, 1), _date(2026, 10, 31), 'open', 'p1')
    assert unmatched_bank_lines(october) == 'reconciliation?status=unmatched&period=2026-10'
    assert unmatched_bank_lines(october, 'abc') == 'reconciliation?status=unmatched&period=2026-10&line=abc'
