"""Realistic demo case documents (services/insights/demo_documents.py) and the re-image script's safety guards.

The printed page must agree with the values stored for each case: the items add up to the stored total, tax is 0.00 as
stored, the number, date, bill-to company and (for Seladah) the bank account are the case's own. The stored case values
themselves are pinned here so a layout change cannot quietly change what Fraud Shield, the duplicate check, the close
assistant or the suggested account read. No database is needed.
"""
from datetime import date
from decimal import Decimal

import pytest

from ai.synthetic.knt_pack import COMPANY
from services.close import demo_cases as close_cases
from services.insights import demo_cases, demo_documents
from services.insights.demo_documents import SPECIMEN, money, page_for, render_bill

ALL = demo_cases.BILLS + close_cases.BILLS
# key, supplier, number, date, total, account: the stored values the AI features depend on (unchanged by this work)
STORED = {
    'sel-aug': ('Seladah Utilities Sdn Bhd', 'BL-0071', date(2026, 8, 18), '455.80', '5140 9900 2093'),
    'sel-sep': ('Seladah Utilities Sdn Bhd', 'BL-0079', date(2026, 9, 18), '471.10', '5140 9900 2093'),
    'sel-oct': ('Seladah Utilities Sdn Bhd', 'BL-0090', date(2026, 10, 18), '462.35', '5140 9900 2093'),
    'sel-nov': ('Seladah Utilities Sdn Bhd', 'BL-0098', date(2026, 11, 18), '462.00', '8604 1233 4417'),
    'hs-1': ('Hup Seng Stationery Sdn Bhd', 'HS-1001', date(2026, 11, 9), '1284.60', None),
    'hs-2': ('Hup Seng Stationery Sdn Bhd', 'HS1001', date(2026, 11, 12), '1284.60', None),
    'pk-1': ('Pakar Aircond Services', 'PAS-2611-07', date(2026, 11, 6), '380.00', None),
    'pk-2': ('Pakar Aircond Services', 'PAS-2611-15', date(2026, 11, 14), '245.50', None),
    'ken-aug': ('Kenyalang Cleaning Services', 'KCS-0824', date(2026, 8, 24), '455.00', None),
    'ken-sep': ('Kenyalang Cleaning Services', 'KCS-0924', date(2026, 9, 24), '460.00', None),
    'ken-oct': ('Kenyalang Cleaning Services', 'KCS-1023', date(2026, 10, 23), '465.00', None),
}


def test_stored_case_values_are_unchanged():
    found = {bill.key: (bill.supplier, bill.number, bill.issued, f'{bill.total:.2f}',
                        bill.account[1] if bill.account else None) for bill in ALL}
    assert found == STORED


@pytest.mark.parametrize('bill', ALL, ids=lambda bill: bill.key)
def test_printed_totals_equal_the_case_values(bill):
    case = demo_documents.case_for(bill)
    assert bill.key in demo_documents.CASES, 'every seeded case has its own realistic layout'
    assert sum((item.amount for item in case.items), Decimal('0')) == bill.total
    assert demo_documents.check(bill) == []
    texts = page_for(bill).texts()
    joined = '\n'.join(texts)
    assert bill.number in joined
    assert bill.description in texts
    assert money(bill.total) in texts
    if bill.supplier in demo_documents.LAYOUTS and demo_documents.LAYOUTS[bill.supplier] is demo_documents.invoice_book:
        assert 'TOTAL RM' in texts  # a contractor's invoice book: no tax line (tax stays 0.00 as stored)
    else:
        assert texts.count(money(bill.total)) >= 2  # subtotal and total
        assert texts[texts.index('Tax') + 1] == '0.00'
    assert COMPANY['name'] in joined
    supplier = demo_documents.supplier_for(bill)
    assert bill.issued.strftime(supplier.date_format) in texts
    assert SPECIMEN in texts
    assert 'Fictional supplier' not in joined


def test_seladah_bank_accounts_are_the_case_accounts():
    for bill in demo_cases.BILLS[:4]:
        texts = page_for(bill).texts()
        assert bill.account[1] in texts and bill.account[0] in texts
    old, new = demo_cases.OLD_ACCOUNT[1], demo_cases.NEW_ACCOUNT[1]
    assert new not in page_for(demo_cases.BILLS[2]).texts()
    assert old not in page_for(demo_cases.BILLS[3]).texts()


def test_formats_mix_clean_scans_and_a_phone_photo():
    styles = {bill.key: demo_documents.case_for(bill).style for bill in ALL}
    assert set(styles.values()) == {'clean', 'scan', 'photo'}
    assert styles['pk-1'] == styles['pk-2'] == 'photo'
    assert styles['hs-1'] == 'clean' and styles['hs-2'] == 'scan'
    for bill in ALL:  # a scanned copy carries the buyer's received stamp; a clean e-bill does not
        assert ('RECEIVED' in page_for(bill).texts()) == (styles[bill.key] == 'scan')


