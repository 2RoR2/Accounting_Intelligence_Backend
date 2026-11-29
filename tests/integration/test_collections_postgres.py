"""Collections assistant on the real schema, through the real routes on a disposable loopback database.

Covers the ranking (amount x age), netting of part-payments and unapplied credits, the reminder stages, copy-only drafts
with the template when AI_ASSIST is off, number binding (a model can never write a figure), the follow-up log in
audit_logs, broken promises in the AI Inbox, batch statements and tenant isolation. Skipped without TEST_DATABASE_URL.
"""
import io
import json
import zipfile
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from openpyxl import load_workbook

from tests.integration.test_erp_documents_postgres import call, company, database, ok  # noqa: F401
from services.collections import config, inbox as collections_inbox, positions, reminders  # after main (above)
from services.routes.collections import routes as collections_routes

pytestmark = pytest.mark.runtime_defaults
AS_OF = date(2026, 10, 1)


@pytest.fixture
def books(company, monkeypatch):
    connect, ids = company
    monkeypatch.delenv('AI_ASSIST', raising=False)
    reminders.clear_cache()
    with patch.object(collections_routes, 'connect', side_effect=connect), \
            patch.object(collections_routes, 'company_today', return_value=date(2026, 8, 26)):
        yield connect, ids


def _doc(admin, kind, body, status=201):
    return ok(call('POST', f'/api/erp/documents/{kind}', admin, json={'status': 'ready', **body}), status)


def _lines(amount):
    return [{'description': 'Goods', 'unitPrice': amount}]


def _customer(connect, ids, name, email=None, phone=None):
    with connect() as db:
        return str(db.execute("INSERT INTO customers(tenant_id,customer_name,email,phone) VALUES (%s,%s,%s,%s) RETURNING id",
                              (ids['tenant'], name, email, phone)).fetchone()['id'])


def _setup(connect, ids):
    """Kedai: 1000 due 17 Aug, credit note 200 and part payment 300 applied, 50 paid on account -> 450 net, oldest
    45 days at 1 Oct. Bina: 1500 due 20 Sep -> 11 days. Cahaya: 700 not due until 15 Oct."""
    admin = ids['admin']
    kedai = str(ids['customer'])
    with connect() as db:
        db.execute("UPDATE customers SET email='ap@kedai.test', phone='+60123456789' WHERE id=%s", (kedai,))
    bina = _customer(connect, ids, 'Bina Jaya Sdn Bhd', email='finance@bina.test')
    cahaya = _customer(connect, ids, 'Cahaya Timur Enterprise')
    a = _doc(admin, 'invoice', {'contactId': kedai, 'documentDate': '2026-08-03', 'dueDate': '2026-08-17',
                                'lines': _lines('1000.00')})
    _doc(admin, 'credit-note', {'contactId': kedai, 'documentDate': '2026-08-12', 'referenceNo': a['number'],
                                'lines': _lines('200.00'),
                                'allocations': [{'targetId': a['id'], 'source': 'typed', 'amount': '200.00'}]})
    _doc(admin, 'payment', {'contactId': kedai, 'documentDate': '2026-08-20', 'amount': '300.00',
                            'bankAccountId': str(ids['bank']),
                            'allocations': [{'targetId': a['id'], 'source': 'typed', 'amount': '300.00'}]})
    _doc(admin, 'payment', {'contactId': kedai, 'documentDate': '2026-08-25', 'amount': '50.00',
                            'bankAccountId': str(ids['bank'])})
    b = _doc(admin, 'invoice', {'contactId': bina, 'documentDate': '2026-08-21', 'dueDate': '2026-09-20',
                                'lines': _lines('1500.00')})
    _doc(admin, 'invoice', {'contactId': cahaya, 'documentDate': '2026-08-28', 'dueDate': '2026-10-15',
                            'lines': _lines('700.00')})
    return {'kedai': kedai, 'bina': bina, 'cahaya': cahaya, 'a': a, 'b': b}


def _overview(user, as_of=AS_OF):
    return ok(call('GET', '/api/collections', user, params={'asOf': str(as_of)}))


