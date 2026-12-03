"""The curated AccordAI guide (services/assistant/help/*.md) and how a question finds an entry.

Each entry is a short, plain-text explanation written by the team: accounting terms (accrual, trial balance, debit
and credit) and how AccordAI works (approval, "Please check", Fraud Shield, reconciliation). The text is trusted,
server-written and the same for every company, so a help answer needs no model call and no database read.

Lookup is keyword matching, not embeddings: every entry lists its keywords and phrases, a question scores by the
phrases it contains (longer phrases weigh more), and a small fuzzy match on the title catches near-spellings.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

HELP_DIR = Path(__file__).resolve().parent / 'help'
HELP_HREF = '/help'
SOURCE = 'AccordAI guide'
# One keyword plus some title likeness (an unrelated question scores under 0.7).
MIN_SCORE = 1.3
_WORD = re.compile(r"[a-z0-9&']+")
# A question about the books, not about a term: possessives, periods and amounts point at the company's own figures.
BOOKS = re.compile(r"\b(our|we|us|my|mine|this (?:month|year|week|quarter)|last (?:month|year|week|quarter)|today|"
                   r"yesterday|how much|how many|owe[sd]?|due|outstanding|total|top|biggest|largest|"
                   r"january|february|march|april|may|june|july|august|september|october|november|december)\b",
                   re.IGNORECASE)
HOW_TO = re.compile(r"^\s*(?:how (?:do|can|should|would) (?:i|we|you)|how to|how does|where (?:do|can) (?:i|we)|"
                    r"what happens (?:when|if|after)|can i|do i (?:need|have) to|why (?:does|do|is|are|would) "
                    r"(?:it|a|an|some|values?|fields?|accordai|ask accordai))\b", re.IGNORECASE)
# "Why is this document flagged?" is about one document (explain_document), not the guide.
DEFINE = re.compile(r"^\s*(?:what(?:'s| is| are| does| do)|whats|meaning of|define|explain|tell me about|"
                    r"difference between|is there a difference)\b|\bdifference between\b|\bwhat does .{2,60} mean\b",
                    re.IGNORECASE)


@dataclass(frozen=True)
class HelpEntry:
    id: str
    title: str
    ask: str
    keywords: tuple[str, ...]
    body: str

    def public(self) -> dict:
        return {'id': self.id, 'title': self.title, 'source': SOURCE, 'href': f'{HELP_HREF}#{self.id}'}


def _stem(word: str) -> str:
    for suffix in ('ing', 'ed', 'es', 's'):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[:-len(suffix)]
    return word


def _words(text: str) -> list[str]:
    return [_stem(word) for word in _WORD.findall((text or '').casefold().replace('-', ' '))]


def _parse(path: Path) -> HelpEntry:
    text = path.read_text(encoding='utf-8')
    _, head, body = text.split('---\n', 2)
    meta = dict(line.split(':', 1) for line in head.strip().splitlines() if ':' in line)
    keywords = tuple(item.strip().casefold() for item in meta.get('keywords', '').split(',') if item.strip())
    return HelpEntry(path.stem, meta['title'].strip(), meta.get('ask', meta['title']).strip(), keywords,
                     ' '.join(body.split()))


@lru_cache(maxsize=1)
def entries() -> tuple[HelpEntry, ...]:
    return tuple(_parse(path) for path in sorted(HELP_DIR.glob('*.md')))


def entry(entry_id: str) -> HelpEntry | None:
    return next((item for item in entries() if item.id == entry_id), None)


def _contains(words: list[str], phrase: list[str]) -> bool:
    size = len(phrase)
    return any(words[index:index + size] == phrase for index in range(len(words) - size + 1))


def score(question: str, item: HelpEntry) -> float:
    words = _words(question)
    if not words:
        return 0.0
    total = 0.0
    for keyword in item.keywords:
        phrase = _words(keyword)
        if phrase and _contains(words, phrase):
            total += 1.0 + 1.5 * (len(phrase) - 1)
    total += difflib.SequenceMatcher(None, ' '.join(words), ' '.join(_words(item.title))).ratio()
    return total


def search(question: str, limit: int = 3) -> list[tuple[float, HelpEntry]]:
    ranked = sorted(((score(question, item), item) for item in entries()), key=lambda pair: (-pair[0], pair[1].id))
    return [pair for pair in ranked[:limit] if pair[0] > 0]


def best(question: str, minimum: float = MIN_SCORE) -> HelpEntry | None:
    found = search(question, 1)
    return found[0][1] if found and found[0][0] >= minimum else None


def is_help_question(question: str) -> bool:
    """A how-to question, or a "what is / what does it mean" question that is not about the company's own figures."""
    text = ' '.join((question or '').split())
    if HOW_TO.search(text):
        return True
    return bool(DEFINE.search(text)) and not BOOKS.search(text)


def match_intent(question: str) -> HelpEntry | None:
    """The guide entry a question asks for, or None (then the question goes to the books)."""
    if not is_help_question(question):
        return None
    return best(question)


def related(item: HelpEntry, limit: int = 2) -> list[str]:
    """Other guide questions near this entry (follow-up chips after a help answer)."""
    ranked = sorted(((score(' '.join(item.keywords), other), other.ask) for other in entries() if other.id != item.id),
                    key=lambda pair: (-pair[0], pair[1]))
    return [ask for _, ask in ranked[:limit]]
