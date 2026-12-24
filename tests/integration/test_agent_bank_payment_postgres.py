"""AG-26: the Bank agent posts the payment of a confirmed match, inside a live ``bank.payment`` lane, against
PostgreSQL (docs/specs/AG-26.md, commit 5).

The payment has already left the bank: the agent records its journal and never starts one. The books are the D5-D7
fixtures' (one company, synthetic documents, August 2026 open). The lanes are the shipped ones plus one test lane that
matches, so that two sources can be told apart; they are switched on only inside these tests.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import hashlib
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import dispatcher, ledger, policy, policy_store, runner
from services.agents import lanes as lane_registry
from services.agents.facts import bank_payments as facts
from services.agents.jobs import outcomes
from services.agents.lanes import Lane
from services.agents.playbooks import bank_payments as playbook
from services.agents.principals import ensure_agent_users
from services.routes.agents import platform_hold, shadow
from services.routes.agents import policy as policy_routes
from services.routes.bank import routes as bank
from services.routes.bank.routes import BankMatchDecisionInput
from services.routes.erp import posting
from tests.integration.lane_evidence import proven
from tests.integration.test_agent_bank_match_postgres import admin_url  # noqa: F401  (a pytest fixture)
from tests.integration.test_agent_batches_postgres import clock  # noqa: F401  (a pytest fixture)
from tests.integration.test_agent_stop_races_postgres import _beside
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    BANK,
    CLOSED,
    DAY,
    SCANNED,
    company,
    database,
    insert_bank_line,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults

LANE, ACTION = "bank.payment", "bank.post_matched_payment"
REFERENCE, OTHER = "bank.match.reference", "bank.match.ag26_test"
CANDIDATES, DECISIONS = "/api/bank/reconciliation/candidates", "/api/bank/reconciliation/decisions"


# ------------------------------------------------------------------------------------------------ the books

@pytest.fixture
def books(company, monkeypatch):
    connect, tenant, users, accounts, request = company
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setenv("QUEUE_TENANT_ID", str(tenant))  # the dispatcher takes this company's jobs only
    for module in (playbook, outcomes):
        monkeypatch.setattr(module, "_connect", connect)
    for module in (policy_routes, shadow):
        monkeypatch.setattr(module, "connect", connect)
    shipped = lane_registry.registry()
    other = Lane(OTHER, "bank.confirm_match", "tier1", description="AG-26 test lane")
    monkeypatch.setattr(lane_registry, "_registry", {**shipped, OTHER: other})
    with connect() as db:
        agents = ensure_agent_users(db, tenant)
        vendor = db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,'Alpha Supplies') RETURNING id",
                            (tenant,)).fetchone()["id"]
        second = db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
            VALUES (%s,'Farid Ismail',%s,'local_admin','active') RETURNING *""",
                            (tenant, f"{uuid4().hex}@example.test")).fetchone()
    return SimpleNamespace(connect=connect, tenant=tenant, users=users, accounts=accounts, request=request,
                           company=company, agents=agents, vendor=vendor, owner=second)


def switch(books, lane=LANE, mode="live"):
    with books.connect() as db, proven():
        figures = policy.lane_figures(lane_registry.registry()[lane], policy_store.snapshot(db, books.tenant)["settings"])
        policy_store.set_lane(db, books.owner, books.tenant, lane, mode, confirm=figures if mode == "live" else None)


def a_bill(books, total="100.00", *, posted=True, **changes):
    """An approved supplier bill of the company, posted to the ledger unless said otherwise. Returns its record."""
    with books.connect() as db:
        record = insert_record(db, books.users, total=total, vendor_id=books.vendor, supplier_name="Alpha Supplies",
                               **changes)
    if posted:
        preview = ok(books.request("GET", f"{SCANNED}/{record}/post-preview"))
        ok(books.request("POST", f"{SCANNED}/{record}/post", json={"expectedPlanHash": preview["planHash"]}))
    return record


def a_line(books, amount="100.00", **changes):
    return insert_bank_line(books.company, amount=amount, **changes)


def a_candidate(books, line, record):
    ok(books.request("POST", CANDIDATES, "accountant",
                     json={"bankTransactionId": line, "recordId": record, "reasonCodes": ["EXACT_AMOUNT"]}), 201)
    found = ok(books.request("GET", f"{BANK}/{line}"))["candidates"]
    return next(item for item in found if item["recordId"] == record)


def decide(books, candidate, decision="confirmed", actor="accountant", status=201, **extra):
    return ok(books.request("POST", DECISIONS, actor, json={
        "candidateId": candidate["id"], "decision": decision, "expectedRevision": candidate["revision"], **extra}), status)


def matched(books, amount="100.00", *, bill=None, **line):
    """A bank line a person matched to a bill of the same amount."""
    record = bill or a_bill(books, amount)
    line = a_line(books, amount, **line)
    candidate = a_candidate(books, line, record)
    decide(books, candidate)
    return SimpleNamespace(line=line, record=record, candidate=candidate)


def agent_matched(books, amount="100.00", lane=REFERENCE):
    """A bank line the Bank agent matched, live, inside a match lane."""
    record, line = a_bill(books, amount), a_line(books, amount)
    candidate = a_candidate(books, line, record)
    confirm_as_agent(books, candidate, lane)
    return SimpleNamespace(line=line, record=record, candidate=candidate)


def confirm_as_agent(books, candidate, lane=REFERENCE):
    from services.agents.registry import default_registry
    action = default_registry().action("bank.confirm_match")
    args = action.args.model_validate({"candidateId": candidate["id"], "expectedRevision": candidate["revision"]})
    with books.connect() as db:
        snap = policy_store.snapshot(db, books.tenant)
        proposal, plan_hash = action.plan(db, books.agents["bank"], args)
        row = ledger.append_action(
            db, books.agents["bank"], action=action.name, effect_class="status", tier="tier1", mode="live",
            subject=("reconciliation_candidate", candidate["id"]), arguments=args.model_dump(mode="json"),
            proposal=proposal, plan_hash=plan_hash, lane=lane, lane_owner_id=books.owner["id"],
            policy={"id": snap["id"], "version": snap["version"]})
        done = runner.execute_as_agent(db, books.agents["bank"], row["id"])
    assert done.status == "executed", done.event


