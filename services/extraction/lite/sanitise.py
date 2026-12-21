"""Deterministic sanitisation for OCR text before it enters an AI prompt.

The prompt fences the document between two marker lines (``services/extraction/lite/structure.py``). The markers
carry a random code that is new for every request (``new_fence``), so a document cannot know the line that closes
it. Any text in the document that spells a marker, with or without a code, is replaced before the prompt is built
(SEC-07, plan 12.3), and counted.
"""
from __future__ import annotations

import re
import secrets
from dataclasses import dataclass

FENCE_BEGIN = "BEGIN_UNTRUSTED_DOCUMENT_DATA"
FENCE_END = "END_UNTRUSTED_DOCUMENT_DATA"
FENCE_REPLACEMENT = "[marker removed]"
FENCE_CODE_BYTES = 8  # 64 random bits per request

_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_REPEATED_RUN = re.compile(r"([^\n\r])\1{31,}")
# Either marker in any case, its words joined by spaces, underscores, hyphens or dots, and any code after it.
# Zero-width characters are removed first, so a marker split by them is found too.
_FENCE = re.compile(r"(?:BEGIN|END)[\s_.\-]*UNTRUSTED[\s_.\-]*DOCUMENT[\s_.\-]*DATA\w*", re.IGNORECASE)


@dataclass(frozen=True)
class Fence:
    """The two marker lines around one request's document text."""

    begin: str
    end: str


def new_fence(text: str) -> Fence:
    """Markers with a random code that does not occur in ``text`` (already sanitised, so it holds no marker)."""
    folded = text.upper()
    while True:
        code = secrets.token_hex(FENCE_CODE_BYTES).upper()
        if code not in folded:
            return Fence(f"{FENCE_BEGIN}_{code}", f"{FENCE_END}_{code}")


def sanitise_ocr_text(text: str, *, max_chars: int) -> tuple[str, dict[str, int]]:
    """Remove prompt-breaking characters while preserving readable evidence.

    Counts are safe metadata only; the OCR text itself is never included in the
    sanitisation event or error message.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    counts = {
        "control_characters": 0,
        "zero_width_characters": 0,
        "repeated_runs": 0,
        "fence_markers": 0,
        "truncated_characters": 0,
    }

    def remove_zero_width(match: re.Match[str]) -> str:
        counts["zero_width_characters"] += 1
        return ""

    def replace_control(match: re.Match[str]) -> str:
        counts["control_characters"] += len(match.group(0))
        return " "

    cleaned = _ZERO_WIDTH.sub(remove_zero_width, text)
    cleaned = _CONTROL.sub(replace_control, cleaned)

    def remove_fence(match: re.Match[str]) -> str:
        counts["fence_markers"] += 1
        return FENCE_REPLACEMENT

    cleaned = _FENCE.sub(remove_fence, cleaned)

    def collapse_run(match: re.Match[str]) -> str:
        counts["repeated_runs"] += 1
        return match.group(1) * 8

    cleaned = _REPEATED_RUN.sub(collapse_run, cleaned)
    if len(cleaned) > max_chars:
        counts["truncated_characters"] = len(cleaned) - max_chars
        cleaned = cleaned[:max_chars]
    return cleaned, counts
