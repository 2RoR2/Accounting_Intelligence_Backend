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

# lane: (proposals, unlabelled, agreed, labelled, automatic errors, automatic, covered, eligible, expected)
HAND_COUNT = {
    'bank.match.reference': (4, 0, 3, 4, 0, 2, 2, 8, 2),
    'bank.match.unique':    (2, 0, 1, 2, 1, 2, 2, 8, 2),
    'bank.payment':         (2, 0, 1, 2, 1, 2, 2, 8, 2),
    'bank.charge':          (3, 0, 2, 3, 1, 2, 2, 8, 2),
    'bill.prepare':         (6, 0, 4, 6, 2, 4, 4, 7, 4),
    'bill.known_supplier':  (3, 0, 2, 3, 0, 1, 1, 7, 1),
    'bill.recurring':       (3, 0, 2, 3, 1, 2, 2, 7, 1),
    'receipt.small':        (3, 0, 2, 3, 1, 2, 2, 3, 1),
    'reminder.friendly':    (2, 0, 1, 2, 1, 2, 2, 2, 1),
    'request.document':     (2, 1, 1, 1, 0, 1, 1, 8, 1),
}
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
        got = tuple(row[key] for key in ('proposals', 'unlabelled', 'agreed', 'labelled', 'automatic_errors',
                                         'automatic', 'covered', 'eligible', 'expected'))
        assert got == counts, lane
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


def test_printed_report_carries_the_replay_heading_and_counts(report, capsys):
    text = render(report)
    assert text.splitlines()[0] == "Replay evidence from synthetic data. Not from SAIC's accountants."
    assert 'bill.prepare' in text and '4/6 (66.7%)' in text and '2 of 4 automatic' in text
    assert '19/29 (65.5%)' in text and '8 of 20 automatic' in text
    assert world_score.main(['--labels', str(LABELS), '--proposals', str(PROPOSALS), '--json']) == 0
    assert json.loads(capsys.readouterr().out)['totals']['automatic_errors'] == 8


def test_committed_schema_is_generated_and_reuses_ground_truth_types():
    assert SCHEMA_PATH.read_text(encoding='utf-8') == render_schema()
    schema = json.loads(render_schema())
    assert 'GoldLabel' not in schema['$defs']
    fields = schema['$defs']['WorldLabel']['properties']['fields']['items']['$ref']
    assert fields == 'urn:cos40005:module2:ground_truth:1.0.0#/$defs/GoldLabel'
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


@pytest.mark.parametrize('mutate', [
    bad_lane, bad_fact, fact_lane_does_not_use, passing_route_with_facts, lane_for_another_item_kind, no_route,
    email_as_supplier, one_way_match, unknown_match, document_matches_document, match_across_companies,
    field_not_on_a_bill, bank_line_with_fields, sales_invoice_as_bill, duplicate_item, real_origin,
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
