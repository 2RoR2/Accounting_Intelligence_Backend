"""Senior review on the real KNT books in a disposable loopback PostgreSQL.

The clean KNT books are reviewed first (few, low findings). Then the senior review demo cases are posted through the
API (services/anomalies/demo_cases.py) and each check, the decision audit, the AI Inbox entry, read-only behaviour,
tenant isolation and the AI_ASSIST switch are checked.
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
from services.anomalies import demo_cases
from services.insights import demo_cases as ai_cases
from services.insights import inbox as ai_inbox

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
PERIOD = '2026-11'
LIST = f'/api/review/anomalies?period={PERIOD}'


@pytest.fixture(scope='module')
def books(tmp_path_factory):
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires a disposable loopback TEST_DATABASE_URL')
    if _remote_destination(url, os.environ):
        pytest.fail('These tests require a disposable loopback PostgreSQL database')
    tmp = tmp_path_factory.mktemp('senior-review')
    name = 'test_senior_review_' + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path='/' + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {'DATABASE_URL': target, 'APP_ENV': 'development', 'S3_BUCKET': '', 'DB_POOL_SIZE': '0',
                       'AUTH_SECRET': 'synthetic-auth-secret-for-senior-review-tests', 'AI_ASSIST': 'on',
                       'DOCUMENT_STORAGE_PATH': str(tmp / 'objects'), 'AI_EXTRACTION': 'off'}.items():
        patch.setenv(key, value)
    # The inbox reviews the month of the company's today, and these books are for November 2026: keep today in it.
    patch.setattr(ai_inbox, 'company_today', lambda db, tenant_id: date(2026, 11, 28))
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / 'database/PostgreSQL Database schema.sql', ROOT / 'database/migrations')
        with locked_database() as connect:
            reset(connect, tmp / 'pack', 'FixtureDemo!2026')
        state = _sessions(connect)
        with closing(_client()) as client:
            state['clean'] = _get(client, state['admin'], LIST)
        with connect() as db:
            tenant, users = ai_cases.company_and_users(db)
        state['ids'] = demo_cases.seed(connect, tenant, users, apply=True, out=lambda _line: None)
        state['connect'] = connect
        yield state
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


def _sessions(connect):
    from services.admin.knt_seed import EMAILS
    with connect() as db:
        knt = {role: db.execute('SELECT * FROM users WHERE lower(email)=%s', (email,)).fetchone()
               for role, email in EMAILS.items()}
        other = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
            VALUES ('Other Review Workspace Sdn Bhd','OTHER-SR-001','owner@other-sr.example.test') RETURNING id""").fetchone()['id']
        others = {role: db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
            VALUES (%s,%s,%s,%s,'active') RETURNING *""", (other, f'Other {role}', f'{role}@other-sr.example.test', role)
                                   ).fetchone() for role in ('accountant', 'local_admin')}
    tokens, _ = issue_tokens(knt)
    other_tokens, _ = issue_tokens(others)
    return {'tenant': knt['local_admin']['tenant_id'], 'admin': tokens['local_admin'],
            'accountant': tokens['accountant'], 'other': other_tokens['local_admin']}


def _client():
    from fastapi.testclient import TestClient
    return TestClient(main.app, base_url='http://127.0.0.1')


def _call(client, token, method, path, body=None):
    headers = {**HEADERS, 'Cookie': f'{main.ACCESS}={token}'}
    return client.request(method, path, headers=headers, json=body)


def _get(client, token, path):
    response = _call(client, token, 'GET', path)
    assert response.status_code == 200, response.text[:400]
    return response.json()


def _by_check(report):
    found = {}
    for item in report['findings']:
        found.setdefault(item['check'], []).append(item)
    return found


def _counts(connect, tenant):
    with connect() as db:
        return {table: db.execute(f'SELECT count(*) AS n FROM {table} WHERE tenant_id=%s', (tenant,)).fetchone()['n']
                for table in ('audit_logs', 'journal_headers', 'erp_document_headers', 'settlement_allocations')}


def test_clean_knt_books_raise_only_a_few_low_findings(books):
    clean = books['clean']
    assert clean['period']['code'] == PERIOD
    assert all(item['severity'] == 'low' for item in clean['findings']), [f['title'] for f in clean['findings']]
    assert clean['count'] <= 3


def test_every_check_fires_on_the_demo_cases(books):
    with closing(_client()) as client:
        report = _get(client, books['admin'], LIST)
    found = _by_check(report)
    assert set(found) == {'SR-AMOUNT', 'SR-ACCOUNT', 'SR-ROUND', 'SR-DATE', 'SR-BALANCE', 'SR-DUP-PAY', 'SR-MANUAL'}
    [amount] = found['SR-AMOUNT']
    assert amount['record']['number'] == 'SPK-1117' and amount['comparison']['usual'] == '1110.60'
    assert amount['comparison']['outOf'] == 6 and amount['record']['href'].startswith('purchases/')
    [account] = found['SR-ACCOUNT']
    assert account['record']['number'] == 'SPK-1119' and '7 of their last 7' in account['reason']
    [payment] = found['SR-DUP-PAY']
    assert payment['severity'] == 'high' and payment['comparison']['days'] == 6
    [balance] = found['SR-BALANCE']
    assert balance['record']['party'] == demo_cases.CUSTOMER and balance['comparison']['balance'] == '-500.00'
    [manual] = found['SR-MANUAL']
    assert manual['record']['number'] == 'JV-AID-1127'
    [round_] = found['SR-ROUND']
    assert round_['record']['number'] == 'TA-2611-04'
    assert report['findings'][0]['severity'] == 'high'
    assert {c['code']: c['count'] for c in report['checks']}['SR-AMOUNT'] == 1


def test_get_is_read_only(books):
    before = _counts(books['connect'], books['tenant'])
    with closing(_client()) as client:
        _get(client, books['admin'], LIST)
        _get(client, books['accountant'], '/api/review/anomalies')
        _get(client, books['admin'], '/api/inbox')
    assert _counts(books['connect'], books['tenant']) == before


def test_senior_review_findings_appear_in_the_ai_inbox(books):
    with closing(_client()) as client:
        inbox = _get(client, books['admin'], '/api/inbox')['items']
    senior = [item for item in inbox if item['kind'] == 'SENIOR_REVIEW']
    assert len(senior) >= 7
    entry = next(item for item in senior if item['review']['check'] == 'SR-AMOUNT')
    assert entry['title'].startswith('Senior review · ')
    assert [a['label'] for a in entry['actions']] == ['Open record', 'Looks fine', 'Needs follow-up']
    assert entry['review']['comparison']['type'] == 'amount'


def test_decisions_are_audited_and_change_the_inbox(books):
    with closing(_client()) as client:
        report = _get(client, books['admin'], LIST)
        fine = _by_check(report)['SR-ROUND'][0]
        follow = _by_check(report)['SR-MANUAL'][0]
        before = _counts(books['connect'], books['tenant'])
        done = _call(client, books['accountant'], 'POST', f"/api/review/anomalies/{fine['id']}/decision",
                     {'decision': 'looks_fine', 'note': 'Fixed fee in the engagement letter', 'period': PERIOD})
        assert done.status_code == 200, done.text
        assert done.json()['label'] == 'Looks fine' and 'accountant' in done.json()['by']
        later = _call(client, books['admin'], 'POST', f"/api/review/anomalies/{follow['id']}/decision",
                      {'decision': 'needs_follow_up', 'period': PERIOD})
        assert later.status_code == 200, later.text
        after = _counts(books['connect'], books['tenant'])
        assert after == {**before, 'audit_logs': before['audit_logs'] + 2}
        report = _get(client, books['admin'], LIST)
        decided = {item['id']: item['decision'] for item in report['findings']}
        assert decided[fine['id']]['decision'] == 'looks_fine'
        assert decided[fine['id']]['note'] == 'Fixed fee in the engagement letter'
        assert decided[follow['id']]['decision'] == 'needs_follow_up'
        inbox = {item['id']: item for item in _get(client, books['admin'], '/api/inbox')['items']}
    assert fine['id'] not in inbox
    assert inbox[follow['id']]['review']['decision']['decision'] == 'needs_follow_up'
    with books['connect']() as db:
        row = db.execute("""SELECT user_name,role,details FROM audit_logs WHERE tenant_id=%s
            AND action='SENIOR_REVIEW_DECISION' AND resource=%s""", (books['tenant'], fine['id'])).fetchone()
    details = json.loads(row['details'])
    assert row['role'] == 'accountant' and details['decision'] == 'looks_fine' and details['check'] == 'SR-ROUND'
    assert details['period'] == PERIOD and details['record'].startswith('purchases/')


def test_bad_decisions_are_refused(books):
    with closing(_client()) as client:
        report = _get(client, books['admin'], LIST)
        some = report['findings'][0]['id']
        assert _call(client, books['admin'], 'POST', '/api/review/anomalies/not-an-id/decision',
                     {'decision': 'looks_fine'}).status_code == 422
        assert _call(client, books['admin'], 'POST', f'/api/review/anomalies/{some}/decision',
                     {'decision': 'approve'}).status_code == 422
        assert _call(client, books['admin'], 'POST', '/api/review/anomalies/' + 'a' * 20 + '/decision',
                     {'decision': 'looks_fine', 'period': PERIOD}).status_code == 404
        assert _call(client, books['admin'], 'GET', '/api/review/anomalies?period=Nov').status_code == 422


def test_another_company_sees_nothing_and_cannot_decide(books):
    before = _counts(books['connect'], books['tenant'])
    with closing(_client()) as client:
        mine = _get(client, books['admin'], LIST)
        theirs = _get(client, books['other'], LIST)
        assert theirs['count'] == 0 and theirs['findings'] == []
        target = mine['findings'][0]['id']
        refused = _call(client, books['other'], 'POST', f'/api/review/anomalies/{target}/decision',
                        {'decision': 'looks_fine', 'period': PERIOD})
        assert refused.status_code == 404
        assert not [item for item in _get(client, books['other'], '/api/inbox')['items']
                    if item['kind'] == 'SENIOR_REVIEW']
    assert _counts(books['connect'], books['tenant']) == before


def test_ai_assist_off_hides_both_endpoints(books, monkeypatch):
    monkeypatch.setenv('AI_ASSIST', 'off')
    with closing(_client()) as client:
        listed = _call(client, books['admin'], 'GET', LIST)
        decided = _call(client, books['admin'], 'POST', '/api/review/anomalies/' + 'a' * 20 + '/decision', {})
    assert listed.status_code == 404 and decided.status_code == 404
    assert listed.json()['detail']['code'] == 'AI_ASSIST_OFF' and decided.json()['detail']['code'] == 'AI_ASSIST_OFF'
