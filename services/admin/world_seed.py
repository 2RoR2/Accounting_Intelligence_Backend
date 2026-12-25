"""DATA-05: load the synthetic world (DATA-01 to DATA-04) into a database through the real application.

    manage.py seed-world --size demo                          # dry run: the plan; no database, no files
    manage.py seed-world --size demo --apply                  # load every company of the size (local database)
    manage.py seed-world --size uat --company co3 --reset --apply   # return one company to its start

Each company is loaded the way ``company_seed`` loads a pack: people are inserted directly (no invitation, no
email), everything else goes through the API (``TestClient`` on ``main.app``) signed in as the company's own
logins. History documents are stored as already-read records (no extraction job, no model call); every
DATA-02 entry is posted through ``POST /api/ledger/journals``; DATA-04's statements go through the bank
import. Afterwards the trial balance must equal ``CompanyBooks.balances()``.

A database that is not on this machine is refused unless ``--allow-remote`` and ``--database <its name>`` are
both given; applying the seed to a hosted database is Jonathan's call each time. See ``docs/WORLD_DATA.md``.
"""
from __future__ import annotations

import io
import json
import logging
import os
import socket
import time
import urllib.request
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from services.admin.demo_company import SeedError

ROOT = Path(__file__).resolve().parents[2]
SIZES = ('demo', 'uat', 'full')
ROSTER_VARIABLE = 'WORLD_ROSTER_FILE'
EXAMPLE_ROSTER = ROOT / 'docs' / 'demo' / 'world_roster.example.json'
OUT_ROOT = ROOT / 'ai' / 'synthetic' / 'output' / 'world'
RECEIVED = {'supplier_bill': 'invoice', 'receipt': 'receipt'}   # world document kind -> the Inbox's kind
HELD_BACK = 3   # unpaid bills of the last month per company, kept out of the ledger for people to upload
HISTORY_NOTE = 'SAMPLE world history: the accountant checked this against the source and accepted it at the time.'
NOTICE = 'SAMPLE: synthetic data for testing AccordAI. Not a real company, person, bank account or document.'
ZERO = Decimal(0)


# --------------------------------------------------------------------------- roster and addresses
def read_roster(path) -> list[str] | None:
    """The team inboxes from a private roster file, or None (the reserved test domain).

    The file is ``{"inboxes": ["name@domain", ...]}``. A path inside the repository is refused unless it is the
    example, which holds reserved-domain addresses only."""
    from ai.synthetic.world.people import address_for

    if path is None or not str(path).strip():
        return None
    path = Path(path).expanduser().resolve()
    if path.is_relative_to(ROOT.resolve()) and path != EXAMPLE_ROSTER.resolve():
        raise SeedError('The roster is inside the repository. Keep the real roster outside it and pass its path '
                        f'with --roster or {ROSTER_VARIABLE}.')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise SeedError(f'No roster file at {path}.') from None
    except (OSError, ValueError):
        raise SeedError('The roster file could not be read as JSON.') from None
    inboxes = data.get('inboxes') if isinstance(data, dict) else None
    if not isinstance(inboxes, list) or not inboxes or not all(isinstance(entry, str) for entry in inboxes):
        raise SeedError('The roster needs a non-empty "inboxes" list of addresses.')
    try:
        address_for('roster-check', inboxes)   # checks every entry; its errors never echo an address
    except (TypeError, ValueError) as error:
        raise SeedError(str(error)) from None
    return inboxes


def login_address(login, roster) -> str:
    from ai.synthetic.world.people import address_for
    return address_for(login.slot, roster, owner=login.person)


def contact_address(contact, roster) -> str:
    from ai.synthetic.world.people import address_for
    return address_for(contact.slot, roster)


def uploader_slot(code: str) -> str:
    return f'{code}-uploader-1'


# --------------------------------------------------------------------------- where it may run
def database_name(environ) -> str:
    try:
        parts = urlsplit((environ.get('DATABASE_URL') or '').strip())
    except ValueError:
        return ''
    return unquote(parts.path.lstrip('/'))


def require_target(allow_remote: bool, database: str | None, environ=None) -> str:
    """'local' or 'remote', or a SeedError saying why this database may not be used.

    Local: APP_ENV=development, every address libpq would use is loopback, S3_BUCKET empty. Anything else needs
    --allow-remote AND --database equal to the database name in DATABASE_URL, with no address override."""
    from services.admin.company_seed import is_local
    from services.admin.demo_company import refusal_reason

    environ = os.environ if environ is None else environ
    if is_local(environ):
        reason = refusal_reason(environ)
        if reason:
            raise SeedError(reason)
        return 'local'
    named = (database or '').strip()
    if not allow_remote or not named:
        raise SeedError('This database is not on this machine. Loading the world into it needs Jonathan\'s '
                        'approval, then both --allow-remote and --database <its name>. Nothing was done.')
    url = (environ.get('DATABASE_URL') or '').strip()
    try:
        query = parse_qs(urlsplit(url).query)
    except ValueError:
        raise SeedError('DATABASE_URL is not a valid URL.') from None
    if {'host', 'hostaddr', 'dbname', 'service'} & set(query) or environ.get('PGHOST') \
            or environ.get('PGHOSTADDR') or environ.get('PGSERVICE') or environ.get('PGDATABASE'):
        raise SeedError('The database address is overridden (query string or PGHOST/PGHOSTADDR/PGSERVICE/'
                        'PGDATABASE); use a plain URL. Nothing was done.')
    if database_name(environ) != named:
        raise SeedError('--database does not name the database in DATABASE_URL. Nothing was done.')
    return 'remote'


