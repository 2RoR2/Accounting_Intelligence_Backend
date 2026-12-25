"""Fraud Shield (F2): deterministic, explainable checks on documents. No model is used.

Every flag is advisory. Nothing here writes to the database, blocks an action, or sends data to an AI provider.
Bank account numbers are compared in full locally, and only the last four digits leave this module.

The module has two halves:
- `load_documents` reads one company's document facts in a few indexed queries (read-only);
- `detect_*` are pure functions over those facts, unit-tested without a database.

Contract: docs/api/insights-fraud-inbox.md.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, NamedTuple

from services.controls import payee_accounts
from services.controls.payee_accounts import (
    CHANGED,
    NOT_KNOWN,
    SAME,
    OnFile,
    Reading,
    account_key,
)
from validation.matching.vendor_matching import normalize_vendor_name

CODES = ('FS-BANK-CHANGE', 'FS-NEAR-DUP', 'FS-NEW-LARGE', 'FS-ROUND', 'FS-SOD')
SEVERITY_ORDER = {'high': 0, 'medium': 1, 'low': 2}
APPROVED_STATUSES = frozenset({'validated', 'standardised', 'completed'})

NEAR_DUP_DAYS = 14
NEW_SUPPLIER_DAYS = 30
NEW_LARGE_MIN_HISTORY = 10
NEW_LARGE_PERCENTILE = 90
ROUND_UNIT = Decimal(1000)
ROUND_MIN_HISTORY = 3
MAX_DOCUMENTS = 3000
MAX_OCR_ROWS = 1000

# Extracted field keys, in preference order: the frontend keys first, then names other extractors and seeds use.
COUNTERPARTY_KEYS = {'accounts_payable': ('supplier', 'vendor_name', 'supplier_name'),
                     'accounts_receivable': ('customer', 'buyer_name', 'customer_name')}
NUMBER_KEYS = ('invoice', 'bill_number', 'reference', 'receipt_number', 'document_number')
TOTAL_KEYS = ('total', 'total_amount', 'amount_due')
DATE_KEYS = ('date', 'invoice_date', 'document_date')
# The printed payee bank account (the evaluation field dictionary's name). Never `account_number`, which is the
# customer account on a utility bill.
PAYMENT_ACCOUNT_KEYS = ('payment_account_number', 'bank_account_number', 'payee_account_number')
FIELD_KEYS = sorted({*COUNTERPARTY_KEYS['accounts_payable'], *COUNTERPARTY_KEYS['accounts_receivable'],
                     *NUMBER_KEYS, *TOTAL_KEYS, *DATE_KEYS, *PAYMENT_ACCOUNT_KEYS})

ROOT = Path(__file__).resolve().parents[2]
RUN_ID = re.compile(r'^lite-[0-9a-f]{32}$')
ACKNOWLEDGED = 'FRAUD_SHIELD_ACKNOWLEDGED'


@dataclass
class Doc:
    """What the checks need to know about one document. Values come from the current saved record when there is
    one, otherwise from the current extraction (a person's correction first)."""
    id: str
    code: str
    kind: str
    category: str
    status: str
    uploaded_at: datetime
    file_hash: str | None = None
    counterparty: str | None = None
    number: str | None = None
    total: Decimal | None = None
    currency: str = 'MYR'
    doc_date: date | None = None
    record_id: str | None = None
    payment_account: str | None = None
    # 'field', 'person' (entered or checked by one), 'ocr', or 'none' once looked for and not found
    payment_account_source: str | None = None
    payment_account_name: str | None = None  # printed as the account's name, when it is not the supplier's
    self_approved_by: str | None = None
    approved_at: datetime | None = None
    edited_after_approval: list[dict] = field(default_factory=list)
    visible: bool = True

    @property
    def approved(self) -> bool:
        return self.status in APPROVED_STATUSES or self.record_id is not None

    @property
    def party_key(self) -> str:
        return normalize_vendor_name(self.counterparty or '')

    @property
    def when(self) -> date:
        return self.doc_date or self.uploaded_at.date()


@dataclass
class Context:
    """Company-wide facts shared by every document's checks."""
    docs: list[Doc]
    vendor_created: dict[str, datetime] = field(default_factory=dict)  # normalised list name -> when it was added
    today: date | None = None
    account_reader: Callable[[Doc], PrintedAccount | str | None] | None = None
    tenant_id: str = ''
    on_file: dict[str, list[OnFile]] = field(default_factory=dict)  # accounts stored at approval, by party key
    reversed: frozenset[str] = frozenset()  # documents whose posting was reversed

    def __post_init__(self):
        self.by_id = {doc.id: doc for doc in self.docs}
        self.by_party: dict[tuple[str, str], list[Doc]] = {}
        for doc in self.docs:
            if doc.party_key:
                self.by_party.setdefault((doc.category, doc.party_key), []).append(doc)
        self._p90: dict[str, Decimal | None] = {}
        self._looked_up: set[str] = set()

    def peers(self, doc: Doc) -> list[Doc]:
        """Other documents from the same counterparty, any status."""
        return [other for other in self.by_party.get((doc.category, doc.party_key), []) if other.id != doc.id]

    def account(self, doc: Doc) -> str | None:
        """The printed payee account: an extracted field, else (once, lazily) the narrow OCR read."""
        if doc.payment_account is None and doc.payment_account_source is None:
            doc.payment_account_source = 'none'
            found = self._read(doc)
            if found:
                doc.payment_account, doc.payment_account_source = found.digits, 'ocr'
                doc.payment_account_name = found.other_name
        return doc.payment_account

    def _read(self, doc: Doc) -> PrintedAccount | None:
        self._looked_up.add(doc.id)
        found = self.account_reader(doc) if self.account_reader else None
        return PrintedAccount(found) if isinstance(found, str) else found

    def other_name(self, doc: Doc) -> str | None:
        """The name the page gives the account, when it is not the supplier's. A saved field holds only the number, so
        the page is looked at for whose it is, once."""
        digits = digits_only(self.account(doc))
        if digits and doc.id not in self._looked_up:
            found = self._read(doc)
            if found and found.digits == digits:
                doc.payment_account_name = found.other_name
        return doc.payment_account_name

    def p90(self, category: str) -> Decimal | None:
        if category not in self._p90:
            totals = sorted(d.total for d in self.docs if d.category == category and d.approved and d.total is not None)
            self._p90[category] = (percentile(totals, NEW_LARGE_PERCENTILE)
                                   if len(totals) >= NEW_LARGE_MIN_HISTORY else None)
        return self._p90[category]


# ---------------------------------------------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------------------------------------------

def money(amount: Decimal | None, currency: str = 'MYR') -> str:
    return '-' if amount is None else f'{currency} {amount:,.2f}'


def digits_only(value: str | None) -> str:
    return re.sub(r'\D', '', value or '')


def last4(account: str | None) -> str:
    digits = digits_only(account)
    return '…' + digits[-4:] if digits else '-'


def to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, Decimal):
        return value
    text = re.sub(r'[^\d.\-]', '', str(value).replace(',', ''))
    try:
        return Decimal(text) if text not in {'', '.', '-'} else None
    except InvalidOperation:
        return None


