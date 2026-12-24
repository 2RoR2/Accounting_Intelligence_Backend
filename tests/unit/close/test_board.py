"""AG-34: the close board's rules, template and sources, with no database (docs/specs/AG-34.md)."""
from __future__ import annotations

import importlib
import sys
from contextlib import nullcontext
from datetime import date
from types import ModuleType, SimpleNamespace

import pytest

from services.agents import lanes, policy
from services.agents.registry import default_registry
from services.close import board, checks, sources, templates
from services.close.common import Period

NOVEMBER = Period("2026-11", date(2026, 11, 1), date(2026, 11, 30), "open", "p1")
CODED = [step for step in templates.STEPS if step.kind == "check"]


def _rows(**statuses):
    rows = []
    for step in templates.STEPS:
        if step.optional:
            continue
        row = board._new_row(NOVEMBER, step)
        row["id"] = step.key
        status = statuses.get(step.key, statuses.get("everything", "open"))
        row["status"] = status
        if status == "done":
            row.update(done_by="u", done_by_role="accountant", done_on=date(2026, 12, 4))
        rows.append(row)
    return rows


def _checks(**results):
    return {step.key: {"key": step.key, "status": results.get(step.key, "pass"), "detail": "", "count": 0}
            for step in CODED if not step.optional}


def _settle(rows, found, *, ended=True, proven=True):
    return board.settle(rows, found, ended=ended, proven=lambda row: proven)


# ------------------------------------------------------------------------------------------------ the template

def test_the_template_has_the_coded_checks_with_their_titles_and_blocking_rule(monkeypatch):
    for name in ("records_posted", "bank_matched", "reconciliation_done", "bank_cash_positive", "contact_balances",
                 "suspense_empty"):
        monkeypatch.setattr(checks, name, lambda *a, name=name: {"key": name})
    monkeypatch.setattr(checks, "documents_reviewed", lambda *a: {"key": "documents_reviewed"})
    monkeypatch.setattr(checks, "recurring_present", lambda *a, **k: {"key": "recurring_present"})
    monkeypatch.setattr(checks, "fraud_explained", lambda *a, **k: {"key": "fraud_explained"})
    monkeypatch.setattr(checks, "agent_postings_reviewed", lambda *a: [{"key": "agent_postings_reviewed"}])
    keys = [check["key"] for check in checks.run_checks(None, None, NOVEMBER, None, [], ai=False)]
    assert keys == [step.key for step in CODED]  # the same checks, in the same order
    assert {step.key for step in CODED if not step.blocking} == {"contact_balances", "recurring_present"}


def test_people_own_the_steps_no_pack_can_prove():
    owners = {step.key: step.owner for step in templates.STEPS}
    assert [key for key, owner in owners.items() if owner == "agent"] == ["reconciliation_done"]
    assert owners["fixed_assets"] == owners["payroll"] == "accountant" and owners["final_review"] == "local_admin"
    assert all((step.pack is not None) == (step.owner == "agent") for step in templates.STEPS)


def test_a_check_the_template_does_not_know_becomes_a_persons_step():
    step = templates.step_for("books_balance", {"title": "Books balance", "blocking": True})
    assert (step.title, step.kind, step.owner, step.blocking, step.pack) == ("Books balance", "check", "accountant",
                                                                             True, None)
    assert templates.BY_KEY["agent_postings_reviewed"].position < step.position < templates.BY_KEY["payroll"].position


# ------------------------------------------------------------------------------------------------ the rules

@pytest.mark.parametrize("result, ended, expected", [("pass", True, "ready"), ("pass", False, "open"),
                                                      ("fail", True, "open"), ("off", True, "off"), (None, True, "off")])
def test_a_coded_step_follows_its_check(result, ended, expected):
    row = {"status": "open", "done_by_role": None}
    check = result and {"status": result}
    assert board.settle_check(row, check, ended=ended, proven=lambda: True) == board.Settled(expected)


@pytest.mark.parametrize("role, result, proven, expected", [
    ("accountant", "pass", False, ("done", None)),  # a person's signature does not rest on a pack
    ("agent", "pass", True, ("done", None)), ("agent", "pass", False, ("ready", "proof_changed")),
    ("accountant", "fail", True, ("open", "check_failed")), ("agent", "off", True, ("off", "check_off"))])
def test_a_done_step_reopens_when_the_books_no_longer_support_it(role, result, proven, expected):
    settled = board.settle_check({"status": "done", "done_by_role": role}, {"status": result}, ended=True,
                                 proven=lambda: proven)
    assert (settled.status, settled.reopened) == expected


def test_the_final_review_needs_every_other_blocking_step_and_reopens_with_them():
    waiting = _rows(everything="done", payroll="open", final_review="open")
    assert _settle(waiting, _checks())["final_review"].status == "open"
    ready = _rows(everything="done", final_review="open", contact_balances="open", recurring_present="off")
    found = _checks(contact_balances="fail", recurring_present="off")  # neither blocks
    assert _settle(ready, found)["final_review"].status == "ready"
    signed = _rows(everything="done")
    assert _settle(signed, _checks(bank_matched="fail"))["final_review"] == board.Settled("open", "earlier_step_open")


