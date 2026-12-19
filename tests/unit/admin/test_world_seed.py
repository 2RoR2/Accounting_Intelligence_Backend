"""DATA-05: the parts of seed-world that need no database: where it may run, the roster, the people and their
addresses, the plan, the network guard, the journals and the upload set."""
import json
import socket
import urllib.request
from argparse import Namespace
from decimal import Decimal

import pytest

from services.admin import world_seed
from services.admin.demo_company import SeedError

LOCAL = {'APP_ENV': 'development', 'DATABASE_URL': 'postgresql://u:p@127.0.0.1:5433/accounting', 'S3_BUCKET': ''}
REMOTE = {'APP_ENV': 'production', 'DATABASE_URL': 'postgresql://u:p@db.example.net:5432/uat_world', 'S3_BUCKET': ''}


@pytest.fixture(scope='module')
def demo():
    return world_seed.build('demo')


@pytest.fixture
def outside(monkeypatch, tmp_path):
    """A folder outside the repository (pytest's own tmp_path may sit inside it)."""
    monkeypatch.setattr(world_seed, 'ROOT', tmp_path / 'repository')
    return tmp_path


# --------------------------------------------------------------------------- where it may run
def test_a_local_development_database_is_allowed():
    assert world_seed.require_target(False, None, LOCAL) == 'local'


@pytest.mark.parametrize('change, reason', [
    ({'APP_ENV': 'production'}, 'APP_ENV'),
    ({'S3_BUCKET': 'shared-bucket'}, 'S3_BUCKET'),
])
def test_a_local_database_still_needs_development_and_local_storage(change, reason):
    with pytest.raises(SeedError, match=reason):
        world_seed.require_target(False, None, {**LOCAL, **change})


@pytest.mark.parametrize('allow, database', [(False, None), (True, None), (True, ' '), (False, 'uat_world')])
def test_a_remote_database_needs_the_flag_and_its_name(allow, database):
    with pytest.raises(SeedError, match='--allow-remote and --database'):
        world_seed.require_target(allow, database, REMOTE)


def test_a_remote_database_with_the_wrong_name_is_refused():
    with pytest.raises(SeedError, match='does not name the database'):
        world_seed.require_target(True, 'accounting', REMOTE)


@pytest.mark.parametrize('change', [
    {'DATABASE_URL': REMOTE['DATABASE_URL'] + '?host=other.example.net'},
    {'DATABASE_URL': REMOTE['DATABASE_URL'] + '?dbname=other'},
    {'PGHOST': 'other.example.net'},
    {'PGDATABASE': 'other'},
])
def test_an_overridden_remote_address_is_refused(change):
    with pytest.raises(SeedError, match='overridden'):
        world_seed.require_target(True, 'uat_world', {**REMOTE, **change})


def test_a_remote_database_named_with_the_flag_is_allowed():
    assert world_seed.require_target(True, 'uat_world', REMOTE) == 'remote'


def test_a_loopback_url_with_a_remote_address_override_is_not_local():
    environ = {**LOCAL, 'PGHOSTADDR': '203.0.113.7'}
    with pytest.raises(SeedError, match='--allow-remote and --database'):
        world_seed.require_target(False, None, environ)


# --------------------------------------------------------------------------- the roster
def test_no_roster_means_the_reserved_test_domain(demo):
    _world, _book, chosen = demo
    assert world_seed.read_roster(None) is None
    for books in chosen:
        for person in world_seed.people(books, None):
            assert person.email.endswith('@world.test')


def test_the_example_roster_holds_reserved_domains_only():
    from ai.synthetic.world.people import is_reserved

    inboxes = world_seed.read_roster(world_seed.EXAMPLE_ROSTER)
    assert inboxes and all(is_reserved(inbox) for inbox in inboxes)


def test_a_roster_inside_the_repository_is_refused():
    inside = world_seed.ROOT / 'docs' / 'demo' / 'world_roster.json'
    with pytest.raises(SeedError, match='inside the repository'):
        world_seed.read_roster(inside)


@pytest.mark.parametrize('content, reason', [
    ('not json', 'could not be read'),
    ('{"inboxes": []}', 'non-empty'),
    ('["a@example.com"]', 'non-empty'),
    ('{"inboxes": ["alice+tag@example.com"]}', 'plus tag'),
])
def test_a_bad_roster_is_refused_without_echoing_an_address(outside, content, reason):
    path = outside / 'roster.json'
    path.write_text(content, encoding='utf-8')
    with pytest.raises(SeedError, match=reason) as refused:
        world_seed.read_roster(path)
    assert '@' not in str(refused.value)


def test_a_missing_roster_is_refused(outside):
    with pytest.raises(SeedError, match='No roster file'):
        world_seed.read_roster(outside / 'absent.json')


