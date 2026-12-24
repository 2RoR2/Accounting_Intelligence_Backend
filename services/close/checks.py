"""Pre-close review: nine checks, and a tenth when agents posted in the period, each pass or fail with a fix link.

| key                    | blocking | needs AI_ASSIST | passes when                                                     |
|------------------------|----------|-----------------|-----------------------------------------------------------------|
| documents_reviewed     | yes      | no              | every document dated in the period is approved                 |
| records_posted         | yes      | no              | no approved record or matched bank payment waits to be posted  |
| bank_matched           | yes      | no              | every bank line in the period is matched, classified or ignored|
| reconciliation_done    | yes      | no              | each bank account's reconciliation for the period is completed |
| bank_cash_positive     | yes      | no              | no bank or cash ledger account is below zero at period end     |
| contact_balances       | no       | no              | no customer owes a negative amount, no supplier is in debit    |
| suspense_empty         | yes      | no              | suspense / clearing accounts are zero at period end             |
| recurring_present      | no       | yes             | every regular supplier's bill for the period has arrived        |
| fraud_explained        | yes      | yes             | each Fraud Shield warning in the period has a recorded reason   |
| agent_postings_reviewed| yes      | no              | every daily batch of agent postings in the period is closed     |

A non-blocking check is a judgement call (a customer may have paid in advance, a supplier may have stopped), so it
shows but does not stop the sign-off. With AI_ASSIST off the two AI checks are "off": they are shown greyed and not
counted in the score. Everything here reads.

``agent_postings_reviewed`` (AG-17, plan 5.10) is listed only for a period that tier 2 agent items or a daily batch
touch, so a company with no agent posting keeps its nine checks. It fails while a batch of the period is open, or a
day of the period with agent postings has no batch yet; its evidence is everything the agents posted in the period,
as totals by account.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal

from services.close.common import (
    Period,
    day_label,
    ev,
    link,
    plural,
    rm,
    sentence,
    table_exists,
    unmatched_bank_lines,
)

DONE_STATUSES = frozenset({'validated', 'standardised', 'completed'})
WAITING_STATUSES = {'in_review': 'waiting for approval', 'exception': 'with an open exception',
                    'failed': 'that could not be read'}
FRAUD_SEVERITIES = frozenset({'high', 'medium'})
BANK_OR_CASH = r'\m(cash|bank|petty)\M'
SUSPENSE = r'(suspense|clearing|unallocated|unidentified|holding)'
MAX_EVIDENCE = 8
ZERO = Decimal('0.00')
logger = logging.getLogger(__name__)


def check(key: str, title: str, passed: bool | None, *, blocking: bool, detail: str, count: int = 0,
          fix: dict | None = None, evidence: list[dict] | None = None) -> dict:
    status = 'off' if passed is None else ('pass' if passed else 'fail')
    return {'key': key, 'title': title, 'status': status, 'blocking': blocking, 'detail': detail, 'count': count,
            'fix': None if status == 'pass' else fix, 'evidence': evidence or []}


# ---------------------------------------------------------------------------------------------------------------

def documents_reviewed(ctx, period: Period) -> dict:
    waiting = [doc for doc in ctx.docs
               if period.starts_on <= doc.when <= period.ends_on and doc.status not in DONE_STATUSES]
    by_status = defaultdict(int)
    for doc in waiting:
        by_status[WAITING_STATUSES.get(doc.status, 'to review')] += 1
    parts = [f'{count} {label}' for label, count in sorted(by_status.items(), key=lambda pair: -pair[1])]
    detail = (f'{plural(len(waiting), "document")} dated in {period.label} not approved yet: ' + ', '.join(parts) + '.'
              if waiting else f'Every document dated in {period.label} is approved.')
    evidence = [ev(doc.code, f'{doc.counterparty or "Unknown party"} · {day_label(doc.when)} · {doc.status}',
                   f'documents/{doc.id}' if doc.visible else None) for doc in waiting[:MAX_EVIDENCE]]
    return check('documents_reviewed', 'All documents reviewed', not waiting, blocking=True, detail=detail,
                 count=len(waiting), fix=link('Review documents', 'documents?lane=to-review'), evidence=evidence)


def records_posted(db, tenant, period: Period) -> dict:
    from services.routes.home.lanes import records_to_post

    records = []
    if table_exists(db, 'journal_headers') and table_exists(db, 'standardised_records'):
        records = db.execute(f"""SELECT r.document_id, d.document_code,
                CASE WHEN r.category='accounts_payable' THEN r.supplier_name ELSE r.buyer_name END AS party,
                COALESCE(r.invoice_date, r.created_at::date) AS day, r.total_amount, r.currency
            FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
                AND d.excluded_at IS NULL
            WHERE r.tenant_id=%s AND {records_to_post()}
              AND COALESCE(r.invoice_date, r.created_at::date) BETWEEN %s AND %s
            ORDER BY day""", (tenant, period.starts_on, period.ends_on)).fetchall()
    payments = 0
    if table_exists(db, 'bank_transactions') and table_exists(db, 'journal_headers'):
        from services.routes.accounting.routes import UNPOSTED_BANK_PAYMENT
        payments = db.execute(f"""SELECT count(*) AS n FROM bank_transactions t
            JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
            WHERE i.status='confirmed' AND t.tenant_id=%s AND t.posted_date BETWEEN %s AND %s
              AND {UNPOSTED_BANK_PAYMENT}""", (tenant, period.starts_on, period.ends_on)).fetchone()['n']
    parts = []
    if records:
        parts.append(f'{plural(len(records), "approved record")} not posted')
    if payments:
        parts.append(f'{plural(payments, "matched bank payment")} not posted')
    evidence = [ev(row['document_code'], f'{row["party"] or "-"} · {day_label(row["day"])} · '
                                         f'{rm(row["total_amount"], row["currency"])}',
                   f'documents/{row["document_id"]}') for row in records[:MAX_EVIDENCE]]
    fix = link('Post records', 'records?posting=to-post') if records else link('Post payments',
                                                                               'reconciliation?status=to-post')
    return check('records_posted', 'Nothing approved but unposted', not parts, blocking=True,
                 detail=(sentence(', '.join(parts)) + '. Post them so the ledger is complete.') if parts
                 else f'Every approved record and matched payment in {period.label} is in the ledger.',
                 count=len(records) + payments, fix=fix, evidence=evidence)


def bank_matched(db, tenant, period: Period) -> dict:
    if not table_exists(db, 'bank_transactions'):
        return check('bank_matched', 'Every bank line matched', True, blocking=True,
                     detail='No bank statements in AccordAI yet.')
    from services.routes.home.routes import _bank_predicates

    to_match, _explained = _bank_predicates(db)
    rows = db.execute(f"""SELECT t.id, t.posted_date, t.description, t.signed_amount_decimal AS amount, t.currency
        FROM bank_transactions t JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE i.status='confirmed' AND t.tenant_id=%s AND t.posted_date BETWEEN %s AND %s AND {to_match}
        ORDER BY t.posted_date, t.source_row""", (tenant, period.starts_on, period.ends_on)).fetchall()
    evidence = [ev(day_label(row['posted_date']), f'{rm(row["amount"], row["currency"])} · '
                                                  f'{(row["description"] or "")[:60]}', unmatched_bank_lines(period, row['id']))
                for row in rows[:MAX_EVIDENCE]]
    return check('bank_matched', 'Every bank line matched', not rows, blocking=True,
                 detail=(f'{plural(len(rows), "bank line")} in {period.label} still to match, classify or ignore.'
                         if rows else f'Every bank line in {period.label} is matched, classified or ignored.'),
                 count=len(rows), fix=link('Match bank lines', unmatched_bank_lines(period)), evidence=evidence)


def reconciliation_done(db, tenant, period: Period) -> dict:
    title, fix = 'Bank reconciliation completed', link('Open reconciliation', 'reconciliation')
    if not table_exists(db, 'bank_transactions'):
        return check('reconciliation_done', title, True, blocking=True, detail='No bank statements in AccordAI yet.')
    accounts = [row['ref'] for row in db.execute("""SELECT DISTINCT i.source_bank_account_ref AS ref
        FROM bank_imports i WHERE i.tenant_id=%s AND i.status='confirmed' ORDER BY 1""", (tenant,)).fetchall()]
    if not accounts:
        return check('reconciliation_done', title, True, blocking=True, detail='No bank statements in AccordAI yet.')
    periods = []
    if table_exists(db, 'bank_reconciliation_periods'):
        periods = db.execute("""SELECT id, bank_account_ref, starts_on, ends_on, status, signed_off_at
            FROM bank_reconciliation_periods WHERE tenant_id=%s AND starts_on <= %s AND ends_on >= %s
            ORDER BY bank_account_ref, starts_on""", (tenant, period.ends_on, period.starts_on)).fetchall()
    problems, evidence = [], []
    for ref in accounts:
        mine = [row for row in periods if row['bank_account_ref'] == ref]
        masked = '…' + ref[-4:] if len(ref) > 4 else ref
        if not mine:
            problems.append(f'no reconciliation for account {masked} covers {period.label}')
            evidence.append(ev(f'Account {masked}', 'No reconciliation started', 'reconciliation'))
            continue
        for row in mine:
            done = row['status'] == 'completed'
            if not done:
                problems.append(f'account {masked} ({day_label(row["starts_on"])} to {day_label(row["ends_on"])}) is not completed')
            evidence.append(ev(f'Account {masked}', f'{day_label(row["starts_on"])} to {day_label(row["ends_on"])} · '
                                                    f'{"completed" if done else "open"}', 'reconciliation'))
        if mine and max(row['ends_on'] for row in mine) < period.ends_on:
            problems.append(f'account {masked} is reconciled only to {day_label(max(r["ends_on"] for r in mine))}')
    return check('reconciliation_done', title, not problems, blocking=True,
                 detail=(sentence('; '.join(problems)) + '.') if problems
                 else f'Every bank account is reconciled to {day_label(period.ends_on)} and signed off.',
                 count=len(problems), fix=fix, evidence=evidence[:MAX_EVIDENCE])


def _ledger_balances(db, tenant, end: date, name_pattern: str, *, bank_accounts: bool) -> list[dict]:
    """Ledger balance (debit minus credit) at `end` of accounts whose name matches, plus (for bank) the accounts the
    company set as its bank posting or bank-account catalog accounts and the default bank code 1010. The balances are
    the balance sheet's (financial._account_balances): ringgit only, and a reversed journal and its reversal both
    count, each on its own date. An account with no entries is listed at zero."""
    if not table_exists(db, 'journal_headers'):
        return []
    extra = ''
    if bank_accounts:
        extra = """ OR a.code='1010' OR a.id IN (SELECT account_id FROM erp_posting_accounts WHERE tenant_id=%(tenant)s
                        AND purpose='bank')
                    OR a.id IN (SELECT ledger_account_id FROM erp_catalog_entries WHERE tenant_id=%(tenant)s
                        AND kind='bank-account' AND ledger_account_id IS NOT NULL)"""
        if not (table_exists(db, 'erp_posting_accounts') and table_exists(db, 'erp_catalog_entries')):
            extra = " OR a.code='1010'"
    kinds = "('asset')" if bank_accounts else "('asset','liability')"
    accounts = db.execute(f"""SELECT a.id, a.code, a.name FROM ledger_accounts a
        WHERE a.tenant_id=%(tenant)s AND a.account_type IN {kinds}
          AND ((a.name ~* %(pattern)s AND a.name !~* 'accumulated|depreciation'){extra})
        ORDER BY a.code""", {'tenant': tenant, 'pattern': name_pattern}).fetchall()
    if not accounts:
        return []
    from services.routes.reporting import financial

    posted = {row['account_id']: row['debit'] - row['credit'] for row in financial._account_balances(db, tenant, end)}
    return [{**account, 'balance': posted.get(account['id'], ZERO)} for account in accounts]


def _left_out_note(db, tenant, end: date, rows: list[dict]) -> str:
    """The sentence that says how many entries on these accounts are not in ringgit, so not in the balances."""
    from services.close import books_balance

    note = books_balance.left_out(db, tenant, end, [row['id'] for row in rows]) if rows else None
    return f' {note}: these balances are in ringgit.' if note else ''


def bank_cash_positive(db, tenant, period: Period) -> dict:
    rows = _ledger_balances(db, tenant, period.ends_on, BANK_OR_CASH, bank_accounts=True)
    negative = [row for row in rows if row['balance'] < 0]
    evidence = [ev(f'{row["code"]} {row["name"]}', rm(row['balance']), 'ledger') for row in (negative or rows)]
    note = _left_out_note(db, tenant, period.ends_on, rows)
    return check('bank_cash_positive', 'No negative bank or cash balance', not negative, blocking=True,
                 detail=((f'{plural(len(negative), "bank or cash account")} below zero on {day_label(period.ends_on)}. '
                         'A bank account cannot go below zero without an overdraft; a cash box never can. A payment '
                         'is probably posted to the wrong account or a deposit is missing.') if negative
                 else f'Bank and cash accounts are at or above zero on {day_label(period.ends_on)}.') + note,
                 count=len(negative), fix=link('Open the ledger', 'ledger'), evidence=evidence[:MAX_EVIDENCE])


def suspense_empty(db, tenant, period: Period) -> dict:
    """An account is empty when its ringgit balance is zero and so is what it holds in each other currency. Those are
    left out of the balance, so without the second rule a foreign entry could sit here unseen. Never added together."""
    from services.close import books_balance

    rows = _ledger_balances(db, tenant, period.ends_on, SUSPENSE, bank_accounts=False)
    held = defaultdict(list)
    for row in books_balance.left_out_balances(db, tenant, period.ends_on, [row['id'] for row in rows]) if rows else ():
        held[row['account_id']].append((row['balance'], row['currency']))
    open_rows = [row for row in rows if row['balance'] != 0 or held[row['id']]]
    evidence = [ev(f'{row["code"]} {row["name"]}', rm(amount, currency), 'ledger') for row in open_rows
                for amount, currency in ([(row['balance'], 'MYR')] if row['balance'] else []) + held[row['id']]]
    if not rows:
        detail = 'The chart of accounts has no suspense or clearing account.'
    elif open_rows:
        detail = (f'{plural(len(open_rows), "suspense or clearing account")} not at zero on '
                  f'{day_label(period.ends_on)}. Move each amount to the account it belongs to.')
    else:
        detail = f'Suspense and clearing accounts are at zero on {day_label(period.ends_on)}.'
    detail += _left_out_note(db, tenant, period.ends_on, rows)
    return check('suspense_empty', 'Suspense and clearing accounts empty', not open_rows, blocking=True, detail=detail,
                 count=len(open_rows), fix=link('Open the ledger', 'ledger'), evidence=evidence[:MAX_EVIDENCE])


# Typed documents that raise (+1) or lower (-1) what a contact owes, as in the statement of account.
CUSTOMER_SIGNS = {'invoice': 1, 'debit-note': 1, 'credit-note': -1, 'payment': -1, 'refund': 1}
SUPPLIER_SIGNS = {'bill': 1, 'purchase-debit-note': 1, 'purchase-credit-note': -1, 'purchase-payment': -1,
                  'purchase-refund': 1}


def _signs_sql(signs: dict[str, int]) -> str:
    return 'CASE h.document_type ' + ' '.join(f"WHEN '{kind}' THEN {sign}" for kind, sign in signs.items()) + ' END'


def contact_balances(db, tenant, period: Period) -> dict:
    """A customer with a credit balance (paid more than invoiced) or a supplier with a debit balance (paid more than
    billed). Typed documents find the candidates in one query each; the statement of account then confirms each
    candidate's closing balance with every source (scanned documents, settlements, opening balances)."""
    found = []
    if table_exists(db, 'erp_document_headers'):
        from services.routes.reporting.statement import statement

        for kind, column, signs, table, name_column in (
                ('customer', 'customer_id', CUSTOMER_SIGNS, 'customers', 'customer_name'),
                ('supplier', 'vendor_id', SUPPLIER_SIGNS, 'vendors', 'vendor_name')):
            candidates = db.execute(f"""SELECT h.{column} AS id, c.{name_column} AS name
                FROM erp_document_headers h JOIN {table} c ON c.id=h.{column} AND c.tenant_id=h.tenant_id
                WHERE h.tenant_id=%s AND h.status='ready' AND h.currency='MYR' AND h.document_date <= %s
                  AND h.document_type = ANY(%s)
                GROUP BY h.{column}, c.{name_column}
                HAVING SUM(({_signs_sql(signs)}) * h.total_amount) < 0
                ORDER BY 2 LIMIT 25""", (tenant, period.ends_on, list(signs))).fetchall()
            for row in candidates:
                try:
                    closing = statement(db, tenant, str(row['id']), period.starts_on, period.ends_on)['closingBalance']
                except Exception:
                    logger.info('Close check skipped a contact statement', exc_info=True)
                    continue
                if closing < 0:
                    found.append((kind, row, closing))
    evidence = [ev(row['name'], f'{"customer in credit" if kind == "customer" else "supplier in debit"} · '
                                f'{rm(-closing)}', f'contacts/{row["id"]}') for kind, row, closing in found]
    customers = sum(1 for kind, _row, _c in found if kind == 'customer')
    suppliers = len(found) - customers
    parts = ([plural(customers, 'customer') + ' paid more than invoiced'] if customers else []) + \
            ([plural(suppliers, 'supplier') + ' paid more than billed'] if suppliers else [])
    return check('contact_balances', 'No customer in credit or supplier in debit', not found, blocking=False,
                 detail=(sentence('; '.join(parts)) + '. It may be a deposit or prepayment; otherwise allocate '
                         'the payment or ask for a refund.') if found
                 else f'No customer is in credit and no supplier is in debit on {day_label(period.ends_on)}.',
                 count=len(found), fix=link('Open contacts', 'contacts'), evidence=evidence[:MAX_EVIDENCE])


