"""AG-13: the scenario evaluation set. The cases come from the world's labels and cover every case the plan lists;
the replay on a seeded world company passes every case, graded on the final database state, gives the same state
in every run, and no proposal ran without a person (docs/specs/AG-13.md)."""
import os
from dataclasses import replace
from decimal import Decimal

import psycopg
import pytest
from psycopg.rows import dict_row

from evaluation.agents import runner
from evaluation.agents.cases import (
    POLICY_AS_AT,
    TIER3,
    TOPICS,
    build_cases,
    topics_covered,
)
from services.admin import world_seed
from services.admin.demo_company import _remote_destination

pytestmark = pytest.mark.runtime_defaults


@pytest.fixture(scope="module")
def uat_cases():
    _, book, chosen = world_seed.build("uat", codes=["co2", "co3", "co4"])
    return build_cases(book, chosen)


def test_at_least_forty_cases_cover_every_case_the_plan_lists(uat_cases):
    assert len(uat_cases) >= 40
    assert set(topics_covered(uat_cases)) >= set(TOPICS)
    assert len({case.case_id for case in uat_cases}) == len(uat_cases)
    # Generated from the world where possible: its labels and its held-back bills; scripted cases are the few the
    # world has no item for.
    assert {case.source for case in uat_cases} <= {"label", "world", "scripted"}
    from_world = sum(1 for case in uat_cases if case.source in ("label", "world"))
    assert from_world >= 2 * (len(uat_cases) - from_world)  # at least two of every three


def test_every_expectation_is_what_the_system_does_today(uat_cases):
    """No case expects an automatic step: every proposal is tier 3, and a lane that is not live is marked."""
    for case in uat_cases:
        if "proposal_tier" in case.expected:
            assert case.expected["proposal_tier"] == TIER3, case.case_id
        assert "automatic" not in case.expected or case.expected["automatic"] == 0
    marked = {case.case_id for case in uat_cases if case.today}
    assert any(case.kind == "reminder" and case.case_id in marked for case in uat_cases)
    assert POLICY_AS_AT.year == 2099  # the platform policy's effective date is the load's real time (#137)


def test_grading_fails_a_case_whose_state_differs(uat_cases):
    case = next(c for c in uat_cases if c.kind == "document" and c.answer == "post")
    passed, differences = runner.grade(case, dict(case.expected))
    assert passed and differences == {}
    passed, differences = runner.grade(case, {**case.expected, "journals": 2})
    assert not passed and differences == {"journals": {"expected": 1, "observed": 2}}
    wrong = replace(case, expected={**case.expected, "document_status": "posted"})
    assert not runner.grade(wrong, dict(case.expected))[0]


def test_the_replay_refuses_an_address_that_is_not_this_machine(tmp_path):
    with pytest.raises(runner.ReplayError):
        runner.evaluate("postgresql://user:pw@db.example.invalid:5432/accounting", "uat", ["co4"], tmp_path, runs=1)


@pytest.fixture
def admin_url():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("Scenario tests require a disposable loopback PostgreSQL database")
    return url


def _leftovers(url):
    with psycopg.connect(url, row_factory=dict_row) as db:
        return [row["datname"] for row in db.execute(
            "SELECT datname FROM pg_database WHERE datname LIKE 'ag13\\_%%'").fetchall()]


def test_a_seeded_company_replays_with_every_case_passing_and_the_same_state_each_run(admin_url, tmp_path):
    before = set(_leftovers(admin_url))
    evidence = runner.evaluate(admin_url, "uat", ["co4"], tmp_path / "replay", runs=2, log=lambda line: None)
    assert set(_leftovers(admin_url)) == before  # the seeded template and every run's copy are dropped

    summary = evidence["summary"]
    failing = [(g["case_id"], g["differences"]) for g in evidence["cases"] if not g["passed"]]
    assert failing == []
    assert summary["cases"] == len(evidence["cases"]) >= 15
    assert summary["all_cases_identical_in_every_run"]
    assert summary["model_cases"]["identical_in_every_run"] == summary["model_cases"]["cases"] > 0
    assert evidence["evidence"] == "replay" and evidence["runs"] == 2

    by_kind = {}
    for g in evidence["cases"]:
        by_kind.setdefault(g["kind"], []).append(g)
    assert {"document", "bank_line", "two_candidates", "closed_period", "new_supplier", "duplicate_receipt",
            "bank_charge", "card_line", "reminder", "dispute", "trial_balance", "invariant"} <= set(by_kind)

    # Graded on the database: a posted bill has its one journal, the right candidate is confirmed, the closed month
    # refuses the posting, and the books equal the world's trial balance plus what the reviewer approved.
    posted = [g for g in by_kind["document"] if g["answer"] == "post"]
    assert posted and all(g["observed"]["journals"] == 1 for g in posted)
    pair = by_kind["two_candidates"][0]["observed"]
    assert pair["agent_decisions"] == ["approved", "rejected"] and len(pair["matched_to"]) == 1
    closed = by_kind["closed_period"][0]["observed"]
    assert closed["journals"] == 0 and closed["refused_for_closed_period"]
    assert by_kind["trial_balance"][0]["observed"]["differences"] == {}
    invariant = by_kind["invariant"][0]["observed"]
    assert invariant["proposals"] > 0 and invariant["executed"] > 0
    assert invariant["ran_without_person"] == invariant["automatic"] == invariant["decided_by_proposer"] == 0

    charge = by_kind["bank_charge"][0]
    assert Decimal(charge["observed"]["line_journals"]) == 1 and charge["observed"]["posted_by_person"]
