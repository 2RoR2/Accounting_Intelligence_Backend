"""Conversation memory for follow-ups ("and last month?", "why?", "which customer?").

The browser sends back the last turns it showed (at most three are used): the question, a short answer summary and
the ``memory`` the server returned with that answer (the tool and arguments it used). Nothing here is trusted:

* the question and summary are sanitised and masked like a new question, digits in the summary are replaced (the
  model must not copy a figure from it), and a summary of an answer built on document text is dropped;
* the tool must be in the allowlist and its arguments are validated again by the tool's strict argument model, so
  a tampered history can only ask for what a person could ask directly. Tenant and role still come from the session.

``resolve`` turns a follow-up into the tool call it means, without the model: the earlier tool with the new period,
or a pivot ("why?" after a profit question compares the month with the one before). Anything else returns None and
the question is answered as a new one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from security.assistant_guard import mask_text, untrusted_text
from services.assistant.fallback import _month_end, _month_start, mentioned_period
from services.assistant.runner import ToolCallInvalid, parse_call
from services.assistant.tools import TOOLS, Args, Tool
from services.extraction.lite.privacy import Masker

MAX_TURNS = 3
MAX_QUESTION_CHARS = 200
MAX_SUMMARY_CHARS = 300
# Answers built on text read from scans: their summary may quote document text, so it is never sent back.
DOCUMENT_TEXT_TOOLS = {'search_document_text', 'explain_document'}
PERIOD_TOOLS = {'profit_and_loss', 'top_contacts', 'sales_by_customer', 'purchases_by_supplier',
                'recorded_tax_summary'}
AS_OF_TOOLS = {'balance_sheet', 'trial_balance', 'bank_balances'}
TREND_TOOLS = {'expenses_by_account', 'cash_in_out_by_month'}
SALES_TOOLS = {'profit_and_loss', 'top_contacts', 'sales_by_customer', 'compare_periods'}
FOLLOW_UP = re.compile(
    r"^\s*(?:and|but|also|so|ok(?:ay)?|now|then|what about|how about|same for|same|what of|and for|and in|and the|"
    r"compared? (?:to|with)|vs\.?|versus|why|how come|which|who|show me|break (?:it|that) down|more|details?|"
    r"for|in|last|this|previous|the month before|by month|over time|what changed)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Turn:
    question: str
    summary: str
    tool: Tool | None
    args: Args | None

    def for_model(self) -> dict:
        view = {'question': self.question, 'answer_summary': self.summary}
        if self.tool and self.args is not None:
            view['tool'] = self.tool.name
            view['arguments'] = self.args.model_dump(mode='json', exclude_none=True)
        return view

    def for_audit(self) -> dict:
        return {'question': self.question[:120], 'tool': self.tool.name if self.tool else None}


def load(history, masker: Masker | None = None) -> tuple[list[Turn], list[str]]:
    """Validated, masked turns (oldest first, at most MAX_TURNS) and any sanitiser flags they raised."""
    masker = masker or Masker()
    turns, flags = [], []
    for item in list(history or [])[-MAX_TURNS:]:
        data = item if isinstance(item, dict) else item.model_dump()
        question, found = untrusted_text(data.get('question'), max_chars=MAX_QUESTION_CHARS)
        flags.extend(found)
        if found or not question:
            continue  # a question that reads like an instruction is not carried forward
        tool, args = None, None
        memory = data.get('memory') or {}
        if isinstance(memory, dict) and memory.get('tool'):
            try:
                tool, args = parse_call(memory.get('tool'), memory.get('args') or {})
            except ToolCallInvalid:
                tool, args = None, None
        summary = ''
        if not (tool and tool.name in DOCUMENT_TEXT_TOOLS):
            summary, found = untrusted_text(data.get('answer'), max_chars=MAX_SUMMARY_CHARS)
            flags.extend(found)
            summary = '' if found else re.sub(r'\d', '#', mask_text(masker, summary))
        turns.append(Turn(mask_text(masker, question), summary, tool, args))
    return turns, sorted(set(flags))


def is_follow_up(question: str) -> bool:
    text = ' '.join((question or '').split())
    words = text.split()
    return bool(words) and len(words) <= 9 and bool(FOLLOW_UP.search(text) or mentioned_period(text, date.today()))


def _month(day: date) -> str:
    return day.strftime('%Y-%m')


def _period_of(tool: str, args: dict, today: date) -> tuple[date, date] | None:
    if 'from_date' in args and args.get('from_date') and args.get('to_date'):
        return date.fromisoformat(str(args['from_date'])), date.fromisoformat(str(args['to_date']))
    if tool == 'compare_periods':
        first = date.fromisoformat(f"{args['period_b']}-01")
        return first, _month_end(first)
    if tool in AS_OF_TOOLS:
        day = date.fromisoformat(str(args.get('as_of') or today))
        return day.replace(day=1), day
    if tool in TREND_TOOLS and args.get('end_month'):
        first = date.fromisoformat(f"{args['end_month']}-01")
        return first, _month_end(first)
    return None


def _with_period(tool: str, args: dict, start: date, end: date, today: date) -> dict | None:
    if tool in PERIOD_TOOLS:
        return {**args, 'from_date': start.isoformat(), 'to_date': end.isoformat()}
    if tool == 'compare_periods':
        before = _month_start(start - timedelta(days=1))
        return {'period_a': _month(before), 'period_b': _month(start)}
    if tool in AS_OF_TOOLS:
        return {**args, 'as_of': min(end, today).isoformat()}
    if tool in TREND_TOOLS:
        return {**args, 'end_month': _month(start)}
    if tool == 'supplier_history':
        return {**args, 'from_date': start.isoformat(), 'to_date': min(end, today).isoformat()}
    return None


def _new_period(text: str, last_tool: str, last_args: dict, today: date) -> tuple[date, date] | None:
    lowered = text.lower()
    if re.search(r'\b(?:the )?(?:month|one) before\b|\bprevious one\b|\bmonth earlier\b', lowered):
        current = _period_of(last_tool, last_args, today)
        if current:
            first = _month_start(current[0] - timedelta(days=1))
            return first, _month_end(first)
    return mentioned_period(text, today)


def resolve(question: str, turns: list[Turn], today: date) -> tuple[Tool, Args] | None:
    """The tool call a follow-up means, from the last turn that used a tool; None when it is not a follow-up."""
    if not turns or not is_follow_up(question):
        return None
    last = next((turn for turn in reversed(turns) if turn.tool and turn.args is not None), None)
    if last is None:
        return None
    name = last.tool.name
    args = last.args.model_dump(mode='json', exclude_none=True)
    text = ' '.join(question.split())
    lowered = text.lower()
    span = _new_period(text, name, args, today) or _period_of(name, args, today)

    def pick(tool: str, arguments: dict) -> tuple[Tool, Args] | None:
        try:
            return parse_call(tool, arguments)
        except ToolCallInvalid:
            return None

    def month_span() -> tuple[date, date]:
        if span:
            return span[0].replace(day=1), _month_end(span[0].replace(day=1))
        first = _month_start(today)
        return first, _month_end(first)

    # Pivots: the same period, a different view of it.
    if re.search(r'^\s*(?:and\s+|but\s+|so\s+)?(?:why|how come|what changed|what caused|explain)\b', lowered):
        if name in {'profit_and_loss', 'expenses_by_account', 'top_contacts', 'sales_by_customer',
                    'purchases_by_supplier', 'compare_periods'}:
            start, _ = month_span()
            before = _month_start(start - timedelta(days=1))
            return pick('compare_periods', {'period_a': _month(before), 'period_b': _month(start)})
        return None
    owed = name in {'due_soon', 'top_overdue', 'contact_balance'}
    if re.search(r'\b(customers?|clients?|debtors?|who (?:bought|buys|paid))\b', lowered):
        if owed:
            return pick('top_overdue', {'kind': 'customers'})
        start, end = span or month_span()
        return pick('sales_by_customer', {'from_date': start.isoformat(), 'to_date': end.isoformat()})
    if re.search(r'\b(suppliers?|vendors?|creditors?)\b', lowered):
        if owed:
            return pick('top_overdue', {'kind': 'suppliers'})
        start, end = span or month_span()
        return pick('purchases_by_supplier', {'from_date': start.isoformat(), 'to_date': end.isoformat()})
    if name == 'due_soon' and re.search(r'\b(bills?|invoices?|overdue|late)\b', lowered):
        kind = 'invoices' if re.search(r'\binvoices?\b', lowered) else 'bills' if re.search(r'\bbills?\b', lowered) \
            else args.get('kind', 'bills')
        overdue = bool(re.search(r'\b(overdue|late)\b', lowered)) or bool(args.get('include_overdue'))
        return pick('due_soon', {**args, 'kind': kind, 'include_overdue': overdue})
    if re.search(r'\b(by month|each month|monthly|over time|trend|month by month)\b', lowered):
        if name in {'bank_balances', 'cash_in_out_by_month'}:
            return pick('cash_in_out_by_month', {})
        return pick('expenses_by_account', {})
    if re.search(r'\b(by account|which accounts?|break (?:it|that) down|what on|categor\w*)\b', lowered) and \
            name in {'profit_and_loss', 'compare_periods', 'expenses_by_account'}:
        start, end = span or month_span()
        return pick('profit_and_loss', {'from_date': start.isoformat(), 'to_date': end.isoformat()})
    if re.search(r'\b(sales|income|revenue)\b', lowered) and name in {'purchases_by_supplier', 'expenses_by_account'}:
        start, end = span or month_span()
        return pick('sales_by_customer', {'from_date': start.isoformat(), 'to_date': end.isoformat()})
    # The same question for another period.
    new = _new_period(text, name, args, today)
    if new:
        changed = _with_period(name, args, new[0], new[1], today)
        if changed is not None:
            return pick(name, changed)
    return None


def inherit_period(routed: tuple[Tool, Args], question: str, turns: list[Turn], today: date) -> tuple[Tool, Args]:
    """A question that routes on its own but names no period ("and expenses?", "who are our top customers?") asked
    right after a question about a period keeps that period. Anything else is returned unchanged."""
    if not turns or not is_follow_up(question) or mentioned_period(question, today):
        return routed
    last = next((turn for turn in reversed(turns) if turn.tool and turn.args is not None), None)
    if last is None:
        return routed
    span = _period_of(last.tool.name, last.args.model_dump(mode='json', exclude_none=True), today)
    tool, args = routed
    if not span:
        return routed
    changed = _with_period(tool.name, args.model_dump(mode='json', exclude_none=True), span[0], span[1], today)
    if changed is None:
        return routed
    try:
        return parse_call(tool.name, changed)
    except ToolCallInvalid:
        return routed


def memory_for(tool: Tool | None, args: Args | None) -> dict | None:
    """What the browser keeps and sends back with the next question (re-validated then)."""
    if tool is None or args is None:
        return None
    return {'tool': tool.name, 'args': args.model_dump(mode='json', exclude_none=True)}


__all__ = ['MAX_TURNS', 'TOOLS', 'Turn', 'inherit_period', 'is_follow_up', 'load', 'memory_for', 'resolve']
