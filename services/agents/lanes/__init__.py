"""Lanes, found by folder (plan 5.5; AG-05, docs/specs/AG-05.md).

A lane is one named way for an action to run without a person approving first (4.4 point 20). Each lives in a small
module in this folder that defines ``LANES``, a sequence of ``Lane``: the action, the tier, the facts it needs beyond
``lane_on`` and ``under_limit`` (which every lane checks), the limit it uses and its start sample. A new lane is a new
file; it is still off for every company until a local admin confirms it (``policy_store.set_lane``).

A lane is refused when it is registered if its action is on the "never" list, if its tier is above what the
effect-class table allows for its action (``policy.ceiling``), or if its name is reserved. AG-05 ships no lane.

A tier 2 lane may name the steps it ``covers`` (AG-16): the status changes that come before its action, each with the
agent that carries it out. One switch then gives one permission. A covered step is a ``status`` action the ceilings
allow at tier 1, so a lane never gives a second posting; it runs only beside the lane's own action
(``runner.execute_as_agent``).
"""
from __future__ import annotations

import importlib
import pkgutil
import re
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from services.agents.config import AGENTS

LANE_NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")  # fits the agent_lane_state.lane CHECK
ACTION_NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
FACT_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
LANE_TIERS = ("tier1", "tier2")
LIMITS = (None, "amount", "small_items")
START_SAMPLES = ("new_lane", "small_receipt")
RESERVED_PREFIXES = ("agent.",)  # agent_lane_state rows for one agent's pause


class LaneError(ValueError):
    """A lane that cannot be registered: a programming error, caught at start-up and in tests."""


@dataclass(frozen=True)
class Lane:
    name: str
    action: str
    tier: str
    facts: tuple[str, ...] = field(default_factory=tuple)
    limit: str | None = None
    start_sample: str = "new_lane"
    description: str = ""
    covers: tuple[tuple[str, str], ...] = ()  # (action, the agent that carries it out)

    def __post_init__(self):
        object.__setattr__(self, "facts", tuple(self.facts))
        object.__setattr__(self, "covers", tuple(self.covers))
        if not LANE_NAME.fullmatch(self.name) or self.name.startswith(RESERVED_PREFIXES):
            raise LaneError(f"{self.name!r}: a lane name is dotted lower case and not reserved.")
        if not ACTION_NAME.fullmatch(self.action):
            raise LaneError(f"{self.name}: {self.action!r} is not an action name.")
        if self.tier not in LANE_TIERS:
            raise LaneError(f"{self.name}: a lane is tier1 or tier2, not {self.tier!r}.")
        if self.limit not in LIMITS:
            raise LaneError(f"{self.name}: the limit is one of {LIMITS}.")
        if self.start_sample not in START_SAMPLES:
            raise LaneError(f"{self.name}: the start sample is one of {START_SAMPLES}.")
        from services.agents.policy import COMPUTED_FACTS, CONTACT_FACT, INPUTS
        for fact in self.facts:
            if not FACT_NAME.fullmatch(fact) or fact in (*COMPUTED_FACTS, CONTACT_FACT, *INPUTS):
                raise LaneError(f"{self.name}: {fact!r} is not a fact a lane lists.")
        if len(set(self.facts)) != len(self.facts):
            raise LaneError(f"{self.name}: a fact is listed twice.")
        for step in self.covers:
            if not isinstance(step, tuple) or len(step) != 2 or step[0] == self.action or step[1] not in AGENTS:
                raise LaneError(f"{self.name}: {step!r} is not another action and the agent that carries it out.")
        if len({action for action, _agent in self.covers}) != len(self.covers):
            raise LaneError(f"{self.name}: a covered step is listed twice.")
        if self.covers and self.tier != "tier2":
            raise LaneError(f"{self.name}: only a tier2 lane covers other steps.")


def check(lane: Lane, effect_class: str) -> None:
    """Refuse a lane the hard ceilings do not allow: a "never" action, or a tier above the effect-class table's."""
    from services.agents.policy import RANK, ceiling
    top, why = ceiling(lane.action, effect_class)
    if top in ("never", "tier3") or RANK[lane.tier] > RANK[top]:
        raise LaneError(f"{lane.name}: {lane.action} cannot run at {lane.tier} ({why or 'effect_class'}).")


def check_covers(lane: Lane, effect_classes: Mapping[str, str]) -> None:
    """Refuse a covered step that is not a registered status action the ceilings allow at tier 1."""
    from services.agents.policy import ceiling
    for action, _agent in lane.covers:
        effect_class = effect_classes.get(action)
        if effect_class != "status" or ceiling(action, effect_class)[0] != "tier1":
            raise LaneError(f"{lane.name}: {action} is not a status change an agent may make at tier1.")


def build(lanes: Iterable[Lane], effect_classes: Mapping[str, str]) -> Mapping[str, Lane]:
    """The lanes by name. ``effect_classes`` maps each action name to its class (from the action registry); a lane
    for an action that is not registered is checked as if it changed the ledger, the strictest class with lanes."""
    found: dict[str, Lane] = {}
    for lane in lanes:
        if not isinstance(lane, Lane):
            raise LaneError(f"{lane!r} is not a Lane.")
        if lane.name in found:
            raise LaneError(f"{lane.name}: registered twice.")
        check(lane, effect_classes.get(lane.action, "ledger"))
        check_covers(lane, effect_classes)
        found[lane.name] = lane
    return MappingProxyType(found)


def discover(package: str = __name__) -> Mapping[str, Lane]:
    """Every lane in the modules of this folder. A module that fails to import fails discovery."""
    from services.agents.registry import default_registry
    module = importlib.import_module(package)
    names = sorted(info.name for info in pkgutil.iter_modules(module.__path__) if not info.name.startswith("_"))
    lanes = [lane for name in names
             for lane in (getattr(importlib.import_module(f"{package}.{name}"), "LANES", ()) or ())]
    classes = {name: action.effect_class for name, action in default_registry().actions.items()}
    return build(lanes, classes)


_registry: Mapping[str, Lane] | None = None
_lock = threading.Lock()


def registry() -> Mapping[str, Lane]:
    """The lanes of this folder, discovered once per process."""
    global _registry
    with _lock:
        if _registry is None:
            _registry = discover()
        return _registry


def for_action(action_name: str) -> tuple[Lane, ...]:
    return tuple(sorted((lane for lane in registry().values() if lane.action == action_name),
                        key=lambda lane: lane.name))
