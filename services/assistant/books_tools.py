"""More read-only Ask AccordAI tools: the questions an accountant asks beyond the first twelve (smart-ask).

Same rules as services/assistant/tools.py: strict argument models with no tenant, user or SQL argument; every query
is the session's company only; results are bounded; every figure becomes a fact with its source link; text from
documents and contacts goes through ``ctx.untrusted``. Each tool reuses the report query its page uses, so the
assistant's numbers equal the numbers on screen:

    sales_by_customer      business_summary._by_contact (income)
    purchases_by_supplier  business_summary._by_contact (expense)
    expenses_by_account    tools._expense_accounts, month by month (the profit and loss's reading)
    cash_in_out_by_month   business_summary._cash_accounts + _cash_movement, month by month
    top_overdue            financial._ageing, grouped by contact
    trial_balance          financial._account_balances (as the trial balance sheet reads it)
    recorded_tax_summary   financial._tax_summary (recorded tax only; nothing is calculated)
    find_document          approved records and typed documents, by number, amount, contact and dates
    bank_balances          business_summary._cash_accounts + _bank_balances (the balance sheet's figures)
    supplier_history       one supplier's typed and scanned bills, credit notes and payments, plus what is owed
    help_lookup            the curated guide (services/assistant/help/*.md); no database read

Sums and differences of report rows are the only arithmetic (like compare_periods); tax is never calculated.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from services.assistant.tools import (
    PURCHASE_TYPES,
    SALES_TYPES,
    ZERO,
    Args,
    BoundedDate,
    DateRangeArgs,
    Month,
    Query,
    Tool,
    ToolContext,
    _accountant_scope,  # noqa: F401 - kept for symmetry with tools.py; records here are company-wide
    _ageing_item_href,
    _ageing_source,
    _amount,
    _expense_accounts,
    _money_fact,
    _month_bounds,
    _norm,
    _pnl_source,
    _table_exists,
)

Amount = Annotated[Decimal, Field(gt=0, le=Decimal(10000000000), max_digits=14, decimal_places=2)]
DocumentNumber = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Topic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
AccountQuery = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
TYPED_BILLS = ('bill', 'purchase-debit-note')
TYPED_CREDITS = ('purchase-credit-note',)
TYPED_PAYMENTS = ('purchase-payment',)
TRIAL_BALANCE_ROWS = 12
FIND_LIMIT = 8


class ContactSplitArgs(DateRangeArgs):
    limit: int = Field(8, ge=1, le=12)


class TrendArgs(Args):
    months: int = Field(6, ge=2, le=12)
    end_month: Month | None = None
    account: AccountQuery | None = None


class CashTrendArgs(Args):
    months: int = Field(6, ge=2, le=12)
    end_month: Month | None = None


class TopOverdueArgs(Args):
    kind: Literal['customers', 'suppliers', 'both'] = 'customers'
    limit: int = Field(5, ge=1, le=8)


class AsOfArgs(Args):
    as_of: BoundedDate | None = None


class FindDocumentArgs(Args):
    number: DocumentNumber | None = None
    contact: Query | None = None
    amount: Amount | None = None
    min_amount: Amount | None = None
    max_amount: Amount | None = None
    from_date: BoundedDate | None = None
    to_date: BoundedDate | None = None
    kind: Literal['any', 'sales', 'purchases'] = 'any'

    @model_validator(mode='after')
    def _one_filter(self):
        if not any((self.number, self.contact, self.amount, self.min_amount, self.max_amount, self.from_date,
                    self.to_date)):
            raise ValueError('give at least one of number, contact, amount, min_amount, max_amount or dates')
        if self.from_date and self.to_date and self.to_date < self.from_date:
            raise ValueError('to_date must be on or after from_date')
        if self.min_amount and self.max_amount and self.max_amount < self.min_amount:
            raise ValueError('max_amount must be at least min_amount')
        return self


class SupplierHistoryArgs(Args):
    supplier: Query
    from_date: BoundedDate | None = None
    to_date: BoundedDate | None = None

    @model_validator(mode='after')
    def _ordered(self):
        if self.from_date and self.to_date and self.to_date < self.from_date:
            raise ValueError('to_date must be on or after from_date')
        return self


class HelpArgs(Args):
    topic: Topic


def _month_list(ctx: ToolContext, end_month: str | None, months: int) -> list[str]:
    last = date(int(end_month[:4]), int(end_month[5:7]), 1) if end_month else ctx.today.replace(day=1)
    index = last.year * 12 + last.month - 1
    return [f'{(index - back) // 12:04d}-{(index - back) % 12 + 1:02d}' for back in range(months - 1, -1, -1)]


def _summary_source(ctx: ToolContext, start: date, end: date) -> tuple[str, str]:
    """A whole calendar month links to that month's business summary; any other range to the profit and loss."""
    if start.day == 1 and end == start.replace(day=calendar.monthrange(start.year, start.month)[1]):
        return (f'Business summary, {start:%Y-%m}',
                ctx.facts.link('reports', {'view': 'business-summary', 'month': f'{start:%Y-%m}'}))
    return _pnl_source(ctx, start, end)


