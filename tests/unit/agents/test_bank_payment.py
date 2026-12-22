"""AG-26: the ``bank.payment`` lane, without a database (docs/specs/AG-26.md, commit 5)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.agents import lanes as lane_registry
from services.agents import policy, policy_store, runner
from services.agents.facts import bank_payments as facts
from services.agents.jobs import outcomes
from services.agents.lanes import bank_payment
from services.agents.playbooks import bank_payments as playbook
from services.agents.registry import discover

PAYMENT = SimpleNamespace(name="bank.post_matched_payment", effect_class="ledger")
FACTS = ("payment_one_full_bill", "payment_match_trusted", "payment_line_not_flagged", "period_open")


def _decide(mode="live", amount="500.00", **changes):
    lane = lane_registry.registry()[bank_payment.NAME]
    settings = dict(policy_store.DEFAULT_SETTINGS)
    state = {"mode": mode, "owner": "admin-1", "ownerActive": True, "confirmed": policy.lane_figures(lane, settings)}
    snap = {"id": "policy-row", "version": 2,
            "platform": {"amountCeiling": "5000.00", "smallItemsCeiling": "300.00", "sampleFloorOneIn": 10},
            "settings": settings, "lanes": {lane.name: state}, "definitions": lane_registry.registry(),
            "stops": {"company": False, "lanes": frozenset(), "agents": frozenset()},
            "batch": {"missing": False, "overdue": False}, "approvalLimit": None, "usage": {}}
    values = {"amount": amount, "agent_key": "bank", **dict.fromkeys(FACTS, True), **changes}
    return policy.decide(PAYMENT, values, snap)


def test_the_lane_is_registered_as_the_plan_names_it():
    lane = lane_registry.registry()["bank.payment"]
    assert (lane.action, lane.tier, lane.facts, lane.limit, lane.start_sample) == (
        "bank.post_matched_payment", "tier2", FACTS, "amount", "new_lane")
    assert lane_registry.for_action(PAYMENT.name) == (lane,)
    assert set(FACTS) <= set(discover().facts)
    assert PAYMENT.name in runner.POSTINGS


def test_live_it_gives_tier_2_only_when_every_fact_passes():
    decision = _decide()
    assert (decision.tier, decision.lane, decision.lane_owner_id) == ("tier2", "bank.payment", "admin-1")
    for fact in FACTS:
        assert _decide(**{fact: False}).tier == "tier3"
    assert _decide(mode="off").tier == _decide(mode="shadow").tier == _decide(amount="1000.01").tier == "tier3"
    assert _decide(mode="shadow").reasons[-1] == "shadow:bank.payment"


@pytest.mark.parametrize("decided, agreed, errors, passes", [
    (49, 49, 0, False), (50, 50, 0, True),       # at least 50 decided
    (100, 95, 0, True), (100, 94, 0, False),     # at least 95%
    (100, 99, 1, False),                         # no would-be-automatic error, whatever the rate
    (0, 0, 0, False),
])
def test_a_source_lane_needs_the_shadow_threshold(decided, agreed, errors, passes):
    """The counters one by one: ``errors`` are the disagreements the lane would have acted on."""
    details = [{"agreed": True, "wouldBeAutomatic": True}] * agreed
    details += [{"agreed": False, "wouldBeAutomatic": n < errors} for n in range(decided - agreed)]
    assert facts.source_proven("bank.match.unique", details) is passes


def test_a_source_has_its_own_pause_key():
    key = facts.source_key("bank.match.reference")
    assert key == "bank.payment.source.bank.match.reference"
    assert policy_store.stop_key("lane", key) == key  # the resume route takes it
    assert key not in lane_registry.registry()


def test_the_playbook_is_an_event_job_of_the_bank_agent():
    from services.agents import dispatcher
    handler = dispatcher.discover()["bank.payment"]
    assert (handler.agent, handler.every, handler.module) == ("bank", None, playbook.__name__)


def test_with_agents_off_nothing_is_queued_or_run(monkeypatch):
    monkeypatch.delenv("AGENTS", raising=False)

    def no_database(*_args, **_kwargs):
        raise AssertionError("the database was opened with AGENTS off")
    monkeypatch.setattr(playbook, "_connect", no_database)
    assert playbook.queue(SimpleNamespace(execute=no_database), "tenant", "line", "cause") is False
    assert playbook.run({"tenant_id": "tenant", "subject_id": "line"}) == {"result": "agents_off"}


def test_the_source_lock_has_its_place_in_the_lock_order():
    order = policy_store.LOCK_ORDER
    assert order.index(policy_store.POLICY_LOCK) < order.index(policy_store.SOURCE_LOCK) < order.index("agent_batch:")


def test_the_payment_rule_is_the_lanes_outcome_rule():
    assert outcomes.LANE_RULES["bank.payment"] == outcomes.PAYMENT_RULE == "bank.payment_as_proposed"
    assert outcomes.RULES_BY_ACTION[PAYMENT.name] == outcomes.PAYMENT_RULE
