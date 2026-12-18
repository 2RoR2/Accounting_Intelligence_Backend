"""Month-by-month books for the synthetic world (DATA-02, plan 5.14).

    python -m ai.synthetic.world.books --size demo|uat|full [--seed N] [--json FILE]

``build_world(size, seed)`` turns the profiles in ``profiles.py`` into a world: for each company its chart
of accounts, suppliers and customers (named by slot, with no address), sign-in slots, documents, a balanced
journal, the bank-statement lines and a month-by-month story. Pure Python: no database, network or app
import.

How the sizes relate. Each company's six months (June to November 2026) are generated from one random
stream seeded by ``(seed, company)``; a size keeps the first months of the companies it lists. So the same
seed gives the same world, and a company's ``demo`` month equals its first month in ``uat`` and ``full``.

Money. Every amount is a Decimal in sen. A line's printed tax is decided once here, as net x the rate the
fictional supplier prints, rounded to the sen; the application only ever receives that printed amount.
Every journal entry balances, so each company balances per month and in total. Bank and petty cash never
go below zero: a month that would is given a director's advance or a cash withdrawal on its first day.

What is left to later packages: document layouts (DATA-03), statement layouts and the edge cases of 5.14
with their labels (DATA-04), loading into the application (DATA-05) and emails (DATA-06).
"""
from __future__ import annotations

import argparse
import calendar
import json
import random
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from pathlib import Path

from ai.synthetic.company_pack import COA, NOTICE
from ai.synthetic.world.people import Login, logins_for
from ai.synthetic.world.profiles import (
    BANKS,
    CHINESE_WORDS,
    DEFAULT_SEED,
    MONTH_COUNT,
    NAME_WORDS,
    PROFILE_BY_CODE,
    SIZES,
    START_MONTH,
    START_YEAR,
    STREET_WORDS,
    TAX_CODES,
    CompanyProfile,
    CustomerKind,
    SupplierKind,
    derive_seed,
)

CENT = Decimal('0.01')
ZERO = Decimal('0.00')
CASH, BANK, AR, RETENTION, GATEWAY = '1000', '1010', '1100', '1105', '1115'
TAX_IN, AP, DIRECTOR, TAX_OUT = '1140', '2000', '2050', '2030'
CAPITAL, RETAINED, RETURNS = '3000', '3100', '4090'
SALARIES, BANK_CHARGES, GATEWAY_FEES = '6000', '6230', '6235'
BANK_FLOOR = Decimal('2000.00')  # the lowest the bank balance may reach before the director steps in
CASH_FLOAT = Decimal('500.00')   # petty cash kept back after a deposit
GATEWAY_RATE = Decimal('0.025')  # the payment gateway's fee on each weekly payout
SUFFIXES = ('Sdn. Bhd.', 'Enterprise', 'Trading', 'PLT')
COUNTER_HABITS = ('cash', 'gateway')  # pseudo-customers named after the counter, not a business