def recurring_present(missing: list[dict], period: Period, *, ai: bool) -> dict:
    title = 'Expected recurring bills received'
    if not ai:
        return check('recurring_present', title, None, blocking=False,
                     detail='AI suggestions are turned off on this server, so regular bills are not predicted.')
    expected = [entry for entry in missing if entry['kind'] == 'recurring_bill']
    return check('recurring_present', title, not expected, blocking=False,
                 detail=(f'{plural(len(expected), "regular supplier")} has not billed for {period.label} yet. '
                         'Ask the client, or confirm the supplier has stopped.') if expected
                 else f'Every supplier who bills monthly has a bill dated in {period.label}.',
                 count=len(expected), fix=link('See missing documents', '#missing'),
                 evidence=[ev(entry['payee'], entry['reason']) for entry in expected[:MAX_EVIDENCE]])


def fraud_explained(db, tenant, ctx, period: Period, *, ai: bool) -> dict:
    title = 'No unexplained Fraud Shield warnings'
    if not ai:
        return check('fraud_explained', title, None, blocking=True,
                     detail='AI features are turned off on this server, so Fraud Shield did not run.')
    from services.insights import fraud

    acknowledged: dict[str, set[str]] = defaultdict(set)
    for row in db.execute("""SELECT resource, details FROM audit_logs WHERE tenant_id=%s AND action=%s""",
                          (tenant, fraud.ACKNOWLEDGED)).fetchall():
        try:
            codes = json.loads(row['details'] or '{}').get('codes') or []
        except ValueError:
            codes = []
        acknowledged[str(row['resource'])].update(str(code) for code in codes)
    open_flags = []
    for doc in ctx.docs:
        if not (period.starts_on <= doc.when <= period.ends_on):
            continue
        for found in fraud.check(doc, ctx):
            if found['severity'] in FRAUD_SEVERITIES and found['code'] not in acknowledged[doc.id]:
                open_flags.append((doc, found))
    evidence = [ev(f'{doc.code} · {found["title"]}', f'{doc.counterparty or "Unknown party"} · {found["severity"]}',
                   f'documents/{doc.id}' if doc.visible else None) for doc, found in open_flags[:MAX_EVIDENCE]]
    return check('fraud_explained', title, not open_flags, blocking=True,
                 detail=(f'{plural(len(open_flags), "Fraud Shield warning")} in {period.label} without a recorded '
                         'reason. Open each document, check it, and record why it is fine (or reject it).')
                 if open_flags else f'No open Fraud Shield warning on documents dated in {period.label}.',
                 count=len(open_flags),
                 fix=link('Open first warning', evidence[0]['href'] or 'documents') if evidence else None,
                 evidence=evidence)


