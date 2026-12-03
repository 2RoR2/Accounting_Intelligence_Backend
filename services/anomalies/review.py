"""Senior review for one company and period: the findings, a person's decision on each, and the AI Inbox items.

A decision is "looks_fine" or "needs_follow_up" with an optional note. It is stored as one `audit_logs` row
(action SENIOR_REVIEW_DECISION, resource = the finding id) through the ERP audit helper, and the latest one per
finding wins, for the whole company. Nothing else is written. A finding the person marked "Looks fine" leaves the
AI Inbox; one that needs follow-up stays there with that label until it is decided again.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime

from services.anomalies import books, config, detectors

logger = logging.getLogger(__name__)

DECISION_ACTION = 'SENIOR_REVIEW_DECISION'
DECISIONS = {'looks_fine': 'Looks fine', 'needs_follow_up': 'Needs follow-up'}
ID_PATTERN = re.compile(r'^[0-9a-f]{20}$')
PERIOD_PATTERN = re.compile(r'^\d{4}-\d{2}$')
INBOX_KIND = 'SENIOR_REVIEW'


class ReviewError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def resolve_period(db, tenant, code: str | None, today: date) -> dict:
    """The accounting period by code ('2026-11'), else the one covering today, else today's calendar month."""
    if code is not None and not PERIOD_PATTERN.match(code):
        raise ReviewError(422, 'period is a month such as 2026-11.')
    if code:
        row = db.execute("""SELECT period_code,starts_on,ends_on,status FROM accounting_periods
            WHERE tenant_id=%s AND period_code=%s""", (tenant, code)).fetchone()
        if row:
            return {'code': row['period_code'], 'startsOn': row['starts_on'], 'endsOn': row['ends_on'],
                    'status': row['status']}
        year, month = map(int, code.split('-'))
        if not 1 <= month <= 12:
            raise ReviewError(422, 'period is a month such as 2026-11.')
        start = date(year, month, 1)
    else:
        row = db.execute("""SELECT period_code,starts_on,ends_on,status FROM accounting_periods
            WHERE tenant_id=%s AND starts_on<=%s AND ends_on>=%s ORDER BY starts_on DESC LIMIT 1""",
                         (tenant, today, today)).fetchone()
        if row:
            return {'code': row['period_code'], 'startsOn': row['starts_on'], 'endsOn': row['ends_on'],
                    'status': row['status']}
        start = today.replace(day=1)
    following = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    return {'code': f'{start:%Y-%m}', 'startsOn': start, 'endsOn': date.fromordinal(following.toordinal() - 1),
            'status': None}


def decisions(db, tenant) -> dict[str, dict]:
    """The latest decision on each finding of this company."""
    rows = db.execute("""SELECT DISTINCT ON (resource) resource,user_name,role,details,created_at FROM audit_logs
        WHERE tenant_id=%s AND action=%s ORDER BY resource,created_at DESC,id DESC""",
                      (tenant, DECISION_ACTION)).fetchall()
    found = {}
    for row in rows:
        details = row['details'] if isinstance(row['details'], dict) else json.loads(row['details'] or '{}')
        found[row['resource']] = {'decision': details.get('decision'), 'label': DECISIONS.get(details.get('decision'), ''),
                                  'note': details.get('note') or None,
                                  'by': f"{row['user_name']} ({(row['role'] or '').replace('_', ' ')})",
                                  'at': row['created_at'].isoformat()}
    return found


