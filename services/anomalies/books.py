"""Tenant-scoped reads of the posted books for senior review. Read-only: every query is a SELECT filtered by tenant.

What counts as posted is the same as the reports: a typed document that is ready with a posted journal (a voided one
is reversed, so it is left out), an approved scanned bill whose journal is posted (a scan a ready typed document
already records is left out, as the open-item reports do), a settlement with a posted settlement journal, and a
manual journal that is posted and not reversed. Opening-balance imports are not "manual" entries.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from services.anomalies import config
from services.anomalies.detectors import Balance, Books, Line, Posting
from validation.matching.vendor_matching import normalize_vendor_name

PAYMENT_TYPES = {'purchase-payment', 'money-out'}
EXPENSE_SOURCES = {'bill', 'scanned-bill', 'money-out', 'journal-entry', 'manual', 'purchase-debit-note'}
TYPED_TYPES = ['bill', 'invoice', 'purchase-payment', 'payment', 'refund', 'purchase-refund', 'money-out', 'money-in',
               'bank-transfer', 'journal-entry']
GROUPS = {'bill': 'purchases', 'purchase-payment': 'purchases', 'purchase-refund': 'purchases',
          'invoice': 'sales', 'payment': 'sales', 'refund': 'sales'}


def _href(document_type: str, document_id, journal_id=None) -> str:
    """The app page of a typed document (frontend documentHref: <group>/<id>?type=<type>).

    A typed journal entry has no document page in the app (bank-entries shows money in, money out and transfers
    only), so it opens its journal in the ledger, as the ledger's own "?q=<journal id>" link does.
    """
    if document_type == 'journal-entry':
        return journal_href(journal_id)
    return f'{GROUPS.get(document_type, "bank-entries")}/{document_id}?type={document_type}'


def journal_href(journal_id) -> str:
    """The ledger's journals list with one journal opened (frontend ledger page, ?q=<journal id>)."""
    return f'ledger?section=journals&q={journal_id}' if journal_id else 'ledger?section=journals'


def _flagged_accounts(db, tenant) -> tuple[set[str], set[str]]:
    """Ledger account ids that are bank/cash, and those that are suspense, for this company."""
    rows = db.execute("""SELECT a.id,a.code,a.name,a.account_type,
            EXISTS (SELECT 1 FROM erp_catalog_entries c WHERE c.tenant_id=a.tenant_id AND c.kind='bank-account'
                AND c.ledger_account_id=a.id) AS catalog,
            EXISTS (SELECT 1 FROM erp_posting_accounts p WHERE p.tenant_id=a.tenant_id AND p.purpose='bank'
                AND p.account_id=a.id) AS posting
        FROM ledger_accounts a WHERE a.tenant_id=%s""", (tenant,)).fetchall()
    has_bank_setting = any(row['posting'] for row in rows)
    bank, suspense = set(), set()
    for row in rows:
        name = (row['name'] or '').lower()
        if row['catalog'] or row['posting'] or (not has_bank_setting and row['code'] == '1010') or (
                row['account_type'] == 'asset' and any(word in name for word in config.BANK_WORDS)):
            bank.add(str(row['id']))
        if any(word in name for word in config.SUSPENSE_WORDS):
            suspense.add(str(row['id']))
    return bank, suspense


def _line(row, bank: set[str], suspense: set[str]) -> Line:
    account = str(row['account_id'])
    return Line(row['code'], row['name'], row['account_type'], row['debit'], row['credit'],
                bank=account in bank, suspense=account in suspense)


def _vendor_keys(db, tenant) -> tuple[dict[str, str], dict[str, str]]:
    """Supplier id -> name, and normalised name -> supplier id (so an unlinked scanned bill joins its supplier)."""
    rows = db.execute('SELECT id,vendor_name FROM vendors WHERE tenant_id=%s', (tenant,)).fetchall()
    names = {str(row['id']): row['vendor_name'] for row in rows}
    by_name = {}
    for row in rows:
        by_name.setdefault(normalize_vendor_name(row['vendor_name']), str(row['id']))
    return names, by_name


