"""Starter questions per page, and question cards by topic. Each one is answered by the fallback router too
(tests/unit/assistant), so it works even when the model is unavailable."""
from __future__ import annotations

GENERAL = [
    'Which bills are due next week?',
    'How much profit did we make this month?',
    'Who are our top suppliers this month?',
    'How many documents are waiting for review?',
]

PAGES = {
    'today': ['Which bills are due next week?', 'Which invoices are overdue?',
              'How many documents are waiting for review?', 'How far is the month-end close?'],
    'dashboard': GENERAL,
    'reports': ['Why were expenses higher this month than last month?', 'How much profit did we make this month?',
                'What are our total assets and liabilities?', 'What did we spend the most on this month?'],
    'documents': ['How many documents are waiting for review?', 'Which documents need fixing?',
                  'Why is this document flagged?', 'Find documents that mention delivery'],
    'exceptions': ['Which documents need fixing?', 'How many documents are waiting for approval?',
                   'Why is this document flagged?', 'How many documents are waiting for review?'],
    'records': ['Which bills are due next week?', 'Which invoices are overdue?',
                'Who are our top customers this month?', 'Find records for Pauh Builders'],
    'reconciliation': ['How many bank lines are unmatched?', 'What is the oldest unmatched bank line?',
                       'How far is the month-end close?', 'What are our total assets and liabilities?'],
    'purchases': ['Which bills are due next week?', 'Who are our top suppliers this month?',
                  'What did we spend the most on this month?', 'Which bills are overdue?'],
    'sales': ['Which invoices are overdue?', 'Who are our top customers this month?',
              'Which invoices are due in the next two weeks?', 'How much did we sell this month?'],
    'money-out': ['Which bills are due next week?', 'Which bills are overdue?',
                  'Who are our top suppliers this month?', 'How many bank lines are unmatched?'],
    'money-in': ['Which invoices are overdue?', 'Who are our top customers this month?',
                 'How many bank lines are unmatched?', 'How much did we sell this month?'],
    'approvals': ['How many documents are waiting for approval?', 'Which documents need fixing?',
                  'Why is this document flagged?', 'How far is the month-end close?'],
}


# Follow-ups after an answer from each tool. They are short on purpose: the browser sends the last turns back, and
# services/assistant/memory.py resolves "and last month?" or "why?" against the tool and period just used.
FOLLOW_UPS = {
    'profit_and_loss': ['And last month?', 'Why did it change?', 'Which customers bought the most?',
                        'Show expenses by month'],
    'compare_periods': ['Which accounts changed most?', 'And the month before?', 'Show expenses by month',
                        'Which suppliers did we buy from?'],
    'top_contacts': ['And last month?', 'Show sales by customer this month', 'Which customers owe us the most?'],
    'sales_by_customer': ['And last month?', 'Which customers owe us the most?', 'Why did sales change?'],
    'purchases_by_supplier': ['And last month?', 'Which bills are due next week?', 'Show expenses by month'],
    'expenses_by_account': ['What did we spend the most on this month?', 'Show purchases by supplier this month',
                            'Why were expenses higher this month than last month?'],
    'cash_in_out_by_month': ['What are our bank balances?', 'How many bank lines are unmatched?',
                             'Which invoices are overdue?'],
    'bank_balances': ['Show cash in and out by month', 'How many bank lines are unmatched?',
                      'Which bills are due next week?'],
    'due_soon': ['What about overdue ones?', 'Which customers owe us the most?',
                 'Which invoices are due in the next two weeks?'],
    'top_overdue': ['What about suppliers?', 'Which invoices are overdue?', 'Which bills are due next week?'],
    'contact_balance': ['Which customers owe us the most?', 'Which invoices are overdue?'],
    'supplier_history': ['Which bills are due next week?', 'Show purchases by supplier this month'],
    'trial_balance': ['What are our total assets and liabilities?', 'And last month?', 'What is a trial balance?'],
    'balance_sheet': ['What are our bank balances?', 'Show the trial balance', 'And last month?'],
    'recorded_tax_summary': ['And last month?', 'What does recorded tax mean?', 'How much did we sell this month?'],
    'find_document': ['Which bills are due next week?', 'Which invoices are overdue?'],
    'document_queue': ['Which documents need fixing?', 'How far is the month-end close?', 'What is an exception?'],
    'month_end_status': ['How many bank lines are unmatched?', 'How many documents are waiting for review?',
                         'What does closing the month involve?'],
    'bank_unmatched': ['What are our bank balances?', 'How does bank reconciliation work in AccordAI?',
                       'How far is the month-end close?'],
    'explain_document': ['Why does a value say Please check?', 'What does Fraud Shield mean?',
                         'How does approval work?'],
}


# ASK-01: ready-made questions by topic, for a person who does not know what to ask. (question, explanation): only the
# ratio questions carry an explanation, in everyday words that match the formulas in services/assistant/insight_tools.py.
# The wording is what the fallback router recognises, so reword a card only with tests/unit/assistant passing.
CARD_GROUPS = (
    ('cash', 'Cash', (
        ('What are our bank balances?', None),
        ('What is our working capital?',
         'Short-term assets minus short-term debts: what is left to run the business day to day.'),
        ('What is our current ratio?',
         ('How many ringgit of short-term assets we hold for each ringgit of short-term debt. Below 1 means the '
          'debts are larger than the assets.')),
        ('Show cash in and out for the last two months', None),
    )),
    ('profit', 'Profit', (
        ('How much profit did we make this month?', None),
        ('What is our gross margin this year?',
         'The share of income left after paying the cost of what we sold, before other expenses.'),
        ('What is our net margin this year?', 'The share of income left as profit after all expenses.'),
        ('How do expenses this month compare with last month?', None),
    )),
    ('owed-to-us', 'Money owed to us', (
        ('Which invoices are overdue?', None),
        ('Which customers owe us the most overdue money?', None),
        ('Which invoices are due in the next two weeks?', None),
    )),
    ('we-owe', 'Money we owe', (
        ('Which bills are due next week?', None),
        ('Which bills are overdue?', None),
        ('Which suppliers do we owe the most overdue money?', None),
    )),
    ('efficiency', 'Efficiency', (
        ('What are our debtor days?',
         ('What customers still owe, counted in days of the last 12 months of income. Lower means money comes in '
          'sooner.')),
        ('What are our creditor days?',
         ('What we still owe suppliers, counted in days of the last 12 months of expenses. Higher means we take '
          'longer to pay.')),
    )),
)


def question_groups() -> list[dict]:
    """The question cards by topic, built fresh so a caller can change what it gets."""
    return [{'id': key, 'title': title,
             'cards': [{'question': question, 'explanation': explanation} for question, explanation in cards]}
            for key, title, cards in CARD_GROUPS]


def suggestions_for(page: str | None, *, exclude: str | None = None, limit: int = 4,
                    tools: list[str] | None = None) -> list[str]:
    """Follow-ups for the tool that answered (when there is one), then the page's starter questions."""
    items = [question for name in (tools or [])[:1] for question in FOLLOW_UPS.get(name, [])]
    items += PAGES.get((page or '').strip().lower(), GENERAL)
    skip = (exclude or '').strip().casefold()
    seen, result = {skip}, []
    for item in items:
        if item.casefold() not in seen:
            seen.add(item.casefold())
            result.append(item)
    return result[:limit]
