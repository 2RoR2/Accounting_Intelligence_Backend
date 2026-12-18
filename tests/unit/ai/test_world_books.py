"""The synthetic world's companies and books (DATA-02): sizes, determinism, balance, invented names, no
addresses, and the fit with DATA-01's label format. Pure Python: no database or network."""
from __future__ import annotations

import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

from ai.evaluation import world_truth
from ai.synthetic.sme_books import COMPANY_CODES, books_for, world_books_for
from ai.synthetic.world import books as world_books
from ai.synthetic.world.books import ZERO, build_world, cents, company_books
from ai.synthetic.world.people import is_reserved
from ai.synthetic.world.profiles import (
    BANKS,
    CHINESE_WORDS,
    DEFAULT_SEED,
    FAMILY_NAMES,
    FEATURES,
    GIVEN_NAMES,
    NAME_WORDS,
    PAYMENT_HABITS,
    PROFILES,
    SIZES,
    STATEMENT_LAYOUTS,
    STREET_WORDS,
    TAX_CODES,
    WORLD_CODES,
)

ROOT = Path(__file__).resolve().parents[3]
BLOCKLIST = Path(__file__).parent / 'fixtures' / 'world_blocklist.txt'
SLOT = re.compile(world_truth.SLOT_PATTERN)
ACCOUNT = re.compile(r'^[0-9A-Za-z][0-9A-Za-z-]*$')
# As in DATA-01's hand-count fixture: a label written by a generator, checked by schema tests only.
ANNOTATION = {'source_kind': 'SYNTHETIC_FIXTURE', 'source_reference': 'data02-world', 'revision': '1',
              'verification_state': 'SCHEMA_TEST_ONLY', 'annotator_id': None, 'verifier_id': None,
              'verified_at': None}
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')


@pytest.fixture(scope='module')
def full():
    return build_world('full')


def _fresh(size, seed):
    """Build without the per-company cache, so determinism is tested from scratch."""
    world_books._FULL_CACHE.clear()
    return build_world(size, seed).to_dict()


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


# --------------------------------------------------------------------------- the profiles
def test_ten_companies_match_the_plan():
    assert WORLD_CODES == tuple(f'co{n}' for n in range(1, 11))
    assert [p.kind for p in PROFILES] == ['cafe', 'retail', 'construction', 'professional', 'clinic', 'logistics',
                                          'ecommerce', 'manufacturer', 'trading', 'firm']
    for profile in PROFILES:
        assert profile.statement_layout in STATEMENT_LAYOUTS
        assert profile.features <= FEATURES
        assert len(profile.beats) == 6 and len(profile.seasonality) == 6
        assert profile.bank in BANKS
        for kind in profile.suppliers + profile.customers:
            assert kind.tax_code in TAX_CODES and kind.low <= kind.high
        assert all(kind.habit in PAYMENT_HABITS for kind in profile.customers)
    # each of the four statement layouts DATA-04 needs is used, the no-reference one by the café (5.14)
    assert {p.statement_layout for p in PROFILES} == set(STATEMENT_LAYOUTS)
    assert PROFILES[0].statement_layout == 'no_reference'


def test_sizes_have_the_planned_companies_and_months():
    for size, (codes, months) in SIZES.items():
        world = build_world(size)
        assert tuple(b.code for b in world.companies) == codes
        assert len(world.months) == months and world.months[0] == '2026-06'
        assert all(len(b.months) == months and len(b.story) == months for b in world.companies)
    assert [len(SIZES[s][0]) for s in ('demo', 'uat', 'full')] == [3, 6, 10]
    with pytest.raises(ValueError):
        build_world('huge')


def test_each_company_has_accounts_contacts_role_slots_and_a_story(full):
    for books in full.companies:
        codes = {row[0] for row in books.accounts}
        assert {'1000', '1010', '1100', '2000', '3000', '4000', '5000', '6000'} <= codes
        roles = Counter(c.role for c in books.contacts)
        assert roles['supplier'] >= 7 and roles['customer'] >= 5
        own = [login for login in books.logins if login.person == login.slot]
        assert Counter(login.role for login in own)['local_admin'] == 2
        assert Counter(login.role for login in own)['accountant'] in (2, 3)
        for month, story in zip(full.months, books.story):
            assert story.month == month and story.headline and story.events
        assert {d.issued[:7] for d in books.documents} == set(full.months)  # documents every month
    contacts = sum(len(b.contacts) for b in full.companies)
    assert 200 <= contacts <= 300, contacts  # 5.14: "roughly 250 supplier and customer contacts"
    assert 45 <= len(full.logins) <= 60, len(full.logins)  # and "50 sign-in slots"


