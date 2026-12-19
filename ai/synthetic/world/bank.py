"""Bank statements for the synthetic world, in four generic layouts (DATA-04, plan 5.14).

    from ai.synthetic.world import company_books
    from ai.synthetic.world.bank import statements_for, read_back
    for statement in statements_for(company_books('co5')):
        statement.csv_bytes()       # the statement as the bank exports it (co5 uses the DR/CR layout)
        read_back(statement)        # the rows as the application's own bank import stores them

The layouts are generic: no real bank's column names, wording or branding, and the banks are DATA-02's
invented ones. Each company has the layout its profile names (``CompanyProfile.statement_layout``); a case
can export one month in another layout (DATA-04's case 10).

| Layout | Columns | Dates | Amounts | Reference |
|---|---|---|---|---|
| ``signed`` | Date, Description, Reference, Amount, Balance | 2026-06-14 | one signed column | own column |
| ``debit_credit`` | Transaction Date, Value Date, Transaction Description, Ref No, Debit, Credit, Balance | 14/06/2026 | two columns | own column |
| ``dr_cr`` | Posting Date, Transaction Details, Reference, Amount, DR/CR, Balance, Currency | 14-06-2026 | unsigned, a DR or CR marker | own column |
| ``no_reference`` | Date, Transaction Details, Withdrawal, Deposit, Balance | 14/06/2026 | two columns | none |

What a line prints (the wording, how the counterparty's name is shortened, what the payer typed as the
reference) is drawn from a random stream seeded by ``(seed, line id)``, so it never depends on the order in
which lines are made. Pure Python; ``read_back`` alone imports the application's import code, lazily.
"""
from __future__ import annotations

import csv
import io
import random
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ai.synthetic.world.books import ZERO, CompanyBooks
from ai.synthetic.world.profiles import DEFAULT_SEED, derive_seed

NOTICE = 'SAMPLE. Synthetic statement for testing; the bank, the account and every transaction are invented.'


@dataclass(frozen=True)
class Layout:
    key: str
    columns: tuple[str, ...]
    date_format: str  # strftime format of the posting date
    has_reference: bool
    # How the application's file import reads it (services/bank/csv_parser.py), or None when it cannot: the
    # DR/CR marker has no column mapping, so that layout goes through the JSON rows import instead.
    import_mapping: dict[str, str] | None
    import_date_format: str | None
    description: str


LAYOUTS: dict[str, Layout] = {
    'signed': Layout(
        'signed', ('Date', 'Description', 'Reference', 'Amount', 'Balance'), '%Y-%m-%d', True,
        {'posted_date': 'Date', 'description': 'Description', 'reference': 'Reference', 'debit': 'Amount',
         'credit': 'Amount'}, 'iso',
        'ISO dates; one signed Amount column, money out negative; running balance.'),
    'debit_credit': Layout(
        'debit_credit',
        ('Transaction Date', 'Value Date', 'Transaction Description', 'Ref No', 'Debit', 'Credit', 'Balance'),
        '%d/%m/%Y', True,
        {'posted_date': 'Transaction Date', 'value_date': 'Value Date', 'description': 'Transaction Description',
         'reference': 'Ref No', 'debit': 'Debit', 'credit': 'Credit'}, 'dmy',
        'DD/MM/YYYY dates and a value date; separate Debit and Credit columns with thousands separators.'),
    'dr_cr': Layout(
        'dr_cr', ('Posting Date', 'Transaction Details', 'Reference', 'Amount', 'DR/CR', 'Balance', 'Currency'),
        '%d-%m-%Y', True, None, None,
        'DD-MM-YYYY dates; an unsigned Amount with a DR or CR marker; currency on every row.'),
    'no_reference': Layout(
        'no_reference', ('Date', 'Transaction Details', 'Withdrawal', 'Deposit', 'Balance'), '%d/%m/%Y', False,
        {'posted_date': 'Date', 'description': 'Transaction Details', 'debit': 'Withdrawal',
         'credit': 'Deposit'}, 'dmy',
        'DD/MM/YYYY dates; Withdrawal and Deposit columns; no reference column. A DuitNow recipient '
        'reference, when the payer typed one, appears only inside the details.'),
}

