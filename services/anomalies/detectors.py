"""The seven senior-review checks, as pure functions over plain records (no database, no model).

Each check returns findings for the postings inside the review period [start, end], compared with everything posted
before them. A finding is a plain dict (see `finding`) with its evidence, the history it was compared with
(`comparison`, drawn by the frontend as a mini chart) and a suggested next step. Thresholds live in `config`.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

from services.anomalies import config

CHECKS = {
    'SR-AMOUNT': 'Unusual amount for this supplier',
    'SR-ACCOUNT': "Different account from this supplier's history",
    'SR-ROUND': 'Round-number expense',
    'SR-DATE': 'Unusual posting date',
    'SR-BALANCE': 'Balance on the wrong side',
    'SR-DUP-PAY': 'Same payment made twice',
    'SR-MANUAL': 'Manual journal on bank, cash or suspense',
}
SEVERITY_ORDER = {'high': 0, 'medium': 1, 'low': 2}
CENT = Decimal('0.01')


# ------------------------------------------------------------------ plain records


@dataclass(frozen=True)
class Line:
    code: str
    name: str
    account_type: str
    debit: Decimal = Decimal('0')
    credit: Decimal = Decimal('0')
    bank: bool = False       # a bank or cash account
    suspense: bool = False   # a suspense / clearing account


@dataclass(frozen=True)
class Posting:
    """One posted entry: a typed document's journal, a scanned bill's journal, or a manual journal."""
    key: str                  # 'typed:<id>', 'scanned:<document id>', 'journal:<id>'
    kind: str                 # the document type ('bill', 'purchase-payment', 'journal-entry', ...) or 'manual'
    number: str
    party_key: str | None     # the supplier or customer: its id, else its normalised name
    party: str | None
    document_date: date
    ledger_date: date
    total: Decimal
    href: str
    currency: str = 'MYR'
    lines: tuple[Line, ...] = ()
    targets: frozenset[str] = frozenset()   # for a payment: the bills it was applied to

    @property
    def label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind.replace('-', ' ').capitalize())

    def expense_accounts(self) -> tuple[tuple[str, str], ...]:
        """The expense accounts this entry debited, largest first: (code, name)."""
        debits: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for line in self.lines:
            if line.account_type == 'expense' and line.debit > 0:
                debits[(line.code, line.name)] += line.debit
        return tuple(sorted(debits, key=lambda key: (-debits[key], key[0])))


@dataclass(frozen=True)
class Balance:
    """A customer's or supplier's balance at the end of the period. Positive is the normal side (a customer owes us,
    we owe a supplier); negative is the wrong side."""
    contact_id: str
    kind: str        # 'customer' | 'supplier'
    name: str
    balance: Decimal
    last_activity: date | None = None
    currency: str = 'MYR'


KIND_LABELS = {'bill': 'Bill', 'scanned-bill': 'Scanned bill', 'invoice': 'Invoice', 'purchase-payment': 'Payment made',
               'payment': 'Payment received', 'money-out': 'Money out', 'money-in': 'Money in',
               'bank-transfer': 'Bank transfer', 'journal-entry': 'Journal entry', 'manual': 'Manual journal',
               'refund': 'Refund paid', 'purchase-refund': 'Refund received', 'credit-note': 'Credit note',
               'debit-note': 'Debit note', 'purchase-credit-note': 'Supplier credit note',
               'purchase-debit-note': 'Supplier debit note'}


# ------------------------------------------------------------------ helpers


def fingerprint(key: str) -> str:
    """The finding id: stable for the same check on the same record, 20 hex characters like the inbox's ids."""
    return hashlib.sha256(f'SENIOR_REVIEW|{key}'.encode()).hexdigest()[:20]


def money(amount: Decimal | None, currency: str = 'MYR') -> str:
    return '-' if amount is None else f'{currency} {amount:,.2f}'


def plain(amount: Decimal) -> str:
    return f'{amount.quantize(CENT, rounding=ROUND_HALF_UP):.2f}'


def day(value: date | None) -> str:
    return f'{value.day} {value:%b %Y}' if value else ''


def ev(label: str, value: str, href: str | None = None) -> dict:
    return {'label': label, 'value': value, 'href': href}


def plural(count: int, word: str) -> str:
    return f'{count} {word}{"" if count == 1 else "s"}'


