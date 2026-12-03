"""Batch monthly statements: the statement of account of every customer with a balance, in one download.

Each statement is ``reporting.statement.statement`` (the same one the contact page shows) and each PDF is
``erp.pdf.render_statement_pdf``. A customer is included when it has a closing balance at the period end or any
transaction in the period. Nothing is sent: the person downloads the file and shares the statements themselves.
"""
from __future__ import annotations

import csv
import re
import zipfile
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO, StringIO

from fastapi.encoders import jsonable_encoder
from openpyxl import Workbook
from openpyxl.styles import Font

from services.routes.erp.common import money
from services.routes.reporting import financial
from services.routes.reporting import statement as soa

ZERO = Decimal('0.00')
MAX_STATEMENTS = 500
PERIOD = re.compile(r'^(\d{4})-(\d{2})$')


class PeriodError(ValueError):
    pass


def period_dates(db, tenant, period: str | None, from_date: str | None, to_date: str | None) -> tuple[date, date, str]:
    """(start, end, label) from an accounting period code, a YYYY-MM month, or explicit from/to dates."""
    if from_date or to_date:
        start, end = financial._date_range(from_date, to_date)
        return start, end, f'{start}-to-{end}'
    if not period:
        raise PeriodError('Choose a period (YYYY-MM or an accounting period code) or from and to dates.')
    row = db.execute('SELECT starts_on,ends_on FROM accounting_periods WHERE tenant_id=%s AND period_code=%s',
                     (tenant, period)).fetchone()
    if row:
        return row['starts_on'], row['ends_on'], period
    match = PERIOD.match(period)
    if not match or not 1 <= int(match.group(2)) <= 12:
        raise PeriodError('The period must be an accounting period code or a month in YYYY-MM format.')
    start = date(int(match.group(1)), int(match.group(2)), 1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return start, end, period


def build(db, tenant, start: date, end: date) -> list[dict]:
    """Statements of the customers with a balance at the end date or a transaction in the period, by name."""
    rows = db.execute('SELECT id FROM customers WHERE tenant_id=%s ORDER BY customer_name', (tenant,)).fetchall()
    found = []
    for row in rows:
        report = soa.statement(db, tenant, str(row['id']), start, end)
        if report['closingBalance'] != ZERO or report['lines']:
            found.append(report)
        if len(found) > MAX_STATEMENTS:
            raise PeriodError(f'More than {MAX_STATEMENTS} customers have a balance; choose a shorter period.')
    return found


def _encoded(report: dict) -> dict:
    return jsonable_encoder(report, custom_encoder={Decimal: money})


def _overdue(report: dict) -> Decimal:
    totals = report['ageing']['totals']
    return sum((totals[bucket] for bucket in financial.BUCKETS if bucket != 'current'), ZERO)


def _safe_name(text: str, limit: int = 60) -> str:
    return (re.sub(r'[^A-Za-z0-9_-]+', '-', text or '').strip('-') or 'customer')[:limit]


def _summary_rows(reports: list[dict]) -> list[list]:
    return [[r['contact']['name'], r['contact']['code'] or '', r['openingBalance'], r['totalDebit'], r['totalCredit'],
             r['closingBalance'], _overdue(r), 'yes' if r['ageing']['reconciles'] else 'no'] for r in reports]


SUMMARY_HEADERS = ['Customer', 'Code', 'Opening balance', 'Debits', 'Credits', 'Closing balance', 'Overdue',
                   'Ties to ageing']


def as_zip(reports: list[dict], company: dict, label: str) -> bytes:
    from services.routes.erp.pdf import render_statement_pdf

    output = BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for report in reports:
            base = _safe_name(report['contact']['code'] or report['contact']['name'])
            name, count = base, 2
            while name in used:
                name, count = f'{base}-{count}', count + 1
            used.add(name)
            archive.writestr(f'statement-{name}-{label}.pdf', render_statement_pdf(_encoded(report), company))
        index = StringIO(newline='')
        writer = csv.writer(index)
        writer.writerow(SUMMARY_HEADERS)
        for row in _summary_rows(reports):
            writer.writerow([money(v) if isinstance(v, Decimal) else financial._text_value(v) for v in row])
        archive.writestr(f'statements-{label}-summary.csv', index.getvalue().encode('utf-8'))
    return output.getvalue()


def _sheet_title(name: str, used: set[str]) -> str:
    base = re.sub(r'[\[\]:*?/\\]', ' ', name or 'Customer').strip()[:28] or 'Customer'
    title, count = base, 2
    while title.lower() in used:
        title, count = f'{base[:25]} {count}', count + 1
    used.add(title.lower())
    return title


def _put(sheet, row: list) -> None:
    sheet.append([v.isoformat() if isinstance(v, date) else financial._text_value(v) for v in row])
    for cell, value in zip(sheet[sheet.max_row], row):
        if isinstance(value, Decimal):
            cell.number_format = '#,##0.00'
        elif isinstance(value, str):
            cell.data_type = 's'


def as_xlsx(reports: list[dict], company: dict, start: date, end: date) -> bytes:
    workbook = Workbook()
    summary = workbook.active
    summary.title = 'Summary'
    _put(summary, [f"{company.get('name') or ''} | Statements of account | {start} to {end}"])
    summary['A1'].font = Font(bold=True)
    _put(summary, ['Statements only; nothing has been sent. Amounts in MYR.'])
    _put(summary, SUMMARY_HEADERS)
    for row in _summary_rows(reports):
        _put(summary, row)
    used = {'summary'}
    for report in reports:
        sheet = workbook.create_sheet(_sheet_title(report['contact']['name'], used))
        _put(sheet, [f"Statement of account | {report['contact']['name']} | {start} to {end}"])
        sheet['A1'].font = Font(bold=True)
        _put(sheet, ['Opening balance', report['openingBalance']])
        _put(sheet, ['Date', 'Type', 'Number', 'Description', 'Due date', 'Debit', 'Credit', 'Balance'])
        for line in report['lines']:
            _put(sheet, [line['date'], line['label'], line['number'], line['description'], line['dueDate'] or '',
                         line['debit'], line['credit'], line['balance']])
        _put(sheet, ['Closing balance', report['closingBalance']])
        ageing = report['ageing']
        _put(sheet, ['Ageing at', ageing['asOf'], *financial.BUCKETS])
        _put(sheet, ['Open items', ageing['openItems'], *[ageing['totals'][b] for b in financial.BUCKETS]])
        if ageing['unallocatedCredits']:
            _put(sheet, ['Unapplied payments and credits', ageing['unallocatedCredits']])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