def evidence(books, lane=REFERENCE, *, agreed=50, wrong=0, kind="live"):
    """Outcomes of the lane's shadow proposals, as the nightly job records them."""
    with books.connect() as db:
        for n in range(agreed + wrong):
            row = ledger.append_action(db, books.agents["bank"], action="bank.confirm_match", effect_class="status",
                                       tier="tier3", mode="shadow", subject=("bank_transaction", str(uuid4())))
            ledger.append_event(db, ledger.system_actor(books.tenant), action_id=row["id"], event_type=outcomes.EVENT,
                                detail={"counted": True, "agreed": n < agreed, "evidence": kind,
                                        "wouldBeAutomatic": True, "lanes": {lane: "tier1"}})


def proven_source(books, lane=REFERENCE):
    evidence(books, lane)
    switch(books, lane)


def jobs(books, status="queued"):
    with books.connect() as db:
        return db.execute("SELECT * FROM agent_jobs WHERE tenant_id=%s AND job_type=%s AND status=%s ORDER BY created_at",
                          (books.tenant, playbook.JOB_TYPE, status)).fetchall()


def work(books):
    """Run every waiting payment job through the dispatcher."""
    handlers = {playbook.JOB_TYPE: dispatcher.Handler(playbook.JOB_TYPE, playbook.AGENT, playbook.run, None,
                                                      playbook.__name__)}
    done = []
    while (job := dispatcher.run_one(handlers, connect=books.connect)) is not None:
        assert job["outcome"] == "succeeded", job
        done.append(job)
    return done


def again(books, line):
    """The same question asked once more, as a repeated job does."""
    return playbook.run({"id": None, "tenant_id": books.tenant, "subject_type": "bank_transaction", "subject_id": line})


def rows(books, line=None, mode=None):
    with books.connect() as db:
        return [dict(row) for row in db.execute("""SELECT a.*, (SELECT array_agg(e.event_type ORDER BY e.seq)
                FROM agent_action_events e WHERE e.action_id=a.id) AS events
            FROM agent_actions a WHERE a.tenant_id=%s AND a.action=%s AND (%s::text IS NULL OR a.subject_id=%s)
              AND (%s::text IS NULL OR a.mode=%s) ORDER BY a.seq""",
                                                (books.tenant, ACTION, line, line, mode, mode)).fetchall()]


def payments(books, line=None):
    with books.connect() as db:
        return [dict(row) for row in db.execute("""SELECT j.id,j.status,j.posted_by,s.source_id::text AS line
            FROM journal_headers j JOIN settlements s ON s.id=j.source_id AND s.tenant_id=j.tenant_id
            WHERE j.tenant_id=%s AND j.source_type='settlement' AND (%s::text IS NULL OR s.source_id::text=%s)
            ORDER BY j.created_at""", (books.tenant, line, line)).fetchall()]


def only(found):
    assert len(found) == 1, found
    return found[0]


def proposal_for_a_person(books, line, *codes):
    """One live tier 3 proposal, nothing posted, with these reasons in its evidence."""
    row = only(rows(books, line))
    assert (row["mode"], row["tier"], row["lane"], row["events"]) == ("live", "tier3", None, None)
    assert payments(books, line) == []
    for code in codes:
        assert code in row["evidence"]["why"], row["evidence"]
    return row


def approve(books, row, person=None):
    with books.connect() as db:
        return runner.decide(db, person or books.owner, row["id"], "approved")