def findings(db, user, period_code: str | None = None, *, today: date | None = None, environ=None) -> dict:
    from services.routes.home.lanes import company_today

    tenant = user['tenant_id']
    period = resolve_period(db, tenant, period_code, today or company_today(db, tenant))
    start, end = period['startsOn'], period['endsOn']
    found = detectors.run_all(books.load(db, tenant, start, end), start, end, period['code'], config.holidays(environ))
    decided = decisions(db, tenant)
    for item in found:
        item['decision'] = decided.get(item['id'])
    counts = {code: 0 for code in detectors.CHECKS}
    for item in found:
        counts[item['check']] += 1
    open_count = sum(1 for item in found if not item['decision'])
    return {'generatedAt': datetime.now().astimezone().isoformat(),
            'period': {**period, 'startsOn': start.isoformat(), 'endsOn': end.isoformat()},
            'count': len(found), 'open': open_count,
            'checks': [{'code': code, 'name': name, 'count': counts[code]} for code, name in detectors.CHECKS.items()],
            'findings': found}


def decide(db, user, finding_id: str, decision: str, note: str | None, period_code: str | None) -> dict:
    from services.routes.erp.common import audit

    if not ID_PATTERN.match(finding_id or ''):
        raise ReviewError(422, 'A finding id is 20 hexadecimal characters.')
    if decision not in DECISIONS:
        raise ReviewError(422, 'decision is looks_fine or needs_follow_up.')
    report = findings(db, user, period_code)
    match = next((item for item in report['findings'] if item['id'] == finding_id), None)
    if match is None:
        raise ReviewError(404, f"No such finding in {report['period']['code']}. It may have been corrected already.")
    note = (note or '').strip()[:500] or None
    details = {'decision': decision, 'note': note, 'check': match['check'], 'severity': match['severity'],
               'title': match['title'], 'period': report['period']['code'], 'record': match['record'].get('href')}
    audit(db, {**user, 'name': user.get('name') or 'Workspace user'}, DECISION_ACTION, finding_id, details)
    return {'id': finding_id, 'decision': decision, 'label': DECISIONS[decision], 'note': note,
            'by': f"{user.get('name') or 'Workspace user'} ({user['role'].replace('_', ' ')})",
            'at': datetime.now().astimezone().isoformat(), 'period': report['period']['code']}


# ------------------------------------------------------------------ AI Inbox


def _inbox_item(item: dict) -> dict:
    href = item['record'].get('href')
    path = f"/api/review/anomalies/{item['id']}/decision"
    period = item['period']
    actions = []
    if href:
        actions.append({'label': 'Open record', 'method': 'LINK', 'path': href, 'body': None})
    actions += [
        {'label': 'Looks fine', 'method': 'POST', 'path': path, 'body': {'decision': 'looks_fine', 'period': period},
         'confirm': 'Mark this as checked and fine? Your name and the time go in the audit log.'},
        {'label': 'Needs follow-up', 'method': 'POST', 'path': path,
         'body': {'decision': 'needs_follow_up', 'period': period},
         'confirm': 'Mark this as needing follow-up? It stays in the inbox, and the decision goes in the audit log.'},
    ]
    return {'id': item['id'], 'kind': INBOX_KIND, 'severity': item['severity'],
            'title': f"Senior review · {item['title']}", 'why': item['reason'],
            'evidence': [*item['evidence'], {'label': 'Next step', 'value': item['nextStep'], 'href': None}],
            'actions': actions, 'basis': None, 'draft': None,
            'review': {'findingId': item['id'], 'check': item['check'], 'checkName': item['checkName'],
                       'period': period, 'record': item['record'], 'comparison': item['comparison'],
                       'nextStep': item['nextStep'], 'decision': item['decision']}}


def inbox_items(db, user, today: date | None = None) -> list[dict]:
    """Open findings of the current period for the AI Inbox (services/insights/inbox.build_inbox). A failure here is
    logged and leaves the rest of the inbox unchanged (the reads run in a savepoint)."""
    try:
        with db.transaction():
            report = findings(db, user, today=today)
    except Exception:  # noqa: BLE001 - the inbox must still load if a check fails
        logger.exception('Senior review findings were left out of the AI Inbox')
        return []
    wanted = [item for item in report['findings']
              if not item['decision'] or item['decision']['decision'] == 'needs_follow_up']
    return [_inbox_item(item) for item in wanted[:config.INBOX_MAX]]
