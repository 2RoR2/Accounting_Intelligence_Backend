"""LED-01 on the real schema: an approved scanned receipt posts once, to the account it was paid from.

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema; requests go through
the real routes with only the session lookup replaced, as in test_erp_documents_postgres.py. Checks the package's
"done when": expense debit, printed tax to input tax, credit to an asset or liability paid-from account and never to
accounts payable; no tax calculated; MYR only; the period lock and the idempotency key as for bills; company B cannot
post or preview company A's receipt; the trial balance still balances. Synthetic data only. Skipped without
TEST_DATABASE_URL.
"""
import hashlib
import json
import os
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import main as api
from database.schema_compatibility import apply_migrations
from services.routes.accounting import routes as accounting
from services.routes.erp import documents

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
HEADERS = {'X-Requested-With': 'AccountingIntelligence', 'Origin': 'http://localhost:3000'}
CHART = (('1000', 'Cash in Hand', 'asset'), ('1010', 'Bank - Current Account', 'asset'),
         ('1100', 'Trade Receivables', 'asset'), ('1140', 'Tax Paid on Purchases', 'asset'),
         ('2000', 'Trade Payables', 'liability'), ('2030', 'Tax Charged on Sales', 'liability'),
         ('2100', 'Other Payables', 'liability'), ('2200', 'Company Credit Card', 'liability'),
         ('4000', 'Sales - Goods', 'income'), ('5000', 'Purchases', 'expense'), ('6200', 'Travel', 'expense'))


class Session:
    user = None


@pytest.fixture(scope='module')
def database(tmp_path_factory):
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires the disposable local TEST_DATABASE_URL')
    parts = urlsplit(url)
    assert parts.hostname in {'127.0.0.1', 'localhost', '::1'}
    name = 'receipt_posting_' + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE {name}')
    target = parts._replace(path='/' + name).geturl()
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / 'database/PostgreSQL Database schema.sql', tmp_path_factory.mktemp('no-migrations'))
        yield target
    finally:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')