# Statement wording for the line kinds that name a counterparty: (money out, money in) per layout. Each
# layout reads like a different (invented) bank; DuitNow transfers carry the payer's recipient reference.
TRANSFER_WORDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    'signed': (('DUITNOW TRF TO {name}', 'IBG DEBIT {name}'), ('DUITNOW TRF FR {name}', 'IBG CREDIT {name}')),
    'debit_credit': (('INSTANT TRANSFER DR / {name}', 'INTERBANK GIRO DR / {name}'),
                     ('INSTANT TRANSFER CR / {name}', 'INTERBANK GIRO CR / {name}')),
    'dr_cr': (('FUND TRANSFER TO {name}', 'IBG PAYMENT {name}'), ('FUND TRANSFER FR {name}', 'IBG RECEIPT {name}')),
    'no_reference': (('DUITNOW TRANSFER TO {name}', 'IBG DEBIT {name}'),
                     ('DUITNOW TRANSFER FR {name}', 'IBG CREDIT {name}')),
}
# Lines that name no document counterparty.
FIXED_WORDS: dict[str, tuple[str, ...]] = {
    'cash_deposit': ('CASH DEPOSIT CDM', 'CDM CASH DEPOSIT'),
    'payroll': ('SALARY IBG BULK', 'PAYROLL BULK PAYMENT'),
    'bank_charge': ('SERVICE CHARGE', 'MONTHLY ACCOUNT FEE'),
    'gateway_payout': ('PAYOUT FROM GATEWAY', 'MERCHANT SETTLEMENT PAYOUT'),
    'cash_withdrawal': ('CASH WITHDRAWAL ATM', 'ATM WITHDRAWAL'),
    'director_advance': ('IBG CREDIT DIRECTOR ADVANCE', 'DIRECTOR ADVANCE TRANSFER'),
}
CARD_WORDS = ('CARD PURCHASE {name}', 'DEBIT CARD {name}')
TRANSFER_KINDS = frozenset({'supplier_payment', 'customer_receipt'})


@dataclass(frozen=True)
class Movement:
    """A bank movement before it is printed: one of DATA-02's bank lines, or a line a case stages.

    ``typed`` is what the payer typed into the transfer's reference field (empty when nothing); the layout
    decides whether a reference column prints it. ``staged`` lines are not in the ledger yet."""
    item_id: str
    company: str
    posted_date: str
    amount: Decimal  # signed: money in positive
    kind: str  # supplier_payment, customer_receipt, card_purchase, payroll, bank_charge, cash_deposit, ...
    counterparty: str | None  # the name the bank prints, before shortening
    typed: str
    matches: tuple[str, ...]
    staged: bool = False


@dataclass(frozen=True)
class PrintedLine:
    item_id: str
    posted_date: str
    amount: Decimal
    description: str
    reference: str | None  # as the reference column prints it; None when empty or when there is no column
    balance: Decimal
    matches: tuple[str, ...]
    kind: str
    staged: bool

    def label(self) -> dict:
        """The ``bank_line`` object of a DATA-01 world truth label, as this statement prints the line."""
        return {'posted_date': self.posted_date, 'amount': format(self.amount, 'f'), 'currency': 'MYR',
                'description': self.description, 'reference': self.reference}


def _money(value: Decimal, thousands: bool) -> str:
    return f'{value:,.2f}' if thousands else f'{value:.2f}'


@dataclass(frozen=True)
class Statement:
    company: str
    holder: str
    bank: str
    account_number: str
    month: str  # YYYY-MM
    layout: Layout
    opening: Decimal
    lines: tuple[PrintedLine, ...]

    @property
    def closing(self) -> Decimal:
        return self.opening + sum((line.amount for line in self.lines), ZERO)

    @property
    def filename(self) -> str:
        return f'{self.company}-SAMPLE-bank-{self.month}.csv'

    @property
    def account_ref(self) -> str:
        """The account label the import stores: the bank's initials and the account's last four digits."""
        short = ''.join(word[0] for word in self.bank.split() if word[0].isupper())
        return f'{short} {self.account_number[-4:]}'

    def rows(self) -> list[list[str]]:
        rows = []
        for line in self.lines:
            when = date.fromisoformat(line.posted_date).strftime(self.layout.date_format)
            out, amount, ref = line.amount < 0, abs(line.amount), line.reference or ''
            key = self.layout.key
            if key == 'signed':
                rows.append([when, line.description, ref, _money(line.amount, False), _money(line.balance, False)])
            elif key == 'debit_credit':
                rows.append([when, when, line.description, ref, _money(amount, True) if out else '',
                             '' if out else _money(amount, True), _money(line.balance, True)])
            elif key == 'dr_cr':
                rows.append([when, line.description, ref, _money(amount, False), 'DR' if out else 'CR',
                             _money(line.balance, False), 'MYR'])
            else:
                rows.append([when, line.description, _money(amount, True) if out else '',
                             '' if out else _money(amount, True), _money(line.balance, True)])
        return rows

    def csv_bytes(self) -> bytes:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator='\n')
        writer.writerow(self.layout.columns)
        writer.writerows(self.rows())
        return buffer.getvalue().encode('utf-8')

    def import_rows(self) -> list[dict]:
        """The rows of the JSON bank import (``POST /api/bank/imports`` with a JSON body), the route the demo
        seed already uses for a layout the file import cannot read (``demo_company.bank_rows_as_json``)."""
        return [{'postedDate': line.posted_date, 'valueDate': line.posted_date, 'description': line.description,
                 'reference': line.reference, 'debit': format(-line.amount, 'f') if line.amount < 0 else None,
                 'credit': format(line.amount, 'f') if line.amount > 0 else None, 'currency': 'MYR'}
                for line in self.lines]

    def import_payload(self) -> dict:
        return {'sourceBankAccountRef': self.account_ref, 'mappingVersion': f'world-{self.layout.key}',
                'rows': self.import_rows()}


