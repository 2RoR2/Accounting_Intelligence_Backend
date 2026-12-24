"""FIXES-17A2 item 8: a lane goes live only on this company's own evidence, and one disagreement is enough to refuse.

Runs against a disposable loopback PostgreSQL (TEST_DATABASE_URL). Synthetic data; a lane is live only inside a test.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import json
import threading
import time
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import evidence, policy, policy_store
from services.agents import lanes as lane_registry
from services.agents.jobs import outcomes
from services.agents.policy_store import PolicyRefusal
from services.agents.principals import ensure_agent_users
from services.routes.agents import policy as policy_routes
from tests.integration import test_agent_outcomes_postgres as seen
from tests.integration.lane_evidence import stored
from tests.integration.test_agent_outcomes_postgres import world  # noqa: F401  (pytest fixture)
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    company,
    database,
    insert_document,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
UNIQUE, CLOSE = "bank.match.unique", "close.step_proven"
PREPARE, KNOWN = "bill.prepare", "bill.known_supplier"
NOTE = "The supplier's name was read wrongly; the reader is fixed."


def switch(world, mode, lane=UNIQUE, *, note=None):
    with world.connect() as db:
        settings = policy_store.snapshot(db, world.tenant)["settings"]
        figures = policy.lane_figures(lane_registry.registry()[lane], settings)
        saved = policy_store.set_lane(db, world.users["admin"], world.tenant, lane, mode, note=note,
                                      confirm=figures if mode == "live" else None)
    if mode == "shadow":
        time.sleep(0.3)  # Docker's clock was seen to step back 0.1 s here: what is written next is after the start
    return saved


def audited(world):
    """The audit row of the last switch."""
    with world.connect() as db:
        return json.loads(db.execute("SELECT details FROM audit_logs WHERE action='agent_policy.lane_set' "
                                     "ORDER BY created_at DESC LIMIT 1").fetchone()["details"])


def lane_of(world, lane=UNIQUE):
    with world.connect() as db:
        return next(item for item in policy_store.view(db, world.tenant)["lanes"] if item["name"] == lane)


def refused(world, why, lane=UNIQUE):
    before = lane_of(world, lane)
    with pytest.raises(PolicyRefusal) as caught:
        switch(world, "live", lane)
    assert (caught.value.status, caught.value.code, caught.value.why) == (409, "AGENT_POLICY_EVIDENCE", f"evidence:{why}")
    after = lane_of(world, lane)
    assert after["mode"] == before["mode"] != "live"
    assert (after["evidence"]["ready"], after["evidence"]["message"]) == (False, caught.value.message)


def add(world, agreed=0, wrong=0, kind="live", lane=UNIQUE):
    with world.connect() as db:
        stored(db, world.agents["bills" if lane.startswith("bill.") else "bank"], lane, agreed, wrong, kind)


def matched(world, amount="210.00"):
    """A proposal of the lane that a person then confirmed as proposed. Returns the line and the record."""
    record = seen._record(world, amount, "Synthetic Freight Sdn Bhd", None)
    line = seen._bank_line(world, amount)
    seen._propose_line(world, line, record)
    seen._confirm(world, line, record)
    return line, record


def undo_match(world, line):
    with world.connect() as db:
        candidate = db.execute("SELECT id FROM reconciliation_candidates WHERE bank_transaction_id=%s", (line,)).fetchone()
        db.execute("""INSERT INTO reconciliation_decisions(tenant_id,candidate_id,decision,reviewer_id,reason,expected_revision)
            VALUES (%s,%s,'reversed',%s,'SAMPLE',1)""", (world.tenant, candidate["id"], world.users["admin"]["id"]))


# ------------------------------------------------------------------------------------------------ the count

def test_fifty_checked_items_and_no_disagreement_let_a_lane_go_live(world):
    switch(world, "shadow")
    add(world, agreed=49)
    refused(world, "too_few_checked")
    assert lane_of(world)["evidence"]["missing"] == 1
    add(world, agreed=1)
    assert lane_of(world)["evidence"]["ready"] is True
    switch(world, "live")
    with world.connect() as db:
        entry = policy_store.snapshot(db, world.tenant)["lanes"][UNIQUE]
    assert entry["evidence"] == audited(world)["evidence"] == {"kind": "live", "checked": 50, "needed": 50}


def test_one_disagreement_refuses_however_many_agree(world):
    switch(world, "shadow")
    add(world, agreed=120, wrong=1)
    refused(world, "disagreement")


def test_a_lane_no_outcome_rule_judges_cannot_go_live(world):
    refused(world, "no_outcome_rule", CLOSE)
    switch(world, "shadow", CLOSE)
    switch(world, "off", CLOSE)


def test_small_receipts_need_a_hundred(world, monkeypatch):
    monkeypatch.setitem(outcomes.LANE_RULES, "receipt.small", outcomes.BANK_RULE)
    add(world, agreed=99, lane="receipt.small")
    with world.connect() as db:
        assert evidence.read(db, world.tenant, "receipt.small", {}, in_use=[]).missing == 1


# ------------------------------------------------------------------------------------------------ whose evidence

def test_replay_never_counts_for_a_real_company(world):
    switch(world, "shadow")
    add(world, agreed=60, kind="replay")
    refused(world, "too_few_checked")
    assert lane_of(world)["evidence"]["checked"] == 0
    add(world, agreed=50)
    switch(world, "live")


def test_a_demo_company_goes_live_on_replay_and_it_says_so(world):
    with world.connect() as db:
        document = insert_document(db, world.users["accountant"], kind="bill", category="accounts_payable")
        db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only',%s)""", (document, Jsonb({"mode": "company_pack_fixture"})))
    switch(world, "shadow")
    add(world, agreed=60)
    refused(world, "too_few_checked")
    add(world, agreed=50, kind="replay")
    switch(world, "live")
    assert lane_of(world)["evidence"]["kind"] == "replay"
    with world.connect() as db:
        assert policy_store.snapshot(db, world.tenant)["lanes"][UNIQUE]["evidence"]["kind"] == "replay"
    assert audited(world)["evidence"]["kind"] == "replay"


