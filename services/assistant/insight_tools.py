"""Ask v3 read-only tools: ratios computed by the server, and "what should I do next?" over the AI modules.

Same rules as services/assistant/tools.py: strict argument models with no tenant, user or SQL argument, the session's
company only, every figure a fact with its source link, text from documents and contacts through ``ctx.untrusted``.

    financial_ratio     gross margin, net margin, current ratio, working capital, debtor days, creditor days.
                        The server does the arithmetic on report figures (profit and loss, balance sheet, ageing);
                        the model never calculates. The inputs and the result are facts, and the view carries the
                        formula, so the person sees how the number was made.
    next_steps          the AI Inbox (services/insights/inbox.build_inbox): what needs attention first, and why.
    collections_status  the collections overview (services/collections/positions.overview).
    close_readiness     the close assistant (services/close/service.build_close): checks passing and what blocks
                        the sign-off.

Each reuses the function its page calls, with model wording switched off (``environ`` without the wording flags), so
answering never calls a second model and the figures equal the page's.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import model_validator

from services.assistant.tools import (
    ZERO,
    Args,
    BoundedDate,
    NoArgs,
    Tool,
    ToolContext,
    _ageing_source,
    _amount,
    _pnl_source,
)

RATIOS = ('gross_margin', 'net_margin', 'current_ratio', 'working_capital', 'debtor_days', 'creditor_days')
FORMULAS = {
    'gross_margin': 'Gross margin = (Income − Cost of sales) ÷ Income × 100',
    'net_margin': 'Net margin = Net profit ÷ Income × 100',
    'current_ratio': 'Current ratio = Current assets ÷ Current liabilities',
    'working_capital': 'Working capital = Current assets − Current liabilities',
    'debtor_days': 'Debtor days = Receivables ÷ Income for the last 12 months × 365',
    'creditor_days': 'Creditor days = Payables ÷ Expenses for the last 12 months × 365',
}
TITLES = {'gross_margin': 'Gross margin', 'net_margin': 'Net margin', 'current_ratio': 'Current ratio',
          'working_capital': 'Working capital', 'debtor_days': 'Debtor days', 'creditor_days': 'Creditor days'}
COST_OF_SALES = re.compile(r'cost of (?:sales|goods|revenue)|\bcogs\b|direct costs?|purchases? of (?:goods|stock)',
                           re.IGNORECASE)
CURRENT = re.compile(r'\bcurrent\b', re.IGNORECASE)
NON_CURRENT = re.compile(r'non[- ]?current|long[- ]term|fixed', re.IGNORECASE)
# Used only when no account is marked current in the chart of accounts (then the answer says so).
CURRENT_ASSET_NAMES = re.compile(r'cash|bank|receivabl|debtor|prepa|deposit|inventor|stock|tax paid', re.IGNORECASE)
CURRENT_LIABILITY_NAMES = re.compile(r'payabl|creditor|accru|tax|sst|gst|overdraft|short[- ]term|deposits? received|'
                                     r'customer deposit|deferred income', re.IGNORECASE)
INBOX_KINDS = {'FRAUD_SHIELD': 'Fraud Shield', 'SUPPLIER_QUERY_DRAFT': 'Supplier query', 'EXCEPTION_GROUP': 'Exceptions',
               'BANK_MATCH': 'Bank match', 'CLOSE_BLOCKER': 'Month-end', 'SENIOR_REVIEW': 'Senior review',
               'COLLECTIONS_PROMISE': 'Collections', 'CLOSE_MISSING_DOCS': 'Missing documents',
               'CLOSE_READY': 'Ready to close'}
NO_MODEL = {'AI_ASSIST': 'on'}  # the close assistant runs its AI checks, but no wording flag: templates only
HUNDRED = Decimal(100)


class RatioArgs(Args):
    ratio: Literal['gross_margin', 'net_margin', 'current_ratio', 'working_capital', 'debtor_days', 'creditor_days']
    from_date: BoundedDate | None = None
    to_date: BoundedDate | None = None

    @model_validator(mode='after')
    def _ordered(self):
        if self.from_date and self.to_date and self.to_date < self.from_date:
            raise ValueError('to_date must be on or after from_date')
        return self


def _pct(part: Decimal, whole: Decimal) -> str:
    return f'{(part / whole * HUNDRED).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)}%'


def _margin(db, ctx: ToolContext, args: RatioArgs, end: date) -> None:
    from services.routes.reporting.financial import _profit_and_loss

    start = args.from_date or date(end.year, 1, 1)
    report = _profit_and_loss(db, ctx.tenant, start, end)
    source, href = _pnl_source(ctx, start, end)
    income = _amount(report['totalIncome'])
    ids = [ctx.facts.add('Period start', start, 'date', source=source, href=href),
           ctx.facts.add('Period end', end, 'date', source=source, href=href),
           ctx.facts.add('Income', income, 'MYR', source=source, href=href)]
    title = TITLES[args.ratio]
    if args.ratio == 'gross_margin':
        from services.routes.reporting.financial import _account_balances

        # Expense accounts the chart of accounts files under cost of sales (by section, else by account name), read
        # the way the profit and loss reads them (opening entries out).
        cost = sum((_amount(row['debit']) - _amount(row['credit'])
                    for row in _account_balances(db, ctx.tenant, end, start, include_opening=False)
                    if row['account_type'] == 'expense' and (COST_OF_SALES.search(row['report_section'] or '')
                                                             or COST_OF_SALES.search(row['name'] or ''))), ZERO)
        if not cost:
            ctx.note('No cost of sales account has postings in this period, so gross margin cannot be worked out; '
                     'net margin can.')
            return
        cost_id = ctx.facts.add('Cost of sales', cost, 'MYR', source=source, href=href)
        profit_id = ctx.facts.add('Gross profit (income minus cost of sales)', income - cost, 'MYR', source=source,
                                  href=href)
        top = income - cost
        inputs = [ids[2], cost_id, profit_id]
    else:
        profit = _amount(report['netProfit'])
        profit_id = ctx.facts.add('Net profit (recorded tax excluded)', profit, 'MYR', source=source, href=href)
        top = profit
        inputs = [ids[2], profit_id]
    if income <= 0:
        ctx.note('No income was posted in this period, so a margin cannot be worked out.')
        return
    result = ctx.facts.add(title, _pct(top, income), 'ratio', source=source, href=href)
    _ratio_view(ctx, args.ratio, inputs, result)


def _current_split(db, ctx: ToolContext, end: date) -> tuple[Decimal, Decimal, bool]:
    """(current assets, current liabilities, whether the chart of accounts marks current accounts)."""
    from services.routes.reporting.financial import _account_balances

    rows = [row for row in _account_balances(db, ctx.tenant, end) if row['account_type'] in {'asset', 'liability'}]
    marked = any(CURRENT.search(row['report_section'] or '') and not NON_CURRENT.search(row['report_section'] or '')
                 for row in rows)
    assets = liabilities = ZERO
    for row in rows:
        section, name = row['report_section'] or '', row['name'] or ''
        if marked:
            current = bool(CURRENT.search(section)) and not NON_CURRENT.search(section)
        else:
            names = CURRENT_ASSET_NAMES if row['account_type'] == 'asset' else CURRENT_LIABILITY_NAMES
            current = bool(names.search(name)) and not NON_CURRENT.search(name)
        if not current:
            continue
        if row['account_type'] == 'asset':
            assets += _amount(row['debit']) - _amount(row['credit'])
        else:
            liabilities += _amount(row['credit']) - _amount(row['debit'])
    return assets, liabilities, marked


def _liquidity(db, ctx: ToolContext, args: RatioArgs, end: date) -> None:
    assets, liabilities, marked = _current_split(db, ctx, end)
    source = f'Balance sheet, as of {end.isoformat()}'
    href = ctx.facts.link('reports', {'report': 'balance-sheet', 'asOf': end.isoformat()})
    ctx.facts.add('Balance sheet date', end, 'date', source=source, href=href)
    a = ctx.facts.add('Current assets', assets, 'MYR', source=source, href=href)
    b = ctx.facts.add('Current liabilities', liabilities, 'MYR', source=source, href=href)
    if not marked:
        ctx.note('No account is marked current in the chart of accounts, so current accounts were taken by name '
                 '(cash, bank, receivables, prepayments, stock; payables, accruals, tax).')
    if args.ratio == 'working_capital':
        result = ctx.facts.add('Working capital', assets - liabilities, 'MYR', source=source, href=href)
    else:
        if liabilities <= 0:
            ctx.note('There are no current liabilities, so the current ratio cannot be worked out.')
            return
        value = (assets / liabilities).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        result = ctx.facts.add('Current ratio', f'{value} : 1', 'ratio', source=source, href=href)
    _ratio_view(ctx, args.ratio, [a, b], result)


def _books_begin(db, tenant, end: date) -> date | None:
    """The date of the company's first posted journal up to `end`."""
    row = db.execute("""SELECT min(journal_date) AS first FROM journal_headers
        WHERE tenant_id=%s AND status='posted' AND journal_date<=%s""", (tenant, end)).fetchone()
    return (row or {}).get('first')