# --------------------------------------------------------------------------- from books to movements
def _numbers(books: CompanyBooks, item_ids) -> list[str]:
    by_id = {doc.item_id: doc for doc in books.documents}
    return [by_id[item].number for item in item_ids if item in by_id]


def typed_reference(rng: random.Random, kind: str, numbers: list[str], posted: date, fallback: str | None) -> str:
    """What the payer typed as the transfer's reference: the number, a variant of it, a month, or nothing.
    The same mix the team packs use (``company_pack.reference``)."""
    if kind == 'supplier_payment' and len(numbers) == 1:  # the company pays, and types the reference itself
        number = numbers[0]
        options = [number, number, f'PAY {number}', number.replace('-', ''), f'{posted:%b%y} PYMT'.upper(), '']
    elif kind == 'customer_receipt' and len(numbers) == 1:  # the customer typed it
        number = numbers[0]
        options = [number, number, number.replace('-', ''), number.split('-')[-1],
                   f'PAYMENT {posted:%b %Y}'.upper(), '']
    elif numbers:  # one transfer for several documents
        options = [' '.join(n.split('-')[-1] for n in numbers)[:20], f'{len(numbers)} INV', fallback or '', '']
    elif kind in {'card_purchase', 'bank_charge', 'cash_withdrawal'}:
        return ''
    else:  # payroll, deposits, payouts, advances keep the bank's own reference
        return fallback or ''
    return rng.choice(options)


def movements(books: CompanyBooks, seed: int = DEFAULT_SEED) -> list[Movement]:
    """DATA-02's bank lines as movements, with what each payer typed as its reference."""
    contacts = {contact.slot: contact for contact in books.contacts}
    entries = {entry.entry_id: entry for entry in books.entries}
    result = []
    for line in books.bank_lines:
        entry = entries[line.entry]
        contact = contacts.get(entry.contact) if entry.contact else None
        counterparty = contact.name if contact is not None and entry.kind in TRANSFER_KINDS else None
        rng = random.Random(derive_seed(seed, 'bank', line.item_id))
        typed = typed_reference(rng, entry.kind, _numbers(books, line.matches),
                                date.fromisoformat(line.posted_date), entry.bank_ref)
        result.append(Movement(line.item_id, books.code, line.posted_date, line.amount, entry.kind, counterparty,
                               typed, line.matches))
    return result


# --------------------------------------------------------------------------- printing
def bank_name(rng: random.Random, name: str) -> str:
    """The counterparty's name as a bank prints it: upper case, Latin letters only, often shortened."""
    latin = ' '.join(''.join(ch if ch.isascii() else ' ' for ch in name).split()).upper()
    plain = latin.replace('SDN. BHD.', 'SDN BHD').replace('BERHAD', 'BHD').replace('.', '')
    options = [plain, plain.replace(' SDN BHD', '').replace(' PLT', ''), plain[:20].rstrip(),
               plain.replace('SDN BHD', 'S/B'), plain.replace('TRADING', 'TRDG').replace('ENTERPRISE', 'ENT')]
    return rng.choice(options)


def describe(layout: Layout, movement: Movement, seed: int = DEFAULT_SEED) -> str:
    rng = random.Random(derive_seed(seed, 'bank-words', movement.item_id))
    if movement.kind == 'card_purchase':
        return rng.choice(CARD_WORDS).format(name=bank_name(rng, movement.counterparty or 'MERCHANT'))
    if movement.counterparty is not None:
        out_words, in_words = TRANSFER_WORDS[layout.key]
        template = rng.choice(out_words if movement.amount < 0 else in_words)
        text = template.format(name=bank_name(rng, movement.counterparty))
        if not layout.has_reference and template.startswith('DUITNOW') and movement.typed:
            text += f' REF {movement.typed}'  # the DuitNow recipient reference, inside the details
        return text
    return rng.choice(FIXED_WORDS.get(movement.kind, (movement.kind.replace('_', ' ').upper(),)))