@pytest.fixture
def company(database):
    """Two fresh companies per test: A with users, Aug (open) and Sep (closed) periods and a small chart; B with its
    own admin and one cash account."""
    @contextmanager
    def connect():
        with psycopg.connect(database, row_factory=dict_row) as db:
            yield db

    with connect() as db:
        def tenant(label):
            key = uuid4().hex
            return db.execute("INSERT INTO tenants(name,registration_number,admin_email) VALUES (%s,%s,'a@x.test') RETURNING id",
                              (label + ' ' + key[:8], key[:12])).fetchone()['id']

        def person(tenant_id, role):
            return dict(db.execute("""INSERT INTO users(tenant_id,name,email,password_hash,role,status)
                VALUES (%s,%s,%s,'x',%s,'active') RETURNING id,tenant_id,name,role""",
                                   (tenant_id, role.title(), uuid4().hex + '@x.test', role)).fetchone())

        own, other = tenant('Kedai Ujian'), tenant('Syarikat Lain')
        ids = {'tenant': own, 'admin': person(own, 'local_admin'), 'accountant': person(own, 'accountant'),
               'outsider': person(other, 'local_admin')}
        for tenant_id in (own, other):
            for code, starts, ends, status in (('2026-08', '2026-08-01', '2026-08-31', 'open'),
                                               ('2026-09', '2026-09-01', '2026-09-30', 'closed')):
                db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
                    VALUES (%s,%s,%s,%s,%s)""", (tenant_id, code, starts, ends, status))
        ids['accounts'] = {code: db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,%s,%s,%s) RETURNING id""", (own, code, name, kind)).fetchone()['id'] for code, name, kind in CHART}
        ids['other_cash'] = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,'1000','Cash in Hand','asset') RETURNING id""", (other,)).fetchone()['id']
        ids['supplier'] = db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,'Kedai Alat Tulis Ceria') RETURNING id",
                                     (own,)).fetchone()['id']

    patches = [patch.object(module, 'connect', side_effect=connect) for module in (api, accounting, documents)]
    patches.append(patch.object(api, 'session_user', side_effect=lambda _db, _request: dict(Session.user)))
    for item in patches:
        item.start()
    try:
        yield connect, ids
    finally:
        for item in reversed(patches):
            item.stop()


def call(method, path, user, **kwargs):
    Session.user = user
    return TestClient(api.app).request(method, path, headers=HEADERS, **kwargs)


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def shape(connect, journal_id):
    with connect() as db:
        rows = db.execute("""SELECT a.code,l.debit,l.credit FROM journal_lines l JOIN ledger_accounts a ON a.id=l.account_id
            WHERE l.journal_id=%s ORDER BY l.line_number""", (journal_id,)).fetchall()
    return [(row['code'], row['debit'], row['credit']) for row in rows]


def journal_count(connect, tenant_id):
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM journal_headers WHERE tenant_id=%s", (tenant_id,)).fetchone()['n']


def scanned(connect, ids, *, kind='receipt', category='accounts_payable', number='RCPT-0042', day='2026-08-14',
            total='21.20', tax=None, currency='MYR', vendor=True):
    """An approved scanned document of the company, as review approval leaves it (synthetic values)."""
    with connect() as db:
        document = db.execute("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,mime_type,
                file_size_bytes,file_hash_sha256,status)
            VALUES (%s,%s,'receipt.jpg',%s,%s,'synthetic/none.jpg','image/jpeg',100,%s,'completed') RETURNING id""",
                              (ids['tenant'], ids['admin']['id'], kind, category,
                               hashlib.sha256(uuid4().bytes).hexdigest())).fetchone()['id']
        submission = db.execute("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,content_revision)
            VALUES (%s,%s,%s,'submitted',1) RETURNING id""", (document, ids['tenant'], ids['admin']['id'])).fetchone()['id']
        db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,approved_content_revision)
            VALUES (%s,%s,%s,%s,'approved',1)""", (submission, document, ids['tenant'], ids['admin']['id']))
        return db.execute("""INSERT INTO standardised_records(document_id,tenant_id,category,vendor_id,supplier_name,invoice_number,
                invoice_date,currency,total_amount,tax_amount,snapshot)
            VALUES (%s,%s,%s,%s,'Kedai Alat Tulis Ceria',%s,%s,%s,%s,%s,%s) RETURNING id""",
                          (document, ids['tenant'], category, ids['supplier'] if vendor else None, number, day, currency,
                           total, tax, Jsonb({}))).fetchone()['id']


def post(record, user, **body):
    return call('POST', f'/api/erp/scanned/{record}/post', user, json=body)


def account(ids, code):
    return str(ids['accounts'][code])


