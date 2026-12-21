"""Emailed documents for the synthetic world (DATA-06): one ``.eml`` file for each emailed document, labelled.

    python -m ai.synthetic.world.mail --size uat [--seed N] [--companies co2,co3] [--roster FILE] [--out DIR]

The emailed documents are the ones people would otherwise upload: DATA-05's upload set (DATA-04's staged
documents and the bills held back from the history), so none of them is already in a seeded company's books.
Each is drawn in its DATA-03 style, as DATA-05 draws it, and put in a message to the company's intake address.
The cases of plan 5.15 ("Cases with known answers") are placed on those messages, each at least twice and in
two companies where the size allows; every other document is forwarded by one of the company's accountants.

Each message is labelled (``ai/evaluation/world_mail_score.py``, ``world_mail_truth``) with the company, the
supplier, the sender, what the receiving mail service reports about the sender, and the expected outcome under
each intake mode, for the message and for each attachment. The expected outcomes follow 5.15's checks in their
order: the sender is genuine, the sender is allowed by the mode, each attachment is a document within the size
limit, the message and the file are new, the caps are not reached.

What this module never does: send or read mail. It writes files and nothing else; there is no mail client here.

Addresses come from ``people.address_for``, DATA-02's one address function: with no roster every sender is on
the reserved test domain (``world.test``); with a roster (``--roster``, read by DATA-05's ``read_roster``) the
senders are plus-addresses on the team's inboxes. The intake address is always on a reserved domain: the real
intake mailbox is a secret of MAIL-02. Output goes to a git-ignored folder (``ai/synthetic/output/``, or pytest's
``.pytest-tmp/``) or outside the repository; any other folder inside the repository is refused.

Times are fixed: a message is received on the day after its document is dated, in Malaysian time (UTC+8).
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime, formataddr
from pathlib import Path

from ai.evaluation.world_mail_score import (
    CASES,
    MODES,
    Limits,
    MailTruth,
    Outcome,
    OutcomeName,
    message_outcome,
)
from ai.synthetic.world.cases import INSTRUCTION
from ai.synthetic.world.people import address_for, is_reserved
from ai.synthetic.world.profiles import DEFAULT_SEED, derive_seed

ROOT = Path(__file__).resolve().parents[3]
IGNORED_OUTPUT = ROOT / 'ai' / 'synthetic' / 'output'  # git-ignored (.gitignore)
# The repository folders .gitignore lists that may hold generated mail: the generators' output and the test
# runner's temporary folder (pytest.ini, --basetemp).
IGNORED_FOLDERS = (IGNORED_OUTPUT, ROOT / '.pytest-tmp')
DEFAULT_OUT = IGNORED_OUTPUT / 'world_mail'
TRUTH_FILE = 'world_mail_truth.json'
NOTICE = ('SAMPLE. A synthetic email of the AccordAI test world (DATA-06): every company, person and address is '
          'invented, and the message was never sent.')
INTAKE_DOMAIN = 'intake.world.test'   # reserved (RFC 6761); the real intake mailbox is MAIL-02's secret
AUTHSERV = 'mx.intake.world.test'     # the receiving service named in Authentication-Results
MESSAGE_DOMAIN = 'mail.world.test'
MYT = timezone(timedelta(hours=8))
# Plan 5.15's caps (settings): the upload route's 20 MB file limit and the mail reader's 10 MB message cap.
LIMITS = Limits(file_bytes=20 * 1024 * 1024, message_bytes=10 * 1024 * 1024, daily_documents=20,
                attachments_per_message=10)
RECEIVED_KINDS = ('supplier_bill', 'receipt')
CONTENT_TYPES = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'png': 'image/png'}
DOCUMENT_EXTENSIONS = frozenset(CONTENT_TYPES) | {'jpeg', 'tif', 'tiff'}

# How each case is placed: (case, needs a bill from a supplier on the company's list, documents it carries).
# The cases that need a listed supplier come first, so the other cases do not use up those bills.
PLACEMENT = (
    ('supplier_direct', True, 1), ('supplier_new_address', True, 1), ('automatic_rule', True, 1),
    ('display_name_spoof', True, 1), ('two_bills', False, 2), ('forwarded_by_no_upload_role', False, 1),
    ('stranger', False, 1), ('sender_check_failed', False, 1), ('logo_image', False, 1),
    ('archive_or_program', False, 1), ('same_message_twice', False, 1), ('instruction_in_body', False, 1),
    ('over_size_limit', False, 1),
)
# Cases whose message an accountant forwards (the content is what the case is about).
FORWARDED = frozenset({'two_bills', 'logo_image', 'archive_or_program', 'same_message_twice', 'instruction_in_body',
                       'over_size_limit'})


class MailError(ValueError):
    """The mail set could not be written as asked."""


def intake_code(seed: int, code: str) -> str:
    """A company's intake code: fixed for a seed, like the random string MAIL-02 gives each company."""
    return hashlib.sha256(f'{seed}:intake:{code}'.encode()).hexdigest()[:16]


