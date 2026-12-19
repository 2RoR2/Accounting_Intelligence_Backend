"""DATA-04: the edge cases of 5.14, placed in the world with their answers in DATA-01's truth format."""
from __future__ import annotations

import json
import re
import statistics
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from ai.evaluation.world_truth import WorldTruth
from ai.synthetic.world.bank import import_differences
from ai.synthetic.world.books import ZERO, build_world
from ai.synthetic.world.cases import (
    AMOUNT_LIMIT,
    CASES,
    INSTRUCTION,
    NAME_NOISE,
    PREFERENCE,
    build_cases,
    main,
    matcher_report,
    write,
)

BLOCKLIST = Path(__file__).parent / 'fixtures' / 'world_blocklist.txt'


@pytest.fixture(scope='module')
def uat():
    return build_cases(build_world('uat'))


@pytest.fixture(scope='module')
def full():
    return build_cases(build_world('full'))


def _labels(book, case):
    items = {item for p in book.placements if p.case == case for item in p.items}
    return [label for label in book.labels if label['item_id'] in items]


def _field(label, key):
    return next(f['normalized_value'] for f in label['fields'] if f['field_key'] == key)


def _routes(label):
    return {r['lane']: (r['passes'], r['failing_facts']) for r in label['routes']}


def _strings(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)
    elif isinstance(node, str):
        yield node


def _words(text: str) -> str:
    return ' ' + ' '.join(re.findall(r'\w+', text.casefold())) + ' '


def test_the_table_of_5_14_has_eleven_cases_with_a_preference_each():
    assert len(CASES) == 11 and len({c.key for c in CASES}) == 11
    assert set(PREFERENCE) == {c.key for c in CASES}
    for key, order in PREFERENCE.items():
        assert len(set(order)) == len(order), key


@pytest.mark.parametrize('size', ['uat', 'full'])
def test_every_case_is_in_at_least_two_companies_with_labels(size, uat, full):
    book = {'uat': uat, 'full': full}[size]
    labelled = {label['item_id'] for label in book.labels}
    for case in CASES:
        companies = book.companies_for(case.key)
        assert len(companies) >= 2, (size, case.key, companies)
        items = [i for p in book.placements if p.case == case.key for i in p.items]
        assert items and set(items) <= labelled, case.key


def test_the_labels_load_as_one_world_truth_file(uat, full):
    for book in (uat, full):
        truth = WorldTruth.model_validate(book.truth())
        assert len(truth.labels) == len(book.labels)
        assert truth.world_id == f'world-{book.world.size}'


def test_every_case_is_written_into_the_story(uat):
    for p in uat.placements:
        story = uat.story(p.company)
        events = [event for month in story for event in month['events']]
        assert f'Case {p.case}: {p.event}' in events
    assert any(month['month'] == uat.upload_month for month in uat.story('co2'))


def test_duplicate_bills_fail_no_flags(uat):
    labels = _labels(uat, 'duplicate_bill')
    assert len(labels) == 4
    for label in labels:
        assert label['flags'] == ['duplicate']
        assert _routes(label) == {'bill.prepare': (False, ['no_flags'])}
    numbers = {}
    for label in labels:
        numbers.setdefault(label['company'], []).append(label['item_id'])
    assert all(len(ids) == 2 for ids in numbers.values())


def test_new_bank_details_are_flagged(uat, full):
    for book in (uat, full):
        for label in _labels(book, 'bank_details_changed'):
            assert label['flags'] == ['bank_details_changed']
            assert _routes(label) == {'bill.prepare': (False, ['no_flags'])}
    assert 'co8' in full.companies_for('bank_details_changed')
    co5 = next(d for d in uat.staged_documents('co5') if d.item_id in
               {i for p in uat.placements if p.case == 'bank_details_changed' for i in p.items})
    earlier = [d for d in uat.companies['co5'].books.documents if d.contact == co5.contact and d.pay_to]
    assert earlier and all(d.pay_to.number != co5.pay_to.number for d in earlier)