def _days(db, ctx: ToolContext, args: RatioArgs, end: date) -> None:
    from services.routes.reporting.financial import _ageing, _profit_and_loss

    receivables = args.ratio == 'debtor_days'
    report_type = 'receivables' if receivables else 'payables'
    open_total = sum((_amount(row['outstanding']) for row in _ageing(db, ctx.tenant, end, report_type)['rows']),
                     ZERO)
    start, span, formula = end - timedelta(days=364), 'the last 12 months', FORMULAS[args.ratio]
    days_in_window, first = 365, _books_begin(db, ctx.tenant, end)
    if first and first > start:  # the books are younger than a year: divide by what they hold
        months = (end.year - first.year) * 12 + end.month - first.month + 1
        start, days_in_window = first, (end - first).days + 1
        span = f'the {months} month{"" if months == 1 else "s"} the books hold'
        formula = formula.replace('the last 12 months', span).replace('365', str(days_in_window))
    report = _profit_and_loss(db, ctx.tenant, start, end)
    flow = _amount(report['totalIncome'] if receivables else report['totalExpenses'])
    a_source, a_href = _ageing_source(ctx, report_type, end)
    p_source, p_href = _pnl_source(ctx, start, end)
    a = ctx.facts.add('Receivables (open invoices)' if receivables else 'Payables (open bills)', open_total, 'MYR',
                      source=a_source, href=a_href)
    b = ctx.facts.add(f"{'Income' if receivables else 'Expenses'} for {span}", flow, 'MYR', source=p_source,
                      href=p_href)
    if not receivables:
        ctx.note('Expenses stand in for credit purchases, which the books do not separate.')
    if flow <= 0:
        ctx.note(f'Nothing was posted in {span}, so the days cannot be worked out.')
        return
    days = int((open_total / flow * days_in_window).to_integral_value(rounding=ROUND_HALF_UP))
    result = ctx.facts.add(TITLES[args.ratio], days, 'count', source=a_source, href=a_href)
    _ratio_view(ctx, args.ratio, [a, b], result, formula)