# --------------------------------------------------------------------------- no model call, no email
@dataclass
class Outbound:
    """Network use during the load: urllib requests (every model provider and the mail sender's HTTP providers
    go through urllib) and Python socket connections to anything but this machine. psycopg (libpq) and the
    in-process TestClient open none. Requests are always refused (no model call, no email); connections are
    refused when ``block`` is set (a local database), and allowed but counted otherwise (a remote load's
    object storage)."""
    block: bool
    requests: int = 0
    connections: int = 0

    @property
    def total(self) -> int:
        return self.requests + self.connections

    def problem(self) -> str | None:
        if self.requests:
            return f'The load made {self.requests} model or mail request(s); it must make none.'
        if self.block and self.connections:
            return f'The load opened {self.connections} connection(s) off this machine; a local load opens none.'
        return None


def _loopback(address) -> bool:
    host = address[0] if isinstance(address, tuple) and address else address
    if not isinstance(host, str):
        return False
    return host in {'localhost', '::1'} or host.startswith('127.')


@contextmanager
def outbound_guard(block: bool):
    counter = Outbound(block)
    original_open = urllib.request.OpenerDirector.open
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def counted_open(self, *args, **kwargs):
        counter.requests += 1
        raise OSError('seed-world makes no network request (no model call, no email)')

    def counted(original):
        def connect(self, address):
            if not _loopback(address):   # Windows builds socketpair() from a loopback connection
                counter.connections += 1
                if counter.block:
                    raise OSError('seed-world opens no network connection (no model call, no email)')
            return original(self, address)
        return connect

    patches = ((urllib.request.OpenerDirector, 'open', counted_open, original_open),
               (socket.socket, 'connect', counted(original_connect), original_connect),
               (socket.socket, 'connect_ex', counted(original_connect_ex), original_connect_ex))
    for owner, name, patched, _original in patches:
        setattr(owner, name, patched)
    try:
        yield counter
    finally:
        for owner, name, _patched, original in patches:
            setattr(owner, name, original)


# --------------------------------------------------------------------------- the world and the plan
def build(size: str, seed: int | None = None, codes=None):
    """(world, case book, chosen company books). ``codes`` limits the companies (they must be in the size)."""
    from ai.synthetic.world.books import DEFAULT_SEED, build_world
    from ai.synthetic.world.cases import build_cases

    if size not in SIZES:
        raise SeedError(f'Unknown size {size!r}; choose one of {", ".join(SIZES)}.')
    world = build_world(size, DEFAULT_SEED if seed is None else seed)
    have = [books.code for books in world.companies]
    missing = [code for code in (codes or ()) if code not in have]
    if missing:
        raise SeedError(f'{", ".join(missing)} is not in the {size} world; it has {", ".join(have)}.')
    chosen = [books for books in world.companies if not codes or books.code in codes]
    return world, build_cases(world), chosen


def received_entries(books, book=None):
    """[(entry, document)] for the bills and receipts the company received: they enter as Inbox records. With the
    case book, the bills held back for the upload set are left out."""
    documents = {doc.item_id: doc for doc in books.documents}
    skip = {doc.item_id for _entry, doc in held_back(book, books)} if book is not None else set()
    return [(entry, documents[entry.documents[0]]) for entry in books.entries
            if entry.kind in RECEIVED and entry.documents and entry.documents[0] not in skip]


def held_back(book, books) -> list:
    """[(entry, document)]: up to HELD_BACK supplier bills of the company's last month that are still unpaid and
    that no DATA-04 case touches (not labelled, not matched, not from a supplier a case is about). They stay out
    of the ledger and go into the upload set, so every company has ordinary documents to upload."""
    code = books.code
    touched: set[str] = set()
    for label in book.labels:
        if label['company'] == code:
            touched.add(label['item_id'])
            touched.update(label.get('matches') or ())
    for placement in book.placements:
        if placement.company == code:
            touched.update(placement.items)
    documents = {doc.item_id: doc for doc in [*books.documents, *book.staged_documents(code)]}
    case_suppliers = {documents[item].contact for item in touched if item in documents}
    paid = {item for entry in books.entries if entry.kind == 'supplier_payment' for item in entry.documents}
    picked, suppliers = [], set()
    for entry in books.entries:
        doc = documents.get(entry.documents[0]) if entry.kind == 'supplier_bill' and entry.documents else None
        if (doc is None or doc.issued[:7] != books.months[-1] or doc.item_id in paid or doc.item_id in touched
                or doc.contact in case_suppliers or doc.contact in suppliers):
            continue
        picked.append((entry, doc))
        suppliers.add(doc.contact)
        if len(picked) == HELD_BACK:
            break
    return picked


def held_back_payments(book, books, *, lines_open: bool = False) -> list:
    """[(entry, printed line)]: the supplier payments nobody has recorded yet, so that their bank lines still have a bill
    to match. The rule: a payment of one bill, whose statement line prints that bill's number and pays its whole total
    (the exact match of ``validation/matching/bank_reconciliation.py``), in the last month, which is still open. The
    bill itself is posted and stays owed. ``lines_open`` takes every month (see ``loaded_entries``)."""
    payments = {entry.entry_id: entry for entry in books.entries if entry.kind == 'supplier_payment'}
    entry_of = {line.item_id: payments.get(line.entry) for line in books.bank_lines}
    bills = {doc.item_id: doc for doc in books.documents if doc.kind == 'supplier_bill'}
    picked = []
    for statement in history_statements(book, books):
        if statement.month != books.months[-1] and not lines_open:
            continue
        for line in statement.lines:
            entry = entry_of.get(line.item_id)
            bill = bills.get(line.matches[0]) if len(line.matches) == 1 else None
            if (entry and bill and line.reference and line.amount == -bill.total
                    and line.reference.strip().casefold() == bill.number.strip().casefold()):
                picked.append((entry, line))
    return picked