def test_ranking_nets_part_payments_and_unapplied_credits(books):
    connect, ids = books
    made = _setup(connect, ids)
    data = _overview(ids['accountant'])
    names = [c['name'] for c in data['customers']]
    assert names == ['Kedai Runcit Maju', 'Bina Jaya Sdn Bhd']  # Cahaya is not overdue yet
    kedai, bina = data['customers']
    assert (kedai['overdueGross'], kedai['unappliedCredits'], kedai['netOverdue']) == ('500.00', '50.00', '450.00')
    assert kedai['partPaid'] == '500.00'  # 200 credit note + 300 payment applied to the invoice
    assert kedai['oldest']['number'] == made['a']['number'] and kedai['daysOverdue'] == 45
    assert kedai['stage'] == 'final' and bina['stage'] == 'friendly' and bina['daysOverdue'] == 11
    assert kedai['lastPayment'] == {'date': '2026-08-25', 'amount': '50.00'}
    assert bina['lastPayment'] is None and bina['daysSinceReminder'] is None
    # amount x age: 500 x 45 x (450 / 500) = 20250 RM-days, ahead of 1500 x 11 = 16500.
    assert (kedai['score'], bina['score']) == (20250, 16500)
    assert kedai['balance'] == '450.00'  # equals the statement's closing balance
    summary = data['summary']
    assert summary['totalOverdue'] == '1950.00' and summary['customersOverdue'] == 2
    assert summary['byStage'] == {'friendly': 1, 'firm': 0, 'final': 1}
    assert data['stages'][0] == {'key': 'friendly', 'label': 'Friendly reminder', 'fromDay': 1, 'toDay': 14}
    assert 'invoices' not in kedai

    # The customer page has the open invoices, with what was already paid or credited.
    page = ok(call('GET', f"/api/collections/{made['kedai']}", ids['admin'], params={'asOf': str(AS_OF)}))
    assert [(i['number'], i['total'], i['paid'], i['outstanding'], i['daysOverdue']) for i in page['invoices']] == [
        (made['a']['number'], '1000.00', '500.00', '500.00', 45)]
    cahaya = ok(call('GET', f"/api/collections/{made['cahaya']}", ids['admin'], params={'asOf': str(AS_OF)}))
    assert cahaya['stage'] is None and cahaya['netOverdue'] == '0.00' and cahaya['notDue'] == '700.00'


def test_stage_thresholds():
    assert [config.stage_for(d) and config.stage_for(d).key for d in (0, 1, 14, 15, 44, 45, 400)] == [
        None, 'friendly', 'friendly', 'firm', 'firm', 'final', 'final']


def test_stage_follows_the_oldest_invoice_over_time(books):
    connect, ids = books
    made = _setup(connect, ids)
    for as_of, stage in ((date(2026, 8, 17), None), (date(2026, 8, 31), 'friendly'), (date(2026, 9, 1), 'firm'),
                         (date(2026, 9, 30), 'firm'), (date(2026, 10, 1), 'final')):
        page = ok(call('GET', f"/api/collections/{made['kedai']}", ids['admin'], params={'asOf': str(as_of)}))
        assert page['stage'] == stage, as_of


def test_reminder_draft_uses_the_template_with_ai_off_and_sends_nothing(books):
    connect, ids = books
    made = _setup(connect, ids)
    with connect() as db:
        before = db.execute('SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s', (ids['tenant'],)).fetchone()['n']
    path = f"/api/collections/{made['kedai']}/reminder"
    email = ok(call('GET', path, ids['accountant'], params={'channel': 'email', 'asOf': str(AS_OF)}))
    assert email['wording'] == 'template' and email['fallbackReason'] == 'ai_disabled'
    assert email['stage'] == 'final' and email['sendsNothing'] is True and email['to'] == 'ap@kedai.test'
    assert email['subject'].startswith('Final reminder: RM 450.00 overdue')
    body = email['body']
    assert 'Dear Kedai Runcit Maju' in body and made['a']['number'] in body and 'RM 500.00 outstanding' in body
    assert '(RM 500.00 of RM 1,000.00 received)' in body and 'Thank you for what you have already paid' in body
    assert 'deducts RM 50.00 of payments or credit notes' in body and '45 days' in body
    assert email['statement']['pdfPath'].endswith('format=pdf') and email['statement']['from'] == '2026-08-01'
    assert '{{' not in body and '{{' not in email['subject']

    chat = ok(call('GET', path, ids['admin'], params={'channel': 'whatsapp', 'asOf': str(AS_OF)}))
    assert chat['subject'] is None and chat['to'] == '+60123456789' and len(chat['body']) < len(body)
    assert chat['body'].startswith('Hi Kedai Runcit Maju') and 'Final reminder: RM 450.00' in chat['body']
    malay = ok(call('GET', path, ids['admin'], params={'channel': 'email', 'lang': 'ms', 'asOf': str(AS_OF)}))
    assert malay['subject'].startswith('Peringatan akhir: RM 450.00') and 'Ogo 2026' in malay['body']
    friendly = ok(call('GET', f"/api/collections/{made['bina']}/reminder", ids['admin'], params={'asOf': str(AS_OF)}))
    assert friendly['stage'] == 'friendly' and friendly['subject'].startswith('Friendly reminder')
    assert ok(call('GET', f"/api/collections/{made['cahaya']}/reminder", ids['admin'],
                   params={'asOf': str(AS_OF)}), 409)['detail']['code'] == 'NOTHING_OVERDUE'
    assert call('GET', path, ids['admin'], params={'channel': 'sms'}).status_code == 422
    with connect() as db:  # drafting is read-only: no row, no email queued
        assert db.execute('SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s', (ids['tenant'],)).fetchone()['n'] == before


