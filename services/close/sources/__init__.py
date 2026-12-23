"""Where the close board's "still missing" items come from (AG-34, docs/specs/AG-34.md).

A source is one file in this folder that defines ``SOURCE``, a ``Source``. ``load`` finds the files by folder, so
REC-01 (supplier statements) and EINV-03 (e-invoices) each add one file and edit nothing else. The bank is the first
source and is defined here, over ``missing.bank_items``.

``items(db, tenant_id, period, today)`` only reads, filters by the company, and returns items in the form
``services/close/missing.py`` uses (``id``, ``kind``, ``severity``, ``date``, ``amount``, ``payee``, ``need``,
``reason``, ``evidence``, ``fix``). A source that fails is reported as not read: it never looks like an empty one.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from services.close import missing
from services.close.common import Period

log = logging.getLogger(__name__)
KEY = re.compile(r"^[a-z][a-z0-9_]{0,59}$")


class SourceError(ValueError):
    """A source file that breaks the contract: a programming error, caught in tests."""


@dataclass(frozen=True)
class Source:
    key: str
    title: str
    step: str  # the board step its items belong to
    items: Callable[[Any, Any, Period, date], list[dict]]

    def __post_init__(self):
        if not KEY.fullmatch(self.key) or not KEY.fullmatch(self.step) or not self.title.strip():
            raise SourceError(f"{self.key!r}: a source has a lower-case key and step, and a title.")
        if not callable(self.items):
            raise SourceError(f"{self.key}: items is not callable.")


BANK = Source("bank", "Money out with no document", "bank_matched",
              lambda db, tenant_id, period, today: missing.bank_items(db, tenant_id, period))


def discover(package: str = __name__) -> tuple[Source, ...]:
    """The bank, then every file's source in file name order."""
    found = [BANK]
    for info in sorted(pkgutil.iter_modules(importlib.import_module(package).__path__), key=lambda item: item.name):
        if info.name.startswith("_"):
            continue
        source = getattr(importlib.import_module(f"{package}.{info.name}"), "SOURCE", None)
        if not isinstance(source, Source):
            raise SourceError(f"{package}.{info.name}: SOURCE is missing.")
        if source.key in {item.key for item in found}:
            raise SourceError(f"{package}.{info.name}: the source {source.key} is already used.")
        found.append(source)
    return tuple(found)


def load(db, tenant_id, period: Period, today: date, sources: Sequence[Source] | None = None) -> list[dict]:
    """Each source with its items. ``items`` is None, and ``read`` False, for one that could not be read."""
    result = []
    for source in discover() if sources is None else sources:
        items: list[dict] | None
        try:
            with db.transaction():  # a failed query must not end the caller's transaction
                items = list(source.items(db, tenant_id, period, today))
        except Exception:
            log.warning("CLOSE_SOURCE_FAILED source=%s tenant=%s", source.key, tenant_id, exc_info=True)
            items = None
        result.append({"key": source.key, "title": source.title, "step": source.step, "read": items is not None,
                       "count": None if items is None else len(items), "items": items})
    return result
