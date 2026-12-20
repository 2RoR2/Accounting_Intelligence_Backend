"""AG-09: the controls facts, with their reads stubbed (docs/specs/AG-09.md). The Postgres test compares them with the
screens on the demo cases; these check each code, deny-by-default and the fact form AG-05 reads."""
from __future__ import annotations

from contextlib import nullcontext
from uuid import uuid4

import pytest

from services.agents.facts import controls
from services.agents.facts.policy import FactContext
from services.agents.registry import default_registry
from services.review.risk import spot_check


class FakeDb:
    def transaction(self):
        return nullcontext()


def document(status="extracted", revision=1, **extra):
    return {"id": str(uuid4()), "tenant_id": "t1", "status": status, "content_revision": revision, **extra}


def picked_document(picked: bool):
    return next(doc for doc in (document() for _ in range(2000))
                if spot_check(doc["id"], doc["content_revision"]) is picked)


@pytest.fixture
def quiet(monkeypatch):
    """Every read answers "nothing found"; a test changes the one it is about."""
    monkeypatch.setattr(controls, "_edited", lambda db, tenant, document_id: False)
    monkeypatch.setattr(controls, "_fraud", lambda db, tenant, document_id: {"flags": [], "acknowledgedCodes": []})
    monkeypatch.setattr(controls, "_senior_review", lambda db, tenant, document_id: [])
    monkeypatch.setattr(controls, "_models", lambda db, tenant, document_id: ["lite-ocr"])
    monkeypatch.setattr(controls, "_readiness", lambda db, tenant, doc: [])
    return monkeypatch


def boom(*_args, **_kwargs):
    raise RuntimeError("the check could not run")


def test_the_four_facts_are_registered_with_ag05_s_registry():
    facts = default_registry().facts
    for name in controls.NAMES:
        assert facts[name] is controls.FACTS[name]


# --------------------------------------------------------------------------------------------- fields_verified

def test_an_unedited_ready_document_has_its_fields_verified(quiet):
    assert controls.fields_verified_result(FakeDb(), "t1", document(), []) == {
        "passed": True, "codes": [], "details": {"status": "extracted", "reasons": []}}


@pytest.mark.parametrize("status, code", [("corrected", "document_edited"), ("exception", "status_not_extracted"),
                                          ("in_review", "status_not_extracted")])
def test_a_document_past_or_off_the_unedited_status_fails(quiet, status, code):
    assert controls.fields_verified_result(FakeDb(), "t1", document(status), [])["codes"] == [code]


def test_a_corrected_field_fails_even_while_the_status_says_extracted(quiet):
    quiet.setattr(controls, "_edited", lambda db, tenant, document_id: True)
    assert controls.fields_verified_result(FakeDb(), "t1", document(), [])["codes"] == ["document_edited"]


def test_each_readiness_reason_about_fields_and_checks_fails_it_and_the_others_do_not(quiet):
    reasons = [{"code": code, "message": code} for code in (*controls.FIELD_REASONS, "supplier_not_known",
                                                             "duplicate_candidate", "own_submission")]
    result = controls.fields_verified_result(FakeDb(), "t1", document(), reasons)
    assert result["codes"] == list(controls.FIELD_REASONS)
    assert [item["code"] for item in result["details"]["reasons"]] == list(controls.FIELD_REASONS)


@pytest.mark.parametrize("read", ["_readiness", "_edited"])
def test_a_check_that_cannot_run_fails_fields_verified(quiet, read):
    quiet.setattr(controls, read, boom)
    assert "check_unavailable" in controls.fields_verified_result(FakeDb(), "t1", document())["codes"]


# --------------------------------------------------------------------------------------------- no_flags

def test_no_duplicate_no_shield_flag_and_no_finding_passes(quiet):
    assert controls.no_flags_result(FakeDb(), "t1", document(), [])["passed"] is True


def test_a_duplicate_candidate_and_every_fraud_shield_flag_are_codes(quiet):
    quiet.setattr(controls, "_fraud", lambda db, tenant, document_id: {
        "flags": [{"code": "FS-BANK-CHANGE", "severity": "high", "title": "Bank account changed"},
                  {"code": "FS-ROUND", "severity": "low", "title": "Round amount"}],
        "acknowledgedCodes": ["FS-ROUND"]})
    result = controls.no_flags_result(FakeDb(), "t1", document(), [{"code": "duplicate_candidate"}])
    assert result["codes"] == ["duplicate_candidate", "FS-BANK-CHANGE", "FS-ROUND"]
    assert result["details"]["acknowledged"] == ["FS-ROUND"]  # acknowledged, still a flag


def test_a_senior_review_finding_on_the_posting_fails_even_when_marked_looks_fine(quiet):
    quiet.setattr(controls, "_senior_review", lambda db, tenant, document_id: [
        {"check": "SR-AMOUNT", "severity": "medium", "title": "Unusual amount", "decision": {"decision": "looks_fine"}}])
    result = controls.no_flags_result(FakeDb(), "t1", document(), [])
    assert result["codes"] == ["SR-AMOUNT"] and result["details"]["seniorReview"][0]["decision"] == "looks_fine"