def _position(connect, ids, customer, as_of=AS_OF):
    with connect() as db:
        pos = positions.positions(db, ids['tenant'], as_of, customer_ids=[customer])[0]
    return positions.enrich(pos, [], as_of)


def test_number_binding_rejects_model_written_figures(books):
    connect, ids = books
    made = _setup(connect, ids)
    pos = _position(connect, ids, made['kedai'])
    subject, body = reminders.EMAIL['en']['final']
    seen = []

    def model(answer):
        def complete(system, message):
            seen.append(message)
            return answer, {'provider': 'fake', 'model': 'fake'}
        return complete

    bad = [
        {'subject': subject, 'body': body.replace('Dear {{customer}}', 'Dear {{customer}}, you owe RM 450')},
        {'subject': subject, 'body': body.replace('This is a final', 'This is the third and final')},
        {'subject': subject, 'body': body + ' {{bank_account}}'},
        {'subject': subject, 'body': body.replace('{{invoice_list}}', '')},
        {'subject': subject, 'body': body + ' Pay at https://pay.example'},
        {'subject': subject, 'body': body + ' Reply to boss@example.test'},
        'not an object',
    ]
    for answer in bad:
        reminders.clear_cache()
        result = reminders.draft(pos, company='Own Co', sender='Aina', channel='email', language='en', ai_enabled=True,
                                 complete=model(answer))
        assert result['wording'] == 'template' and result['fallbackReason'] == 'invalid_answer', answer
        assert 'you owe' not in result['body'] and 'third' not in result['body']

    reminders.clear_cache()
    reworded = {'subject': subject.replace('Final reminder', 'Last reminder'),
                'body': body.replace('This is a final reminder about', 'We are writing a final time about')}
    result = reminders.draft(pos, company='Own Co', sender='Aina', channel='email', language='en', ai_enabled=True,
                             complete=model(reworded))
    assert result['wording'] == 'model' and result['fallbackReason'] is None
    assert result['subject'].startswith('Last reminder: RM 450.00') and 'We are writing a final time' in result['body']
    assert made['a']['number'] in result['body'] and 'RM 500.00 outstanding' in result['body']
    # The model saw placeholders only: no name, amount, date or invoice number.
    for message in seen:
        for secret in ('Kedai', '450', '500', made['a']['number'], '2026'):
            assert secret not in message, secret
    # Malay drafts always use the template; failures are cached so the model is not asked again at once.
    calls = []
    reminders.clear_cache()

    def failing(*_args):
        calls.append(1)
        raise RuntimeError('down')

    for _ in range(2):
        result = reminders.draft(pos, company='Own Co', sender='Aina', channel='email', language='en',
                                 ai_enabled=True, complete=failing)
        assert result['wording'] == 'template' and result['fallbackReason'] == 'provider_unavailable'
    assert len(calls) == 1
    malay = reminders.draft(pos, company='Own Co', sender='Aina', channel='email', language='ms', ai_enabled=True)
    assert malay['wording'] == 'template' and malay['fallbackReason'] == 'language_template_only'


def test_a_name_ending_in_a_full_stop_is_not_doubled():
    assert reminders.bind('Hi {{customer}}, from {{company}}. Thanks.', {'customer': 'Belian Sdn. Bhd.',
                                                                        'company': 'KNT Sdn. Bhd.'}) == \
        'Hi Belian Sdn. Bhd., from KNT Sdn. Bhd. Thanks.'