def typed_postings(db, tenant, bank, suspense, end: date) -> list[Posting]:
    rows = db.execute("""SELECT h.id,h.journal_id,h.document_type,h.document_number,h.document_date,h.total_amount,h.currency,
            h.vendor_id,h.customer_id,COALESCE(v.vendor_name,c.customer_name,h.contact_name) AS party,
            j.journal_date,l.line_number,l.account_id,l.debit,l.credit,a.code,a.name,a.account_type,
            (SELECT array_agg(x.target_document_id::text) FROM erp_document_allocations x
                WHERE x.tenant_id=h.tenant_id AND x.source_document_id=h.id AND x.status='active') AS targets
        FROM erp_document_headers h
        JOIN journal_headers j ON j.id=h.journal_id AND j.tenant_id=h.tenant_id AND j.status='posted'
        JOIN journal_lines l ON l.journal_id=j.id AND l.tenant_id=j.tenant_id
        JOIN ledger_accounts a ON a.id=l.account_id AND a.tenant_id=l.tenant_id
        LEFT JOIN vendors v ON v.id=h.vendor_id AND v.tenant_id=h.tenant_id
        LEFT JOIN customers c ON c.id=h.customer_id AND c.tenant_id=h.tenant_id
        WHERE h.tenant_id=%s AND h.status='ready' AND h.document_type=ANY(%s) AND j.journal_date<=%s
            AND NOT EXISTS (SELECT 1 FROM journal_headers undo WHERE undo.tenant_id=j.tenant_id
                AND undo.reversed_journal_id=j.id AND undo.status='posted')
        ORDER BY j.journal_date,h.id,l.line_number""", (tenant, TYPED_TYPES, end)).fetchall()
    grouped: dict[str, dict] = {}
    for row in rows:
        entry = grouped.setdefault(str(row['id']), {'row': row, 'lines': []})
        entry['lines'].append(_line(row, bank, suspense))
    postings = []
    for document_id, entry in grouped.items():
        row = entry['row']
        party_id = row['vendor_id'] or row['customer_id']
        postings.append(Posting(
            key=f'typed:{document_id}', kind=row['document_type'], number=row['document_number'],
            party_key=str(party_id) if party_id else None, party=row['party'], document_date=row['document_date'],
            ledger_date=row['journal_date'], total=row['total_amount'], currency=(row['currency'] or 'MYR').strip(),
            href=_href(row['document_type'], document_id, row['journal_id']), lines=tuple(entry['lines']),
            targets=frozenset(row['targets'] or ())))
    return postings


