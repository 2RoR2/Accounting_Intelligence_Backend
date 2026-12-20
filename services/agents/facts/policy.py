"""The policy facts (plan 5.5; AG-05, docs/specs/AG-05.md): ``lane_on``, ``under_limit`` and ``period_open``.

A fact is ``fact(ctx) -> bool`` with ``ctx`` a ``FactContext``: the database, the company, the policy snapshot, the lane
being tried and the inputs of the action (``amount``, ``date``, ``currency``, ...). Facts in other modules of this
folder follow the same form. A fact that is missing, raises an error or answers anything but ``True`` counts as not
passed.

``lane_on`` and ``under_limit`` are worked out by the engine itself (``policy.lane_status`` and
``policy.limit_status``), so a caller cannot pass them in; they are registered here so a screen or a test can ask for
them by name like any other fact.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from services.agents import policy

LEDGER_CURRENCY = "MYR"


@dataclass(frozen=True)
class FactContext:
    db: Any
    tenant_id: Any
    snapshot: Mapping
    lane: Any = None
    inputs: Mapping = field(default_factory=dict)


def lane_on(ctx: FactContext) -> bool:
    """A local admin switched the lane on and confirmed its figures; its owner is still an active local admin; the
    lane is not paused; the policy version is the one in force."""
    return ctx.lane is not None and policy.lane_status(ctx.lane, ctx.snapshot)[0]


def under_limit(ctx: FactContext) -> bool:
    """The amount is within the lane's limit, the limit within the platform ceiling, and the daily caps not reached."""
    amount = policy.money(ctx.inputs.get("amount"))
    return ctx.lane is not None and policy.limit_status(ctx.lane, ctx.snapshot, amount)[0]


def _date(value) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def period_open(ctx: FactContext) -> bool:
    """The document's date falls in an accounting period of the company that is open, and the currency is MYR."""
    on = _date(ctx.inputs.get("date"))
    if on is None or str(ctx.inputs.get("currency") or "").upper() != LEDGER_CURRENCY:
        return False
    row = ctx.db.execute("""SELECT status FROM accounting_periods WHERE tenant_id=%s AND starts_on<=%s AND ends_on>=%s
                            ORDER BY starts_on DESC LIMIT 1""", (ctx.tenant_id, on, on)).fetchone()
    return bool(row) and row["status"] == "open"


FACTS = {"lane_on": lane_on, "under_limit": under_limit, "period_open": period_open}