def test_the_features_of_each_row_of_5_14_are_in_the_books(full):
    kinds = {b.code: Counter(e.kind for e in b.entries) for b in full.companies}
    docs = {b.code: Counter(d.kind for d in b.documents) for b in full.companies}
    assert docs['co1']['receipt'] >= 100  # café: many small receipts
    assert all(line.reference is None for line in full.company('co1').bank_lines)  # no reference column
    assert kinds['co2']['cash_deposit'] >= 12  # retail: cash deposits
    co3 = full.company('co3')  # construction: large bills, retention held, partial payments
    assert co3.balances()['1105'] > 0
    assert any(e.memo.startswith(tuple(c.name for c in co3.contacts)) and 'half of' in e.memo for e in co3.entries)
    assert any(d.total > Decimal(50000) for d in co3.documents if d.kind == 'sales_invoice')
    co4 = full.company('co4')  # professional: retainers, and customers still owing at the end
    owing = {c.slot for c in co4.contacts if c.habit == 'overdue'}
    assert owing and kinds['co4']['sales_invoice'] >= 6 * 7
    assert co4.balances()['1100'] > 0
    assert docs['co6']['receipt'] >= 100  # logistics: fuel and toll receipts
    assert any(len(line.matches) > 1 for line in full.company('co6').bank_lines)  # many-to-one payments
    co7 = full.company('co7')  # e-commerce: gateway payouts, fees and refunds as credit notes
    assert kinds['co7']['gateway_payout'] >= 20 and docs['co7']['credit_note'] >= 5
    assert co7.balances()['6235'] > 0
    changed = [c for c in full.company('co8').contacts if len(c.bank_accounts) > 1]  # manufacturer
    assert len(changed) == 1
    bills = [d for d in full.company('co8').documents if d.contact == changed[0].slot]
    assert {d.pay_to for d in bills} == set(changed[0].bank_accounts)
    assert sum(d.note is not None for d in bills) == 1
    zh = [c for c in full.company('co9').contacts if c.language == 'zh']  # trading: Chinese documents
    assert len(zh) >= 3 and all(re.search(r'[一-鿿]', c.name) for c in zh)


# A headline phrase, and the event the same month's books must record for it.
HEADLINE_EVENTS = (('30% higher', '30% above its usual amount'), ('director advances', 'director advances'),
                   ('new bank details', 'new bank details'), ('stop paying', 'stops paying'))


def test_headlines_state_only_what_the_books_hold(full):
    for books in full.companies:
        for story in books.story:
            for phrase, event in HEADLINE_EVENTS:
                in_headline = phrase in story.headline.lower()
                in_books = any(event in e.lower() for e in story.events)
                assert in_headline == in_books, (books.code, story.month, phrase)


def test_firm_staff_hold_logins_in_several_client_companies(full):
    staff = [login for login in full.logins if login.company == 'co10' and login.role == 'accountant']
    for member in staff:
        clients = {login.company for login in full.logins if login.person == member.slot and login.company != 'co10'}
        assert len(clients) >= 3, member.slot
        assert all(login.name == member.name for login in full.logins if login.person == member.slot)
    firm = [login for login in full.logins if login.person != login.slot]
    assert {login.company for login in firm} == set(WORLD_CODES) - {'co10'}
    assert all(login.role == 'accountant' for login in firm)


# --------------------------------------------------------------------------- determinism and sizes
def test_the_same_seed_gives_the_same_world():
    assert _fresh('full', 11) == _fresh('full', 11)
    assert _fresh('demo', DEFAULT_SEED) == _fresh('demo', DEFAULT_SEED)


def test_another_seed_gives_another_world():
    one, two = _fresh('demo', 1), _fresh('demo', 2)
    assert one['companies'][0]['entries'] != two['companies'][0]['entries']
    assert one['companies'][0]['contacts'] != two['companies'][0]['contacts']


@pytest.mark.parametrize('small', ['demo', 'uat'])
def test_smaller_sizes_are_the_first_months_of_full(small, full):
    world = build_world(small)
    for books in world.companies:
        big = full.company(books.code)
        cut = books.months[-1]
        assert books.contacts == big.contacts and books.accounts == big.accounts
        assert books.entries == tuple(e for e in big.entries if e.month <= cut)
        assert books.documents == tuple(d for d in big.documents if d.issued[:7] <= cut)
        assert books.bank_lines == tuple(b for b in big.bank_lines if b.posted_date[:7] <= cut)
        assert books.story == big.story[:len(books.months)]
        assert {lg for lg in books.logins if lg.person == lg.slot} == {
            lg for lg in big.logins if lg.person == lg.slot}


def test_document_ids_follow_the_calendar(full):
    for books in full.companies:
        months = [d.issued[:7] for d in books.documents]
        assert months == sorted(months), books.code
        numbers = [d.number for d in books.documents if d.kind == 'sales_invoice']
        assert numbers == sorted(numbers, key=lambda n: int(n.rsplit('-', 1)[1])), books.code


