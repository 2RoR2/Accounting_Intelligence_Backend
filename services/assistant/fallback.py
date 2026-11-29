"""Deterministic answers when the model is unavailable, over budget or rejected (so the demo never shows an error).

route_question maps the question to one tool with arguments by keywords; render_table turns facts into a short
answer the server writes itself ("Here are the figures from the profit and loss report:" plus one line per fact).
Every value shown still comes from a tool, so the fallback obeys the same number rule as the model path.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from security.assistant_guard import format_value
from services.assistant.facts import FactBook
from services.assistant.tools import TOOLS, Args, Tool

MONTHS = {name.lower(): index for index, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.lower(): index for index, name in enumerate(calendar.month_abbr) if name})
MONTHS['sept'] = 9
MONTH_WORD = re.compile(r'\b(' + '|'.join(sorted(MONTHS, key=len, reverse=True)) + r')\b', re.IGNORECASE)
STOP_WORDS = {'a', 'an', 'the', 'find', 'search', 'look', 'for', 'show', 'me', 'where', 'is', 'are', 'any', 'all',
              'documents', 'document', 'records', 'record', 'invoice', 'invoices', 'bill', 'bills', 'that', 'which',
              'mention', 'mentions', 'mentioning', 'says', 'say', 'with', 'text', 'about', 'latest', 'last', 'our',
              'we', 'from', 'of', 'in', 'on', 'please', 'can', 'you', 'containing', 'contain', 'contains', 'printed',
              'word', 'words', 'line', 'lines', 'description', 'up', 'to', 'by', 'get', 'list'}
FALLBACK_LINES = 8


def _month_start(day: date, back: int = 0) -> date:
    year, month = day.year, day.month - back
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1)


def _month_end(first: date) -> date:
    return first.replace(day=calendar.monthrange(first.year, first.month)[1])


def _named_months(text: str, today: date) -> list[date]:
    """Month names in the question as first days, in the order written (a month after today means last year)."""
    result = []
    for match in MONTH_WORD.finditer(text):
        number = MONTHS[match.group(1).lower()]
        year = today.year if number <= today.month else today.year - 1
        first = date(year, number, 1)
        if first not in result:
            result.append(first)
    return result


def mentioned_period(text: str, today: date) -> tuple[date, date] | None:
    """The date range a question names, or None when it names none (a follow-up then keeps the earlier period)."""
    lowered = text.lower()
    months = _named_months(text, today)
    if months:
        return months[0], _month_end(months[0])
    if re.search(r'\blast month\b|\bprevious month\b', lowered):
        first = _month_start(today, 1)
        return first, _month_end(first)
    if re.search(r'\bthis month\b|\bmonth to date\b|\bmtd\b', lowered):
        first = _month_start(today)
        return first, _month_end(first)
    if re.search(r'\blast quarter\b|\blast (three|3) months\b|\bpast (three|3) months\b', lowered):
        return _month_start(today, 3), _month_end(_month_start(today, 1))
    if re.search(r'\b(this|the) year\b|\byear to date\b|\bytd\b', lowered):
        return date(today.year, 1, 1), today
    if re.search(r'\blast year\b|\bprevious year\b', lowered):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    return None


def period(text: str, today: date) -> tuple[date, date]:
    """The date range a question means: a named month, last month, this year, or this month (the default)."""
    named = mentioned_period(text, today)
    if named:
        return named
    first = _month_start(today)
    return first, _month_end(first)


NUMBER_WORDS = {'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
                'eleven': 11, 'twelve': 12}


def _months_back(text: str, default: int = 6) -> int:
    found = re.search(r'\b(?:last|past|previous)\s+(\d{1,2}|' + '|'.join(NUMBER_WORDS) + r')\s+months?\b', text.lower())
    if not found:
        return 12 if re.search(r'\b(this|last|the) year\b|\btwelve months\b', text.lower()) else default
    value = found.group(1)
    return max(2, min(12, int(value) if value.isdigit() else NUMBER_WORDS[value]))


AMOUNT = re.compile(r'(?:\brm|\bmyr)\s*([\d,]+(?:\.\d{1,2})?)\b|\b(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+\.\d{2})\b',
                    re.IGNORECASE)
DOC_NUMBER = re.compile(r'\b([A-Za-z]{1,6}[-/]?\d{2,}[A-Za-z0-9/-]*|\d{3,}[-/][A-Za-z0-9/-]+)\b')
NAME_TAIL = r'(?:\?|$|\s+(?:this|last|in|since|for|over|during|between|from)\b)'


def find_filters(text: str, today: date) -> dict | None:
    """Structured filters for find_document (an amount, a document number, a period), or None when there are none."""
    lowered = text.lower()
    filters: dict = {}
    amount = AMOUNT.search(text)
    if amount:
        value = (amount.group(1) or amount.group(2)).replace(',', '')
        if re.search(r'\b(over|above|more than|greater than|at least|exceeding|bigger than|larger than)\b', lowered):
            filters['min_amount'] = value
        elif re.search(r'\b(under|below|less than|at most|smaller than)\b', lowered):
            filters['max_amount'] = value
        else:
            filters['amount'] = value
    number = DOC_NUMBER.search(text)
    if number and not (amount and number.start() >= amount.start() and number.end() <= amount.end()):
        filters['number'] = number.group(1)[:40]
    named = mentioned_period(text, today)
    if named and (filters or re.search(r'\b(find|show|list|any)\b', lowered)):
        filters['from_date'], filters['to_date'] = named
    if not filters:
        return None
    if re.search(r'\b(bills?|purchases?|suppliers?|vendors?)\b', lowered):
        filters['kind'] = 'purchases'
    elif re.search(r'\b(invoices?|sales|customers?|clients?)\b', lowered):
        filters['kind'] = 'sales'
    contact = re.search(r'\bfrom\s+(?!last\b|this\b|the last\b)([A-Z][\w&.\'-]*(?:\s+[A-Z][\w&.\'-]*){0,4})', text)
    if contact:
        filters['contact'] = contact.group(1)[:80]
    return filters


def _history_supplier(text: str) -> str | None:
    patterns = (r'\b(?:history|bills and payments|dealings|transactions)\s+(?:with|for|from)\s+(.+?)' + NAME_TAIL,
                r'\b(?:have we|did we)\s+paid?\s+(?:to\s+)?(?!for\b)(.+?)' + NAME_TAIL,
                r'\b(?:payments?|paid)\s+to\s+(.+?)' + NAME_TAIL,
                r'\bhow much (?:have|did) we (?:pay|paid)\s+(?:to\s+)?(.+?)' + NAME_TAIL)
    for pattern in patterns:
        found = re.search(pattern, text, re.IGNORECASE)
        if found:
            name = re.sub(r'^(the|our)\s+', '', found.group(1).strip(' .,?'), flags=re.IGNORECASE)
            if len(name) >= 2 and name.lower() not in {'suppliers', 'them', 'everyone', 'vendors', 'it'}:
                return name[:80]
    return None


def compare_months(text: str, today: date) -> tuple[str, str]:
    """(earlier/base month, later/compared month) as YYYY-MM. "X than Y" compares Y (base) with X."""
    months = _named_months(text, today)
    if len(months) >= 2:
        first, second = months[0], months[1]
        a, b = (second, first) if re.search(r'\bthan\b', text, re.IGNORECASE) else (first, second)
    elif len(months) == 1:
        b = months[0]
        a = _month_start(b - timedelta(days=1))
    else:
        b = _month_start(today)
        a = _month_start(today, 1)
    return a.strftime('%Y-%m'), b.strftime('%Y-%m')


def _days(text: str) -> int:
    lowered = text.lower()
    found = re.search(r'\b(?:next|in|within)\s+(\d{1,2})\s+days?\b', lowered)
    if found:
        return max(1, min(60, int(found.group(1))))
    if re.search(r'\b(two|2) weeks\b|\bfortnight\b', lowered):
        return 14
    if re.search(r'\bthis month\b|\bmonth end\b', lowered):
        return 30
    return 7


def _search_terms(text: str) -> str | None:
    quoted = re.search(r'["“‘\']([^"”’\']{2,80})["”’\']', text)
    if quoted:
        return quoted.group(1).strip()
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9&.'/-]*", text) if w.lower() not in STOP_WORDS]
    terms = ' '.join(words)[:80].strip()
    return terms if len(terms) >= 2 else None


def _contact_name(text: str) -> str | None:
    patterns = (r'\b(?:does|do|did)\s+(.+?)\s+owe\b', r'\bowed?\s+(?:to us\s+)?by\s+(.+?)(?:\?|$|\s+as of\b)',
                r'\bwe\s+owe\s+(.+?)(?:\?|$|\s+as of\b)', r'\b(?:balance|outstanding)\s+(?:for|with|of)\s+(.+?)(?:\?|$)',
                r'\bowe\s+(?:to\s+)?(.+?)(?:\?|$)')
    for pattern in patterns:
        found = re.search(pattern, text, re.IGNORECASE)
        if found:
            name = re.sub(r'^(the|our|us)\s+', '', found.group(1).strip(' .,?'), flags=re.IGNORECASE)
            if len(name) >= 2 and name.lower() not in GROUPS and not NOT_A_NAME.search(name):
                return name[:80]
    return None


# Words that make a captured phrase a description, not a contact: "How much do customers owe us that is overdue?"
# used to look up a customer called "that is overdue" and answer "nothing overdue" (deep audit, 29 Nov 2026).
GROUPS = {'us', 'we', 'them', 'anyone', 'people', 'suppliers', 'customers', 'clients', 'debtors', 'creditors',
          'vendors', 'everyone', 'anybody', 'all customers', 'all suppliers', 'our customers', 'our suppliers'}
NOT_A_NAME = re.compile(r'^(?:that|which|who|what|in total|altogether|overall|so far|now|today|right now|all|any)\b|'
                        r'\b(?:overdue|outstanding|late|past due|unpaid|in total|altogether|this month|last month|'
                        r'customers?|clients?|suppliers?|vendors?|debtors?|creditors?)\b', re.IGNORECASE)


EXPLAIN = re.compile(r'\b(explain|summar\w*|walk me through|what does .* (show|mean))\b')
FORECAST = re.compile(r'\b(predict\w*|forecast\w*|projections?|projected|budget(?:ed)? for next|'
                      r'will (?:we|our|it|the company) (?:make|earn|sell|have|be)|next (?:year|quarter))\b')
REPORT_PAGES = {'insights', 'reports', 'dashboard'}

# Ask v3: ratios the server works out, "what should I do next?", collections and close readiness.
RATIO_PATTERNS = (
    ('gross_margin', re.compile(r'\bgross (?:profit )?margins?\b|\bgross profit (?:percentage|ratio)\b')),
    ('net_margin', re.compile(r'\b(?:net |profit |net profit )?margins?\b')),
    ('working_capital', re.compile(r'\bworking capital\b')),
    ('current_ratio', re.compile(r'\bcurrent ratio\b|\bquick ratio\b|\bliquidity\b|\bliquid\b')),
    ('debtor_days', re.compile(r'\bdebtors? days\b|\bdays sales outstanding\b|\bdso\b|\b(?:debt )?collection period\b|'
                               r'\bhow long (?:do|does it take) (?:our )?customers (?:take )?to pay\b')),
    ('creditor_days', re.compile(r'\bcreditors? days\b|\bdays payables? outstanding\b|\bdpo\b|'
                                 r'\bhow long (?:do|does it take) (?:we|us) (?:take )?to pay\b')),
)
NEXT_STEPS = re.compile(r"\bwhat should (?:i|we) (?:do|work on|focus on|look at|tackle|check|prioriti[sz]e)\b|"
                        r"\bwhat(?:'s| is) next\b|\bnext steps?\b|\bneeds? (?:my |our )?attention\b|"
                        r"\bwhat to do (?:today|next|first)\b|\bpriorit\w*\b|\bwhere should (?:i|we) start\b|"
                        r"\b(?:anything|what(?:'s| is)) urgent\b|\bto-?do list\b|\bai inbox\b|\binbox\b")
COLLECTIONS = re.compile(r'\bcollections?\b|\bpromise[sd]? to pay\b|\bbroken promises?\b|\bpromises?\b.{0,30}\bpay\w*\b|'
                         r'\bdisput\w*\b|\bwho (?:should|do) (?:i|we) chase first\b|\bchasing\b')
CLOSE_READY = re.compile(r"\bready to (?:close|sign off)\b|\bcan (?:we|i) (?:close|sign off)\b|\bclose readiness\b|"
                         r"\bblock\w* (?:the )?(?:month[- ]end )?clos\w*\b|\bclose blockers?\b|"
                         r"\b(?:stopping|preventing) (?:us from )?(?:the )?(?:month[- ]end )?clos\w*\b|"
                         r"\bwhy can'?t (?:we|i) close\b|\bsign[- ]?off\b|\bmissing documents\b|\bclose checklist\b|"
                         r"\bclose assistant\b")
WHY_CHANGE = re.compile(r"\bwhy\b|\bhow come\b|\bwhat (?:caused|drove|explains)\b")
CHANGE_SUBJECT = re.compile(r'\b(profit|income|sales|revenue|expense\w*|costs?|spend\w*|spent)\b')


def strong_route(question: str) -> tuple[Tool, Args] | None:
    """Close readiness, collections and next steps: asked as "what is ...?" they are still about this company
    ("What is blocking the month-end close?"), so they are routed before the guide is consulted."""
    lowered = ' '.join((question or '').split()).lower()
    for name, pattern in (('close_readiness', CLOSE_READY), ('collections_status', COLLECTIONS),
                          ('next_steps', NEXT_STEPS)):
        if pattern.search(lowered):
            tool = TOOLS[name]
            return tool, tool.args.model_validate({})
    return None


def route_v3(text: str, lowered: str, today: date) -> tuple[str, dict] | None:
    """Ratios, next steps, collections, close readiness and "why did X change?" (compare with the month before)."""
    for ratio, pattern in RATIO_PATTERNS:
        if pattern.search(lowered):
            named = mentioned_period(text, today)
            if ratio in {'gross_margin', 'net_margin'}:
                start, end = named if named else (date(today.year, 1, 1), today)
                return 'financial_ratio', {'ratio': ratio, 'from_date': start, 'to_date': min(end, today)}
            return 'financial_ratio', {'ratio': ratio, 'to_date': min(named[1], today) if named else None}
    if CLOSE_READY.search(lowered):
        return 'close_readiness', {}
    if COLLECTIONS.search(lowered):
        return 'collections_status', {}
    if NEXT_STEPS.search(lowered):
        return 'next_steps', {}
    if WHY_CHANGE.search(lowered) and CHANGE_SUBJECT.search(lowered):
        a, b = compare_months(text, today)
        return 'compare_periods', {'period_a': a, 'period_b': b}
    return None


def explain_report(lowered: str, context: dict, today: date) -> tuple[str, dict] | None:
    """ "Explain this report" from a report or the Insights page (an "Explain this" button): the tool that reads that
    report for the context's month. Profit and loss, business summary and Insights compare the month with the one
    before, which is what explains the figures; the balance sheet reads its month end; ageing reads what is due."""
    if not EXPLAIN.search(lowered) or re.search(r'\bdocument\b', lowered) or context.get('documentId'):
        return None
    report, page = context.get('reportType'), (context.get('page') or '').lower()
    if not report and page not in REPORT_PAGES:
        return None
    month = context.get('period')
    first = date(int(month[:4]), int(month[5:7]), 1) if month and re.fullmatch(r'\d{4}-\d{2}', month) else \
        _month_start(today)
    if report == 'balance-sheet':
        return 'balance_sheet', {'as_of': min(_month_end(first), today)}
    if report == 'ageing':
        return 'due_soon', {'kind': 'bills', 'days': 30, 'include_overdue': True}
    before = _month_start(first - timedelta(days=1))
    return 'compare_periods', {'period_a': before.strftime('%Y-%m'), 'period_b': first.strftime('%Y-%m')}


def route_question(question: str, context: dict, today: date) -> tuple[Tool, Args] | None:
    """Keyword router: the one tool (with arguments) that best fits the question, or None."""
    text = ' '.join((question or '').split())
    lowered = text.lower()

    def pick(name: str, **arguments) -> tuple[Tool, Args]:
        tool = TOOLS[name]
        return tool, tool.args.model_validate(arguments)

    explained = explain_report(lowered, context or {}, today)
    if explained:
        return pick(explained[0], **explained[1])
    if FORECAST.search(lowered):
        return None  # the books hold what happened; a forecast answered with this month's report would mislead
    document_id = (context or {}).get('documentId')
    if document_id and re.search(r'\b(why|explain|flag\w*|wrong|check\w*|problem|issue|exception|blocked|this document)\b',
                                 lowered):
        return pick('explain_document', document_id=str(document_id))
    v3 = route_v3(text, lowered, today)
    if v3:
        return pick(v3[0], **v3[1])
    named = mentioned_period(text, today)
    as_of = min(named[1], today) if named else today
    if re.search(r'\btrial balance\b|\btb\b', lowered):
        return pick('trial_balance', as_of=as_of)
    if re.search(r'\b(tax|taxes|sst|gst)\b', lowered):
        start, end = period(text, today)
        return pick('recorded_tax_summary', from_date=start, to_date=end)
    if re.search(r'\bcash ?flow\b|\bcash (?:in|out|movement)\b|\bmoney (?:in|out|coming in|going out)\b.*\b(month|monthly|'
                 r'trend)\b|\bin and out\b', lowered):
        return pick('cash_in_out_by_month', months=_months_back(text))
    if re.search(r'\b(expense\w*|cost\w*|spend\w*|spent|overheads?)\b', lowered) and re.search(
            r'\b(by|per|each|every)\s+(month|account|category)\b|\bmonthly\b|\bover time\b|\btrend\w*\b|'
            r'\b(?:last|past|previous)\s+\w+\s+months\b|\bwhich accounts\b|\bmonth by month\b', lowered):
        account = re.search(r'\bon\s+([a-z][a-z &/-]{1,40}?)\s+(?:each|per|by|every|over|monthly|in|this|last|the)\b',
                            lowered)
        word = account.group(1).strip() if account else None
        return pick('expenses_by_account', months=_months_back(text),
                    account=word if word and word not in {'average', 'the most', 'what'} else None)
    if re.search(r'\bbank balances?\b|\bcash balances?\b|\bhow much cash\b|\bcash (?:do we have|on hand|in (?:the )?bank)\b|'
                 r'\bmoney (?:do we have )?in (?:the |our )?bank\b|\bbalances? (?:of|in) (?:our|the|each) bank\b|'
                 r'\bbank accounts?\b', lowered):
        return pick('bank_balances', as_of=as_of)
    if re.search(r'\b(sales|revenue|income|sold)\b.*\b(by|per|for each|split by|broken down by)\s+(customers?|clients?)\b',
                 lowered):
        start, end = period(text, today)
        return pick('sales_by_customer', from_date=start, to_date=end)
    if re.search(r'\b(purchases?|spend\w*|spent|costs?|expenses?|bought)\b.*\b(by|per|for each|split by|broken down by)\s+'
                 r'(suppliers?|vendors?)\b', lowered):
        start, end = period(text, today)
        return pick('purchases_by_supplier', from_date=start, to_date=end)
    if re.search(r'\b(compare|compared|versus|vs\.?|higher|lower|increase\w*|decrease\w*|rise|rose|drop\w*|went up|'
                 r'went down|more than|less than)\b', lowered) and re.search(
                     r'\b(expense\w*|cost\w*|spend\w*|spent|income|sales|revenue|profit)\b', lowered):
        a, b = compare_months(text, today)
        return pick('compare_periods', period_a=a, period_b=b)
    overdue_party = re.search(
        r'\b(which|what|who|top|biggest|largest|main)\b.{0,30}\b(customers?|clients?|debtors?|suppliers?|vendors?|'
        r'creditors?)\b.{0,40}\b(overdue|late|owe\w*|outstanding|chase|unpaid|behind)\b|\bwho (?:owes|still owes) us\b|'
        r'\bwho do we (?:still )?owe\b|\b(?:biggest|top|largest) (?:debtors|creditors)\b|\bwho should (?:i|we) chase\b',
        lowered)
    if overdue_party:
        suppliers = re.search(r'\b(suppliers?|vendors?|creditors?|who do we)\b', lowered)
        return pick('top_overdue', kind='suppliers' if suppliers else 'customers')
    name = _contact_name(text)
    if name and re.search(r'\bowe[sd]?\b|\boutstanding\b|\bbalance\b', lowered):
        side = 'we_owe' if re.search(r'\bwe\s+owe\b', lowered) else 'owed_to_us' if re.search(
            r'\b(?:does|do|did)\s+.+\s+owe\b|\bowed?\s+(?:to us\s+)?by\b', lowered) else 'either'
        return pick('contact_balance', contact=name, side=side)
    supplier = _history_supplier(text)
    if supplier:
        start, end = named or (None, None)
        return pick('supplier_history', supplier=supplier, from_date=start, to_date=min(end, today) if end else None)
    filters = find_filters(text, today)
    if filters and (re.search(r'\b(find|search|look for|look up|where is|show|list|any|is there|which)\b', lowered)
                    or 'number' in filters) and not re.search(r'\b(due|overdue)\b', lowered):
        return pick('find_document', **filters)
    if re.search(r'\b(due|overdue|late|unpaid|outstanding|owe|owed|ageing|aging|to pay|to collect|collect)\b', lowered):
        receivable = re.search(r'\b(invoices?|customers?|receivables?|collect|owed to us|owe us)\b', lowered)
        overdue = bool(re.search(r'\b(overdue|late|unpaid|outstanding|ageing|aging)\b', lowered))
        return pick('due_soon', kind='invoices' if receivable else 'bills', days=_days(text), include_overdue=overdue)
    if re.search(r'\b(top|biggest|largest|main|most)\b.*\b(suppliers?|vendors?|customers?|clients?)\b', lowered) or \
            re.search(r'\bwho\b.*\b(buy|bought|spend|spent|sell|sold|pays?|paid)\b', lowered):
        start, end = period(text, today)
        customers = re.search(r'\b(customers?|clients?|sell|sold|sales)\b', lowered)
        return pick('top_contacts', kind='customers' if customers else 'suppliers', from_date=start, to_date=end)
    if re.search(r'\b(bank|cash) balance\b|\bhow much cash\b|\bbalance sheet\b|\bassets?\b|\bliabilit\w*\b|'
                 r'\bequity\b|\bnet worth\b', lowered):
        return pick('balance_sheet', as_of=today)
    if re.search(r'\b(profit|loss|p&l|p and l|income|revenue|sales|sell|sold|expenses?|costs?|spend|spent|earn\w*|'
                 r'made|make|margin)\b', lowered):
        start, end = period(text, today)
        return pick('profit_and_loss', from_date=start, to_date=end)
    if re.search(r'\b(bank|unmatched|reconcil\w*|statement lines?)\b', lowered):
        return pick('bank_unmatched')
    if re.search(r'\b(month[- ]?end|close the month|closing|close)\b', lowered):
        return pick('month_end_status')
    if re.search(r'\b(find|search|look for|where is|show me|mention\w*|says|contain\w*)\b', lowered):
        terms = _search_terms(text)
        if terms:
            if re.search(r'\b(mention\w*|says|text|printed|contain\w*|word|line|description)\b', lowered):
                return pick('search_document_text', query=terms)
            return pick('search_records', query=terms)
    if re.search(r'\b(documents?|reviews?|waiting|approv\w*|exceptions?|queue|to do|pending|uploads?|fixing|flagged)\b',
                 lowered):
        return pick('document_queue')
    return None


def render_table(tool_titles: list[str], ids: list[str], facts: FactBook, notes: list[str]) -> str:
    """The server-written answer for a fallback: a heading line, then one line per fact (values from the DB)."""
    if not ids:
        return ' '.join(notes) if notes else 'I found nothing in the books for that question.'
    title = ' and '.join(dict.fromkeys(tool_titles)) or 'the books'
    lines = [f'Here are the figures from {title}:']
    for fact_id in ids[:FALLBACK_LINES]:
        fact = facts.items[fact_id]
        lines.append(f'- {fact.label}: {format_value(fact.value, fact.unit)}')
    if len(ids) > FALLBACK_LINES:
        lines.append('More figures are listed below.')
    lines.extend(notes[:2])
    return '\n'.join(lines)
