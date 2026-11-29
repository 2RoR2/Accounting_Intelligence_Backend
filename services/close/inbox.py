"""The close assistant's AI Inbox cards (registered in services/insights/inbox.build_inbox).

* CLOSE_BLOCKER: the suggested period has checks that block sign-off ("Close October 2026: 3 checks block · 6 of 9
  checks pass"), each with its fix link, and a link to the close page. Since the audit of 29 Nov (R1) this replaces the
  old card that counted the Today page's month-end steps for the current month, so the inbox, the Dashboard line and
  the close page show the same period, score and checks.
* CLOSE_MISSING_DOCS: the suggested period still has documents to ask the client for. Carries the copy-only request
  list as its draft; AccordAI sends nothing.
* CLOSE_READY: every blocking check passes and the accounting period is open, so a local admin can sign off.

Every card carries ``close`` (services.close.service.status_dto), which the inbox summary tile reads. A failure in the
close assistant must not take the inbox down: the builder runs inside a savepoint and returns no cards if it fails.
"""
from __future__ import annotations

import logging
from datetime import date

from services.close.common import ev, short

logger = logging.getLogger(__name__)

# Sort position of the two kinds after the existing ones (FRAUD_SHIELD … CLOSE_BLOCKER).
KIND_ORDER = {'CLOSE_MISSING_DOCS': 5, 'CLOSE_READY': 6}


def _register_order() -> None:
    from services.insights import inbox
    for kind, order in KIND_ORDER.items():
        inbox.KIND_ORDER.setdefault(kind, order)


def items(db, user, ctx, today: date) -> list[dict]:
    from services.close.service import build_close
    from services.insights.inbox import item, link

    _register_order()
    db.execute('SAVEPOINT close_inbox')
    try:
        state = build_close(db, user, None, today=today, ctx=ctx)
    except Exception:
        logger.exception('Close assistant cards skipped')
        db.execute('ROLLBACK TO SAVEPOINT close_inbox')
        return []
    db.execute('RELEASE SAVEPOINT close_inbox')
    period = state['period']
    status = state['status']
    page = f'close?period={period["code"]}'
    cards = []
    if status['blocking'] and period['status'] != 'closed':
        evidence = [ev(check['title'], short(check['detail'], 140),
                       check['fix']['path'] if check.get('fix') and check['fix'].get('path') else page)
                    for check in status['blockingChecks']]
        actions = [link(check['fix']['label'], check['fix']['path']) for check in status['blockingChecks']
                   if check.get('fix') and check['fix'].get('path') and check['fix'].get('label')][:3]
        cards.append(item(
            'CLOSE_BLOCKER', f'{period["code"]}|{",".join(sorted(c["key"] for c in status["blockingChecks"]))}',
            'medium', status['headline'],
            'These checks stop the month from being signed off. The close page lists every check.',
            evidence, [*actions, link('Open close assistant', page)]))
    missing = state['missingDocuments']
    if missing['count']:
        entries = missing['items']
        noun = 'document' if missing['count'] == 1 else 'documents'
        evidence = [ev(entry['payee'], short(entry['reason'], 140), page) for entry in entries[:5]]
        if missing['count'] > 5:
            evidence.append(ev('And more', f'{missing["count"] - 5} more on the close page', page))
        request = state['requestList']
        cards.append(item(
            'CLOSE_MISSING_DOCS', period['code'],
            'high' if any(entry['severity'] == 'high' for entry in entries) else 'medium',
            f'{period["label"]} close: {missing["count"]} {noun} to ask the client for',
            f'{missing["summary"][:1].upper()}{missing["summary"][1:]}. A request list is drafted for you to copy '
            'into WhatsApp or email. AccordAI does not send it.',
            evidence,
            [{'label': 'Copy request list', 'method': 'COPY', 'path': None, 'body': None},
             link('Open close assistant', page)],
            basis=sorted({entry['basis'] for entry in entries}),
            draft={'to': None, 'subject': request['subject'], 'body': request['body'],
                   'wording': request['wording']}))
    if state['ready'] and period['status'] == 'open' and period['periodId']:
        cards.append(item(
            'CLOSE_READY', f'{period["code"]}|{state["score"]["label"]}', 'low',
            f'{period["label"]} is ready to sign off · {state["score"]["label"]}',
            'Every blocking check passes. Review the checklist and sign off; signing off closes the period, so '
            'nothing more can be posted into it until it is reopened with a reason.',
            [ev(check['title'], 'Pass' if check['status'] == 'pass' else check['detail'], page)
             for check in state['checks'] if check['status'] != 'off'][:9],
            [link('Review and sign off', page)]))
    for card in cards:
        card['close'] = status
    return cards
