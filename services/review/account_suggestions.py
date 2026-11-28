"""Suggested expense account for a scanned supplier bill, from this company's own posted history (no AI model).

A scanned bill or supplier invoice posts its net amount to one expense account: the supplier's default expense
account when it has one, otherwise the company's default expense account (``posting.plan_for_scanned``). This module
looks at the bills already posted for the same supplier and says which expense account they used, how often and when,
so the accountant can see whether the account this bill will post to matches the supplier's history.

Deterministic and explainable: every suggestion carries counts, a date and plain reasons. Nothing here writes.
Applying a suggestion is a separate, explicit action by a person (services/routes/review/account_suggestions.py).

Sources, all tenant-scoped:
  * posted journals of this supplier's approved scanned bills (standardised records linked to the supplier, or with
    no link and exactly the supplier's name), and of its typed bills (erp_document_headers, document_type 'bill');
  * the supplier's default expense account (vendors.default_expense_account_id).
Only active expense accounts are suggested, because only those can be a supplier default.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from validation.matching.vendor_matching import find_vendor_match, normalize_vendor_name

RECENT_BILLS = 10          # the history window: the supplier's last N posted bills
HIGH_SHARE, HIGH_MIN = 0.8, 3
MEDIUM_SHARE, MEDIUM_MIN = 0.5, 2
SUGGESTABLE_KINDS = {'bill', 'invoice'}  # the kinds that post to a supplier default (posting.plan_for_scanned)
MAX_ALTERNATIVES = 2


@dataclass(frozen=True)
class PostedBill:
    """One posted bill of the supplier: when it was posted and which expense accounts it debited."""
    key: str
    posted_on: date
    account_ids: frozenset[str]


@dataclass
class Candidate:
    account_id: str
    code: str
    name: str
    used_on: int = 0
    last_used: date | None = None
    is_default: bool = False
    reasons: list[str] = field(default_factory=list)
    confidence: str = 'low'


def _day(value: date | None) -> str:
    return f'{value.day} {value:%b %Y}' if value else ''


def confidence(used_on: int, out_of: int, is_default: bool) -> str:
    """high: at least 3 of the recent bills and 80% of them; medium: at least 2 and half of them, or a supplier
    default set by a person; low: anything else (one bill, or a minority of the history)."""
    share = used_on / out_of if out_of else 0.0
    if used_on >= HIGH_MIN and share >= HIGH_SHARE:
        return 'high'
    if used_on >= MEDIUM_MIN and share >= MEDIUM_SHARE:
        return 'medium'
    if is_default:
        return 'medium'
    return 'low'


def rank(bills: list[PostedBill], accounts: dict[str, dict], default_account_id: str | None,
         supplier_name: str) -> list[Candidate]:
    """Candidates, best first. ``accounts`` holds the active expense accounts by id ({'code','name'}); anything else
    is ignored. Order: bills used on (most first), then the latest use, then the supplier default, then the code."""
    recent = sorted(bills, key=lambda bill: (bill.posted_on, bill.key), reverse=True)[:RECENT_BILLS]
    out_of = len(recent)
    found: dict[str, Candidate] = {}
    for bill in recent:
        for account_id in bill.account_ids:
            if account_id not in accounts:
                continue
            entry = found.setdefault(account_id, Candidate(account_id, accounts[account_id]['code'],
                                                           accounts[account_id]['name']))
            entry.used_on += 1
            entry.last_used = bill.posted_on if entry.last_used is None else max(entry.last_used, bill.posted_on)
    if default_account_id and default_account_id in accounts:
        found.setdefault(default_account_id, Candidate(default_account_id, accounts[default_account_id]['code'],
                                                       accounts[default_account_id]['name'])).is_default = True
    ranked = sorted(found.values(), key=lambda c: (-c.used_on, -(c.last_used or date.min).toordinal(),
                                                   not c.is_default, c.code))
    noun = 'bill' if out_of == 1 else 'bills'
    for candidate in ranked:
        if candidate.used_on:
            candidate.reasons.append(f'Used on {candidate.used_on} of the last {out_of} posted {supplier_name} {noun}, '
                                     f'last on {_day(candidate.last_used)}')
        elif out_of:
            candidate.reasons.append(f'Not used on the last {out_of} posted {supplier_name} {noun}')
        if candidate.is_default:
            candidate.reasons.append(f"{supplier_name}'s default expense account")
        candidate.confidence = confidence(candidate.used_on, out_of, candidate.is_default)
    return ranked


# ------------------------------------------------------------------ database reads (all scoped by tenant)

def match_supplier(db, tenant_id, observed_name):
    """The supplier on the list this bill names, or None: approved supplier memory first, then an exact match on
    the normalised name (the same rule standardisation uses to link a record to a supplier)."""
    from security.supplier_memory import lookup
    if not normalize_vendor_name(observed_name or ''):
        return None
    remembered = lookup(db, tenant_id, observed_name)
    vendor_id = remembered['vendor_id'] if remembered else None
    if not vendor_id:
        vendors = db.execute('SELECT id,vendor_name FROM vendors WHERE tenant_id=%s ORDER BY id', (tenant_id,)).fetchall()
        match = find_vendor_match(observed_name, vendors) if vendors else None
        vendor_id = match['vendor_id'] if match and match['status'] == 'ACCEPT' else None
    if not vendor_id:
        return None
    return db.execute('SELECT id,vendor_name,default_expense_account_id,is_active FROM vendors WHERE id=%s AND tenant_id=%s',
                      (vendor_id, tenant_id)).fetchone()


def posted_bills(db, tenant_id, vendor, exclude_document_id=None) -> list[PostedBill]:
    """The supplier's posted bills (scanned and typed) with the expense accounts each one debited."""
    scanned = db.execute("""SELECT r.document_id,r.vendor_id,r.supplier_name,j.journal_date,l.account_id
        FROM standardised_records r
        JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
        JOIN journal_headers j ON j.tenant_id=r.tenant_id AND j.source_type='document' AND j.source_id=r.document_id
            AND j.status='posted'
        JOIN journal_lines l ON l.journal_id=j.id AND l.tenant_id=j.tenant_id AND l.debit>0
        JOIN ledger_accounts a ON a.id=l.account_id AND a.tenant_id=l.tenant_id AND a.account_type='expense'
        WHERE r.tenant_id=%s AND r.is_current AND r.category='accounts_payable' AND d.kind IN ('bill','invoice')
            AND (r.vendor_id=%s OR r.vendor_id IS NULL) AND (%s::uuid IS NULL OR r.document_id<>%s::uuid)""",
                         (tenant_id, vendor['id'], exclude_document_id, exclude_document_id)).fetchall()
    wanted = normalize_vendor_name(vendor['vendor_name'])
    typed = db.execute("""SELECT h.id,j.journal_date,l.account_id FROM erp_document_headers h
        JOIN journal_headers j ON j.tenant_id=h.tenant_id AND j.source_type='erp_document' AND j.source_id=h.id
            AND j.status='posted'
        JOIN journal_lines l ON l.journal_id=j.id AND l.tenant_id=j.tenant_id AND l.debit>0
        JOIN ledger_accounts a ON a.id=l.account_id AND a.tenant_id=l.tenant_id AND a.account_type='expense'
        WHERE h.tenant_id=%s AND h.document_type='bill' AND h.vendor_id=%s""", (tenant_id, vendor['id'])).fetchall()
    grouped: dict[str, tuple[date, set]] = {}

    def add(key, row):
        posted_on, accounts = grouped.get(key, (row['journal_date'], set()))
        accounts.add(str(row['account_id']))
        grouped[key] = (max(posted_on, row['journal_date']), accounts)

    for row in scanned:
        if row['vendor_id'] is None and normalize_vendor_name(row['supplier_name'] or '') != wanted:
            continue
        add(f"scanned:{row['document_id']}", row)
    for row in typed:
        add(f"typed:{row['id']}", row)
    return [PostedBill(key, posted_on, frozenset(accounts)) for key, (posted_on, accounts) in grouped.items()]