def test_another_companys_outcomes_do_not_count(world):
    with world.connect() as db:
        other = db.execute("INSERT INTO tenants(name,registration_number,admin_email) VALUES (%s,%s,%s) RETURNING id",
                           ("SAMPLE Other Sdn Bhd", uuid4().hex, "other@example.test")).fetchone()["id"]
        stored(db, ensure_agent_users(db, other)["bank"], UNIQUE, 50, 1)
    switch(world, "shadow")
    assert lane_of(world)["evidence"]["checked"] == lane_of(world)["evidence"]["disagreements"] == 0
    refused(world, "too_few_checked")


# ------------------------------------------------------------------------------------------------ disagreements

def test_a_decision_of_today_refuses_before_the_nightly_job_has_read_it(world):
    switch(world, "shadow")
    add(world, agreed=50)
    line = seen._bank_line(world, "75.00")
    seen._propose_line(world, line, seen._record(world, "75.00", "Alpha", None))
    seen._confirm(world, line, seen._record(world, "75.00", "Beta", None))
    before = len(seen._events(world))
    with pytest.raises(PolicyRefusal) as caught:
        switch(world, "live")
    assert caught.value.why == "evidence:disagreement"
    assert len(seen._events(world)) == before  # the check writes nothing


def test_a_disagreement_being_recorded_is_waited_for(world):
    """The nightly job has written a disagreement and not committed when the admin switches the lane live."""
    switch(world, "shadow")
    add(world, agreed=50)
    answers = []

    def admin():
        try:
            answers.append(switch(world, "live"))
        except PolicyRefusal as refusal:
            answers.append(refusal.why)
    with world.connect() as job:
        evidence.lock(job, world.tenant)
        stored(job, world.agents["bank"], UNIQUE, 0, 1)
        thread = threading.Thread(target=admin)
        thread.start()
        time.sleep(1)
        assert answers == []
        job.commit()
        thread.join(20)
    assert answers == ["evidence:disagreement"]