def test_nothing_is_ready_before_the_period_ends():
    assert {settled.status for settled in _settle(_rows(), _checks(), ended=False).values()} == {"open"}


def test_the_next_step_is_the_first_after_it_that_still_waits():
    rows = _rows(everything="done", bank_matched="open", suspense_empty="off", fixed_assets="ready", final_review="open")
    assert board.next_step(rows, "reconciliation_done")["step_key"] == "fixed_assets"
    assert board.next_step(rows, "payroll")["step_key"] == "final_review"
    assert board.next_step(_rows(everything="done"), "final_review") is None


def test_the_metrics_count_days_to_ready_and_reopened_steps():
    rows = _rows(everything="done", recurring_present="off", contact_balances="open")
    rows[-1]["done_on"] = date(2026, 12, 9)
    rows[0]["reopened_count"], rows[1]["reopened_count"] = 2, 1
    found = board.metrics(rows, NOVEMBER)
    assert (found["ready"], found["readyOn"], found["daysFromPeriodEndToReady"]) == (True, "2026-12-09", 9)
    assert (found["stepsReopened"], found["reopenings"]) == (2, 3)
    rows[-1]["status"] = "open"
    assert board.metrics(rows, NOVEMBER)["daysFromPeriodEndToReady"] is None
    assert board.metrics([], NOVEMBER)["ready"] is False


# ------------------------------------------------------------------------------------------------ the agent's rights

def test_the_only_action_is_a_status_change_and_its_lane_needs_the_proof():
    registry = default_registry()
    assert [name for name in registry.actions if name.startswith(("close.", "period"))] == ["close.complete_step"]
    assert registry.action("close.complete_step").effect_class == "status"
    assert policy.ceiling("close.complete_step", "status")[0] == "tier1"
    assert policy.ceiling("close.sign_step", "status")[0] == "tier3"
    (lane,) = lanes.for_action("close.complete_step")
    assert (lane.name, lane.tier, lane.facts) == ("close.step_proven", "tier1", ("close_step_proven",))
    decision = policy.decide(SimpleNamespace(name="close.complete_step", effect_class="status"), {}, None)
    assert decision.tier == "tier3"


@pytest.mark.parametrize("role", ["agent", "system", "super_admin"])
def test_only_a_person_of_the_company_signs_or_reopens(role):
    user = {"id": "x", "role": role, "tenant_id": "t"}
    for call in (lambda: board.sign(None, user, "p", "payroll", expected_revision=0),
                 lambda: board.reopen(None, user, "p", "payroll", expected_revision=0, reason="why")):
        with pytest.raises(board.BoardRefusal) as refused:
            call()
        assert (refused.value.status_code, refused.value.code) == (403, "CLOSE_STEP_NEEDS_PERSON")


# ------------------------------------------------------------------------------------------------ the sources

DB = SimpleNamespace(transaction=nullcontext)


def test_a_source_that_fails_is_reported_and_never_looks_empty():
    def broken(*_):
        raise RuntimeError("no such table")
    found = sources.load(DB, "t", NOVEMBER, date(2026, 12, 1), [
        sources.Source("one", "One", "bank_matched", lambda *_: [{"id": "a"}]),
        sources.Source("two", "Two", "bank_matched", broken),
        sources.Source("three", "Three", "bank_matched", lambda *_: [])])
    assert [(item["key"], item["read"], item["count"]) for item in found] == [("one", True, 1), ("two", False, None),
                                                                             ("three", True, 0)]


def test_a_new_source_is_one_new_file(tmp_path, monkeypatch):
    package = ModuleType("ag34_sources")
    package.__path__ = [str(tmp_path)]
    monkeypatch.setitem(sys.modules, "ag34_sources", package)
    (tmp_path / "statements.py").write_text(
        "from services.close.sources import Source\n"
        "SOURCE = Source('statements', 'Supplier statements', 'contact_balances', lambda *a: [])\n", encoding="utf-8")
    importlib.invalidate_caches()  # the import system may have listed the folder before the file was there
    assert [source.key for source in sources.discover("ag34_sources")] == ["bank", "statements"]
    (tmp_path / "twice.py").write_text("from ag34_sources.statements import SOURCE\n", encoding="utf-8")
    importlib.invalidate_caches()
    with pytest.raises(sources.SourceError):
        sources.discover("ag34_sources")


def test_the_bank_is_the_first_source(monkeypatch):
    monkeypatch.setattr(sources.missing, "bank_items", lambda db, tenant, period: [{"tenant": tenant}])
    first = sources.discover()[0]
    assert (first.key, first.items(None, "t", NOVEMBER, date(2026, 12, 1))) == ("bank", [{"tenant": "t"}])
