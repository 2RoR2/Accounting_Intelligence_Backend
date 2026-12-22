"""AG-25: the ``bank.match.unique`` lane and the rules its facts are made of, without a database (docs/specs/AG-25.md)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from services.agents import lanes as lane_registry
from services.agents import policy, policy_store
from services.agents.facts import bank_unique as facts
from services.agents.lanes import bank_match_unique
from services.agents.registry import discover

MATCH = SimpleNamespace(name="bank.confirm_match", effect_class="status")
POSTED = date(2026, 8, 12)
FACTS = ("bank_amount_unique", "bank_date_near", "bank_payee_agrees", "bank_no_rival", "bank_record_payable",
         "bank_number_not_another", "bank_period_not_completed")


# ------------------------------------------------------------------------------------------------ the lane

def _decide(passed=FACTS, mode="live"):
    lane = lane_registry.registry()[bank_match_unique.NAME]
    settings = dict(policy_store.DEFAULT_SETTINGS)
    state = {"mode": mode}
    if mode == "live":
        state.update(owner="admin-1", ownerActive=True, confirmed=policy.lane_figures(lane, settings))
    snap = {"id": "policy-row", "version": 2, "platform": {"amountCeiling": "5000.00", "smallItemsCeiling": "300.00",
                                                           "sampleFloorOneIn": 10},
            "settings": settings, "lanes": {lane.name: state}, "definitions": {lane.name: lane},
            "stops": {"company": False, "lanes": frozenset(), "agents": frozenset()},
            "batch": {"missing": False, "overdue": False}, "approvalLimit": None, "usage": {}}
    return policy.decide(MATCH, {"amount": "500.00", "agent_key": "bank", **{name: name in passed for name in FACTS}},
                         snap)


def test_the_lane_is_registered_with_its_seven_facts():
    lane = lane_registry.registry()["bank.match.unique"]
    assert (lane.action, lane.tier, lane.facts, lane.limit, lane.start_sample) == (
        "bank.confirm_match", "tier1", FACTS, None, "new_lane")
    assert set(FACTS) <= set(discover().facts)


def test_the_lane_is_off_until_a_person_switches_it_on():
    decision = _decide(mode="off")
    assert (decision.tier, decision.lane) == ("tier3", None) and "failed:lane_on:off" in decision.reasons


def test_live_it_needs_every_fact():
    assert (_decide().tier, _decide().lane) == ("tier1", "bank.match.unique")
    for name in FACTS:
        decision = _decide(passed=[other for other in FACTS if other != name])
        assert decision.tier == "tier3" and f"failed:{name}" in decision.reasons


# ------------------------------------------------------------------------------------------------ settings

def test_the_settings_start_at_the_plans_values(monkeypatch):
    for name in facts.SETTINGS:
        monkeypatch.delenv(name, raising=False)
    assert facts.thresholds() == {"days": 7, "nameWords": 1, "earlierMatches": 1}


@pytest.mark.parametrize("name, stricter, refused", [
    (facts.DAYS, ("0", "3"), ("8", "30", "-1", "7.5", "seven")),
    (facts.NAME_WORDS, ("2", "5"), ("0", "6", "-1", "x")),
    (facts.EARLIER_MATCHES, ("2", "20"), ("0", "21", "1e1")),
])
def test_a_setting_can_only_be_stricter_than_the_default(monkeypatch, name, stricter, refused):
    default = facts.SETTINGS[name][0]
    for text in stricter:
        monkeypatch.setenv(name, text)
        assert facts.setting(name) == int(text)
    monkeypatch.setenv(name, str(default))  # back to the default is allowed
    assert facts.setting(name) == default
    monkeypatch.setenv(name, " ")
    assert facts.setting(name) == default
    for text in refused:
        monkeypatch.setenv(name, text)
        assert facts.setting(name) is None, text


# ------------------------------------------------------------------------------------------------ dates

@pytest.mark.parametrize("gap, passes", [(-8, False), (-7, True), (0, True), (7, True), (8, False)])
def test_the_date_is_near_the_invoice_date_or_the_due_date(gap, passes):
    anchor, far = POSTED + timedelta(days=gap), POSTED - timedelta(days=60)
    assert facts.near(POSTED, (anchor, None), 7) is passes
    assert facts.near(POSTED, (None, anchor), 7) is passes
    assert facts.near(POSTED, (anchor, far), 7) is passes and facts.near(POSTED, (far, anchor), 7) is passes


def test_a_missing_date_or_setting_fails():
    assert not facts.near(None, (POSTED,), 7)
    assert not facts.near(POSTED, (None, None), 7)
    assert not facts.near(POSTED, (POSTED,), None)


# ------------------------------------------------------------------------------------------------ names

KNOWN = ["Bina Jaya Supplies Sdn. Bhd.", "Kuching Timber Sdn Bhd", "Lian Hardware Enterprise"]


@pytest.mark.parametrize("text, party, passes", [
    ("DUITNOW TO BINA JAYA", "Bina Jaya Supplies Sdn. Bhd.", True),
    ("IBG KUCHING TIMBER S/B", "Kuching Timber Sdn Bhd", True),
    ("IBG KUCHING", "Kuching Timber Sdn Bhd", False),  # a place
    ("PAYMENT SDN BHD ENTERPRISE", "Lian Hardware Enterprise", False),  # company forms and bank words
    ("KUCHNG TIMBRE", "Kuching Timber Sdn Bhd", False),  # close, but no shared word
    ("", "Kuching Timber Sdn Bhd", False),
])
def test_a_shared_name_word_must_tell_the_party(text, party, passes):
    assert facts.name_agrees(text, party, KNOWN, 1) is passes


def test_a_word_two_parties_share_tells_neither():
    known = [*KNOWN, "Lian Motor Trading"]
    assert facts.name_agrees("TRF LIAN", "Lian Hardware Enterprise", KNOWN, 1)
    assert not facts.name_agrees("TRF LIAN", "Lian Hardware Enterprise", known, 1)
    assert facts.name_agrees("TRF LIAN HARDWARE", "Lian Hardware Enterprise", known, 1)


def test_two_spellings_of_one_party_are_one_party():
    known = [*KNOWN, "KUCHING TIMBER S/B"]
    assert facts.name_agrees("IBG TIMBER", "Kuching Timber Sdn Bhd", known, 1)


def test_the_number_of_shared_words_is_a_setting():
    assert facts.name_agrees("LIAN HARDWARE", "Lian Hardware Enterprise", KNOWN, 2)
    assert not facts.name_agrees("LIAN", "Lian Hardware Enterprise", KNOWN, 2)
    assert not facts.name_agrees("LIAN HARDWARE", "Lian Hardware Enterprise", KNOWN, None)


def test_a_line_that_names_another_party():
    assert facts.names_another("TIMBER FOR LIAN", "Kuching Timber Sdn Bhd", KNOWN)
    assert not facts.names_another("KUCHING TIMBER AUGUST", "Kuching Timber Sdn Bhd", KNOWN)


def _match(line_id, description, party, by_person=True):
    return {"line_id": line_id, "description": description, "party": party, "by_person": by_person}


def test_memory_counts_only_what_a_person_matched():
    party, line = "Lian Hardware Enterprise", "GIRO XYZSTORE 88"
    one = [_match(1, "GIRO XYZSTORE 12", party)]
    assert facts.remembered(line, party, one, KNOWN, 1)
    assert not facts.remembered(line, party, [_match(1, "GIRO XYZSTORE 12", party, by_person=False)], KNOWN, 1)
    assert not facts.remembered(line, party, one, KNOWN, 2)
    assert facts.remembered(line, party, [*one, _match(2, "XYZSTORE", party)], KNOWN, 2)
    assert not facts.remembered(line, party, [*one, _match(1, "XYZSTORE", party)], KNOWN, 2)  # one line, twice
    assert not facts.remembered(line, party, one, KNOWN, None)


@pytest.mark.parametrize("by_person", [True, False])
def test_a_word_matched_to_two_parties_is_no_memory(by_person):
    party = "Lian Hardware Enterprise"
    history = [_match(1, "XYZSTORE", party), _match(2, "XYZSTORE", "Kuching Timber Sdn Bhd", by_person)]
    assert not facts.remembered("XYZSTORE", party, history, KNOWN, 1)


def test_a_place_or_a_bank_word_is_no_memory():
    party = "Lian Hardware Enterprise"
    assert not facts.remembered("GIRO KUCHING", party, [_match(1, "GIRO KUCHING", party)], KNOWN, 1)


# ------------------------------------------------------------------------------------------------ sums and numbers

@pytest.mark.parametrize("amounts, answer", [
    (["60.00", "40.00"], True), (["50.00", "30.00", "20.00"], True), (["60.00", "39.99"], False),
    (["100.00"], False), (["60.00"], False), ([], False), (["50.00", "50.00"], True),
])
def test_two_or_more_amounts_that_add_up_exactly(amounts, answer):
    assert facts.adds_up([Decimal(a) for a in amounts], Decimal("100.00")) is answer


def test_a_search_too_large_to_finish_is_not_an_answer():
    amounts = [Decimal(2 ** n) / 100 for n in range(12)]
    assert facts.adds_up(amounts, Decimal("999.99"), limit=50) is None


@pytest.mark.parametrize("text, number, names", [
    ("INV-1002 PAYMENT", "INV-1002", True), ("PAY INV1002", "INV-1002", True), ("DUITNOW 1002", "INV-1002", True),
    ("INV 2026/0045", "INV-2026-0045", True), ("AUG 2026", "INV-2026-0045", False), ("REF 1003", "INV-1002", False),
    ("", "INV-1002", False), ("ANYTHING", None, False),
])
def test_a_document_number_in_a_line(text, number, names):
    assert facts.names_number(text, facts.number_marks(number)) is names


# ------------------------------------------------------------------------------------------------ the replay's scorer

@pytest.mark.parametrize("answer, confirmed, result", [
    ({"A": "100.00"}, {"A": "100.00"}, "correct"),
    ({"A": "60.00", "B": "40.00"}, {"A": "100.00"}, "wrong"),  # part of the answer
    ({"A": "100.00"}, {"B": "100.00"}, "wrong"),
    ({"A": "99.00"}, {"A": "100.00"}, "wrong"),  # the right document, the wrong amount
    ({}, {"A": "100.00"}, "wrong"),  # a line with no document
    ({"A": "100.00"}, {}, "left"),
    ({}, {}, "left"),
])
def test_the_replay_counts_only_the_whole_answer_as_correct(answer, confirmed, result):
    from evaluation.agents.bank_match_replay import score
    counts = score({"L1": {k: Decimal(v) for k, v in answer.items()}},
                   {"L1": {k: Decimal(v) for k, v in confirmed.items()}} if confirmed else {})
    assert (counts["correct"], counts["wrong"]) == (int(result == "correct"), int(result == "wrong"))
    assert counts["lines"] == 1 and counts["withDocuments"] == int(bool(answer))


def test_the_replay_refuses_a_database_that_is_not_on_this_machine():
    from evaluation.agents.bank_match_replay import main
    from evaluation.agents.runner import ReplayError
    with pytest.raises(ReplayError):
        main(["--admin-url", "postgresql://user@db.example.test/books"])