def waits(books, pid, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with books.connect() as db:
            if db.execute("SELECT 1 FROM pg_locks WHERE pid=%s AND NOT granted", (pid,)).fetchone():
                return
        time.sleep(0.02)
    raise AssertionError("the other connection never waited for a lock")


def somebody_waits(books, timeout=10.0):
    """Until any backend of this database waits for a lock (the route's own connection has no handle here)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with books.connect() as db:
            if db.execute("""SELECT 1 FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid
                    WHERE a.datname=current_database() AND NOT l.granted""").fetchone():
                return
        time.sleep(0.02)
    raise AssertionError("nobody waited for a lock")


def journal_of(books, record):
    with books.connect() as db:
        return str(db.execute("""SELECT j.id FROM journal_headers j JOIN standardised_records r
            ON r.document_id=j.source_id AND r.tenant_id=j.tenant_id
            WHERE r.id=%s AND j.source_type='document' AND j.status='posted'""", (record,)).fetchone()["id"])


# ------------------------------------------------------------------------------------------------ posted once

def test_a_confirmed_match_is_posted_once_by_the_bank_agent(books):
    switch(books)
    item = matched(books)
    job = only(work(books))
    assert (job["subject_id"], job["agent_key"]) == (item.line, "bank")
    journal = only(payments(books, item.line))
    row = only(rows(books, item.line))
    assert (journal["status"], journal["posted_by"]) == ("posted", books.agents["bank"]["id"])
    assert (row["mode"], row["tier"], row["lane"], row["lane_owner_id"]) == ("live", "tier2", LANE, books.owner["id"])
    assert row["events"] == ["executed"] and row["run_id"]
    with books.connect() as db:
        lines = db.execute("""SELECT a.code,l.debit,l.credit FROM journal_lines l JOIN ledger_accounts a ON a.id=l.account_id
            WHERE l.journal_id=%s ORDER BY l.line_number""", (journal["id"],)).fetchall()
        audit = db.execute("SELECT details FROM audit_logs WHERE action='ledger.supplier_payment_posted' AND resource=%s",
                           (str(journal["id"]),)).fetchone()["details"]
        assert all(report.ok for report in ledger.verify_company(db, books.tenant))
    assert [tuple(line.values()) for line in lines] == [("2000", Decimal("100.00"), 0), ("1010", 0, Decimal("100.00"))]
    assert "owned by Farid Ismail" in audit and LANE in audit
    # The same job, and the same question again: nothing more.
    again(books, item.line)
    assert len(payments(books)) == len(rows(books)) == 1


@pytest.mark.parametrize("missing", ["lane", "switch", "agent"])
def test_without_the_lane_the_switch_or_the_agent_nothing_is_written(books, monkeypatch, missing):
    if missing != "lane":
        switch(books)
    if missing == "switch":
        monkeypatch.setenv("AGENTS", "off")
    if missing == "agent":
        with books.connect() as db:
            db.execute("UPDATE users SET status='disabled' WHERE id=%s", (books.agents["bank"]["id"],))
    item = matched(books)
    assert len(jobs(books)) == (1 if missing == "lane" else 0)
    work(books)
    again(books, item.line)
    assert rows(books) == payments(books) == []


def test_in_shadow_one_row_is_stored_and_nothing_else(books):
    switch(books, mode="shadow")
    item = matched(books)
    work(books)
    again(books, item.line)
    row = only(rows(books))
    assert (row["mode"], row["tier"], row["lane"]) == ("shadow", "tier3", None)
    assert row["reasons"][-1] == "shadow:bank.payment" and row["evidence"]["why"] == []
    assert payments(books) == []
    with pytest.raises(runner.RunnerRefusal) as refused:
        approve(books, row)
    assert refused.value.code == "AGENT_ACTION_SHADOW"


def test_a_match_posted_with_its_payment_asks_for_no_job(books):
    switch(books)
    record, line = a_bill(books), a_line(books)
    decide(books, a_candidate(books, line, record), actor="admin", postPayment=True)
    assert jobs(books) == [] and only(payments(books))["posted_by"] == books.users["admin"]["id"]


# ------------------------------------------------------------------------------------------------ partial, split, many

def match_many(books, line, *allocations, expected="0.00"):
    return ok(books.request("POST", f"{BANK}/{line}/match-many", "accountant", json={
        "allocations": [{"recordId": record, "amount": amount} for record, amount in allocations],
        "expectedAllocated": expected}), 201)


def _partial(books):
    line = a_line(books, "40.00")
    match_many(books, line, (a_bill(books), "40.00"))
    return line, "partial"


def _split(books):
    line = a_line(books, "150.00")
    match_many(books, line, (a_bill(books), "100.00"), (a_bill(books, "50.00"), "50.00"))
    return line, "split"


def _many_to_one(books):
    bill = a_bill(books)
    match_many(books, a_line(books, "40.00"), (bill, "40.00"))
    with books.connect() as db:  # only the second line's job matters here
        db.execute("UPDATE agent_jobs SET status='cancelled' WHERE tenant_id=%s", (books.tenant,))
    line = a_line(books, "60.00")
    match_many(books, line, (bill, "60.00"))
    return line, "many_to_one"


@pytest.mark.parametrize("settle", [_partial, _split, _many_to_one])
def test_a_partial_split_or_many_to_one_payment_waits_for_a_local_admin(books, settle):
    switch(books)
    line, code = settle(books)
    work(books)
    row = proposal_for_a_person(books, line, code)
    with pytest.raises(runner.RunnerRefusal) as refused:
        approve(books, row, books.users["accountant"])
    assert refused.value.status == 403 and payments(books, line) == []
    assert approve(books, row).status == "executed"
    assert only(payments(books, line))["posted_by"] == books.owner["id"]


# ------------------------------------------------------------------------------------------------ every other fact

def _sql(statement, *names):
    def change(books, item):
        with books.connect() as db:
            db.execute(statement, [getattr(item, name, None) or getattr(books, name) for name in names])
    return change


def _flag(books, item):
    with books.connect() as db:
        db.execute("""UPDATE bank_transaction_anomalies SET status='anomaly',is_anomaly=true
            WHERE bank_transaction_id=%s AND detector_version=%s""", (item.line, bank.BANK_ANOMALY_DETECTOR_VERSION))


def _two_people(books, item):
    with books.connect() as db:
        policy_store.set_two_people(db, books.owner, books.tenant, "100.00")


def _reverse_bill(books, item):
    ok(books.request("POST", f"/api/ledger/journals/{journal_of(books, item.record)}/reverse", json={}), 201)


@pytest.mark.parametrize("change, code, reason", [
    (_flag, "flagged", "failed:payment_line_not_flagged"),
    (_two_people, None, policy.CEILING_TWO_PEOPLE),
    (_reverse_bill, "bill_not_posted", "failed:payment_one_full_bill"),
    (_sql("""UPDATE documents SET excluded_at=now(),excluded_reason='SAMPLE'
        WHERE id=(SELECT document_id FROM standardised_records WHERE id=%s)""", "record"), "set_aside",
     "failed:payment_one_full_bill"),
    (_sql("UPDATE documents SET kind='credit_note' WHERE id=(SELECT document_id FROM standardised_records WHERE id=%s)",
          "record"), "not_a_bill", "failed:payment_one_full_bill"),
], ids=["flagged", "two people", "bill reversed", "set aside", "not a bill"])
def test_a_payment_that_fails_a_check_waits_for_a_person(books, change, code, reason):
    switch(books)
    item = matched(books)
    change(books, item)
    work(books)
    row = proposal_for_a_person(books, item.line, *([code] if code else []))
    assert reason in row["reasons"], row["reasons"]


def test_a_bill_that_was_never_posted_and_a_line_over_the_limit_wait_for_a_person(books):
    switch(books)
    unposted = matched(books, bill=a_bill(books, posted=False))
    large = matched(books, "1000.01")
    work(books)
    proposal_for_a_person(books, unposted.line, "bill_not_posted")
    assert "failed:under_limit:over_lane_limit" in proposal_for_a_person(books, large.line)["reasons"]


def test_a_check_that_breaks_counts_as_failed(books, monkeypatch):
    switch(books)
    item = matched(books)
    with books.connect() as db:  # nothing saved, so the check is worked out
        db.execute("DELETE FROM bank_transaction_anomalies WHERE bank_transaction_id=%s", (item.line,))

    def broken(*_args):
        raise RuntimeError("SAMPLE")
    monkeypatch.setattr(bank, "_calculate_bank_transaction_anomaly", broken)
    work(books)
    proposal_for_a_person(books, item.line, "error:payment_line_not_flagged")


def test_a_customer_receipt_waits_for_a_person(books):
    switch(books)
    with books.connect() as db:
        invoice = insert_record(db, books.users, category="accounts_receivable")
        db.execute("INSERT INTO erp_posting_accounts(tenant_id,purpose,account_id) VALUES (%s,'receivable',%s)",
                   (books.tenant, books.accounts["1140"]))
    item = matched(books, bill=invoice, direction="money_in")
    work(books)
    proposal_for_a_person(books, item.line, "money_in")


def test_in_a_closed_period_there_is_nothing_to_approve(books):
    """An approval could only fail, so no proposal is made; the line stays with people on the bank page."""
    switch(books)
    item = matched(books, day=CLOSED)
    work(books)
    assert again(books, item.line)["result"] == "cannot_post"
    assert rows(books) == payments(books) == []


# ------------------------------------------------------------------------------------------------ who made the match

def test_an_agents_match_is_posted_when_its_lane_has_proved_itself(books):
    switch(books)
    proven_source(books)
    item = agent_matched(books)
    work(books)
    assert only(payments(books, item.line))["posted_by"] == books.agents["bank"]["id"]
    assert only(rows(books, item.line))["lane"] == LANE


@pytest.mark.parametrize("found", [{"agreed": 49}, {"agreed": 60, "wrong": 1}, {"agreed": 50, "kind": "replay"}],
                         ids=["49 decided", "one error", "replay only"])
def test_an_agents_match_from_a_lane_below_the_threshold_waits_for_a_person(books, found):
    switch(books)
    evidence(books, **found)
    evidence(books, OTHER)  # another lane's evidence does not help
    switch(books, REFERENCE)
    item = agent_matched(books)
    work(books)
    proposal_for_a_person(books, item.line, f"source_below_threshold:{REFERENCE}")


def test_the_evidence_is_what_the_nightly_job_really_records(books):
    """Fifty matches a person made as the lane would have, recorded by the job; then one that differs."""
    switch(books)
    with books.connect() as db:
        batch = db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,status) VALUES (%s,'123456',%s,'csv','v1',%s,'confirmed') RETURNING id""",
                           (books.tenant, hashlib.sha256(uuid4().bytes).hexdigest(), books.users["admin"]["id"])
                           ).fetchone()["id"]

        def shadow_match(n, right=True):
            picked, other = (insert_record(db, books.users, total="7.00") for _ in range(2))
            line = str(db.execute("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,
                description,debit_decimal,signed_amount_decimal,direction,currency,fingerprint)
                VALUES (%s,%s,%s,%s,'IBG',7,-7,'money_out','MYR',%s) RETURNING id""",
                                  (books.tenant, batch, n, DAY, hashlib.sha256(uuid4().bytes).hexdigest())
                                  ).fetchone()["id"])
            ledger.append_action(db, books.agents["bank"], action="bank.confirm_match", effect_class="status",
                                 tier="tier3", mode="shadow", subject=("bank_transaction", line),
                                 proposal={"match": {"recordId": picked}}, reasons=[f"shadow:{REFERENCE}"])
            db.commit()  # the person decides after the proposal
            candidate = db.execute("""INSERT INTO reconciliation_candidates(tenant_id,bank_transaction_id,record_id,
                proposed_by) VALUES (%s,%s,%s,'rules') RETURNING id""",
                                   (books.tenant, line, picked if right else other)).fetchone()["id"]
            db.execute("""INSERT INTO reconciliation_decisions(tenant_id,candidate_id,decision,reviewer_id,
                expected_revision) VALUES (%s,%s,'confirmed',%s,1)""",
                       (books.tenant, candidate, books.users["accountant"]["id"]))
            db.commit()
        for n in range(1, 51):
            shadow_match(n)
        assert outcomes.record(db, books.tenant)["recorded"] == 50
        assert facts.source_problem(db, books.tenant, REFERENCE) is None
        shadow_match(51, right=False)
        assert outcomes.record(db, books.tenant)["recorded"] == 1
        assert facts.source_problem(db, books.tenant, REFERENCE) == f"source_below_threshold:{REFERENCE}"


# ------------------------------------------------------------------------------------------------ an undone match

def undo(books, item, route):
    if route == "decision":
        return decide(books, item.candidate, "reversed", reason="SAMPLE wrong bill")
    with books.connect() as db:
        allocation = db.execute("""SELECT a.id FROM settlement_allocations a JOIN settlements s ON s.id=a.settlement_id
            WHERE s.source_id=%s AND a.status='active'""", (item.line,)).fetchone()["id"]
    return ok(books.request("POST", f"/api/ledger/allocations/{allocation}/reverse", "accountant"), 201)


def restart(books, actor="admin"):
    return books.request("POST", f"/api/agents/policy/lanes/{facts.source_key(REFERENCE)}/resume", actor,
                         json={"reason": "SAMPLE the rule was checked"})


def paused(books):
    with books.connect() as db:
        return {row["lane"] for row in db.execute(
            "SELECT lane FROM agent_lane_state WHERE tenant_id=%s AND paused", (books.tenant,))}


@pytest.mark.parametrize("route", ["decision", "allocation"])
def test_an_undone_agent_match_stops_that_source_until_a_local_admin_restarts_it(books, route):
    switch(books)
    proven_source(books)
    proven_source(books, OTHER)
    wrong, waiting, other, by_hand = (agent_matched(books), agent_matched(books), agent_matched(books, lane=OTHER),
                                      matched(books))
    undo(books, wrong, route)
    work(books)
    proposal_for_a_person(books, waiting.line, f"source_suspended:{REFERENCE}")
    assert len(payments(books, other.line)) == len(payments(books, by_hand.line)) == 1  # the others go on
    assert paused(books) == {facts.source_key(REFERENCE)}
    agent_matched(books)  # and the matching lane itself still confirms
    assert restart(books, "accountant").status_code == 403
    ok(restart(books))
    work(books)
    assert paused(books) == set()
    later = agent_matched(books)
    work(books)
    assert len(payments(books, later.line)) == 1
    undo(books, agent_matched(books), route)  # one more, after the restart
    last = agent_matched(books)
    work(books)
    proposal_for_a_person(books, last.line, f"source_suspended:{REFERENCE}")
    assert paused(books) == {facts.source_key(REFERENCE)}


def test_a_match_a_person_made_and_undid_suspends_nothing(books):
    switch(books)
    proven_source(books)
    undo(books, matched(books), "decision")
    item = agent_matched(books)
    work(books)
    assert len(payments(books, item.line)) == 1 and paused(books) == set()


def test_an_undo_that_is_being_committed_is_seen_by_a_payment_from_the_same_source(books):
    switch(books)
    proven_source(books)
    wrong, item = agent_matched(books), agent_matched(books)
    with books.connect() as undoing:
        bank.decide_match(undoing, books.users["accountant"], BankMatchDecisionInput(
            candidateId=wrong.candidate["id"], decision="reversed", expectedRevision=1, reason="SAMPLE"))
        with _beside(lambda: again(books, item.line)) as out:
            somebody_waits(books)
            undoing.commit()
    assert "error" not in out, out
    proposal_for_a_person(books, item.line, f"source_suspended:{REFERENCE}")


@pytest.mark.parametrize("route", ["decision", "allocation"])
def test_an_undo_waits_for_the_payment_that_is_running(books, route):
    switch(books)
    proven_source(books)
    wrong, item = agent_matched(books), agent_matched(books)
    with books.connect() as paying:
        assert playbook.pay(paying, books.tenant, item.line)["result"] == "executed"
        with _beside(lambda: undo(books, wrong, route)) as out:
            somebody_waits(books)
            paying.commit()
    assert "error" not in out, out
    assert len(payments(books, item.line)) == 1


# ------------------------------------------------------------------------------------------------ once only

def test_a_second_allocation_gets_its_own_proposal(books):
    switch(books)
    line, first, second = a_line(books, "100.00"), a_bill(books, "60.00"), a_bill(books, "40.00")
    match_many(books, line, (first, "60.00"))
    work(books)
    row = proposal_for_a_person(books, line, "partial")
    assert approve(books, row).status == "executed"
    match_many(books, line, (second, "40.00"), expected="60.00")
    work(books)
    again(books, line)
    _, new = rows(books, line)
    assert (new["tier"], new["events"]) == ("tier3", None)
    assert [item["amount"] for item in new["proposal"]["allocations"]] == ["40.00"]
    assert approve(books, new).status == "executed" and len(payments(books, line)) == 2


def test_a_proposal_the_settlement_outgrew_is_named_and_cannot_be_approved(books):
    switch(books)
    line = a_line(books, "100.00")
    match_many(books, line, (a_bill(books, "60.00"), "60.00"))
    work(books)
    match_many(books, line, (a_bill(books, "40.00"), "40.00"), expected="60.00")
    work(books)
    old, new = rows(books, line)
    assert new["evidence"]["replaces"] == [str(old["id"])]
    with pytest.raises(runner.RunnerRefusal) as refused:
        approve(books, old)
    assert refused.value.code == "AGENT_ACTION_PLAN_CHANGED"
    assert approve(books, new).status == "executed" and len(payments(books, line)) == 1


def test_after_a_failure_or_a_rejection_the_payment_stays_with_a_person(books, monkeypatch):
    switch(books)
    failing = matched(books)

    def refuse(*_args, **_kwargs):
        raise RuntimeError("SAMPLE failure")
    with monkeypatch.context() as patch:
        patch.setattr(bank, "_post_matched_payment", refuse)
        work(books)
    assert only(rows(books, failing.line))["events"] == ["failed"]
    rejected = matched(books, "1000.01")
    work(books)
    with books.connect() as db:
        runner.decide(db, books.owner, only(rows(books, rejected.line))["id"], "rejected", "SAMPLE")
    for item in (failing, rejected):
        again(books, item.line)
        assert len(rows(books, item.line)) == 1 and payments(books, item.line) == []


def test_a_payment_a_person_reversed_is_never_posted_again(books):
    switch(books)
    item = matched(books)
    work(books)
    journal = only(payments(books, item.line))["id"]
    ok(books.request("POST", f"/api/ledger/journals/{journal}/reverse", json={}), 201)
    assert again(books, item.line)["result"] == "reversed_before"
    assert len(rows(books)) == 1 and [row["status"] for row in payments(books)] == ["reversed"]


# ------------------------------------------------------------------------------------------------ stops and caps

def _pause(kind, name=None):
    def stop(books, monkeypatch):
        with books.connect() as db:
            policy_store.pause(db, books.owner, books.tenant, policy_store.stop_key(kind, name), "SAMPLE")
    return stop


def _hold(books, monkeypatch):
    with books.connect() as db:
        admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
            VALUES (NULL,'Platform Admin',%s,'super_admin','active') RETURNING *""",
                           (f"{uuid4().hex}@example.test",)).fetchone()
        platform_hold.place(db, admin, "company", books.tenant, "SAMPLE hold")