def test_cash_receipt_posts_once_with_an_audit_row_and_no_payable(company):
    connect, ids = company
    record = scanned(connect, ids)
    posted = ok(post(record, ids['admin'], paidFromAccountId=account(ids, '1000')))
    assert not posted['idempotent'] and posted['recordId'] == str(record)
    # No tax printed: the whole total is the expense, paid from cash; nothing touches accounts payable (2000).
    assert shape(connect, posted['id']) == [('5000', Decimal('21.20'), 0), ('1000', 0, Decimal('21.20'))]

    again = ok(post(record, ids['admin'], paidFromAccountId=account(ids, '1000')))
    assert again['idempotent'] and again['id'] == posted['id']
    # The older supplier-bill route shares the key, so it reports the same journal instead of posting to payables.
    with connect() as db:
        period = db.execute("SELECT id FROM accounting_periods WHERE tenant_id=%s AND period_code='2026-08'",
                            (ids['tenant'],)).fetchone()['id']
    old_path = ok(call('POST', f'/api/ledger/journals/from-supplier-bill/{record}', ids['admin'], json={
        'periodId': str(period), 'expenseAccountId': account(ids, '5000'), 'payableAccountId': account(ids, '2000'),
        'journalDate': '2026-08-14'}), 201)
    assert old_path['id'] == posted['id'] and old_path['idempotent']
    assert journal_count(connect, ids['tenant']) == 1

    with connect() as db:
        journal = db.execute("SELECT source_type,source_id,description,status FROM journal_headers WHERE id=%s",
                             (posted['id'],)).fetchone()
        document_id = db.execute("SELECT document_id FROM standardised_records WHERE id=%s", (record,)).fetchone()['document_id']
        rows = db.execute("""SELECT action,resource,details FROM audit_logs WHERE tenant_id=%s AND action='erp.scanned_posted'""",
                          (ids['tenant'],)).fetchall()
    assert journal['source_type'] == 'document' and journal['source_id'] == document_id and journal['status'] == 'posted'
    assert journal['description'] == 'Scanned receipt RCPT-0042'
    assert len(rows) == 1 and rows[0]['resource'] == str(record)
    details = rows[0]['details'] if isinstance(rows[0]['details'], dict) else json.loads(rows[0]['details'])
    assert details == {'journalId': posted['id'], 'recordCode': details['recordCode'], 'kind': 'receipt',
                       'paidFromAccountId': account(ids, '1000')}


def test_printed_tax_goes_to_input_tax_and_is_never_calculated(company):
    connect, ids = company
    taxed = scanned(connect, ids, number='RCPT-0043', total='106.00', tax='6.00')
    posted = ok(post(taxed, ids['admin'], paidFromAccountId=account(ids, '1010')))
    assert shape(connect, posted['id']) == [('5000', Decimal('100.00'), 0), ('1140', Decimal('6.00'), 0),
                                            ('1010', 0, Decimal('106.00'))]
    # The same total with no tax printed posts no tax line: nothing is worked out from 106.00.
    untaxed = scanned(connect, ids, number='RCPT-0044', total='106.00', tax=None)
    posted = ok(post(untaxed, ids['admin'], paidFromAccountId=account(ids, '2200'),
                     accountId=account(ids, '6200')))
    assert shape(connect, posted['id']) == [('6200', Decimal('106.00'), 0), ('2200', 0, Decimal('106.00'))]


def test_supplier_default_expense_account_is_used_for_a_receipt(company):
    connect, ids = company
    with connect() as db:
        db.execute("UPDATE vendors SET default_expense_account_id=%s WHERE id=%s", (ids['accounts']['6200'], ids['supplier']))
    record = scanned(connect, ids, number='RCPT-0050', total='12.00')
    posted = ok(post(record, ids['admin'], paidFromAccountId=account(ids, '1000')))
    assert shape(connect, posted['id']) == [('6200', Decimal('12.00'), 0), ('1000', 0, Decimal('12.00'))]


def test_closed_or_missing_period_refuses_and_writes_nothing(company):
    connect, ids = company
    september = scanned(connect, ids, number='RCPT-0901', day='2026-09-03')
    refused = post(september, ids['admin'], paidFromAccountId=account(ids, '1000'))
    assert refused.status_code == 409 and 'closed' in refused.json()['detail']
    october = scanned(connect, ids, number='RCPT-1001', day='2026-10-03')
    refused = post(october, ids['admin'], paidFromAccountId=account(ids, '1000'))
    assert refused.status_code == 409 and 'No accounting period' in refused.json()['detail']
    # A journal date the caller chooses is checked the same way.
    august = scanned(connect, ids, number='RCPT-0801')
    refused = post(august, ids['admin'], paidFromAccountId=account(ids, '1000'), journalDate='2026-09-30')
    assert refused.status_code == 409 and 'closed' in refused.json()['detail']
    assert journal_count(connect, ids['tenant']) == 0
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s AND action='erp.scanned_posted'",
                          (ids['tenant'],)).fetchone()['n'] == 0