# ---------------------------------------------------------------------------------------------------------------
# Sales, purchases, expenses, cash


def _by_party(db, ctx: ToolContext, args: ContactSplitArgs, kind: str) -> None:
    from services.routes.reporting.business_summary import _by_contact

    items = _by_contact(db, ctx.tenant, args.from_date, args.to_date, kind)
    source, href = _summary_source(ctx, args.from_date, args.to_date)
    word = 'Sales to' if kind == 'income' else 'Purchases from'
    named = [item for item in items if item['named']]
    rows = []
    for item in named[:args.limit]:
        name = ctx.untrusted(item['name'])
        fact = ctx.facts.add(f'{word} {name}', item['amount'], 'MYR', source=source, href=href)
        rows.append({'factId': fact, 'label': name})
    rest = named[args.limit:]
    if rest:
        label = f'Other named {"customers" if kind == "income" else "suppliers"}'
        fact = ctx.facts.add(label, sum((_amount(i['amount']) for i in rest), ZERO), 'MYR', source=source, href=href)
        rows.append({'factId': fact, 'label': label})
    for item in (item for item in items if not item['named']):
        fact = ctx.facts.add(item['name'], item['amount'], 'MYR', source=source, href=href)
        rows.append({'factId': fact, 'label': item['name']})
    total = ctx.facts.add(f'Total {"sales" if kind == "income" else "purchases and costs"} in the period',
                          sum((_amount(i['amount']) for i in items), ZERO), 'MYR', source=source, href=href)
    ctx.facts.add('Period start', args.from_date, 'date', source=source, href=href)
    ctx.facts.add('Period end', args.to_date, 'date', source=source, href=href)
    ctx.view('ranking', 'Sales by customer' if kind == 'income' else 'Purchases by supplier', rows, total=total)
    if not items:
        ctx.note('Nothing was posted in that period.')


def sales_by_customer(db, ctx: ToolContext, args: ContactSplitArgs) -> None:
    _by_party(db, ctx, args, 'income')


def purchases_by_supplier(db, ctx: ToolContext, args: ContactSplitArgs) -> None:
    _by_party(db, ctx, args, 'expense')


def expenses_by_account(db, ctx: ToolContext, args: TrendArgs) -> None:
    months = _month_list(ctx, args.end_month, args.months)
    readings = {month: _expense_accounts(db, ctx.tenant, *_month_bounds(month)) for month in months}
    first, last = _month_bounds(months[0])[0], _month_bounds(months[-1])[1]
    window = f'{months[0]} to {months[-1]}'
    if args.account:
        needle = _norm(args.account)
        keys = sorted({key for reading in readings.values() for key in reading
                       if needle and (needle in _norm(key[1]) or needle == _norm(key[0]))})[:2]
        if not keys:
            ctx.note('No expense account matches that name in those months.')
    else:
        keys = []
    series = []
    if keys:
        for code, name in keys:
            ids = []
            for month in months:
                source, href = _pnl_source(ctx, *_month_bounds(month))
                ids.append(ctx.facts.add(f'Expense account {code} {name}, {month}',
                                         readings[month].get((code, name), ZERO), 'MYR', source=source, href=href))
            series.append({'name': ctx.untrusted(f'{code} {name}', 60), 'factIds': ids})
    else:
        ids = []
        for month in months:
            source, href = _pnl_source(ctx, *_month_bounds(month))
            ids.append(ctx.facts.add(f'Expenses, {month}', sum(readings[month].values(), ZERO), 'MYR',
                                     source=source, href=href))
        series.append({'name': 'Expenses', 'factIds': ids})
    totals: dict[tuple[str, str], Decimal] = {}
    for reading in readings.values():
        for key, amount in reading.items():
            totals[key] = totals.get(key, ZERO) + amount
    source, href = _pnl_source(ctx, first, last)
    rows = []
    for (code, name), amount in sorted(totals.items(), key=lambda item: (-item[1], item[0]))[:5]:
        fact = ctx.facts.add(f'Expense account {code} {name}, {window}', amount, 'MYR', source=source, href=href)
        rows.append({'factId': fact, 'label': ctx.untrusted(f'{code} {name}', 60)})
    ctx.view('trend', 'Expenses by month', rows, months=months, series=series)
    if not totals:
        ctx.note('No expenses were posted in those months.')


