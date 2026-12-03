"""Missing documents for a period: what the accountant would otherwise chase by reading the bank statement line by line.

Three kinds, each with a plain reason, evidence links and a severity:

* ``bank_payment``: money left the bank in the period and nothing explains it. The line is not matched, ignored,
  classified (a fee or interest coded to an account) or recorded as a money-out document, no settlement covers it,
  and no open bill of the same amount is waiting to be matched (that is a matching job, not a missing document;
  the AI Inbox's bank match card proposes it).
* ``cash_withdrawal``: the same, for an ATM or counter cash withdrawal. The client needs receipts for what the cash
  paid for, not a supplier bill.
* ``recurring_bill`` (AI_ASSIST only): a supplier billed in each of the last 3 months, but nothing is dated in this
  period. The expected day and amount are the medians of those bills. In the current month a bill is expected only
  once its usual day (plus 3 days' grace) has passed. It is a suggestion: the supplier may have stopped.

Everything here reads. Amounts are stored values; nothing is calculated for tax.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median

from services.close.common import (
    Period,
    day_label,
    ev,
    link,
    month_bounds,
    ordinal,
    plural,
    previous_months,
    rm,
    short,
    table_exists,
    unmatched_bank_lines,
)
from services.routes.home.lanes import (
    APPROVED_RECORD,
    BANK_LINE_CLASSIFIED,
    OUTSTANDING,
)
from validation.matching.vendor_matching import normalize_vendor_name

LOOKBACK_MONTHS = 3
GRACE_DAYS = 3
LARGE_PAYMENT = Decimal(1000)
MAX_LINES = 500
CASH_WITHDRAWAL = re.compile(r'\b(atm|cdm)\b|cash\s*(withdrawal|wdl|w/d|out)\b|\bwithdraw|tarik\s+tunai',
                             re.IGNORECASE)
SEVERITY_ORDER = {'high': 0, 'medium': 1, 'low': 2}


def fingerprint(kind: str, key: str) -> str:
    return hashlib.sha256(f'CLOSE|{kind}|{key}'.encode()).hexdigest()[:20]


# ---------------------------------------------------------------------------------------------------------------
# Bank lines with no document
# ---------------------------------------------------------------------------------------------------------------

def _unexplained_money_out(db, tenant, period: Period) -> list[dict]:
    if not all(table_exists(db, name) for name in ('bank_transactions', 'bank_imports', 'settlements')):
        return []
    classified = BANK_LINE_CLASSIFIED if table_exists(db, 'current_bank_coding') else 'FALSE'
    return db.execute(f"""SELECT t.id, t.posted_date, t.description, t.reference, t.debit_decimal AS amount,
            COALESCE(t.currency, 'MYR') AS currency
        FROM bank_transactions t JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE t.tenant_id=%s AND i.status='confirmed' AND t.direction='money_out'
          AND t.posted_date BETWEEN %s AND %s
          AND t.status IN ('imported','needs_review') AND t.recorded_document_id IS NULL AND NOT {classified}
          AND NOT EXISTS (SELECT 1 FROM settlements s
              JOIN settlement_allocations a ON a.settlement_id=s.id AND a.tenant_id=s.tenant_id AND a.status='active'
              WHERE s.tenant_id=t.tenant_id AND s.source_type='bank_import' AND s.source_id=t.id
                AND s.status='recorded'
                AND NOT EXISTS (SELECT 1 FROM settlement_allocations undo WHERE undo.tenant_id=a.tenant_id
                    AND undo.reverses_allocation_id=a.id))
        ORDER BY t.posted_date, t.source_row LIMIT %s""",
                      (tenant, period.starts_on, period.ends_on, MAX_LINES)).fetchall()


def _open_bill_amounts(db, tenant) -> set[tuple[Decimal, str]]:
    """(amount, currency) of every bill still waiting to be paid, scanned or typed. A bank payment of exactly one of
    these amounts most likely pays it, so it needs matching rather than a document from the client."""
    amounts: set[tuple[Decimal, str]] = set()
    if table_exists(db, 'standardised_records'):
        for row in db.execute(f"""SELECT {OUTSTANDING} AS outstanding, COALESCE(r.currency,'MYR') AS currency
                FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
                WHERE r.tenant_id=%s AND {APPROVED_RECORD} AND r.category='accounts_payable'
                  AND d.excluded_at IS NULL AND {OUTSTANDING} > 0""", (tenant,)).fetchall():
            amounts.add((Decimal(row['outstanding']).quantize(Decimal('0.01')), row['currency'].strip()))
    if table_exists(db, 'erp_document_headers'):
        for row in db.execute("""SELECT h.total_amount - COALESCE((SELECT SUM(a.amount) FROM erp_document_allocations a
                    WHERE a.tenant_id=h.tenant_id AND a.target_document_id=h.id AND a.reversed_at IS NULL), 0)
                    AS outstanding, h.currency
                FROM erp_document_headers h
                WHERE h.tenant_id=%s AND h.document_type='bill' AND h.status='ready'""", (tenant,)).fetchall():
            if row['outstanding'] and row['outstanding'] > 0:
                amounts.add((Decimal(row['outstanding']).quantize(Decimal('0.01')), row['currency'].strip()))
    return amounts


def bank_items(db, tenant, period: Period) -> list[dict]:
    lines = _unexplained_money_out(db, tenant, period)
    if not lines:
        return []
    open_bills = _open_bill_amounts(db, tenant)
    items = []
    for line in lines:
        amount = Decimal(line['amount'] or 0)
        currency = (line['currency'] or 'MYR').strip()
        text = short(line['description'] or line['reference'] or 'Bank payment')
        bank_ev = ev('Bank line', f'{day_label(line["posted_date"])} · {rm(amount, currency)} · {text}',
                     unmatched_bank_lines(period, line['id']))
        if CASH_WITHDRAWAL.search(f'{line["description"] or ""} {line["reference"] or ""}'):
            items.append({
                'id': fingerprint('cash_withdrawal', str(line['id'])), 'kind': 'cash_withdrawal',
                'severity': 'medium', 'date': line['posted_date'].isoformat(), 'amount': f'{amount:.2f}',
                'currency': currency, 'payee': text,
                'need': 'receipts for what the cash was spent on',
                'reason': (f'{rm(amount, currency)} was withdrawn in cash on {day_label(line["posted_date"])} and no '
                           'receipt or record explains what it paid for.'),
                'evidence': [bank_ev], 'fix': link('Open bank line', unmatched_bank_lines(period, line['id'])),
                'bankTransactionId': str(line['id']), 'basis': 'Bank statement'})
            continue
        if (amount, currency) in open_bills:
            continue  # An open bill of this exact amount is waiting: match it on the Reconcile page.
        items.append({
            'id': fingerprint('bank_payment', str(line['id'])), 'kind': 'bank_payment',
            'severity': 'high' if amount >= LARGE_PAYMENT else 'medium', 'date': line['posted_date'].isoformat(),
            'amount': f'{amount:.2f}', 'currency': currency, 'payee': text,
            'need': 'the bill, invoice or receipt for this payment',
            'reason': (f'{rm(amount, currency)} left the bank on {day_label(line["posted_date"])} ("{text}"), and no '
                       'bill, receipt or record in AccordAI matches it.'),
            'evidence': [bank_ev], 'fix': link('Open bank line', unmatched_bank_lines(period, line['id'])),
            'bankTransactionId': str(line['id']), 'basis': 'Bank statement'})
    return items


# ---------------------------------------------------------------------------------------------------------------
# Expected recurring bills (AI_ASSIST)
# ---------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Bill:
    party_key: str
    name: str
    when: date
    total: Decimal | None
    currency: str
    href: str
    label: str


def _supplier_bills(db, tenant, ctx) -> list[Bill]:
    """Every supplier bill AccordAI has, received or approved: scanned (from Fraud Shield's document context, which
    already prefers a person's correction) and typed. A bill that arrived but is not reviewed still counts as
    received."""
    bills = []
    for doc in ctx.docs:
        if doc.category == 'accounts_payable' and doc.kind in {'invoice', 'bill'} and doc.party_key:
            bills.append(Bill(doc.party_key, doc.counterparty or doc.party_key, doc.when, doc.total,
                              (doc.currency or 'MYR').strip(), f'documents/{doc.id}', doc.number or doc.code))
    if table_exists(db, 'erp_document_headers'):
        for row in db.execute("""SELECT h.id, h.document_number, h.document_date, h.total_amount, h.currency,
                    COALESCE(v.vendor_name, h.contact_name) AS supplier
                FROM erp_document_headers h LEFT JOIN vendors v ON v.id=h.vendor_id AND v.tenant_id=h.tenant_id
                WHERE h.tenant_id=%s AND h.document_type='bill' AND h.status<>'void'""", (tenant,)).fetchall():
            key = normalize_vendor_name(row['supplier'] or '')
            if key:
                bills.append(Bill(key, row['supplier'], row['document_date'], row['total_amount'],
                                  (row['currency'] or 'MYR').strip(), f'purchases/{row["id"]}', row['document_number']))
    return bills


def _amount_phrase(amounts: list[Decimal], currency: str) -> tuple[str, Decimal]:
    typical = Decimal(median(amounts)).quantize(Decimal('0.01'))
    low, high = min(amounts), max(amounts)
    if typical and all(abs(value - typical) <= typical * Decimal('0.2') for value in amounts):
        return f'about {rm(typical, currency)}', typical
    return f'between {rm(low, currency)} and {rm(high, currency)}', typical


def recurring_items(db, tenant, period: Period, ctx, today: date) -> list[dict]:
    months = previous_months(period.starts_on, LOOKBACK_MONTHS)
    by_party: dict[str, list[Bill]] = defaultdict(list)
    for bill in _supplier_bills(db, tenant, ctx):
        by_party[bill.party_key].append(bill)
    items = []
    for party_key, bills in by_party.items():
        if any(period.starts_on <= bill.when <= period.ends_on for bill in bills):
            continue
        history: dict[tuple[int, int], Bill] = {}
        for bill in sorted(bills, key=lambda b: b.when):
            history.setdefault((bill.when.year, bill.when.month), bill)  # the first bill of each month
        if not all(month in history for month in months):
            continue
        recent = [history[month] for month in months]
        day = int(median(bill.when.day for bill in recent))
        last_day = month_bounds(period.ends_on.year, period.ends_on.month)[1].day
        expected = period.ends_on.replace(day=min(day, last_day))
        expected = max(expected, period.starts_on)
        if today <= period.ends_on and today.toordinal() < expected.toordinal() + GRACE_DAYS:
            continue  # Not due yet this month.
        currency = recent[0].currency
        amounts = [bill.total for bill in recent if bill.total is not None]
        phrase, typical = _amount_phrase(amounts, currency) if amounts else ('an unknown amount', Decimal(0))
        name = max(recent, key=lambda b: b.when).name
        month_names = ', '.join(date(y, m, 1).strftime('%b') for y, m in reversed(months))
        items.append({
            'id': fingerprint('recurring_bill', f'{party_key}|{period.code}'), 'kind': 'recurring_bill',
            'severity': 'medium', 'date': expected.isoformat(), 'amount': f'{typical:.2f}', 'currency': currency,
            'payee': name, 'need': f'the {period.month_name} bill',
            'reason': (f'{name} billed {LOOKBACK_MONTHS} of the last {LOOKBACK_MONTHS} months ({month_names}) around '
                       f'the {ordinal(day)}, {phrase}; nothing for {period.month_name} yet.'),
            'evidence': [ev(f'{day_label(bill.when)} bill', f'{bill.label} · {rm(bill.total, bill.currency)}',
                            bill.href) for bill in reversed(recent)],
            'fix': link('Upload the bill', 'upload'), 'basis': 'Pattern', 'expectedDay': day,
            'months': [f'{y:04d}-{m:02d}' for y, m in reversed(months)]})
    items.sort(key=lambda item: (item['date'], item['payee']))
    return items


# ---------------------------------------------------------------------------------------------------------------
# All of them
# ---------------------------------------------------------------------------------------------------------------

def missing_documents(db, tenant, period: Period, ctx, today: date, *, ai: bool) -> list[dict]:
    items = bank_items(db, tenant, period)
    if ai:
        items += recurring_items(db, tenant, period, ctx, today)
    items.sort(key=lambda item: (SEVERITY_ORDER[item['severity']], item['date'], item['payee']))
    return items


def summary_text(items: list[dict]) -> str:
    counts = defaultdict(int)
    for entry in items:
        counts[entry['kind']] += 1
    parts = []
    if counts['bank_payment']:
        parts.append(plural(counts['bank_payment'], 'bank payment') + ' with no document')
    if counts['cash_withdrawal']:
        parts.append(plural(counts['cash_withdrawal'], 'cash withdrawal') + ' with no receipts')
    if counts['recurring_bill']:
        parts.append(plural(counts['recurring_bill'], 'regular bill') + ' not received')
    return ', '.join(parts)