def test_sign_ins_and_contacts_become_plus_addresses_on_the_roster(demo, outside):
    _world, _book, chosen = demo
    path = outside / 'roster.json'
    path.write_text(json.dumps({'inboxes': ['ana@team.example', 'ben@team.example', 'cai@team.example']}),
                    encoding='utf-8')
    roster = world_seed.read_roster(path)
    inbox_of: dict[str, set] = {}
    for books in chosen:
        for person in world_seed.people(books, roster):
            if not person.signs_in:
                assert person.slot.endswith('-uploader-1') and person.email == f'{person.slot}@world.test'
                continue
            local, domain = person.email.split('@')
            assert domain == 'team.example' and local.endswith('+' + person.slot)
        for contact in books.contacts:
            assert world_seed.contact_address(contact, roster).split('@')[0].endswith('+' + contact.slot)
        for login in books.logins:
            inbox_of.setdefault(login.person, set()).add(world_seed.login_address(login, roster).split('+')[0])
    # The accounting firm's staff hold a login in several companies; every one of them reaches the same inbox.
    assert all(len(inboxes) == 1 for inboxes in inbox_of.values())
    assert any(login.slot != login.person for books in chosen for login in books.logins)


def test_every_address_is_unique_inside_a_world(demo):
    _world, _book, chosen = demo
    emails = [person.email.lower() for books in chosen for person in world_seed.people(books, None)]
    assert len(emails) == len(set(emails))


# --------------------------------------------------------------------------- the plan and the dry run
def test_the_plan_counts_what_the_load_will_write(demo):
    world, book, chosen = demo
    rows = world_seed.plan(world, book, chosen, None)
    assert [row['company'].split()[0] for row in rows] == ['co1', 'co3', 'co10']
    for row, books in zip(rows, chosen):
        received = sum(doc.kind in world_seed.RECEIVED for doc in books.documents)
        kept = world_seed.held_back(book, books)
        assert row['Inbox documents (already read)'] == received - len(kept)
        assert row['journals'] == len(books.entries) - len(kept) and row['logins'] == len(books.logins)


def test_held_back_bills_are_unpaid_untouched_and_out_of_the_label(demo):
    _world, book, chosen = demo
    for books in chosen:
        kept = world_seed.held_back(book, books)
        assert 1 <= len(kept) <= world_seed.HELD_BACK
        paid = {item for e in books.entries if e.kind == 'supplier_payment' for item in e.documents}
        touched = {label['item_id'] for label in book.labels} | {m for label in book.labels for m in label['matches']}
        for entry, doc in kept:
            assert doc.kind == 'supplier_bill' and doc.issued[:7] == books.months[-1]
            assert doc.item_id not in paid and doc.item_id not in touched
        label = world_seed.trial_balance_label(book, books)
        full = {code: amount for code, amount in books.balances().items() if amount}
        payable = sum((doc.total for _entry, doc in kept), Decimal(0))
        assert full.get('2000', 0) - label.get('2000', 0) == -payable   # the bills' payables are not in the ledger
        assert sum(label.values()) == 0


def test_a_company_outside_the_size_is_refused():
    with pytest.raises(SeedError, match='co2 is not in the demo world'):
        world_seed.build('demo', codes=['co2'])


def _args(**changes):
    values = {'size': 'demo', 'company': None, 'apply': False, 'reset': False, 'roster': None, 'out': None,
              'seed': None, 'allow_remote': False, 'database': None, 'prompt_password': False}
    return Namespace(**{**values, **changes})


def test_the_dry_run_opens_no_database_and_writes_nothing(monkeypatch, tmp_path, capsys):
    import database.connection

    def refuse(*_args, **_kwargs):
        raise AssertionError('the dry run connected to the database')

    monkeypatch.setattr(database.connection, 'connect', refuse)
    for key, value in LOCAL.items():
        monkeypatch.setenv(key, value)
    assert world_seed.run(_args(out=tmp_path / 'out')) == 0
    assert not (tmp_path / 'out').exists()
    printed = capsys.readouterr().out
    assert 'Dry run: nothing was written' in printed and 'Target: local' in printed


def test_the_dry_run_names_a_refused_target(monkeypatch, capsys):
    for key, value in REMOTE.items():
        monkeypatch.setenv(key, value)
    assert world_seed.run(_args()) == 0
    assert 'Target: refused' in capsys.readouterr().out


def test_apply_on_a_remote_database_without_the_flags_does_nothing(monkeypatch, capsys):
    for key, value in REMOTE.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(world_seed, 'apply', lambda *a, **k: pytest.fail('apply ran'))
    assert world_seed.run(_args(apply=True)) == 2
    assert '--allow-remote and --database' in capsys.readouterr().out


def test_a_reset_needs_one_company(capsys):
    assert world_seed.run(_args(reset=True, apply=True)) == 2
    assert '--reset needs --company' in capsys.readouterr().out