def cash_in_out_by_month(db, ctx: ToolContext, args: CashTrendArgs) -> None:
    from services.routes.reporting.business_summary import (
        _cash_accounts,
        _cash_movement,
    )

    accounts = _cash_accounts(db, ctx.tenant)
    if not accounts:
        ctx.note('No cash or bank account is set up in the chart of accounts yet.')
        return
    months = _month_list(ctx, args.end_month, args.months)
    cash_in, cash_out, net = [], [], []
    for month in months:
        start, end = _month_bounds(month)
        moved = _cash_movement(db, ctx.tenant, start, end, accounts)
        source = f'Cash and bank movement, {month}'
        href = ctx.facts.link('reports', {'view': 'business-summary', 'month': month})
        cash_in.append(ctx.facts.add(f'Cash in, {month}', moved['cashIn'], 'MYR', source=source, href=href))
        cash_out.append(ctx.facts.add(f'Cash out, {month}', moved['cashOut'], 'MYR', source=source, href=href))
        net.append(ctx.facts.add(f'Net cash movement, {month}', moved['cashIn'] - moved['cashOut'], 'MYR',
                                 source=source, href=href))
    ctx.view('trend', 'Cash in and out by month', [], months=months,
             series=[{'name': 'Cash in', 'factIds': cash_in}, {'name': 'Cash out', 'factIds': cash_out}])
    ctx.note('Transfers between your own bank and cash accounts are neither in nor out.')


# ---------------------------------------------------------------------------------------------------------------
# Owed, ledger, tax, bank


def top_overdue(db, ctx: ToolContext, args: TopOverdueArgs) -> None:
    from services.routes.reporting.financial import _ageing

    sides = {'customers': ['receivables'], 'suppliers': ['payables'], 'both': ['receivables', 'payables']}[args.kind]
    rows_out = []
    for report_type in sides:
        report = _ageing(db, ctx.tenant, ctx.today, report_type, ids=True)
        rows = [row for row in report['rows'] if (row['dueDate'] or row['documentDate']) < ctx.today]
        groups: dict[str, dict] = {}
        for row in rows:
            name = row['contactName'] or 'No contact named'
            group = groups.setdefault(name, {'amount': ZERO, 'count': 0, 'oldest': None})
            group['amount'] += _amount(row['outstanding'])
            group['count'] += 1
            due = row['dueDate'] or row['documentDate']
            group['oldest'] = due if group['oldest'] is None or due < group['oldest'] else group['oldest']
        source, href = _ageing_source(ctx, report_type, ctx.today)
        noun = 'customers' if report_type == 'receivables' else 'suppliers'
        ctx.facts.add(f'Overdue {"invoices" if noun == "customers" else "bills"}', len(rows), 'count',
                      source=source, href=href)
        total = ctx.facts.add(f'Total overdue {"from customers" if noun == "customers" else "to suppliers"}',
                              sum((g['amount'] for g in groups.values()), ZERO), 'MYR', source=source, href=href)
        ctx.facts.add(f'Total still {"to collect" if noun == "customers" else "to pay"} (all open items, overdue or '
                      'not)', report['totals']['total'], 'MYR', source=source, href=href)
        ranked = sorted(groups.items(), key=lambda item: (-item[1]['amount'], item[0]))[:args.limit]
        side_rows = []
        for name, group in ranked:
            shown = ctx.untrusted(name)
            label = f'{shown} owes us (overdue)' if noun == 'customers' else f'We owe {shown} (overdue)'
            fact = ctx.facts.add(label, group['amount'], 'MYR', source=source, href=href)
            ctx.facts.add(f'Oldest overdue item for {shown} was due', group['oldest'], 'date', source=source,
                          href=href)
            side_rows.append({'factId': fact, 'label': shown,
                              'sub': f'{group["count"]} overdue, oldest due {group["oldest"].isoformat()}'})
        rows_out.append((noun, side_rows, total))
        if not rows:
            ctx.note(f'No {"invoice" if noun == "customers" else "bill"} is overdue as of {ctx.today.isoformat()}.')
    noun, side_rows, total = rows_out[0]
    ctx.view('ranking', f'Overdue by {noun[:-1]}', side_rows, total=total)