def scanned_bills(db, tenant, bank, suspense, end: date) -> list[Posting]:
    from services.routes.erp.posting import typed_copy_record_ids

    names, by_name = _vendor_keys(db, tenant)
    rows = db.execute("""SELECT r.id AS record_id,r.document_id,r.vendor_id,r.supplier_name,r.total_amount,r.currency,
            COALESCE(NULLIF(BTRIM(r.invoice_number),''),NULLIF(BTRIM(r.reference_number),''),d.document_code) AS number,
            r.invoice_date,j.id AS journal_id,j.journal_date,l.account_id,l.debit,l.credit,a.code,a.name,a.account_type
        FROM standardised_records r
        JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id AND d.excluded_at IS NULL
        JOIN journal_headers j ON j.tenant_id=r.tenant_id AND j.source_type='document' AND j.source_id=r.document_id
            AND j.status='posted' AND j.journal_date<=%s
        JOIN journal_lines l ON l.journal_id=j.id AND l.tenant_id=j.tenant_id
        JOIN ledger_accounts a ON a.id=l.account_id AND a.tenant_id=l.tenant_id
        WHERE r.tenant_id=%s AND r.is_current AND r.category='accounts_payable' AND d.kind IN ('bill','invoice')
            AND NOT EXISTS (SELECT 1 FROM journal_headers undo WHERE undo.tenant_id=j.tenant_id
                AND undo.reversed_journal_id=j.id AND undo.status='posted')
        ORDER BY j.journal_date,j.created_at,l.line_number""", (end, tenant)).fetchall()
    copies = typed_copy_record_ids(db, tenant, list({row['record_id'] for row in rows})) if rows else set()
    latest: dict[str, dict] = {}
    for row in rows:
        if row['record_id'] in copies:
            continue
        key = str(row['document_id'])
        entry = latest.get(key)
        if entry is None or entry['journal'] != row['journal_id']:
            if entry is not None and entry['row']['journal_date'] > row['journal_date']:
                continue
            entry = latest[key] = {'row': row, 'journal': row['journal_id'], 'lines': []}
        entry['lines'].append(_line(row, bank, suspense))
    postings = []
    for document_id, entry in latest.items():
        row = entry['row']
        vendor = str(row['vendor_id']) if row['vendor_id'] else by_name.get(normalize_vendor_name(row['supplier_name'] or ''))
        party_key = vendor or (f'name:{normalize_vendor_name(row["supplier_name"])}' if row['supplier_name'] else None)
        postings.append(Posting(
            key=f'scanned:{document_id}', kind='scanned-bill', number=row['number'] or 'no number', party_key=party_key,
            party=names.get(vendor) if vendor else row['supplier_name'], document_date=row['invoice_date'] or row['journal_date'],
            ledger_date=row['journal_date'], total=row['total_amount'] or Decimal('0'),
            currency=(row['currency'] or 'MYR').strip(), href=f'documents/{document_id}', lines=tuple(entry['lines'])))
    return postings


def settlement_payments(db, tenant, end: date) -> list[Posting]:
    """Payments to suppliers recorded against scanned bills (bank match or manual record), once their settlement
    journal is posted. A settlement made by a typed payment is that payment's own entry, so it is skipped."""
    names, by_name = _vendor_keys(db, tenant)
    rows = db.execute("""SELECT s.id,s.settlement_ref,s.settlement_date,s.amount,s.currency,
            array_agg(DISTINCT r.id::text) AS records,
            (array_agg(r.vendor_id::text ORDER BY r.vendor_id NULLS LAST))[1] AS vendor_id,
            min(r.supplier_name) AS supplier_name,(array_agg(r.document_id::text))[1] AS document_id
        FROM settlements s
        JOIN settlement_allocations a ON a.settlement_id=s.id AND a.tenant_id=s.tenant_id AND a.status='active'
        JOIN standardised_records r ON r.id=a.record_id AND r.tenant_id=a.tenant_id AND r.category='accounts_payable'
        WHERE s.tenant_id=%s AND s.direction='money_out' AND s.status='recorded' AND s.settlement_date<=%s
            AND EXISTS (SELECT 1 FROM journal_headers j WHERE j.tenant_id=s.tenant_id AND j.source_type='settlement'
                AND j.source_id=s.id AND j.status='posted')
            AND NOT EXISTS (SELECT 1 FROM erp_document_headers h WHERE h.tenant_id=s.tenant_id AND h.settlement_id=s.id)
        GROUP BY s.id""", (tenant, end)).fetchall()
    postings = []
    for row in rows:
        vendor = row['vendor_id'] or by_name.get(normalize_vendor_name(row['supplier_name'] or ''))
        party_key = vendor or (f'name:{normalize_vendor_name(row["supplier_name"])}' if row['supplier_name'] else None)
        postings.append(Posting(
            key=f'settlement:{row["id"]}', kind='purchase-payment', number=row['settlement_ref'], party_key=party_key,
            party=names.get(vendor) if vendor else row['supplier_name'], document_date=row['settlement_date'],
            ledger_date=row['settlement_date'], total=row['amount'], currency=(row['currency'] or 'MYR').strip(),
            href=f'documents/{row["document_id"]}', targets=frozenset(row['records'] or ())))
    return postings


