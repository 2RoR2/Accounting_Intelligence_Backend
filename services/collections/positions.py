"""What each customer owes and how late it is, from the same sources as the statement of account.

A customer's position at an as-of date is built from the statement of account's own pieces
(``reporting.statement._typed/_scanned/_settled/_opening``) and the AR ageing report (``financial._ageing``), matched
the way the statement's ageing footer matches them. So:

- each open invoice's outstanding amount already nets the payments and credit notes allocated to it (part-payments);
- payments and credit notes not allocated to any invoice ("unapplied credits") are netted from the overdue total;
- the balance equals the statement's closing balance, and the open items equal the ageing report's rows.

Ranking: overdue amount x age. Each overdue invoice adds outstanding x days overdue (RM-days); the sum is scaled by the
share of the overdue amount left after unapplied credits. Nothing here writes, sends or calculates tax.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from services.collections import config
from services.routes.reporting import financial
from services.routes.reporting import statement as soa

ZERO = Decimal('0.00')
ZONE = ZoneInfo('Asia/Kuala_Lumpur')
SIDE = soa.SIDES['customer']
PAYMENT_TYPES = {'payment'}


def _contact(row) -> dict:
    """The statement helpers' contact shape, from a customers row."""
    return {'id': str(row['id']), 'kind': 'customer', 'name': row['customer_name'], 'code': row.get('contact_code'),
            'email': row.get('email'), 'phone': row.get('phone')}


def _row_key(row) -> tuple:
    if row['source'] in ('typed', 'scanned'):
        return row['source'], row['itemId']
    return 'opening', soa._identifier(row['contactName'])


def _candidates(db, tenant, customers: dict[str, dict], rows: list[dict]) -> set[str]:
    """Customers that may own one of the ageing report's open items (refined exactly per customer later)."""
    found: set[str] = set()
    typed = [row['itemId'] for row in rows if row['source'] == 'typed' and row['itemId']]
    if typed:
        for row in db.execute("""SELECT customer_id FROM erp_document_headers
                WHERE tenant_id=%s AND id=ANY(%s::uuid[]) AND customer_id IS NOT NULL""", (tenant, typed)).fetchall():
            found.add(str(row['customer_id']))
    names: dict[str, set[str]] = defaultdict(set)
    labels: dict[str, set[str]] = defaultdict(set)
    for cid, row in customers.items():
        names[soa._normal(row['customer_name'])].add(cid)
        for label in (row.get('contact_code'), cid):
            if label:
                labels[soa._identifier(label)].add(cid)
    for row in rows:
        if row['source'] == 'scanned':
            found |= names.get(soa._normal(row['contactName']), set())
        elif row['source'] == 'opening':
            found |= labels.get(soa._identifier(row['contactName']), set())
    return found


def _invoice(row, event, as_of: date) -> dict:
    due = row['dueDate'] or row['documentDate']
    days = (as_of - due).days
    total = event['amount'] if event else row['outstanding']
    paid = max(ZERO, total - row['outstanding'])
    # documentType lets the page link a typed item to its own page (invoice or debit note); audit 2026-11-29.
    return {'id': row['itemId'], 'source': row['source'], 'documentType': event['type'] if event else None,
            'number': row['documentNumber'], 'date': row['documentDate'],
            'dueDate': row['dueDate'], 'total': total, 'paid': paid, 'outstanding': row['outstanding'],
            'daysOverdue': max(days, 0), 'overdue': days > 0, 'bucket': row['bucket']}