def test_paid_from_account_rules(company):
    connect, ids = company
    record = scanned(connect, ids)
    for body, words in (({}, 'paid from'),
                        ({'paidFromAccountId': account(ids, '2000')}, 'payable'),           # accounts payable
                        ({'paidFromAccountId': account(ids, '1100')}, 'receivable'),        # a control account
                        ({'paidFromAccountId': account(ids, '1140')}, 'tax input'),         # the input-tax account
                        ({'paidFromAccountId': account(ids, '4000')}, 'asset or liability'),  # income
                        ({'paidFromAccountId': account(ids, '5000')}, 'asset or liability'),  # expense
                        ({'paidFromAccountId': str(ids['other_cash'])}, 'paid-from account'),  # another company's
                        ({'paidFromAccountId': 'not-a-uuid'}, 'paid-from account'),
                        ({'paidFromAccountId': account(ids, '1000'), 'accountId': account(ids, '1000')}, 'differ')):
        refused = post(record, ids['admin'], **body)
        assert refused.status_code == 422, (body, refused.text)
        assert words in refused.json()['detail'].lower(), (body, refused.text)
    # When the company names another payable account, that one is refused instead, whatever its code.
    with connect() as db:
        db.execute("INSERT INTO erp_posting_accounts(tenant_id,purpose,account_id) VALUES (%s,'payable',%s)",
                   (ids['tenant'], ids['accounts']['2100']))
    refused = post(record, ids['admin'], paidFromAccountId=account(ids, '2100'))
    assert refused.status_code == 422 and 'payable' in refused.json()['detail']
    with connect() as db:
        db.execute("UPDATE ledger_accounts SET is_active=false WHERE id=%s", (ids['accounts']['1000'],))
    assert post(record, ids['admin'], paidFromAccountId=account(ids, '1000')).status_code == 422
    assert journal_count(connect, ids['tenant']) == 0
    # A liability that is not a control account (a company credit card) is accepted.
    posted = ok(post(record, ids['admin'], paidFromAccountId=account(ids, '2200')))
    assert shape(connect, posted['id']) == [('5000', Decimal('21.20'), 0), ('2200', 0, Decimal('21.20'))]


def test_what_else_blocks_a_receipt(company):
    connect, ids = company
    cash = {'paidFromAccountId': account(ids, '1000')}
    foreign = scanned(connect, ids, number='RCPT-USD', currency='USD')
    assert post(foreign, ids['admin'], **cash).status_code == 409
    sales = scanned(connect, ids, number='OR-0001', category='accounts_receivable')
    assert post(sales, ids['admin'], **cash).status_code == 409
    zero = scanned(connect, ids, number='RCPT-ZERO', total='0.00')
    assert post(zero, ids['admin'], **cash).status_code == 422
    # Only a local admin posts, as for bills.
    assert post(scanned(connect, ids, number='RCPT-ACC'), ids['accountant'], **cash).status_code == 403
    # The paid-from field means nothing for a bill, so it is refused rather than ignored.
    bill = scanned(connect, ids, kind='bill', number='INV-1', total='50.00')
    refused = post(bill, ids['admin'], **cash)
    assert refused.status_code == 422 and 'receipts only' in refused.json()['detail']
    # The bulk post sends no paid-from account: the receipt is refused with the reason, the bill still posts.
    receipt = scanned(connect, ids, number='RCPT-BULK')
    results = ok(call('POST', '/api/erp/scanned/post-bulk', ids['admin'], json={'recordIds': [str(receipt), str(bill)]}))
    by_id = {item['recordId']: item for item in results['results']}
    assert not by_id[str(receipt)]['ok'] and 'paid from' in by_id[str(receipt)]['reason']
    assert by_id[str(bill)]['ok']
    assert journal_count(connect, ids['tenant']) == 1