def manual_journals(db, tenant, bank, suspense, start: date, end: date) -> list[Posting]:
    from services.routes.accounting.journal_sources import OPENING_JOURNAL

    opening = OPENING_JOURNAL.replace('COALESCE(original.idempotency_key,j.idempotency_key)', 'j.idempotency_key')
    rows = db.execute(f"""SELECT j.id,j.journal_date,j.description,l.account_id,l.debit,l.credit,a.code,a.name,
            a.account_type
        FROM journal_headers j
        JOIN journal_lines l ON l.journal_id=j.id AND l.tenant_id=j.tenant_id
        JOIN ledger_accounts a ON a.id=l.account_id AND a.tenant_id=l.tenant_id
        WHERE j.tenant_id=%s AND j.source_type='manual' AND j.status='posted' AND j.journal_date BETWEEN %s AND %s
            AND NOT ({opening})
            AND NOT EXISTS (SELECT 1 FROM journal_headers undo WHERE undo.tenant_id=j.tenant_id
                AND undo.reversed_journal_id=j.id AND undo.status='posted')
        ORDER BY j.journal_date,j.id,l.line_number""", (tenant, start, end)).fetchall()
    grouped: dict[str, dict] = {}
    for row in rows:
        entry = grouped.setdefault(str(row['id']), {'row': row, 'lines': []})
        entry['lines'].append(_line(row, bank, suspense))
    postings = []
    for journal_id, entry in grouped.items():
        row = entry['row']
        lines = tuple(entry['lines'])
        total = sum((line.debit for line in lines), Decimal('0'))
        postings.append(Posting(
            key=f'journal:{journal_id}', kind='manual', number=(row['description'] or 'Journal')[:60], party_key=None,
            party=None, document_date=row['journal_date'], ledger_date=row['journal_date'], total=total,
            href=journal_href(journal_id), lines=lines))
    return postings


def contact_balances(db, tenant, end: date) -> list[Balance]:
    """Each customer's and supplier's balance at `end`, computed exactly as the statement of account computes it
    (services/routes/reporting/statement.py), without its ageing footer."""
    from services.routes.reporting import statement

    balances = []
    for kind, table, column in (('customer', 'customers', 'customer_name'), ('supplier', 'vendors', 'vendor_name')):
        side = statement.SIDES[kind]
        for row in db.execute(f'SELECT id,{column} AS name,contact_code FROM {table} WHERE tenant_id=%s ORDER BY {column}',
                              (tenant,)).fetchall():
            contact = {'id': str(row['id']), 'kind': kind, 'name': row['name'], 'code': row['contact_code']}
            typed, _ = statement._typed(db, tenant, side, contact['id'], end)
            scanned, _, records, _ = statement._scanned(db, tenant, side, contact, end)
            settled, _ = statement._settled(db, tenant, side, records, end)
            opening, _ = statement._opening(db, tenant, side, contact, end)
            events = [e for e in typed + scanned + settled + opening if e['date'] <= end]
            if not events:
                continue
            total = sum((e['amount'] for e in events), Decimal('0'))
            balances.append(Balance(contact['id'], kind, row['name'], total, max(e['date'] for e in events)))
    return balances


def load(db, tenant, start: date, end: date) -> Books:
    bank, suspense = _flagged_accounts(db, tenant)
    typed = typed_postings(db, tenant, bank, suspense, end)
    scanned = scanned_bills(db, tenant, bank, suspense, end)
    in_period = [p for p in typed + scanned if start <= p.ledger_date <= end]
    manual = manual_journals(db, tenant, bank, suspense, start, end)
    payments = [p for p in typed if p.kind in PAYMENT_TYPES and p.party_key] + settlement_payments(db, tenant, end)
    return Books(
        bills=[p for p in typed if p.kind == 'bill'] + scanned,
        expenses=[p for p in in_period + manual if p.kind in EXPENSE_SOURCES],
        dated=[p for p in in_period + manual if p.kind in config.DATED_TYPES | {'bill', 'scanned-bill', 'invoice'}],
        payments=payments,
        journals=[p for p in typed if p.kind == 'journal-entry' and start <= p.ledger_date <= end] + manual,
        balances=contact_balances(db, tenant, end))