def expense_accounts(db, tenant_id) -> dict[str, dict]:
    rows = db.execute("""SELECT id,code,name FROM ledger_accounts
        WHERE tenant_id=%s AND is_active AND account_type='expense'""", (tenant_id,)).fetchall()
    return {str(row['id']): {'code': row['code'], 'name': row['name']} for row in rows}


def account_dto(candidate: Candidate) -> dict:
    return {'accountId': candidate.account_id, 'code': candidate.code, 'name': candidate.name,
            'confidence': candidate.confidence, 'reasons': candidate.reasons, 'usedOn': candidate.used_on,
            'lastUsed': candidate.last_used.isoformat() if candidate.last_used else None,
            'isSupplierDefault': candidate.is_default}


def _current_account(db, tenant_id, accounts, default_id):
    """The expense account this bill posts to today: the supplier default, else the company default."""
    from fastapi import HTTPException
    from services.routes.erp import posting
    if default_id in accounts:
        return {'accountId': default_id, **accounts[default_id], 'source': 'supplier_default'}
    try:
        fallback = posting.default_account(db, tenant_id, 'expense')
    except HTTPException:
        return None
    return {'accountId': str(fallback['id']), 'code': fallback['code'], 'name': fallback['name'],
            'source': 'company_default'}


def suggestions(db, tenant_id, document, supplier_value) -> dict:
    """The response body for one document. ``supplier_value`` is the supplier the bill names (current version).

    status: 'suggested' (the best account differs from what the bill posts to now), 'applied' (it is already the
    supplier default), 'no_history', 'no_supplier' or 'not_applicable'."""
    result = {'documentId': str(document['id']), 'contentRevision': document['content_revision'], 'scope': 'document',
              'status': 'not_applicable', 'message': None, 'supplier': None, 'suggestion': None, 'alternatives': [],
              'currentAccount': None, 'outOf': 0}
    if document['category'] != 'accounts_payable' or document['kind'] not in SUGGESTABLE_KINDS:
        result['message'] = 'Account suggestions are for supplier bills and invoices.'
        return result
    vendor = match_supplier(db, tenant_id, supplier_value)
    if not vendor:
        result.update(status='no_supplier', message='The supplier on this bill is not on the supplier list, '
                                                    'so there is no history to suggest from.')
        return result
    result['supplier'] = {'id': str(vendor['id']), 'name': vendor['vendor_name']}
    accounts = expense_accounts(db, tenant_id)
    default_id = str(vendor['default_expense_account_id']) if vendor['default_expense_account_id'] else None
    bills = posted_bills(db, tenant_id, vendor, exclude_document_id=str(document['id']))
    ranked = rank(bills, accounts, default_id, vendor['vendor_name'])
    result['outOf'] = min(len(bills), RECENT_BILLS)
    result['currentAccount'] = _current_account(db, tenant_id, accounts, default_id)
    if not ranked:
        result.update(status='no_history', message=f"No posted {vendor['vendor_name']} bills yet and no default "
                                                   'expense account on the supplier, so there is nothing to suggest.')
        return result
    top = ranked[0]
    result.update(status='applied' if top.is_default else 'suggested', suggestion=account_dto(top),
                  alternatives=[account_dto(c) for c in ranked[1:1 + MAX_ALTERNATIVES]])
    return result
