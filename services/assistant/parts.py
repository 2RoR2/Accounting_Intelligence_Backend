"""Multi-part questions (ask v3): "What is our working capital and what does it mean?", "How much did we sell this
month, and which bills are due next week?".

``split`` cuts a question into at most three parts where each side reads as a question on its own (a question word,
"show", "list", or "what does it mean"). "Compare January and February" or "the difference between a bill and a credit
note" stay whole, because the words after "and" are not a question. The agent then plans each part like a question
of its own (a tool, a guide entry or general guidance) and answers them as sections of one reply.
"""
from __future__ import annotations

import re

MAX_PARTS = 3
STARTS = re.compile(
    r"^\s*(?:what|what's|whats|which|who|whom|how|why|when|where|is|are|was|were|do|does|did|can|could|should|"
    r"show|list|give|tell|explain|compare|find|any|has|have)\b", re.IGNORECASE)
# Joiners between parts: "?" followed by more text, ";", ", and", " and ", " also ", ". "
JOIN = re.compile(r'\?\s+|;\s*|\.\s+(?=[A-Z])|,?\s+(?:and also|and then|and|also|plus|as well as)\s+(?=\S)',
                  re.IGNORECASE)


def _clean(part: str) -> str:
    part = re.sub(r'^\s*(?:and|also|plus|then)\s+', '', part.strip(' ,;'), flags=re.IGNORECASE)
    return part.strip()


def split(question: str) -> list[str]:
    """The question's parts (one part when it is a single question)."""
    text = ' '.join((question or '').split())
    if len(text) < 12:
        return [text]
    pieces: list[str] = []
    start = 0
    for match in JOIN.finditer(text):
        before, after = text[start:match.start()], text[match.end():]
        if not _clean(before):
            continue
        # Split only where the next words read as a question of their own, and the part before does too.
        if STARTS.search(after) and (STARTS.search(before) or pieces):
            sep = text[match.start():match.end()]
            pieces.append(_clean(before) + ('?' if '?' in sep else ''))
            start = match.end()
            if len(pieces) == MAX_PARTS - 1:
                break
    pieces.append(_clean(text[start:]))
    pieces = [piece for piece in pieces if len(piece) >= 3]
    return pieces if len(pieces) > 1 else [text]
