"""AG-12: the outcome rules, supplier levels and shadow report numbers, without a database (docs/specs/AG-12.md).

The Postgres test (tests/integration/test_agent_outcomes_postgres.py) seeds a company with known outcomes; these
check the pure parts: the report's arithmetic, live and replay kept apart, the gate, the level rule and its
step-downs, the lane-to-rule table, and that nothing runs while ``AGENTS`` is off.
"""
from datetime import UTC, datetime, timedelta
from pathlib import Path

import main  # loads the application before the route modules: they import from it
from services.agents import dispatcher, levels, registry
from services.agents.facts import levels as level_facts
from services.agents.jobs import outcomes
from services.insights import fraud
from services.routes.agents import shadow

ROOT = Path(__file__).resolve().parents[3]
T0 = datetime(2026, 8, 1, tzinfo=UTC)


def _outcome(vendor="v1", agreed=True, day=1, account="a1"):
    return levels.Outcome(vendor_id=vendor, agreed=agreed, decided_at=T0 + timedelta(days=day), seq=day,
                          account_id=account if agreed else None, evidence=levels.LIVE)


def _detail(agreed, *, automatic=False, lanes=None, evidence="live", vendor=None, counted=True):
    return {"counted": counted, "agreed": agreed, "wouldBeAutomatic": automatic, "lanes": lanes or {},
            "evidence": evidence, "vendorId": vendor}


# ------------------------------------------------------------------------------------------------ discovery

def test_the_nightly_job_is_found_and_runs_once_a_day_as_the_controls_agent():
    handler = dispatcher.discover()[outcomes.JOB_TYPE]
    assert handler.every == timedelta(days=1)
    assert handler.agent == "controls"
    assert handler.run is outcomes.run


def test_the_supplier_level_fact_is_registered():
    assert registry.discover().facts["supplier_level"] is level_facts.supplier_level


def test_the_report_route_is_served_and_has_a_role_matrix_row():
    paths = {getattr(route, "path", None) for route in main.app.routes}
    assert "/api/agents/shadow/report" in paths
    matrix = (ROOT / "security/role_matrix/agents.shadow.toml").read_text(encoding="utf-8")
    assert '"GET /api/agents/shadow/report" = { roles = ["accountant", "local_admin"], super_admin = "no" }' in matrix


def test_every_lane_names_a_rule_and_every_rule_has_a_comparison():
    assert set(outcomes.LANE_RULES.values()) == set(outcomes.RULES_BY_ACTION.values())
    assert set(outcomes.RULES) == set(outcomes.RULES_BY_ACTION)
    assert outcomes.LANE_RULES["bank.match.unique"] == outcomes.BANK_RULE
    assert outcomes.LANE_RULES["bill.known_supplier"] == outcomes.BILLS_RULE


def test_the_step_down_sources_are_the_ones_the_app_writes():
    assert levels.BANK_CHANGE_FLAG in fraud.CODES
    assert levels.SUPPLIER_EDIT_AUDIT == "contact.supplier_updated"


# ------------------------------------------------------------------------------------------------ AGENTS off

def test_with_agents_off_the_job_reads_and_writes_nothing(monkeypatch):
    monkeypatch.setenv("AGENTS", "off")

    def no_database():
        raise AssertionError("no connection is opened while AGENTS is off")

    monkeypatch.setattr(outcomes, "_connect", no_database)
    assert outcomes.run({"tenant_id": "00000000-0000-0000-0000-000000000001"}) == {
        "recorded": 0, "skipped": outcomes.AGENTS_OFF}


# ------------------------------------------------------------------------------------------------ rows

def test_lanes_and_would_be_automatic_for_a_bills_chain():
    row = {"action": outcomes.BILLS_ACTION, "tier": "tier3", "lane": None, "proposal": {"steps": [
        {"step": "prepare", "tier": "tier2", "lane": "bill.prepare"},
        {"step": "approve", "tier": "tier3", "lane": None}]}}
    assert outcomes.lanes_of(row) == {"bill.prepare": "tier2"}
    assert outcomes.would_be_automatic(row) is True
    row["proposal"]["steps"][0].update(tier="tier3", lane=None)
    assert outcomes.lanes_of(row) == {}
    assert outcomes.would_be_automatic(row) is False


def test_lanes_and_would_be_automatic_for_a_bank_line():
    row = {"action": outcomes.BANK_ACTION, "tier": "tier1", "lane": "bank.match.unique", "proposal": {}}
    assert outcomes.lanes_of(row) == {"bank.match.unique": "tier1"}
    assert outcomes.would_be_automatic(row) is True
    assert outcomes.would_be_automatic({**row, "tier": "tier3", "lane": None}) is False