def test_a_match_undone_after_it_was_counted_is_a_disagreement(world):
    switch(world, "shadow")
    add(world, agreed=50)
    line, _record = matched(world)
    seen._run(world)
    assert lane_of(world)["evidence"]["checked"] == 51 and lane_of(world)["evidence"]["ready"]
    undo_match(world, line)
    refused(world, "disagreement")


def test_a_bill_reversed_after_it_was_counted_is_a_disagreement(world):
    switch(world, "shadow", PREPARE)
    vendor = seen._vendor(world, "Alpha Supply Sdn Bhd")
    bill = seen._bill(world, vendor, "Alpha Supply Sdn Bhd", lane=True)
    seen._run(world)
    found = lane_of(world, PREPARE)["evidence"]
    assert (found["checked"], found["disagreements"]) == (1, 0)
    with world.connect() as db:
        journal = db.execute("SELECT id FROM journal_headers WHERE source_type='document' AND source_id=%s",
                             (bill.document,)).fetchone()["id"]
    ok(world.request("POST", f"/api/ledger/journals/{journal}/reverse"), 201)
    refused(world, "disagreement", PREPARE)


def test_work_the_live_lane_did_and_a_person_undid_is_a_disagreement(world):
    from services.agents import ledger
    switch(world, "shadow")
    add(world, agreed=50)
    switch(world, "live")
    record, line = seen._record(world, "88.00", "Alpha", None), seen._bank_line(world, "88.00")
    with world.connect() as db:
        candidate = db.execute("""INSERT INTO reconciliation_candidates(tenant_id,bank_transaction_id,record_id,proposed_by)
            VALUES (%s,%s,%s,'rules') RETURNING id""", (world.tenant, line, record)).fetchone()["id"]
        row = ledger.append_action(db, world.agents["bank"], action=outcomes.BANK_ACTION, effect_class="status",
                                   tier="tier1", lane=UNIQUE, subject=("reconciliation_candidate", str(candidate)))
        ledger.append_event(db, world.agents["bank"], action_id=row["id"], event_type="executed")
        db.execute("""INSERT INTO reconciliation_decisions(tenant_id,candidate_id,decision,reviewer_id,expected_revision)
            VALUES (%s,%s,'confirmed',%s,1)""", (world.tenant, candidate, world.agents["bank"]["id"]))
    assert lane_of(world)["evidence"]["disagreements"] == 0
    undo_match(world, line)
    switch(world, "shadow")
    refused(world, "disagreement")


# ------------------------------------------------------------------------------------------------ a new reader

OLD, NEW = "old-reader/1", "new-reader/2"


def read_by(world, reader):
    """A document that this reader read, so the reader is in use. Returns the document."""
    with world.connect() as db:
        document = insert_document(db, world.users["accountant"], kind="bill", category="accounts_payable")
        extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only','{}') RETURNING id""", (document,)).fetchone()["id"]
        db.execute("""INSERT INTO field_predictions(document_id,extraction_id,field_key,field_label,extraction_state,model_version)
            VALUES (%s,%s,'total','Total','resolved',%s)""", (document, extraction, reader))
    return document


def drop_out(world, document):
    with world.connect() as db:
        db.execute("UPDATE documents SET excluded_at=now(),excluded_reason='SAMPLE' WHERE id=%s", (document,))


def entry_of(world, lane):
    with world.connect() as db:
        return policy_store.snapshot(db, world.tenant)["lanes"][lane]


@pytest.fixture(params=[PREPARE, KNOWN])
def proven_lane(world, request):
    """A bill lane in shadow with enough evidence, all from the old reader."""
    world.old = read_by(world, OLD)
    switch(world, "shadow", request.param)
    add(world, agreed=50, lane=request.param)
    return request.param