def _owner_left(books, monkeypatch):
    with books.connect() as db:
        db.execute("UPDATE users SET status='disabled' WHERE id=%s", (books.owner["id"],))


def _no_batch(books, monkeypatch):
    real = policy_store.batch_state
    monkeypatch.setattr(policy_store, "batch_state", lambda *args, **kwargs: {**real(*args, **kwargs), "missing": True})


@pytest.mark.parametrize("stop", [_pause("company"), _pause("agent", "bank"), _pause("lane", LANE), _hold, _owner_left,
                                  _no_batch], ids=["company", "agent", "lane", "hold", "owner left", "no batch"])
def test_a_stop_posts_nothing(books, monkeypatch, stop):
    switch(books)
    item = matched(books)
    stop(books, monkeypatch)
    again(books, item.line)
    proposal_for_a_person(books, item.line)


def test_the_days_value_cap_holds_over_the_lane(books):
    switch(books)
    for amount in ("1000.00",) * 5 + ("0.01",):
        matched(books, amount)
    assert len(work(books)) == 6
    assert len(payments(books)) == 5
    assert "failed:under_limit:daily_value" in rows(books)[-1]["reasons"]


# ------------------------------------------------------------------------------------------------ races

def test_two_workers_on_one_line_post_once(books):
    switch(books)
    item = matched(books)
    barrier = threading.Barrier(2)

    def worker():
        barrier.wait(10)
        return again(books, item.line)
    with _beside(worker) as one, _beside(worker) as two:
        pass
    assert "error" not in one and "error" not in two, (one, two)
    assert len(payments(books, item.line)) == len(rows(books, item.line)) == 1