def test_a_lane_in_shadow_is_evidence_by_the_engines_shadow_reason():
    """AG-26: the engine gives a lane in shadow no lane, only the reason ``shadow:<lane>`` when nothing else failed."""
    row = {"action": outcomes.BANK_ACTION, "tier": "tier3", "lane": None, "proposal": {},
           "reasons": ["lane:bank.match.reference", "failed:lane_on:shadow", "shadow:bank.match.reference"]}
    assert outcomes.lanes_of(row) == {"bank.match.reference": "tier1"}  # the tier the lane has when it is live
    assert outcomes.would_be_automatic(row) is True
    second = {**row, "reasons": ["lane:bank.match.reference", "failed:lane_on:shadow", "failed:bank_one_exact_match"]}
    assert outcomes.lanes_of(second) == {} and outcomes.would_be_automatic(second) is False
    gone = {**row, "reasons": ["shadow:bank.no_such_lane"]}
    assert outcomes.lanes_of(gone) == {} and outcomes.would_be_automatic(gone) is False


def test_a_lane_in_shadow_is_evidence_for_a_bills_step():
    row = {"action": outcomes.BILLS_ACTION, "tier": "tier3", "lane": None, "reasons": ["shadow:bank.match.reference"],
           "proposal": {"steps": [
               {"step": "submit", "tier": "tier3", "lane": None, "reasons": ["shadow:bill.prepare"]},
               {"step": "approve", "tier": "tier3", "lane": None, "reasons": ["no_lane"]}]}}
    assert outcomes.lanes_of(row) == {"bill.prepare": "tier1"}  # the steps' own reasons, not the row's
    assert outcomes.would_be_automatic(row) is True


def test_every_waiting_rule_says_in_sql_when_it_is_decided():
    assert set(outcomes.DECIDED) == set(outcomes.RULES)


def test_only_a_persons_later_decision_counts():
    assert outcomes._counted(True, T0 + timedelta(hours=1), T0) == (True, None)
    assert outcomes._counted(False, T0 + timedelta(hours=1), T0) == (False, outcomes.NOT_A_PERSON)
    assert outcomes._counted(True, T0 - timedelta(hours=1), T0) == (False, outcomes.DECIDED_BEFORE_PROPOSAL)


# ------------------------------------------------------------------------------------------------ report numbers

def test_rates_are_four_places_and_null_with_nothing_decided():
    assert shadow.rate(2, 3) == "0.6667"
    assert shadow.rate(1, 8) == "0.1250"
    assert shadow.rate(0, 0) is None


def test_a_section_counts_agreement_errors_and_coverage_per_agent_lane_and_supplier():
    lane = {"bank.match.unique": "tier1"}
    found = [
        {"agent": "bank", "detail": _detail(True, automatic=True, lanes=lane, vendor="v1")},
        {"agent": "bank", "detail": _detail(False, automatic=True, lanes=lane, vendor="v1")},
        {"agent": "bank", "detail": _detail(True, vendor="v2")},
        {"agent": "bank", "detail": _detail(True, counted=False, automatic=True, lanes=lane)},  # never counted
        {"agent": "bills", "detail": _detail(True, vendor="v2")},
    ]
    live = shadow.section(found, "live", {"v1": "Alpha", "v2": "Beta"}, {"bill.prepare": "bills"})
    agents = {item["agent"]: item for item in live["agents"]}
    assert agents["bank"] == {"agent": "bank", "decided": 3, "agreed": 2, "agreementRate": "0.6667",
                              "wouldBeAutomatic": 2, "wouldBeAutomaticErrors": 1, "coverage": "0.6667"}
    assert agents["bills"]["decided"] == 1 and agents["bills"]["coverage"] == "0.0000"
    lanes = {item["lane"]: item for item in live["lanes"]}
    assert lanes["bank.match.unique"] == {"lane": "bank.match.unique", "agent": "bank", "decided": 2, "agreed": 1,
                                          "agreementRate": "0.5000", "wouldBeAutomatic": 2,
                                          "wouldBeAutomaticErrors": 1, "coverage": "0.6667",
                                          "meetsThreshold": False}
    assert lanes["bill.prepare"]["decided"] == 0 and lanes["bill.prepare"]["agreementRate"] is None
    suppliers = {item["supplierName"]: item for item in live["suppliers"]}
    assert suppliers["Alpha"]["decided"] == 2 and suppliers["Alpha"]["wouldBeAutomaticErrors"] == 1
    assert suppliers["Beta"]["decided"] == 2 and suppliers["Beta"]["agreed"] == 2