def trial_balance(db, ctx: ToolContext, args: AsOfArgs) -> None:
    from services.routes.reporting.financial import _account_balances

    as_of = args.as_of or ctx.today
    rows = _account_balances(db, ctx.tenant, as_of)
    source = f'Trial balance, as of {as_of.isoformat()}'
    href = ctx.facts.link('ledger', {'section': 'trial'})
    debit = sum((_amount(row['debit']) for row in rows), ZERO)
    credit = sum((_amount(row['credit']) for row in rows), ZERO)
    ctx.facts.add('Trial balance date', as_of, 'date', source=source, href=href)
    ctx.facts.add('Total debits', debit, 'MYR', source=source, href=href)
    ctx.facts.add('Total credits', credit, 'MYR', source=source, href=href)
    ctx.facts.add('Debits equal credits', 'yes' if debit == credit else 'no', 'text', source=source, href=href)
    with_balance = [row for row in rows if _amount(row['debit']) != _amount(row['credit'])]
    ctx.facts.add('Accounts with a balance', len(with_balance), 'count', source=source, href=href)
    items = []
    for row in sorted(with_balance, key=lambda r: (-abs(_amount(r['debit']) - _amount(r['credit'])), r['code'])
                      )[:TRIAL_BALANCE_ROWS]:
        balance = _amount(row['debit']) - _amount(row['credit'])
        name = ctx.untrusted(f'{row["code"]} {row["name"]}', 60)
        fact = ctx.facts.add(f'Account {name} ({row["account_type"]}), {"debit" if balance > 0 else "credit"} balance',
                             abs(balance), 'MYR', source=source, href=href)
        items.append({'factId': fact, 'label': name, 'sub': f'{row["account_type"]}, {"Dr" if balance > 0 else "Cr"}'})
    ctx.view('table', 'Largest balances', items, columns=['Account', 'Balance'])
    if len(with_balance) > TRIAL_BALANCE_ROWS:
        ctx.note('Showing the largest balances only; open the trial balance for all accounts.')
    if not rows:
        ctx.note('Nothing has been posted yet.')


def recorded_tax_summary(db, ctx: ToolContext, args: DateRangeArgs) -> None:
    from services.routes.reporting.financial import TAX_NOTE, _tax_summary

    report = _tax_summary(db, ctx.tenant, args.from_date, args.to_date)
    source = f'Tax summary (recorded tax), {args.from_date.isoformat()} to {args.to_date.isoformat()}'
    href = ctx.facts.link('reports', {'report': 'tax-summary', 'fromDate': args.from_date.isoformat(),
                                      'toDate': args.to_date.isoformat()})
    totals = report['totals']
    output = ctx.facts.add('Recorded output tax (on sales)', totals['outputTax'], 'MYR', source=source, href=href)
    ctx.facts.add('Recorded input tax (on purchases)', totals['inputTax'], 'MYR', source=source, href=href)
    ctx.facts.add('Recorded output tax less input tax', totals['net'], 'MYR', source=source, href=href)
    months, output_ids, input_ids = [], [], []
    for month in report['months'][:6]:
        months.append(month['month'])
        output_ids.append(ctx.facts.add(f'Recorded output tax, {month["month"]}', month['outputTax'], 'MYR',
                                        source=source, href=href))
        input_ids.append(ctx.facts.add(f'Recorded input tax, {month["month"]}', month['inputTax'], 'MYR',
                                       source=source, href=href))
    if len(months) > 1:
        ctx.view('trend', 'Recorded tax by month', [], months=months,
                 series=[{'name': 'Output tax', 'factIds': output_ids}, {'name': 'Input tax', 'factIds': input_ids}])
    else:
        ctx.view('figure', 'Recorded output tax', [{'factId': output, 'label': 'Recorded output tax'}])
    ctx.note(f'{TAX_NOTE}. AccordAI never calculates tax; ask your tax adviser what to file.')
    if not report['months']:
        ctx.note('No tax was recorded on posted documents in that period.')


