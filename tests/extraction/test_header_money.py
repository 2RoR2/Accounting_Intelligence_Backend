"""FIXES-18F1 item 7: one rule for a header amount, on top of ``decimal_text``."""
import pytest

import main  # noqa: F401  (first: the routes import it)
from services.extraction.contracts.accounting_contract import (
    FIELD_KEYS,
    HEADER_MONEY,
    MONEY,
    decimal_text,
    money_problem,
    prediction_dto,
)
from services.routes.documents.routes import CORRECTABLE_MONEY_FIELDS
from services.routes.documents.suggested_fixes import _alternative


@pytest.mark.parametrize('value,currency,problem', [
    ('757.71', 'MYR', None), ('757.7100', 'MYR', None), ('-0.05', 'MYR', None), ('757.7165', None, 'Use at most two decimals.'),
    ('757.7165', 'MYR', 'Use at most two decimals for RM.'), ('1.005', 'BHD', 'Use at most two decimals for BHD.'),
    ('100.00', 'JPY', None), ('100.50', 'JPY', 'Use a whole amount for JPY, without decimals.'),
    ('999999999999.99', 'MYR', None), ('999999999999', 'JPY', None),
    ('1000000000000', 'JPY', 'This amount is too large to store. Check it against the document.'),
    ('about 5', 'MYR', 'Enter the amount in digits with a dot, for example 1250.00.'),
])
def test_what_a_person_must_change(value, currency, problem):
    assert money_problem(value, currency) == problem
    if problem is None:
        decimal_text(value)  # what the check lets in, every reader can read


def test_the_route_and_the_rule_cover_the_same_amounts():
    assert {FIELD_KEYS.get(key, key) for key in CORRECTABLE_MONEY_FIELDS} == HEADER_MONEY
    assert MONEY <= HEADER_MONEY


def stored(key, value):
    return {'field_key': key, 'field_label': key.title(), 'extraction_state': 'resolved', 'current_value': value,
            'corrected_by': 'someone', 'corrected_at': 'then'}


@pytest.mark.parametrize('key,value', [('total', '757.7165'), ('due', 'soon'), ('currency', 'RM')])
def test_a_bad_stored_value_is_marked_and_not_hidden(key, value):
    field = prediction_dto(stored(key, value), 'MYR')
    assert field['value'] is None and field['currentValue'] == value and field['needsCorrection']
    assert field['reviewSignal'] == 'check' and field['warnings'][0]['code'] == 'NEEDS_CORRECTION'


def test_a_good_value_is_not_marked():
    field = prediction_dto(stored('total', '757.71'), 'MYR')
    assert field['value'] == '757.71' and field['needsCorrection'] is None


def test_a_suggestion_the_route_would_refuse_is_not_made():
    row = {**stored('total', '100.00'), 'candidates': [{'source': 'layout', 'value': '100.50'}]}
    assert _alternative('total', row, 'MYR') == '100.50' and _alternative('total', row, 'JPY') is None
