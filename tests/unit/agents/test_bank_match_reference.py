"""AG-15: the ``bank.match.reference`` lane and the Bank playbook's acting rule, without a database.

docs/specs/AG-15.md.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.agents import lanes as lane_registry
from services.agents import policy, policy_store
from services.agents.lanes import Lane, bank_match_reference
from services.agents.playbooks import bank as playbook
from services.agents.policy import Decision
from services.agents.registry import discover

MATCH = SimpleNamespace(name="bank.confirm_match", effect_class="status")
REF = {"id": "policy-row", "version": 2}


def _snapshot(mode="off", **extra):
    settings = dict(policy_store.DEFAULT_SETTINGS)
    lane = lane_registry.registry()[bank_match_reference.NAME]
    state = {"mode": mode}
    if mode == "live":
        state.update(owner="admin-1", ownerActive=True, confirmed=policy.lane_figures(lane, settings))
    snap = {"id": "policy-row", "version": 2, "platform": {"amountCeiling": "5000.00", "smallItemsCeiling": "300.00",
                                                           "sampleFloorOneIn": 10},
            "settings": settings, "lanes": {lane.name: state}, "definitions": lane_registry.registry(),
            "stops": {"company": False, "lanes": frozenset(), "agents": frozenset()},
            "batch": {"missing": False, "overdue": False}, "approvalLimit": None, "usage": {}}
    snap.update(extra)
    return snap


def _facts(passed=True, amount="500.00"):
    return {"amount": amount, "agent_key": "bank", "bank_reference_match": passed}


# ------------------------------------------------------------------------------------------------ the lane

def test_the_lane_is_registered_as_the_plan_names_it():
    lane = lane_registry.registry()[bank_match_reference.NAME]
    assert (lane.action, lane.tier, lane.facts, lane.limit) == ("bank.confirm_match", "tier1",
                                                                ("bank_reference_match",), None)
    assert lane in lane_registry.for_action("bank.confirm_match")
    assert "bank_reference_match" in discover().facts  # the AG-11 fact the lane needs is registered


def test_the_lane_is_off_by_default_and_tier_3():
    for snap in (_snapshot(), {**_snapshot(), "lanes": {}}):
        decision = policy.decide(MATCH, _facts(), snap)
        assert (decision.tier, decision.lane) == ("tier3", None)
        assert "failed:lane_on:off" in decision.reasons


def test_live_it_gives_tier_1_only_when_the_fact_passes():
    decision = policy.decide(MATCH, _facts(), _snapshot("live"))
    assert (decision.tier, decision.lane, decision.lane_owner_id) == ("tier1", bank_match_reference.NAME, "admin-1")
    assert decision.reasons == ("passed:lane_on", "passed:under_limit", "passed:bank_reference_match")
    for missing in (False, None):
        assert policy.decide(MATCH, _facts(passed=missing), _snapshot("live")).tier == "tier3"


@pytest.mark.parametrize("extra, reason", [
    ({"stops": {"company": False, "lanes": frozenset(), "agents": frozenset({"bank"})}}, policy.STOP_AGENT),
    ({"stops": {"company": True, "lanes": frozenset(), "agents": frozenset()}}, policy.STOP_COMPANY),
    ({"stops": {"company": False, "lanes": frozenset({bank_match_reference.NAME}), "agents": frozenset()}},
     "failed:lane_on:paused"),
    ({"approvalLimit": "400.00"}, policy.CEILING_TWO_PEOPLE),
])
def test_a_stop_or_a_ceiling_keeps_a_live_lane_at_tier_3(extra, reason):
    decision = policy.decide(MATCH, _facts(), _snapshot("live", **extra))
    assert decision.tier == "tier3" and reason in decision.reasons


def test_a_line_above_the_daily_value_cap_waits_for_a_person():
    decision = policy.decide(MATCH, _facts(amount="5000.01"), _snapshot("live"))
    assert decision.tier == "tier3" and "failed:under_limit:daily_value" in decision.reasons


# ------------------------------------------------------------------------------------------------ the playbook

def test_the_playbook_acts_on_any_runnable_match_lane(monkeypatch):
    assert playbook.runnable(Decision("tier1", bank_match_reference.NAME, policy=REF))
    later = lane_registry.build([*lane_registry.registry().values(),
                                 Lane("bank.match.later", "bank.confirm_match", "tier1", facts=("bank_unique_match",))],
                                {name: "status" for name in ("bank.confirm_match", "document.submit_for_review",
                                                          "document.approve_under_policy",
                                                          "close.complete_step")})
    monkeypatch.setattr(lane_registry, "_registry", later)  # a later lane needs no code here
    assert playbook.runnable(Decision("tier1", "bank.match.later", policy=REF))


@pytest.mark.parametrize("decision", [
    Decision("tier3", None, policy=REF),
    Decision("tier1", None, policy=REF),
    Decision("tier1", bank_match_reference.NAME, policy=None),
    Decision("tier1", "bill.prepare", policy=REF),  # a lane, but not one for this action
    Decision("never", None, policy=REF),
])
def test_the_playbook_does_not_act_without_a_runnable_decision(decision):
    assert playbook.runnable(decision) is False


class _Db:
    """Answers the playbook's checks from a script, one query at a time."""

    def __init__(self, *answers):
        self.answers = list(answers)

    def execute(self, sql, params=None):
        answer = self.answers.pop(0)
        return SimpleNamespace(fetchone=lambda: answer)


LINE = {"id": "line-1", "import_id": "import-1", "posted_date": "2026-08-12", "reference": "INV-7001"}


def _candidate(candidate_id="cand-1"):
    return SimpleNamespace(record_id="rec-1", candidate_id=candidate_id, revision=1)


def test_the_checks_name_why_the_agent_does_not_act(monkeypatch):
    exact = {("line-1", "rec-1")}
    monkeypatch.setattr(playbook.facts, "_exact", lambda db, tenant, lines: exact)
    assert playbook.not_ready(_Db(), "t", LINE, None) == playbook.NO_STORED_CANDIDATE
    assert playbook.not_ready(_Db(), "t", LINE, _candidate(None)) == playbook.NO_STORED_CANDIDATE
    assert playbook.not_ready(_Db(None), "t", LINE, _candidate()) == playbook.CANDIDATE_NOT_PROPOSED
    assert playbook.not_ready(_Db({"status": "confirmed"}), "t", LINE, _candidate()) == playbook.CANDIDATE_NOT_PROPOSED
    assert playbook.not_ready(_Db({"status": "proposed"}, {"done": True}), "t", LINE,
                              _candidate()) == playbook.PERIOD_COMPLETED
    assert playbook.not_ready(_Db({"status": "proposed"}, {"done": False}), "t", LINE, _candidate()) is None
    exact.clear()  # a candidate the exact rule does not make now (one a person typed in)
    assert playbook.not_ready(_Db({"status": "proposed"}), "t", LINE, _candidate()) == playbook.EXACT_RULE_NOT_MET


def test_with_agents_off_the_playbook_opens_no_connection(monkeypatch):
    monkeypatch.delenv("AGENTS", raising=False)
    monkeypatch.setattr(playbook, "_connect", lambda: pytest.fail("no connection with AGENTS off"))
    assert playbook.run({"tenant_id": "t"})["skipped"] == "agents_off"