def test_a_new_reader_has_no_evidence_until_a_new_count(world, proven_lane):
    assert lane_of(world, proven_lane)["evidence"]["ready"] is True
    read_by(world, NEW)
    refused(world, "new_reader", proven_lane)
    assert NEW in lane_of(world, proven_lane)["evidence"]["message"]
    switch(world, "off", proven_lane)
    refused(world, "new_reader", proven_lane)  # off alone changes nothing
    switch(world, "shadow", proven_lane)
    refused(world, "too_few_checked", proven_lane)
    add(world, agreed=50, lane=proven_lane)
    switch(world, "live", proven_lane)
    assert entry_of(world, proven_lane)["readers"] == [NEW, OLD]


def test_a_live_lane_is_not_confirmed_again_with_a_new_reader(world, proven_lane):
    switch(world, "live", proven_lane)
    read_by(world, NEW)
    with pytest.raises(PolicyRefusal) as caught:
        switch(world, "live", proven_lane)
    assert (caught.value.code, caught.value.why) == ("AGENT_POLICY_EVIDENCE", "evidence:new_reader")
    found = lane_of(world, proven_lane)["evidence"]
    assert (found["why"], found["message"]) == ("new_reader", caught.value.message)
    assert entry_of(world, proven_lane)["readers"] == [OLD]  # so what the new reader read stays with people


def test_live_to_shadow_does_not_take_the_new_reader_into_the_old_count(world, proven_lane):
    switch(world, "live", proven_lane)
    read_by(world, NEW)
    add(world, wrong=1, lane=proven_lane)
    switch(world, "shadow", proven_lane)
    assert entry_of(world, proven_lane)["readers"] == [OLD]
    refused(world, "disagreement", proven_lane)
    switch(world, "off", proven_lane)
    with pytest.raises(PolicyRefusal) as caught:
        switch(world, "shadow", proven_lane)
    assert caught.value.code == "AGENT_POLICY_NOTE_REQUIRED"
    switch(world, "shadow", proven_lane, note=NOTE)
    assert lane_of(world, proven_lane)["evidence"]["earlierDisagreements"] == 1
    assert entry_of(world, proven_lane)["readers"] == [NEW, OLD]


def test_live_shadow_live_is_refused_with_a_new_reader(world, proven_lane):
    switch(world, "live", proven_lane)
    read_by(world, NEW)
    switch(world, "shadow", proven_lane)
    refused(world, "new_reader", proven_lane)


def test_a_reader_that_dropped_out_is_no_reason_to_refuse_and_may_return(world, proven_lane):
    read_by(world, "other-reader/1")
    switch(world, "off", proven_lane)
    switch(world, "shadow", proven_lane)
    add(world, agreed=50, lane=proven_lane)
    drop_out(world, world.old)
    switch(world, "live", proven_lane)
    assert entry_of(world, proven_lane)["readers"] == ["other-reader/1"]
    read_by(world, OLD)
    switch(world, "live", proven_lane)  # confirmed again: the count has evidence for it
    assert entry_of(world, proven_lane)["readers"] == [OLD, "other-reader/1"]


def test_an_entry_from_before_the_rule_uses_the_readers_it_was_switched_to_shadow_with(world, proven_lane):
    with world.connect() as db:
        _row, settings, lanes = policy_store._company_state(db, world.tenant)
        old = {key: value for key, value in lanes[proven_lane].items() if key != "evidenceReaders"}
        policy_store._insert_company(db, world.users["admin"], world.tenant, _row["version"] + 1, settings,
                                     {**lanes, proven_lane: old}, None)
    assert lane_of(world, proven_lane)["evidence"]["ready"] is True
    read_by(world, NEW)
    refused(world, "new_reader", proven_lane)