def loaded_entries(book, books, *, lines_open: bool = False) -> list:
    """Every DATA-02 entry the load posts: all of them but the held-back bills and the held-back payments.
    ``lines_open`` is for the scenario evaluation (AG-13), whose cases confirm the bank lines of every month: no month's
    exact payments are recorded, and the load matches no line."""
    skip = {entry.entry_id for entry, _doc in held_back(book, books)}
    skip |= {entry.entry_id for entry, _line in held_back_payments(book, books, lines_open=lines_open)}
    return [entry for entry in books.entries if entry.entry_id not in skip]


def history_statements(book, books):
    return [s for s in book.statements[books.code] if s.month in books.months]


def upload_items(book, books) -> tuple[list, list]:
    """(documents, upload-month statements) of one company: the labelled set people upload. The documents are
    DATA-04's staged ones and the bills held back from the history."""
    statements = [s for s in book.statements[books.code] if s.month == book.upload_month]
    return [*book.staged_documents(books.code), *(doc for _entry, doc in held_back(book, books))], statements


def trial_balance_label(book, books, *, lines_open: bool = False) -> dict[str, Decimal]:
    """The label: the closing balance per account of the entries the load posts (DATA-02's books without the
    held-back bills and payments), debit-positive, zero balances left out."""
    result: dict[str, Decimal] = {}
    for entry in loaded_entries(book, books, lines_open=lines_open):
        for posting in entry.postings:
            result[posting.account] = result.get(posting.account, ZERO) + posting.debit - posting.credit
    return {code: amount for code, amount in sorted(result.items()) if amount}


def plan(world, book, chosen, roster) -> list[dict]:
    rows = []
    for books in chosen:
        staged, upload_statements = upload_items(book, books)
        statements = history_statements(book, books)
        label = trial_balance_label(book, books)
        rows.append({
            'company': f'{books.code} {books.profile.name}',
            'logins': len(books.logins),
            'login addresses': 'roster plus-addresses' if roster else 'reserved test domain (world.test)',
            'uploader fixture': f'{uploader_slot(books.code)} (reserved test domain, no password)',
            'contacts': len(books.contacts),
            'Inbox documents (already read)': len(received_entries(books, book)),
            'journals': len(loaded_entries(book, books)),
            'bank statements': f'{len(statements)} months, {sum(len(s.lines) for s in statements)} lines',
            'supplier payments not recorded yet': len(held_back_payments(book, books)),
            'months closed': ', '.join(books.months[:-1]) or 'none',
            'upload set': f'{len(staged)} documents ({len(held_back(book, books))} held back from the history)'
                          + (f' and {len(upload_statements)} statement' if upload_statements else ''),
            'trial balance label': f'{len(label)} accounts, debits {sum((a for a in label.values() if a > 0), ZERO)}',
        })
    return rows


# --------------------------------------------------------------------------- the labelled upload set
def style_for(doc) -> str:
    if doc.kind == 'receipt':
        return 'thermal'
    if doc.kind == 'credit_note':
        return 'credit_note'
    return 'multilingual'


def rendered_file(doc, books, *, seed: int, finish: str | None = None) -> tuple[str, bytes]:
    """(extension, bytes) of a document drawn in its DATA-03 style. PNG pages become JPEG, which the Inbox
    stores with an image MIME type."""
    from ai.synthetic.world.styles import label_for_document, render

    page = render(style_for(doc), label_for_document(doc, books), seed=seed, finish=finish)
    if page.file_format == 'png':
        from PIL import Image
        buffer = io.BytesIO()
        Image.open(io.BytesIO(page.data)).convert('RGB').save(buffer, 'JPEG', quality=88)
        return 'jpg', buffer.getvalue()
    return page.file_format, page.data