def position(db, tenant, customer_row, ageing_rows: list[dict], as_of: date) -> dict:
    contact = _contact(customer_row)
    typed, typed_unapplied = soa._typed(db, tenant, SIDE, contact['id'], as_of)
    scanned, scanned_unapplied, records, _due_gap = soa._scanned(db, tenant, SIDE, contact, as_of)
    settled, _unposted = soa._settled(db, tenant, SIDE, records, as_of)
    opening, opening_unapplied = soa._opening(db, tenant, SIDE, contact, as_of)
    events = typed + scanned + settled + opening
    by_key = {event['_key']: event for event in events if event['_key']}
    invoices = [_invoice(row, by_key[_row_key(row)], as_of) for row in ageing_rows if _row_key(row) in by_key]
    invoices.sort(key=lambda i: (i['dueDate'] or i['date'], i['date'], i['number'] or ''))
    overdue = [i for i in invoices if i['overdue']]
    overdue_gross = sum((i['outstanding'] for i in overdue), ZERO)
    unapplied = typed_unapplied + scanned_unapplied + opening_unapplied
    net = max(ZERO, overdue_gross - max(unapplied, ZERO))
    rm_days = sum((i['outstanding'] * i['daysOverdue'] for i in overdue), Decimal(0))
    score = int((rm_days * net / overdue_gross).to_integral_value()) if overdue_gross else 0
    oldest = max(overdue, key=lambda i: i['daysOverdue']) if overdue else None
    stage = config.stage_for(oldest['daysOverdue']) if oldest and net > 0 else None
    payments: dict[date, Decimal] = defaultdict(Decimal)
    for event in events:
        if event['type'] in PAYMENT_TYPES:
            payments[event['date']] += -event['amount']
    last_day = max(payments) if payments else None
    buckets = dict.fromkeys(financial.BUCKETS, ZERO)
    for i in invoices:
        buckets[i['bucket']] += i['outstanding']
    return {
        'customerId': contact['id'], 'name': contact['name'], 'code': contact['code'], 'asOf': as_of,
        'email': contact['email'], 'phone': contact['phone'],
        'balance': sum((event['amount'] for event in events), ZERO),
        'openItems': sum((i['outstanding'] for i in invoices), ZERO),
        'overdueGross': overdue_gross, 'unappliedCredits': unapplied, 'netOverdue': net,
        'notDue': sum((i['outstanding'] for i in invoices if not i['overdue']), ZERO),
        'partPaid': sum((i['paid'] for i in overdue), ZERO),
        'score': score, 'buckets': buckets,
        'daysOverdue': oldest['daysOverdue'] if oldest else 0,
        'oldest': ({k: oldest[k] for k in ('number', 'date', 'dueDate', 'daysOverdue', 'outstanding')}
                   if oldest else None),
        'stage': stage.key if stage else None, 'stageLabel': stage.label if stage else None,
        'lastPayment': {'date': last_day, 'amount': payments[last_day]} if last_day else None,
        'invoices': invoices, '_payments': dict(payments),
    }


def _customers(db, tenant, ids: list[str] | None = None) -> dict[str, dict]:
    sql = 'SELECT * FROM customers WHERE tenant_id=%s'
    params: list = [tenant]
    if ids is not None:
        sql += ' AND id=ANY(%s::uuid[])'
        params.append(ids)
    return {str(row['id']): row for row in db.execute(sql + ' ORDER BY customer_name', params).fetchall()}


def positions(db, tenant, as_of: date, *, customer_ids: list[str] | None = None) -> list[dict]:
    """Positions of the customers that have open receivable items at the as-of date (or of the given customers)."""
    ageing_rows = financial._ageing(db, tenant, as_of, 'receivables', ids=True)['rows']
    customers = _customers(db, tenant, customer_ids)
    wanted = set(customers) if customer_ids is not None else _candidates(db, tenant, customers, ageing_rows)
    return [position(db, tenant, customers[cid], ageing_rows, as_of) for cid in customers if cid in wanted]


# ------------------------------------------------------------------------------------------------ notes and promises

def local_date(moment) -> date:
    return moment.astimezone(ZONE).date()


def load_notes(db, tenant, customer_ids: list[str] | None = None) -> dict[str, list[dict]]:
    """Collections notes per customer id, newest first (they are audit_logs rows; nothing else stores them)."""
    sql = """SELECT id,resource,details,created_at,user_name,role FROM audit_logs
        WHERE tenant_id=%s AND action=%s AND resource LIKE 'customer:%%'"""
    params: list = [tenant, config.NOTE_ACTION]
    if customer_ids is not None:
        sql += ' AND resource=ANY(%s)'
        params.append([f'customer:{cid}' for cid in customer_ids])
    notes: dict[str, list[dict]] = defaultdict(list)
    for row in db.execute(sql + ' ORDER BY created_at DESC, id DESC', params).fetchall():
        try:
            details = json.loads(row['details'] or '{}')
        except ValueError:
            continue
        if not isinstance(details, dict) or details.get('type') not in config.NOTE_TYPES:
            continue
        notes[row['resource'].split(':', 1)[1]].append({
            'id': str(row['id']), 'type': details['type'], 'amount': details.get('amount'),
            'promisedDate': details.get('promisedDate'), 'channel': details.get('channel'),
            'text': details.get('text') or '', 'by': row['user_name'], 'role': row['role'],
            'at': row['created_at'], 'day': local_date(row['created_at'])})
    return notes