def test_a_person_posting_at_the_same_moment_posts_once(books):
    switch(books)
    item = matched(books)
    with books.connect() as posting:  # the person's post holds the line; the agent waits and then finds nothing to do
        bank._post_matched_payment(posting, books.users["admin"], item.line, None)
        with _beside(lambda: again(books, item.line)) as out:
            somebody_waits(books)
            posting.commit()
    assert out["result"]["result"] == "nothing_pending"
    assert only(payments(books, item.line))["posted_by"] == books.users["admin"]["id"] and rows(books) == []


def test_a_bill_whose_posting_is_being_reversed_is_not_paid_automatically(books):
    switch(books)
    item = matched(books)
    journal = journal_of(books, item.record)
    with books.connect() as reversing:
        posting.reverse_in_transaction(reversing, books.users["admin"], journal, reason="SAMPLE")
        with _beside(lambda: again(books, item.line)) as out:
            somebody_waits(books)
            reversing.commit()
    assert "error" not in out, out
    proposal_for_a_person(books, item.line, "bill_not_posted")


def test_a_reversal_of_the_bill_waits_for_the_payment_that_is_running(books):
    switch(books)
    item = matched(books)
    with books.connect() as paying:
        assert playbook.pay(paying, books.tenant, item.line)["result"] == "executed"
        with _beside(lambda: _reverse_bill(books, item)) as out:
            somebody_waits(books)
            paying.commit()
    assert "error" not in out, out
    assert len(payments(books, item.line)) == 1