def test_render_is_a_deterministic_jpeg_and_differs_per_case():
    images = {bill.key: render_bill(bill) for bill in ALL}
    for bill in ALL[:3]:
        assert render_bill(bill) == images[bill.key]
    assert all(data[:3] == b'\xff\xd8\xff' and 40_000 < len(data) < 2_000_000 for data in images.values())
    assert len(set(images.values())) == len(images)
    assert demo_cases.render_bill(ALL[0]) == images[ALL[0].key]


def test_an_unknown_bill_still_renders_one_line():
    bill = demo_cases.Bill('x-1', 'Contoh Supplies', 'CS-1', date(2026, 11, 1), Decimal('10.50'), 'Sundry items')
    assert demo_documents.check(bill) == []
    assert 'CS-1' in page_for(bill).texts()
    assert render_bill(bill)[:2] == b'\xff\xd8'


def test_amount_in_words():
    words = demo_documents.amount_in_words
    assert words(Decimal('1284.60')) == 'Ringgit Malaysia one thousand two hundred eighty-four and sixty sen only'
    assert words(Decimal('462.00')) == 'Ringgit Malaysia four hundred sixty-two only'


def test_letterhead_logos_carry_no_letters():
    """OCR reads letters in a logo into the supplier's name ("HS Hup Seng ..."), so the mark is shapes only."""
    for bill in ALL:
        texts = page_for(bill).texts()
        supplier = demo_documents.supplier_for(bill)
        if supplier.monogram:
            assert supplier.monogram not in texts


# --------------------------------------------------------------------------- Set D (final-demo upload pack)
def _set_d():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / 'demo_upload' / 'build_set_d.py'
    spec = importlib.util.spec_from_file_location('build_set_d', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_set_d_adds_up_and_uses_new_numbers(tmp_path):
    set_d = _set_d()
    assert set_d.problems() == []
    seeded = {bill.number for bill in ALL}
    numbers = [bill.number for _, _, bill, *_ in set_d.DOCS]
    assert len(set(numbers)) == len(numbers) and not seeded & set(numbers)
    assert set_d.main([str(tmp_path), '--check']) == 0 and not list(tmp_path.iterdir())
    assert set_d.main([str(tmp_path)]) == 0
    expected = __import__('json').loads((tmp_path / 'expected_values_D.json').read_text(encoding='utf-8'))
    for key, name, bill, supplier, case, _, kind in set_d.DOCS:
        data = (tmp_path / name).read_bytes()
        assert data[:4] == (b'%PDF' if kind == 'pdf' else b'\xff\xd8\xff\xe0')
        values = expected[name]
        assert values['number'] == bill.number and values['total'] == f'{bill.total:.2f}'
        assert Decimal(values['subtotal']) + Decimal(values['tax']) == Decimal(values['total'])
        assert sum(Decimal(line['amount']) for line in values['lines']) == Decimal(values['subtotal'])
        texts = page_for(bill, case, supplier, layout=set_d.DOCS[[d[0] for d in set_d.DOCS].index(key)][5]).texts()
        assert SPECIMEN in texts and money(bill.total) in texts and money(case.tax) in texts
    names = [supplier.name for _, _, _, supplier, *_ in set_d.DOCS]  # suppliers with posted bills come first and last
    assert names[0] == 'Sejingkat Packaging Supplies Sdn Bhd' and names[-1] == 'Pauh Builders Supply Sdn. Bhd.'


# --------------------------------------------------------------------------- re-image script guards
def _script(monkeypatch, url, argv, host=None):
    import scripts.reimage_demo_cases as script

    monkeypatch.setenv('DATABASE_URL', url)
    if host is None:
        monkeypatch.delenv('AI_DEMO_REMOTE_HOST', raising=False)
    else:
        monkeypatch.setenv('AI_DEMO_REMOTE_HOST', host)
    return script.main(argv)


REMOTE = 'postgresql://demo:not-a-real-password@uat-db.example.invalid/accounting'


@pytest.mark.parametrize('argv,host', [([], None), (['--apply'], None), (['--allow-remote'], None),
                                       (['--allow-remote', '--apply'], 'other-host.example.invalid')])
def test_reimage_refuses_a_remote_database_without_the_flag_and_matching_host(monkeypatch, capsys, argv, host):
    from services.insights import demo_reimage

    monkeypatch.setattr(demo_reimage, 'run', lambda *a, **k: pytest.fail('must not reach the database'))
    with pytest.raises(SystemExit) as stop:
        _script(monkeypatch, REMOTE, argv, host)
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert 'AI_DEMO_REMOTE_HOST' in err
    assert 'not-a-real-password' not in err and 'uat-db.example.invalid' not in err


def test_reimage_passes_the_guard_with_flag_and_matching_host(monkeypatch, capsys):
    from services.insights import demo_reimage

    calls = []
    monkeypatch.setattr(demo_reimage, 'run', lambda connect, apply_changes: calls.append(apply_changes))
    assert _script(monkeypatch, REMOTE, ['--allow-remote'], 'uat-db.example.invalid') == 0
    assert _script(monkeypatch, 'postgresql://postgres@127.0.0.1:5432/accounting', ['--apply']) == 0
    assert calls == [False, True]  # dry run unless --apply
    out = capsys.readouterr()
    assert 'not-a-real-password' not in out.out + out.err