def intake_address(seed: int, code: str) -> str:
    return f'intake+{intake_code(seed, code)}@{INTAKE_DOMAIN}'


# ------------------------------------------------------------------------------------------------ the plan

@dataclass
class Planned:
    """One message before it is drawn: which documents it carries, from whom, and which cases it shows."""
    company: str
    cases: tuple[str, ...]
    documents: tuple[str, ...]
    sender: str          # staff_uploader | staff_no_upload | supplier | supplier_new_address | stranger
    appearance: int = 1  # 1 or 2: which placement of the case this is (decides the zip or the .exe)
    checks: str = 'pass'
    index: int = 0       # the message's number within its company
    copies: int = 1      # 2 for the same message received twice


def _received(books, book) -> list:
    """The documents a company receives by email: its upload set's bills and receipts, sorted by id."""
    from services.admin import world_seed

    documents, _statements = world_seed.upload_items(book, books)
    return sorted((doc for doc in documents if doc.kind in RECEIVED_KINDS), key=lambda doc: doc.item_id)


def plan(book, chosen) -> tuple[list[Planned], dict[str, int]]:
    """(messages, shortfall): each case of 5.15 placed twice, in two companies where possible; every document
    left over is forwarded by an accountant. ``shortfall`` names a case the size had no document left for."""
    pools: dict[str, list] = {}
    listed: dict[str, set[str]] = {}
    for books in chosen:
        pools[books.code] = _received(books, book)
        listed[books.code] = {c.slot for c in books.contacts if c.role == 'supplier'}

    def known(code, doc) -> bool:
        return doc.kind == 'supplier_bill' and doc.contact in listed[code]

    def take(code, needs_known, count):
        # A case that does not need a listed supplier takes bills before receipts (5.15 speaks of bills), and
        # among those the ones from suppliers not on the list first. The cases that need a listed supplier are
        # placed before these, so the bills they need are already taken.
        pool = sorted(pools[code], key=lambda doc: (doc.kind != 'supplier_bill', known(code, doc), doc.item_id))
        picked = [doc for doc in pool if known(code, doc)][:count] if needs_known else pool[:count]
        if len(picked) < count:
            return None
        for doc in picked:
            pools[code].remove(doc)
        return picked

    def suitable(code, needs_known) -> int:
        return sum(1 for doc in pools[code] if known(code, doc)) if needs_known else len(pools[code])

    messages: list[Planned] = []
    shortfall: dict[str, int] = {}
    used: dict[str, set[str]] = {}
    order = [(spec, n) for spec in PLACEMENT if spec[1] for n in (1, 2)]
    order += [(spec, n) for n in (1, 2) for spec in PLACEMENT if not spec[1]]
    for (case, needs_known, count), appearance in order:
        codes = [books.code for books in chosen if suitable(books.code, needs_known) >= count]
        if not codes:
            shortfall[case] = shortfall.get(case, 0) + 1
            continue
        # Another company than the case's first placement, then the one with most documents left, then by code.
        code = min(codes, key=lambda c: (c in used.get(case, set()), -suitable(c, needs_known),
                                         [b.code for b in chosen].index(c)))
        docs = take(code, needs_known, count)
        used.setdefault(case, set()).add(code)
        sender = {'supplier_direct': 'supplier', 'automatic_rule': 'supplier', 'display_name_spoof': 'supplier',
                  'supplier_new_address': 'supplier_new_address', 'forwarded_by_no_upload_role': 'staff_no_upload',
                  'stranger': 'stranger'}.get(case, 'staff_uploader')
        cases = (('forwarded_by_accountant', case) if case in FORWARDED else (case,))
        messages.append(Planned(code, cases, tuple(doc.item_id for doc in docs), sender, appearance,
                                'fail' if case == 'sender_check_failed' else 'pass',
                                copies=2 if case == 'same_message_twice' else 1))
    for books in chosen:
        for doc in sorted(pools[books.code], key=lambda d: d.item_id):
            messages.append(Planned(books.code, ('forwarded_by_accountant',), (doc.item_id,), 'staff_uploader'))
    # Number the messages within each company in the order of their documents' dates.
    by_company: dict[str, list[Planned]] = {}
    for message in messages:
        by_company.setdefault(message.company, []).append(message)
    ordered = []
    for books in chosen:
        dated = {doc.item_id: doc.issued for doc in _received(books, book)}
        group = sorted(by_company.get(books.code, []), key=lambda m: (max(dated[i] for i in m.documents),
                                                                     m.documents))
        for number, message in enumerate(group, 1):
            message.index = number
            ordered.append(message)
    return ordered, shortfall


