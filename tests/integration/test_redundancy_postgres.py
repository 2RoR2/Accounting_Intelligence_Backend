"""Audit 29 Nov (#7, R1): one "owed" figure and one month-end close status, on the real KNT books.

KNT is seeded with the AI demo cases and the close demo cases in a disposable loopback PostgreSQL. Then:

* #7: the Dashboard (home summary), the Business summary and Insights return the same primary receivables and payables
  figure (the posted control account, as on the balance sheet), with the same basis text, and the difference from the
  open items is explained, never hidden.
* R1: the Dashboard close line, the AI Inbox close cards and the close page carry the same period, score and blocking
  checks; the old card that counted the current month's steps is gone.
"""
import os
import re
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


@pytest.fixture(scope='module')
def books(tmp_path_factory):
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires a disposable loopback TEST_DATABASE_URL')
    if _remote_destination(url, os.environ):
        pytest.fail('These tests require a disposable loopback PostgreSQL database')
    tmp = tmp_path_factory.mktemp('redundancy')
    name = 'test_redundancy_' + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path='/' + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {'DATABASE_URL': target, 'APP_ENV': 'development', 'S3_BUCKET': '', 'DB_POOL_SIZE': '0',
                       'AUTH_SECRET': 'synthetic-auth-secret-for-redundancy-tests', 'AI_ASSIST': 'on',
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
        close_cases.seed(connect, apply=True, out=lambda _line: None)
        from services.admin.knt_seed import EMAILS
        with connect() as db:
            users = {role: db.execute('SELECT * FROM users WHERE lower(email)=%s', (email,)).fetchone()
                     for role, email in EMAILS.items()}
        tokens, _ = issue_tokens(users)
        yield {'connect': connect, 'tokens': tokens, 'users': users}
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


def _get(client, token, path):
    response = client.get(path, headers={**HEADERS, 'Cookie': f'{main.ACCESS}={token}'})
    assert response.status_code == 200, response.text[:400]
    return response.json()


def _reads(books, role='accountant'):
    from fastapi.testclient import TestClient
    token = books['tokens'][role]
    with closing(TestClient(main.app, base_url='http://127.0.0.1')) as client:
        return {'home': _get(client, token, '/api/home/summary'),
                'summary': _get(client, token, '/api/reports/business-summary'),
                'insights': _get(client, token, '/api/insights/overview'),
                'inbox': _get(client, token, '/api/inbox'),
                'close': _get(client, token, '/api/close')}


@pytest.fixture(scope='module')
def reads(books):
    return _reads(books)


@pytest.mark.parametrize('side', ['receivables', 'payables'])
def test_dashboard_business_summary_and_insights_show_one_owed_figure(reads, side):
    home = reads['home']['owed'][side]
    summary = reads['summary']['today']['position'][side]
    insights = reads['insights']['owed'][side]
    assert reads['home']['owed']['available'] is True
    assert home['total'] == summary['total'] == insights['total'], (home['total'], summary['total'], insights['total'])
    assert home['basis'] == summary['basis'] == insights['basis']
    assert home['definition'] == summary['definition'] == insights['definition'] == 'posted_control_account'
    assert home['overdue'] == summary['overdue'] == insights['overdue']
    assert home['asOf'] == reads['home']['asOf']


@pytest.mark.parametrize('side', ['receivables', 'payables'])
def test_the_primary_figure_is_the_balance_sheet_control_account_and_the_difference_is_explained(books, reads, side):
    from services.routes.reporting import financial, owed
    figure = reads['home']['owed'][side]
    tenant = books['users']['accountant']['tenant_id']
    as_of = date.fromisoformat(figure['asOf'])
    with books['connect']() as db:
        balances = owed.account_balances(db, tenant, as_of)
        control = owed.control_balance(db, tenant, balances, side)
        ageing = financial._ageing(db, tenant, as_of, side)
    assert f'{control:.2f}' == figure['total']
    assert f'{ageing["totals"]["total"]:.2f}' == figure['openItems']
    # Open items = posted balance + approved-but-unposted + on account, to the cent.
    parts = [float(figure[key]) for key in ('total', 'unposted', 'onAccount')]
    assert round(sum(parts), 2) == float(figure['openItems'])
    if figure['unallocated'] != '0.00':
        assert figure['note'] and figure['note'].startswith('Open ')
    else:
        assert figure['note'] is None


def test_the_30_day_slice_is_a_different_figure_from_the_primary_one(reads):
    """The audit's Insights figure (RM 69,469.03) was the 30-day horizon; it stays, labelled, beside the primary one."""
    receivables = reads['insights']['owed']['receivables']
    thirty = next(h for h in reads['insights']['forecast']['horizons'] if h['days'] == 30)
    assert float(thirty['receivablesDue']) <= float(receivables['openItems'])
    assert 'Posted balance' in receivables['basis'] and 'past their due date' in receivables['overdueBasis']


def test_dashboard_close_line_inbox_cards_and_close_page_agree(reads):
    line = reads['home']['close']
    page = reads['close']
    assert line['available'] is True
    assert line['period']['code'] == page['period']['code'] == page['status']['period']['code']
    assert (line['passed'], line['total']) == (page['score']['passed'], page['score']['total'])
    assert line['blocking'] == len(page['score']['blockingFailures'])
    assert line['headline'] == page['status']['headline']
    assert line['link'] == {'page': 'close', 'query': f'period={page["period"]["code"]}'}
    cards = [item for item in reads['inbox']['items'] if item['kind'].startswith('CLOSE')]
    assert cards, 'the KNT close demo cases leave close cards in the inbox'
    for card in cards:
        assert card['close']['period']['code'] == line['period']['code']
        assert card['close']['scoreLabel'] == page['score']['label']
    blockers = [card for card in cards if card['kind'] == 'CLOSE_BLOCKER']
    if line['blocking']:
        [blocker] = blockers
        assert blocker['title'] == line['headline']
        assert blocker['actions'][-1]['path'] == f'close?period={line["period"]["code"]}'
        assert len(blocker['evidence']) == line['blocking']
    else:
        assert not blockers


def test_old_step_count_card_is_gone(reads):
    """Before R1 the inbox had a card titled '2026-11 close: 7 documents still to review, …' for the current month."""
    titles = [item['title'] for item in reads['inbox']['items']]
    assert not [title for title in titles if re.match(r'^\d{4}-\d{2} close:', title)], titles


def test_a_scanned_bill_without_an_invoice_number_lists_and_searches_by_its_bill_number(books):
    """Found uploading a scanned utility bill on 30 Nov: Purchases › Bills (the bill list since R5) showed it as
    "REC-10020" although its bill number was read and saved as the reference number. KNT's seeded utility bills
    (UB-2609-01, …) have the same shape and showed as REC-10002, … too."""
    from fastapi.testclient import TestClient
    tenant = books['users']['accountant']['tenant_id']
    with books['connect']() as db:
        bills = db.execute("""SELECT r.id,r.reference_number FROM standardised_records r JOIN documents d ON d.id=r.document_id
            WHERE r.tenant_id=%s AND r.is_current AND r.validation_status='passed' AND r.category='accounts_payable'
                AND d.kind='bill' AND d.excluded_at IS NULL AND COALESCE(BTRIM(r.invoice_number),'')=''
                AND r.reference_number IS NOT NULL ORDER BY r.created_at""", (tenant,)).fetchall()
    assert bills, 'KNT seeds scanned utility bills that carry only a reference number'
    with closing(TestClient(main.app, base_url='http://127.0.0.1')) as client:
        listed = _get(client, books['tokens']['accountant'], '/api/erp/documents/bill?source=scanned&pageSize=100')
        numbers = {item['id']: item['number'] for item in listed['items']}
        for bill in bills:
            assert numbers[str(bill['id'])] == bill['reference_number']
        found = _get(client, books['tokens']['accountant'],
                     f'/api/erp/documents/bill?source=scanned&search={bills[0]["reference_number"]}')
    assert str(bills[0]['id']) in [item['id'] for item in found['items']]


def test_home_summary_survives_a_failing_close_check(books, monkeypatch):
    from services.close import service

    def broken(*_args, **_kwargs):
        raise RuntimeError('synthetic failure')
    monkeypatch.setattr(service, 'close_status', broken)
    home = _reads(books)['home']
    assert home['close']['available'] is False and home['close']['link']['page'] == 'close'
    assert home['owed']['available'] is True