def bank_balances(db, ctx: ToolContext, args: AsOfArgs) -> None:
    from services.routes.reporting.business_summary import (
        _bank_balances,
        _cash_accounts,
    )
    from services.routes.reporting.financial import _account_balances

    as_of = args.as_of or ctx.today
    accounts = _cash_accounts(db, ctx.tenant)
    balances = {row['account_id']: _amount(row['debit']) - _amount(row['credit'])
                for row in _account_balances(db, ctx.tenant, as_of)}
    report = _bank_balances(as_of, balances, accounts)
    source = f'Bank and cash balances in the books, as of {as_of.isoformat()}'
    href = ctx.facts.link('reports', {'report': 'balance-sheet', 'asOf': as_of.isoformat()})
    items = []
    for account in report['accounts'][:10]:
        name = ctx.untrusted(f'{account["code"]} {account["name"]}', 60)
        fact = ctx.facts.add(f'Balance of {name}', account['balance'], 'MYR', source=source,
                             href=ctx.facts.link('bank-accounts'), source_href=href)
        items.append({'factId': fact, 'label': name})
    total = ctx.facts.add('Total cash and bank', report['total'], 'MYR', source=source, href=href)
    ctx.facts.add('Balances date', as_of, 'date', source=source, href=href)
    ctx.view('ranking', 'Bank and cash balances', items, total=total)
    if not accounts:
        ctx.note('No cash or bank account is set up in the chart of accounts yet.')
    else:
        ctx.note('These are the balances in your books; the bank statement can differ until every line is matched.')


# ---------------------------------------------------------------------------------------------------------------
# Finding documents and a supplier's history