def write_upload_set(book, chosen, out: Path) -> dict[str, int]:
    """DATA-04's files (statements, truth, cases, story), and per company ``upload/<code>/``: the staged
    documents rendered, the upload month's statement, ``labels.json`` and the trial balance label."""
    from ai.synthetic.world.cases import write
    from ai.synthetic.world.profiles import derive_seed
    from ai.synthetic.world.styles import label_for_document

    write(book, out / 'cases')
    counts = {}
    for books in chosen:
        code = books.code
        folder = out / 'upload' / code
        folder.mkdir(parents=True, exist_ok=True)
        staged, statements = upload_items(book, books)
        view = book.companies[code].with_contacts()
        kept = {doc.item_id for _entry, doc in held_back(book, books)}
        for number, doc in enumerate(staged):
            extension, data = rendered_file(doc, view, seed=derive_seed(book.world.seed, 'upload', code, number))
            (folder / f'{doc.item_id}-SAMPLE.{extension}').write_bytes(data)
        for statement in statements:
            (folder / statement.filename).write_bytes(statement.csv_bytes())
        ids = {doc.item_id for doc in staged}
        labels = [label for label in book.labels if label['company'] == code and (
            label['item_id'] in ids or (label['item_kind'] == 'bank_line'
                                        and label['bank_line']['posted_date'][:7] == book.upload_month))]
        labels += [{**label_for_document(doc, view), 'routes': [], 'flags': [], 'matches': [],
                    'note': 'An ordinary bill from a known supplier, held back from the history load: read it, '
                            'check it and record it.'}
                   for doc in staged if doc.item_id in kept]
        (folder / 'labels.json').write_text(json.dumps(
            {'notice': NOTICE, 'company': code, 'upload_month': book.upload_month, 'labels': labels},
            indent=1, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
        (folder / 'trial_balance_label.json').write_text(json.dumps(
            {'notice': NOTICE, 'company': code, 'months': list(books.months),
             'held_back': sorted(kept),
             'balances': {account: str(amount) for account, amount in trial_balance_label(book, books).items()}},
            indent=1) + '\n', encoding='utf-8')
        counts[code] = len(staged) + len(statements)
    return counts


# --------------------------------------------------------------------------- company and people
def find_company(db, books):
    identity = books.identity
    rows = db.execute('SELECT * FROM tenants WHERE registration_number=%s OR tenant_code=%s',
                      (identity['ssm'], tenant_code(books))).fetchall()
    if not rows:
        return None
    if len(rows) != 1 or rows[0]['registration_number'] != identity['ssm'] or rows[0]['name'] != identity['name']:
        raise SeedError(f'The {books.code} identity conflicts with an existing company. Nothing was done.')
    return rows[0]


def tenant_code(books) -> str:
    return f'WORLD-{books.code.upper()}'


@dataclass
class Person:
    slot: str
    role: str
    name: str
    email: str
    signs_in: bool


def people(books, roster) -> list[Person]:
    from ai.synthetic.world.people import fixture_address

    found = [Person(login.slot, login.role, login.name, login_address(login, roster), True) for login in books.logins]
    found.append(Person(uploader_slot(books.code), 'accountant', f'{books.code} uploader (fixture)',
                        fixture_address(uploader_slot(books.code)), False))
    return found


def setup_people(db, books, tenant, roster, *, local: bool, password=None):
    """The company row and its users. New sign-in users get a password locally (returned to print once) and
    none remotely; the uploader fixture never gets one and is disabled. Existing users are kept."""
    from security.authentication import hash_password
    from services.admin.demo_company import generated_password

    everyone = people(books, roster)
    admin = next(p for p in everyone if p.role == 'local_admin')
    if tenant is None:
        tenant = db.execute("""INSERT INTO tenants(tenant_code,name,registration_number,admin_email,seat_limit)
            VALUES (%s,%s,%s,%s,%s) RETURNING *""",
                            (tenant_code(books), books.identity['name'], books.identity['ssm'], admin.email,
                             max(10, len(everyone)))).fetchone()
    users, credentials = {}, {}
    for person in everyone:
        user = db.execute('SELECT * FROM users WHERE lower(email)=lower(%s)', (person.email,)).fetchone()
        if user and (user['tenant_id'] != tenant['id'] or user['role'] != person.role):
            raise SeedError(f'The {person.slot} address is already used by another account. Nothing was done.')
        if not user:
            chosen = (password or generated_password()) if (local and person.signs_in) else None
            user = db.execute("""INSERT INTO users(tenant_id,name,email,password_hash,role,status)
                VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
                              (tenant['id'], person.name, person.email, hash_password(chosen) if chosen else None,
                               person.role, 'active' if person.signs_in else 'disabled')).fetchone()
            if chosen and password is None:
                credentials[person.slot] = (person.email, chosen)
        users[person.slot] = user
    return tenant, users, credentials


def issue_tokens(users: dict) -> tuple[dict, list]:
    """A session per sign-in user, keyed by slot (and by role for the shared seed helpers)."""
    from database.connection import connect
    from main import issue_session
    from security.authentication import create_access_token

    tokens, sessions = {}, []
    with connect() as db:
        for slot, user in users.items():
            if user['status'] != 'active':
                continue
            session_id, _refresh, _expires = issue_session(db, user)
            sessions.append(session_id)
            tokens[slot] = create_access_token(str(user['id']), session_id)
            tokens.setdefault(user['role'], tokens[slot])
    return tokens, sessions


@contextmanager
def company_lock(connect, code: str):
    with connect() as lock:
        lock.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (f'seed-world:{code}',))
        yield


# --------------------------------------------------------------------------- loading one company
def _money(amount: Decimal) -> str:
    return format(amount.quantize(Decimal('0.01')), 'f')


def journal_body(books, entry, periods, accounts, *, source_type='manual', source_id=None) -> dict:
    lines = []
    for posting in entry.postings:
        side, amount = ('debit', posting.debit) if posting.debit else ('credit', posting.credit)
        if amount:
            lines.append({'accountId': accounts[posting.account]['id'], side: _money(amount),
                          'description': entry.memo[:200]})
    return {'periodId': periods[entry.date[:7]], 'journalDate': entry.date, 'sourceType': source_type,
            'sourceId': source_id, 'idempotencyKey': f'world:{books.code}:{entry.entry_id}',
            'description': (entry.memo or entry.kind)[:500], 'lines': lines}


def document_values(books, doc, contact) -> tuple[dict, str]:
    """The printed values of a received document, as company_seed.purchase_values gives them."""
    values = {'supplier': contact.name, 'customer': books.identity['name'], 'date': doc.issued, 'due': doc.due,
              'currency': 'MYR', 'subtotal': _money(doc.subtotal), 'tax': _money(doc.tax),
              'total': _money(doc.total)}
    if doc.kind == 'receipt':
        values.update(reference=doc.number, receipt_number=doc.number, payment_method='cash',
                      amount_paid=_money(doc.total))
        return values, 'reference'
    values['invoice'] = doc.number
    return values, 'invoice'


def store_account(db, tenant_id, document_id: str, doc, contact) -> bool:
    """The bank account this approved bill prints, from the world's own label (FIXES-18E). It is stored after the
    approval, not typed into a field before it: a supplier that changed bank during the history had that settled at the
    time, and the load must not stop at the hold. A document whose label names no account stores nothing."""
    from services.controls import payee_accounts

    digits = ''.join(ch for ch in (doc.pay_to.number if doc.pay_to else '') if ch.isdigit())
    if not digits:
        return False
    payee_accounts.store(db, None, document_id, 1, payee_accounts.Reading(
        payee_accounts.supplier_key(contact.name), digits, payee_accounts.FIELD), tenant_id=tenant_id)
    return True


def settle_findings(api, reviewer: str, document_id: str) -> int:
    """Settle the findings only a person can settle (``REVIEWABLE_RULES``: an amount outside the supplier's usual
    range, an unread tax status) the way the accountant does on the review page, with the reason on the audit
    log. History was accepted at the time; any other blocking finding stops the load."""
    from validation.documents.document_validation import REVIEWABLE_RULES

    body = api.call(reviewer, 'GET', f'/api/documents/{document_id}/validation').json()
    rules = sorted({row['rule'] for row in body['results'] if row.get('rule') in REVIEWABLE_RULES
                    and row.get('result') not in {'PASS', 'PASSED', 'NOT_APPLICABLE'}})
    if not rules:
        raise SeedError(f'History document {document_id} is blocked by a finding a person cannot settle: '
                        f'{body.get("blocking")}')
    for rule in rules:
        api.call(reviewer, 'POST', f'/api/documents/{document_id}/validation-review', expected=(200, 201, 409),
                 json={'rule': rule, 'note': HISTORY_NOTE, 'expectedContentRevision': body['contentRevision']})
    return len(rules)


def chart_csv(books, folder: Path) -> Path:
    import csv

    from ai.synthetic.company_pack import COA_COLUMNS

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'coa.csv'
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.writer(handle, lineterminator='\n')
        writer.writerow(COA_COLUMNS)
        writer.writerows(books.accounts)
    return path


def opening_csv(entry, accounts, folder: Path) -> Path:
    """The opening entry as the file a person imports: the trial balance on the first day. A journal typed by hand is
    not known as an opening, so the bank reconciliation reads its bank line as money the statement does not show."""
    import csv

    from services.imports.opening import COLUMNS

    path = folder / 'opening_balances.csv'
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, COLUMNS, restval='', lineterminator='\n')
        writer.writeheader()
        for posting in entry.postings:
            writer.writerow({'row_type': 'account', 'as_at': entry.date, 'account_code': posting.account,
                             'account_name': accounts[posting.account]['name'],
                             'debit': _money(posting.debit) if posting.debit else '',
                             'credit': _money(posting.credit) if posting.credit else ''})
    return path


def _share(entry, amount: Decimal, targets: list[tuple[str, dict]], owed: dict[str, Decimal]) -> list[dict]:
    """What one payment settles: its documents in the order the world lists them, each up to what is still owed."""
    allocations, left = [], amount
    for item, target in targets:
        part = min(left, owed[item])
        if part > ZERO:
            allocations.append({**target, 'amount': _money(part)})
            owed[item] -= part
            left -= part
    if left:
        raise SeedError(f'{entry.entry_id} pays {amount}, which is {left} more than its documents owe.')
    return allocations


class Ledger:
    """Posts the world's entries as the documents a company makes: an invoice for a sale, a receipt or a payment voucher
    that settles what it pays, the opening import, and a journal for the rest. The product writes each document's journal,
    and the trial balance check at the end of the load proves it is the world's own entry."""

    def __init__(self, api, books, folder: Path, periods, accounts, contacts, bank_account: str, records: dict):
        self.api, self.books, self.folder = api, books, folder
        self.periods, self.accounts, self.contacts, self.bank_account = periods, accounts, contacts, bank_account
        self.records = records  # the received bill's item id -> (document id, record id)
        self.documents = {doc.item_id: doc for doc in books.documents}
        self.invoices: dict[str, str] = {}
        self.owed: dict[str, Decimal] = {}
        self.money: dict[str, str] = {}  # the entry id -> its receipt or payment voucher
        self.made: Counter[str] = Counter()

    def post(self, entry) -> None:
        {'opening': self._opening, 'sales_invoice': self._invoice, 'customer_receipt': self._receipt,
         'supplier_payment': self._voucher}.get(entry.kind, self._journal)(entry)

    def _create(self, document_type: str, entry, number: str, body: dict) -> dict:
        from services.admin.knt_seed import ERP, admin_call

        self.made[document_type] += 1
        return admin_call(self.api, 'POST', f'{ERP}/{document_type}', {
            'number': number, 'contactId': self.contacts[entry.contact], 'documentDate': entry.date, 'status': 'ready',
            'description': entry.memo, 'fields': {'worldEntry': entry.entry_id}, **body})

    def _opening(self, entry) -> None:
        from services.admin.demo_company import import_csv

        import_csv(self.api, '/api/opening-balances/import', opening_csv(entry, self.accounts, self.folder),
                   'opening balances')
        self.made['opening'] += 1

    def _journal(self, entry) -> None:
        from services.admin.knt_seed import admin_call

        document_id = next((self.records[item][0] for item in entry.documents if item in self.records), None)
        admin_call(self.api, 'POST', '/api/ledger/journals', journal_body(
            self.books, entry, self.periods, self.accounts, source_type='document' if document_id else 'manual',
            source_id=document_id))
        if entry.kind == 'supplier_bill':
            for item in entry.documents:
                self.owed[item] = self.documents[item].total
        self.made['journal'] += 1

    def _invoice(self, entry) -> None:
        from ai.synthetic.world.books import RETENTION

        doc = self.documents[entry.documents[0]]
        invoice = self._create('invoice', entry, doc.number, {'dueDate': doc.due, 'lines': [
            {'description': line.description, 'quantity': str(line.quantity), 'unitPrice': str(line.unit_price),
             'tax': _money(line.tax), 'taxCode': line.tax_code, 'accountId': self.accounts[line.account]['id']}
            for line in doc.lines]})
        self.invoices[doc.item_id], self.owed[doc.item_id] = invoice['id'], doc.total
        retained = sum((posting.debit for posting in entry.postings if posting.account == RETENTION), ZERO)
        if retained:
            # The customer keeps this part until the work is accepted. The product has no retention document, so a
            # credit note moves it from the invoice to the retention account, and the invoice is owed without it.
            self._create('credit-note', entry, f'{doc.number}-RET', {
                'relatedDocumentId': invoice['id'], 'referenceNo': doc.number,
                'description': f'Retention held by the customer on {doc.number}', 'lines': [{
                    'description': 'Retention held by the customer', 'unitPrice': _money(retained),
                    'accountId': self.accounts[RETENTION]['id']}]})
            self.owed[doc.item_id] -= retained

    def _receipt(self, entry) -> None:
        self._money('payment', 'RV', entry, [(item, {'targetId': self.invoices[item], 'source': 'typed'})
                                             for item in entry.documents])

    def _voucher(self, entry) -> None:
        self._money('purchase-payment', 'PV', entry, [(item, {'targetId': self.records[item][1], 'source': 'scanned'})
                                                      for item in entry.documents])

    def _money(self, document_type: str, prefix: str, entry, targets: list[tuple[str, dict]]) -> None:
        amount = sum((posting.debit for posting in entry.postings), ZERO)
        document = self._create(document_type, entry, f'{prefix}-{entry.entry_id.rsplit("-", 1)[-1]}', {
            'amount': _money(amount), 'bankAccountId': self.bank_account, 'referenceNo': entry.bank_ref,
            'allocations': _share(entry, amount, targets, self.owed)})
        self.money[entry.entry_id] = document['id']


def match_statement(connect, api, books, tenant_id, statement, import_id: str, money: dict[str, str]) -> int:
    """Match a closed month's lines to the receipts and vouchers that recorded them, as an accountant does before the
    close. Nothing is posted. Fees, payroll, cash and the staged lines stay open: they have no such document."""
    entry_of = {line.item_id: line.entry for line in books.bank_lines}
    with connect() as db:
        rows = db.execute("""SELECT id,signed_amount_decimal AS amount FROM bank_transactions
            WHERE tenant_id=%s AND import_id=%s ORDER BY source_row""", (tenant_id, import_id)).fetchall()
    if [row['amount'] for row in rows] != [line.amount for line in statement.lines]:
        raise SeedError(f'{books.code}: the imported lines of {statement.month} are not the statement\'s.')
    matched = 0
    for row, line in zip(rows, statement.lines, strict=True):
        document = money.get(entry_of.get(line.item_id, ''))
        if document:
            api.call('accountant', 'POST', f"/api/bank/transactions/{row['id']}/match-document",
                     json={'documentId': document})
            matched += 1
    return matched


def load_company(connect, book, books, roster, out: Path, *, local: bool, password=None,
                 lines_open: bool = False) -> dict:
    from fastapi.testclient import TestClient

    import main
    from services.admin.company_seed import capture_document, has_books
    from services.admin.demo_company import Api, _create_periods, import_csv
    from services.admin.knt_seed import admin_call

    started = time.monotonic()
    code = books.code
    with connect() as db:
        tenant = find_company(db, books)
        if tenant and has_books(db, tenant['id']):
            raise SeedError(f'{code} already has books in this database (another run loaded it). Return it '
                            f'to its start with --reset --company {code} --apply. {code} was not loaded.')
        tenant, users, credentials = setup_people(db, books, tenant, roster, local=local, password=password)
    for slot, (email, chosen) in credentials.items():
        print(f'  new login {slot}: {email}  {chosen}', flush=True)
    tokens, sessions = issue_tokens(users)
    report = {'company': code}
    work = out / 'load' / code
    try:
        with closing(TestClient(main.app, base_url='http://127.0.0.1')) as client:
            api = Api(client, tokens)
            months = [*books.months, book.upload_month]
            _create_periods(api, months)
            periods = {p['periodCode']: p['id'] for p in api.call('local_admin', 'GET', '/api/ledger/periods').json()}
            import_csv(api, '/api/chart-of-accounts/import', chart_csv(books, work), 'chart of accounts')
            accounts = {row['code']: row for row in api.call('local_admin', 'GET', '/api/ledger/accounts').json()}
            entries = loaded_entries(book, books, lines_open=lines_open)
            missing = sorted({p.account for e in entries for p in e.postings} - set(accounts))
            if missing:
                raise SeedError(f'{code}: the chart import left out {", ".join(missing)}.')
            statements = history_statements(book, books)
            account_ref = statements[0].account_ref if statements else f'{code} bank'
            bank_account = admin_call(api, 'POST', '/api/erp/catalog/bank-account', {
                'name': account_ref, 'code': 'CA-1010', 'ledgerAccountId': accounts['1010']['id'],
                'data': {'bankName': books.identity['bank'], 'accountNumber': books.identity['bank_account']}})['id']
            contacts = {}
            for contact in books.contacts:
                body = {'kind': contact.role, 'code': contact.slot, 'legalName': contact.name,
                        'registrationNumber': contact.ssm, 'address': contact.postal_address,
                        'email': contact_address(contact, roster),
                        'defaultExpenseAccountId': accounts[contact.account]['id'] if contact.role == 'supplier'
                        else None,
                        'fields': {'tin': contact.tin, 'sstNumber': contact.sst, 'paymentTermDays': contact.terms,
                                   'defaultAccountCode': contact.account, 'taxCode': contact.tax_code,
                                   'currency': 'MYR', 'worldSlot': contact.slot}}
                contacts[contact.slot] = admin_call(api, 'POST', '/api/erp/contacts', body)['id']
            report['contacts'] = len(contacts)

            # History: received documents become already-read records, then every entry is posted (Ledger).
            by_contact = {contact.slot: contact for contact in books.contacts}
            reviewers = [login.slot for login in books.logins if login.role == 'accountant' and login.slot in tokens]
            uploader = users[uploader_slot(code)]
            captured: dict[str, tuple[str, str]] = {}
            settled = accounts_stored = 0
            for number, (_entry, doc) in enumerate(received_entries(books, book)):
                extension, data = rendered_file(doc, books, seed=number, finish='clean')
                source = work / 'documents' / doc.issued[:7] / f'{doc.item_id}-SAMPLE.{extension}'
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_bytes(data)
                values, number_field = document_values(books, doc, by_contact[doc.contact])
                document_id = capture_document(
                    connect, uploader, values, number_field, source, kind=RECEIVED[doc.kind],
                    description=doc.lines[0].description, subtotal=_money(doc.subtotal), mode='world_fixture',
                    extra={'world_item': doc.item_id, 'notice': NOTICE})
                reviewer = reviewers[number % len(reviewers)]
                with connect() as db:
                    db.execute('UPDATE documents SET assigned_to=%s WHERE id=%s AND tenant_id=%s',
                               (users[reviewer]['id'], document_id, tenant['id']))
                path = f'/api/documents/{document_id}/review'
                review = {'expectedContentRevision': 1, 'note': f'Checked against the SAMPLE world source {doc.item_id}'}
                if api.call(reviewer, 'POST', path, json=review, expected=(200, 201, 422)).status_code == 422:
                    settled += settle_findings(api, reviewer, document_id)
                    api.call(reviewer, 'POST', path, json=review)
                admin_call(api, 'POST', path + '/decision', {**review, 'decision': 'approved'})
                with connect() as db:
                    accounts_stored += store_account(db, tenant['id'], document_id, doc, by_contact[doc.contact])
                record = admin_call(api, 'POST', f'/api/records/from-document/{document_id}', {})
                captured[doc.item_id] = (document_id, record['id'])
            report['documents'] = len(captured)
            report['supplier bank accounts stored'] = accounts_stored
            report['findings settled by a person'] = settled
            ledger = Ledger(api, books, work, periods, accounts, contacts, bank_account, captured)
            for entry in entries:
                ledger.post(entry)
            report['journals'] = sum(ledger.made.values())
            report['sales invoices'] = ledger.made['invoice']
            report['receipts'] = ledger.made['payment']
            report['payment vouchers'] = ledger.made['purchase-payment']

            # The bank: each world month's statement, through the import a person would use.
            lines = matched = 0
            for statement in statements:
                if statement.layout.import_mapping is not None:
                    preview = api.call('accountant', 'POST', '/api/bank/imports', files={
                        'file': (statement.filename, statement.csv_bytes(), 'text/csv')}, data={
                        'source_bank_account_ref': statement.account_ref,
                        'mapping': json.dumps(statement.layout.import_mapping),
                        'date_format': statement.layout.import_date_format or '', 'default_currency': 'MYR'}).json()
                    result = api.call('accountant', 'POST', f"/api/bank-imports/{preview['importId']}/confirm").json()
                else:
                    result = api.call('accountant', 'POST', '/api/bank/imports', json=statement.import_payload()).json()
                lines += int(result['rowCount'])
                if statement.month != books.months[-1] and not lines_open:
                    matched += match_statement(connect, api, books, tenant['id'], statement, result['importId'],
                                               ledger.money)
            report['statement lines'] = lines
            report['lines matched in closed months'] = matched

            for month in books.months[:-1]:
                admin_call(api, 'POST', f'/api/ledger/periods/{periods[month]}/close',
                           {'reason': 'Month-end review completed (SAMPLE world history)'})
            report['months closed'] = len(books.months) - 1

            rows = api.call('local_admin', 'GET', '/api/ledger/trial-balance').json()
            actual = {row['code']: Decimal(row['totalDebit']) - Decimal(row['totalCredit']) for row in rows}
            actual = {account: amount for account, amount in actual.items() if amount}
            label = trial_balance_label(book, books, lines_open=lines_open)
            differences = {account: (str(actual.get(account, ZERO)), str(label.get(account, ZERO)))
                           for account in sorted(set(actual) | set(label))
                           if actual.get(account, ZERO) != label.get(account, ZERO)}
            report['trial balance'] = 'equals the label' if not differences else f'DIFFERS {differences}'
            if differences:
                raise SeedError(f'{code}: the trial balance differs from its label: {differences}')
    finally:
        with connect() as db:
            db.execute('DELETE FROM web_sessions WHERE session_id=ANY(%s)', (sessions,))
    report['seconds'] = round(time.monotonic() - started, 1)
    report['tenant_id'] = str(tenant['id'])
    return report


def reset_company(connect, book, books, roster, out: Path, *, local: bool, password=None,
                  lines_open: bool = False) -> dict:
    """Delete one company's books, Inbox and agent rows (users are kept), then load it again."""
    from database.object_storage.object_store import local_storage_root
    from services.admin.knt_reset import wipe

    with connect() as db:
        tenant = find_company(db, books)
        stored = wipe(db, tenant['id']) if tenant else []
    if tenant:
        root = local_storage_root() / 'tenants' / str(tenant['id'])
        for value in stored:
            if '://' in value:
                continue
            path = Path(value).resolve()
            if path.is_relative_to(root) and path.is_file():
                path.unlink()
        print(f'  cleared {books.code}: {len(stored)} Inbox documents, the books and the agent rows', flush=True)
    return load_company(connect, book, books, roster, out, local=local, password=password, lines_open=lines_open)


# --------------------------------------------------------------------------- the command
def add_arguments(parser):
    from ai.synthetic.world.profiles import WORLD_CODES

    parser.add_argument('--size', required=True, choices=SIZES, help='demo (3 companies, 1 month), uat (6, 3), '
                        'full (10, 6)')
    parser.add_argument('--company', choices=WORLD_CODES, help='only this company (required with --reset)')
    parser.add_argument('--apply', action='store_true', help='write to the database (default: a dry run)')
    parser.add_argument('--reset', action='store_true', help='return --company to its start (agent rows too)')
    parser.add_argument('--roster', type=Path, default=os.getenv(ROSTER_VARIABLE) or None,
                        help=f'private roster JSON outside the repository (or {ROSTER_VARIABLE})')
    parser.add_argument('--out', type=Path, help='folder for the upload set (default ai/synthetic/output/world/<size>)')
    parser.add_argument('--seed', type=int, help='world seed (default DATA-02 DEFAULT_SEED)')
    parser.add_argument('--allow-remote', action='store_true',
                        help='a database not on this machine (Jonathan approves each time; also needs --database)')
    parser.add_argument('--database', help='with --allow-remote: the database name in DATABASE_URL, typed out')
    parser.add_argument('--prompt-password', action='store_true', help='locally: choose the new logins\' password')


def run(args) -> int:
    try:
        return _run(args)
    except SeedError as error:
        print(f'seed-world: {error}', flush=True)
        return 2


def _run(args) -> int:
    if args.reset and not args.company:
        raise SeedError('--reset needs --company: a reset returns one company to its start.')
    roster = read_roster(args.roster)
    world, book, chosen = build(args.size, args.seed, [args.company] if args.company else None)
    out = Path(args.out or OUT_ROOT / args.size)
    target: str | None
    refusal: str | None
    try:
        target = require_target(args.allow_remote, args.database)
    except SeedError as error:
        target, refusal = None, str(error)
    else:
        refusal = None
    print(f'{NOTICE}\nWorld {world.size}, seed {world.seed}: {len(chosen)} companies, months '
          f'{", ".join(world.months)}, uploads dated {book.upload_month}.', flush=True)
    if not args.apply:
        for row in plan(world, book, chosen, roster):
            print('\n'.join(f'  {key}: {value}' for key, value in row.items()), flush=True)
        print(f'Target: {target or "refused"}' + (f' ({refusal})' if refusal else '') + '.')
        print('Dry run: nothing was written. Add --apply to load' + (' (after the reset).' if args.reset else '.'))
        return 0
    if refusal:
        raise SeedError(refusal)
    return apply(world, book, chosen, roster, out, local=target == 'local', reset=args.reset,
                 password=_password(args.prompt_password, target == 'local'))


def _password(prompt: bool, local: bool):
    if not prompt:
        return None
    if not local:
        raise SeedError('--prompt-password is for a local database; remote logins get no password.')
    import getpass

    from security.authentication import strong_password

    chosen = getpass.getpass('Password for the new world logins: ')
    if not strong_password(chosen):
        raise SeedError('Choose a stronger password.')
    return chosen


def refuse_loaded(connect, chosen) -> None:
    """Refuse before anything is written when a company of the size already has books. load_company checks
    again under the company's lock, for a run that starts at the same time."""
    from services.admin.company_seed import has_books

    with connect() as db:
        for books in chosen:
            tenant = find_company(db, books)
            if tenant and has_books(db, tenant['id']):
                raise SeedError(f'{books.code} already has books in this database. Return it to its start with '
                                f'--reset --company {books.code} --apply. Nothing was done.')


def apply(world, book, chosen, roster, out: Path, *, local: bool, reset: bool = False, password=None,
          lines_open: bool = False) -> int:
    import main
    from database.connection import connect

    main.check_schema_compatibility()
    logging.getLogger('httpx').setLevel(logging.WARNING)   # one INFO line per API call drowns the report
    started = time.monotonic()
    if not reset:
        refuse_loaded(connect, chosen)
    counts = write_upload_set(book, chosen, out)
    print(f'Upload set written to {out}: ' + ', '.join(f'{code} {n} files' for code, n in counts.items()), flush=True)
    reports = []
    with outbound_guard(block=local) as network:
        for books in chosen:
            print(f'{books.code}: loading', flush=True)
            with company_lock(connect, books.code):
                step = reset_company if reset else load_company
                reports.append(step(connect, book, books, roster, out, local=local, password=password,
                                    lines_open=lines_open))
            print('  ' + ', '.join(f'{k} {v}' for k, v in reports[-1].items() if k != 'tenant_id'), flush=True)
    seconds = round(time.monotonic() - started, 1)
    print(f'Model calls and other network requests during the load: {network.requests}; '
          f'outside connections: {network.connections}.', flush=True)
    print(f'Loaded {len(reports)} companies of the {world.size} world in {seconds} s.', flush=True)
    if network.problem():
        raise SeedError(network.problem())
    return 0
