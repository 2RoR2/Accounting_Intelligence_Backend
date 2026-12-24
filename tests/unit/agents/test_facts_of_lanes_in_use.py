"""FIXES-17A2 item 7: a fact is worked out only when a live or shadow lane of the action needs it, and the reasons a
lane in use gives are the same as when every fact was worked out."""
from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from services.agents import policy, policy_store
from services.agents.lanes import Lane, build

ACTION = SimpleNamespace(name="document.submit_for_review", effect_class="status")
FACTS = {"a.first": ("shared", "only_first"), "b.second": ("shared", "only_second", "also_second")}
LANES = build([Lane(name, ACTION.name, "tier1", facts=facts) for name, facts in FACTS.items()],
              {ACTION.name: ACTION.effect_class})
DB = SimpleNamespace(transaction=nullcontext)
INPUTS = {"amount": "10.00", "agent_key": "bills"}


def snap(**modes):
    settings = dict(policy_store.DEFAULT_SETTINGS)
    lanes = {name: {"mode": modes[name[0]], "owner": "admin-1", "ownerActive": True,
                    "confirmed": policy.lane_figures(LANES[name], settings)} for name in LANES}
    return {"id": "policy-row", "version": 1, "settings": settings, "lanes": lanes, "definitions": LANES,
            "platform": {"amountCeiling": "5000.00", "smallItemsCeiling": "300.00", "sampleFloorOneIn": 10},
            "stops": {"company": False, "lanes": frozenset(), "agents": frozenset()},
            "batch": {"missing": False, "overdue": False}, "approvalLimit": None, "usage": {}}


def decide(state, passing):
    read = []

    def fact(name):
        return lambda ctx: read.append(name) or name in passing
    names = {name for facts in FACTS.values() for name in facts}
    registry = SimpleNamespace(facts={name: fact(name) for name in names})
    found = policy_store.gather_facts(DB, "company", ACTION, INPUTS, state, registry=registry)
    return sorted(read), policy.decide(ACTION, found, state)


def test_no_fact_is_worked_out_when_every_lane_is_off():
    read, decision = decide(snap(a="off", b="off"), {"shared"})
    assert read == [] and (decision.tier, decision.lane) == ("tier3", None)
    assert decision.reasons == ("lane:a.first", "failed:lane_on:off", "passed:under_limit")


@pytest.mark.parametrize("mode", ["live", "shadow"])
@pytest.mark.parametrize("passing", [set(), {"shared"}, {"only_second"}, {"shared", "only_second", "also_second"}])
def test_a_lane_in_use_gives_the_reasons_it_gave(mode, passing):
    state = snap(a="off", b=mode)
    read, decision = decide(state, passing)
    assert read == sorted(FACTS["b.second"])
    # The same decision with the lane that is off left out altogether, and every fact of the other worked out.
    alone = {**state, "definitions": {"b.second": LANES["b.second"]}}
    assert decision == policy.decide(ACTION, {**INPUTS, **{name: name in passing for name in read}}, alone)
    if mode == "live" and len(passing) == 3:
        assert (decision.tier, decision.lane) == ("tier1", "b.second")
    else:
        assert decision.tier == "tier3" and decision.reasons[0] == "lane:b.second"


def test_a_paused_lane_is_not_off():
    state = snap(a="off", b="live")
    state["stops"]["lanes"] = frozenset({"b.second"})
    read, decision = decide(state, set(FACTS["b.second"]))
    assert read == sorted(FACTS["b.second"]) and "failed:lane_on:paused" in decision.reasons


def test_a_lane_that_is_off_never_passes_even_with_every_fact():
    everything = {**INPUTS, **{name: True for facts in FACTS.values() for name in facts}}
    assert policy.decide(ACTION, everything, snap(a="off", b="off")).tier == "tier3"