# --------------------------------------------------------------------------- the books balance
def test_every_entry_balances(full):
    for books in full.companies:
        for entry in books.entries:
            assert entry.debit == entry.credit and entry.debit > 0, entry.entry_id
            assert all((p.debit == 0) != (p.credit == 0) for p in entry.postings), entry.entry_id
            # journal_lines checks debit >= 0 and credit >= 0, so DATA-05 could not load a negative amount
            assert all(p.debit >= 0 and p.credit >= 0 for p in entry.postings), entry.entry_id


def test_an_opening_loss_is_a_debit_to_retained_earnings(full):
    opening = full.company('co7').entries[0]
    assert opening.entry_id == 'co7-je-0000'
    retained = [p for p in opening.postings if p.account == world_books.RETAINED]
    assert len(retained) == 1 and retained[0].debit > 0 and retained[0].credit == 0


def test_each_company_balances_per_month_and_in_total(full):
    for books in full.companies:
        totals = books.month_totals()
        assert set(totals) == set(full.months), books.code
        for month, (debit, credit) in totals.items():
            assert debit == credit, (books.code, month)
        assert sum(books.balances().values(), ZERO) == ZERO, books.code
        assert sum(books.balances(upto='2026-08-31').values(), ZERO) == ZERO, books.code


def test_postings_use_the_company_chart_and_documents_add_up(full):
    for books in full.companies:
        chart = {row[0] for row in books.accounts}
        contacts = {c.slot for c in books.contacts}
        for entry in books.entries:
            assert {p.account for p in entry.postings} <= chart, entry.entry_id
            assert entry.contact is None or entry.contact in contacts
        for doc in books.documents:
            assert doc.contact in contacts and doc.lines
            for line in doc.lines:
                assert line.net == cents(line.quantity * line.unit_price)
                assert line.tax == cents(line.net * TAX_CODES[line.tax_code][1])  # the printed tax, decided once
                assert line.account in chart
            assert doc.total == doc.subtotal + doc.tax and doc.subtotal > 0


def test_bank_lines_tie_to_the_ledger_and_balances_never_go_negative(full):
    for books in full.companies:
        opening = books.profile.opening_bank
        assert opening + sum((b.amount for b in books.bank_lines), ZERO) == books.balances()['1010'], books.code
        bank, cash = ZERO, ZERO
        for entry in books.entries:
            bank += entry.movement('1010')
            cash += entry.movement('1000')
            assert bank >= 0 and cash >= 0, (books.code, entry.entry_id)
        documents = {d.item_id for d in books.documents}
        for line in books.bank_lines:
            assert set(line.matches) <= documents, line.item_id


# --------------------------------------------------------------------------- invented names, no addresses
def _blocklist() -> list[str]:
    lines = BLOCKLIST.read_text(encoding='utf-8').splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith('#')]


def test_blocklist_is_loaded_and_matches_whole_words():
    names = _blocklist()
    assert len(names) >= 100 and 'Maybank' in names and 'Public Bank' in names
    text = _words('Paid to PUBLIC  BANK berhad, ref Maybank2u')
    assert _words('Public Bank') in text and _words('Maybank') not in text


def test_full_world_contains_no_blocked_name(full):
    text = _words('\n'.join(_strings(full.to_dict())))
    found = [name for name in _blocklist() if _words(name) in text]
    assert found == []


def test_the_block_list_check_would_catch_a_real_name(full):
    text = _words('\n'.join(_strings(full.to_dict())) + '\nIBG DEBIT TENAGA NASIONAL BERHAD')
    assert [name for name in _blocklist() if _words(name) in text] == ['Tenaga Nasional']


def test_no_name_pool_or_profile_holds_a_blocked_name():
    """Every word any seed could draw, so a new seed cannot bring a blocked name in."""
    pools = {
        'NAME_WORDS': NAME_WORDS,
        'CHINESE_WORDS': tuple(word for pair in CHINESE_WORDS for word in pair),
        'STREET_WORDS': STREET_WORDS,
        'GIVEN_NAMES': GIVEN_NAMES,
        'FAMILY_NAMES': FAMILY_NAMES,
        'BANKS': BANKS,
        'profiles': tuple(text for p in PROFILES for text in (p.name, p.trade)),
        'kinds': tuple(text for p in PROFILES for kind in (*p.suppliers, *p.customers)
                       for text in (kind.trade, *kind.items)),
    }
    found = [(pool, entry, name) for pool, entries in pools.items() for entry in entries
             for name in _blocklist() if _words(name) in _words(entry)]
    assert found == []


