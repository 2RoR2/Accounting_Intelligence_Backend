"""SC2: data-entry reduction counts the labelled fields and characters AccordAI fills correctly."""
import pytest

from scripts.data_entry_reduction import reduction, typing_workload

LABELLED = {
    'INV-1': {'type': 'invoice', 'fields': {'invoice_number': 'INV-0001', 'total': '91.58', 'currency': 'RM'}},
    'REC-1': {'type': 'receipt', 'fields': {'merchant_name': 'Kedai Abc', 'total': '5.00'}},
}


def row(file, eligible, correct, errors=None, **extra):
    wrong = errors or []
    body = {'file': file, 'eligible': eligible, 'correct': correct,
            'incorrect': sum(e['outcome'] == 'INCORRECT' for e in wrong),
            'missing': sum(e['outcome'] == 'MISSING' for e in wrong), **extra}
    if errors is not None:
        body['errors'] = errors
    return body


def test_field_and_character_reduction():
    report = {'documents': [
        row('INV-1', 3, 2, [{'field': 'total', 'outcome': 'INCORRECT'}]),
        row('REC-1', 2, 2, []),
    ]}
    result = reduction(typing_workload(report, LABELLED))
    overall = result['overall']
    assert overall['fields_to_type_manually'] == 5
    assert overall['fields_to_type_with_AccordAI'] == 1
    assert overall['field_reduction'] == 0.8
    # 8 + 5 + 2 + 9 + 4 = 28 characters by hand; only '91.58' (5) still typed.
    assert overall['characters_to_type_manually'] == 28
    assert overall['characters_to_type_with_AccordAI'] == 5
    assert overall['character_reduction'] == round(23 / 28, 4)
    assert result['by_type']['receipt']['field_reduction'] == 1.0
    assert result['documents_not_in_report'] == []


def test_failed_or_absent_document_is_typed_in_full():
    report = {'documents': [row('INV-1', 3, 0, status='FAILED')]}  # failed extraction: no error list
    result = reduction(typing_workload(report, LABELLED))
    assert result['overall']['fields_to_type_with_AccordAI'] == 5
    assert result['overall']['field_reduction'] == 0.0
    assert result['documents_not_in_report'] == ['REC-1']


def test_report_that_disagrees_with_labels_is_refused():
    with pytest.raises(ValueError):
        typing_workload({'documents': [row('INV-1', 4, 4, [])]}, LABELLED)
    with pytest.raises(ValueError):  # error list shorter than incorrect + missing
        bad = row('INV-1', 3, 2, [{'field': 'total', 'outcome': 'MISSING'}])
        bad['missing'] = 2
        typing_workload({'documents': [bad]}, LABELLED)