def record_of(posting: Posting) -> dict:
    return {'label': posting.label, 'number': posting.number, 'party': posting.party, 'date': posting.ledger_date.isoformat(),
            'amount': plain(posting.total), 'currency': posting.currency, 'href': posting.href}


def finding(check: str, key: str, severity: str, title: str, reason: str, next_step: str, *, record: dict,
            evidence: list[dict], comparison: dict) -> dict:
    return {'id': fingerprint(f'{check}|{key}'), 'check': check, 'checkName': CHECKS[check], 'severity': severity,
            'title': title, 'reason': reason, 'nextStep': next_step, 'record': record, 'evidence': evidence,
            'comparison': comparison, 'decision': None}


def _in(posting: Posting, start: date, end: date) -> bool:
    return start <= posting.ledger_date <= end


def _history(bills: list[Posting], bill: Posting, size: int) -> list[Posting]:
    """The supplier's posted bills before this one (by ledger date, then document date), newest first."""
    earlier = [other for other in bills if other.key != bill.key and other.party_key == bill.party_key
               and (other.ledger_date, other.document_date, other.key) < (bill.ledger_date, bill.document_date, bill.key)]
    return sorted(earlier, key=lambda b: (b.ledger_date, b.document_date, b.key), reverse=True)[:size]


# ------------------------------------------------------------------ 1. amount far above the supplier's usual


def amount_outliers(bills: list[Posting], start: date, end: date) -> list[dict]:
    found = []
    for bill in bills:
        if not _in(bill, start, end) or not bill.party_key or bill.total < config.AMOUNT_MIN_VALUE:
            continue
        history = _history(bills, bill, config.AMOUNT_HISTORY)
        if len(history) < config.AMOUNT_MIN_HISTORY:
            continue
        usual = Decimal(str(median(b.total for b in history))).quantize(CENT, rounding=ROUND_HALF_UP)
        if usual <= 0 or bill.total <= usual * config.AMOUNT_RATIO:
            continue
        ratio = (bill.total / usual).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)
        severity = 'high' if ratio >= config.AMOUNT_HIGH_RATIO else 'medium'
        count = len(history)
        found.append(finding(
            'SR-AMOUNT', bill.key, severity,
            f'{bill.party} {bill.number}: {ratio}× their usual bill',
            f'{money(bill.total, bill.currency)} is {ratio}× the median ({money(usual, bill.currency)}) of their last '
            f'{plural(count, "posted bill")}.',
            'Check the quantities and prices against the purchase order or delivery note, and that the bill belongs '
            'to this company and period.',
            record=record_of(bill),
            evidence=[ev(bill.label, f'{bill.number} · {day(bill.ledger_date)} · {money(bill.total, bill.currency)}', bill.href),
                      ev('Usual', f'Median {money(usual, bill.currency)} of the last {plural(count, "posted bill")}'),
                      *[ev(f'Earlier bill {b.number}', f'{day(b.ledger_date)} · {money(b.total, b.currency)}', b.href)
                        for b in history[:5]]],
            comparison={'type': 'amount', 'currency': bill.currency, 'this': plain(bill.total), 'usual': plain(usual),
                        'ratio': str(ratio), 'outOf': count,
                        'basis': f'median of the last {plural(count, "posted bill")}',
                        'history': [{'number': b.number, 'date': b.ledger_date.isoformat(), 'amount': plain(b.total),
                                     'href': b.href} for b in reversed(history)]}))
    return found


# ------------------------------------------------------------------ 2. account used differently


