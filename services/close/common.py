"""Shared helpers for the month-end close assistant: the period being closed, money wording and evidence links.

Links are page paths relative to the signed-in role's base (`/workspace/...` or `/company/...`), the same form the
AI Inbox and the Today page use, so the frontend resolves them without knowing who is signed in.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException

PERIOD_CODE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$')
MONTH_CODE = re.compile(r'^(\d{4})-(\d{2})$')
INVISIBLE = re.compile(r'[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]')


@dataclass(frozen=True)
class Period:
    code: str
    starts_on: date
    ends_on: date
    status: str | None  # 'open' / 'closed' for an accounting period, None for a calendar month with no period
    id: str | None

    @property
    def label(self) -> str:
        """'November 2026' for a whole calendar month, otherwise the period code."""
        last = (self.starts_on.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        if self.starts_on.day == 1 and self.ends_on == last:
            return self.starts_on.strftime('%B %Y')
        return self.code

    @property
    def month_name(self) -> str:
        return self.starts_on.strftime('%B') if self.label != self.code else self.code

    def dto(self) -> dict:
        return {'code': self.code, 'label': self.label, 'startsOn': self.starts_on.isoformat(),
                'endsOn': self.ends_on.isoformat(), 'status': self.status, 'periodId': self.id,
                'source': 'accounting_period' if self.id else 'calendar_month'}


def month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return start, end


def _period(row) -> Period:
    return Period(row['period_code'], row['starts_on'], row['ends_on'], row['status'], str(row['id']))


def resolve_period(db, tenant, code: str, *, lock: bool = False) -> Period:
    """The accounting period with this code, otherwise the calendar month YYYY-MM. 422/404 for anything else."""
    code = (code or '').strip()
    if not PERIOD_CODE.match(code):
        raise HTTPException(422, 'A period is a code such as 2026-11.')
    suffix = ' FOR UPDATE' if lock else ''
    row = db.execute('SELECT id, period_code, starts_on, ends_on, status FROM accounting_periods '
                     'WHERE tenant_id=%s AND period_code=%s' + suffix, (tenant, code)).fetchone()
    if row:
        return _period(row)
    match = MONTH_CODE.match(code)
    if match and 1 <= int(match.group(2)) <= 12:
        start, end = month_bounds(int(match.group(1)), int(match.group(2)))
        # A period with another code may still cover exactly this month (for example "NOV-2026").
        row = db.execute('SELECT id, period_code, starts_on, ends_on, status FROM accounting_periods '
                         'WHERE tenant_id=%s AND starts_on=%s AND ends_on=%s' + suffix, (tenant, start, end)).fetchone()
        if row:
            return _period(row)
        return Period(code, start, end, None, None)
    raise HTTPException(404, 'No accounting period has that code.')


def list_periods(db, tenant) -> list[Period]:
    return [_period(row) for row in db.execute("""SELECT id, period_code, starts_on, ends_on, status
        FROM accounting_periods WHERE tenant_id=%s ORDER BY starts_on DESC""", (tenant,)).fetchall()]


def suggested_period(db, tenant, today: date) -> Period:
    """The period to close next: the latest open accounting period that has ended, otherwise the period (or calendar
    month) that contains today. Month-end work happens in the first days of the next month."""
    periods = list_periods(db, tenant)
    ended = [p for p in periods if p.status == 'open' and p.ends_on < today]
    if ended:
        return ended[0]
    current = next((p for p in periods if p.starts_on <= today <= p.ends_on), None)
    if current:
        return current
    start, end = month_bounds(today.year, today.month)
    return Period(start.strftime('%Y-%m'), start, end, None, None)


def previous_months(start: date, count: int) -> list[tuple[int, int]]:
    """The `count` calendar months before `start`, most recent first, as (year, month)."""
    months, cursor = [], start.replace(day=1)
    for _ in range(count):
        cursor = (cursor - timedelta(days=1)).replace(day=1)
        months.append((cursor.year, cursor.month))
    return months


def rm(amount: Decimal | None, currency: str | None = 'MYR') -> str:
    """'RM 1,284.60' for ringgit (as clients write it), otherwise 'USD 12.00'."""
    value = Decimal(amount or 0)
    sign = '-' if value < 0 else ''
    code = (currency or 'MYR').strip().upper()
    prefix = 'RM' if code == 'MYR' else code
    return f'{sign}{prefix} {abs(value):,.2f}'


def ordinal(day: int) -> str:
    suffix = 'th' if 11 <= day % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th')
    return f'{day}{suffix}'


def short(text: str | None, limit: int = 80) -> str:
    """Stored text (bank descriptions) shown as one capped, control-free line."""
    cleaned = re.sub(r'\s+', ' ', INVISIBLE.sub(' ', str(text or ''))).strip()
    return cleaned if len(cleaned) <= limit else cleaned[:limit - 1] + '…'


def day_label(value: date) -> str:
    return f'{value.day} {value.strftime("%b %Y")}'


def ev(label: str, value: str, href: str | None = None) -> dict:
    return {'label': label, 'value': value, 'href': href}


def link(label: str, path: str) -> dict:
    return {'label': label, 'path': path}


def unmatched_bank_lines(period: Period, line_id=None) -> str:
    """The Reconcile page showing the period's bank lines still to match, with one line opened when given.

    Audit 2026-11-29: the close page's "Match bank lines" and "Open bank line" opened every unmatched line of every
    month, so the one October line was mixed with November's. The page reads ?period=YYYY-MM and ?line=<id>.
    """
    path = f'reconciliation?status=unmatched&period={period.starts_on:%Y-%m}'
    return f'{path}&line={line_id}' if line_id else path


def table_exists(db, name: str) -> bool:
    return bool(db.execute('SELECT to_regclass(%s) IS NOT NULL AS ok', (name,)).fetchone()['ok'])


def plural(count: int, one: str, many: str | None = None) -> str:
    return f'{count} {one if count == 1 else (many or one + "s")}'


def sentence(text: str) -> str:
    """Upper-case the first letter only (str.capitalize would lower-case names and months)."""
    return text[:1].upper() + text[1:]