def _ratio_view(ctx: ToolContext, ratio: str, inputs: list[str | None], result: str | None,
                formula: str | None = None) -> None:
    items = [{'factId': fact_id, 'label': ctx.facts.items[fact_id].label} for fact_id in inputs if fact_id]
    if result:
        items.append({'factId': result, 'label': TITLES[ratio], 'sub': 'result'})
    ctx.view('ratio', TITLES[ratio], items, total=result, formula=formula or FORMULAS[ratio])


def financial_ratio(db, ctx: ToolContext, args: RatioArgs) -> None:
    end = min(args.to_date or ctx.today, ctx.today)
    if args.ratio in {'gross_margin', 'net_margin'}:
        _margin(db, ctx, args, end)
    elif args.ratio in {'current_ratio', 'working_capital'}:
        _liquidity(db, ctx, args, end)
    else:
        _days(db, ctx, args, end)


def next_steps(db, ctx: ToolContext, _args: NoArgs) -> None:
    from services.insights import inbox

    found = inbox.build_inbox(db, ctx.user, today=ctx.today, environ={})['items']
    source, href = 'AI Inbox', ctx.facts.link('ai-inbox')
    ctx.facts.add('Items in the AI Inbox', len(found), 'count', source=source, href=href)
    for severity in ('high', 'medium', 'low'):
        count = sum(1 for item in found if item['severity'] == severity)
        if count:
            ctx.facts.add(f'{severity.capitalize()} priority items', count, 'count', source=source, href=href)
    rows = []
    for item in found[:5]:
        kind = INBOX_KINDS.get(item['kind'], 'Item')
        fact_id = ctx.facts.add(f'{kind} ({item["severity"]})', ctx.untrusted(item['title'], 160), 'text',
                                source=source, href=href)
        rows.append({'factId': fact_id, 'label': kind})
    for item in found[:3]:
        ctx.facts.add(f'Why: {INBOX_KINDS.get(item["kind"], "Item")}', ctx.untrusted(item['why'], 200), 'text',
                      source=source, href=href)
    if not found:
        ctx.note('The AI Inbox is empty: nothing needs attention right now.')
    ctx.view('table', 'What needs attention first', rows, columns=['Area', 'Item'])


