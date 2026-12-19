"""The policy engine's placeholder (plan 5.5). AG-05 replaces the body of ``decide``.

``decide(action, facts, policy) -> Decision`` is a pure function: the action as registered, the value of each fact,
and the company's active policy row. Until AG-05 it answers tier 3 for everything, so a person approves every
action and no agent runs one on its own. The runner's hard rules (``services/agents/runner.py``) apply on top of
whatever this answers.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

PLACEHOLDER_REASON = "policy_engine_not_built"


@dataclass(frozen=True)
class Decision:
    tier: str
    lane: str | None = None
    reasons: tuple[str, ...] = field(default_factory=tuple)
    lane_owner_id: object = None
    policy: Mapping | None = None  # the autonomy_policies row decided under: its id and version

    def __post_init__(self):
        object.__setattr__(self, "reasons", tuple(self.reasons))


def decide(action, facts: Mapping, policy: Mapping | None) -> Decision:
    """Tier 3 for every action until AG-05 (plan 9.2): "a placeholder policy.py that always answers tier 3"."""
    return Decision(tier="tier3", lane=None, reasons=(PLACEHOLDER_REASON,), policy=None)
