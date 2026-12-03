"""Greetings, "who are you", "what can you do", thanks: friendly, deterministic replies (no model, no database).

Also the capabilities card (topics with example questions the panel shows as clickable chips) and, for a question
the assistant cannot answer yet, the closest questions it can answer. Every example question here is answered
without the model too (tests/unit/assistant/test_assistant_smart.py routes each one), so a chip always works.
"""
from __future__ import annotations

import difflib
import re

from services.assistant import helpguide

_NAME = r'(?:\s+(?:there|accordai|ask accordai|assistant|bot|team|all|everyone))?'
_END = r'[\s!.?,:)]*$'
INTENTS = (
    ('greeting', re.compile(r'^\s*(?:hi+|hello+|hey+|hiya|yo|howdy|greetings|good (?:morning|afternoon|evening|day)|'
                            r'selamat (?:pagi|petang|malam|tengah hari)|salam|assalamualaikum|hai|helo)' + _NAME +
                            r'(?:[\s,!.]+(?:how are you(?: doing)?|how\'?s it going|what\'?s up))?' + _END,
                            re.IGNORECASE)),
    ('who', re.compile(r'^\s*(?:(?:hi|hello|hey)[\s,!.]+)?(?:who are you|what are you|who is this|what is accordai|'
                       r'what\'?s accordai|what is ask accordai|what\'?s your name|introduce yourself|'
                       r'are you (?:a bot|an ai|ai|human|a person|chatgpt)|tell me about yourself)' + _END,
                       re.IGNORECASE)),
    ('capabilities', re.compile(r'^\s*(?:(?:hi|hello|hey)[\s,!.]+)?(?:what can (?:you|i) (?:do|ask|help with)(?: for me)?|'
                                r'what (?:can|do) you (?:know|answer|help with)|how can you help(?: me)?|'
                                r'what (?:questions|things|kind of questions) can i ask(?: you)?|what do you do|'
                                r'help|help me|menu|options|capabilities|what are your (?:capabilities|features)|'
                                r'show me what you can do|examples?|give me (?:some )?examples|where do i start|'
                                r'what should i ask)' + _END, re.IGNORECASE)),
    ('thanks', re.compile(r'^\s*(?:ok(?:ay)?[\s,]+)?(?:thanks?(?: you)?(?: so much| a lot| very much)?|thank u|thx|ty|cheers|'
                          r'terima kasih|great(?:,)? thanks|perfect|awesome|nice|cool|got it|noted|ok(?:ay)?|'
                          r'that\'?s (?:great|helpful|perfect|all)|appreciate it)' + _END, re.IGNORECASE)),
    ('bye', re.compile(r'^\s*(?:bye|goodbye|good bye|see you|see ya|later|that\'?s all(?: for now)?|nothing else)' + _END,
                       re.IGNORECASE)),
)

REPLIES = {
    'greeting': ("Hi! I'm Ask AccordAI. I read this company's posted books and documents and answer with figures "
                 "linked to their source report or record. Pick a question below or ask in your own words; follow-ups "
                 "like \"and last month?\" work too."),
    'who': ("I'm Ask AccordAI, the read-only assistant for this company's books. Every figure I show comes from your "
            "database and links to where it came from; the AI model only words the sentence. I never post, pay, "
            "approve or send anything, I don't give tax advice, and every question is logged."),
    'capabilities': ("Here is what I can answer from your books and the AccordAI guide. Choose a question to try it, "
                     "then ask follow-ups such as \"and last month?\", \"why?\" or \"which customer?\"."),
    'thanks': "You're welcome. Ask another question whenever you like.",
    'bye': "Goodbye. Your questions stay in this panel until you start a new chat.",
}
CARD_INTENTS = {'greeting', 'who', 'capabilities'}

