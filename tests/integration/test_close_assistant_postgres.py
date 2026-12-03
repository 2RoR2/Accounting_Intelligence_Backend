"""Month-end close assistant on the real KNT books in a disposable loopback PostgreSQL.

KNT is seeded with the AI demo cases and the close demo cases (scripts/seed_close_demo_cases.py). Then the close for
November 2026 is checked as of 2 Dec 2026: the missing documents (an unexplained payment, a cash withdrawal, the
regular Kenyalang bill that did not arrive), the checklist and score, the copy-only request list, read-only reads,
tenant isolation, AI_ASSIST off, the inbox cards, a refused sign-off while checks fail, and a full sign-off on a
second, clean company with its audit trail.
"""
import json
import os
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

import main
from database.schema_compatibility import apply_migrations
from services.admin.demo_company import HEADERS, _remote_destination, issue_tokens
from services.admin.knt_reset import reset
from services.admin.knt_seed import locked_database

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
AS_OF = '2026-12-02'
NOVEMBER = f'/api/close/2026-11?asOf={AS_OF}'


@pytest.fixture(scope='module')
def books(tmp_path_factory):
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires a disposable loopback TEST_DATABASE_URL')
    if _remote_destination(url, os.environ):
        pytest.fail('These tests require a disposable loopback PostgreSQL database')
    tmp = tmp_path_factory.mktemp('close-assistant')
    name = 'test_close_' + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path='/' + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {'DATABASE_URL': target, 'APP_ENV': 'development', 'S3_BUCKET': '', 'DB_POOL_SIZE': '0',
                       'AUTH_SECRET': 'synthetic-auth-secret-for-close-assistant-tests', 'AI_ASSIST': 'on',
                       'DOCUMENT_STORAGE_PATH': str(tmp / 'objects'), 'AI_EXTRACTION': 'off',
                       'CLOSE_REQUEST_WORDING': 'template'}.items():
        patch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / 'database/PostgreSQL Database schema.sql', ROOT / 'database/migrations')
        with locked_database() as connect:
            reset(connect, tmp / 'pack', 'FixtureDemo!2026')
        from services.close import demo_cases as close_cases
        from services.insights import demo_cases as ai_cases
        ai_cases.seed(connect, apply=True, out=lambda _line: None)
        ids = close_cases.seed(connect, apply=True, out=lambda _line: None)
        state = _sessions(connect)
        state.update(connect=connect, ids=ids)
        yield state
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