def _latest_open(notes: list[dict], kind: str) -> dict | None:
    """The newest note of a kind, unless a 'resolved' note came after it."""
    for note in notes:
        if note['type'] == 'resolved':
            return None
        if note['type'] == kind:
            return note
    return None


def promise_status(note: dict, pos: dict, as_of: date) -> dict:
    """kept: the promised amount was received from the day it was made (or nothing is overdue any more);
    open: not received yet and the date has not passed; broken: the date passed without it."""
    amount = Decimal(str(note['amount'] or '0'))
    promised = date.fromisoformat(note['promisedDate'])
    received = sum((paid for day, paid in pos['_payments'].items() if note['day'] <= day <= as_of), ZERO)
    if received >= amount or pos['netOverdue'] <= 0:
        status = 'kept'
    elif as_of <= promised:
        status = 'open'
    else:
        status = 'broken'
    return {'noteId': note['id'], 'amount': amount, 'promisedDate': promised, 'madeOn': note['day'], 'by': note['by'],
            'received': received, 'status': status, 'daysLate': max((as_of - promised).days, 0)}


def enrich(pos: dict, notes: list[dict], as_of: date) -> dict:
    """Add the follow-up state from the notes: last reminder, the active promise and an open dispute."""
    reminder = next((note for note in notes if note['type'] == 'reminder'), None)
    promise = _latest_open(notes, 'promise')
    dispute = _latest_open(notes, 'dispute')
    pos['lastReminder'] = ({'date': reminder['day'], 'channel': reminder['channel'], 'by': reminder['by'],
                            'daysAgo': (as_of - reminder['day']).days} if reminder else None)
    pos['daysSinceReminder'] = pos['lastReminder']['daysAgo'] if reminder else None
    pos['promise'] = promise_status(promise, pos, as_of) if promise else None
    pos['dispute'] = {'reason': dispute['text'], 'since': dispute['day'], 'by': dispute['by']} if dispute else None
    return pos


def public(pos: dict, *, detail: bool = False) -> dict:
    hidden = {'_payments'} | (set() if detail else {'invoices'})
    return {k: v for k, v in pos.items() if k not in hidden}


def overview(db, tenant, as_of: date) -> dict:
    """GET /api/collections: overdue customers ranked by amount x age, and the summary tiles."""
    found = [p for p in positions(db, tenant, as_of) if p['netOverdue'] > 0]
    notes = load_notes(db, tenant, [p['customerId'] for p in found])
    for pos in found:
        enrich(pos, notes.get(pos['customerId'], []), as_of)
    found.sort(key=lambda p: (-p['score'], -p['netOverdue'], p['name']))
    week_end = as_of + timedelta(days=config.PROMISE_HORIZON_DAYS)
    promised = [p['promise'] for p in found if p['promise'] and p['promise']['status'] == 'open'
                and p['promise']['promisedDate'] <= week_end]
    broken = [p for p in found if p['promise'] and p['promise']['status'] == 'broken']
    stages = {stage.key: 0 for stage in config.STAGES}
    for pos in found:
        stages[pos['stage']] += 1
    return {
        'asOf': as_of, 'currency': 'MYR', 'stages': config.stage_ranges(),
        'summary': {
            'totalOverdue': sum((p['netOverdue'] for p in found), ZERO),
            'customersOverdue': len(found),
            'promisedThisWeek': sum((p['amount'] - p['received'] for p in promised), ZERO),
            'promisesThisWeek': len(promised),
            'brokenPromises': len(broken),
            'disputed': sum(1 for p in found if p['dispute']),
            'byStage': stages,
        },
        'customers': [public(p) for p in found],
    }


def detail(db, tenant, customer_id: str, as_of: date) -> dict | None:
    found = positions(db, tenant, as_of, customer_ids=[customer_id])
    if not found:
        return None
    pos = found[0]
    notes = load_notes(db, tenant, [customer_id]).get(customer_id, [])
    enrich(pos, notes, as_of)
    return {**public(pos, detail=True), 'asOf': as_of, 'currency': 'MYR', 'stages': config.stage_ranges(),
            'notes': [{k: v for k, v in note.items() if k != 'day'} for note in notes[:config.NOTES_SHOWN]]}