def account_changes(bills: list[Posting], start: date, end: date) -> list[dict]:
    found = []
    for bill in bills:
        accounts = bill.expense_accounts()
        if not _in(bill, start, end) or not bill.party_key or not accounts:
            continue
        history = [b for b in _history(bills, bill, config.ACCOUNT_HISTORY) if b.expense_accounts()]
        if len(history) < config.ACCOUNT_MIN_HISTORY:
            continue
        used = Counter(account for b in history for account in set(b.expense_accounts()))
        (top, top_count), = used.most_common(1)
        out_of = len(history)
        this = accounts[0]
        if this == top or top_count / out_of < config.ACCOUNT_DOMINANT_SHARE:
            continue
        if used.get(this, 0) / out_of > config.ACCOUNT_RARE_SHARE:
            continue
        before = used.get(this, 0)
        found.append(finding(
            'SR-ACCOUNT', bill.key, 'medium',
            f'{bill.party} {bill.number} went to {this[0]} {this[1]}',
            f'{top_count} of their last {plural(out_of, "posted bill")} went to {top[0]} {top[1]}; '
            + ('none went to' if not before else f'only {before} went to') + f' {this[0]}.',
            f'Open the bill and confirm what was bought. If it is the usual purchase, move it to {top[0]} with a '
            'journal; if it is new, note why.',
            record=record_of(bill),
            evidence=[ev(bill.label, f'{bill.number} · {day(bill.ledger_date)} · {this[0]} {this[1]}', bill.href),
                      ev('Usual account', f'{top[0]} {top[1]} on {top_count} of {out_of}'),
                      *[ev(f'Earlier bill {b.number}', f'{day(b.ledger_date)} · {b.expense_accounts()[0][0]}', b.href)
                        for b in history[:5]]],
            comparison={'type': 'account', 'outOf': out_of, 'this': {'code': this[0], 'name': this[1]},
                        'accounts': [{'code': code, 'name': name, 'count': count, 'current': (code, name) == this}
                                     for (code, name), count in used.most_common(4)]
                        + ([] if before else [{'code': this[0], 'name': this[1], 'count': 0, 'current': True}])}))
    return found


# ------------------------------------------------------------------ 3. round-number expense postings


def round_amounts(postings: list[Posting], start: date, end: date) -> list[dict]:
    found = []
    for posting in postings:
        if not _in(posting, start, end):
            continue
        debits: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for line in posting.lines:
            if line.account_type == 'expense' and line.debit > 0:
                debits[(line.code, line.name)] += line.debit
        hits = [(account, amount) for account, amount in debits.items()
                if amount >= config.ROUND_MIN and amount % config.ROUND_STEP == 0]
        if not hits:
            continue
        (code, name), amount = max(hits, key=lambda hit: hit[1])
        who = f' to {posting.party}' if posting.party else ''
        found.append(finding(
            'SR-ROUND', posting.key, 'low',
            f'{posting.label} {posting.number}: exactly {money(amount, posting.currency)} to {code} {name}',
            f'A round {money(amount, posting.currency)} expense{who}. Real invoices rarely come to a whole thousand; '
            'estimates, advances and made-up entries often do.',
            'Check there is an invoice or agreement for exactly this amount. If it is an estimate or a deposit, '
            'it may belong in accruals or prepayments instead.',
            record=record_of(posting),
            evidence=[ev(posting.label, f'{posting.number} · {day(posting.ledger_date)}', posting.href),
                      ev('Expense line', f'{code} {name} · {money(amount, posting.currency)}'),
                      ev('Rule', f'At least {money(config.ROUND_MIN, posting.currency)} and a multiple of '
                                 f'{config.ROUND_STEP:,}')],
            comparison={'type': 'round', 'currency': posting.currency, 'amount': plain(amount),
                        'account': {'code': code, 'name': name}, 'threshold': plain(config.ROUND_MIN)}))
    return found


# ------------------------------------------------------------------ 4. weekend / holiday dates, far from the document