@pytest.mark.parametrize("change", ["pause", "policy save"])
def test_a_pause_and_a_policy_save_wait_for_the_run(books, change):
    switch(books)
    item, later = matched(books), matched(books)

    def person():
        if change == "pause":
            _pause("lane", LANE)(books, None)
        else:
            switch(books, mode="off")
    with books.connect() as paying:
        assert playbook.pay(paying, books.tenant, item.line)["result"] == "executed"
        with _beside(person) as out:
            somebody_waits(books)
            paying.commit()
    assert "error" not in out, out
    again(books, later.line)
    assert len(payments(books, item.line)) == 1 and payments(books, later.line) == []


# ------------------------------------------------------------------------------------------------ the review batch

@pytest.mark.parametrize("position, picked", [(49, True), (50, True), (51, False)])
def test_the_payments_of_a_match_lanes_first_fifty_are_always_reviewed(books, clock, position, picked):
    from services.agents.facts import batches as rules
    switch(books)
    proven_source(books)
    clock.at = datetime.now(UTC) - timedelta(days=3)  # not today: the daily cap on items is not what is tested
    with books.connect() as db:  # the lane's earlier matches, as the runner logs them
        batch = db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,status) VALUES (%s,'123456',%s,'csv','v1',%s,'confirmed') RETURNING id""",
                           (books.tenant, hashlib.sha256(uuid4().bytes).hexdigest(), books.users["admin"]["id"])
                           ).fetchone()["id"]
        for n in range(1, position):
            line = db.execute("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,
                debit_decimal,signed_amount_decimal,direction,currency,fingerprint)
                VALUES (%s,%s,%s,%s,'IBG',5,-5,'money_out','MYR',%s) RETURNING id""",
                              (books.tenant, batch, n, DAY, hashlib.sha256(uuid4().bytes).hexdigest())).fetchone()["id"]
            candidate = db.execute("""INSERT INTO reconciliation_candidates(tenant_id,bank_transaction_id,record_id,
                proposed_by) VALUES (%s,%s,%s,'rules') RETURNING id""",
                                   (books.tenant, line, insert_record(db, books.users, total="5.00"))).fetchone()["id"]
            row = ledger.append_action(db, books.agents["bank"], action="bank.confirm_match", effect_class="status",
                                       tier="tier1", mode="live", lane=REFERENCE,
                                       subject=("reconciliation_candidate", str(candidate)))
            ledger.append_event(db, books.agents["bank"], action_id=row["id"], event_type="executed")
    clock.at = None
    item = agent_matched(books)
    work(books)
    assert len(payments(books, item.line)) == 1
    with books.connect() as db:
        found = rules.new_lane_matches(db, books.tenant, {}, 50)
    assert (item.line in found) is picked


# ------------------------------------------------------------------------------------------------ companies