def collections_status(db, ctx: ToolContext, _args: NoArgs) -> None:
    from services.collections.positions import overview

    report = overview(db, ctx.tenant, ctx.today)
    summary = report['summary']
    source, href = f'Collections, as of {ctx.today.isoformat()}', ctx.facts.link('collections')
    total = ctx.facts.add('Total overdue (net of credits)', summary['totalOverdue'], 'MYR', source=source, href=href)
    ctx.facts.add('Customers overdue', summary['customersOverdue'], 'count', source=source, href=href)
    ctx.facts.add('Promised to pay this week', summary['promisedThisWeek'], 'MYR', source=source, href=href)
    ctx.facts.add('Promises due this week', summary['promisesThisWeek'], 'count', source=source, href=href)
    ctx.facts.add('Broken promises', summary['brokenPromises'], 'count', source=source, href=href)
    ctx.facts.add('Customers in dispute', summary['disputed'], 'count', source=source, href=href)
    rows = []
    for customer in report['customers'][:5]:
        name = ctx.untrusted(customer['name'] or 'No name')
        stage = customer.get('stageLabel') or 'Overdue'
        fact_id = ctx.facts.add(f'{name}, {stage}', customer['netOverdue'], 'MYR', source=source, href=href)
        rows.append({'factId': fact_id, 'label': name, 'sub': stage})
        ctx.facts.add(f'Days overdue, {name}', customer['daysOverdue'], 'count', source=source, href=href)
    if not report['customers']:
        ctx.note('No customer is overdue.')
    ctx.view('ranking', 'Who to chase first', rows, total=total)


def close_readiness(db, ctx: ToolContext, _args: NoArgs) -> None:
    from services.close.service import build_close

    report = build_close(db, ctx.user, today=ctx.today, environ=NO_MODEL)
    source, href = f'Close assistant, {report["period"]["label"]}', ctx.facts.link('close')
    score = report['score']
    ctx.facts.add('Period', report['period']['label'], 'text', source=source, href=href)
    ctx.facts.add('Checks passing', score['passed'], 'count', source=source, href=href)
    ctx.facts.add('Checks counted', score['total'], 'count', source=source, href=href)
    ctx.facts.add('Ready to sign off', 'yes' if report['ready'] else 'no', 'text', source=source, href=href)
    ctx.facts.add('Missing documents', report['missingDocuments']['count'], 'count', source=source, href=href)
    failing = [check for check in report['checks'] if check['status'] == 'fail']
    failing.sort(key=lambda check: not check['blocking'])
    rows = []
    for check in failing[:5]:
        word = 'Blocking' if check['blocking'] else 'To check'
        fact_id = ctx.facts.add(f'{word}: {check["title"]}', ctx.untrusted(check['detail'], 200), 'text',
                                source=source, href=href)
        rows.append({'factId': fact_id, 'label': check['title'], 'sub': word})
    if not failing:
        ctx.note('Every close check passes.')
    ctx.view('table', 'What blocks the close', rows, columns=['Check', 'Detail'])


INSIGHT_TOOLS = (
    Tool('financial_ratio', 'a ratio worked out from the reports',
         'A ratio the server works out from report figures, with its inputs and formula: gross_margin or net_margin '
         '(profit and loss for a date range, default this year), current_ratio or working_capital (balance sheet as '
         'of a date), debtor_days or creditor_days (ageing and the last 12 months, or the months the books hold).', RatioArgs, financial_ratio),
    Tool('next_steps', 'the AI Inbox',
         'What needs attention first: the AI Inbox items (fraud checks, exceptions, bank matches, close blockers, '
         'senior review, collections promises) with why each matters.', NoArgs, next_steps),
    Tool('collections_status', 'the collections overview',
         'Overdue customers ranked by who to chase first, promises to pay this week, broken promises and disputes.',
         NoArgs, collections_status),
    Tool('close_readiness', 'the close assistant',
         "Whether this month is ready to sign off: checks passing, what blocks the close, missing documents.",
         NoArgs, close_readiness),
)