def find_document(db, ctx: ToolContext, args: FindDocumentArgs) -> None:
    from services.routes.search.routes import like_pattern

    params = {'tenant': ctx.tenant, 'number': like_pattern(args.number.casefold()) if args.number else None,
              'contact': like_pattern(args.contact.casefold()) if args.contact else None,
              'contact_q': args.contact.casefold() if args.contact else None,
              'amount': args.amount, 'min': args.min_amount, 'max': args.max_amount,
              'from': args.from_date, 'to': args.to_date,
              'category': {'sales': 'accounts_receivable', 'purchases': 'accounts_payable'}.get(args.kind)}
    found: list[tuple[date | None, str, str, str, object, str, str]] = []
    party = "CASE WHEN r.category='accounts_receivable' THEN r.buyer_name ELSE r.supplier_name END"
    for row in db.execute(f"""SELECT r.id,r.record_code,r.invoice_number,r.reference_number,{party} AS party,
                r.invoice_date,r.total_amount,r.currency,d.kind
            FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
                AND d.excluded_at IS NULL
            WHERE r.tenant_id=%(tenant)s AND r.is_current AND r.validation_status='passed'
                AND (%(category)s::text IS NULL OR r.category=%(category)s)
                AND (%(number)s::text IS NULL OR lower(coalesce(r.invoice_number,'')||' '||coalesce(r.reference_number,'')
                    ||' '||coalesce(r.record_code,'')) LIKE %(number)s ESCAPE '\\')
                AND (%(contact)s::text IS NULL OR lower(coalesce({party},'')) LIKE %(contact)s ESCAPE '\\'
                    OR word_similarity(%(contact_q)s,lower(coalesce({party},''))) > 0.5)
                AND (%(amount)s::numeric IS NULL OR abs(r.total_amount-%(amount)s) < 0.005)
                AND (%(min)s::numeric IS NULL OR r.total_amount >= %(min)s)
                AND (%(max)s::numeric IS NULL OR r.total_amount <= %(max)s)
                AND (%(from)s::date IS NULL OR r.invoice_date >= %(from)s)
                AND (%(to)s::date IS NULL OR r.invoice_date <= %(to)s)
            ORDER BY r.invoice_date DESC NULLS LAST, r.record_code LIMIT %(limit)s""",
                          {**params, 'limit': FIND_LIMIT}).fetchall():
        number = ctx.untrusted(row['invoice_number'] or row['reference_number'] or row['record_code'], 40)
        found.append((row['invoice_date'], f'Approved {row["kind"]} {number}', ctx.untrusted(row['party'] or 'no name'),
                      row['currency'], row['total_amount'], ctx.facts.link('records', item=str(row['id'])),
                      f'Record {number}'))
    if _table_exists(db, 'erp_document_headers'):
        types = {'sales': list(SALES_TYPES), 'purchases': list(PURCHASE_TYPES)}.get(args.kind,
                                                                                  list(SALES_TYPES + PURCHASE_TYPES))
        for row in db.execute("""SELECT id,document_type,document_number,contact_name,document_date,total_amount,
                    currency,status FROM erp_document_headers
                WHERE tenant_id=%(tenant)s AND document_type=ANY(%(types)s)
                    AND (%(number)s::text IS NULL OR lower(document_number||' '||coalesce(reference_no,''))
                        LIKE %(number)s ESCAPE '\\')
                    AND (%(contact)s::text IS NULL OR lower(coalesce(contact_name,'')) LIKE %(contact)s ESCAPE '\\'
                        OR word_similarity(%(contact_q)s,lower(coalesce(contact_name,''))) > 0.5)
                    AND (%(amount)s::numeric IS NULL OR abs(total_amount-%(amount)s) < 0.005)
                    AND (%(min)s::numeric IS NULL OR total_amount >= %(min)s)
                    AND (%(max)s::numeric IS NULL OR total_amount <= %(max)s)
                    AND (%(from)s::date IS NULL OR document_date >= %(from)s)
                    AND (%(to)s::date IS NULL OR document_date <= %(to)s)
                ORDER BY document_date DESC, created_at DESC LIMIT %(limit)s""",
                              {**params, 'types': types, 'limit': FIND_LIMIT}).fetchall():
            number = ctx.untrusted(row['document_number'], 40)
            page = 'sales' if row['document_type'] in SALES_TYPES else 'purchases'
            kind = row['document_type'].replace('-', ' ').capitalize()
            found.append((row['document_date'], f'{kind} {number} ({row["status"]})',
                          ctx.untrusted(row['contact_name'] or 'no contact'), row['currency'], row['total_amount'],
                          ctx.facts.link(page, item=str(row['id'])), f'{page.capitalize()} {number}'))
    found.sort(key=lambda item: (item[0] or date.min), reverse=True)
    ctx.facts.add('Documents found', len(found[:FIND_LIMIT]), 'count', source='Search of records and documents',
                  href=ctx.facts.link('records'))
    items = []
    for day, title, party_name, currency, amount, href, source in found[:FIND_LIMIT]:
        when = day.isoformat() if day else 'no date'
        before = len(ctx.facts.items)
        _money_fact(ctx, f'{title}, {party_name} ({when})', amount, currency, source=source, href=href)
        if len(ctx.facts.items) > before:
            items.append({'factId': list(ctx.facts.items)[-1], 'label': title, 'sub': f'{party_name}, {when}'})
    ctx.view('table', 'Documents found', items, columns=['Document', 'Amount'])
    if not found:
        ctx.note('No approved record or typed document matches those details.')
    elif len(found) > FIND_LIMIT:
        ctx.note('More documents match; add a number, contact or date to narrow the search.')


def _supplier_names(db, ctx: ToolContext, query: str) -> list[str]:
    from services.routes.search.routes import like_pattern

    text = query.casefold()
    sources = ["""SELECT supplier_name AS name FROM standardised_records
                WHERE tenant_id=%(tenant)s AND is_current AND validation_status='passed'
                    AND category='accounts_payable' AND supplier_name IS NOT NULL"""]
    if _table_exists(db, 'erp_document_headers'):
        sources.append("""SELECT contact_name FROM erp_document_headers
                WHERE tenant_id=%(tenant)s AND document_type=ANY(%(types)s) AND contact_name IS NOT NULL""")
    rows = db.execute(f"""WITH names AS ({' UNION '.join(sources)})
        SELECT name,word_similarity(%(q)s,lower(name)) AS score FROM names
        WHERE lower(name) LIKE %(like)s ESCAPE '\\' OR word_similarity(%(q)s,lower(name)) > 0.5
        ORDER BY (lower(name) LIKE %(like)s ESCAPE '\\') DESC, score DESC, name LIMIT 3""",
                      {'tenant': ctx.tenant, 'q': text, 'like': like_pattern(text),
                       'types': list(TYPED_BILLS + TYPED_CREDITS + TYPED_PAYMENTS)}).fetchall()
    return [row['name'] for row in rows]