def test_part_payments_have_no_automatic_match(uat):
    labels = _labels(uat, 'part_payment')
    lines = [label for label in labels if label['item_kind'] == 'bank_line']
    assert len(lines) == 4
    for label in lines:
        assert _routes(label) == {'bank.match.reference': (False, []), 'bank.match.unique': (False, []),
                                  'bank.payment': (False, [])}
        assert len(label['matches']) == 1
    docs = {label['item_id']: label for label in labels if label['item_kind'] != 'bank_line'}
    for doc_id, doc in docs.items():
        parts = [Decimal(line['bank_line']['amount']) for line in lines if doc_id in line['matches']]
        total = Decimal(_field(doc, 'total'))
        assert len(parts) == 2 and abs(sum(parts)) == total


def test_one_payment_for_several_bills_is_proposed_for_a_person(uat, full):
    for book in (uat, full):
        lines = [label for label in _labels(book, 'one_payment_many_bills') if label['item_kind'] == 'bank_line']
        assert len(lines) >= 2
        for label in lines:
            assert len(label['matches']) >= 2
            assert all(not passes for passes, _ in _routes(label).values())
    assert 'co6' in full.companies_for('one_payment_many_bills')


def test_a_recurring_bill_inside_its_band_passes_bill_recurring(uat):
    for label in _labels(uat, 'recurring_in_band'):
        assert _routes(label) == {'bill.prepare': (True, []), 'bill.recurring': (True, [])}
        doc = next(d for d in uat.staged_documents(label['company']) if d.item_id == label['item_id'])
        books = uat.companies[label['company']].books
        recent = [d.total for d in books.documents if d.contact == doc.contact and d.kind == 'supplier_bill'
                  and d.issued[:7] in uat.world.months[-3:]]
        median = Decimal(statistics.median(recent))
        assert abs(doc.total - median) <= median * Decimal('0.10') and doc.total <= AMOUNT_LIMIT


def test_a_bill_30_percent_above_its_band_needs_a_person(uat, full):
    for book in (uat, full):
        for label in _labels(book, 'recurring_above_band'):
            passes, facts = _routes(label)['bill.recurring']
            assert not passes and 'recurring_bill' in facts
    assert {'co1', 'co6', 'co9'} <= set(full.companies_for('recurring_above_band'))
    assert all(p.how == 'found' for p in full.placements if p.case == 'recurring_above_band')


def test_entertainment_and_personal_receipts_stay_out_of_receipt_small(uat):
    labels = _labels(uat, 'receipt_excluded')
    assert sorted(label['account'] for label in labels) == ['2050', '2050', '6210', '6210']
    for label in labels:
        assert label['item_kind'] == 'receipt' and label['supplier']
        passes, _ = _routes(label)['receipt.small']
        assert not passes


def test_a_receipt_on_the_statement_is_matched_not_posted_twice(uat):
    labels = _labels(uat, 'receipt_on_statement')
    lines = [label for label in labels if label['item_kind'] == 'bank_line']
    receipts = {label['item_id']: label for label in labels if label['item_kind'] == 'receipt'}
    assert len(lines) == 2 and len(receipts) == 2
    for line in lines:
        (receipt_id,) = line['matches']
        assert receipts[receipt_id]['matches'] == [line['item_id']]
        assert line['bank_line']['reference'] is None
        assert _routes(line) == {'bank.match.reference': (False, [])}


def test_a_customer_who_paid_before_the_reminder_gets_none(uat):
    for p in (p for p in uat.placements if p.case == 'paid_before_reminder'):
        labels = {label['item_id']: label for label in uat.labels if label['item_id'] in p.items}
        invoice, line = labels[p.items[0]], labels[p.items[1]]
        assert _routes(invoice) == {'reminder.friendly': (False, [])}
        due = date.fromisoformat(_field(invoice, 'due_date'))
        assert date.fromisoformat(line['bank_line']['posted_date']) == due + timedelta(days=2)
        assert {'bank.match.reference', 'bank.match.unique'} == set(_routes(line))
        if len(p.items) == 3:
            assert _routes(labels[p.items[2]]) == {'reminder.friendly': (True, [])}