# --------------------------------------------------------------------------- no model call, no email
def test_the_guard_counts_and_blocks_network_requests():
    original_open, original_connect = urllib.request.OpenerDirector.open, socket.socket.connect
    with world_seed.outbound_guard(block=True) as network:
        with pytest.raises(OSError, match='no network request'):
            urllib.request.urlopen('http://203.0.113.9/v1/chat/completions', timeout=1)
        sock = socket.socket()
        try:
            with pytest.raises(OSError, match='no network connection'):
                sock.connect(('203.0.113.9', 443))
        finally:
            sock.close()
        left, right = socket.socketpair()   # loopback plumbing (Windows builds it from a connection) still works
        left.close()
        right.close()
    assert (network.requests, network.connections, network.total) == (1, 1, 2)
    assert urllib.request.OpenerDirector.open is original_open and socket.socket.connect is original_connect


def test_a_remote_load_counts_connections_but_still_refuses_requests():
    with world_seed.outbound_guard(block=False) as network:
        sock = socket.socket()
        sock.settimeout(0.01)
        try:
            sock.connect_ex(('203.0.113.9', 9))   # object storage on a remote load: allowed, counted
        finally:
            sock.close()
        assert network.problem() is None
        with pytest.raises(OSError, match='no network request'):
            urllib.request.urlopen('http://203.0.113.9/v1/chat/completions', timeout=1)
    assert network.connections == 1 and network.requests == 1
    assert 'model or mail request' in network.problem()


def test_a_local_load_with_a_connection_is_a_problem():
    network = world_seed.Outbound(block=True, connections=1)
    assert 'off this machine' in network.problem()
    assert world_seed.Outbound(block=True).problem() is None


# --------------------------------------------------------------------------- journals and documents
def test_each_entry_posts_its_own_balanced_lines(demo):
    _world, _book, chosen = demo
    books = chosen[1]
    accounts = {code: {'id': f'id-{code}'} for code, *_rest in books.accounts}
    periods = {month: f'period-{month}' for month in books.months}
    for entry in books.entries:
        body = world_seed.journal_body(books, entry, periods, accounts)
        debit = sum(Decimal(line.get('debit', '0')) for line in body['lines'])
        credit = sum(Decimal(line.get('credit', '0')) for line in body['lines'])
        assert debit == credit == entry.debit and debit > 0
        assert body['idempotencyKey'] == f'world:{books.code}:{entry.entry_id}' and len(body['idempotencyKey']) <= 160
        assert body['periodId'] == periods[entry.date[:7]] and body['sourceType'] == 'manual'


def test_received_documents_carry_their_printed_values(demo):
    _world, _book, chosen = demo
    books = chosen[0]
    contacts = {contact.slot: contact for contact in books.contacts}
    kinds = set()
    for entry, doc in world_seed.received_entries(books):
        values, number_field = world_seed.document_values(books, doc, contacts[doc.contact])
        kinds.add(doc.kind)
        assert values[number_field] == doc.number and values['total'] == format(doc.total, 'f')
        assert entry.documents[0] == doc.item_id and values['supplier'] == contacts[doc.contact].name
    assert kinds == {'supplier_bill', 'receipt'}


def test_the_chart_csv_holds_every_account_the_entries_use(demo, tmp_path):
    import csv

    _world, _book, chosen = demo
    for books in chosen:
        with world_seed.chart_csv(books, tmp_path / books.code).open(encoding='utf-8') as handle:
            codes = {row['code'] for row in csv.DictReader(handle)}
        assert {p.account for entry in books.entries for p in entry.postings} <= codes


def test_the_upload_set_is_written_as_sample_files_with_labels(demo, tmp_path):
    _world, book, chosen = demo
    co3 = [books for books in chosen if books.code == 'co3']
    counts = world_seed.write_upload_set(book, co3, tmp_path)
    folder = tmp_path / 'upload' / 'co3'
    staged = [*book.staged_documents('co3'), *(doc for _entry, doc in world_seed.held_back(book, co3[0]))]
    files = sorted(path.name for path in folder.iterdir() if path.suffix in {'.pdf', '.jpg'})
    assert counts == {'co3': len(staged)} and len(files) == len(staged) >= 3
    assert all('-SAMPLE.' in name for name in files)
    labels = json.loads((folder / 'labels.json').read_text(encoding='utf-8'))
    assert {label['item_id'] for label in labels['labels']} == {doc.item_id for doc in staged}
    assert labels['upload_month'] == book.upload_month and labels['notice'].startswith('SAMPLE')
    balances = json.loads((folder / 'trial_balance_label.json').read_text(encoding='utf-8'))['balances']
    assert sum(Decimal(v) for v in balances.values()) == 0
    assert (tmp_path / 'cases' / 'world_truth.json').exists()
