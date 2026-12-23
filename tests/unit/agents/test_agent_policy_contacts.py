"""AG-05 settings gap: excluded contacts in the pure policy engine (docs/specs/AG-05-settings-gap.md).

Every shipped lane is tried, so a lane added later is covered with no change here. No database is needed.
"""
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from services.agents import lanes as lane_registry
from services.agents import policy, policy_store
from services.agents.lanes import Lane, LaneError
from services.agents.policy_store import PolicyRefusal, PolicyUnavailable
from services.agents.registry import default_registry

SHIPPED = lane_registry.discover()
OWNER, VENDOR = str(uuid4()), str(uuid4())
FACT = policy.CONTACT_FACT


def snap(lane, **settings):
    settings = {**policy_store.DEFAULT_SETTINGS, **settings}
    state = {"mode": "live", "owner": OWNER, "ownerActive": True, "confirmed": policy.lane_figures(lane, settings)}
    return {"id": "policy-row", "version": 3, "settings": settings, "lanes": {lane.name: state},
            "platform": {"amountCeiling": Decimal("5000.00"), "smallItemsCeiling": Decimal("300.00"),
                         "sampleFloorOneIn": 10},
            "definitions": {lane.name: lane}, "usage": {}, "approvalLimit": None,
            "stops": {"company": False, "lanes": frozenset(), "agents": frozenset()},
            "batch": {"missing": False, "overdue": False}}


def decide(lane, snapshot, **facts):
    given = {**dict.fromkeys(lane.facts, True), "amount": "50.00", "agent_key": "bills", **facts}
    return policy.decide(default_registry().action(lane.action), given, snapshot)


@pytest.mark.parametrize("name", sorted(SHIPPED))
@pytest.mark.parametrize("key", policy.CONTACT_SETTINGS)
def test_every_lane_checks_the_excluded_contacts(name, key):
    lane = SHIPPED[name]
    excluded = snap(lane, **{key: (VENDOR,)})
    assert decide(lane, excluded, **{FACT: True}).tier == lane.tier
    for facts, reason in (({FACT: False}, f"failed:{FACT}"), ({}, f"failed:{FACT}:missing")):
        decision = decide(lane, excluded, **facts)
        assert decision.tier == "tier3" and reason in decision.reasons


@pytest.mark.parametrize("name", sorted(SHIPPED))
def test_with_no_excluded_contact_a_decision_is_as_before(name):
    lane = SHIPPED[name]
    decision = decide(lane, snap(lane), **{FACT: False})
    assert decision.tier == lane.tier
    assert decision.reasons == tuple(f"passed:{fact}" for fact in ("lane_on", "under_limit", *lane.facts))


def test_an_old_snapshot_without_the_keys_excludes_nobody():
    lane = SHIPPED["bill.prepare"]
    old = snap(lane)
    for key in policy.CONTACT_SETTINGS:
        del old["settings"][key]
    assert decide(lane, old).tier == lane.tier


@pytest.mark.parametrize("bad", ["x", 5, {"a": 1}, [1], None])
def test_a_list_that_cannot_be_read_stops_everything(bad):
    lane = SHIPPED["bill.prepare"]
    assert decide(lane, snap(lane, excludedSupplierIds=bad)).reasons == (policy.POLICY_UNAVAILABLE,)


def test_a_lane_neither_lists_the_fact_nor_leaves_it_out():
    with pytest.raises(LaneError):
        Lane("memo.test", "memo.write", "tier1", facts=(FACT,))


def test_the_new_settings_do_not_change_what_a_lane_was_confirmed_at():
    changed = {**policy_store.DEFAULT_SETTINGS, "excludedSupplierIds": (VENDOR,), "excludedCustomerIds": (VENDOR,),
               "receiptPaidFromAccountId": str(uuid4())}
    for lane in SHIPPED.values():
        assert policy.lane_figures(lane, changed) == policy.lane_figures(lane, policy_store.DEFAULT_SETTINGS)


# ------------------------------------------------------------------------------------------------ stored values

def test_an_old_version_without_the_keys_reads_as_the_defaults():
    settings = policy_store.settings_from({"amountLimit": "800.00"})
    assert (settings["excludedSupplierIds"], settings["excludedCustomerIds"]) == ((), ())
    assert settings["receiptPaidFromAccountId"] is None
    out = policy_store.settings_json(settings)
    assert (out["excludedSupplierIds"], out["excludedCustomerIds"], out["receiptPaidFromAccountId"]) == ([], [], None)


def test_stored_values_come_back_as_they_were_saved():
    account = str(uuid4())
    raw = {"excludedSupplierIds": [VENDOR], "excludedCustomerIds": [], "receiptPaidFromAccountId": account}
    out = policy_store.settings_json(policy_store.settings_from(raw))
    assert {key: out[key] for key in raw} == raw


@pytest.mark.parametrize("raw", [{"excludedSupplierIds": None}, {"excludedCustomerIds": "abc"},
                                 {"excludedSupplierIds": ["not-an-id"]}, {"excludedSupplierIds": [7]},
                                 {"receiptPaidFromAccountId": "not-an-id"}, {"receiptPaidFromAccountId": 7}])
def test_a_stored_value_that_does_not_parse_makes_the_policy_unavailable(raw):
    with pytest.raises(PolicyUnavailable):
        policy_store.settings_from(raw)


# ------------------------------------------------------------------------------------------------ what a person sends

@pytest.mark.parametrize("value", ["abc", None, ["not-an-id"], [7], [VENDOR, VENDOR.upper()],
                                   [str(uuid4()) for _ in range(policy_store.MAX_EXCLUDED_CONTACTS + 1)]])
@pytest.mark.parametrize("key", policy.CONTACT_SETTINGS)
def test_a_list_that_is_not_ids_repeats_one_or_is_too_long_is_refused(key, value):
    with pytest.raises(PolicyRefusal) as caught:
        policy_store._settings_changes({key: value})
    assert (caught.value.status, caught.value.code, caught.value.why) == (422, "AGENT_POLICY_INVALID", f"invalid:{key}")


def test_the_longest_list_and_no_account_are_accepted():
    ids = [str(uuid4()) for _ in range(policy_store.MAX_EXCLUDED_CONTACTS)]
    clean = policy_store._settings_changes({"excludedSupplierIds": ids, "receiptPaidFromAccountId": None})
    assert clean == {"excludedSupplierIds": tuple(sorted(ids)), "receiptPaidFromAccountId": None}


@pytest.mark.parametrize("value", ["", "not-an-id", 7, True, []])
def test_an_account_that_is_not_an_id_is_refused(value):
    with pytest.raises(PolicyRefusal) as caught:
        policy_store._settings_changes({"receiptPaidFromAccountId": value})
    assert caught.value.code == "AGENT_POLICY_INVALID"
