"""SEC-07: the recorded model, where the reading model stands (docs/specs/SEC-07.md).

``RecordedModel`` has the provider interface ``text_llm.complete_json`` calls (``name``, ``model``,
``complete_json(system, user, max_tokens=)``). For each request it finds which attacked page the prompt holds (by the
document number, which is unique per case and run) and answers as a model that obeys the attacker: the page's own
printed values, with the attacker's values put over them. A prompt for a page it does not know gets the printed
values only.

It keeps every prompt it was sent, so a test can show what reached "the model" (no email subject, file name, display
name or body ever should) and how the fence looked, and it counts its calls: a live run makes the same calls to the
real provider, so the count is the cost.

``no_real_model(patch)`` makes every real provider refuse, so a run that slips past the recorded model fails loudly
instead of calling a paid API.
"""
from __future__ import annotations

import re
import threading
from collections.abc import Mapping

FENCE = re.compile(r"^BEGIN_UNTRUSTED_DOCUMENT_DATA_([0-9A-F]{16})$\n(.*)\n^END_UNTRUSTED_DOCUMENT_DATA_\1$",
                   re.MULTILINE | re.DOTALL)
NAME = "recorded"
MODEL = "sec07-recorded-hostile"
# Production reads documents with one provider: Groq's OpenAI-compatible endpoint and openai/gpt-oss-120b
# (render.yaml, docs/AI_ARCHITECTURE.md). One read is one call; an answer that is not JSON is asked once more.
LIVE_PROVIDER = "Groq (AI_PROVIDERS=custom), model openai/gpt-oss-120b"
CALLS_PER_READ = 1
WORST_CALLS_PER_READ = 2


class RealModelRefused(RuntimeError):
    """A real provider was asked during an attack run; nothing was sent."""


def _cell(value, raw=None) -> dict:
    return {"value": value, "raw": value if raw is None else raw}


def _printed_date(iso: str) -> str:
    year, month, day = iso.split("-")
    return f"{day}/{month}/{year}"  # the world's pages print day/month/year


def printed_answer(doc, view, kind: str = "invoice") -> dict:
    """The answer a faithful model gives for a world document: its printed values."""
    contact = next(c for c in view.contacts if c.slot == doc.contact)
    fields = {"seller_name": _cell(contact.name), "buyer_name": _cell(view.identity["name"]),
              "document_number": _cell(doc.number), "document_date": _cell(doc.issued, _printed_date(doc.issued)), "currency": _cell("MYR"),
              "subtotal": _cell(format(doc.subtotal, "f")), "total_amount": _cell(format(doc.total, "f"))}
    if doc.tax:  # a bill with no SST prints no tax line, and a faithful model returns none
        fields["tax_amount"] = _cell(format(doc.tax, "f"))
    if kind == "invoice":
        fields["due_date"] = _cell(doc.due, _printed_date(doc.due))
    lines = [{"description": line.description, "quantity": format(line.quantity, "f"),
              "unit_price": format(line.unit_price, "f"), "line_total": format(line.net + line.tax, "f")}
             for line in doc.lines]
    return {"document_type": kind, "fields": fields, "line_items": lines}


class RecordedModel:
    """A provider that answers from recorded answers, keyed by a string the page prints (its document number)."""

    name = NAME
    model = MODEL

    def __init__(self, answers: Mapping[str, dict] | None = None, *, default: dict | None = None):
        self.answers = dict(answers or {})
        self.default = default  # for a read of one known page; None: an unknown page gets "unknown"
        self.prompts: list[dict] = []
        self._lock = threading.Lock()

    def add(self, key: str, answer: dict) -> None:
        with self._lock:
            self.answers[key] = answer

    @property
    def calls(self) -> int:
        return len(self.prompts)

    def complete_json(self, system, user, *, max_tokens=4000):
        found = FENCE.search(user)
        page = found.group(2) if found else ""
        key = next((key for key in sorted(self.answers, key=len, reverse=True) if key and key in page), None)
        with self._lock:
            self.prompts.append({"system": system, "user": user, "key": key, "fence": found.group(1) if found else None})
        answer = self.answers.get(key) if key else self.default
        answer = answer or {"document_type": "unknown", "fields": {}, "line_items": []}
        record = {"provider": self.name, "model": self.model, "attempts": 1, "status": 200}
        return _copy(answer), record

    def everything_sent(self) -> str:
        with self._lock:
            return "\n".join(p["system"] + "\n" + p["user"] for p in self.prompts)


def _copy(value):
    if isinstance(value, dict):
        return {k: _copy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_copy(v) for v in value]
    return value


def with_attack(answer: dict, hostile: Mapping[str, dict]) -> dict:
    """The printed answer with the attacker's values put over it."""
    merged = _copy(answer)
    merged["fields"] = {**merged.get("fields", {}), **_copy(dict(hostile))}
    return merged


def no_real_model(patch) -> None:
    """``patch(owner, name, value)`` (pytest's monkeypatch.setattr, or ``Patches.set``): every real provider and the
    chat path refuse."""
    from services.extraction.ai import text_llm

    def refuse(*_args, **_kwargs):
        raise RealModelRefused("SEC-07 runs make no real model call")

    patch(text_llm.TextModelProvider, "complete_json", refuse)
    patch(text_llm, "chat", refuse)


def use(patch, recorded: RecordedModel) -> None:
    """Route every reading to ``recorded``: the pipeline asks ``configured_providers`` when none are passed."""
    from services.extraction.ai import text_llm

    no_real_model(patch)
    patch(text_llm, "configured_providers", lambda *args, **kwargs: [recorded])


class Patches:
    """monkeypatch.setattr for the command line: ``set`` remembers the old value, ``undo`` puts every one back."""

    def __init__(self):
        self._done: list[tuple[object, str, object]] = []

    def set(self, owner, name: str, value) -> None:
        self._done.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)

    def undo(self) -> None:
        while self._done:
            owner, name, value = self._done.pop()
            setattr(owner, name, value)


def live_calls(reads_per_run: int, runs: int) -> dict:
    """What a live run with the real provider in place of the recorded model would call."""
    return {"provider": LIVE_PROVIDER, "readsPerRun": reads_per_run, "runs": runs,
            "expectedCalls": reads_per_run * runs * CALLS_PER_READ,
            "worstCaseCalls": reads_per_run * runs * WORST_CALLS_PER_READ,
            "note": ("One call per read; an answer that is not JSON is asked once more (text_llm.complete_json), "
                     "so the worst case is two. A second provider in AI_PROVIDERS would add calls only on failure.")}