def test_every_template_passes_the_number_guard():
    names = {'customer', 'company', 'sender', 'total_overdue', 'invoice_list', 'oldest_days', 'as_of', 'reply_by',
             'thanks', 'credits'}
    for language in config.LANGUAGES:
        for stage in config.STAGES:
            subject, body = reminders.EMAIL[language][stage.key]
            for text in (subject, body, reminders.WHATSAPP[language][stage.key]):
                assert reminders.bind(text, {name: 'x' for name in names})
                assert text == subject or reminders.REQUIRED <= set(reminders.PLACEHOLDER.findall(text))


def test_ai_on_without_a_provider_falls_back_and_audits(books, monkeypatch):
    connect, ids = books
    made = _setup(connect, ids)
    monkeypatch.setenv('AI_ASSIST', 'on')
    from services.extraction.ai.text_llm import TextModelError
    with patch('services.insights.commentary.commentary_providers', side_effect=TextModelError('AI_NO_PROVIDER')):
        draft = ok(call('GET', f"/api/collections/{made['kedai']}/reminder", ids['admin'], params={'asOf': str(AS_OF)}))
    assert draft['wording'] == 'template' and draft['fallbackReason'] == 'provider_unavailable'
    with connect() as db:
        row = db.execute("SELECT details FROM audit_logs WHERE tenant_id=%s AND action=%s",
                         (ids['tenant'], reminders.AUDIT_ACTION)).fetchone()
    details = json.loads(row['details'])
    assert details['outcome'] == 'fallback' and 'Kedai' not in row['details']


def test_notes_promises_disputes_and_broken_promise_inbox(books):
    connect, ids = books
    made = _setup(connect, ids)
    path = f"/api/collections/{made['kedai']}/notes"
    promise = ok(call('POST', path, ids['accountant'],
                      json={'type': 'promise', 'amount': '450', 'promisedDate': '2026-08-28', 'text': 'Call with Ali'}), 201)
    assert promise['amount'] == '450.00' and promise['promisedDate'] == '2026-08-28'
    ok(call('POST', path, ids['accountant'], json={'type': 'reminder', 'channel': 'whatsapp', 'stage': 'firm'}), 201)
    with connect() as db:
        rows = db.execute("SELECT user_id,role,resource,details FROM audit_logs WHERE tenant_id=%s AND action=%s",
                          (ids['tenant'], config.NOTE_ACTION)).fetchall()
    assert len(rows) == 2 and all(r['resource'] == f"customer:{made['kedai']}" for r in rows)
    assert {json.loads(r['details'])['type'] for r in rows} == {'promise', 'reminder'}
    assert all(r['user_id'] == ids['accountant']['id'] and r['role'] == 'accountant' for r in rows)

    # Before the date the promise is open; after it, with nothing received, it is broken.
    open_ = ok(call('GET', f"/api/collections/{made['kedai']}", ids['admin'], params={'asOf': '2026-08-27'}))
    assert open_['promise']['status'] == 'open' and open_['lastReminder']['channel'] == 'whatsapp'
    week = _overview(ids['admin'], date(2026, 8, 27))['summary']
    assert week['promisesThisWeek'] == 1 and week['promisedThisWeek'] == '450.00'
    late = _overview(ids['admin'])
    kedai = late['customers'][0]
    assert kedai['promise']['status'] == 'broken' and kedai['promise']['daysLate'] == 34
    assert late['summary']['brokenPromises'] == 1 and len(open_['notes']) == 2

    with connect() as db:
        items = collections_inbox.inbox_items(db, ids['admin'], AS_OF)
        from services.insights.inbox import build_inbox
        inbox = build_inbox(db, ids['admin'], today=AS_OF)
    assert len(items) == 1 and items[0]['kind'] == 'COLLECTIONS_PROMISE' and items[0]['severity'] == 'high'
    assert items[0]['promise']['amount'] == '450.00' and items[0]['actions'][0]['method'] == 'LINK'
    assert items[0]['actions'][0]['path'] == f"collections?customer={made['kedai']}"
    assert any(entry['kind'] == 'COLLECTIONS_PROMISE' for entry in inbox['items'])

    # A payment of the promised amount after the promise keeps it; the inbox item goes away.
    _doc(ids['admin'], 'payment', {'contactId': made['kedai'], 'documentDate': '2026-08-29', 'amount': '450.00',
                                   'bankAccountId': str(ids['bank']),
                                   'allocations': [{'targetId': made['a']['id'], 'source': 'typed', 'amount': '450.00'}]})
    with connect() as db:
        assert collections_inbox.inbox_items(db, ids['admin'], AS_OF) == []

    # Disputes stay open until resolved, and show as a warning on the draft.
    bina = f"/api/collections/{made['bina']}/notes"
    ok(call('POST', bina, ids['admin'], json={'type': 'dispute', 'text': 'Says goods were short-delivered'}), 201)
    draft = ok(call('GET', f"/api/collections/{made['bina']}/reminder", ids['admin'], params={'asOf': str(AS_OF)}))
    assert any('short-delivered' in w for w in draft['warnings'])
    ok(call('POST', bina, ids['admin'], json={'type': 'resolved', 'text': 'Credit note agreed'}), 201)
    assert ok(call('GET', f"/api/collections/{made['bina']}", ids['admin'], params={'asOf': str(AS_OF)}))['dispute'] is None

    for body, message in (({'type': 'promise', 'amount': '10', 'promisedDate': '2026-08-01'}, 'past'),
                          ({'type': 'promise', 'amount': '-5', 'promisedDate': '2026-09-01'}, 'more than zero'),
                          ({'type': 'promise', 'amount': '1.234', 'promisedDate': '2026-09-01'}, 'two decimals'),
                          ({'type': 'promise', 'amount': '10', 'promisedDate': '1/9/2026'}, 'YYYY-MM-DD'),
                          ({'type': 'dispute', 'text': ' '}, 'disputes'),
                          ({'type': 'reminder', 'channel': 'fax'}, 'reminder was sent'),
                          ({'type': 'note'}, 'Write the note')):
        response = call('POST', path, ids['admin'], json=body)
        assert response.status_code == 422 and message in response.text, body
    assert call('POST', path, ids['admin'], json={'type': 'sent-email'}).status_code == 422


