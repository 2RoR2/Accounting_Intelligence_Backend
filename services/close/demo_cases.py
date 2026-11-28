"""Month-end close demo cases for the KNT demo company (local databases only).

Run it with `scripts/seed_close_demo_cases.py`: a dry run by default, `--apply` to write. There is no remote option:
it refuses any database that is not on this machine. Approvals and the bank statement go through the real API
in-process, as the KNT accountant and local admin, so every existing rule and audit row applies; only the scanned
bills are inserted directly, the same way the AI demo cases and the KNT seed capture purchases.

The cases (all fictional; file names start with CLOSEDEMO-, which is how a second run is refused):
1. Regular bill not received: Kenyalang Cleaning Services billed on 24 Aug, 24 Sep and 23 Oct (about RM 460 each),
   all approved, and nothing for November.
2. Cash withdrawal with no receipts: an ATM withdrawal of RM 300.00 on 25 Nov.
3. Payment with no document: RM 1,850.00 to Borneo Office Furniture on 26 Nov, with no bill in AccordAI.

`reset-knt` removes all of it with the rest of the KNT books.
"""
from __future__ import annotations

import hashlib
from contextlib import closing
from datetime import date
from decimal import Decimal
from uuid import uuid4

from ai.synthetic.knt_pack import COMPANY
from services.insights.demo_cases import Bill, DemoError, _store, render_bill

MARKER = 'CLOSEDEMO-'
KENYALANG = 'Kenyalang Cleaning Services'
BILLS = (
    Bill('ken-aug', KENYALANG, 'KCS-0824', date(2026, 8, 24), Decimal('455.00'), 'Office cleaning, August', True),
    Bill('ken-sep', KENYALANG, 'KCS-0924', date(2026, 9, 24), Decimal('460.00'), 'Office cleaning, September', True),
    Bill('ken-oct', KENYALANG, 'KCS-1023', date(2026, 10, 23), Decimal('465.00'), 'Office cleaning, October', True),
)
BANK_ROWS = (
    {'postedDate': '2026-11-25', 'description': 'ATM CASH WITHDRAWAL KCH WATERFRONT', 'reference': 'ATM-2511',
     'debit': '300.00'},
    {'postedDate': '2026-11-26', 'description': 'IBG TRF BORNEO OFFICE FURNITURE', 'reference': 'IBG26112601',
     'debit': '1850.00'},
)


def plan() -> list[str]:
    lines = [f'Company: {COMPANY["name"]}', f'Supplier added to the list if missing: {KENYALANG}']
    for bill in BILLS:
        lines.append(f'  {bill.supplier} {bill.number} {bill.issued} MYR {bill.total} (approved and saved as a record)')
    for row in BANK_ROWS:
        lines.append(f'  Bank line {row["postedDate"]} {row["description"]} MYR {row["debit"]}')
    return lines


def capture(connect, tenant, owner, bill: Bill) -> str:
    """Insert one scanned bill with its read values, then run the normal validation (as the AI demo cases do)."""
    from psycopg.types.json import Jsonb

    from validation.documents.document_validation import validate_document

    document_id = uuid4()
    filename = f'{MARKER}{bill.key}-{bill.number}.jpg'
    data = render_bill(bill)
    storage = _store(tenant, owner, document_id, filename, data)
    values = {'supplier': bill.supplier, 'customer': COMPANY['name'], 'date': bill.issued.isoformat(),
              'currency': 'MYR', 'subtotal': f'{bill.total:.2f}', 'tax': '0.00', 'total': f'{bill.total:.2f}',
              'invoice': bill.number}
    with connect() as db:
        db.execute("""INSERT INTO documents(id,tenant_id,owner_id,original_filename,kind,category,storage_path,
                mime_type,file_size_bytes,file_hash_sha256,status,page_count)
            VALUES (%s,%s,%s,%s,'invoice','accounts_payable',%s,'image/jpeg',%s,%s,'extracted',1)""",
                   (document_id, tenant, owner['id'], filename, storage, len(data), hashlib.sha256(data).hexdigest()))
        extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'human_review',%s) RETURNING id""",
                                (document_id, Jsonb({'mode': 'close_demo_fixture', 'source': filename}))).fetchone()['id']
        for key, value in values.items():
            db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,
                    extraction_state,raw_value,normalized_value,current_value)
                VALUES (%s,%s,%s,%s,'resolved',%s,%s,%s)""",
                       (extraction, document_id, key, key.replace('_', ' ').title(), value, value, value))
        db.execute("""INSERT INTO line_items(extraction_id,document_id,line_number,description,quantity,unit_price,amount)
            VALUES (%s,%s,1,%s,1,%s,%s)""", (extraction, document_id, bill.description, bill.total, bill.total))
        validate_document(db, str(document_id), owner)
    return str(document_id)