def test_preview_shows_the_journal_and_its_hash_guards_the_post(company):
    connect, ids = company
    record = scanned(connect, ids, total='106.00', tax='6.00')
    bare = ok(call('GET', f'/api/erp/scanned/{record}/post-preview', ids['accountant']))
    assert bare['lines'] == [] and 'paid from' in bare['problem']
    preview = ok(call('GET', f'/api/erp/scanned/{record}/post-preview', ids['accountant'],
                      params={'paidFromAccountId': account(ids, '1010')}))
    assert 'problem' not in preview and preview['balanced'] and not preview['alreadyPosted']
    assert [(line['code'], line['debit'], line['credit']) for line in preview['lines']] == [
        ('5000', '100.00', '0.00'), ('1140', '6.00', '0.00'), ('1010', '0.00', '106.00')]
    changed = post(record, ids['admin'], paidFromAccountId=account(ids, '1000'), expectedPlanHash=preview['planHash'])
    assert changed.status_code == 409 and 'Preview it again' in changed.json()['detail']
    posted = ok(post(record, ids['admin'], paidFromAccountId=account(ids, '1010'), expectedPlanHash=preview['planHash']))
    after = ok(call('GET', f'/api/erp/scanned/{record}/post-preview', ids['accountant']))
    assert after['alreadyPosted'] and after['planHash'] == preview['planHash']
    assert not posted['idempotent']


def test_company_b_cannot_post_or_preview_company_a_receipt(company):
    connect, ids = company
    record = scanned(connect, ids)
    outsider = ids['outsider']
    assert post(record, outsider, paidFromAccountId=str(ids['other_cash'])).status_code == 404
    assert call('GET', f'/api/erp/scanned/{record}/post-preview', outsider,
                params={'paidFromAccountId': str(ids['other_cash'])}).status_code == 404
    results = ok(call('POST', '/api/erp/scanned/post-bulk', outsider, json={'recordIds': [str(record)]}))
    assert not results['results'][0]['ok']
    assert journal_count(connect, ids['tenant']) == 0
    assert journal_count(connect, outsider['tenant_id']) == 0


def test_trial_balance_still_balances_after_receipts(company):
    connect, ids = company
    ok(post(scanned(connect, ids, number='RCPT-T1', total='106.00', tax='6.00'), ids['admin'],
            paidFromAccountId=account(ids, '1010')))
    ok(post(scanned(connect, ids, number='RCPT-T2', total='33.35'), ids['admin'], paidFromAccountId=account(ids, '2200')))
    rows = ok(call('GET', '/api/ledger/trial-balance', ids['admin']))
    debit = sum(Decimal(row['totalDebit']) for row in rows)
    credit = sum(Decimal(row['totalCredit']) for row in rows)
    assert debit == credit == Decimal('139.35')
    by_code = {row['code']: row for row in rows}
    assert '2000' not in by_code  # nothing reached accounts payable
    assert by_code['1010']['netBalance'] == '-106.00' and by_code['2200']['netBalance'] == '-33.35'


# ------------------------------------------------------------------ the company's saved account (AG-05 settings gap)

@pytest.fixture
def settings(company, monkeypatch):
    """Save the account receipts are paid from, as the settings screen does."""
    from services.routes.agents import policy as policy_routes
    connect, ids = company
    monkeypatch.setattr(policy_routes, 'connect', connect)
    return lambda value, user=None: call('PUT', '/api/agents/policy/settings', user or ids['admin'],
                                         json={'settings': {'receiptPaidFromAccountId': value}})


def preview(record, user, **params):
    return ok(call('GET', f'/api/erp/scanned/{record}/post-preview', user, params=params))