TOPICS = (
    {'id': 'owed', 'title': 'Money owed and due', 'description': 'Receivables, payables, ageing and due dates.',
     'examples': ['Which invoices are overdue?', 'Which customers owe us the most?', 'Which bills are due next week?']},
    {'id': 'sales', 'title': 'Sales and customers', 'description': 'Posted sales, by customer and by month.',
     'examples': ['How much did we sell this month?', 'Show sales by customer this month',
                  'Who are our top customers this month?']},
    {'id': 'spending', 'title': 'Spending and suppliers', 'description': 'Expenses, suppliers and their history.',
     'examples': ['Show purchases by supplier this month', 'How have expenses changed over the last six months?',
                  'What did we spend the most on this month?']},
    {'id': 'reports', 'title': 'Profit and reports', 'description': 'Profit and loss, balance sheet, trial balance.',
     'examples': ['How much profit did we make this month?', 'Why were expenses higher this month than last month?',
                  'Show the trial balance']},
    {'id': 'cash', 'title': 'Cash and bank', 'description': 'Bank balances, cash in and out, unmatched lines.',
     'examples': ['What are our bank balances?', 'Show cash in and out by month', 'How many bank lines are unmatched?']},
    {'id': 'work', 'title': 'Documents and month-end', 'description': 'Review queue, close progress, finding a document.',
     'examples': ['How many documents are waiting for review?', 'How far is the month-end close?',
                  'Find bills over RM 1,000 this month']},
    {'id': 'tax', 'title': 'Recorded tax', 'description': 'Tax printed on posted documents (never calculated).',
     'examples': ['How much tax did we record this month?', 'How much SST did we record last month?']},
    {'id': 'guide', 'title': 'Accounting and AccordAI help', 'description': 'Terms explained and how the app works.',
     'examples': ['What is the difference between a bill and a credit note?', 'How does approval work?',
                  'Why does a value say Please check?']},
)


def intent(question: str) -> str | None:
    text = ' '.join((question or '').split())
    if not text or len(text) > 80:
        return None
    for name, pattern in INTENTS:
        if pattern.match(text):
            return name
    return None


def reply(name: str) -> str:
    return REPLIES[name]


def capabilities(supplier: str | None = None) -> list[dict]:
    """The topics card. ``supplier`` (the company's largest supplier, already sanitised) adds a history example."""
    topics = [dict(topic, examples=list(topic['examples'])) for topic in TOPICS]
    if supplier:
        topics[2]['examples'].append(f'What have we paid {supplier}?')
    return topics


def starter_questions(limit: int = 4) -> list[str]:
    return [topic['examples'][0] for topic in TOPICS][:limit]


_WORD = re.compile(r'[a-z]+')
_STOP = {'the', 'a', 'an', 'is', 'are', 'was', 'were', 'what', 'which', 'who', 'how', 'do', 'does', 'did', 'we', 'our',
         'us', 'me', 'my', 'i', 'you', 'to', 'of', 'in', 'on', 'for', 'and', 'or', 'this', 'that', 'it', 'much', 'many',
         'can', 'show', 'tell', 'please', 'about', 'with', 'from', 'by', 'have', 'has', 'be', 'any', 'there'}


def _terms(text: str) -> set[str]:
    return {helpguide._stem(word) for word in _WORD.findall(text.casefold()) if word not in _STOP}


def catalogue() -> list[str]:
    from services.assistant.suggestions import (
        PAGES,  # follow-ups are left out: they need the earlier turn
    )

    seen, items = set(), []
    for question in [q for topic in TOPICS for q in topic['examples']] + \
            [q for page in PAGES.values() for q in page] + [item.ask for item in helpguide.entries()]:
        if question.casefold() not in seen:
            seen.add(question.casefold())
            items.append(question)
    return items


def closest(question: str, limit: int = 3) -> list[str]:
    """The questions the assistant can answer that are nearest to this one (word overlap, then spelling)."""
    words = _terms(question)
    scored = []
    for candidate in catalogue():
        terms = _terms(candidate)
        overlap = len(words & terms) / max(1, len(words | terms))
        ratio = difflib.SequenceMatcher(None, question.casefold(), candidate.casefold()).ratio()
        scored.append((overlap * 2 + ratio, candidate))
    scored.sort(key=lambda pair: -pair[0])
    picked = [candidate for _, candidate in scored[:limit]]
    for starter in starter_questions():
        if len(picked) >= limit:
            break
        if starter not in picked:
            picked.append(starter)
    return picked[:limit]