def statements_for(books: CompanyBooks, lines: list[Movement] | None = None, *, seed: int = DEFAULT_SEED,
                   layouts: dict[str, str] | None = None) -> list[Statement]:
    """One statement per month of ``books``, from ``lines`` (DATA-02's bank lines when not given). A month
    in ``layouts`` (``{'2026-08': 'no_reference'}``) is exported in that layout instead of the company's."""
    lines = movements(books, seed) if lines is None else lines
    layouts = layouts or {}
    identity = books.identity
    by_month: dict[str, list[tuple[int, Movement]]] = {month: [] for month in books.months}
    for order, movement in enumerate(lines):
        month = movement.posted_date[:7]
        if month not in by_month:
            raise ValueError(f'{movement.item_id} is dated {movement.posted_date}, outside the statement months')
        by_month[month].append((order, movement))
    balance = books.profile.opening_bank
    statements = []
    for month in books.months:
        layout = LAYOUTS[layouts.get(month, books.profile.statement_layout)]
        opening, printed = balance, []
        for _order, movement in sorted(by_month[month], key=lambda pair: (pair[1].posted_date, pair[0])):
            balance += movement.amount
            reference = movement.typed if layout.has_reference and movement.typed else None
            printed.append(PrintedLine(movement.item_id, movement.posted_date, movement.amount,
                                       describe(layout, movement, seed), reference, balance, movement.matches,
                                       movement.kind, movement.staged))
        statements.append(Statement(books.code, identity['name'], identity['bank'], identity['bank_account'], month,
                                    layout, opening, tuple(printed)))
    return statements


# --------------------------------------------------------------------------- the application's import
_SPACE = re.compile(r'\s+')


def read_back(statement: Statement) -> list[dict]:
    """Run ``statement`` through the application's own bank import and return the rows it would store.

    ``signed``, ``debit_credit`` and ``no_reference`` go through the file import
    (``services.bank.statement_parser.parse_bank_statement``) with the column mapping a person would choose.
    ``dr_cr`` cannot: the file import has no mapping for a DR/CR marker (task C5 in the master plan), so it
    goes through the JSON rows import, validated by ``main.BankImportInput`` and read by
    ``main._bank_row_values``, as the demo seed does for the team packs' DR/CR layout."""
    layout = statement.layout
    rows = []
    if layout.import_mapping is not None:
        from services.bank.statement_parser import parse_bank_statement
        parsed, _version = parse_bank_statement(statement.csv_bytes(), statement.filename, layout.import_mapping,
                                                layout.import_date_format, 'world-check', statement.account_ref)
        for row in parsed:
            rows.append({'posted_date': row['posted_date'].isoformat() if row['posted_date'] else None,
                         'description': row['description'], 'reference': row['reference'],
                         'amount': row['signed_amount_decimal'], 'currency': row['currency'],
                         'status': row['status'], 'reasons': list(row['review_reasons'])})
        return rows
    from main import BankImportInput, _bank_row_values
    data = BankImportInput.model_validate(statement.import_payload())
    for row in data.rows:
        _direction, _amount, signed, error = _bank_row_values(row)
        rows.append({'posted_date': row.postedDate.isoformat() if row.postedDate else None,
                     'description': row.description.strip(),
                     'reference': row.reference.strip() if row.reference else None,
                     'amount': signed, 'currency': row.currency.upper() if row.currency else None,
                     'status': 'needs_review' if error else 'imported', 'reasons': [error] if error else []})
    return rows


def import_differences(statement: Statement) -> list[str]:
    """Every way the imported rows differ from what the statement printed; empty when the import is exact."""
    stored = read_back(statement)
    if len(stored) != len(statement.lines):
        return [f'{statement.filename}: {len(stored)} rows imported, {len(statement.lines)} printed']
    problems = []
    for row, line in zip(stored, statement.lines):
        expected = {'posted_date': line.posted_date, 'description': _SPACE.sub(' ', line.description),
                    'reference': line.reference, 'amount': line.amount, 'currency': 'MYR', 'status': 'imported',
                    'reasons': []}
        got = {**row, 'description': _SPACE.sub(' ', row['description'] or '')}
        for key, value in expected.items():
            if got[key] != value:
                problems.append(f'{statement.filename} {line.item_id}: {key} {got[key]!r}, printed {value!r}')
    return problems