def test_a_new_reader_changes_nothing_for_a_bank_lane(world):
    read_by(world, OLD)
    switch(world, "shadow")
    add(world, agreed=50)
    read_by(world, NEW)
    switch(world, "live")
    read_by(world, "newest-reader/3")
    switch(world, "live")
    switch(world, "shadow")
    assert lane_of(world)["evidence"]["ready"] is True
    assert entry_of(world, UNIQUE)["readers"] == [NEW, "newest-reader/3", OLD]


# ------------------------------------------------------------------------------------------------ stops and restarts

def test_off_and_shadow_always_work_and_shadow_from_live_keeps_the_count(world):
    switch(world, "shadow")
    add(world, agreed=50)
    switch(world, "live")
    add(world, wrong=1)
    switch(world, "shadow")  # no note, whatever the count says
    found = lane_of(world)["evidence"]
    assert (found["checked"], found["disagreements"], found["earlierDisagreements"]) == (51, 1, 0)
    refused(world, "disagreement")
    switch(world, "off")
    refused(world, "disagreement")  # off alone clears nothing


def test_a_new_count_after_a_disagreement_needs_a_note_and_keeps_the_old_number(world):
    switch(world, "shadow")
    add(world, agreed=50, wrong=1)
    switch(world, "off")
    with pytest.raises(PolicyRefusal) as caught:
        switch(world, "shadow")
    assert (caught.value.status, caught.value.code) == (422, "AGENT_POLICY_NOTE_REQUIRED")
    switch(world, "shadow", note=NOTE)
    found = lane_of(world)["evidence"]
    assert (found["checked"], found["disagreements"], found["earlierDisagreements"]) == (0, 0, 1)
    assert found["restarted"] == f"Restarted on {found['since'][:10]}, 1 earlier disagreement"
    assert found["restartNote"] == NOTE
    add(world, agreed=50)
    switch(world, "live")
    found = lane_of(world)["evidence"]
    assert (found["ready"], found["earlierDisagreements"], found["restartNote"]) == (True, 1, NOTE)
    switch(world, "off")
    switch(world, "shadow")  # nothing disagreed in this count: no note needed, and the old number is still shown
    assert lane_of(world)["evidence"]["earlierDisagreements"] == 1
    report = ok(world.request("GET", seen.REPORT, "accountant"))
    assert next(item for item in report["live"]["lanes"] if item["lane"] == UNIQUE)["wouldBeAutomaticErrors"] == 1


def test_a_proposal_from_before_the_shadow_start_does_not_count_whenever_it_is_decided(world):
    record, line = seen._record(world, "64.00", "Alpha", None), seen._bank_line(world, "64.00")
    seen._propose_line(world, line, record)
    matched(world, "65.00")
    seen._run(world)
    switch(world, "shadow")
    seen._confirm(world, line, record)
    seen._run(world)
    assert lane_of(world)["evidence"]["checked"] == 0


def test_a_lower_figure_saves_with_a_disagreement_and_the_lane_stays_off(world):
    switch(world, "shadow")
    add(world, agreed=50)
    switch(world, "live")
    assert lane_of(world)["on"] is True
    add(world, wrong=1)
    with world.connect() as db:
        policy_store.save_settings(db, world.users["admin"], world.tenant, {"dailyCapItems": 5}, note="lower")
    found = lane_of(world)
    assert (found["on"], found["why"], found["figures"]["dailyCapItems"]) == (False, "unconfirmed", 5)
    with pytest.raises(PolicyRefusal) as caught:
        switch(world, "live")
    assert caught.value.code == "AGENT_POLICY_EVIDENCE"
    switch(world, "off")


def test_the_route_answers_with_the_reason_and_the_request_id(world, monkeypatch):
    monkeypatch.setattr(policy_routes, "connect", world.connect)
    figures = lane_of(world)["figures"]
    answer = world.request("PUT", f"/api/agents/policy/lanes/{UNIQUE}", json={"mode": "live", "confirm": figures})
    seen._code(answer, 409, "AGENT_POLICY_EVIDENCE")