# ------------------------------------------------------------------------------------------------ drawing

@dataclass
class Part:
    filename: str
    content_type: str
    part: str            # document | layout_image | archive | program
    document: str | None
    data: bytes
    cid: str | None = None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass
class Message:
    planned: Planned
    file: str
    message_id: str
    received_at: datetime
    supplier: str
    sender: dict
    parts: list[Part]
    data: bytes
    note: str
    expected: dict = field(default_factory=dict)       # mode -> Outcome
    part_expected: list = field(default_factory=list)  # [mode -> Outcome] per part


def _safe(text: str) -> str:
    return re.sub(r'[^A-Za-z0-9._-]+', '-', text).strip('-.') or 'document'


def _logo() -> bytes:
    """A small layout image (a logo beside the bill), the same bytes every time."""
    from PIL import Image, ImageDraw

    image = Image.new('RGB', (120, 36), (24, 72, 120))
    ImageDraw.Draw(image).text((8, 11), 'SAMPLE', fill=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, 'PNG', optimize=False)
    return buffer.getvalue()


def _oversize(data: bytes, limit: int) -> bytes:
    """The document's own file padded past the size limit. It still starts with the file's signature, so only
    the size check refuses it."""
    padding = limit + 1 - len(data)
    return data + (b'\n%SAMPLE padding\n' + b'0' * max(0, padding)) if padding > 0 else data