def supplier_history(db, ctx: ToolContext, args: SupplierHistoryArgs) -> None:
    from services.routes.reporting.financial import _ageing

    end = args.to_date or ctx.today
    start = args.from_date or (end - timedelta(days=365))
    names = _supplier_names(db, ctx, args.supplier)
    if not names:
        ctx.note('No supplier with a name like that has approved bills or typed purchase documents.')
        return
    name = names[0]
    shown = ctx.untrusted(name)
    events: list[tuple[date, str, Decimal, str | None]] = []
    billed = credited = paid = ZERO
    bills = payments = 0
    if _table_exists(db, 'erp_document_headers'):
        for row in db.execute("""SELECT id,document_type,document_number,document_date,total_amount
                FROM erp_document_headers
                WHERE tenant_id=%(tenant)s AND contact_name=%(name)s AND document_type=ANY(%(types)s)
                    AND currency='MYR' AND status='ready' AND document_date BETWEEN %(start)s AND %(end)s
                ORDER BY document_date DESC LIMIT 200""",
                              {'tenant': ctx.tenant, 'name': name, 'start': start, 'end': end,
                               'types': list(TYPED_BILLS + TYPED_CREDITS + TYPED_PAYMENTS)}).fetchall():
            amount = _amount(row['total_amount'])
            kind = row['document_type']
            if kind in TYPED_BILLS:
                billed, bills = billed + amount, bills + 1
            elif kind in TYPED_CREDITS:
                credited += amount
            else:
                paid, payments = paid + amount, payments + 1
            title = f'{kind.replace("-", " ").capitalize()} {ctx.untrusted(row["document_number"], 40)}'
            events.append((row['document_date'], title, amount, ctx.facts.link('purchases', item=str(row['id']))))
    for row in db.execute("""SELECT r.id,r.invoice_number,r.record_code,r.invoice_date,r.total_amount,d.kind,
                COALESCE((SELECT SUM(a.amount) FROM settlement_allocations a
                    JOIN settlements s ON s.id=a.settlement_id AND s.tenant_id=a.tenant_id
                    WHERE a.tenant_id=r.tenant_id AND a.record_id=r.id AND a.status='active' AND s.status='recorded'
                        AND s.settlement_date<=%(end)s
                        AND NOT EXISTS (SELECT 1 FROM settlement_allocations x
                            WHERE x.tenant_id=a.tenant_id AND x.reverses_allocation_id=a.id)),0) AS settled
            FROM standardised_records r JOIN documents d ON d.id=r.document_id AND d.tenant_id=r.tenant_id
                AND d.excluded_at IS NULL
            WHERE r.tenant_id=%(tenant)s AND r.is_current AND r.validation_status='passed'
                AND r.category='accounts_payable' AND r.currency='MYR' AND r.supplier_name=%(name)s
                AND COALESCE(r.invoice_date,(d.uploaded_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date)
                    BETWEEN %(start)s AND %(end)s
            ORDER BY r.invoice_date DESC NULLS LAST LIMIT 200""",
                          {'tenant': ctx.tenant, 'name': name, 'start': start, 'end': end}).fetchall():
        amount = _amount(row['total_amount'])
        if row['kind'] == 'credit_note':
            credited += amount
        else:
            billed, bills = billed + amount, bills + 1
        paid += _amount(row['settled'])
        number = ctx.untrusted(row['invoice_number'] or row['record_code'], 40)
        title = f'Approved {row["kind"].replace("_", " ")} {number}'
        events.append((row['invoice_date'] or start, title, amount, ctx.facts.link('records', item=str(row['id']))))
    report = _ageing(db, ctx.tenant, ctx.today, 'payables', ids=True)
    open_rows = [row for row in report['rows'] if row['contactName'] == name]
    source = f'Purchases from {shown}, {start.isoformat()} to {end.isoformat()}'
    href = ctx.facts.link('purchases', {'q': name[:80]})
    ageing_source, ageing_href = _ageing_source(ctx, 'payables', ctx.today)
    ctx.facts.add('Supplier', shown, 'text', source=source, href=href)
    ctx.facts.add('History from', start, 'date', source=source, href=href)
    ctx.facts.add('History to', end, 'date', source=source, href=href)
    ctx.facts.add(f'Bills from {shown}', bills, 'count', source=source, href=href)
    ctx.facts.add(f'Total billed by {shown}', billed, 'MYR', source=source, href=href)
    ctx.facts.add(f'Credit notes from {shown}', credited, 'MYR', source=source, href=href)
    ctx.facts.add(f'Payments recorded to {shown}', paid, 'MYR', source=source, href=href)
    owed = ctx.facts.add(f'Still owed to {shown}', sum((_amount(r['outstanding']) for r in open_rows), ZERO), 'MYR',
                         source=ageing_source, href=ageing_href)
    items = []
    for day, title, amount, item_href in sorted(events, key=lambda e: e[0], reverse=True)[:8]:
        fact = ctx.facts.add(f'{title}, {day.isoformat()}', amount, 'MYR', source=source, href=item_href)
        items.append({'factId': fact, 'label': title, 'sub': day.isoformat()})
    for row in open_rows[:3]:
        due = row['dueDate'] or row['documentDate']
        ctx.facts.add(f'Open: {ctx.untrusted(row["documentNumber"] or "no number", 40)}, due {due.isoformat()}',
                      row['outstanding'], 'MYR', source=ageing_source, source_href=ageing_href,
                      href=_ageing_item_href(ctx, row, 'payables'))
    ctx.view('table', f'History with {shown}', items, total=owed, columns=['Document', 'Amount'])
    if len(names) > 1:
        ctx.note('Other suppliers have similar names; ask with the full name to see one of them.')
    if not events:
        ctx.note('No bills or payments with this supplier in that period.')


