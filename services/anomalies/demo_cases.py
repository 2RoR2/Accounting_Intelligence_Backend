"""Senior review demo cases for the KNT demo company (local database; a hosted one needs approval first).

Added by `scripts/seed_ai_demo_cases.py` together with the Fraud Shield cases, or on their own with
`--senior-review-only` for a database that already has those. Every entry is a typed document posted through the real
API as the KNT local admin, so the normal posting, period and audit rules apply. All names are fictional.

What each case should raise in November 2026:
1. Sejingkat Packaging Supplies: six bills of about RM 1,100 to 5050 Packaging Materials, then SPK-1117 for
   RM 4,620.00 (about 4x the median)                                                      -> SR-AMOUNT
2. The same supplier's SPK-1119 posted to 6150 Repairs and Maintenance instead of 5050  -> SR-ACCOUNT
3. Two payments of RM 1,118.40 to Sejingkat six days apart                                -> SR-DUP-PAY
4. Bako Hardware Retail paid RM 2,000.00 against a RM 1,500.00 invoice                    -> SR-BALANCE (credit)
5. Tebingan Advisory's bill for exactly RM 5,000.00 to 6190 Professional Fees            -> SR-ROUND
6. A journal entry putting RM 3,000.00 into 1010 Bank against 4110 Other Income           -> SR-MANUAL
`reset-knt` removes all of it with the rest of the KNT books.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

PACKAGING = 'Sejingkat Packaging Supplies Sdn Bhd'
ADVISORY = 'Tebingan Advisory PLT'
CUSTOMER = 'Bako Hardware Retail'
MARKER_NUMBER = 'SPK-1117'


@dataclass(frozen=True)
class Bill:
    supplier: str
    number: str
    issued: date
    amount: Decimal
    account: str
    description: str


BILLS = (
    Bill(PACKAGING, 'SPK-0908', date(2026, 9, 8), Decimal('1080.00'), '5050', 'Carton boxes and tape'),
    Bill(PACKAGING, 'SPK-0922', date(2026, 9, 22), Decimal('1124.50'), '5050', 'Carton boxes and bubble wrap'),
    Bill(PACKAGING, 'SPK-1006', date(2026, 10, 6), Decimal('1096.20'), '5050', 'Carton boxes and tape'),
    Bill(PACKAGING, 'SPK-1020', date(2026, 10, 20), Decimal('1150.00'), '5050', 'Carton boxes and stretch film'),
    Bill(PACKAGING, 'SPK-1103', date(2026, 11, 3), Decimal('1118.40'), '5050', 'Carton boxes and tape'),
    Bill(PACKAGING, 'SPK-1110', date(2026, 11, 10), Decimal('1102.80'), '5050', 'Carton boxes and bubble wrap'),
    Bill(PACKAGING, MARKER_NUMBER, date(2026, 11, 17), Decimal('4620.00'), '5050', 'Carton boxes, pallets and wrap'),
    Bill(PACKAGING, 'SPK-1119', date(2026, 11, 19), Decimal('1105.00'), '6150', 'Carton boxes and tape'),
    Bill(ADVISORY, 'TA-2611-04', date(2026, 11, 12), Decimal('5000.00'), '6190', 'Advisory fee, November'),
)
PAYMENTS = (  # number, date, amount, bill it is applied to (None: on account)
    ('PV-AID-1120', date(2026, 11, 20), Decimal('1118.40'), 'SPK-1103'),
    ('PV-AID-1126', date(2026, 11, 26), Decimal('1118.40'), None),
)
INVOICE = ('INV-AID-1105', date(2026, 11, 5), Decimal('1500.00'), 'Hardware fittings')
RECEIPT = ('OR-AID-1110', date(2026, 11, 10), Decimal('2000.00'))
JOURNAL = ('JV-AID-1127', date(2026, 11, 27), Decimal('3000.00'), 'Cash found in drawer, banked')
ERP = '/api/erp/documents'


class DemoError(RuntimeError):
    pass


def plan() -> list[str]:
    lines = ['Senior review cases (typed and posted):']
    lines += [f'  {b.supplier} {b.number} {b.issued} MYR {b.amount} to {b.account}' for b in BILLS]
    lines += [f'  Payment {n} {d} MYR {a} to {PACKAGING}' + (f' for {t}' if t else ' on account') for n, d, a, t in PAYMENTS]
    lines += [f'  {CUSTOMER}: invoice {INVOICE[0]} MYR {INVOICE[2]}, payment {RECEIPT[0]} MYR {RECEIPT[2]}',
              f'  Journal {JOURNAL[0]} {JOURNAL[1]}: debit 1010 Bank, credit 4110 Other Income, MYR {JOURNAL[2]}']
    return lines


def _money(value: Decimal) -> str:
    return f'{value:.2f}'


def present(db, tenant_id) -> bool:
    return bool(db.execute("""SELECT 1 FROM erp_document_headers WHERE tenant_id=%s AND document_type='bill'
        AND document_number=%s""", (tenant_id, MARKER_NUMBER)).fetchone())


def seed(connect, tenant, users, *, apply: bool = False, out=print) -> dict:
    """Print the plan; with apply, post the cases as the KNT local admin. Returns the created ids by number."""
    for line in plan():
        out(line)
    with connect() as db:
        if present(db, tenant['id']):
            raise DemoError('The senior review cases are already in this company. Run reset-knt to start again.')
        accounts = {row['code']: str(row['id']) for row in db.execute(
            'SELECT id,code FROM ledger_accounts WHERE tenant_id=%s', (tenant['id'],)).fetchall()}
        bank = db.execute("""SELECT c.id FROM erp_catalog_entries c JOIN ledger_accounts a ON a.id=c.ledger_account_id
            AND a.tenant_id=c.tenant_id WHERE c.tenant_id=%s AND c.kind='bank-account' AND a.code='1010' LIMIT 1""",
                          (tenant['id'],)).fetchone()
    missing = sorted(({b.account for b in BILLS} | {'1010', '4000', '4110'}) - set(accounts))
    if missing or not bank:
        raise DemoError(f'KNT is missing ledger accounts {missing} or its 1010 bank account entry.')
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

            def post(path, body):
                return api.call('local_admin', 'POST', path, json=body).json()

            contacts = {name: post('/api/erp/contacts', {'kind': kind, 'legalName': name})['id']
                        for name, kind in ((PACKAGING, 'supplier'), (ADVISORY, 'supplier'), (CUSTOMER, 'customer'))}
            for bill in BILLS:
                ids[bill.number] = post(f'{ERP}/bill', {
                    'number': bill.number, 'contactId': contacts[bill.supplier], 'documentDate': str(bill.issued),
                    'description': bill.description, 'status': 'ready', 'fields': {'demo': 'AIDEMO-senior-review'},
                    'lines': [{'description': bill.description, 'quantity': '1', 'unitPrice': _money(bill.amount),
                               'discount': '0.00', 'tax': '0.00', 'accountId': accounts[bill.account]}]})['id']
            for number, day, amount, target in PAYMENTS:
                ids[number] = post(f'{ERP}/purchase-payment', {
                    'number': number, 'contactId': contacts[PACKAGING], 'documentDate': str(day), 'status': 'ready',
                    'referenceNo': number, 'description': 'Supplier payment', 'amount': _money(amount),
                    'bankAccountId': str(bank['id']),
                    'allocations': [{'targetId': ids[target], 'source': 'typed', 'amount': _money(amount)}] if target else []})['id']
            number, day, amount, description = INVOICE
            ids[number] = post(f'{ERP}/invoice', {
                'number': number, 'contactId': contacts[CUSTOMER], 'documentDate': str(day), 'description': description,
                'status': 'ready', 'lines': [{'description': description, 'quantity': '1', 'unitPrice': _money(amount),
                                              'discount': '0.00', 'tax': '0.00', 'accountId': accounts['4000']}]})['id']
            number, day, amount = RECEIPT
            ids[number] = post(f'{ERP}/payment', {
                'number': number, 'contactId': contacts[CUSTOMER], 'documentDate': str(day), 'status': 'ready',
                'referenceNo': number, 'description': 'Customer payment', 'amount': _money(amount),
                'bankAccountId': str(bank['id']),
                'allocations': [{'targetId': ids[INVOICE[0]], 'source': 'typed', 'amount': _money(INVOICE[2])}]})['id']
            number, day, amount, description = JOURNAL
            ids[number] = post(f'{ERP}/journal-entry', {
                'number': number, 'documentDate': str(day), 'description': description, 'status': 'ready',
                'lines': [{'description': description, 'accountId': accounts['1010'], 'debit': _money(amount), 'credit': '0'},
                          {'description': description, 'accountId': accounts['4110'], 'debit': '0', 'credit': _money(amount)}]})['id']
    finally:
        with connect() as db:
            db.execute('DELETE FROM web_sessions WHERE session_id=ANY(%s)', (sessions,))
    out(f'Posted {len(ids)} senior review documents in KNT.')
    return ids