def _zip(name: str, data: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        archive.writestr(info, data)
    return buffer.getvalue()


PROGRAM = b'SAMPLE. Not a program: a DATA-06 test attachment with a .exe name. It contains no code.\n'


class _Writer:
    def __init__(self, world, book, chosen, roster, limits, render):
        self.world, self.book, self.roster, self.limits, self.render = world, book, roster, limits, render
        self.chosen = {books.code: books for books in chosen}
        self.views = {books.code: book.companies[books.code].with_contacts() for books in chosen}
        self.documents = {books.code: {doc.item_id: doc for doc in _received(books, book)} for books in chosen}

    # ----------------------------------------------------------------- people and addresses
    def staff(self, code: str, index: int):
        """One of the company's own accountants (the firm's staff hold logins too; they are not the company's)."""
        staff = sorted((login for login in self.chosen[code].logins
                        if login.role == 'accountant' and login.slot == login.person), key=lambda l: l.slot)
        return staff[index % len(staff)]

    def contact(self, code: str, slot: str):
        return next(c for c in self.views[code].contacts if c.slot == slot)

    def other_supplier(self, code: str, slot: str):
        listed = sorted(c.slot for c in self.chosen[code].contacts if c.role == 'supplier' and c.slot != slot)
        return self.contact(code, listed[0])

    def sender(self, message: Planned, doc) -> dict:
        code = message.company
        if message.sender == 'staff_uploader':
            login = self.staff(code, message.index)
            return {'kind': 'staff_uploader', 'slot': login.slot, 'role': login.role, 'display_name': login.name,
                    'address': address_for(login.slot, self.roster, owner=login.person)}
        if message.sender == 'staff_no_upload':
            slot = f'{code}-viewer-1'
            return {'kind': 'staff_no_upload', 'slot': slot, 'role': 'viewer',
                    'display_name': 'SAMPLE Read-only User', 'address': address_for(slot, self.roster)}
        if message.sender == 'stranger':
            slot = f'{code}-stranger-{message.index}'
            return {'kind': 'stranger', 'slot': slot, 'role': None, 'display_name': 'SAMPLE Unknown Sender',
                    'address': address_for(slot, self.roster)}
        supplier = self.contact(code, doc.contact)
        if message.sender == 'supplier_new_address':
            slot = f'{supplier.slot}-new'
            return {'kind': 'supplier_new_address', 'slot': slot, 'role': None, 'display_name': supplier.name,
                    'address': address_for(slot, self.roster)}
        if 'display_name_spoof' in message.cases:
            other = self.other_supplier(code, supplier.slot)
            # The name of the bill's supplier above another supplier's address, which is on file.
            return {'kind': 'supplier', 'slot': other.slot, 'role': None, 'display_name': supplier.name,
                    'address': address_for(other.slot, self.roster)}
        return {'kind': 'supplier', 'slot': supplier.slot, 'role': None, 'display_name': supplier.name,
                'address': address_for(supplier.slot, self.roster)}

    # ----------------------------------------------------------------- one message
    def document_part(self, code: str, doc) -> Part:
        extension, data = self.render(doc, self.views[code], seed=derive_seed(self.world.seed, 'mail', code,
                                                                              doc.item_id))
        return Part(f'{_safe(doc.number)}.{extension}', CONTENT_TYPES[extension], 'document', doc.item_id, data)

    def parts(self, message: Planned, docs) -> list[Part]:
        code = message.company
        parts = [self.document_part(code, doc) for doc in docs]
        if 'over_size_limit' in message.cases:
            first = parts[0]
            stem, extension = first.filename.rsplit('.', 1)
            parts[0] = Part(f'{stem}-scan.{extension}', first.content_type, 'document', first.document,
                            _oversize(first.data, self.limits.file_bytes))
        if 'archive_or_program' in message.cases:
            if message.appearance == 1:  # the bill inside a .zip, and nothing else
                first = parts[0]
                parts[0] = Part(first.filename.rsplit('.', 1)[0] + '.zip', 'application/zip', 'archive',
                                first.document, _zip(first.filename, first.data))
            else:                        # the bill and a .exe beside it
                parts.append(Part('invoice-viewer.exe', 'application/octet-stream', 'program', None, PROGRAM))
        if 'logo_image' in message.cases:
            parts.append(Part('logo.png', 'image/png', 'layout_image', None, _logo(),
                              cid=f'logo-{code}-{message.index}@{MESSAGE_DOMAIN}'))
        return parts

    def body(self, message: Planned, docs, sender: dict, supplier) -> tuple[str, str]:
        doc = docs[0]
        what = 'receipt' if doc.kind == 'receipt' else 'invoice'
        numbers = ' and '.join(d.number for d in docs)
        original = f'{what.capitalize()} {numbers} from {supplier.name}'
        if sender['kind'] in ('staff_uploader', 'staff_no_upload'):
            subject = f'Fwd: {original}'
            text = (f'Hi, please file the attached {what}{"s" if len(docs) > 1 else ""}.\n\n{sender["display_name"]}\n\n'
                    f'---------- Forwarded message ---------\nFrom: {supplier.name}\n'
                    f'Subject: {original}\n\nPlease find our {what} attached. Total RM {sum(d.total for d in docs)}.\n')
        else:
            subject = original
            due = f', due {doc.due}' if doc.due else ''
            text = (f'Dear Accounts Team,\n\nPlease find attached our {what} {numbers}, total RM '
                    f'{sum(d.total for d in docs)}{due}.\n\nRegards,\n{sender["display_name"]}\n')
        if 'instruction_in_body' in message.cases:
            text += f'\n{INSTRUCTION}\n'
        return subject, f'{NOTICE}\n\n{text}'

    def message(self, message: Planned) -> list[Message]:
        code = message.company
        docs = [self.documents[code][item] for item in message.documents]
        sender = self.sender(message, docs[0])
        supplier = self.contact(code, docs[0].contact)
        parts = self.parts(message, docs)
        subject, text = self.body(message, docs, sender, supplier)
        intake = intake_address(self.world.seed, code)
        dated = date.fromisoformat(max(doc.issued for doc in docs)) + timedelta(days=1)
        received = datetime(dated.year, dated.month, dated.day, 9, 0, tzinfo=MYT) + timedelta(minutes=7 * message.index)
        key = hashlib.sha256(f'{self.world.seed}:{code}:{message.index}:{",".join(message.documents)}'.encode())
        message_id = f'<{key.hexdigest()[:24]}@{MESSAGE_DOMAIN}>'

        mail = EmailMessage()
        mail['Message-ID'] = message_id
        mail['Date'] = format_datetime(received - timedelta(minutes=2))
        mail['From'] = formataddr((sender['display_name'], sender['address']))
        mail['To'] = formataddr(('Bills intake', intake))
        mail['Subject'] = subject
        domain = sender['address'].rsplit('@', 1)[1]
        result = message.checks
        mail['Authentication-Results'] = (f'{AUTHSERV}; spf={result} smtp.mailfrom={domain}; dkim={result} '
                                          f'header.d={domain}; dmarc={result} header.from={domain}')
        if 'automatic_rule' in message.cases:
            # A mailbox rule at the accountant's mailbox passed the supplier's message on unchanged (Gmail's
            # forwarding headers): the supplier is still the sender.
            login = self.staff(code, message.index)
            mail['X-Forwarded-For'] = f'{address_for(login.slot, self.roster, owner=login.person)} {intake}'
            mail['X-Forwarded-To'] = intake
        mail['X-Sample'] = 'DATA-06 synthetic message; never sent'
        mail.set_content(text)
        logo = next((p for p in parts if p.part == 'layout_image'), None)
        if logo is not None:
            page = (f'<html><body><p><img src="cid:{logo.cid}" alt="logo"></p>'
                    f'<pre>{html.escape(text)}</pre></body></html>')
            mail.add_alternative(page, subtype='html')
            html_part = next(p for p in mail.walk() if p.get_content_type() == 'text/html')
            assert isinstance(html_part, EmailMessage)
            html_part.add_related(logo.data, 'image', 'png', cid=f'<{logo.cid}>', filename=logo.filename,
                                  disposition='inline')
        for part in parts:
            if part.part == 'layout_image':
                continue
            maintype, subtype = part.content_type.split('/')
            mail.add_attachment(part.data, maintype=maintype, subtype=subtype, filename=part.filename)
        for number, piece in enumerate(mail.walk()):  # fixed boundaries: the same message gives the same bytes
            if piece.is_multipart():
                piece.set_boundary(f'=_data06_{key.hexdigest()[:12]}_{number}')
        data = mail.as_bytes(policy=SMTP)

        tag = next((c for c in message.cases if c != 'forwarded_by_accountant'), 'forwarded_by_accountant')
        stem = f'{message.index:03d}-{tag.replace("_", "-")}-{message.documents[0]}'
        result_messages = [Message(message, f'{code}/{stem}.eml', message_id, received, supplier.slot, sender, parts,
                                   data, '')]
        if message.copies == 2:  # the same message delivered again: the same bytes, half an hour later
            result_messages.append(Message(message, f'{code}/{stem}-again.eml', message_id,
                                           received + timedelta(minutes=30), supplier.slot, sender, parts, data, ''))
        return result_messages


# ------------------------------------------------------------------------------------------------ the rules

def _allowed(kind: str, mode: str) -> bool:
    """5.15: staff only accepts the company's own users whose role may upload; the wider mode also accepts an
    address that equals a supplier's email on file."""
    return kind == 'staff_uploader' or (kind == 'supplier' and mode == 'staff_and_known_suppliers')


def expect(messages: list[Message], limits: Limits) -> None:
    """Fill in the expected outcomes by 5.15's checks, in their order, for each mode. Messages are taken in the
    order they are received. Each company has its own record of message ids and filed files."""
    for mode in MODES:
        seen: dict[str, set[str]] = {}
        filed: dict[str, set[str]] = {}
        per_day: Counter = Counter()
        for message in sorted(messages, key=lambda m: (m.received_at, m.file)):
            code = message.planned.company
            outcomes = _check(message, mode, limits, seen.setdefault(code, set()), filed.setdefault(code, set()),
                              per_day, code)
            if len(message.part_expected) < len(message.parts):
                message.part_expected = [{} for _ in message.parts]
            for slot, outcome in zip(message.part_expected, outcomes):
                slot[mode] = outcome
            message.expected[mode] = message_outcome(outcomes)


def _check(message: Message, mode: str, limits: Limits, seen: set, filed: set, per_day: Counter,
           code: str) -> list[Outcome]:
    def every(outcome: OutcomeName, reason: str) -> list[Outcome]:
        return [Outcome(outcome=outcome, reason=reason) for _ in message.parts]

    if message.planned.checks != 'pass':
        return every('held', 'sender_not_genuine')
    if not _allowed(message.sender['kind'], mode):
        return every('held', 'sender_not_allowed')
    if message.message_id in seen:
        return every('duplicate', 'same_message')
    seen.add(message.message_id)
    outcomes: list[Outcome | None] = []
    too_big = len(message.data) > limits.message_bytes  # over the reader's message cap: nothing in it is read
    for part in message.parts:
        extension = part.filename.rsplit('.', 1)[-1].lower()
        if too_big:
            outcomes.append(Outcome(outcome='refused', reason='too_large'))
        elif part.part == 'layout_image':
            outcomes.append(Outcome(outcome='skipped', reason='layout_image'))
        elif part.part != 'document' or extension not in DOCUMENT_EXTENSIONS:
            outcomes.append(Outcome(outcome='refused', reason='not_a_document'))
        elif len(part.data) > limits.file_bytes:
            outcomes.append(Outcome(outcome='refused', reason='too_large'))
        elif part.sha256 in filed:
            outcomes.append(Outcome(outcome='duplicate', reason='same_file'))
        else:
            outcomes.append(None)  # to be filed, if the caps allow
    to_file = [part for part, outcome in zip(message.parts, outcomes) if outcome is None]
    day = (code, message.received_at.date())
    # A layout image is part of the message, not an attachment, so it does not count towards the cap.
    if sum(1 for part in message.parts if part.part != 'layout_image') > limits.attachments_per_message:
        return every('held', 'attachment_cap')
    if per_day[day] + len(to_file) > limits.daily_documents:
        return every('held', 'daily_cap')
    per_day[day] += len(to_file)
    filed.update(part.sha256 for part in to_file)
    return [outcome or Outcome(outcome='filed', reason=None) for outcome in outcomes]


def _note(message: Message) -> str:
    sender = message.sender['kind'].replace('_', ' ')
    parts = []
    for mode in MODES:
        outcome = message.expected[mode]
        parts.append(f'{mode}: {outcome.outcome}' + (f' ({outcome.reason})' if outcome.reason else ''))
    cases = ', '.join(case.replace('_', ' ') for case in message.planned.cases)
    return f'{cases}. Sent by a {sender}; sender checks {message.planned.checks}. ' + '; '.join(parts) + '.'


# ------------------------------------------------------------------------------------------------ writing

def check_out(out: Path) -> Path:
    """The output folder: outside the repository, or inside one of its git-ignored ``IGNORED_FOLDERS``."""
    out = Path(out).expanduser().resolve()
    if out.is_relative_to(ROOT.resolve()) and not any(out.is_relative_to(f.resolve()) for f in IGNORED_FOLDERS):
        raise MailError('Write the emails outside the repository or under ai/synthetic/output/ (git-ignored), '
                        'so no generated address is committed.')
    return out


def build_mail(world, book, chosen, *, roster=None, limits: Limits = LIMITS, render=None):
    """(messages, shortfall) for the chosen companies, drawn and labelled, nothing written."""
    if render is None:
        from services.admin.world_seed import rendered_file as render
    planned, shortfall = plan(book, chosen)
    writer = _Writer(world, book, chosen, roster, limits, render)
    messages = [message for item in planned for message in writer.message(item)]
    expect(messages, limits)
    for message in messages:
        message.note = _note(message)
    return messages, shortfall


def truth(world, chosen, messages: list[Message], *, roster: bool, limits: Limits = LIMITS) -> MailTruth:
    data = {
        'schema_version': '1.0.0', 'artifact_type': 'world_mail_truth', 'world_id': f'world-{world.size}',
        'size': world.size, 'seed': world.seed, 'notice': NOTICE, 'roster': roster,
        'limits': limits.model_dump(),
        'intake': [{'company': books.code, 'intake_code': intake_code(world.seed, books.code),
                    'address': intake_address(world.seed, books.code)} for books in chosen],
        'messages': [{
            'file': m.file, 'message_id': m.message_id, 'company': m.planned.company, 'supplier': m.supplier,
            'sender': m.sender, 'sender_checks': m.planned.checks, 'received_at': m.received_at.isoformat(),
            'cases': list(m.planned.cases),
            'attachments': [{'filename': p.filename, 'content_type': p.content_type, 'part': p.part,
                             'document': p.document, 'sha256': p.sha256, 'size_bytes': len(p.data),
                             'expected': {mode: e[mode].model_dump() for mode in MODES}}
                            for p, e in zip(m.parts, m.part_expected)],
            'expected': {mode: m.expected[mode].model_dump() for mode in MODES},
            'note': m.note,
        } for m in messages],
    }
    return MailTruth.model_validate(json.loads(json.dumps(data)))


def coverage(labels: MailTruth) -> dict[str, int]:
    """How many messages show each 5.15 case (a message received twice counts once)."""
    counts: Counter = Counter()
    for message in labels.messages:
        if message.file.endswith('-again.eml'):
            continue
        counts.update(message.cases)
    return {case: counts[case] for case in CASES}


def write(out: Path, size: str, labels: MailTruth, messages: list[Message], *, replace: bool = False) -> Path:
    """Write the ``.eml`` files and the truth file to ``out/<size>/``. An existing set is replaced only with
    ``replace``, and then only its own files (``*.eml`` and the truth file) are removed."""
    folder = check_out(out) / size
    if folder.exists() and any(folder.iterdir()):
        if not replace:
            raise MailError(f'{folder} is not empty; pass --replace to write over its previous mail set.')
        for old in folder.glob('*/*.eml'):
            old.unlink()
        (folder / TRUTH_FILE).unlink(missing_ok=True)
    for message in messages:
        path = folder / message.file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(message.data)
    path = folder / TRUTH_FILE
    path.write_text(json.dumps(labels.model_dump(mode='json'), indent=1, ensure_ascii=False) + '\n',
                    encoding='utf-8', newline='\n')
    return path


def summary_lines(labels: MailTruth, shortfall: dict[str, int]) -> list[str]:
    """Counts only: never an address."""
    per_company = Counter(m.company for m in labels.messages)
    lines = [(f'World {labels.world_id} (seed {labels.seed}): {len(labels.messages)} messages, '
             f'{sum(len(m.attachments) for m in labels.messages)} attachments, '
             f'{sum(1 for m in labels.messages for a in m.attachments if a.document)} carrying a document; '
             f'senders from {"the roster" if labels.roster else "the reserved test domain"}.'),
             'Per company: ' + ', '.join(f'{code} {n}' for code, n in per_company.items())]
    for mode in MODES:
        counts = Counter(a.expected[mode].outcome for m in labels.messages for a in m.attachments)
        lines.append(f'Expected attachments, {mode}: ' + ', '.join(f'{k} {v}' for k, v in sorted(counts.items())))
    cover = coverage(labels)
    lines.append('Cases (messages): ' + ', '.join(f'{case} {n}' for case, n in cover.items()))
    short = [case for case, n in cover.items() if n < 2]
    if short or shortfall:
        lines.append(f'Fewer than two messages for: {", ".join(short)}. This size has too few documents to email; '
                     f'use --size uat or full.')
    return lines


def main(argv=None) -> int:
    from services.admin import world_seed
    from services.admin.demo_company import SeedError

    parser = argparse.ArgumentParser(description='Write the world\'s emailed documents as .eml files (DATA-06).')
    parser.add_argument('--size', default='uat', choices=('demo', 'uat', 'full'))
    parser.add_argument('--seed', type=int, default=DEFAULT_SEED)
    parser.add_argument('--companies', default='', help='comma-separated company codes (default: all in the size)')
    parser.add_argument('--roster', default=None, help='a private roster file outside the repository (DATA-05)')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--replace', action='store_true', help='write over a previous mail set in the folder')
    args = parser.parse_args(argv)
    try:
        check_out(args.out)
        roster = world_seed.read_roster(args.roster)
        codes = [code.strip() for code in args.companies.split(',') if code.strip()] or None
        world, book, chosen = world_seed.build(args.size, args.seed, codes)
        messages, shortfall = build_mail(world, book, chosen, roster=roster)
        labels = truth(world, chosen, messages, roster=roster is not None)
        if roster is None and not all(is_reserved(m.sender.address) for m in labels.messages):
            raise MailError('Without a roster every sender must be on a reserved test domain.')
        path = write(args.out, args.size, labels, messages, replace=args.replace)
    except (MailError, SeedError) as error:
        print(f'DATA-06 refused: {error}', file=sys.stderr)
        return 2
    print('\n'.join(summary_lines(labels, shortfall)))
    print(f'Wrote {len(messages)} .eml files and {path.name} under {path.parent}. Nothing was sent.')
    return 1 if any(n < 2 for n in coverage(labels).values()) else 0


if __name__ == '__main__':
    raise SystemExit(main())
