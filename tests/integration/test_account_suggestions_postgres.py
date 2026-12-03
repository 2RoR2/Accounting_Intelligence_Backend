"""Suggested expense account on the review page, on the real schema (disposable loopback database, real routes).

History is built the real way: approved scanned bills posted through POST /api/erp/scanned/{id}/post with a chosen
account. Checks the suggestion and its reasons, AI_ASSIST off, an unknown supplier, tenant and owner isolation, and that
applying sets the supplier default (the posting preview follows) with an audit entry and no document text.
Skipped without TEST_DATABASE_URL.
"""
import json
import os
from unittest.mock import patch

import pytest
from psycopg.types.json import Jsonb

from tests.integration.test_erp_documents_postgres import (  # noqa: F401  (fixtures are used by name)
    _scanned_bill, call, company, database, ok,
)
from services.routes.review import account_suggestions as route  # after main (imported above)
from services.routes.review import posting_preview

pytestmark = pytest.mark.runtime_defaults
ON = {'AI_ASSIST': 'on'}


@pytest.fixture
def suggestions_on(company):
    connect, ids = company
    with patch.object(route, 'connect', side_effect=connect), \
            patch.object(posting_preview, 'connect', side_effect=connect), patch.dict(os.environ, ON):
        yield connect, ids


def history(connect, ids, account, count, *, start=1):
    """`count` approved scanned bills of the supplier posted to `account` (Aug 2026 is the open period)."""
    for day in range(start, start + count):
        record = _scanned_bill(connect, ids, number=f'SBJ-{account}-{day}', total='106.00', tax='6.00')
        ok(call('POST', f'/api/erp/scanned/{record}/post', ids['admin'],
                json={'accountId': str(ids['accounts'][account]), 'journalDate': f'2026-08-{day:02d}'}))


