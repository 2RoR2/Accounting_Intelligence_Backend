"""AG-16: the lane that posts a known supplier's bill, and the steps it covers (docs/specs/AG-16.md). No database."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from services.agents import lanes as lane_registry
from services.agents import policy, policy_store
from services.agents.lanes import Lane, LaneError, build
from services.agents.registry import default_registry

NAME = "bill.known_supplier"
POST, SUBMIT, APPROVE = "document.post_bill", "document.submit_for_review", "document.approve_under_policy"
COVERS = ((SUBMIT, "bills"), (APPROVE, "controls"))
OWNER = "11111111-1111-4111-8111-111111111111"
POLICY = {"id": "policy-row", "version": 7}
CLASSES = {POST: "ledger", SUBMIT: "status", APPROVE: "status", "document.approve_and_post": "ledger",
           "bank.record_charge": "ledger", "bank.confirm_match": "status", "document.look": "read"}


def lane(**changes):
    return Lane(**{"name": "bill.test", "action": POST, "tier": "tier2", "covers": COVERS, **changes})


def passed(**changes):
    return policy.Decision(**{"tier": "tier2", "lane": "bill.test", "reasons": ("passed:lane_on",),
                              "lane_owner_id": OWNER, "policy": POLICY, **changes})


def action(name):
    return SimpleNamespace(name=name, effect_class=CLASSES[name])


# ------------------------------------------------------------------------------------------------ covers

def test_a_lane_covers_nothing_unless_it_says_so():
    assert Lane("bill.test", POST, "tier2").covers == ()


def test_a_lane_may_cover_the_status_steps_before_its_posting():
    assert build([lane()], CLASSES)["bill.test"].covers == COVERS


@pytest.mark.parametrize("covers", [
    (("bank.record_charge", "bank"),),  # a second ledger action: a lane gives one posting
    (("document.approve_and_post", "bills"),),  # the never list
    (("document.look", "bills"),),  # a read needs no cover, and is not a status change
    (("document.not_registered", "bills"),),
], ids=["ledger", "never_list", "read", "unregistered"])
def test_a_covered_step_is_a_status_action_the_ceilings_allow_at_tier_1(covers):
    with pytest.raises(LaneError):
        build([lane(covers=covers)], CLASSES)


@pytest.mark.parametrize("changes", [
    {"covers": ((POST, "bills"),)},  # its own action
    {"covers": ((APPROVE, "auditor"),)},  # no such agent
    {"covers": ((APPROVE, "controls"), (APPROVE, "bills"))},  # one step, two identities
    {"covers": ((APPROVE,),)},
    {"covers": (APPROVE,)},
    {"action": SUBMIT, "tier": "tier1", "covers": ((APPROVE, "controls"),)},  # only a tier 2 posting covers steps
], ids=["own_action", "unknown_agent", "twice", "no_agent", "not_a_pair", "tier1_lane"])
def test_a_malformed_cover_is_refused(changes):
    with pytest.raises(LaneError):
        lane(**changes)


# ------------------------------------------------------------------------------------------------ cover()

@pytest.mark.parametrize("name", [SUBMIT, APPROVE])
def test_a_passed_posting_decides_the_steps_it_covers(name):
    found = policy.cover(passed(), lane(), action(name))
    assert found == policy.Decision(tier="tier1", lane="bill.test", reasons=(f"covered_by:{POST}",),
                                    lane_owner_id=OWNER, policy=POLICY)


@pytest.mark.parametrize("decision, step", [
    (passed(tier="tier3", lane=None), SUBMIT), (passed(tier="tier1"), SUBMIT), (passed(tier="never"), SUBMIT),
    (passed(lane="bill.other"), SUBMIT), (passed(policy=None), SUBMIT), (passed(lane_owner_id=None), SUBMIT),
    (passed(), "bank.confirm_match"), (passed(), POST),
], ids=["tier3", "tier1", "never", "another_lane", "no_policy", "no_owner", "not_covered", "the_posting"])
def test_anything_else_covers_nothing(decision, step):
    with pytest.raises(ValueError):
        policy.cover(decision, lane(), action(step))


# ------------------------------------------------------------------------------------------------ the shipped lane

def test_the_lane_posts_and_covers_the_submission_and_the_approval():
    found = lane_registry.discover()[NAME]
    assert (found.action, found.tier, found.limit, found.start_sample) == (POST, "tier2", "amount", "new_lane")
    assert found.facts == ("supplier_known", "fields_verified", "no_flags", "period_open", "not_sampled",
                           "model_unchanged", "supplier_level", "payee_account_same")
    assert found.covers == COVERS
    assert set(found.facts) <= set(default_registry().facts)  # each one is computed by a registered fact


@pytest.mark.parametrize("state", [{}, {NAME: {"mode": "off"}}, {NAME: {"mode": "shadow"}}],
                         ids=["no_settings", "off", "shadow"])
def test_until_a_local_admin_switches_it_on_a_person_decides_every_step(state):
    shipped = lane_registry.discover()
    snapshot = {"id": "policy-row", "version": 7, "settings": dict(policy_store.DEFAULT_SETTINGS), "lanes": state,
                "platform": {"amountCeiling": Decimal("5000.00"), "smallItemsCeiling": Decimal("300.00"),
                             "sampleFloorOneIn": 10},
                "definitions": shipped, "stops": {"company": False, "lanes": frozenset(), "agents": frozenset()},
                "batch": {"missing": False, "overdue": False}, "approvalLimit": None, "usage": {}}
    facts = {**dict.fromkeys(shipped[NAME].facts, True), "amount": "250.00", "agent_key": "bills"}
    for name in (SUBMIT, APPROVE, POST):
        assert policy.decide(action(name), facts, snapshot).tier == "tier3"