def unusual_dates(postings: list[Posting], start: date, end: date, holidays: dict[date, str]) -> list[dict]:
    found = []
    for posting in postings:
        if not _in(posting, start, end):
            continue
        when = posting.ledger_date
        gap = (when - posting.document_date).days
        reasons, severity = [], 'low'
        holiday = config.holiday_name(when, holidays)
        weekend = when.weekday() in config.WEEKEND_DAYS
        if posting.kind in config.DATED_TYPES and (holiday or weekend) and posting.total >= config.DATED_MIN:
            reasons.append(f'dated {when:%A} {day(when)}' + (f', {holiday}' if holiday else ''))
        if posting.kind in {'bill', 'scanned-bill', 'invoice'} and abs(gap) > config.DATE_GAP_DAYS:
            side = 'after' if gap > 0 else 'before'
            reasons.append(f'posted {abs(gap)} days {side} the document date ({day(posting.document_date)})')
            severity = 'medium' if gap < 0 else severity
        if not reasons:
            continue
        found.append(finding(
            'SR-DATE', posting.key, severity,
            f'{posting.label} {posting.number}: ' + reasons[0],
            f'{posting.label} {posting.number} is ' + ' and '.join(reasons) + '. Entries on days the office is '
            'closed, or far from the document, are worth a second look.',
            'Confirm the date with the bank statement or the document. If the date is wrong, correct it in the '
            'right period; if it is right, note why (for example an online payment made at the weekend).',
            record=record_of(posting),
            evidence=[ev(posting.label, f'{posting.number} · {money(posting.total, posting.currency)}', posting.href),
                      ev('Ledger date', f'{when:%A} {day(when)}' + (f' · {holiday}' if holiday else '')),
                      ev('Document date', day(posting.document_date))],
            comparison={'type': 'date', 'ledgerDate': when.isoformat(), 'documentDate': posting.document_date.isoformat(),
                        'weekday': f'{when:%A}', 'weekend': weekend, 'holiday': holiday, 'gapDays': gap,
                        'gapLimit': config.DATE_GAP_DAYS}))
    return found


# ------------------------------------------------------------------ 5. balances on the wrong side


def wrong_side_balances(balances: list[Balance], period: str) -> list[dict]:
    found = []
    for item in balances:
        if item.balance > -config.BALANCE_MIN:
            continue
        amount = money(-item.balance, item.currency)
        href = f'contacts/{item.contact_id}'
        if item.kind == 'customer':
            title = f'{item.name} has a credit balance of {amount}'
            reason = (f'We owe {item.name} {amount} at the end of {period}: payments and credits are more than what '
                      'was invoiced. That is usually an overpayment, a payment applied to the wrong customer, or a '
                      'credit note not used yet.')
            step = ('Open the statement of account. Apply the money to an open invoice, refund it, or correct the '
                    'customer the payment was recorded against.')
            normal = 'Amount owed by the customer'
        else:
            title = f'{item.name} has a debit balance of {amount}'
            reason = (f'{item.name} owes us {amount} at the end of {period}: we paid or were credited more than they '
                      'billed. That is usually a payment made twice, a bill not recorded yet, or an unused credit '
                      'note.')
            step = ('Open the statement of account and look for a duplicate payment or a missing bill. Ask the '
                    'supplier for a statement, then apply the credit or ask for a refund.')
            normal = 'Amount owed to the supplier'
        found.append(finding(
            'SR-BALANCE', f'{item.kind}|{item.contact_id}|{period}', 'medium', title, reason, step,
            record={'label': 'Customer' if item.kind == 'customer' else 'Supplier', 'number': item.name,
                    'party': item.name, 'date': item.last_activity.isoformat() if item.last_activity else None,
                    'amount': plain(item.balance), 'currency': item.currency, 'href': href},
            evidence=[ev('Contact', item.name, href),
                      ev('Balance at period end', f'{amount} on the wrong side'),
                      *([ev('Last entry', day(item.last_activity))] if item.last_activity else []),
                      ev('Statement of account', 'Open the contact to see every entry', href)],
            comparison={'type': 'balance', 'side': item.kind, 'currency': item.currency, 'balance': plain(item.balance),
                        'normal': normal}))
    return found


# ------------------------------------------------------------------ 6. same amount paid to the same supplier twice


