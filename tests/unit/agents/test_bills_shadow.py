"""AG-10: the Bills agent's shadow proposal without a database (docs/specs/AG-10.md)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from services.agents import dispatcher, policy, registry
from services.agents.facts import suppliers
from services.agents.facts.policy import FactContext
from services.agents.jobs import bills_scan
from services.agents.playbooks import bills


def _no_database():
    pytest.fail("nothing may open a database connection with AGENTS off")


@pytest.mark.parametrize("value", [None, "off", "", "0"])
def test_with_agents_off_neither_the_scan_nor_the_proposal_reads_anything(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("AGENTS", raising=False)
    else:
        monkeypatch.setenv("AGENTS", value)
    monkeypatch.setattr(bills, "_connect", _no_database)
    monkeypatch.setattr(bills_scan, "_connect", _no_database)
    assert bills.run({"tenant_id": 1, "payload": {"documentId": "x", "contentRevision": 1}}) == {
        "status": bills.AGENTS_OFF}
    assert bills_scan.run({"tenant_id": 1}) == {"queued": 0, "skipped": bills.AGENTS_OFF}
    assert bills.queue_ready(_no_database, 1) == 0


def test_the_proposal_is_stored_under_an_action_no_one_can_approve():
    # The runner refuses to approve or run an unregistered action (AGENT_ACTION_UNKNOWN), so a shadow proposal
    # can never be executed, by an agent or by a person pressing approve.
    found = registry.discover()
    assert found.action(bills.ACTION) is None
    assert all(found.action(name) is not None for _step, name in bills.STEPS)
    assert bills.MODE == "shadow" and bills.EFFECT_CLASS == "draft"


def test_the_supplier_fact_is_found_by_folder_and_denies_without_a_document():
    assert registry.discover().facts["supplier_known"] is suppliers.supplier_known
    ctx = FactContext(db=None, tenant_id=1, snapshot={}, inputs={})
    assert suppliers.supplier_known(ctx) is False


def test_the_proposal_lists_every_common_fact_of_the_plan_in_order():
    assert bills.COMMON_FACTS == ("lane_on", "supplier_known", "fields_verified", "no_flags", "under_limit",
                                  "period_open", "not_sampled", "model_unchanged")


SUGGESTION = {"accountId": "a1", "code": "6100", "name": "Utilities", "confidence": "high",
              "reasons": ["used_most_often"], "usedOn": 3}
CURRENT = {"accountId": "a0", "code": "5000", "name": "Purchases", "source": "default"}


@pytest.mark.parametrize("status", ["suggested", "applied"])
def test_the_proposed_account_is_the_suggestion_when_there_is_one(status):
    found = bills.proposed_account({"status": status, "suggestion": SUGGESTION, "currentAccount": CURRENT,
                                    "outOf": 4})
    assert (found["accountId"], found["source"], found["usedOn"], found["outOf"]) == ("a1", "suggestion", 3, 4)


@pytest.mark.parametrize("status", ["no_history", "no_supplier", "not_applicable"])
def test_without_a_suggestion_the_account_is_the_one_the_bill_posts_to_today(status):
    found = bills.proposed_account({"status": status, "suggestion": None, "currentAccount": CURRENT})
    assert (found["accountId"], found["source"], found["confidence"]) == ("a0", "default", None)
    assert bills.proposed_account({"status": status, "suggestion": None, "currentAccount": None}) is None


def test_the_chain_takes_the_tier_of_its_most_guarded_step():
    steps = [{"tier": "tier1"}, {"tier": "tier2"}, {"tier": "tier3"}]
    assert bills.chain_tier(steps) == "tier3"
    assert bills.chain_tier([{"tier": "tier1"}, {"tier": "never"}]) == "never"
    assert bills.chain_tier([{"tier": "tier1"}, {"tier": "tier2"}]) == "tier2"


@pytest.mark.parametrize("reasons,name,expected", [
    (("lane:bill.prepare", "passed:lane_on", "failed:under_limit:over"), "lane_on", (True, [])),
    (("lane:bill.prepare", "passed:lane_on", "failed:under_limit:over"), "under_limit", (False, ["over"])),
    (("lane:bill.prepare", "failed:lane_on:shadow"), "lane_on", (False, ["shadow"])),
    (("failed:lane_on",), "lane_on", (False, ["failed"])),
    ((policy.NO_LANE,), "lane_on", (False, [policy.NO_LANE])),
    ((policy.POLICY_UNAVAILABLE,), "under_limit", (False, [policy.POLICY_UNAVAILABLE])),
    ((policy.STOP_COMPANY,), "lane_on", (False, [policy.STOP_COMPANY])),
    ((policy.CEILING_TWO_PEOPLE,), "under_limit", (False, [policy.CEILING_TWO_PEOPLE])),
    ((), "lane_on", (False, [policy.NO_LANE])),
])
def test_lane_on_and_under_limit_are_read_from_the_engine_reasons(reasons, name, expected):
    found = bills._from_reasons(name, reasons)
    assert (found["passed"], found["codes"]) == expected


def test_every_step_is_tier_3_without_a_policy():
    inputs = {"documentId": "d1", "contentRevision": 2, "agent_key": "bills", "amount": "10.00", "date": None,
              "currency": "MYR"}
    steps = bills.decide_steps(None, 1, inputs, None, {"accountId": "a1"})
    assert [step["step"] for step in steps] == ["submit", "approve", "post"]
    assert all(step["tier"] == "tier3" and step["reasons"] == [policy.POLICY_UNAVAILABLE] for step in steps)
    assert steps[0]["arguments"] == {"documentId": "d1", "expectedContentRevision": 2}
    assert steps[2]["arguments"] == {"documentId": "d1", "accountId": "a1"}


def test_the_job_key_names_the_document_and_its_revision():
    assert bills.dedupe_key("d1", 3) == "bills.shadow:d1:3"


def test_the_dispatcher_finds_the_hourly_scan_and_the_per_document_job():
    found = dispatcher.discover()
    assert found[bills_scan.JOB_TYPE].every == timedelta(hours=1)  # the dispatcher's shortest period
    assert found[bills.JOB_TYPE].every is None  # queued by the scan, one per document and revision
    assert found[bills_scan.JOB_TYPE].agent == found[bills.JOB_TYPE].agent == bills.AGENT == "bills"