def test_the_saved_account_is_used_when_nobody_names_one(company, settings):
    connect, ids = company
    record, second, third = (scanned(connect, ids, number=number) for number in ('RCPT-1', 'RCPT-2', 'RCPT-3'))
    assert 'paid from' in preview(record, ids['admin'])['problem']  # no setting: as before
    assert ok(settings(account(ids, '1010')))['settings']['receiptPaidFromAccountId'] == account(ids, '1010')
    shown = preview(record, ids['admin'])
    assert not shown.get('problem') and [line['code'] for line in shown['lines']] == ['5000', '1010']
    posted = ok(post(record, ids['admin'], expectedPlanHash=shown['planHash']))
    assert shape(connect, posted['id'])[-1] == ('1010', 0, Decimal('21.20'))
    # A person still chooses another account on one receipt.
    posted = ok(post(second, ids['admin'], paidFromAccountId=account(ids, '1000')))
    assert shape(connect, posted['id'])[-1] == ('1000', 0, Decimal('21.20'))
    bulk = ok(call('POST', '/api/erp/scanned/post-bulk', ids['admin'], json={'recordIds': [str(third)]}))['results'][0]
    assert bulk['ok'] and shape(connect, bulk['journalId'])[-1] == ('1010', 0, Decimal('21.20'))
    # Cleared again: the person must choose, as before.
    assert ok(settings(None))['settings']['receiptPaidFromAccountId'] is None
    refused = post(scanned(connect, ids, number='RCPT-4'), ids['admin'])
    assert refused.status_code == 422 and refused.json()['detail'] == 'Choose the account the receipt was paid from.'


def test_the_saved_account_follows_the_same_rule_as_a_chosen_one(company, settings):
    _connect, ids = company
    for value, words in ((account(ids, '2000'), 'payable'), (account(ids, '1100'), 'receivable'),
                         (account(ids, '1140'), 'tax input'), (account(ids, '4000'), 'asset or liability'),
                         (str(ids['other_cash']), 'paid-from account'), (str(uuid4()), 'paid-from account')):
        refused = settings(value)
        assert refused.status_code == 422, refused.text
        detail = refused.json()['detail']
        assert detail['code'] == 'AGENT_POLICY_ACCOUNT_INVALID' and words in detail['message'].lower(), detail
    assert settings('not-a-uuid').json()['detail']['code'] == 'AGENT_POLICY_INVALID'
    assert settings(account(ids, '1000'), ids['accountant']).json()['detail']['code'] == 'AGENT_POLICY_ROLE'


@pytest.mark.parametrize('broken', ['inactive', 'payable'])
def test_a_saved_account_that_became_invalid_is_refused_and_never_replaced(company, settings, broken):
    connect, ids = company
    ok(settings(account(ids, '2200')))
    with connect() as db:
        if broken == 'inactive':
            db.execute('UPDATE ledger_accounts SET is_active=false WHERE id=%s', (ids['accounts']['2200'],))
        else:
            db.execute("INSERT INTO erp_posting_accounts(tenant_id,purpose,account_id) VALUES (%s,'payable',%s)",
                       (ids['tenant'], ids['accounts']['2200']))
    record = scanned(connect, ids)
    refused = post(record, ids['admin'])
    assert refused.status_code == 422 and 'saved in the settings' in refused.json()['detail'], refused.text
    assert preview(record, ids['admin'])['problem'] == refused.json()['detail']
    assert journal_count(connect, ids['tenant']) == 0
    # The old value does not block another setting, and a person can still name an account that works.
    ok(call('PUT', '/api/agents/policy/settings', ids['admin'], json={'settings': {'amountLimit': '900.00'}}))
    posted = ok(post(record, ids['admin'], paidFromAccountId=account(ids, '1000')))
    assert shape(connect, posted['id'])[-1] == ('1000', 0, Decimal('21.20'))


def test_the_saved_account_touches_receipts_only_and_a_blank_choice_is_not_a_choice(company, settings):
    connect, ids = company
    ok(settings(account(ids, '1000')))
    bill = scanned(connect, ids, kind='bill', number='BILL-1')
    posted = ok(post(bill, ids['admin']))
    assert shape(connect, posted['id'])[-1][0] == '2000'  # still owed, never paid from the saved account
    refused = post(scanned(connect, ids), ids['admin'], paidFromAccountId='')
    assert refused.status_code == 422 and refused.json()['detail'] == 'Choose the account the receipt was paid from.'