def agent_postings_reviewed(db, tenant, period: Period) -> list[dict]:
    """AG-17: every daily batch of agent postings touching the period is closed. Empty when none touches it."""
    if not (table_exists(db, 'agent_review_batches') and table_exists(db, 'agent_action_events')):
        return []
    from services.agents import batches

    state = batches.period_state(db, tenant, period.starts_on, period.ends_on)
    if not state['applies']:
        return []
    waiting = [f'batch of {day_label(date.fromisoformat(b["date"]))} is open' for b in state['open']]
    waiting += [f'{day_label(date.fromisoformat(day))} has agent postings and no batch' for day in state['missing']]
    evidence = [ev(f'{row["code"]} {row["name"]}', f'debit {rm(Decimal(row["debit"] or "0"))} · '
                                                   f'credit {rm(Decimal(row["credit"] or "0"))}')
                for row in state['totals']]
    return [check('agent_postings_reviewed', 'Agent postings reviewed', not waiting, blocking=True,
                  detail=(sentence('; '.join(waiting[:MAX_EVIDENCE])) + '. Review and close each daily batch first.'
                          if waiting else f'Every daily batch of agent postings in {period.label} is closed.'),
                  count=len(waiting), fix=link('Review the daily batch', 'agents/batches'), evidence=evidence)]


def run_checks(db, tenant, period: Period, ctx, missing: list[dict], *, ai: bool) -> list[dict]:
    return [documents_reviewed(ctx, period), records_posted(db, tenant, period), bank_matched(db, tenant, period),
            reconciliation_done(db, tenant, period), bank_cash_positive(db, tenant, period),
            contact_balances(db, tenant, period), suspense_empty(db, tenant, period),
            recurring_present(missing, period, ai=ai), fraud_explained(db, tenant, ctx, period, ai=ai),
            *agent_postings_reviewed(db, tenant, period)]


def score(checks: list[dict]) -> dict:
    counted = [c for c in checks if c['status'] != 'off']
    passed = sum(1 for c in counted if c['status'] == 'pass')
    blocking = [c['key'] for c in counted if c['blocking'] and c['status'] == 'fail']
    return {'passed': passed, 'total': len(counted), 'percent': round(100 * passed / len(counted)) if counted else 0,
            'label': f'{passed} of {len(counted)} checks pass', 'blockingFailures': blocking}