def test_banks_are_invented(full):
    used = {b.identity['bank'] for b in full.companies}
    used |= {account.bank for b in full.companies for c in b.contacts for account in c.bank_accounts}
    assert used <= set(BANKS)
    blocked = [name for name in _blocklist() for bank in BANKS if _words(name) in _words(bank)]
    assert blocked == []


def test_contacts_and_logins_are_slots_with_no_address(full):
    for books in full.companies:
        for number, contact in enumerate((c for c in books.contacts if c.role == 'supplier'), 1):
            assert contact.slot == f'{books.code}-sup-{number:03d}'
        for number, contact in enumerate((c for c in books.contacts if c.role == 'customer'), 1):
            assert contact.slot == f'{books.code}-cus-{number:03d}'
    slots = [c.slot for b in full.companies for c in b.contacts] + [login.slot for login in full.logins]
    assert len(slots) == len(set(slots)) and all(SLOT.match(slot) for slot in slots)
    fields = set(world_books.Contact.__dataclass_fields__) | set(world_books.Login.__dataclass_fields__)
    assert not {name for name in fields if 'email' in name or name == 'address'}
    assert [s for s in _strings(full.to_dict()) if '@' in s] == []


def test_no_real_address_in_the_package_or_its_tests():
    files = list((ROOT / 'ai' / 'synthetic' / 'world').glob('*.py'))
    files += list(Path(__file__).parent.glob('test_world_*.py'))
    files += [BLOCKLIST, ROOT / 'docs' / 'specs' / 'DATA-02.md']
    found = []
    for path in files:
        if path.exists():
            found += [(path.name, match) for match in EMAIL.findall(path.read_text(encoding='utf-8'))
                      if not is_reserved(match)]
    assert found == []


# --------------------------------------------------------------------------- the fit with DATA-01
def test_ids_and_bank_lines_fit_the_world_truth_format(full):
    for books in full.companies:
        assert SLOT.match(books.code)
        for doc in books.documents:
            assert SLOT.match(doc.item_id) and ACCOUNT.match(doc.lines[0].account)
            assert doc.item_kind in (None, 'supplier_bill', 'receipt', 'sales_invoice')
        for line in books.bank_lines:
            assert SLOT.match(line.item_id)
            world_truth.BankLine.model_validate(line.label())
        for row in books.accounts:
            assert ACCOUNT.match(row[0])


def test_a_bank_line_and_its_bill_load_as_world_truth_labels(full):
    books = full.company('co3')
    line = next(b for b in books.bank_lines if b.matches and b.amount < 0)
    bill = next(d for d in books.documents if d.item_id == line.matches[0])
    labels = [
        {'item_id': line.item_id, 'item_kind': 'bank_line', 'company': books.code, 'document_type': None,
         'fields': [], 'line_items': None, 'repeated_groups': [], 'bank_line': line.label(),
         'supplier': bill.contact, 'customer': None, 'account': None,
         'routes': [{'lane': 'bank.payment', 'passes': True, 'failing_facts': []}], 'flags': [],
         'matches': [bill.item_id]},
        {'item_id': bill.item_id, 'item_kind': 'supplier_bill', 'company': books.code, 'document_type': 'bill',
         'fields': [], 'line_items': {'status': 'NOT_LABELLED', 'row_coverage': 'UNKNOWN',
                                      'annotation': ANNOTATION, 'rows': []},
         'repeated_groups': [], 'bank_line': None, 'supplier': bill.contact, 'customer': None,
         'account': bill.lines[0].account, 'routes': [{'lane': 'bill.prepare', 'passes': True, 'failing_facts': []}],
         'flags': [], 'matches': [line.item_id]},
    ]
    truth = {'schema_version': '1.0.0', 'artifact_type': 'world_truth', 'origin': 'SYNTHETIC',
             'world_id': 'data02-full', 'world_revision': 'test', 'labels': labels}
    world_truth.WorldTruth.model_validate(truth)


# --------------------------------------------------------------------------- the registration in sme_books
def test_world_books_for_serves_world_codes_and_books_for_is_unchanged():
    assert COMPANY_CODES == ('KNT', 'TKK', 'EHB', 'CDA')
    for code in ('co1', 'CO3', ' co10 '):
        books = world_books_for(code)
        assert books is company_books(code.strip().lower())
        assert books.code == code.strip().lower()
    for code in ('co11', 'KNT'):
        with pytest.raises(KeyError):
            world_books_for(code)
    # books_for keeps its callers' behaviour: a world code is an unknown company, not another type of books
    for code in ('co3', 'CO3'):
        with pytest.raises(KeyError, match='Unknown company'):
            books_for(code)


def test_world_json_round_trips(full):
    data = full.to_dict()
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data
    first = full.companies[0].entries[0].postings[0]
    assert data['companies'][0]['entries'][0]['postings'][0]['debit'] == str(first.debit)