def test_another_companys_line_is_not_found(books):
    switch(books)
    item = matched(books)
    outsider = books.users["outsider"]["tenant_id"]
    with books.connect() as db:
        ensure_agent_users(db, outsider)
        assert facts.why(db, outsider, item.line) == ["not_found"]
        for check in (facts.payment_one_full_bill, facts.payment_match_trusted, facts.payment_line_not_flagged):
            assert check(SimpleNamespace(db=db, tenant_id=outsider, inputs={"bankTransactionId": item.line})) is False
            assert check(SimpleNamespace(db=db, tenant_id=books.tenant, inputs={"bankTransactionId": item.line})) is True
    assert playbook.run({"id": None, "tenant_id": outsider, "subject_id": item.line})["result"] == "lane_off"
    assert rows(books) == payments(books) == []


# ------------------------------------------------------------------------------------------------ shadow outcomes

def _post(books, item, **body):
    return ok(books.request("POST", f"{BANK}/{item.line}/post-payment", json=body), 201)


def _post_and_reverse(books, item):
    ok(books.request("POST", f"/api/ledger/journals/{_post(books, item)['journalId']}/reverse", json={}), 201)


def _post_elsewhere(books, item):
    """The payables account the bill was posted to is not the one the person's payment used."""
    with books.connect() as db:
        account = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,'2010','Other payables','liability') RETURNING id""", (books.tenant,)).fetchone()["id"]
        settlement = db.execute("SELECT id FROM settlements WHERE source_id=%s", (item.line,)).fetchone()["id"]
        period = db.execute("SELECT id FROM accounting_periods WHERE tenant_id=%s AND status='open'",
                            (books.tenant,)).fetchone()["id"]
        journal = db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
            status,journal_date,description,posted_by,posted_at)
            VALUES (%s,%s,%s,'settlement',%s,'posted',%s,'SAMPLE',%s,clock_timestamp()) RETURNING id""",
                             (books.tenant, period, uuid4().hex, settlement, DAY, books.users["admin"]["id"])
                             ).fetchone()["id"]
        for number, (target, debit, credit) in enumerate(((account, 100, 0), (books.accounts["1010"], 0, 100)), 1):
            db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,debit,credit)
                VALUES (%s,%s,%s,%s,%s,%s)""", (books.tenant, journal, target, number, debit, credit))


def _post_as_agent(books, item):
    switch(books)
    with books.connect() as db:
        snap = policy_store.snapshot(db, books.tenant)
        row = ledger.append_action(
            db, books.agents["bank"], action=ACTION, effect_class="ledger", tier="tier2", mode="live",
            subject=("bank_transaction", item.line), arguments={"bankTransactionId": item.line}, lane=LANE,
            lane_owner_id=books.owner["id"], policy={"id": snap["id"], "version": snap["version"]})
        with runner.carrying_out(db, books.agents["bank"], row):
            bank._post_matched_payment(db, books.agents["bank"], item.line, None)


@pytest.mark.parametrize("act, expected", [
    (_post, ("posted", True, True, [])),
    (lambda books, item: _post(books, item, journalDate="2026-08-20"), ("posted", True, False, ["journal_differs"])),
    (_post_elsewhere, ("posted", True, False, ["journal_differs"])),
    (_post_and_reverse, ("posted", True, False, ["posting_reversed"])),
    (lambda books, item: undo(books, item, "decision"), ("unmatched", True, False, ["match_undone"])),
    (lambda books, item: undo(books, item, "allocation"), ("unmatched", True, False, ["match_undone"])),
    (_post_as_agent, ("posted", False, True, [])),
], ids=["same", "another date", "another account", "reversed", "undone", "allocation undone", "by an agent"])
def test_a_persons_decision_is_compared_with_the_shadow_proposal(books, act, expected):
    switch(books, mode="shadow")
    item, open_item = matched(books), matched(books)
    work(books)
    decided_first = f"""SELECT a.subject_id FROM agent_actions a WHERE a.tenant_id=%s AND a.mode='shadow'
        AND {outcomes.DECIDED_SQL}"""
    with books.connect() as db:
        assert outcomes.record(db, books.tenant)["recorded"] == 0  # nobody has decided
        assert db.execute(decided_first, (books.tenant,)).fetchall() == []
    act(books, item)
    with books.connect() as db:
        assert [row["subject_id"] for row in db.execute(decided_first, (books.tenant,))] == [item.line]
        assert outcomes.record(db, books.tenant)["recorded"] == 1
        detail = db.execute("""SELECT e.detail FROM agent_action_events e WHERE e.tenant_id=%s AND e.event_type=%s""",
                            (books.tenant, outcomes.EVENT)).fetchone()["detail"]
        report = shadow.report(db, books.tenant)
    decision, counted, agreed, differences = expected
    assert (detail["decision"], detail["counted"], detail["agreed"], detail["differences"]) == (
        decision, counted, agreed, differences)
    assert (detail["rule"], detail["lanes"], detail["wouldBeAutomatic"], detail["evidence"]) == (
        outcomes.PAYMENT_RULE, {LANE: "tier2"}, True, "live")
    assert detail["vendorId"] == str(books.vendor)
    numbers = {entry["agent"]: entry for entry in report["live"]["agents"]}
    assert numbers["bank_payments"]["decided"] == int(counted) and numbers["bank"]["decided"] == 0
    lane = next(entry for entry in report["live"]["lanes"] if entry["lane"] == LANE)
    assert (lane["agent"], lane["agreed"]) == ("bank_payments", int(counted and agreed))
    assert report["pending"]["bank_payments"] == 1 and open_item.line


def test_a_replay_statement_gives_replay_evidence(books):
    from services.agents import levels
    switch(books, mode="shadow")
    item = matched(books)
    work(books)
    with books.connect() as db:
        row = only(rows(books))
        assert outcomes._evidence(db, books.tenant, row, levels.LIVE) == levels.LIVE
        db.execute("""UPDATE bank_imports SET mapping_version=%s
            WHERE id=(SELECT import_id FROM bank_transactions WHERE id=%s)""",
                   (levels.REPLAY_IMPORT_PREFIX + "1", item.line))
        assert outcomes._evidence(db, books.tenant, row, levels.LIVE) == levels.REPLAY
        db.rollback()


def test_a_shadow_proposal_a_larger_one_replaced_is_not_counted(books):
    """The person pays both allocations in one journal: the earlier proposal, for the first alone, was not refused."""
    switch(books, mode="shadow")
    line = a_line(books, "100.00")
    match_many(books, line, (a_bill(books, "60.00"), "60.00"))
    work(books)
    match_many(books, line, (a_bill(books, "40.00"), "40.00"), expected="60.00")
    work(books)
    _post(books, SimpleNamespace(line=line))
    with books.connect() as db:
        assert outcomes.record(db, books.tenant)["recorded"] == 2
        found = [row["detail"] for row in db.execute("""SELECT e.detail FROM agent_action_events e
            JOIN agent_actions a ON a.id=e.action_id WHERE e.tenant_id=%s AND e.event_type=%s ORDER BY a.seq""",
                                                     (books.tenant, outcomes.EVENT)).fetchall()]
    assert [(item["decision"], item["counted"], item["agreed"], item["lanes"]) for item in found] == [
        ("superseded", False, None, {}), ("posted", True, True, {})]


def test_the_outcome_reads_the_payment_journals_own_keys():
    from services.routes.accounting import routes as accounting
    assert f"'{accounting.BANK_PAYMENT_KEY_PREFIX}'" in outcomes._PAYMENT
    prefix = accounting.BANK_ALLOCATION_SOURCE_PREFIX
    assert f"'{prefix}'" in outcomes._PAYMENT and f"substr(pl.source_field, {len(prefix) + 1})" in outcomes._PAYMENT


# ------------------------------------------------------------------------------------------------ the scenario set

def test_the_scenario_set_has_no_wrong_payment(admin_url, tmp_path, monkeypatch):
    """AG-13's seeded uat co4 books, with the match lane and the payment lane live. A person confirms every second line
    whose bill the world's labels name; the Bank agent confirms the others. Every payment the agent posts is one of the
    person's lines, for the bill the world names and its whole amount. The agent's own matches go to a person: a demo
    company has no live evidence."""
    from evaluation.agents import runner as scenarios
    from evaluation.agents.cases import exact_reference
    from services.agents.playbooks import bank as match_playbook

    name, _world, book, chosen = scenarios.seed(admin_url, "uat", ["co4"], tmp_path)
    url = scenarios._url(admin_url, name)

    @contextmanager
    def connect():
        with psycopg.connect(url, row_factory=dict_row) as db:
            yield db

    try:
        co = scenarios.Company(connect, None, book, chosen[0], tmp_path)
        monkeypatch.setenv("AGENTS", "on")
        monkeypatch.setattr(playbook, "_connect", connect)
        world = SimpleNamespace(connect=connect, tenant=co.tenant, owner=co.admin, agents=co.agents)
        switch(world)
        right = {}
        for item_id, line in sorted(co.lines.items()):  # the ids of the rows are random; the world's are not
            bill = exact_reference(line, co.documents)
            try:
                right[co.line_id(item_id)] = co.record_for(bill) if bill else None
            except scenarios.ReplayError:
                continue  # a line the seed matched, or did not import as one row
        by_person = []
        for line in [line for line, record in right.items() if record][::2]:
            with connect() as db:
                candidate = db.execute("""SELECT c.id, r.revision_number FROM reconciliation_candidates c
                    JOIN standardised_records r ON r.id=c.record_id
                    WHERE c.tenant_id=%s AND c.bank_transaction_id=%s AND c.record_id=%s AND c.status='proposed'""",
                                       (co.tenant, line, right[line])).fetchone()
                if candidate:
                    bank.decide_match(db, co.accountant, BankMatchDecisionInput(
                        candidateId=str(candidate["id"]), decision="confirmed",
                        expectedRevision=candidate["revision_number"]))
                    by_person.append(line)
        switch(world, REFERENCE)
        while match_playbook.process(co.tenant, connect=connect)["remaining"]:
            pass
        asked = [job["subject_id"] for job in work(world)]
        assert by_person and set(by_person) < set(asked)

        with connect() as db:
            posted = db.execute("""SELECT s.source_id::text AS line, l.record_id::text AS record, l.amount,
                    COALESCE(r.amount_due, r.total_amount) AS due
                FROM journal_headers j JOIN settlements s ON s.id=j.source_id AND s.tenant_id=j.tenant_id
                JOIN settlement_allocations l ON l.settlement_id=s.id JOIN standardised_records r ON r.id=l.record_id
                WHERE j.tenant_id=%s AND j.source_type='settlement' AND j.posted_by=%s""",
                                (co.tenant, co.agents["bank"]["id"])).fetchall()
        assert posted, [(row["tier"], row["reasons"], row["evidence"]) for row in rows(world)]
        for payment in posted:
            assert payment["line"] in by_person and payment["record"] == right[payment["line"]]
            assert payment["amount"] == payment["due"]
        stored = rows(world)
        assert sum(1 for row in stored if row["tier"] == "tier2") == len(posted)
        for row in stored:
            if row["tier"] == "tier3":
                assert row["evidence"]["why"] or any(reason.startswith("failed:under_limit") for reason in row["reasons"])
            if row["subject_id"] not in by_person:
                assert row["tier"] == "tier3" and f"source_below_threshold:{REFERENCE}" in row["evidence"]["why"]
        print(f"AG-26 scenario set (uat co4): {len(posted)} payments posted, 0 wrong; {len(stored) - len(posted)} to "
              f"a person; {len(asked)} lines asked")
    finally:
        scenarios._drop(admin_url, name)