def to_date(value: Any) -> date | None:
    if value is None or isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


LOOKALIKES = str.maketrans({'O': '0', 'I': '1', 'L': '1'})


def number_shape(number: str | None) -> str:
    """A document number with punctuation, case, spacing, leading zeros and O/0 I/1 look-alikes ignored.
    `INV-1001`, `inv 1001` and `INV1OO1` share a shape; `INV-1002` does not."""
    text = re.sub(r'[^0-9A-Z]', '', (number or '').upper()).translate(LOOKALIKES)
    return re.sub(r'(?<!\d)0+(?=\d)', '', text)


def percentile(values: list[Decimal], pct: int) -> Decimal | None:
    """Nearest-rank percentile of a sorted list."""
    if not values:
        return None
    rank = max(1, -(-pct * len(values) // 100))
    return values[rank - 1]


def is_round(amount: Decimal | None) -> bool:
    return amount is not None and amount >= ROUND_UNIT and amount % ROUND_UNIT == 0


def flag(code: str, severity: str, title: str, message: str, evidence: list[dict], action: str) -> dict:
    return {'code': code, 'severity': severity, 'title': title, 'message': message, 'evidence': evidence,
            'action': action}


def ev(label: str, value: str, href: str | None = None) -> dict:
    return {'label': label, 'value': value, 'href': href}


def doc_href(doc: Doc) -> str:
    return f'documents/{doc.id}'


def plural(count: int, word: str) -> str:
    return f'{count} {word}{"" if count == 1 else "s"}'


# ---------------------------------------------------------------------------------------------------------------
# The narrow OCR read for the printed payee account, used only when no extracted field holds it
# ---------------------------------------------------------------------------------------------------------------

ACCOUNT_LABEL = re.compile(r'(?<![a-z])(?:a/c|acct?|account|akaun)(?![a-z])\.?\s*(?:no\.?|number|num|#)?\s*[:.]?', re.IGNORECASE)
BANK_WORD = re.compile(r'\bbank\b|maybank|\bcimb\b|\brhb\b|hong\s*leong|ambank|affin|alliance|ocbc|hsbc|\buob\b|'
                       r'standard\s*chartered|\bbsn\b|agrobank|muamalat|beneficiary|payee|pay\s*to|transfer\s*to|'
                       r'payment\s*details', re.IGNORECASE)
NOT_PAYEE = re.compile(r'customer|your\s+account|contract|pelanggan|akaun\s+anda|member|policy|meter', re.IGNORECASE)
COMPANY_FORMS = frozenset({'sdn', 'bhd', 'berhad', 'plt', 'llp', 'ltd', 'limited', 'enterprise', 'trading'})
ONLY_DIGITS = re.compile(r'\d[\d -]*\d')
OWN_NAME = 0.8  # how alike a printed name and our own must be: one letter in five (docs/specs/FIXES-18E2.md)
SHORT_NAME = 5  # a name of fewer letters must be read exactly
NAME_SHOWN = 60
ACCOUNT_HOLDER = re.compile(r'(?:nama\s+akaun|account\s+name|a/c\s+name|name\s+of\s+account)', re.IGNORECASE)
ACCOUNT_DIGITS = re.compile(r'(?<!\d)(\d[\d -]{6,22}\d)(?!\d)')


def _squashed(name: str) -> str:
    return normalize_vendor_name(name).replace(' ', '')  # a scan may lose the spaces of a name


def _printed_names(rows: list[str]) -> list[str]:
    """The name printed from an "Account name" label down, as its first row, its first two rows, and so on."""
    rows = [rows[0][max(match.end() for match in ACCOUNT_HOLDER.finditer(rows[0])):].lstrip(' :.'), *rows[1:]]
    rows = [row for row in rows if not ONLY_DIGITS.fullmatch(row.strip())]
    return [' '.join(rows[:count]).strip() for count in range(1, len(rows) + 1)]


def _is_form(word: str) -> bool:
    """A company form, also with one letter of a short one misread ("8hd") or the space lost ("SdnBhd")."""
    return word in COMPANY_FORMS or word == 'sdnbhd' or any(
        len(word) == len(form) == 3 and sum(one != two for one, two in zip(word, form, strict=True)) == 1
        for form in COMPANY_FORMS)


def _core(name: str) -> str:
    """The name without spaces and company form. Two names that share only "Sdn Bhd" are not alike."""
    words = normalize_vendor_name(name).split()
    while len(words) > 1 and _is_form(words[-1]):
        words.pop()
    return ''.join(words)


def _likeness(name: str, wanted: str | None) -> float:
    one, two = _core(name), _core(wanted or '')
    if len(two) < SHORT_NAME:  # one letter is too much of a short name to guess
        return float(bool(two) and one == two)
    return SequenceMatcher(None, one, two, autojunk=False).ratio()


def _is_suppliers(name: str, supplier: str | None, customer: str | None) -> bool:
    """The supplier's name as printed. A name that fits our own company too ("ABC" for "ABC Trading" and "ABC Sdn Bhd")
    is the supplier's only when it is the supplier's full name and not ours."""
    printed = _squashed(name)
    if printed not in _supplier_names(supplier):
        return False
    return printed not in _supplier_names(customer) or printed == _squashed(supplier or '') != _squashed(customer or '')


def _shown(name: str) -> str:
    """A name from the page as short plain text: one line, no control or direction marks, quotes or angle brackets."""
    text = ''.join(' ' if char in '<>"' or unicodedata.category(char)[0] == 'C' else char for char in name)
    text = ' '.join(text.split())
    return text if len(text) <= NAME_SHOWN else text[:NAME_SHOWN - 1].rstrip() + '…'


def _supplier_names(name: str | None) -> set[str]:
    """The supplier's full name, and the same without the company form at its end, which some bills leave out."""
    words, names = normalize_vendor_name(name or '').split(), set()
    while words:
        names.add(_squashed(' '.join(words)))
        if words[-1] not in COMPANY_FORMS:
            break
        words.pop()
    return names


class PrintedAccount(NamedTuple):
    """``other_name``: the name the page gives the account, when it is not the supplier's. Text from the document."""
    digits: str
    other_name: str | None = None


def find_payment_account(rows: Iterable[str], supplier: str | None = None, customer: str | None = None) -> str | None:
    """The number ``read_payment_account`` finds, whatever name it stands in."""
    found = read_payment_account(rows, supplier, customer)
    return found.digits if found else None


def read_payment_account(rows: Iterable[str], supplier: str | None = None,
                         customer: str | None = None) -> PrintedAccount | None:
    """The payee bank account printed after an "Account / A/C / Acct / Akaun" label, on the same row or the next one,
    with a bank word within two rows: 8 to 17 digits, or None. Rows that name a customer, contract, member, policy or
    meter account are skipped, so a utility bill's own "Account No." is not taken for the payee's.

    A payment block may print the account's name between the bank and the number. The bank may then stand up to two rows
    above that name, and a tilted scan may put the number one row above its label. The name decides what the number is:
    the supplier's own account; our own company's (``customer``), which is not the payee's however near a bank is named;
    or an account in another name, which is taken and marked. Without a supplier's name the block is not used."""
    texts = [str(row or '') for row in list(rows)[:MAX_OCR_ROWS]]
    for index, text in enumerate(texts):
        label = ACCOUNT_LABEL.search(text)
        if not label or NOT_PAYEE.search(text):
            continue
        holder = next((row for row in range(index - 1, max(-1, index - 4), -1) if ACCOUNT_HOLDER.search(texts[row])), None)
        in_block, other = False, None
        if holder is not None:
            names, block = _printed_names(texts[holder:index]), ' '.join(texts[max(0, holder - 2):index])
            if not _is_suppliers(names[-1], supplier, customer):
                if any(_likeness(name, customer) >= max(OWN_NAME, _likeness(name, supplier)) for name in names):
                    continue
                other = _shown(names[-1]) or None
            in_block = bool(supplier and names[-1] and BANK_WORD.search(block)) and not NOT_PAYEE.search(block)
        if not in_block and not BANK_WORD.search(' '.join(texts[max(0, index - 2):index + 3])):
            continue
        # The row after an "Account name" label is a name or the number's own label, which is looked at in its turn.
        following = texts[index + 1] if index + 1 < len(texts) and not ACCOUNT_HOLDER.search(text) else ''
        before = texts[index - 1] if in_block and ONLY_DIGITS.fullmatch(texts[index - 1].strip()) else ''
        for candidate in (text[label.end():], '' if NOT_PAYEE.search(following) else following, before):
            match = ACCOUNT_DIGITS.search(candidate)
            digits = digits_only(match.group(1)) if match else ''
            if 8 <= len(digits) <= 17:
                return PrintedAccount(digits, other)
    return None


def ocr_rows(service_run_id: str | None, root: Path = ROOT) -> list[str]:
    """Row texts from a lite extraction's private OCR file on this server, or [] when it is not here."""
    if not service_run_id or not RUN_ID.match(service_run_id):
        return []
    base = (root / 'runs').resolve()
    path = (base / service_run_id / 'ocr.private.json').resolve()
    if not path.is_relative_to(base) or not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    rows = payload.get('rows') if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    return [str(row.get('text') or '') for row in rows[:MAX_OCR_ROWS] if isinstance(row, dict)]


# ---------------------------------------------------------------------------------------------------------------
# Detectors (pure)
# ---------------------------------------------------------------------------------------------------------------

NO_SUPPLIER, NOT_READ, NONE_ON_FILE = 'no_supplier_name', 'no_account_read', 'no_account_on_file'
NOT_STORED, ONLY_REVERSED = 'account_not_stored', 'account_only_on_a_reversed_bill'
OTHER_NAME, STORED_IN_OTHER_NAME = 'account_in_another_name', 'account_stored_in_another_name'


@dataclass(frozen=True)
class Comparison:
    """A bill's printed bank account against the supplier's approved bills. ``why`` says what was missing when the
    answer is not known; ``history`` holds the supplier's other accounts, when the answer is changed."""
    answer: str  # same, changed or not_known
    why: str | None = None
    history: tuple[OnFile, ...] = ()


def reading(doc: Doc, ctx: Context) -> Reading:
    """The account printed on the document, as an approval stores it."""
    digits = digits_only(ctx.account(doc))
    return Reading(doc.party_key, digits or None, (doc.payment_account_source or 'none') if digits else 'none',
                   other_name=bool(ctx.other_name(doc)))


def accounts_on_file(doc: Doc, ctx: Context) -> list[OnFile]:
    """The accounts of the supplier's other approved bills: those stored at approval, and those that can be read from
    the bill itself today. Only a stored one can answer "same"; the others keep a change held for bills approved before
    accounts were stored."""
    found = [replace(item, when=ctx.by_id[item.document_id].when) if item.document_id in ctx.by_id else item
             for item in ctx.on_file.get(doc.party_key, []) if item.document_id != doc.id]
    stored = {(item.document_id, item.key) for item in found}
    for peer in ctx.peers(doc):
        digits = digits_only(ctx.account(peer)) if peer.approved else ''
        if digits:
            key = account_key(ctx.tenant_id, doc.party_key, digits)
            if not stored & {(peer.id, key), (peer.id, account_key(ctx.tenant_id, doc.party_key, digits, other_name=True))}:
                found.append(OnFile(peer.id, key, digits[-4:], peer.when, stored=False, reversed=peer.id in ctx.reversed))
    return found


def compare_account(doc: Doc, ctx: Context) -> Comparison:
    """An account in another name is never "same", whatever is on file."""
    found = _compare_number(doc, ctx)
    return Comparison(NOT_KNOWN, OTHER_NAME) if found.answer == SAME and ctx.other_name(doc) else found


def _compare_number(doc: Doc, ctx: Context) -> Comparison:
    if not doc.party_key:
        return Comparison(NOT_KNOWN, NO_SUPPLIER)
    printed = digits_only(ctx.account(doc))
    if not printed:
        return Comparison(NOT_KNOWN, NOT_READ)
    key, history = account_key(ctx.tenant_id, doc.party_key, printed), accounts_on_file(doc, ctx)
    in_other_name = account_key(ctx.tenant_id, doc.party_key, printed, other_name=True)
    this = [item for item in history if item.key in (key, in_other_name)]
    good = [item for item in this if not item.reversed]
    if good:
        if any(item.stored and item.key == key for item in good):
            return Comparison(SAME)
        return Comparison(NOT_KNOWN, STORED_IN_OTHER_NAME if any(item.stored for item in good) else NOT_STORED)
    # On no bill that stands. Another account on one that does makes this a change, even when a reversed bill had it:
    # that is the next bill after a caught fraud.
    others = [item for item in history if item not in this]
    standing = [item for item in others if not item.reversed]
    if standing or (others and not this):
        return Comparison(CHANGED, history=tuple(standing or others))
    return Comparison(NOT_KNOWN, ONLY_REVERSED if this else NONE_ON_FILE)


def account_notice(doc: Doc, ctx: Context) -> dict | None:
    """The plain line for a person on a supplier bill that waits, when its account could not be compared. It advises:
    no approval is refused for it."""
    if doc.category != 'accounts_payable' or doc.kind not in ('invoice', 'bill') or doc.approved:
        return None
    found = compare_account(doc, ctx)
    if found.answer != NOT_KNOWN:
        return None
    asks = f'This bill asks for payment to an account ending {digits_only(ctx.account(doc))[-4:]}'
    name = ctx.other_name(doc)
    asks += f' in the name "{name}", which does not match this supplier\'s name.' if name else '.'
    text = {
        NO_SUPPLIER: "The supplier's name was not read on this bill, so its bank account could not be compared with "
                     'earlier bills. Check both before you approve.',
        NOT_READ: "No bank account was read on this bill, so it could not be compared with this supplier's earlier "
                  'bills. Look for it on the page before you approve.',
        NONE_ON_FILE: f"{asks} No bank account is on record from this supplier's approved bills, so there is nothing to "
                      'compare it with. Check it before you approve.',
        NOT_STORED: f'{asks} It is also printed on an earlier approved bill of this supplier, but it was not put on '
                    'record when that bill was approved. Compare the two bills before you approve.',
        ONLY_REVERSED: f"{asks} This supplier's only earlier bills with that account were reversed. Find out why, and "
                       'check the account before you approve.',
        OTHER_NAME: f'{asks} The number is on record for this supplier, but the name is not theirs as printed. Check it '
                    'before you approve.',
        STORED_IN_OTHER_NAME: f"{asks} It is on record only from a bill that gave the account in another name, so it "
                              'does not count as checked. Check it before you approve.',
    }[found.why or NOT_READ]
    return {'title': 'Bank account not compared', 'text': text}


def detect_bank_change(doc: Doc, ctx: Context) -> list[dict]:
    if doc.category != 'accounts_payable':
        return []
    compared = _compare_number(doc, ctx)  # the name never makes or unmakes a change
    if compared.answer != CHANGED:
        return []
    name = ctx.other_name(doc)
    printed = ctx.account(doc)
    usual, count = Counter(item.key for item in compared.history).most_common(1)[0]
    latest = max((item for item in compared.history if item.key == usual), key=lambda item: item.when)
    supplier = doc.counterparty or 'this supplier'
    source = 'Document text next to the account label' if doc.payment_account_source == 'ocr' else 'Extracted field'
    return [flag('FS-BANK-CHANGE', 'high', 'Bank account changed',
                 f"The bank account printed on this document ({last4(printed)}) differs from the one on {supplier}'s "
                 f"last {plural(count, 'approved document')} ({last4(latest.last4)}).",
                 [ev('Printed on this document', last4(printed)),
                  ev('On approved documents', f'{last4(latest.last4)} ({plural(count, "document")}, '
                                             f'latest {latest.when.isoformat()})', f'documents/{latest.document_id}'),
                  ev('Read from', source), *([ev('Account name on this document', name)] if name else [])],
                 'Call the supplier on a phone number you already have (not one printed on this document) and '
                 'confirm the new account before paying.')]


def detect_near_duplicate(doc: Doc, ctx: Context) -> list[dict]:
    shape = number_shape(doc.number)
    best: tuple[int, Doc, str] | None = None
    for peer in ctx.peers(doc):
        if peer.kind != doc.kind:
            continue
        same_total = doc.total is not None and peer.total == doc.total
        peer_shape = number_shape(peer.number)
        gap = abs((peer.when - doc.when).days)
        if doc.file_hash and peer.file_hash == doc.file_hash:
            rank, reason = 0, 'the same file'
        elif shape and peer_shape == shape and (doc.number or '') != (peer.number or ''):
            rank = 1 if same_total else 2
            reason = f'number {peer.number}, the same as {doc.number} apart from punctuation or look-alike characters'
        elif same_total and gap <= NEAR_DUP_DAYS and shape != peer_shape:
            rank = 3
            reason = (f'the same total ({money(doc.total, doc.currency)}) {plural(gap, "day")} apart with a different '
                      f'number ({peer.number or "none printed"})')
        else:
            continue
        if best is None or rank < best[0]:
            best = (rank, peer, reason)
    if best is None:
        return []
    rank, peer, reason = best
    supplier = doc.counterparty or 'the same supplier'
    return [flag('FS-NEAR-DUP', 'high' if rank <= 1 else 'medium', 'Possible duplicate',
                 f'{peer.code} from {supplier} has {reason}.',
                 [ev('This document', f'{doc.number or "no number"} · {money(doc.total, doc.currency)} · '
                                      f'{doc.when.isoformat()}'),
                  ev(peer.code, f'{peer.number or "no number"} · {money(peer.total, peer.currency)} · '
                                f'{peer.when.isoformat()}', doc_href(peer)),
                  ev('Status of the other document', peer.status.replace('_', ' '))],
                 f'Open {peer.code} and compare the two. If both are real, approve with a reason; if not, set this '
                 'one aside.')]


def detect_new_large(doc: Doc, ctx: Context) -> list[dict]:
    if doc.total is None or not doc.party_key:
        return []
    threshold = ctx.p90(doc.category)
    if threshold is None or doc.total < threshold:
        return []
    listed = ctx.vendor_created.get(doc.party_key)
    if listed is not None and listed < doc.uploaded_at:
        return []  # On the supplier list before this document arrived: not a first-time supplier.
    if any((peer.when, peer.uploaded_at) < (doc.when, doc.uploaded_at) for peer in ctx.peers(doc)):
        return []
    today = ctx.today or date.today()
    if (today - doc.uploaded_at.date()).days > NEW_SUPPLIER_DAYS:
        return []
    party = doc.counterparty or 'This supplier'
    return [flag('FS-NEW-LARGE', 'medium', 'New supplier, large amount',
                 f'{party} has no earlier documents and was not on your list, and this total '
                 f'({money(doc.total, doc.currency)}) is in the top 10% of your approved totals '
                 f'(90th percentile {money(threshold, doc.currency)}).',
                 [ev('This total', money(doc.total, doc.currency)),
                  ev('90th percentile of approved totals', money(threshold, doc.currency)),
                  ev('Earlier documents from this party', '0')],
                 'Check that the supplier is real (registration number, address, who ordered it) before approving.')]


def detect_round(doc: Doc, ctx: Context) -> list[dict]:
    if not is_round(doc.total):
        return []
    history = [peer for peer in ctx.peers(doc) if peer.approved and peer.total is not None]
    if len(history) < ROUND_MIN_HISTORY or any(is_round(peer.total) for peer in history):
        return []
    party = doc.counterparty or 'this supplier'
    return [flag('FS-ROUND', 'low', 'Round amount',
                 f'The total {money(doc.total, doc.currency)} is a round amount, and none of the '
                 f'{plural(len(history), "approved document")} from {party} were.',
                 [ev('This total', money(doc.total, doc.currency)),
                  ev('Approved documents from this party', str(len(history))),
                  ev('Of those, with a round total', '0')],
                 'Ask for the itemised invoice or quotation behind this amount.')]


def detect_sod(doc: Doc, _ctx: Context) -> list[dict]:
    found = []
    if doc.self_approved_by:
        found.append(flag('FS-SOD', 'high', 'Same person submitted and approved',
                          f'{doc.self_approved_by} both submitted and approved this document.',
                          [ev('Submitted and approved by', doc.self_approved_by)],
                          'Ask a second local admin to review it again.'))
    if doc.edited_after_approval and doc.approved_at:
        edits = doc.edited_after_approval
        found.append(flag('FS-SOD', 'high', 'Changed after approval',
                          f'{plural(len(edits), "value")} changed after the approval on '
                          f'{doc.approved_at.date().isoformat()}.',
                          [ev('Approved on', doc.approved_at.date().isoformat()),
                           *[ev(f'Changed: {edit["field"]}', f'{edit["at"]} by {edit["by"]}') for edit in edits[:5]]],
                          f'Open the change history and confirm the {edits[0]["field"]} change with the person who '
                          'made it.'))
    return found


DETECTORS = (detect_bank_change, detect_near_duplicate, detect_new_large, detect_round, detect_sod)


def check(doc: Doc, ctx: Context) -> list[dict]:
    flags = [found for detector in DETECTORS for found in detector(doc, ctx)]
    return sorted(flags, key=lambda f: (SEVERITY_ORDER[f['severity']], f['code']))


# ---------------------------------------------------------------------------------------------------------------
# Loading (read-only SQL)
# ---------------------------------------------------------------------------------------------------------------

def load_documents(db, user, *, root: Path = ROOT) -> Context:
    """The user's company's documents that are not set aside (newest first, capped), each marked visible or not.
    Every document takes part in comparisons; only visible ones are reported to an accountant."""
    tenant = user['tenant_id']
    visible_sql, visible_params = 'TRUE', []
    if user['role'] == 'accountant':
        visible_sql, visible_params = '(d.owner_id=%s OR d.assigned_to=%s)', [user['id'], user['id']]
    rows = db.execute(f"""SELECT d.id, d.document_code, d.kind, d.category, d.status, d.uploaded_at,
            d.file_hash_sha256, ({visible_sql}) AS visible,
            r.id AS record_id, r.supplier_name, r.buyer_name,
            COALESCE(r.invoice_number, r.reference_number) AS record_number, r.invoice_date, r.total_amount,
            r.currency, x.run_id
        FROM documents d
        LEFT JOIN LATERAL (SELECT s.* FROM standardised_records s WHERE s.document_id=d.id AND s.tenant_id=d.tenant_id
            AND s.is_current ORDER BY s.revision_number DESC LIMIT 1) r ON TRUE
        LEFT JOIN LATERAL (SELECT COALESCE(e.service_run_id, e.raw_json->'provenance'->>'service_run_id') AS run_id
            FROM raw_extractions e WHERE e.document_id=d.id AND e.is_current LIMIT 1) x ON TRUE
        WHERE d.tenant_id=%s AND d.excluded_at IS NULL
        ORDER BY d.uploaded_at DESC, d.id LIMIT %s""", [*visible_params, tenant, MAX_DOCUMENTS]).fetchall()
    ids = [row['id'] for row in rows]
    fields: dict[str, dict[str, str]] = {}
    checked: set[tuple[str, str]] = set()  # (document, field) that a person entered or checked
    for item in db.execute("""SELECT p.document_id, p.field_key, COALESCE(p.current_value, p.normalized_value) AS value,
                p.corrected_by IS NOT NULL AS checked
            FROM field_predictions p JOIN raw_extractions e ON e.id=p.extraction_id AND e.is_current
            WHERE p.document_id=ANY(%s) AND p.field_key=ANY(%s)""", (ids, FIELD_KEYS)).fetchall():
        if item['value'] not in (None, ''):
            fields.setdefault(str(item['document_id']), {})[item['field_key']] = item['value']
            if item['checked']:
                checked.add((str(item['document_id']), item['field_key']))
    docs, run_ids = [], {}
    for row in rows:
        values = fields.get(str(row['id']), {})
        category = row['category']

        def first(keys, values=values):
            return next((values[key] for key in keys if values.get(key)), None)
        account_field = next((key for key in PAYMENT_ACCOUNT_KEYS if values.get(key)), None)
        account = digits_only(values[account_field]) or None if account_field else None
        by_person = (str(row['id']), account_field) in checked
        record_party = row['supplier_name'] if category == 'accounts_payable' else row['buyer_name']
        doc = Doc(id=str(row['id']), code=row['document_code'], kind=row['kind'], category=category,
                  status=row['status'], uploaded_at=row['uploaded_at'], file_hash=row['file_hash_sha256'],
                  counterparty=record_party or first(COUNTERPARTY_KEYS[category]),
                  number=row['record_number'] or first(NUMBER_KEYS),
                  total=row['total_amount'] if row['total_amount'] is not None else to_decimal(first(TOTAL_KEYS)),
                  currency=(row['currency'] or 'MYR').strip(),
                  doc_date=row['invoice_date'] or to_date(first(DATE_KEYS)),
                  record_id=str(row['record_id']) if row['record_id'] else None,
                  payment_account=account, payment_account_source=('person' if by_person else 'field') if account else None,
                  visible=bool(row['visible']))
        run_ids[doc.id] = row['run_id']
        docs.append(doc)
    _load_reviews(db, tenant, {doc.id: doc for doc in docs})
    vendors: dict[str, datetime] = {}
    for vendor in db.execute('SELECT vendor_name, created_at FROM vendors WHERE tenant_id=%s', (tenant,)).fetchall():
        key = normalize_vendor_name(vendor['vendor_name'])
        if key and (key not in vendors or vendor['created_at'] < vendors[key]):
            vendors[key] = vendor['created_at']
    company = db.execute('SELECT name FROM tenants WHERE id=%s', (tenant,)).fetchone()
    reversed_bills = payee_accounts.reversed_bills(db, tenant)
    today = db.execute("""SELECT (now() AT TIME ZONE COALESCE((SELECT timezone FROM workspace_settings
        WHERE tenant_id=%s LIMIT 1), 'Asia/Kuala_Lumpur'))::date AS today""", (tenant,)).fetchone()['today']
    return Context(docs=docs, vendor_created=vendors, today=today, tenant_id=str(tenant),
                   on_file=payee_accounts.load(db, tenant, reversed_bills), reversed=reversed_bills,
                   account_reader=lambda doc: read_payment_account(ocr_rows(run_ids.get(doc.id), root), doc.counterparty,
                                                                   company['name'] if company else None))


def _load_reviews(db, tenant, by_id: dict[str, Doc]) -> None:
    for row in db.execute("""SELECT r.document_id, r.reviewed_at, r.reviewed_by, s.submitted_by, u.name AS reviewer
            FROM review_decisions r JOIN review_submissions s ON s.id=r.submission_id AND s.tenant_id=r.tenant_id
            LEFT JOIN users u ON u.id=r.reviewed_by
            WHERE r.tenant_id=%s AND r.decision='approved' ORDER BY r.reviewed_at""", (tenant,)).fetchall():
        doc = by_id.get(str(row['document_id']))
        if doc is None:
            continue
        doc.approved_at = row['reviewed_at']  # Ordered, so the latest approval wins.
        if row['submitted_by'] == row['reviewed_by']:
            doc.self_approved_by = row['reviewer'] or 'One user'
    approved = [doc.id for doc in by_id.values() if doc.approved_at]
    if not approved:
        return
    for row in db.execute("""SELECT p.document_id, p.field_label, c.corrected_at, u.name AS editor
            FROM field_corrections c JOIN field_predictions p ON p.id=c.field_prediction_id
            JOIN raw_extractions e ON e.id=p.extraction_id AND e.is_current
            JOIN documents d ON d.id=p.document_id AND d.tenant_id=%s
            LEFT JOIN users u ON u.id=c.corrected_by
            WHERE p.document_id=ANY(%s::uuid[]) ORDER BY c.corrected_at""", (tenant, approved)).fetchall():
        doc = by_id[str(row['document_id'])]
        if doc.approved_at and row['corrected_at'] > doc.approved_at:
            doc.edited_after_approval.append({'field': row['field_label'],
                                              'at': row['corrected_at'].date().isoformat(),
                                              'by': row['editor'] or 'a user'})


# ---------------------------------------------------------------------------------------------------------------
# Results for the routes
# ---------------------------------------------------------------------------------------------------------------

def acknowledgements(db, tenant, document_id: str) -> list[dict]:
    result = []
    for row in db.execute("""SELECT user_name, role, details, created_at FROM audit_logs
            WHERE tenant_id=%s AND action=%s AND resource=%s ORDER BY created_at""",
                          (tenant, ACKNOWLEDGED, document_id)).fetchall():
        try:
            details = json.loads(row['details'] or '{}')
        except ValueError:
            details = {}
        result.append({'codes': [str(code) for code in details.get('codes') or []],
                       'reason': str(details.get('reason') or ''),
                       'by': f"{row['user_name']} ({row['role'].replace('_', ' ')})",
                       'at': row['created_at'].isoformat()})
    return result


def document_flags(db, user, document_id: str, ctx: Context | None = None) -> dict | None:
    """One visible document's flags, or None when the user cannot see it."""
    ctx = ctx or load_documents(db, user)
    doc = next((d for d in ctx.docs if d.id == document_id and d.visible), None)
    if doc is None:
        return None
    acks = acknowledgements(db, user['tenant_id'], document_id)
    notice = account_notice(doc, ctx)
    return {'documentId': doc.id, 'documentCode': doc.code, 'checkedAt': datetime.now().astimezone().isoformat(),
            'flags': check(doc, ctx),
            # Lines a person should read that are no warning: nothing to acknowledge, and no lane reads them.
            'notes': [{'code': 'PAYEE-NOT-KNOWN', **notice}] if notice else [],
            'acknowledgedCodes': sorted({code for ack in acks for code in ack['codes']}),
            'acknowledgements': acks}


def visible_flags(ctx: Context) -> list[tuple[Doc, dict]]:
    return [(doc, found) for doc in ctx.docs if doc.visible for found in check(doc, ctx)]


def summary(db, user, ctx: Context | None = None) -> dict:
    ctx = ctx or load_documents(db, user)
    found = visible_flags(ctx)
    by_code = {code: 0 for code in CODES}
    by_severity = {'high': 0, 'medium': 0, 'low': 0}
    for _doc, item in found:
        by_code[item['code']] += 1
        by_severity[item['severity']] += 1
    ordered = sorted(found, key=lambda pair: (SEVERITY_ORDER[pair[1]['severity']], -pair[0].uploaded_at.timestamp()))
    return {'checkedDocuments': sum(1 for doc in ctx.docs if doc.visible),
            'flaggedDocuments': len({doc.id for doc, _ in found}), 'flags': len(found),
            'byCode': by_code, 'bySeverity': by_severity,
            'top': [{'documentId': doc.id, 'documentCode': doc.code, 'code': item['code'],
                     'severity': item['severity'], 'title': item['title'], 'href': doc_href(doc)}
                    for doc, item in ordered[:10]]}