def test_replay_evidence_is_kept_apart_and_never_gates():
    lane = {"bank.match.unique": "tier1"}
    found = [{"agent": "bank", "detail": _detail(True, automatic=True, lanes=lane, evidence="replay")}
             for _ in range(60)]
    live = shadow.section(found, "live", {}, {})
    replay = shadow.section(found, "replay", {}, {})
    assert all(item["decided"] == 0 for item in live["agents"])
    assert live["lanes"] == [] and live["gating"] is True
    assert replay["gating"] is False
    assert replay["lanes"][0]["decided"] == 60 and "meetsThreshold" not in replay["lanes"][0]


def test_the_gate_needs_enough_items_95_percent_and_no_automatic_error():
    ok = {"decided": 50, "agreementRate": "0.9600", "wouldBeAutomaticErrors": 0}
    assert shadow.meets_threshold("bank.match.unique", ok) is True
    assert shadow.meets_threshold("bank.match.unique", {**ok, "decided": 49}) is False
    assert shadow.meets_threshold("bank.match.unique", {**ok, "agreementRate": "0.9500"}) is True
    assert shadow.meets_threshold("bank.match.unique", {**ok, "agreementRate": "0.9499"}) is False
    assert shadow.meets_threshold("bank.match.unique", {**ok, "wouldBeAutomaticErrors": 1}) is False
    assert shadow.meets_threshold("receipt.small", ok) is False  # small receipts need 100
    assert shadow.meets_threshold("receipt.small", {**ok, "decided": 100}) is True


def test_one_disagreement_in_a_lane_is_an_automatic_error_and_fails_its_gate():
    lane = {"bank.match.reference": "tier1"}
    right = [{"agent": "bank", "detail": _detail(True, automatic=True, lanes=lane)} for _ in range(99)]
    wrong = {"agent": "bank", "detail": _detail(False, automatic=True, lanes=lane)}
    assert shadow.section(right, "live", {}, {})["lanes"][0]["meetsThreshold"] is True
    (entry,) = shadow.section([*right, wrong], "live", {}, {})["lanes"]
    assert (entry["agreementRate"], entry["wouldBeAutomaticErrors"], entry["meetsThreshold"]) == ("0.9900", 1, False)


# ------------------------------------------------------------------------------------------------ levels

def test_three_agreeing_bills_in_a_row_make_level_one():
    history = [_outcome(day=1), _outcome(day=2), _outcome(day=3)]
    assert levels.level_for(history, None, True, "live") == (1, "three_in_a_row:live")
    assert levels.qualifying_account(history) == "a1"


def test_two_are_not_enough_and_a_differing_last_bill_resets():
    assert levels.level_for([_outcome(day=1), _outcome(day=2)], None, True, "live") == (0, "streak:2_of_3:live")
    history = [_outcome(day=1), _outcome(day=2), _outcome(day=3), _outcome(agreed=False, day=4)]
    assert levels.level_for(history, None, True, "live") == (0, "last_bill_differed:live")
    assert levels.level_for([], None, True, "live") == (0, "streak:0_of_3:live")


def test_a_step_down_needs_three_fresh_bills_after_it():
    history = [_outcome(day=day) for day in (1, 2, 3)]
    down = (T0 + timedelta(days=3, hours=1), levels.SUPPLIER_EDITED)
    level, reason = levels.level_for(history, down, True, "live")
    assert level == 0 and reason == "stepped_down:supplier_edited:2026-08-04:0_of_3"
    history += [_outcome(day=day) for day in (4, 5)]
    assert levels.level_for(history, down, True, "live")[1].endswith(":2_of_3")
    history.append(_outcome(day=6))
    assert levels.level_for(history, down, True, "live") == (1, "three_in_a_row:live")


def test_an_inactive_supplier_is_never_qualified():
    history = [_outcome(day=day) for day in (1, 2, 3)]
    assert levels.level_for(history, None, False, "live") == (0, "supplier_inactive")


def test_the_qualifying_account_must_be_one_account():
    history = [_outcome(day=1, account="a1"), _outcome(day=2, account="a2"), _outcome(day=3, account="a1")]
    assert levels.qualifying_account(history) is None
    assert levels.qualifying_account(history[:2]) is None


def test_the_fact_denies_without_a_document():
    assert level_facts.result(object(), "t", {}) == {"passed": False, "codes": ["document_not_found"], "details": {}}