def _company(db):
    from services.admin.knt_seed import EMAILS, find_company

    tenant = find_company(db)
    if not tenant:
        raise DemoError('The KNT demo company is not in this database. Run seed-knt first.')
    users = {}
    for role, email in EMAILS.items():
        user = db.execute("SELECT * FROM users WHERE lower(email)=%s AND tenant_id=%s AND status='active'",
                          (email, tenant['id'])).fetchone()
        if not user:
            raise DemoError(f'The KNT {role.replace("_", " ")} account is missing.')
        users[role] = user
    if db.execute('SELECT 1 FROM documents WHERE tenant_id=%s AND original_filename LIKE %s LIMIT 1',
                  (tenant['id'], MARKER + '%')).fetchone():
        raise DemoError('The close demo cases are already in this company. Run reset-knt to start again.')
    return tenant, users


def seed(connect, *, apply: bool = False, out=print) -> dict:
    """Print the plan; with apply, create the cases. Returns the created document ids by bill key."""
    for line in plan():
        out(line)
    with connect() as db:
        tenant, users = _company(db)
    if not apply:
        out('Dry run: nothing written. Pass --apply to create these.')
        return {}
    from fastapi.testclient import TestClient

    import main
    from services.admin.demo_company import Api, issue_tokens

    tokens, sessions = issue_tokens(users)
    ids: dict[str, str] = {}
    try:
        with closing(TestClient(main.app, base_url='http://127.0.0.1')) as client:
            api = Api(client, tokens)
            api.call('local_admin', 'POST', '/api/erp/contacts', expected=(201, 409),
                     json={'kind': 'supplier', 'legalName': KENYALANG})
            for bill in BILLS:
                ids[bill.key] = capture(connect, tenant['id'], users['accountant'], bill)
                path = f'/api/documents/{ids[bill.key]}/review'
                review = {'expectedContentRevision': 1, 'note': 'Close demo case: checked against the fictional source'}
                api.call('accountant', 'POST', path, json=review)
                api.call('local_admin', 'POST', path + '/decision', json={**review, 'decision': 'approved'})
                api.call('local_admin', 'POST', f'/api/records/from-document/{ids[bill.key]}', json={})
            api.call('local_admin', 'POST', '/api/bank/imports', json={
                'sourceBankAccountRef': COMPANY['bank_account_number'], 'mappingVersion': 'close-demo-v1',
                'rows': [{**row, 'currency': 'MYR'} for row in BANK_ROWS]})
    finally:
        with connect() as db:
            db.execute('DELETE FROM web_sessions WHERE session_id=ANY(%s)', (sessions,))
    out(f'Created {len(ids)} documents and {len(BANK_ROWS)} bank lines in {COMPANY["name"]}.')
    return ids


def require_target():
    """The database in DATABASE_URL, and only when it is on this machine. Nothing is printed about the URL."""
    import os

    from services.admin.knt_extend import require_target as knt_require_target
    environ = {'DATABASE_URL': os.environ.get('DATABASE_URL', '')}  # no remote host override is passed on
    try:
        return knt_require_target(False, environ)
    except Exception as error:  # noqa: BLE001 - the KNT SeedError, re-worded for this script
        raise DemoError(str(error).split('.')[0] + '. The close demo cases are for a local database only.') from None
