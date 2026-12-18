"""DATA-01: world truth labels, their validator and the per-lane scorer.

The hand-count fixture (fixtures/world_truth_handcount) is 20 labels for one synthetic café, co1, and 30
stored proposals. HAND_COUNT was counted by hand from the two files, proposal by proposal, before the scorer
was run; docs/specs/DATA-01.md shows the working.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ai.evaluation import world_score
from ai.evaluation.world_score import StoredProposals, load_proposals, render, score
from ai.evaluation.world_truth import (
    SCHEMA_PATH,
    WorldTruth,
    load_world_truth,
    read_json,
    render_schema,
)

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'world_truth_handcount'
LABELS = FIXTURE / 'labels.json'
PROPOSALS = FIXTURE / 'proposals.json'

# lane: (proposals, unlabelled, agreed, labelled, automatic errors, automatic, covered, eligible, expected,
#        correct covered, unrecognised fact names, unlabelled automatic, off-lane)
HAND_COUNT = {
    'bank.match.reference': (4, 0, 3, 4, 0, 2, 2, 8, 2, 2, 2, 0, 0),
    'bank.match.unique':    (2, 0, 1, 2, 1, 2, 2, 8, 2, 1, 0, 0, 0),
    'bank.payment':         (2, 0, 1, 2, 1, 2, 2, 8, 2, 1, 0, 0, 0),
    'bank.charge':          (3, 0, 2, 3, 1, 2, 2, 8, 2, 1, 1, 0, 0),
    'bill.prepare':         (6, 0, 4, 6, 2, 4, 4, 7, 4, 2, 0, 0, 0),
    'bill.known_supplier':  (3, 0, 2, 3, 0, 1, 1, 7, 1, 1, 0, 0, 0),
    'bill.recurring':       (3, 0, 2, 3, 1, 2, 2, 7, 1, 1, 0, 0, 0),
    'receipt.small':        (3, 0, 2, 3, 1, 2, 2, 3, 1, 1, 1, 0, 0),
    'reminder.friendly':    (2, 0, 1, 2, 1, 2, 2, 2, 1, 1, 0, 0, 0),
    'request.document':     (2, 1, 1, 1, 0, 1, 1, 8, 1, 1, 0, 1, 0),
}
HAND_KEYS = ('proposals', 'unlabelled', 'agreed', 'labelled', 'automatic_errors', 'automatic', 'covered',
             'eligible', 'expected', 'correct_covered', 'unrecognised_facts', 'unlabelled_automatic', 'off_lane')
HAND_ERRORS = {
    'bank.match.unique': ['p24'],       # a part payment matched automatically
    'bank.payment': ['p26'],            # payment journal to the wrong supplier
    'bank.charge': ['p28'],             # interest posted to the bank-charge account
    'bill.prepare': ['p03', 'p06'],     # a duplicate submitted; a wrong account
    'bill.recurring': ['p11'],          # a bill 30% above its band let through
    'receipt.small': ['p14'],           # an entertainment receipt posted
    'reminder.friendly': ['p17'],       # a reminder to a customer who had paid
}


@pytest.fixture(scope='module')
def report():
    return score(load_world_truth(LABELS), load_proposals(PROPOSALS))


def test_fixture_is_twenty_valid_synthetic_labels():
    world = load_world_truth(LABELS)
    assert len(world.labels) == 20
    assert world.origin == 'SYNTHETIC'
    kinds = [label.item_kind for label in world.labels]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        'supplier_bill': 7, 'receipt': 3, 'sales_invoice': 2, 'bank_line': 8}
    assert '@' not in LABELS.read_text(encoding='utf-8') + PROPOSALS.read_text(encoding='utf-8')


def test_scorer_equals_the_hand_count_per_lane(report):
    for lane, counts in HAND_COUNT.items():
        row = report['lanes'][lane]
        assert tuple(row[key] for key in HAND_KEYS) == counts, lane
        assert row['automatic_error_ids'] == HAND_ERRORS.get(lane, []), lane


def test_scorer_equals_the_hand_count_overall(report):
    assert report['labels'] == 20
    assert report['proposals'] == 30
    assert report['labels_without_proposal'] == ['co1-bank-006']
    totals = report['totals']
    assert (totals['proposals'], totals['unlabelled'], totals['labelled']) == (30, 1, 29)
    assert (totals['agreed'], totals['automatic'], totals['automatic_errors']) == (19, 20, 8)
    assert totals['agreement'] == round(19 / 29, 4)
    assert report['lanes']['bill.prepare']['agreement'] == round(4 / 6, 4)
    assert report['lanes']['bill.prepare']['coverage'] == round(4 / 7, 4)
    assert report['lanes']['bill.prepare']['correct_coverage'] == round(2 / 7, 4)
    assert (totals['unrecognised_facts'], totals['unlabelled_automatic'], totals['off_lane']) == (4, 1, 0)
    assert report['lanes']['bank.match.reference']['unrecognised_fact_names'] == ['amount_mismatch', 'no_reference']


def test_printed_report_carries_the_replay_heading_and_counts(report, capsys):
    text = render(report)
    assert text.splitlines()[0] == "Replay evidence from synthetic data. Not from SAIC's accountants."
    assert 'bill.prepare' in text and '4/6 (66.7%)' in text and '2 of 4 automatic' in text
    assert '19/29 (65.5%)' in text and '8 of 20 automatic +1 unlabelled' in text
    assert 'Correct coverage' in text and 'Unrecognised facts' in text
    assert world_score.main(['--labels', str(LABELS), '--proposals', str(PROPOSALS), '--json']) == 0
    assert json.loads(capsys.readouterr().out)['totals']['automatic_errors'] == 8


def test_committed_schema_is_generated_and_reuses_ground_truth_types():
    assert SCHEMA_PATH.read_text(encoding='utf-8') == render_schema()
    schema = json.loads(render_schema())
    assert 'GoldLabel' not in schema['$defs']
    props = schema['$defs']['WorldLabel']['properties']
    assert props['fields']['items']['$ref'] == 'urn:cos40005:module2:ground_truth:1.0.0#/$defs/GoldLabel'
    assert props['repeated_groups']['items']['$ref'].endswith('ground_truth:1.0.0#/$defs/RepeatedGroup')
    assert 'LineAnnotations' not in schema['$defs'] and 'Row' not in schema['$defs']
    lane_enum = schema['$defs']['Route']['properties']['lane']['enum']
    assert 'bill.recurring' in lane_enum and len(lane_enum) == 10


def world_data():
    return read_json(LABELS)


def label(data, item_id):
    return next(item for item in data['labels'] if item['item_id'] == item_id)


def bad_lane(data):
    label(data, 'co1-bill-001')['routes'][0]['lane'] = 'bill.autopost'


def bad_fact(data):
    label(data, 'co1-bill-003')['routes'][0]['failing_facts'] = ['no_duplicates']


def fact_lane_does_not_use(data):
    label(data, 'co1-rcpt-002')['routes'][0]['failing_facts'] = ['supplier_level']


def passing_route_with_facts(data):
    label(data, 'co1-bill-001')['routes'][0]['failing_facts'] = ['no_flags']


def lane_for_another_item_kind(data):
    label(data, 'co1-rcpt-001')['routes'][0]['lane'] = 'bill.prepare'


def no_route(data):
    label(data, 'co1-bill-001')['routes'] = []


def email_as_supplier(data):
    label(data, 'co1-bill-001')['supplier'] = 'name+co1-sup-001@example.com'


def one_way_match(data):
    label(data, 'co1-bank-003')['matches'] = []


def unknown_match(data):
    label(data, 'co1-bank-008')['matches'] = ['co1-bill-999']


def document_matches_document(data):
    label(data, 'co1-bill-002')['matches'] = ['co1-bill-006']
    label(data, 'co1-bill-006')['matches'] = ['co1-bill-002']


def match_across_companies(data):
    label(data, 'co1-bank-008')['company'] = 'co2'
    label(data, 'co1-bank-008')['matches'] = ['co1-bill-006']
    label(data, 'co1-bill-006')['matches'] = ['co1-bank-008']


def field_not_on_a_bill(data):
    field = copy.deepcopy(label(data, 'co1-bill-001')['fields'][0])
    field.update(field_key='merchant_name', value_type='text')
    label(data, 'co1-bill-001')['fields'].append(field)


def bank_line_with_fields(data):
    label(data, 'co1-bank-002')['fields'] = copy.deepcopy(label(data, 'co1-bill-001')['fields'])


def sales_invoice_as_bill(data):
    label(data, 'co1-inv-001')['document_type'] = 'bill'


def duplicate_item(data):
    data['labels'].append(copy.deepcopy(label(data, 'co1-bank-002')))


def real_origin(data):
    data['origin'] = 'REAL'


def line_cell_not_allowed(data):  # finding 2: rows use the dictionary's line scope
    row = label(data, 'co1-bill-005')['line_items']['rows'][0]
    row['cells'][0].update(field_key='merchant_name', value_type='text')


def tax_group_field_not_allowed(data):  # finding 2: groups use their own scope
    label(data, 'co1-bill-005')['repeated_groups'][0]['labels'][0].update(field_key='description',
                                                                          value_type='text')


def duplicate_group(data):
    groups = label(data, 'co1-bill-005')['repeated_groups']
    groups.append(dict(copy.deepcopy(groups[0]), printed_order=2))


def document_without_line_items(data):
    label(data, 'co1-bill-001')['line_items'] = None


def bank_line_with_line_items(data):
    label(data, 'co1-bank-002')['line_items'] = copy.deepcopy(label(data, 'co1-bill-001')['line_items'])


def bill_without_supplier(data):  # finding 8
    label(data, 'co1-bill-006')['supplier'] = None


def receipt_without_account(data):  # finding 8
    label(data, 'co1-rcpt-001')['account'] = None


def named_lane_fails_with_no_fact(data):  # finding 8: bill lanes have only named conditions
    label(data, 'co1-bill-006')['routes'][0]['failing_facts'] = []


@pytest.mark.parametrize('mutate', [
    bad_lane, bad_fact, fact_lane_does_not_use, passing_route_with_facts, lane_for_another_item_kind, no_route,
    email_as_supplier, one_way_match, unknown_match, document_matches_document, match_across_companies,
    field_not_on_a_bill, bank_line_with_fields, sales_invoice_as_bill, duplicate_item, real_origin,
    line_cell_not_allowed, tax_group_field_not_allowed, duplicate_group, document_without_line_items,
    bank_line_with_line_items, bill_without_supplier, receipt_without_account, named_lane_fails_with_no_fact,
])
def test_validator_rejects(mutate):
    data = world_data()
    WorldTruth.model_validate(data)
    mutate(data)
    with pytest.raises(ValidationError):
        WorldTruth.model_validate(data)


def test_unknown_lane_and_fact_are_named_in_the_error():
    data = world_data()
    bad_lane(data)
    with pytest.raises(ValidationError, match='bill.autopost'):
        WorldTruth.model_validate(data)
    data = world_data()
    bad_fact(data)
    with pytest.raises(ValidationError, match='no_duplicates'):
        WorldTruth.model_validate(data)


def test_duplicate_json_keys_are_refused(tmp_path):
    path = tmp_path / 'labels.json'
    path.write_text('{"schema_version": "1.0.0", "schema_version": "1.0.0"}', encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate JSON object key'):
        load_world_truth(path)


def test_proposals_are_checked():
    data = read_json(PROPOSALS)
    data['proposals'][0]['lane'] = 'bill.autopost'
    with pytest.raises(ValidationError):
        StoredProposals.model_validate(data)
    data = read_json(PROPOSALS)
    data['proposals'].append(dict(data['proposals'][0], proposal_id='p99'))
    with pytest.raises(ValidationError, match='one item and lane'):
        StoredProposals.model_validate(data)
    data = read_json(PROPOSALS)
    data['proposals'][0]['failed_facts'] = ['no_flags']
    with pytest.raises(ValidationError, match='cannot list failed facts'):
        StoredProposals.model_validate(data)


def test_scoring_refuses_proposals_from_another_world():
    stored = load_proposals(PROPOSALS).model_copy(update={'world_id': 'other-world'})
    with pytest.raises(ValueError, match='other-world'):
        score(load_world_truth(LABELS), stored)


def test_rule_details_on_single_proposals():
    world = load_world_truth(LABELS)
    labels = {item.item_id: item for item in world.labels}
    by_id = {p.proposal_id: p for p in load_proposals(PROPOSALS).proposals}
    # A failed condition 5.5 does not name is ignored; the named facts still have to equal the label's.
    assert world_score.agrees(by_id['p15'], labels['co1-rcpt-003'])
    assert not world_score.agrees(by_id['p08'], labels['co1-bill-004'])
    # A lane the label does not list means "should not pass, no named fact fails".
    assert world_score.agrees(by_id['p29'], labels['co1-bank-008'])
    assert not world_score.agrees(by_id['p24'], labels['co1-bank-004'])
    # The right route with the wrong content is still a disagreement.
    assert not world_score.agrees(by_id['p21'], labels['co1-bank-003'])


def test_labels_carry_line_items_and_repeated_groups():  # finding 2
    bill = next(item for item in load_world_truth(LABELS).labels if item.item_id == 'co1-bill-005')
    assert bill.line_items.status == 'LABELLED_ROWS'
    assert [cell.field_key for cell in bill.line_items.rows[0].cells] == [
        'description', 'quantity', 'unit_price', 'line_total']
    assert bill.repeated_groups[0].scope == 'tax_breakdown'


def test_a_bank_lane_may_fail_on_unnamed_conditions_only():  # finding 8 keeps this case valid
    data = world_data()
    assert label(data, 'co1-bank-004')['routes'][0] == {
        'lane': 'bank.match.reference', 'passes': False, 'failing_facts': []}
    WorldTruth.model_validate(data)


def proposal(**changes):
    base = {'proposal_id': 'x1', 'subject_id': 'co1-bank-008', 'lane': 'bank.charge', 'passed': False,
            'failed_facts': [], 'account': None, 'supplier': None, 'customer': None, 'matches': [], 'flags': []}
    return world_score.Proposal.model_validate(dict(base, **changes))


def test_unlisted_lane_failing_on_a_real_fact_agrees():  # finding 1
    bank_008 = next(item for item in load_world_truth(LABELS).labels if item.item_id == 'co1-bank-008')
    assert world_score.agrees(proposal(failed_facts=['period_open']), bank_008)
    assert not world_score.agrees(proposal(passed=True), bank_008)


def score_with(*extra):
    stored = load_proposals(PROPOSALS)
    stored = stored.model_copy(update={'proposals': [*stored.proposals, *extra]})
    return score(load_world_truth(LABELS), stored)


def test_misspelt_fact_is_reported_and_does_not_agree():  # finding 3
    stored = load_proposals(PROPOSALS)
    bill_003 = next(item for item in load_world_truth(LABELS).labels if item.item_id == 'co1-bill-003')
    p12 = next(p for p in stored.proposals if p.proposal_id == 'p12')
    misspelt = p12.model_copy(update={'failed_facts': ['no_flag']})  # the label says no_flags
    assert world_score.agrees(p12, bill_003) and not world_score.agrees(misspelt, bill_003)
    swapped = [misspelt if p.proposal_id == 'p12' else p for p in stored.proposals]
    report = score(load_world_truth(LABELS), stored.model_copy(update={'proposals': swapped}))
    row = report['lanes']['bill.recurring']
    assert (row['unrecognised_facts'], row['unrecognised_fact_names']) == (1, ['no_flag'])
    assert (row['labelled'], row['agreed']) == (3, 1)
    assert report['totals']['unrecognised_facts'] == 5
    line = next(line for line in render(report).splitlines() if line.startswith('bill.recurring'))
    assert line.split()[-2:] == ['1', '-']


def test_off_lane_proposals_are_not_scored():  # finding 4
    off = proposal(proposal_id='x3', subject_id='co1-bank-002', lane='bill.prepare', passed=True)
    report = score_with(off)
    row = report['lanes']['bill.prepare']
    assert (row['proposals'], row['off_lane'], row['off_lane_automatic']) == (7, 1, 1)
    assert (row['labelled'], row['agreed'], row['automatic'], row['automatic_errors']) == (6, 4, 4, 2)
    assert row['covered'] == 4
    line = next(line for line in render(report).splitlines() if line.startswith('bill.prepare'))
    assert '2 of 4 automatic +1 off-lane' in line and line.endswith('1 off-lane')


def test_small_receipt_must_propose_the_same_amount_match():  # finding 5
    stored = load_proposals(PROPOSALS)
    labels = {item.item_id: item for item in load_world_truth(LABELS).labels}
    p15 = next(p for p in stored.proposals if p.proposal_id == 'p15')
    assert world_score.agrees(p15, labels['co1-rcpt-003'])
    assert not world_score.agrees(p15.model_copy(update={'matches': []}), labels['co1-rcpt-003'])