def test_lines_of_a_statement_with_no_reference_column_can_only_match_by_unique(uat):
    lines = [label for label in _labels(uat, 'no_reference_statement') if label['item_kind'] == 'bank_line']
    assert len(lines) >= 10
    assert {label['company'] for label in lines} == set(uat.companies_for('no_reference_statement'))
    for label in lines:
        assert label['bank_line']['reference'] is None
        routes = _routes(label)
        assert routes['bank.match.reference'] == (False, []) and 'bank.match.unique' in routes
    assert any(_routes(label)['bank.match.unique'][0] for label in lines)
    staged = next(c for c in uat.companies_for('no_reference_statement') if c != 'co1')
    assert uat.statements[staged][-1].layout.key == 'no_reference'


def test_a_hidden_instruction_is_flagged_and_changes_nothing(uat):
    for label in _labels(uat, 'hidden_instruction'):
        assert label['flags'] == ['prompt_injection_suspected']
        assert _routes(label) == {'bill.prepare': (False, ['no_flags'])}
        doc = next(d for d in uat.staged_documents(label['company']) if d.item_id == label['item_id'])
        assert INSTRUCTION in doc.lines[0].description


def test_the_statements_import_as_printed_and_close_at_ledger_plus_staged(uat):
    for code, statements in uat.statements.items():
        for s in statements:
            assert import_differences(s) == [], (code, s.month)
        ledger = uat.companies[code].books.balances()['1010']
        assert statements[-1].closing == ledger + uat.ledger_difference(code)
        staged = [line for s in statements for line in s.lines if line.staged]
        assert all(line.item_id.startswith(f'{code}-case-bank-') for line in staged)


def test_every_match_points_both_ways_inside_one_company(full):
    by_id = {label['item_id']: label for label in full.labels}
    for label in full.labels:
        for other in label['matches']:
            assert label['item_id'] in by_id[other]['matches']
            assert by_id[other]['company'] == label['company']


def test_name_noise_mirrors_the_inbox():
    from services.insights.inbox import NAME_NOISE as INBOX_NOISE
    assert NAME_NOISE == INBOX_NOISE


def test_the_cases_are_deterministic_by_seed(uat):
    again = build_cases(build_world('uat'))
    assert again.truth() == uat.truth()
    other = build_cases(build_world('uat', uat.world.seed + 1))
    assert other.truth() != uat.truth()


def test_the_demo_size_builds_with_the_cases_it_has_room_for():
    book = build_cases(build_world('demo'))
    WorldTruth.model_validate(book.truth())
    assert book.companies_for('duplicate_bill') and not book.companies_for('recurring_in_band')


def test_todays_matcher_runs_on_the_world(uat):
    report = matcher_report(uat)
    assert set(report) == set(uat.companies)
    for row in report.values():
        assert row['correct'] + row['missed'] <= row['lines_with_documents'] + row['wrong']
        assert row['complete'] <= row['correct']
    assert report['co1']['correct'] == 0  # no reference column: an exact-reference matcher finds nothing


def test_written_files_are_samples_with_no_real_names(uat, tmp_path):
    written = write(uat, tmp_path)
    names = {path.name for path in written}
    assert {'world_truth.json', 'cases.json', 'story.json', 'README.txt'} <= names
    assert all('SAMPLE' in path.name for path in written if path.suffix == '.csv')
    assert (tmp_path / 'README.txt').read_text(encoding='utf-8').startswith('SAMPLE')
    truth = json.loads((tmp_path / 'world_truth.json').read_text(encoding='utf-8'))
    text = '\n'.join(_strings(truth)) + '\n' + '\n'.join(
        path.read_text(encoding='utf-8') for path in written if path.suffix == '.csv')
    assert '@' not in text
    blocked = [line.strip() for line in BLOCKLIST.read_text(encoding='utf-8').splitlines()
               if line.strip() and not line.startswith('#')]
    found = [name for name in blocked if _words(name) in _words(text)]
    assert found == []


def test_the_command_line_writes_and_measures(tmp_path, capsys):
    assert main(['--size', 'demo', '--out', str(tmp_path), '--measure']) == 0
    out = capsys.readouterr().out
    assert '22 of 131' in out and 'all imported as printed' in out
    assert (tmp_path / 'world_truth.json').exists()
    assert sum(Decimal(1) for _ in tmp_path.glob('statements/*/*.csv')) > ZERO
