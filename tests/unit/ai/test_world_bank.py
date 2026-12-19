"""DATA-04: the four bank statement layouts, printed from DATA-02's books and read back by the app's import."""
from __future__ import annotations

import csv
import io
import itertools
import random
from datetime import date
from decimal import Decimal

import pytest

from ai.synthetic.world.bank import (
    LAYOUTS,
    NOTICE,
    Movement,
    import_differences,
    movements,
    read_back,
    statements_for,
    typed_reference,
)
from ai.synthetic.world.books import build_world
from ai.synthetic.world.profiles import BANKS, PROFILES, STATEMENT_LAYOUTS


@pytest.fixture(scope='module')
def full():
    return build_world('full')


@pytest.fixture(scope='module')
def printed(full):
    return {books.code: statements_for(books, seed=full.seed) for books in full.companies}


def _rows(statement):
    return list(csv.reader(io.StringIO(statement.csv_bytes().decode('utf-8'))))


def test_four_layouts_and_only_one_has_no_reference_column():
    assert tuple(LAYOUTS) == STATEMENT_LAYOUTS
    without = [key for key, layout in LAYOUTS.items() if not layout.has_reference]
    assert without == ['no_reference']
    for key, layout in LAYOUTS.items():
        has_column = any('ref' in column.lower() for column in layout.columns)
        assert has_column == layout.has_reference, key
    assert len({layout.columns for layout in LAYOUTS.values()}) == 4
    assert len({layout.date_format for layout in LAYOUTS.values()}) >= 3


def test_every_layout_is_used_by_a_company():
    assert {profile.statement_layout for profile in PROFILES} == set(LAYOUTS)


def test_each_company_prints_one_statement_a_month_in_its_layout(full, printed):
    for books in full.companies:
        statements = printed[books.code]
        assert [s.month for s in statements] == list(full.months)
        assert {s.layout.key for s in statements} == {books.profile.statement_layout}
        header = _rows(statements[0])[0]
        assert tuple(header) == statements[0].layout.columns
        assert statements[0].bank in BANKS
        assert 'SAMPLE' in statements[0].filename


def test_every_bank_line_is_printed_once(full, printed):
    for books in full.companies:
        ids = [line.item_id for s in printed[books.code] for line in s.lines]
        assert sorted(ids) == sorted(line.item_id for line in books.bank_lines)


def test_balances_chain_and_close_at_the_ledger(full, printed):
    for books in full.companies:
        statements = printed[books.code]
        assert statements[0].opening == books.profile.opening_bank
        for before, after in itertools.pairwise(statements):
            assert after.opening == before.closing
        for s in statements:
            running = s.opening
            for line in s.lines:
                running += line.amount
                assert line.balance == running
        assert statements[-1].closing == books.balances()['1010'], books.code


def test_every_statement_goes_through_the_import_as_printed(printed):
    for code, statements in printed.items():
        for s in statements:
            assert import_differences(s) == [], (code, s.month)


def test_the_dr_cr_layout_uses_the_json_rows_import(printed):
    dr_cr = next(s for statements in printed.values() for s in statements if s.layout.key == 'dr_cr')
    assert dr_cr.layout.import_mapping is None
    rows = _rows(dr_cr)[1:]
    assert {row[4] for row in rows} == {'DR', 'CR'}
    back = read_back(dr_cr)
    assert len(back) == len(dr_cr.lines)
    assert import_differences(dr_cr) == []


def test_the_no_reference_layout_keeps_typed_references_in_the_details(printed):
    statements = [s for ss in printed.values() for s in ss if s.layout.key == 'no_reference']
    assert statements
    lines = [line for s in statements for line in s.lines]
    assert all(line.reference is None for line in lines)
    assert any(' REF ' in line.description for line in lines)
    assert all(len(row) == 5 for s in statements for row in _rows(s))


def test_typed_references_vary_like_people_type_them():
    rng = random.Random(1)
    typed = {typed_reference(rng, 'supplier_payment', ['BR-02798'], date(2026, 6, 9), 'X') for _ in range(200)}
    assert {'BR-02798', 'PAY BR-02798', 'BR02798', ''} <= typed
    assert typed_reference(rng, 'card_purchase', [], date(2026, 6, 9), 'X') == ''


def test_printing_is_deterministic_by_seed(full):
    books = full.companies[0]
    first = [s.csv_bytes() for s in statements_for(books, seed=full.seed)]
    again = [s.csv_bytes() for s in statements_for(books, seed=full.seed)]
    other = [s.csv_bytes() for s in statements_for(books, seed=full.seed + 1)]
    assert first == again and first != other


def test_a_month_can_be_printed_in_another_layout(full):
    books = full.company('co2')
    statements = statements_for(books, seed=full.seed, layouts={full.months[-1]: 'no_reference'})
    assert [s.layout.key for s in statements][-2:] == ['signed', 'no_reference']
    assert import_differences(statements[-1]) == []


def test_a_line_outside_the_months_is_refused(full):
    books = full.company('co1')
    stray = Movement('co1-case-bank-99', 'co1', '2027-03-01', Decimal('-1.00'), 'bank_charge', None, '', ())
    with pytest.raises(ValueError):
        statements_for(books, [*movements(books, full.seed), stray], seed=full.seed)


def test_statements_hold_no_address_or_email(printed):
    text = '\n'.join(s.csv_bytes().decode('utf-8') for ss in printed.values() for s in ss)
    assert '@' not in text and 'http' not in text.lower()
    assert NOTICE.startswith('SAMPLE')