def cents(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def step(value: Decimal, size: int, rounding=ROUND_CEILING) -> Decimal:
    """``value`` rounded to a multiple of ``size`` ringgit (up by default)."""
    return (value / size).to_integral_value(rounding=rounding) * size


def month_days(index: int) -> tuple[date, date]:
    year, month = divmod(START_MONTH - 1 + index, 12)
    year += START_YEAR
    first = date(year, month + 1, 1)
    return first, date(year, month + 1, calendar.monthrange(year, month + 1)[1])


MONTHS = tuple(month_days(index)[0].isoformat()[:7] for index in range(MONTH_COUNT))


# --------------------------------------------------------------------------- the records a world is made of
@dataclass(frozen=True)
class BankAccount:
    bank: str
    number: str
    since: str  # ISO date the supplier started printing this account on its documents


@dataclass(frozen=True)
class Contact:
    """A supplier or customer. ``slot`` is its only handle: no email address is stored anywhere."""
    slot: str
    company: str
    role: str  # supplier | customer
    name: str
    kind: str  # the profile's SupplierKind or CustomerKind key
    account: str  # default expense (supplier) or income (customer) account
    tax_code: str  # the tax its documents print
    terms: int
    language: str
    ssm: str
    tin: str
    sst: str | None
    postal_address: str  # invented: every street is a "Jalan <tree> Contoh/Sampel/..." street
    habit: str | None = None  # customers: how they pay
    recurring: bool = False
    cash: bool = False
    bank_accounts: tuple[BankAccount, ...] = ()  # suppliers: what their documents print, oldest first


@dataclass(frozen=True)
class Posting:
    account: str
    debit: Decimal
    credit: Decimal


@dataclass(frozen=True)
class Entry:
    entry_id: str
    company: str
    date: str
    kind: str
    memo: str
    postings: tuple[Posting, ...]
    documents: tuple[str, ...] = ()
    contact: str | None = None
    bank_text: str | None = None  # the statement description, when the entry moves the bank account
    bank_ref: str | None = None

    @property
    def month(self) -> str:
        return self.date[:7]

    @property
    def debit(self) -> Decimal:
        return sum((p.debit for p in self.postings), ZERO)

    @property
    def credit(self) -> Decimal:
        return sum((p.credit for p in self.postings), ZERO)

    def movement(self, account: str) -> Decimal:
        return sum((p.debit - p.credit for p in self.postings if p.account == account), ZERO)


@dataclass(frozen=True)
class Line:
    description: str
    quantity: Decimal
    unit_price: Decimal
    net: Decimal
    tax_code: str
    tax: Decimal
    account: str


@dataclass(frozen=True)
class Document:
    item_id: str  # co3-bill-0012, co3-rcpt-0004, co3-inv-0007, co3-cn-0001
    company: str
    kind: str  # supplier_bill | receipt | sales_invoice | credit_note
    number: str  # as printed
    contact: str
    issued: str
    due: str
    lines: tuple[Line, ...]
    language: str
    related: str | None = None  # a credit note's original document
    pay_to: BankAccount | None = None  # supplier bills: the bank account printed on the bill
    note: str | None = None

    @property
    def subtotal(self) -> Decimal:
        return sum((line.net for line in self.lines), ZERO)

    @property
    def tax(self) -> Decimal:
        return sum((line.tax for line in self.lines), ZERO)

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.tax

    @property
    def item_kind(self) -> str | None:
        """The DATA-01 item kind, or None for a credit note (which DATA-01 does not label yet)."""
        return self.kind if self.kind in {'supplier_bill', 'receipt', 'sales_invoice'} else None


@dataclass(frozen=True)
class BankLine:
    """One statement line, in the shape of DATA-01's ``BankLine`` plus its id and what it settles."""
    item_id: str
    company: str
    posted_date: str
    amount: Decimal  # signed: money in positive, money out negative
    description: str
    reference: str | None  # None on the statement layout with no reference column
    matches: tuple[str, ...]
    entry: str
    currency: str = 'MYR'

    def label(self) -> dict:
        """The ``bank_line`` object of a DATA-01 world truth label."""
        return {'posted_date': self.posted_date, 'amount': str(self.amount), 'currency': self.currency,
                'description': self.description, 'reference': self.reference}


@dataclass(frozen=True)
class MonthStory:
    month: str
    headline: str
    events: tuple[str, ...]


@dataclass(frozen=True)
class CompanyBooks:
    profile: CompanyProfile
    months: tuple[str, ...]
    identity: dict
    accounts: tuple[tuple[str, ...], ...]
    contacts: tuple[Contact, ...]
    logins: tuple[Login, ...]
    entries: tuple[Entry, ...]
    documents: tuple[Document, ...]
    bank_lines: tuple[BankLine, ...]
    story: tuple[MonthStory, ...]

    @property
    def code(self) -> str:
        return self.profile.code

    def balances(self, upto: str | None = None) -> dict[str, Decimal]:
        """Debit-positive balance per account over the entries dated on or before ``upto``."""
        result: dict[str, Decimal] = {}
        for entry in self.entries:
            if upto is None or entry.date <= upto:
                for p in entry.postings:
                    result[p.account] = result.get(p.account, ZERO) + p.debit - p.credit
        return result

    def month_totals(self) -> dict[str, tuple[Decimal, Decimal]]:
        """(debits, credits) per month."""
        totals: dict[str, tuple[Decimal, Decimal]] = {}
        for entry in self.entries:
            debit, credit = totals.get(entry.month, (ZERO, ZERO))
            totals[entry.month] = (debit + entry.debit, credit + entry.credit)
        return totals

    def summary(self) -> dict:
        kinds: dict[str, int] = {}
        for doc in self.documents:
            kinds[doc.kind] = kinds.get(doc.kind, 0) + 1
        debit = sum((e.debit for e in self.entries), ZERO)
        credit = sum((e.credit for e in self.entries), ZERO)
        return {'company': self.code, 'name': self.profile.name, 'months': len(self.months),
                'suppliers': sum(c.role == 'supplier' for c in self.contacts),
                'customers': sum(c.role == 'customer' for c in self.contacts), 'logins': len(self.logins),
                'documents': kinds, 'bank_lines': len(self.bank_lines), 'entries': len(self.entries),
                'debits': str(debit), 'credits': str(credit), 'balanced': debit == credit}


@dataclass(frozen=True)
class World:
    size: str
    seed: int
    months: tuple[str, ...]
    companies: tuple[CompanyBooks, ...]
    logins: tuple[Login, ...] = field(default=())
    notice: str = NOTICE

    def company(self, code: str) -> CompanyBooks:
        for books in self.companies:
            if books.code == code:
                return books
        raise KeyError(code)

    def to_dict(self) -> dict:
        return json.loads(json.dumps(asdict(self), default=_jsonable, ensure_ascii=False))


def _jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(type(value).__name__)


# --------------------------------------------------------------------------- building one company
class _Builder:
    """Builds one company's six months. Everything random comes from ``self.rng``, in a fixed order."""

    def __init__(self, profile: CompanyProfile, seed: int):
        self.profile = profile
        self.code = profile.code
        self.rng = random.Random(derive_seed(seed, 'books', self.code))
        self.first, _ = month_days(0)
        _, self.last = month_days(MONTH_COUNT - 1)
        self.entries: list[tuple[date, int, dict]] = []  # (date, order, entry fields)
        self.documents: list[Document] = []
        self.counters: dict[str, int] = {}
        self.events: dict[int, list[str]] = {index: [] for index in range(MONTH_COUNT)}
        self.announced: set[str] = set()  # suppliers whose new bank details have been announced
        self.state: dict[str, dict] = {}  # per contact: amounts, days and counters fixed once
        self.no_reference = profile.statement_layout == 'no_reference'
        self.contacts = self._contacts()
        self.identity = self._identity()

    # ----------------------------------------------------------------- identities, contacts, names
    def _identity(self) -> dict:
        p = self.profile
        street = f'No. {p.number * 7}, Jalan {NAME_WORDS[p.number]} {STREET_WORDS[p.number % 5]} {p.number}'
        return {'code': self.code, 'name': p.name, 'trade': p.trade, 'kind': p.kind,
                'ssm': f'2020{"06" if p.name.endswith("PLT") else "01"}99{p.number:02d}00',
                'tin': f'C99{p.number:02d}000000', 'sst': f'W10-2606-99{p.number:02d}0000',
                'postal_address': f'{street}, {p.postcode} {p.city}, {p.state}', 'bank': p.bank,
                'bank_account': self._account_number(p.number, 0), 'statement_layout': p.statement_layout,
                'exercises': p.exercises}

    @staticmethod
    def _account_number(company: int, index: int) -> str:
        return f'99{company:02d}{index:04d}{(company * 37 + index * 11) % 1000:03d}'

    def _postal(self) -> str:
        p, rng = self.profile, self.rng
        word = rng.choice(NAME_WORDS)
        return (f'No. {rng.randint(1, 120)}, Jalan {word} {rng.choice(STREET_WORDS)} {rng.randint(1, 9)}, '
                f'{p.postcode} {p.city}, {p.state}')

    def _business_name(self, trade: str, taken: set[str], chinese: list | None) -> str:
        rng = self.rng
        for _ in range(500):
            if chinese is not None:
                romanised, script = chinese.pop(0)
                zh_trade, _, en_trade = trade.partition(' ')
                name = f'{romanised} {en_trade} Sdn. Bhd. {script}{zh_trade}有限公司'
            else:
                first, second = rng.sample(NAME_WORDS, 2)
                suffixes = [s for s in SUFFIXES if not trade.endswith(s)]
                name = f'{first} {second} {trade} {rng.choice(suffixes)}'
            if name not in taken:
                taken.add(name)
                return name
        raise RuntimeError('Ran out of invented names')

    def _contacts(self) -> list[Contact]:
        rng, p = self.rng, self.profile
        taken: set[str] = set()
        chinese = list(CHINESE_WORDS)
        rng.shuffle(chinese)
        contacts: list[Contact] = []
        number = 0
        for kind in p.suppliers:
            for _ in range(kind.count):
                number += 1
                slot = f'{self.code}-sup-{number:03d}'
                name = self._business_name(kind.trade, taken, chinese if kind.language == 'zh' else None)
                bank = BankAccount(rng.choice(BANKS), self._account_number(p.number, number), '2025-01-01')
                contacts.append(Contact(
                    slot, self.code, 'supplier', name, kind.key, kind.account, kind.tax_code, kind.terms,
                    kind.language, *self._registration(number, 'supplier', kind.tax_code), self._postal(),
                    recurring=kind.recurring, cash=kind.cash, bank_accounts=(bank,)))
        number = 0
        for ckind in p.customers:
            for _ in range(ckind.count):
                number += 1
                slot = f'{self.code}-cus-{number:03d}'
                if ckind.habit in COUNTER_HABITS:
                    name, address = ckind.trade, self.identity_address
                else:
                    name, address = self._business_name(ckind.trade, taken, None), self._postal()
                contacts.append(Contact(
                    slot, self.code, 'customer', name, ckind.key, ckind.account, ckind.tax_code, ckind.terms,
                    'en', *self._registration(number, 'customer', ckind.tax_code), address, habit=ckind.habit))
        if 'bank_change' in p.features:
            contacts = self._bank_change(contacts)
        return contacts

    @property
    def identity_address(self) -> str:
        p = self.profile
        return f'Counter sales, {p.postcode} {p.city}, {p.state}'

    def _registration(self, number: int, role: str, tax_code: str) -> tuple[str, str, str | None]:
        # The registration number keeps two digits for the contact's number; a 100th contact of one role
        # would make it a digit longer than the real format.
        assert 0 < number < 100, f'{self.profile.code} has too many {role}s for the registration number format'
        digit = 1 if role == 'supplier' else 2
        year = 2010 + self.rng.randint(0, 15)
        ssm = f'{year}{"01" if role == "supplier" else "03"}{99}{self.profile.number:02d}{number:02d}'
        tin = f'C99{self.profile.number:02d}{digit}{number:05d}'
        sst = None if tax_code == 'NT' else (
            f'{"W" if tax_code.startswith("SV") else "B"}10-2606-99{self.profile.number:02d}{digit}{number:03d}')
        return ssm, tin, sst

    def _bank_change(self, contacts: list[Contact]) -> list[Contact]:
        """The first supplier of the company's first kind changes bank from the fourth month (5.14). Its kind
        bills at least once a month, so the first bill of that month carries the new details."""
        first_kind = self.profile.suppliers[0].key
        index = next(i for i, c in enumerate(contacts) if c.kind == first_kind)
        old = contacts[index]
        when = month_days(3)[0]
        banks = [bank for bank in BANKS if bank != old.bank_accounts[0].bank]
        new = BankAccount(self.rng.choice(banks), self._account_number(self.profile.number, 900 + index),
                          when.isoformat())
        contacts[index] = Contact(**{**old.__dict__, 'bank_accounts': old.bank_accounts + (new,)})
        return contacts

    # ----------------------------------------------------------------- entries and documents
    def _next(self, prefix: str) -> str:
        self.counters[prefix] = self.counters.get(prefix, 0) + 1
        return f'{self.code}-{prefix}-{self.counters[prefix]:04d}'

    def _entry(self, on: date, kind: str, memo: str, postings, *, documents=(), contact=None, bank_text=None,
               bank_ref=None, order: int = 0) -> None:
        if on > self.last:
            return  # after the end of the world: it never happens inside the story
        lines = tuple(Posting(account, cents(debit), cents(credit)) for account, debit, credit in postings
                      if debit or credit)
        self.entries.append((on, order, {'date': on.isoformat(), 'kind': kind, 'memo': memo, 'postings': lines,
                                         'documents': tuple(documents), 'contact': contact,
                                         'bank_text': bank_text, 'bank_ref': None if self.no_reference
                                         else bank_ref}))

    def _day(self, index: int, low: int = 1, high: int = 28) -> date:
        first, last = month_days(index)
        return first + timedelta(days=self.rng.randint(low - 1, min(high, last.day) - 1))

    def _count(self, per_month: float) -> int:
        whole = int(per_month)
        return whole + (1 if self.rng.random() < per_month - whole else 0)

    def _lines(self, items, target: Decimal, tax_code: str, account: str, number: int,
               single: bool = False) -> tuple[Line, ...]:
        """Lines adding up to about ``target``. A ``single`` document (rent, a retainer) is one line of one."""
        rng, rate = self.rng, TAX_CODES[tax_code][1]
        chosen = items[:1] if single else rng.sample(items, rng.randint(1, min(3, len(items))))
        weights = [Decimal(rng.randint(2, 9)) for _ in chosen]
        lines = []
        for description, weight in zip(chosen, weights):
            part = target * weight / sum(weights)
            quantity = Decimal(rng.randint(1, 12)) if part > 40 and not single else Decimal(1)
            unit = max(cents(part / quantity), CENT)
            net = cents(unit * quantity)
            lines.append(Line(description.replace('{n}', str(number)), quantity, unit, net, tax_code,
                              cents(net * rate), account))
        return tuple(lines)

    def _amount(self, low: Decimal, high: Decimal, factor: Decimal = Decimal(1)) -> Decimal:
        return cents((low + (high - low) * Decimal(self.rng.random())) * factor)

    def _document(self, kind: str, contact: Contact, issued: date, lines, *, number: str, terms: int,
                  language=None, related=None, pay_to=None, note=None) -> Document:
        prefix = {'supplier_bill': 'bill', 'receipt': 'rcpt', 'sales_invoice': 'inv', 'credit_note': 'cn'}[kind]
        doc = Document(self._next(prefix), self.code, kind, number, contact.slot, issued.isoformat(),
                       (issued + timedelta(days=terms)).isoformat(), tuple(lines), language or contact.language,
                       related, pay_to, note)
        self.documents.append(doc)
        return doc

    # ----------------------------------------------------------------- the month plan
    def _history(self) -> None:
        """Plan each month (who issues what, on which day, for how much), then issue that month's documents in
        date order, so document ids and printed numbers follow the calendar."""
        p, rng = self.profile, self.rng
        supplier_kinds = {kind.key: kind for kind in p.suppliers}
        customer_kinds = {kind.key: kind for kind in p.customers}
        suppliers = [c for c in self.contacts if c.role == 'supplier']
        customers = [c for c in self.contacts if c.role == 'customer']
        rise = None
        if 'price_rise' in p.features:
            rise = next((c.slot for c in suppliers if c.recurring and c.kind not in {'rent', 'insurance'}), None)
        for c in suppliers:
            supplier = supplier_kinds[c.kind]
            self.state[c.slot] = {'base': self._amount(supplier.low, supplier.high), 'day': rng.randint(1, 10),
                                  'serial': rng.randint(100, 9000),
                                  'prefix': ''.join(word[0] for word in c.name.split()[:2]).upper()}
        for c in customers:
            customer = customer_kinds[c.kind]
            self.state[c.slot] = {'retainer': self._amount(customer.low, customer.high), 'claim': 0}
        for index in range(MONTH_COUNT):
            first, _last = month_days(index)
            factor = p.seasonality[index]
            plan: list[tuple] = []  # (issued, side, contact, kind, amount)
            for c in suppliers:
                skind, st = supplier_kinds[c.kind], self.state[c.slot]
                if skind.recurring:
                    amount = cents(st['base'] * (1 + (Decimal(rng.random()) - Decimal('0.5')) * Decimal('0.06')))
                    if c.slot == rise and index == 4:
                        amount = cents(st['base'] * Decimal('1.30'))
                        self.events[index].append(f'{c.slot} bills about 30% above its usual amount')
                    plan.append((first + timedelta(days=st['day'] - 1), 'supplier', c, skind, amount))
                else:
                    for _ in range(self._count(skind.per_month * float(factor))):
                        plan.append((self._day(index), 'supplier', c, skind,
                                     self._amount(skind.low, skind.high, factor)))
            for c in customers:
                ckind, st = customer_kinds[c.kind], self.state[c.slot]
                if ckind.retainer:
                    plan.append((first, 'customer', c, ckind, st['retainer']))
                else:
                    for _ in range(self._count(ckind.per_month * float(factor))):
                        plan.append((self._day(index), 'customer', c, ckind,
                                     self._amount(ckind.low, ckind.high, factor)))
            grouped: dict[str, tuple[Contact, list[Document]]] = {}
            for _order, (issued, side, c, kind, amount) in sorted(enumerate(plan), key=lambda e: (e[1][0], e[0])):
                if side == 'supplier':
                    self._supplier_document(c, kind, issued, amount, index)
                elif kind.habit == 'cash':
                    self._counter_sale(c, kind, issued, amount)
                elif kind.habit == 'gateway':
                    self._gateway_week(c, kind, issued, amount)
                else:
                    self.state[c.slot]['claim'] += 1
                    doc = self._invoice(c, kind, issued, amount, self.state[c.slot]['claim'])
                    if kind.habit == 'grouped':
                        grouped.setdefault(c.slot, (c, []))[1].append(doc)
                    else:
                        self._collect(c, kind, doc, index)
            for contact, docs in grouped.values():
                self._grouped_payment(contact, docs, index)

    def _supplier_document(self, contact: Contact, kind: SupplierKind, issued: date, amount: Decimal,
                           index: int) -> None:
        st = self.state[contact.slot]
        st['serial'] += 1
        serial = st['serial']
        lines = self._lines(kind.items, amount, kind.tax_code, kind.account, serial, single=kind.recurring)
        if kind.cash:
            doc = self._document('receipt', contact, issued, lines, number=f'{serial:06d}', terms=0)
            self._entry(issued, 'receipt', f'{contact.name}: {lines[0].description}',
                        [(kind.account, doc.subtotal, 0), (TAX_IN, doc.tax, 0), (CASH, 0, doc.total)],
                        documents=(doc.item_id,), contact=contact.slot)
            return
        pay_to = [bank for bank in contact.bank_accounts if bank.since <= issued.isoformat()][-1]
        note = None
        if pay_to is not contact.bank_accounts[0] and contact.slot not in self.announced:
            self.announced.add(contact.slot)
            note = 'Please note our new bank account details.'
        doc = self._document('supplier_bill', contact, issued, lines, number=f"{st['prefix']}-{serial:05d}",
                             terms=kind.terms, pay_to=pay_to, note=note)
        if note:
            self.events[index].append(f'{contact.slot} sends {doc.item_id} with new bank details '
                                      f'({pay_to.bank}, account ending {pay_to.number[-4:]})')
        self._entry(issued, 'supplier_bill', f'{contact.name} {doc.number}',
                    [(kind.account, doc.subtotal, 0), (TAX_IN, doc.tax, 0), (AP, 0, doc.total)],
                    documents=(doc.item_id,), contact=contact.slot)
        paid = issued + timedelta(days=max(1, kind.terms - self.rng.randint(0, 3)))
        self._entry(paid, 'supplier_payment', f'Paid {contact.name} {doc.number}',
                    [(AP, doc.total, 0), (BANK, 0, doc.total)], documents=(doc.item_id,), contact=contact.slot,
                    bank_text=f'IBG DEBIT {contact.name.upper()[:24]}', bank_ref=doc.number)

    # ----------------------------------------------------------------- customers
    def _grouped_payment(self, contact: Contact, docs: list[Document], index: int) -> None:
        """A customer that pays all of one month's invoices in one transfer in the next month (5.14)."""
        if index + 1 >= MONTH_COUNT:
            return
        paid = month_days(index + 1)[0] + timedelta(days=self.rng.randint(14, 22))
        total = sum((doc.total for doc in docs), ZERO)
        self._entry(paid, 'customer_receipt', f'{contact.name} pays {len(docs)} invoices at once',
                    [(BANK, total, 0), (AR, 0, total)], documents=tuple(doc.item_id for doc in docs),
                    contact=contact.slot, bank_text=f'IBG CREDIT {contact.name.upper()[:24]}',
                    bank_ref=f'{docs[0].number}-{docs[-1].number[-4:]}')
        if len(docs) > 1:
            self.events[index + 1].append(f'{contact.slot} pays {len(docs)} invoices in one transfer')

    def _invoice(self, contact: Contact, kind: CustomerKind, issued: date, amount: Decimal, claim: int) -> Document:
        lines = self._lines(kind.items, amount, kind.tax_code, kind.account, claim, single=kind.retainer)
        number = f'INV-{issued:%y%m}-{self.counters.get("inv", 0) + 1:04d}'
        retained = cents(sum((line.net + line.tax for line in lines), ZERO) * Decimal('0.10'))
        note = f'Less retention 10%: RM {retained}' if kind.habit == 'retention' else None
        doc = self._document('sales_invoice', contact, issued, lines, number=number, terms=kind.terms,
                             language='en', note=note)
        income: dict[str, Decimal] = {}
        for line in doc.lines:
            income[line.account] = income.get(line.account, ZERO) + line.net
        postings: list[tuple[str, Decimal | int, Decimal | int]] = [(AR, doc.total - (retained if note else ZERO), 0)]
        if note:
            postings.append((RETENTION, retained, 0))
        postings += [(account, 0, net) for account, net in sorted(income.items())] + [(TAX_OUT, 0, doc.tax)]
        self._entry(issued, 'sales_invoice', f'{contact.name} {doc.number}', postings, documents=(doc.item_id,),
                    contact=contact.slot)
        return doc

    def _collect(self, contact: Contact, kind: CustomerKind, doc: Document, index: int) -> None:
        rng, issued = self.rng, date.fromisoformat(doc.issued)
        due = issued + timedelta(days=kind.terms)
        text = f'IBG CREDIT {contact.name.upper()[:24]}'

        def receive(on, amount, memo):
            self._entry(on, 'customer_receipt', memo, [(BANK, amount, 0), (AR, 0, amount)],
                        documents=(doc.item_id,), contact=contact.slot, bank_text=text, bank_ref=doc.number)

        habit = contact.habit
        if habit == 'on_time':
            receive(max(issued + timedelta(days=1), due - timedelta(days=rng.randint(0, 5))),
                    doc.total, f'{contact.name} pays {doc.number}')
        elif habit == 'late':
            receive(due + timedelta(days=rng.randint(10, 50)), doc.total, f'{contact.name} pays {doc.number} late')
        elif habit == 'overdue':
            if index < MONTH_COUNT - 3:
                receive(due + timedelta(days=rng.randint(20, 40)), doc.total,
                        f'{contact.name} pays {doc.number} late')
            elif doc.issued[:7] == MONTHS[MONTH_COUNT - 3]:
                self.events[index].append(f'{contact.slot} stops paying; {doc.item_id} is the first left owing')
        elif habit == 'partial':
            half = cents(doc.total / 2)
            receive(due, half, f'{contact.name} pays half of {doc.number}')
            receive(due + timedelta(days=rng.randint(30, 45)), doc.total - half,
                    f'{contact.name} pays the rest of {doc.number}')
            self.events[index].append(f'{contact.slot} agrees to pay {doc.item_id} in two parts')
        elif habit == 'retention':
            receive(due, doc.total - cents(doc.total * Decimal('0.10')),
                    f'{contact.name} pays {doc.number} less retention')

    def _counter_sale(self, contact: Contact, kind: CustomerKind, on: date, amount: Decimal) -> None:
        tax = cents(amount * TAX_CODES[kind.tax_code][1])
        self._entry(on, 'counter_sales', f'{contact.name}: takings to {on:%d %b}',
                    [(CASH, amount + tax, 0), (kind.account, 0, amount), (TAX_OUT, 0, tax)], contact=contact.slot)
        if 'cash_deposits' in self.profile.features:
            deposit = step(cents(amount + tax) * Decimal('0.9'), 10, ROUND_FLOOR)
            self._entry(on + timedelta(days=1), 'cash_deposit', 'Takings banked', [(BANK, deposit, 0), (CASH, 0, deposit)],
                        bank_text='CASH DEPOSIT CDM', bank_ref=f'CDM{on:%m%d}')

    def _gateway_week(self, contact: Contact, kind: CustomerKind, on: date, amount: Decimal) -> None:
        """A week of marketplace orders, collected by the gateway and paid out three days later, net of its
        fee and of any refund issued as a credit note in between."""
        self._entry(on, 'gateway_sales', f'{contact.name}: orders to {on:%d %b}',
                    [(GATEWAY, amount, 0), (kind.account, 0, amount)], contact=contact.slot)
        refund = ZERO
        if 'refunds' in self.profile.features and self.rng.random() < 0.5:
            refund = cents(amount * Decimal(self.rng.randint(3, 12)) / 100)
            back = min(on + timedelta(days=1), month_days(MONTHS.index(on.isoformat()[:7]))[1])
            if back <= self.last:
                line = Line('Refund for returned items', Decimal(1), refund, refund, kind.tax_code, ZERO, RETURNS)
                doc = self._document('credit_note', contact, back, [line], number=f'CN-{back:%y%m%d}',
                                     terms=0, language='en', note='Customer returned the goods')
                self._entry(back, 'refund', f'Refund {doc.number}', [(RETURNS, refund, 0), (GATEWAY, 0, refund)],
                            documents=(doc.item_id,), contact=contact.slot)
            else:
                refund = ZERO
        fee = cents(amount * GATEWAY_RATE)
        payout = on + timedelta(days=3)
        self._entry(payout, 'gateway_payout', 'Gateway payout',
                    [(BANK, amount - refund - fee, 0), (GATEWAY_FEES, fee, 0), (GATEWAY, 0, amount - refund)],
                    bank_text='PAYOUT FROM GATEWAY', bank_ref=f'PO{payout:%y%m%d}')

    # ----------------------------------------------------------------- the rest of a month
    def _running(self) -> None:
        p = self.profile
        for index in range(MONTH_COUNT):
            first, last = month_days(index)
            payday = last - timedelta(days=2)
            self._entry(payday, 'payroll', 'Salaries for the month', [(SALARIES, p.payroll, 0), (BANK, 0, p.payroll)],
                        bank_text='SALARY IBG BULK', bank_ref=f'SAL{first:%y%m}')
            self._entry(last, 'bank_charge', 'Bank service charge', [(BANK_CHARGES, p.bank_fee, 0), (BANK, 0, p.bank_fee)],
                        bank_text='SERVICE CHARGE', bank_ref=None, order=8)

    def _opening(self) -> dict:
        p = self.profile
        debits = [(BANK, p.opening_bank, 0), (CASH, p.opening_cash, 0)] + [(a, v, 0) for a, v in p.fixed_assets]
        total = sum((d for _a, d, _c in debits), ZERO)
        retained = total - p.share_capital
        # Retained earnings balance the opening entry. Below zero they are accumulated losses, posted as a
        # debit: a journal line never carries a negative amount (journal_lines checks debit, credit >= 0).
        retained_line = (RETAINED, 0, retained) if retained >= 0 else (RETAINED, -retained, 0)
        postings = debits + [(CAPITAL, 0, p.share_capital), retained_line]
        return {'date': self.first.isoformat(), 'kind': 'opening', 'memo': 'Opening balances',
                'postings': tuple(Posting(a, cents(d), cents(c)) for a, d, c in postings),
                'documents': (), 'contact': None, 'bank_text': None, 'bank_ref': None}

    def _top_ups(self) -> None:
        """Month by month in date order: keep cash and bank at or above their floors, and bank cash beyond the
        float at month end. Added entries fall on the month's first or last day."""
        bank, cash = self.profile.opening_bank, self.profile.opening_cash
        for index in range(MONTH_COUNT):
            first, last = month_days(index)
            month = [e for e in self.entries if first <= e[0] <= last]
            low_cash, low_bank, end_cash, end_bank = self._walk(month, bank, cash)
            if low_cash < 0:
                draw = step(-low_cash + CASH_FLOAT, 100)
                self._entry(first, 'cash_withdrawal', 'Cash drawn for petty cash', [(CASH, draw, 0), (BANK, 0, draw)],
                            bank_text='CASH WITHDRAWAL', bank_ref=None, order=-2)
                low_bank, end_cash, end_bank = low_bank - draw, end_cash + draw, end_bank - draw
            if low_bank < BANK_FLOOR:
                advance = step(BANK_FLOOR - low_bank, 5000)
                self._entry(first, 'director_advance', 'Director advances money to the company',
                            [(BANK, advance, 0), (DIRECTOR, 0, advance)],
                            bank_text='IBG CREDIT DIRECTOR ADVANCE', bank_ref=f'DIR{first:%y%m}', order=-1)
                self.events[index].append(f'The director advances RM {advance:,} to keep the bank above its floor')
                end_bank += advance
            if end_cash > CASH_FLOAT * 4:
                deposit = step(end_cash - CASH_FLOAT, 10, ROUND_FLOOR)
                self._entry(last, 'cash_deposit', 'Month-end cash banked', [(BANK, deposit, 0), (CASH, 0, deposit)],
                            bank_text='CASH DEPOSIT CDM', bank_ref=f'CDM{last:%m%d}', order=9)
                end_cash, end_bank = end_cash - deposit, end_bank + deposit
            bank, cash = end_bank, end_cash

    @staticmethod
    def _walk(month, bank: Decimal, cash: Decimal):
        low_bank, low_cash = bank, cash
        for _on, _order, fields in sorted(month, key=lambda e: (e[0], e[1])):
            for p in fields['postings']:
                if p.account == BANK:
                    bank += p.debit - p.credit
                elif p.account == CASH:
                    cash += p.debit - p.credit
            low_bank, low_cash = min(low_bank, bank), min(low_cash, cash)
        return low_cash, low_bank, cash, bank

    # ----------------------------------------------------------------- putting it together
    def build(self) -> CompanyBooks:
        self._history()
        self._running()
        self._top_ups()
        ordered = sorted(self.entries, key=lambda e: (e[0], e[1]))
        entries = [Entry(f'{self.code}-je-0000', self.code, **self._opening())]
        bank_lines: list[BankLine] = []
        for number, (_on, _order, fields) in enumerate(ordered, 1):
            entry = Entry(f'{self.code}-je-{number:04d}', self.code, **fields)
            entries.append(entry)
            moved = entry.movement(BANK)
            if moved:
                bank_lines.append(BankLine(f'{self.code}-bank-{len(bank_lines) + 1:04d}', self.code, entry.date,
                                           moved, entry.bank_text or entry.memo.upper(), entry.bank_ref,
                                           entry.documents, entry.entry_id))
        accounts = tuple(sorted(set(COA) | set(self.profile.extra_accounts)))
        story = tuple(self._story(index, entries) for index in range(MONTH_COUNT))
        return CompanyBooks(self.profile, MONTHS, self.identity, accounts, tuple(self.contacts), (),
                            tuple(entries), tuple(self.documents), tuple(bank_lines), story)

    def _story(self, index: int, entries: list[Entry]) -> MonthStory:
        month = MONTHS[index]
        kinds: dict[str, int] = {}
        for doc in self.documents:
            if doc.issued[:7] == month:
                kinds[doc.kind] = kinds.get(doc.kind, 0) + 1
        counts = ', '.join(f'{count} {kind.replace("_", " ")}{"s" if count != 1 else ""}'
                           for kind, count in sorted(kinds.items()))
        headline = self.profile.beats[index] if index < len(self.profile.beats) else 'An ordinary month'
        events = ((f'Documents: {counts}',) if counts else ()) + tuple(self.events[index])
        return MonthStory(month, headline, events)


# --------------------------------------------------------------------------- the world
_FULL_CACHE: dict[tuple[int, str], CompanyBooks] = {}


def company_books(code: str, seed: int = DEFAULT_SEED) -> CompanyBooks:
    """All six months of one company. Cached: the books are immutable."""
    key = (seed, code)
    if key not in _FULL_CACHE:
        _FULL_CACHE[key] = _Builder(PROFILE_BY_CODE[code], seed).build()
    return _FULL_CACHE[key]


def _cut(books: CompanyBooks, months: int, logins: tuple[Login, ...]) -> CompanyBooks:
    last = month_days(months - 1)[1].isoformat()
    return CompanyBooks(
        books.profile, books.months[:months], books.identity, books.accounts, books.contacts,
        tuple(login for login in logins if login.company == books.code),
        tuple(e for e in books.entries if e.date <= last), tuple(d for d in books.documents if d.issued <= last),
        tuple(b for b in books.bank_lines if b.posted_date <= last), books.story[:months])


def build_world(size: str = 'demo', seed: int = DEFAULT_SEED) -> World:
    """The world of one size (``demo``, ``uat`` or ``full``) from one seed."""
    if size not in SIZES:
        raise ValueError(f'Unknown size {size!r}; choose one of {", ".join(SIZES)}')
    codes, months = SIZES[size]
    logins = logins_for(codes, seed)
    companies = tuple(_cut(company_books(code, seed), months, logins) for code in codes)
    return World(size, seed, MONTHS[:months], companies, logins)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Build the synthetic world and print a summary.')
    parser.add_argument('--size', choices=tuple(SIZES), default='demo')
    parser.add_argument('--seed', type=int, default=DEFAULT_SEED)
    parser.add_argument('--json', type=Path, help='also write the whole world to this JSON file')
    args = parser.parse_args(argv)
    world = build_world(args.size, args.seed)
    print(f'World {world.size}, seed {world.seed}: {len(world.companies)} companies, months '
          f'{world.months[0]} to {world.months[-1]}, {len(world.logins)} sign-in slots')
    for books in world.companies:
        s = books.summary()
        docs = ', '.join(f'{v} {k}' for k, v in sorted(s['documents'].items()))
        print(f"  {s['company']:<5} {s['name']:<42} {s['suppliers']:>3} suppliers {s['customers']:>3} customers "
              f"{s['logins']:>2} logins  {docs}; {s['bank_lines']} bank lines; debits {s['debits']} = credits "
              f"{s['credits']}: {'balanced' if s['balanced'] else 'NOT BALANCED'}")
    if args.json:
        args.json.write_text(json.dumps(world.to_dict(), indent=1, ensure_ascii=False), encoding='utf-8')
        print(f'Wrote {args.json}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