def bill_to_review(connect, ids, supplier='Syarikat Bekalan Jaya', owner=None, kind='bill', tenant=None):
    """A scanned bill still in review, with the supplier the reading found (as the review page shows it)."""
    owner = owner or ids['accountant']
    with connect() as db:
        document = db.execute("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,mime_type,
                file_size_bytes,file_hash_sha256,status)
            VALUES (%s,%s,'new-bill.pdf',%s,'accounts_payable','synthetic/none.pdf','application/pdf',100,
                md5(random()::text)||md5(random()::text),'extracted') RETURNING id""",
                              (tenant or ids['tenant'], owner['id'], kind)).fetchone()['id']
        extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only',%s) RETURNING id""", (document, Jsonb({}))).fetchone()['id']
        for key, value in (('supplier', supplier), ('total', '212.00'), ('tax', '12.00'), ('currency', 'MYR'),
                           ('date', '2026-08-28')):
            db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,extraction_state,
                    resolution,raw_value,normalized_value)
                VALUES (%s,%s,%s,%s,'resolved','parser_preserved',%s,%s)""", (extraction, document, key, key, value, value))
    return str(document)


def audits(connect, ids, action):
    with connect() as db:
        rows = db.execute('SELECT resource,details FROM audit_logs WHERE tenant_id=%s AND action=%s ORDER BY created_at',
                          (ids['tenant'], action)).fetchall()
    return [(row['resource'], json.loads(row['details'])) for row in rows]


def supplier_default(connect, ids):
    with connect() as db:
        return db.execute('SELECT default_expense_account_id FROM vendors WHERE id=%s',
                          (ids['supplier'],)).fetchone()['default_expense_account_id']


def test_history_gives_a_high_suggestion_with_reasons_and_apply_sets_the_supplier_default(suggestions_on):
    connect, ids = suggestions_on
    history(connect, ids, '6100', 3)
    document = bill_to_review(connect, ids)
    accountant = ids['accountant']
    path = f'/api/documents/{document}/account-suggestions'

    body = ok(call('GET', path, accountant))
    assert body['status'] == 'suggested' and body['scope'] == 'document' and body['outOf'] == 3
    assert body['supplier'] == {'id': str(ids['supplier']), 'name': 'Syarikat Bekalan Jaya'}
    top = body['suggestion']
    assert (top['code'], top['name'], top['confidence'], top['usedOn'], top['isSupplierDefault']) == (
        '6100', 'Rent', 'high', 3, False)
    assert top['reasons'] == ['Used on 3 of the last 3 posted Syarikat Bekalan Jaya bills, last on 3 Aug 2026']
    # Today the bill would post to the company default, as the posting preview says.
    assert body['currentAccount']['code'] == '5000' and body['currentAccount']['source'] == 'company_default'
    assert ok(call('GET', f'/api/documents/{document}/posting-preview', accountant))['lines'][0]['code'] == '5000'
    assert audits(connect, ids, route.APPLIED_ACTION) == []  # a read never writes

    applied = ok(call('POST', path + '/apply', accountant, json={'accountId': top['accountId']}))
    assert applied['applied'] is True and applied['status'] == 'applied'
    assert applied['suggestion']['isSupplierDefault'] and applied['currentAccount']['source'] == 'supplier_default'
    assert supplier_default(connect, ids) == ids['accounts']['6100']
    # The preview (and so the posting) follows the supplier default; no posting rule changed.
    assert ok(call('GET', f'/api/documents/{document}/posting-preview', accountant))['lines'][0]['code'] == '6100'

    (resource, details), = audits(connect, ids, route.APPLIED_ACTION)
    assert resource == document
    assert details['accountCode'] == '6100' and details['previousAccountCode'] == '5000'
    assert details['confidence'] == 'high' and details['reasons'] == top['reasons'] and details['outOf'] == 3
    assert set(details) == {'supplierId', 'accountId', 'accountCode', 'accountName', 'previousAccountCode',
                            'previousSource', 'confidence', 'reasons', 'usedOn', 'outOf', 'contentRevision'}
    assert audits(connect, ids, 'contact.supplier_updated')[-1][1]['via'] == 'account_suggestion'

    # Applying again changes nothing and records nothing.
    again = ok(call('POST', path + '/apply', accountant, json={'accountId': top['accountId']}))
    assert again['applied'] is False and len(audits(connect, ids, route.APPLIED_ACTION)) == 1


def test_only_a_suggested_account_can_be_applied(suggestions_on):
    connect, ids = suggestions_on
    history(connect, ids, '6100', 2)
    document = bill_to_review(connect, ids)
    refused = call('POST', f'/api/documents/{document}/account-suggestions/apply', ids['accountant'],
                   json={'accountId': str(ids['accounts']['1010'])})
    assert refused.status_code == 409, refused.text
    assert audits(connect, ids, route.APPLIED_ACTION) == [] and supplier_default(connect, ids) is None


def test_unknown_supplier_no_history_or_a_receipt_suggest_nothing(suggestions_on):
    connect, ids = suggestions_on
    unknown = ok(call('GET', f'/api/documents/{bill_to_review(connect, ids, supplier="Pakar Aircond Services")}'
                             '/account-suggestions', ids['accountant']))
    assert unknown['status'] == 'no_supplier' and unknown['suggestion'] is None and unknown['supplier'] is None
    empty = ok(call('GET', f'/api/documents/{bill_to_review(connect, ids)}/account-suggestions', ids['accountant']))
    assert empty['status'] == 'no_history' and empty['suggestion'] is None
    receipt = ok(call('GET', f'/api/documents/{bill_to_review(connect, ids, kind="receipt")}/account-suggestions',
                      ids['accountant']))
    assert receipt['status'] == 'not_applicable' and receipt['suggestion'] is None


def test_ai_assist_off_answers_403_and_changes_nothing(suggestions_on):
    connect, ids = suggestions_on
    history(connect, ids, '6100', 3)
    document = bill_to_review(connect, ids)
    with patch.dict(os.environ, {'AI_ASSIST': 'off'}):
        read = call('GET', f'/api/documents/{document}/account-suggestions', ids['accountant'])
        apply = call('POST', f'/api/documents/{document}/account-suggestions/apply', ids['accountant'],
                     json={'accountId': str(ids['accounts']['6100'])})
    assert read.status_code == 403 and read.json()['detail']['code'] == 'AI_ASSIST_OFF'
    assert apply.status_code == 403 and apply.json()['detail']['code'] == 'AI_ASSIST_OFF'
    assert supplier_default(connect, ids) is None and audits(connect, ids, route.APPLIED_ACTION) == []


def test_another_company_or_another_accountant_cannot_read_or_apply(suggestions_on):
    connect, ids = suggestions_on
    history(connect, ids, '6100', 3)
    document = bill_to_review(connect, ids)
    path = f'/api/documents/{document}/account-suggestions'
    assert call('GET', path, ids['outsider']).status_code == 404
    assert call('POST', path + '/apply', ids['outsider'], json={'accountId': str(ids['accounts']['6100'])}).status_code == 404
    with connect() as db:
        colleague = dict(db.execute("""INSERT INTO users(tenant_id,name,email,password_hash,role,status)
            VALUES (%s,'Colleague',md5(random()::text)||'@x.test','x','accountant','active') RETURNING id,tenant_id,name,role""",
                                    (ids['tenant'],)).fetchone())
    assert call('GET', path, colleague).status_code == 404
    # The local admin of the same company can read it; a bad id is a plain 404.
    assert ok(call('GET', path, ids['admin']))['suggestion']['code'] == '6100'
    assert call('GET', '/api/documents/not-a-uuid/account-suggestions', ids['admin']).status_code == 404
    assert supplier_default(connect, ids) is None


def test_another_companys_history_is_never_counted(suggestions_on):
    connect, ids = suggestions_on
    history(connect, ids, '6100', 3)
    outsider = ids['outsider']
    with connect() as db:  # the other company has a supplier with the same name, and no bills of its own
        db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,'Syarikat Bekalan Jaya')", (outsider['tenant_id'],))
    document = bill_to_review(connect, ids, owner=outsider, tenant=outsider['tenant_id'])
    body = ok(call('GET', f'/api/documents/{document}/account-suggestions', outsider))
    assert body['status'] == 'no_history' and body['outOf'] == 0 and body['suggestion'] is None