def _company(db, name, number):
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
        VALUES (%s,%s,%s) RETURNING id""", (name, number, f'owner@{number.lower()}.example.test')).fetchone()['id']
    users = {role: db.execute("""INSERT INTO users(tenant_id,name,email,role,status) VALUES (%s,%s,%s,%s,'active')
        RETURNING *""", (tenant, f'{name} {role}', f'{role}@{number.lower()}.example.test', role)).fetchone()
             for role in ('accountant', 'local_admin')}
    return tenant, users


def _sessions(connect):
    from services.admin.knt_seed import EMAILS
    with connect() as db:
        knt = {role: db.execute('SELECT * FROM users WHERE lower(email)=%s', (email,)).fetchone()
               for role, email in EMAILS.items()}
        _other, others = _company(db, 'Other Workspace Sdn Bhd', 'OTHER-001')
        clean, cleans = _company(db, 'Clean Books Sdn Bhd', 'CLEAN-001')
        period = db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on)
            VALUES (%s,'2026-11','2026-11-01','2026-11-30') RETURNING id""", (clean,)).fetchone()['id']
        accounts = {code: db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,%s,%s,'asset') RETURNING id""", (clean, code, label)).fetchone()['id']
                    for code, label in (('1010', 'Bank - Current Account'), ('1990', 'Suspense Account'))}
    tokens, _ = issue_tokens(knt)
    other_tokens, _ = issue_tokens(others)
    clean_tokens, _ = issue_tokens(cleans)
    return {'tenant': knt['local_admin']['tenant_id'], 'admin': tokens['local_admin'],
            'accountant': tokens['accountant'], 'other': other_tokens['local_admin'],
            'clean': clean, 'clean_admin': clean_tokens['local_admin'], 'clean_user': cleans['local_admin'],
            'clean_period': str(period), 'clean_accounts': accounts, 'knt_admin': knt['local_admin']}


def _client():
    from fastapi.testclient import TestClient
    return TestClient(main.app, base_url='http://127.0.0.1')


def _call(client, token, method, path, body=None):
    return client.request(method, path, headers={**HEADERS, 'Cookie': f'{main.ACCESS}={token}'}, json=body)


def _get(client, token, path):
    response = _call(client, token, 'GET', path)
    assert response.status_code == 200, response.text[:400]
    return response.json()


def _audit(connect, tenant, action):
    with connect() as db:
        return db.execute('SELECT * FROM audit_logs WHERE tenant_id=%s AND action=%s ORDER BY created_at',
                          (tenant, action)).fetchall()


def _period_status(connect, tenant, code='2026-11'):
    with connect() as db:
        return db.execute('SELECT status FROM accounting_periods WHERE tenant_id=%s AND period_code=%s',
                          (tenant, code)).fetchone()['status']


def test_november_missing_documents_explain_themselves(books):
    with closing(_client()) as client:
        close = _get(client, books['admin'], NOVEMBER)
    assert close['period']['label'] == 'November 2026' and close['period']['source'] == 'accounting_period'
    items = {entry['kind']: entry for entry in close['missingDocuments']['items']}
    assert set(items) == {'bank_payment', 'cash_withdrawal', 'recurring_bill'}
    recurring = items['recurring_bill']
    assert recurring['reason'] == ('Kenyalang Cleaning Services billed 3 of the last 3 months (Aug, Sep, Oct) around '
                                   'the 24th, about RM 460.00; nothing for November yet.')
    assert len(recurring['evidence']) == 3 and all(e['href'].startswith('documents/') for e in recurring['evidence'])
    payment = items['bank_payment']
    assert payment['severity'] == 'high' and payment['amount'] == '1850.00'
    assert 'BORNEO OFFICE FURNITURE' in payment['reason'] and payment['need'].startswith('the bill')
    cash = items['cash_withdrawal']
    assert cash['amount'] == '300.00' and cash['need'] == 'receipts for what the cash was spent on'
    # Bank payments that an open bill of the same amount explains (Seladah BL-0090, Hup Seng) are matching jobs.
    assert not any('SELADAH' in entry['payee'] or 'HUP SENG' in entry['payee'] for entry in items.values())


def test_request_list_is_copy_only_and_one_line_per_item(books):
    with closing(_client()) as client:
        close = _get(client, books['admin'], NOVEMBER)
    request = close['requestList']
    assert request['count'] == 3 and request['wording'] == 'template' and 'does not send' in request['note']
    assert request['lines'] == [
        'around 24 Nov 2026 · about RM 460.00 · Kenyalang Cleaning Services · the November bill',
        '25 Nov 2026 · RM 300.00 · ATM CASH WITHDRAWAL KCH WATERFRONT · receipts for what the cash was spent on',
        '26 Nov 2026 · RM 1,850.00 · IBG TRF BORNEO OFFICE FURNITURE · the bill, invoice or receipt for this payment']
    assert request['body'].startswith('Hi Ketapang Nibong Trading Sdn. Bhd. team,')
    assert request['subject'] == 'Documents needed to close November 2026'


def test_checklist_score_and_blocking_checks(books):
    with closing(_client()) as client:
        close = _get(client, books['admin'], NOVEMBER)
    checks = {c['key']: c for c in close['checks']}
    assert list(checks) == ['documents_reviewed', 'records_posted', 'bank_matched', 'reconciliation_done',
                            'bank_cash_positive', 'contact_balances', 'suspense_empty', 'recurring_present',
                            'fraud_explained']
    statuses = {key: c['status'] for key, c in checks.items()}
    assert statuses == {'documents_reviewed': 'fail', 'records_posted': 'fail', 'bank_matched': 'fail',
                        'reconciliation_done': 'fail', 'bank_cash_positive': 'pass', 'contact_balances': 'pass',
                        'suspense_empty': 'pass', 'recurring_present': 'fail', 'fraud_explained': 'fail'}
    assert close['score']['label'] == '3 of 9 checks pass' and close['ready'] is False
    assert set(close['score']['blockingFailures']) == {'documents_reviewed', 'records_posted', 'bank_matched',
                                                       'reconciliation_done', 'fraud_explained'}
    assert checks['recurring_present']['blocking'] is False and checks['contact_balances']['blocking'] is False
    for check in checks.values():
        assert (check['fix'] is None) == (check['status'] == 'pass'), check
    assert checks['bank_matched']['fix']['path'].startswith('reconciliation?status=unmatched&period=')
    assert '9901' in checks['reconciliation_done']['detail'] and '000026119901' not in json.dumps(close)
    assert close['signOff']['allowed'] is False and close['signOff']['history'] == []


def test_reads_write_nothing_and_accountants_can_read(books):
    connect = books['connect']
    with connect() as db:
        before = db.execute('SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s', (books['tenant'],)).fetchone()
    with closing(_client()) as client:
        accountant = _get(client, books['accountant'], NOVEMBER)
        suggested = _get(client, books['admin'], f'/api/close?asOf={AS_OF}')
        assert _call(client, books['admin'], 'GET', '/api/close/2026-13').status_code == 404
        assert _call(client, books['admin'], 'GET', "/api/close/x'y").status_code == 422
    with connect() as db:
        after = db.execute('SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s', (books['tenant'],)).fetchone()
    assert before['n'] == after['n']
    assert accountant['score']['label'] == '3 of 9 checks pass'
    assert 'local admin' in accountant['signOff']['reason']
    assert suggested['period']['code'] == '2026-11'  # the latest open period that has ended by 2 Dec
    assert [p['code'] for p in suggested['periods']] == ['2026-11', '2026-10', '2026-09']


def test_sign_off_is_refused_while_blocking_checks_fail(books):
    connect = books['connect']
    with closing(_client()) as client:
        as_accountant = _call(client, books['accountant'], 'POST', '/api/close/2026-11/sign-off', {})
        refused = _call(client, books['admin'], 'POST', '/api/close/2026-11/sign-off', {'note': 'Try anyway'})
    assert as_accountant.status_code == 403
    assert refused.status_code == 409, refused.text
    detail = refused.json()['detail']
    assert detail['code'] == 'CLOSE_BLOCKED' and 'bank_matched' in detail['failing']
    assert 'Every bank line matched' in detail['message']
    assert _period_status(connect, books['tenant']) == 'open'
    assert _audit(connect, books['tenant'], 'close.signed_off') == []
    assert _audit(connect, books['tenant'], 'ledger.period_closed') == []


def test_another_company_sees_nothing_of_knt(books):
    connect = books['connect']
    with closing(_client()) as client:
        other = _get(client, books['other'], NOVEMBER)
        signed = _call(client, books['other'], 'POST', '/api/close/2026-11/sign-off', {})
    assert other['period']['source'] == 'calendar_month' and other['period']['periodId'] is None
    assert other['missingDocuments']['count'] == 0 and other['requestList']['count'] == 0
    text = json.dumps(other)
    assert 'Kenyalang' not in text and 'BORNEO' not in text and 'Ketapang' not in text
    assert signed.status_code == 409 and signed.json()['detail']['code'] == 'CLOSE_NO_PERIOD'
    assert _period_status(connect, books['tenant']) == 'open'


def test_ai_assist_off_keeps_the_deterministic_checklist(books, monkeypatch):
    monkeypatch.setenv('AI_ASSIST', 'off')
    with closing(_client()) as client:
        close = _get(client, books['admin'], NOVEMBER)
    checks = {c['key']: c['status'] for c in close['checks']}
    assert checks['recurring_present'] == 'off' and checks['fraud_explained'] == 'off'
    assert close['aiAssist'] is False and close['score']['label'] == '3 of 7 checks pass'
    assert {entry['kind'] for entry in close['missingDocuments']['items']} == {'bank_payment', 'cash_withdrawal'}


def test_inbox_shows_the_missing_documents_card_with_the_request_list(books):
    from services.insights import inbox
    with books['connect']() as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        feed = inbox.build_inbox(db, books['knt_admin'], today=date(2026, 12, 2))
    [card] = [entry for entry in feed['items'] if entry['kind'] == 'CLOSE_MISSING_DOCS']
    assert card['title'] == 'November 2026 close: 3 documents to ask the client for'
    assert card['severity'] == 'high' and card['draft']['body'].count('\n1. ') == 1
    assert card['actions'][0]['method'] == 'COPY' and card['actions'][1]['path'] == 'close?period=2026-11'
    assert not any(entry['kind'] == 'CLOSE_READY' for entry in feed['items'])
    assert any(entry['kind'] == 'CLOSE_BLOCKER' for entry in feed['items'])  # November still has blocking checks


def _journal(connect, books, key, debit_code, credit_code, amount):
    accounts = books['clean_accounts']
    with connect() as db:
        journal = db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,
                journal_date,description,status,posted_by,posted_at)
            VALUES (%s,%s,%s,'manual','2026-11-15','Close test journal','posted',%s,now()) RETURNING id""",
                             (books['clean'], books['clean_period'], key, books['clean_user']['id'])).fetchone()['id']
        for number, (code, debit, credit) in enumerate(((debit_code, amount, 0), (credit_code, 0, amount)), start=1):
            db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,description,debit,credit)
                VALUES (%s,%s,%s,%s,'Close test line',%s,%s)""",
                       (books['clean'], journal, accounts[code], number, debit, credit))


def _post_into_closed_period_is_refused(books):
    from fastapi import HTTPException

    from services.routes.accounting.routes import JournalInput, record_journal
    accounts = books['clean_accounts']
    data = JournalInput(periodId=books['clean_period'], idempotencyKey='close-test-after', sourceType='manual',
                        journalDate=date(2026, 11, 20), description='After close',
                        lines=[{'accountId': str(accounts['1010']), 'debit': 1, 'credit': 0},
                               {'accountId': str(accounts['1990']), 'debit': 0, 'credit': 1}])
    with pytest.raises(HTTPException) as error, books['connect']() as db:
        record_journal(db, books['clean_user'], data)
    assert error.value.status_code == 409


def test_sign_off_closes_a_ready_period_and_keeps_the_audit_trail(books):
    from services.insights import inbox
    connect = books['connect']
    _journal(connect, books, 'close-test-1', '1990', '1010', 100)  # suspense debit, bank credit: bank below zero
    with closing(_client()) as client:
        blocked = _call(client, books['clean_admin'], 'POST', '/api/close/2026-11/sign-off', {})
        assert blocked.status_code == 409
        assert set(blocked.json()['detail']['failing']) == {'bank_cash_positive', 'suspense_empty'}
        _journal(connect, books, 'close-test-2', '1010', '1990', 100)  # moved back: both accounts at zero
        ready = _get(client, books['clean_admin'], NOVEMBER)
        assert ready['score']['label'] == '9 of 9 checks pass' and ready['signOff']['allowed'] is True
        with connect() as db:
            feed = inbox.build_inbox(db, books['clean_user'], today=date(2026, 12, 2))
        assert [entry['title'] for entry in feed['items'] if entry['kind'] == 'CLOSE_READY'] == [
            'November 2026 is ready to sign off · 9 of 9 checks pass']
        signed = _call(client, books['clean_admin'], 'POST', '/api/close/2026-11/sign-off',
                       {'note': 'Reviewed with the client'})
        assert signed.status_code == 200, signed.text
        again = _call(client, books['clean_admin'], 'POST', '/api/close/2026-11/sign-off', {})
        after = _get(client, books['clean_admin'], NOVEMBER)
    body = signed.json()
    assert body['closed'] is True and body['period']['status'] == 'closed'
    assert body['score']['label'] == '9 of 9 checks pass'
    assert again.status_code == 409 and again.json()['detail']['code'] == 'CLOSE_ALREADY_CLOSED'
    assert _period_status(connect, books['clean']) == 'closed'
    [signed_row] = _audit(connect, books['clean'], 'close.signed_off')
    snapshot = json.loads(signed_row['details'])
    assert signed_row['resource'] == books['clean_period'] and signed_row['role'] == 'local_admin'
    assert snapshot['score']['label'] == '9 of 9 checks pass' and snapshot['note'] == 'Reviewed with the client'
    assert {c['key'] for c in snapshot['checks']} >= {'bank_matched', 'fraud_explained'}
    [closed_row] = _audit(connect, books['clean'], 'ledger.period_closed')
    assert json.loads(closed_row['details'])['reason'] == 'Reviewed with the client'
    assert [h['action'] for h in after['signOff']['history']] == ['signed_off', 'closed']
    assert after['signOff']['allowed'] is False and 'already closed' in after['signOff']['reason']
    _post_into_closed_period_is_refused(books)  # the ledger's existing lock
    assert _period_status(connect, books['tenant']) == 'open'  # KNT's November is untouched