def test_a_document_fraud_shield_did_not_check_fails(quiet):
    quiet.setattr(controls, "_fraud", lambda db, tenant, document_id: None)
    assert controls.no_flags_result(FakeDb(), "t1", document(), [])["codes"] == ["fraud_shield_not_checked"]


@pytest.mark.parametrize("read", ["_fraud", "_senior_review", "_readiness"])
def test_a_flag_check_that_cannot_run_fails_no_flags(quiet, read):
    quiet.setattr(controls, read, boom)
    assert controls.no_flags_result(FakeDb(), "t1", document())["codes"] == ["check_unavailable"]


# --------------------------------------------------------------------------------------------- not_sampled

def test_not_sampled_is_the_review_lanes_spot_check_on_the_same_revision():
    picked, spared = picked_document(True), picked_document(False)
    assert controls.not_sampled_result(picked) == {"passed": False, "codes": ["spot_check"], "details": {"revision": 1}}
    assert controls.not_sampled_result(spared) == {"passed": True, "codes": [], "details": {"revision": 1}}


def test_about_one_revision_in_twenty_is_sampled():
    picks = sum(not controls.not_sampled_result(document())["passed"] for _ in range(4000))
    assert 120 <= picks <= 290  # 1 in 20 of 4000 is 200


# --------------------------------------------------------------------------------------------- model_unchanged

def snapshot(models):
    return {"settings": {"confirmedModels": models}}


def test_a_document_read_by_a_confirmed_model_passes(quiet):
    result = controls.model_unchanged_result(FakeDb(), "t1", document(), ["lite-ocr", "qwen"])
    assert result == {"passed": True, "codes": [], "details": {"models": ["lite-ocr"], "confirmed": ["lite-ocr", "qwen"]}}


@pytest.mark.parametrize("models, confirmed, codes", [
    (["lite-ocr", "vision-2"], ["lite-ocr"], ["model_not_confirmed"]),
    (["lite-ocr", None], ["lite-ocr"], ["model_not_recorded"]),
    ([], ["lite-ocr"], ["no_fields"]),
    (["lite-ocr"], None, ["policy_names_no_models"]),
])
def test_a_model_outside_the_confirmed_set_or_unknown_fails(quiet, models, confirmed, codes):
    quiet.setattr(controls, "_models", lambda db, tenant, document_id: models)
    assert controls.model_unchanged_result(FakeDb(), "t1", document(), confirmed)["codes"] == codes


def test_model_names_that_cannot_be_read_fail(quiet):
    quiet.setattr(controls, "_models", boom)
    assert controls.model_unchanged_result(FakeDb(), "t1", document(), ["lite-ocr"])["codes"] == ["check_unavailable"]


@pytest.mark.parametrize("snap", [None, {}, {"settings": {}}, snapshot([]), snapshot("lite-ocr"), snapshot([""]),
                                  snapshot([1])])
def test_a_policy_that_names_no_models_confirms_none(snap):
    assert controls.confirmed_models(snap) is None


def test_the_confirmed_models_are_read_from_the_policy_settings():
    assert controls.confirmed_models(snapshot(["lite-ocr"])) == ["lite-ocr"]


# --------------------------------------------------------------------------------------------- the fact form

@pytest.mark.parametrize("inputs", [{}, {"documentId": None}, {"documentId": ""}])
def test_a_fact_without_a_document_fails(quiet, inputs):
    ctx = FactContext(db=FakeDb(), tenant_id="t1", snapshot=snapshot(["lite-ocr"]), inputs=inputs)
    assert not any(function(ctx) for function in controls.FACTS.values())


def test_a_document_that_cannot_be_found_fails_every_fact(quiet):
    quiet.setattr(controls, "_document", lambda db, tenant, document_id: None)
    ctx = FactContext(db=FakeDb(), tenant_id="t1", snapshot=snapshot(["lite-ocr"]), inputs={"documentId": "x"})
    assert not any(function(ctx) for function in controls.FACTS.values())
    assert controls.explain(FakeDb(), "t1", "x") == {
        name: {"passed": False, "codes": ["document_not_found"], "details": {}} for name in controls.NAMES}


def test_the_facts_answer_true_only_when_explain_passes(quiet):
    spared = picked_document(False)
    quiet.setattr(controls, "_document", lambda db, tenant, document_id: spared)
    ctx = FactContext(db=FakeDb(), tenant_id="t1", snapshot=snapshot(["lite-ocr"]), inputs={"documentId": spared["id"]})
    assert {name: function(ctx) for name, function in controls.FACTS.items()} == dict.fromkeys(controls.NAMES, True)
    explained = controls.explain(FakeDb(), "t1", spared["id"], snapshot=snapshot(["lite-ocr"]))
    assert all(item["passed"] for item in explained.values())
    quiet.setattr(controls, "_edited", lambda db, tenant, document_id: True)
    assert controls.fields_verified(ctx) is False and controls.no_flags(ctx) is True
    assert controls.model_unchanged(FactContext(db=FakeDb(), tenant_id="t1", snapshot={},
                                                inputs={"documentId": spared["id"]})) is False