def duplicate_payments(payments: list[Posting], start: date, end: date) -> list[dict]:
    found = []
    by_key: dict[tuple, list[Posting]] = defaultdict(list)
    for payment in payments:
        if payment.party_key and payment.total >= config.DUPLICATE_MIN:
            by_key[(payment.party_key, payment.total, payment.currency)].append(payment)
    for group in by_key.values():
        group.sort(key=lambda p: (p.ledger_date, p.key))
        for first, second in zip(group, group[1:]):
            days = (second.ledger_date - first.ledger_date).days
            if days > config.DUPLICATE_DAYS or not _in(second, start, end):
                continue
            same_bill = bool(first.targets & second.targets)
            reason = (f'{money(second.total, second.currency)} was paid to {second.party} on {day(first.ledger_date)} '
                      f'and again on {day(second.ledger_date)}, {plural(days, "day")} apart.')
            if same_bill:
                reason += ' Both were applied to the same bill.'
            found.append(finding(
                'SR-DUP-PAY', f'{first.key}|{second.key}', 'high', f'{second.party}: {money(second.total, second.currency)} '
                f'paid twice in {plural(days, "day")}', reason,
                'Check the bank statement for both payments and the bills they settle. If one is a duplicate, ask the '
                'supplier for a refund or a credit against the next bill.',
                record=record_of(second),
                evidence=[ev('First payment', f'{first.number} · {day(first.ledger_date)} · {money(first.total, first.currency)}',
                             first.href),
                          ev('Second payment', f'{second.number} · {day(second.ledger_date)} · '
                                               f'{money(second.total, second.currency)}', second.href),
                          ev('Applied to', 'the same bill' if same_bill else 'different or no bills')],
                comparison={'type': 'pair', 'currency': second.currency, 'days': days, 'limit': config.DUPLICATE_DAYS,
                            'sameBill': same_bill,
                            'first': {'number': first.number, 'date': first.ledger_date.isoformat(),
                                      'amount': plain(first.total), 'href': first.href},
                            'second': {'number': second.number, 'date': second.ledger_date.isoformat(),
                                       'amount': plain(second.total), 'href': second.href}}))
    return found


# ------------------------------------------------------------------ 7. manual journals on bank, cash or suspense


def manual_bank_journals(journals: list[Posting], start: date, end: date) -> list[dict]:
    found = []
    for journal in journals:
        if not _in(journal, start, end):
            continue
        flagged = [line for line in journal.lines if line.bank or line.suspense]
        if not flagged:
            continue
        suspense = any(line.suspense for line in flagged)
        names = ', '.join(dict.fromkeys(f'{line.code} {line.name}' for line in flagged))
        what = 'a suspense account' if suspense and not any(l.bank for l in flagged) else 'a bank or cash account'
        found.append(finding(
            'SR-MANUAL', journal.key, 'medium',
            f'{journal.label} {journal.number} posts {money(journal.total, journal.currency)} to {names}',
            f'A journal keyed in by hand moved {what} ({names}). Bank and cash should normally move only through '
            'payments, receipts and bank lines that match the statement; suspense should be cleared, not added to.',
            'Match it to the bank statement (or clear the suspense item) and attach the support. If it corrects an '
            'error, note which entry it corrects.',
            record=record_of(journal),
            evidence=[ev(journal.label, f'{journal.number} · {day(journal.ledger_date)}', journal.href),
                      *[ev(f'{line.code} {line.name}', f'debit {money(line.debit, journal.currency)}' if line.debit
                           else f'credit {money(line.credit, journal.currency)}') for line in journal.lines[:6]]],
            comparison={'type': 'journal', 'currency': journal.currency,
                        'lines': [{'code': line.code, 'name': line.name, 'debit': plain(line.debit),
                                   'credit': plain(line.credit), 'flag': 'suspense' if line.suspense else
                                   'bank' if line.bank else None} for line in journal.lines[:8]]}))
    return found


@dataclass
class Books:
    """What the checks read for one period."""
    bills: list[Posting] = field(default_factory=list)           # posted supplier bills (typed and scanned), all dates
    expenses: list[Posting] = field(default_factory=list)        # posted entries with expense lines, in the period
    dated: list[Posting] = field(default_factory=list)           # posted entries for the date check, in the period
    payments: list[Posting] = field(default_factory=list)        # posted supplier payments, period and before
    journals: list[Posting] = field(default_factory=list)        # manual journals, in the period
    balances: list[Balance] = field(default_factory=list)        # contact balances at the period end


def run_all(books: Books, start: date, end: date, period: str, holidays: dict[date, str]) -> list[dict]:
    findings = [*duplicate_payments(books.payments, start, end), *amount_outliers(books.bills, start, end),
                *account_changes(books.bills, start, end), *wrong_side_balances(books.balances, period),
                *manual_bank_journals(books.journals, start, end), *unusual_dates(books.dated, start, end, holidays),
                *round_amounts(books.expenses, start, end)]
    unique = {f['id']: f for f in findings}
    for f in unique.values():
        f['period'] = period
    return sorted(unique.values(), key=lambda f: (SEVERITY_ORDER[f['severity']], list(CHECKS).index(f['check']),
                                                   f['record'].get('date') or '', f['id']))[:config.MAX_FINDINGS]
