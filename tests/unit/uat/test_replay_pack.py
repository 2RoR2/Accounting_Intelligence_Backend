"""UAT-01: the replay evidence pack's arithmetic and wording, and the privacy of the kit. No database."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from ai.evaluation.world_score import HEADING, StoredProposals
from ai.evaluation.world_truth import load_world_truth
from scripts.uat import replay_pack as pack

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests" / "unit" / "ai" / "fixtures" / "world_truth_handcount"
META = {"world_id": "data01-handcount", "size": "demo", "seed": "s", "companies": ["co1"], "commit": "abc1234",
        "generated": "2027-01-04"}


@pytest.fixture()
def inputs():
    world = load_world_truth(FIXTURE / "labels.json")
    stored = StoredProposals.model_validate_json((FIXTURE / "proposals.json").read_text(encoding="utf-8"))
    return world, stored


def _report(inputs, workload=None):
    world, stored = inputs
    return pack.build_report(world, stored, workload or {}, META)


def test_every_section_of_the_page_carries_the_replay_heading(inputs):
    text = pack.render_markdown(_report(inputs))
    sections = re.split(r"(?m)^## ", text)
    assert len(sections) == 5  # the opening and four sections
    for section in sections:
        assert HEADING in section
    assert "not the pass rate of the test scenarios" in text


def test_figures_from_another_world_or_a_company_without_labels_are_refused(inputs):
    world, stored = inputs
    with pytest.raises(ValueError, match="Proposals are for world"):
        pack.build_report(world, stored.model_copy(update={"world_id": "other"}), {}, META)
    with pytest.raises(ValueError, match="No labels for co9"):
        pack.build_report(world, stored, {}, {**META, "companies": ["co1", "co9"]})


def test_an_empty_denominator_is_not_measured_and_never_zero_percent(inputs):
    world, stored = inputs
    text = pack.render_markdown(pack.build_report(world, stored.model_copy(update={"proposals": []}), {}, META))
    assert "not measured (nothing passed)" in text
    assert "not measured (0 items)" not in text.split("## 1.")[0]
    assert "0 of 0" not in text
    assert "| `bank.charge` | no playbook proposes in this lane yet | not measured" in text


def test_answers_are_counted_apart_from_the_route_and_failed_checks_are_listed(inputs):
    world, stored = inputs
    labels = {x.item_id: x for x in world.labels}
    report = _report(inputs)
    for lane, row in report["lanes"].items():
        mine = [p for p in stored.proposals if p.lane == lane and p.subject_id in labels]
        assert row["agreed"] <= row["answer_agreed"] <= len(mine)
    assert "no_flags" in dict(report["lanes"]["bill.prepare"]["failed_facts"])


def test_steps_after_count_only_passing_proposals_that_are_right(inputs):
    world, stored = inputs
    workload = {"scanned invoice": {"steps": 24, "items": 8}, "bank line": {"steps": 0, "items": 0}}
    rows = pack.projection(world, stored, workload)
    bills = rows["bill"]
    assert bills["before"] == 3.0 and bills["observed_items"] == 8
    assert bills["after"] == round(max(3.0 * bills["items"] - bills["steps_saved"], 0) / bills["items"], 2)
    assert bills["steps_saved"] > 0

    labels = {x.item_id: x for x in world.labels}
    wrong = stored.model_copy(update={"proposals": [
        p.model_copy(update={"account": "9999", "supplier": "nobody", "matches": ["nothing"]})
        for p in stored.proposals]})
    assert all(not pack.agrees(p, labels[p.subject_id]) for p in wrong.proposals
               if p.lane in pack.BUILT and p.subject_id in labels)
    assert all(row["steps_saved"] == 0 for row in pack.projection(world, wrong, workload).values())


def test_nothing_completed_gives_no_before_and_no_after(inputs):
    world, stored = inputs
    rows = pack.projection(world, stored, {"bank line": {"steps": 0, "items": 0}})
    assert rows and all(row["before"] is None and row["after"] is None for row in rows.values())


def test_the_saved_observations_render_the_same_page(tmp_path, inputs):
    world, stored = inputs
    saved = tmp_path / "observations.json"
    saved.write_text(json.dumps({"world": world.model_dump(mode="json"), "proposals": stored.model_dump(mode="json"),
                                 "workload": {}, "meta": META}), encoding="utf-8")
    out = tmp_path / "EVIDENCE.md"
    assert pack.main(["--observations", str(saved), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == pack.render_markdown(_report(inputs))


def test_bank_lines_already_settled_in_the_loaded_books_are_counted_and_said(inputs):
    world, _stored = inputs
    named = [x for x in world.labels if x.item_kind == "bank_line" and x.matches]
    assert pack.lines_already_settled(world.labels, set()) == (0, len(named))
    assert pack.lines_already_settled(world.labels, {named[0].item_id, "another-line"}) == (1, len(named))

    meta = {**META, "bank_lines_already_settled": 2, "bank_lines_naming_an_item": 5}
    text = pack.render_markdown(pack.build_report(*inputs, {}, meta))
    assert "- 2 of the 5 labelled bank lines pay a bill or an invoice that a recorded voucher or receipt" in text
    assert "journals only" not in text


def test_a_policy_decision_becomes_one_proposal_per_lane_it_speaks_for():
    assert pack.proposal_from_reasons(["shadow:bill.prepare", "shadow:bill.known_supplier"]) == [
        ("bill.prepare", True, []), ("bill.known_supplier", True, [])]
    assert pack.proposal_from_reasons(
        ["lane:bill.prepare", "passed:supplier_known", "failed:under_limit:5000", "failed:lane_on"]) == [
        ("bill.prepare", False, ["under_limit"])]
    assert pack.proposal_from_reasons(["agents_off"]) == []


def test_workload_means_are_steps_over_items_and_not_a_mean_of_means():
    combined = pack.combine_workload([{"bank line": {"steps": 1, "items": 1}},
                                      {"bank line": {"steps": 9, "items": 3}},
                                      {"scanned invoice": {"steps": 0, "items": 0}}])
    assert combined["bank line"] == {"steps": 10, "items": 4, "mean": 2.5}
    assert combined["scanned invoice"]["mean"] is None
    assert pack.flags_from_codes(["DUPLICATE_BILL", "other"]) == ["duplicate"]


SECRETS = (re.compile(r"(?i)\b(password|passcode|secret|api[_ -]?key|token)\s*[:=]\s*[^\s<`*|]{6,}"),
           re.compile(r"postgres(?:ql)?://[^\s/@]+:[^\s/@<]+@"),
           re.compile(r"[A-Za-z0-9._%+-]+@(?!world\.test\b|example\.(?:com|test|org)\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}"))


def test_the_kit_holds_no_password_secret_or_real_address():
    files = [*sorted((ROOT / "docs" / "uat").rglob("*.md")), ROOT / "docs" / "UAT_PLAN.md",
             *sorted((ROOT / "scripts" / "uat").rglob("*.py"))]
    found = [f"{path.relative_to(ROOT).as_posix()}: {match.group(0)}"
             for path in files for pattern in SECRETS
             for match in pattern.finditer(path.read_text(encoding="utf-8"))]
    assert found == []