def help_lookup(_db, ctx: ToolContext, args: HelpArgs) -> None:
    from services.assistant import helpguide

    for score, item in helpguide.search(args.topic, 2):
        if score >= helpguide.MIN_SCORE and all(entry['id'] != item.id for entry in ctx.help):
            ctx.help.append({'id': item.id, 'title': item.title, 'text': item.body})
    if not ctx.help:
        ctx.note('The AccordAI guide has no entry on that topic.')


MORE_TOOLS = (
    Tool('sales_by_customer', 'sales by customer',
         'Posted sales split by customer for a date range, largest first, with the period total.',
         ContactSplitArgs, sales_by_customer),
    Tool('purchases_by_supplier', 'purchases by supplier',
         'Posted purchases and costs split by supplier for a date range, largest first, with the period total.',
         ContactSplitArgs, purchases_by_supplier),
    Tool('expenses_by_account', 'expenses by month',
         'Posted expenses month by month (trend over 2-12 months) and the largest expense accounts; optionally one '
         'account (by name or code) month by month.', TrendArgs, expenses_by_account),
    Tool('cash_in_out_by_month', 'cash in and out by month',
         'Money into and out of the cash and bank accounts, month by month (2-12 months).',
         CashTrendArgs, cash_in_out_by_month),
    Tool('top_overdue', 'the ageing report by contact',
         'Customers who owe us the most overdue, or suppliers we owe the most overdue, with their oldest due date.',
         TopOverdueArgs, top_overdue),
    Tool('trial_balance', 'the trial balance',
         'Total debits and credits, whether they agree, and the largest account balances, as of a date.',
         AsOfArgs, trial_balance),
    Tool('recorded_tax_summary', 'the tax summary of recorded tax',
         'Output and input tax recorded on posted documents for a date range, by month. Recorded tax only: never a '
         'calculation or advice.', DateRangeArgs, recorded_tax_summary),
    Tool('find_document', 'a search of records and documents',
         'Find approved records and typed documents by number, contact, exact amount or amount range, and dates.',
         FindDocumentArgs, find_document),
    Tool('bank_balances', 'the bank and cash balances',
         'The balance of each bank and cash account in the books, and their total, as of a date.',
         AsOfArgs, bank_balances),
    Tool('supplier_history', "a supplier's bills and payments",
         "One supplier's bills, credit notes and payments over a period (default the last year), and what is still "
         'owed to them.', SupplierHistoryArgs, supplier_history),
    Tool('help_lookup', 'the AccordAI guide',
         'Explain an accounting term or how AccordAI works (approval, Please check, Fraud Shield, reconciliation, '
         'accruals, credit notes, trial balance) from the curated guide.', HelpArgs, help_lookup),
)
