"""How a validated answer template prints: a negative amount after a "down" word loses its minus sign.

The model writes "Income fell by {{f5}}" for a change fact whose value is -2200.70, and plain binding printed
"Income fell by -RM 2,200.70": a double negative. Here the same template is printed again with that one difference,
so it reads "Income fell by RM 2,200.70". It runs only after ``bind_numbers`` has accepted the template, so every
number rule still applies; nothing is calculated, and the sign is kept everywhere else, including after an "up" word
(a contradiction stays visible rather than being hidden).
"""
from __future__ import annotations

import re
from typing import Mapping

from security.assistant_guard import PLACEHOLDER, format_value

DOWN_WORDS = re.compile(r'\b(fell|fall|fallen|falling|down|dropped|drop|decreased?|decreasing|declined?|lower|less|'
                        r'lost|slipped|shrank|reduced?)\b', re.IGNORECASE)
UP_WORDS = re.compile(r'\b(rose|rise|risen|rising|up|increased?|increasing|grew|grow|higher|more|gained?|jumped|'
                      r'improved?)\b', re.IGNORECASE)
# Words before a placeholder are read only back to the start of its clause, so "expenses fell, and the net result
# was {{f5}}" does not treat "fell" as the wording for f5 (as in services/insights/commentary.py).
CLAUSE_BREAK = re.compile(r'[.,;:!?()]|\b(and|but|while|whereas|with)\b', re.IGNORECASE)


def _last_end(pattern: re.Pattern[str], text: str) -> int:
    last = -1
    for found in pattern.finditer(text):
        last = found.end()
    return last


def says_down(before: str) -> bool:
    """True when the nearest direction word in the clause before a placeholder is a "down" word."""
    tail = PLACEHOLDER.sub(' ', before[-80:])
    clause = tail[max(0, _last_end(CLAUSE_BREAK, tail)):]
    down = _last_end(DOWN_WORDS, clause)
    return down >= 0 and down > _last_end(UP_WORDS, clause)


def render_answer(template: str, facts: Mapping[str, Mapping[str, str]]) -> str:
    """The template printed as ``bind_numbers`` prints it, except a negative amount right after a "down" word."""
    def fill(match: re.Match[str]) -> str:
        fact = facts[match.group(1)]
        text = format_value(fact['value'], fact['unit'])
        if text.startswith('-') and says_down(template[:match.start()]):
            return text[1:]
        return text

    return re.sub(r'[ \t]{2,}', ' ', PLACEHOLDER.sub(fill, template)).strip()