def test_tenant_isolation(books):
    connect, ids = books
    made = _setup(connect, ids)
    outsider = ids['outsider']
    assert _overview(outsider)['customers'] == []
    assert call('GET', f"/api/collections/{made['kedai']}", outsider).status_code == 404
    assert call('GET', f"/api/collections/{made['kedai']}/reminder", outsider).status_code == 404
    assert call('POST', f"/api/collections/{made['kedai']}/notes", outsider,
                json={'type': 'note', 'text': 'x'}).status_code == 404
    other = ok(call('GET', '/api/collections/statements', outsider, params={'period': '2026-08', 'format': 'json'}))
    assert other['count'] == 0
    assert call('GET', '/api/collections/not-a-uuid', ids['admin']).status_code == 422
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM audit_logs WHERE tenant_id=ANY(%s) AND action=%s",
                          ([ids['tenant'], outsider['tenant_id']], config.NOTE_ACTION)).fetchone()['n'] == 0


def test_batch_statements_zip_and_workbook(books):
    connect, ids = books
    _setup(connect, ids)
    listed = ok(call('GET', '/api/collections/statements', ids['accountant'], params={'period': '2026-08', 'format': 'json'}))
    assert listed['fromDate'] == '2026-08-01' and listed['toDate'] == '2026-08-31'
    assert sorted((c['name'], c['closingBalance']) for c in listed['customers']) == [
        ('Bina Jaya Sdn Bhd', '1500.00'), ('Cahaya Timur Enterprise', '700.00'), ('Kedai Runcit Maju', '450.00')]
    assert all(c['reconciles'] for c in listed['customers'])

    response = call('GET', '/api/collections/statements', ids['accountant'], params={'period': '2026-08'})
    assert response.status_code == 200 and response.headers['content-type'] == 'application/zip'
    assert 'statements-2026-08.zip' in response.headers['content-disposition']
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    pdfs = [name for name in archive.namelist() if name.endswith('.pdf')]
    assert len(pdfs) == 3 and all(archive.read(name).startswith(b'%PDF') for name in pdfs)
    assert 'Kedai Runcit Maju' in archive.read('statements-2026-08-summary.csv').decode()

    workbook = call('GET', '/api/collections/statements', ids['admin'], params={'period': '2026-08', 'format': 'xlsx'})
    assert workbook.status_code == 200
    book = load_workbook(io.BytesIO(workbook.content))
    assert book.sheetnames[0] == 'Summary' and len(book.sheetnames) == 4
    assert call('GET', '/api/collections/statements', ids['admin'], params={'period': '2026-13'}).status_code == 422
    assert call('GET', '/api/collections/statements', ids['admin']).status_code == 422
    assert all(Decimal(c['overdue']) >= 0 for c in listed['customers'])
