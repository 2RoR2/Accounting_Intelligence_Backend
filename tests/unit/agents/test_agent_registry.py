"""AG-04: the registry's rules for an action and a fact, folder discovery, and the placeholder policy (no database)."""
from __future__ import annotations

import types

import pytest
from pydantic import BaseModel, ConfigDict

from services.agents import policy, registry
from services.agents.registry import Action, Registry, RegistryError, discover
from services.agents.runner import status_of


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str


def _run(db, actor, args):
    return None


def _action(**overrides):
    values = {"name": "document.submit", "effect_class": "status", "run": _run, "args": Strict,
              "roles": frozenset({"accountant", "local_admin"}), "description": "Submit for review"}
    values.update(overrides)
    return Action(**values)


def _model(**fields):
    return type("Args", (BaseModel,), {"model_config": ConfigDict(extra="forbid"),
                                       "__annotations__": dict.fromkeys(fields, str)})


def test_a_well_formed_action_registers_once():
    reg = Registry()
    action = reg.add_action(_action())
    assert reg.action("document.submit") is action and action.roles == {"accountant", "local_admin"}
    with pytest.raises(RegistryError, match="twice"):
        reg.add_action(_action())


@pytest.mark.parametrize(("overrides", "message"), [
    ({"name": "Submit"}, "area.verb"),
    ({"name": "document"}, "area.verb"),
    ({"effect_class": "payment"}, "effect class"),
    ({"roles": frozenset()}, "roles"),
    ({"roles": frozenset({"super_admin"})}, "roles"),
    ({"roles": frozenset({"agent"})}, "roles"),
    ({"args": dict}, "pydantic"),
    ({"args": type("Loose", (BaseModel,), {"__annotations__": {"x": str}})}, "extra='forbid'"),
    ({"args": _model(tenant_id=1)}, "company"),
    ({"args": _model(companyId=1)}, "company"),
    ({"args": _model(customer_email=1)}, "masked"),
    ({"args": _model(bank_account_number=1)}, "masked"),
    ({"subject_type": "document"}, "together"),
    ({"description": " "}, "description"),
    ({"run_checks_plan": True}, "no plan"),
])
def test_an_action_that_breaks_a_rule_is_refused_when_registered(overrides, message):
    with pytest.raises(RegistryError, match=message):
        _action(**overrides)


def test_facts_are_named_and_registered_once():
    reg = Registry()
    reg.add_fact("lane_on", lambda *a: True)
    for name in ("Lane-On", "lane on"):
        with pytest.raises(RegistryError):
            reg.add_fact(name, lambda *a: True)
    with pytest.raises(RegistryError, match="twice"):
        reg.add_fact("lane_on", lambda *a: True)


def test_a_module_contributes_its_actions_and_facts():
    module = types.ModuleType("synthetic_actions")
    module.ACTIONS = (_action(),)
    module.FACTS = {"supplier_known": lambda *a: True}
    reg = Registry()
    reg.add_module(module)
    reg.add_module(types.ModuleType("nothing_here"))
    assert set(reg.actions) == {"document.submit"} and set(reg.facts) == {"supplier_known"}


def test_the_shipped_folders_discover_cleanly():
    found = discover()
    assert isinstance(found.actions, dict) and isinstance(found.facts, dict)
    described = registry.describe(found)
    assert set(described) == set(found.actions)


def test_the_placeholder_policy_runs_nothing():
    for effect in ("read", "draft", "status", "ledger", "external", "config"):
        decision = policy.decide(_action(effect_class=effect), {"lane_on": True}, {"id": "x", "version": 1})
        tier, reason = (("never", policy.CEILING_NEVER_RUN) if effect == "config"  # FIXES-18F1: with no policy too
                        else ("tier3", policy.PLACEHOLDER_REASON))
        assert (decision.tier, decision.lane, decision.reasons, decision.policy) == (tier, None, (reason,), None)


def test_status_comes_from_the_events():
    def events(*types_):
        return [{"event_type": t} for t in types_]
    assert status_of(events()) == "pending"
    assert status_of(events("approved")) == "approved"
    assert status_of(events("rejected")) == "rejected"
    assert status_of(events("approved", "failed")) == "failed"
    assert status_of(events("approved", "executed", "sampled")) == "executed"
