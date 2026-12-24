"""AG-38, fixes after the independent review: the Bank agent's caps, a payment reversed while its posting is approved,
and two confirmations that meet (docs/specs/AG-38.md). Each test fails on the code as AG-38 merged it.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import threading
import time
from contextlib import contextmanager
from decimal import Decimal

import psycopg
import pytest
from fastapi import HTTPException
from psycopg.rows import dict_row

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import policy_store, runner
from services.agents.playbooks import bank as playbook
from services.agents.principals import ensure_agent_users
from services.routes.accounting import routes as accounting
from services.routes.bank import routes as bank
from services.routes.erp import posting
from tests.integration.test_agent_bank_match_postgres import (  # noqa: F401  (agents_on is a pytest fixture)
    LANE,
    _import,
    _line,
    _rows,
    _switch_on,
    agents_on,
)
from tests.integration.test_bank_actions_postgres import (
    BANK_ONLY,
    _agent,
    _bank_journals,
    _decision,
    _events,
    _propose,
)
from tests.integration.test_bank_match_post_postgres import proposed_match
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    BANK,
    company,
    database,
    insert_bank_line,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults


# ------------------------------------------------------------------------------------------------ two connections

def _waits(connect, pid, out, timeout=10.0):
    """Until the backend ``pid`` waits for a lock (or its work ended: ``out`` is filled)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end and not out:
        with connect() as db:
            if db.execute("SELECT 1 FROM pg_locks WHERE pid=%s AND NOT granted", (pid,)).fetchone():
                return True
        time.sleep(0.02)
    return False


class Gated(psycopg.Connection):
    """A connection that stops just before the first statement containing ``before``, until ``go`` is set."""
    before: str | None = None

    def execute(self, query, params=None, **kwargs):
        if self.before and isinstance(query, str) and self.before in query:
            self.before = None
            self.reached.set()
            assert self.go.wait(20)
        return super().execute(query, params, **kwargs)


@contextmanager
def _gated(connect, before):
    with connect() as plain:
        dsn, password = plain.info.dsn, plain.info.password  # the dsn leaves the password out
    with Gated.connect(dsn, password=password, row_factory=dict_row) as db:
        db.before, db.reached, db.go = before, threading.Event(), threading.Event()
        yield db


def _start(work):
    out: dict = {}

    def call():
        try:
            out["result"] = work()
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            out["error"] = exc
    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    return thread, out


def _meet(connect, first, second, before):
    """``first`` runs until just before the statement ``before``; ``second`` runs until it waits for a lock or ends;
    then ``first`` goes on. Each is ``work(db)`` in its own transaction. Returns what each returned or raised."""
    def closed(work, db):
        with db.transaction():
            return work(db)
    with _gated(connect, before) as one, connect() as two:
        first_thread, first_out = _start(lambda: closed(first, one))
        assert one.reached.wait(10), first_out
        second_thread, second_out = _start(lambda: closed(second, two))
        _waits(connect, two.info.backend_pid, second_out)
        one.go.set()
        first_thread.join(20)
        second_thread.join(20)
        assert not first_thread.is_alive() and not second_thread.is_alive()
    return first_out, second_out


# ------------------------------------------------------------------------------------------------ 3. the daily caps

def _two_exact_lines(company, **settings):
    """Two lines of one statement, 500.00 and 300.00, that each pass every check; the lane live with ``settings``."""
    connect, tenant, users, _, request = company
    with connect() as db:
        ensure_agent_users(db, tenant)
        insert_record(db, users, total="500.00", reference="INV-7001", supplier_name="Alpha")
        insert_record(db, users, total="300.00", reference="INV-7002", supplier_name="Beta")
        batch = _import(db, tenant, users["admin"])
        lines = [_line(db, tenant, batch, 1, "500.00", "IBG PAYMENT ALPHA", "INV-7001"),
                 _line(db, tenant, batch, 2, "300.00", "IBG PAYMENT BETA", "INV-7002")]
        if settings:
            policy_store.save_settings(db, users["admin"], tenant, settings)
    for line in lines:  # opening a line stores the matching rules' candidates
        ok(request("GET", f"{BANK}/{line}"))
    _switch_on(company)
    return lines


@pytest.mark.parametrize("settings, confirmed, why", [
    ({}, 2, None),
    ({"dailyCapItems": 1}, 1, "daily_items"),
    ({"dailyCapValue": "700.00"}, 1, "daily_value"),
])
def test_one_bank_run_stays_within_the_daily_caps(company, agents_on, settings, confirmed, why):
    connect, tenant, _, _, _ = company
    _two_exact_lines(company, **settings)
    outcome = playbook.process(tenant, connect=connect)
    assert (outcome["confirmed"], outcome["failed"]) == (confirmed, 0)
    live, shadow = _rows(connect, tenant, "live"), _rows(connect, tenant, "shadow")
    assert (len(live), len(shadow)) == (confirmed, 2 - confirmed)
    for row in shadow:  # the line over the cap is a person's, and its proposal says why
        assert row["tier"] == "tier3" and f"failed:under_limit:{why}" in row["reasons"]


def test_a_confirmed_match_counts_its_bank_amount(company, agents_on):
    connect, tenant, _, _, _ = company
    _two_exact_lines(company)
    playbook.process(tenant, connect=connect)
    with connect() as db:
        assert policy_store.usage(db, tenant)[LANE] == {"items": 2, "value": Decimal("800.00")}


# --------------------------------------------------------------------------------- a run and a person (FIXES-17A2)

def _pause_at(monkeypatch, call):
    """The Bank run stops in its ``call``-th line, before it changes that line. Returns (reached, go)."""
    reached, go, real, calls = threading.Event(), threading.Event(), playbook._decide, []

    def decide(*args, **kwargs):
        calls.append(1)
        if len(calls) == call:
            reached.set()
            assert go.wait(20)
        return real(*args, **kwargs)
    monkeypatch.setattr(playbook, "_decide", decide)
    return reached, go


def test_a_run_of_several_lines_does_not_deadlock_with_a_person(company, agents_on, monkeypatch):
    """The run confirmed line A and goes on to line B. A person confirms B's match, which also changes A (a suggestion
    for the same record), so they lock both, B first. The run kept A's lock until its end: a deadlock."""
    connect, tenant, users, _, request = company
    exact = _two_exact_lines(company)
    late, early = sorted(exact)
    with connect() as db:  # the run takes the line with the larger id first; a confirmation locks in id order
        db.execute("SET LOCAL session_replication_role=replica")  # a bank row cannot be edited otherwise
        db.execute("UPDATE bank_transactions SET posted_date=posted_date - 1 WHERE id=%s", (early,))
    candidate, = ok(request("GET", f"{BANK}/{late}"))["candidates"]
    with connect() as db:
        db.execute("""INSERT INTO reconciliation_candidates(tenant_id,bank_transaction_id,record_id,reason_codes,
                proposed_by) SELECT tenant_id,%s,record_id,reason_codes,proposed_by FROM reconciliation_candidates
            WHERE id=%s""", (early, candidate["id"]))
    reached, go = _pause_at(monkeypatch, 2)
    run, run_out = _start(lambda: playbook.process(tenant, connect=connect))
    assert reached.wait(20), run_out
    with connect() as db:
        person, person_out = _start(
            lambda: bank.decide_match(db, users["accountant"], _decision(candidate, "confirmed"))["decision"])
        waited = _waits(connect, db.info.backend_pid, person_out)
        go.set()
        person.join(20)
        if "error" in person_out:
            db.rollback()
    run.join(20)
    assert not waited, "the person waited for a line the run had finished"
    assert person_out == {"result": "confirmed"}
    assert "error" not in run_out and run_out["result"]["confirmed"] == 1, run_out


def test_a_stop_in_the_middle_of_a_run_holds_from_the_next_line(company, agents_on, monkeypatch):
    connect, tenant, users, _, _ = company
    _two_exact_lines(company)
    reached, go = _pause_at(monkeypatch, 1)
    run, run_out = _start(lambda: playbook.process(tenant, connect=connect))
    assert reached.wait(20), run_out
    with connect() as db:
        stop, stop_out = _start(lambda: policy_store.pause(db, users["admin"], tenant, "*", "SAMPLE stop"))
        assert _waits(connect, db.info.backend_pid, stop_out)  # the line being worked on is finished first
        go.set()
        stop.join(20)
        assert "error" not in stop_out, stop_out
        db.commit()
    run.join(20)
    assert run_out["result"]["confirmed"] == 1, run_out
    shadow, = _rows(connect, tenant, "shadow")
    assert shadow["tier"] == "tier3"


def test_a_run_that_breaks_keeps_its_finished_lines_and_the_next_run_goes_on(company, agents_on, monkeypatch):
    connect, tenant, _, _, _ = company
    _two_exact_lines(company)
    real, calls = playbook._decide, []

    def breaks(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("SAMPLE failure")
        return real(*args, **kwargs)
    monkeypatch.setattr(playbook, "_decide", breaks)
    with pytest.raises(RuntimeError, match="SAMPLE failure"):
        playbook.process(tenant, connect=connect)
    monkeypatch.setattr(playbook, "_decide", real)
    again = playbook.process(tenant, connect=connect)
    assert (again["proposed"], again["confirmed"]) == (0, 1)  # only the line that was left
    with connect() as db:
        runs = db.execute("SELECT status, error_code, mode FROM agent_runs WHERE tenant_id=%s ORDER BY started_at",
                          (tenant,)).fetchall()
    assert [tuple(row.values()) for row in runs] == [("failed", "RuntimeError", "live"), ("succeeded", None, "live")]


# ------------------------------------------------------------------------------------------------ 5. a reversed payment

def test_a_payment_reversed_while_its_posting_is_approved_is_not_posted_again(company, monkeypatch):
    connect, _, users, _, request = company
    line, candidate = proposed_match(company)
    posted = ok(request("POST", "/api/bank/reconciliation/decisions", json={
        "candidateId": candidate["id"], "decision": "confirmed", "expectedRevision": candidate["revision"],
        "postPayment": True}), 201)["payment"]
    # Proposed while the payment stands: nothing is left to post, and no payment was reversed.
    proposal = _propose(company, _agent(company), "bank.post_matched_payment", {"bankTransactionId": line})
    assert proposal["proposal"]["paymentReversedBefore"] is False

    reversed_, commit = threading.Event(), threading.Event()

    @contextmanager
    def held():  # the reversal has run and is about to commit
        with connect() as db:
            yield db
            reversed_.set()
            assert commit.wait(20)
    monkeypatch.setattr(accounting, "connect", held)
    reversal, reversal_out = _start(
        lambda: request("POST", f"/api/ledger/journals/{posted['journalId']}/reverse", json={}).status_code)
    assert reversed_.wait(10), reversal_out
    with connect() as approving:
        approval, out = _start(lambda: runner.decide(approving, users["admin"], proposal["id"], "approved", None,
                                                     registry=BANK_ONLY))
        assert _waits(connect, approving.info.backend_pid, out), out
        commit.set()
        reversal.join(20)
        approval.join(20)
        assert not approval.is_alive()
    monkeypatch.setattr(accounting, "connect", connect)

    assert reversal_out == {"result": 201}
    assert [row["status"] for row in _bank_journals(connect, line)] == ["reversed"]  # nothing was paid twice
    assert out["result"].status == "failed" and out["result"].error_code == "HTTP_409"
    assert _events(company, proposal) == ["approved", "failed"]
    # A person may still post it again, as their own explicit choice from the bank line.
    again = ok(request("POST", f"{BANK}/{line}/post-payment", json={}), 201)
    assert again["journalId"] != posted["journalId"]
    assert sorted(row["status"] for row in _bank_journals(connect, line)) == ["posted", "reversed"]


def test_a_retry_that_meets_a_reversal_does_not_post_the_payment_again(company, monkeypatch):
    """FIXES-17A1 item 3: the person's route. The retry of "Confirm and post" read the journals before it locked them, so a
    reversal about to commit was missed and the payment was posted a second time."""
    connect, _, users, _, request = company
    line, candidate = proposed_match(company)
    body = {"candidateId": candidate["id"], "decision": "confirmed", "expectedRevision": candidate["revision"],
            "postPayment": True}
    posted = ok(request("POST", "/api/bank/reconciliation/decisions", json=body), 201)["payment"]
    with connect() as reversing, connect() as retrying:
        posting.reverse_in_transaction(reversing, users["admin"], posted["journalId"], reason="SAMPLE")
        retry, out = _start(lambda: bank.decide_match(retrying, users["admin"], bank.BankMatchDecisionInput(**body)))
        assert _waits(connect, retrying.info.backend_pid, out), out
        reversing.commit()
        retry.join(20)
        assert not retry.is_alive()
        if "error" in out:
            retrying.rollback()
    assert isinstance(out.get("error"), HTTPException) and out["error"].status_code == 409, out
    assert "posted and then reversed" in out["error"].detail
    assert [row["status"] for row in _bank_journals(connect, line)] == ["reversed"]


# ------------------------------------------------------------------------------------------------ 6. the deadlock

def _two_lines_one_record(company):
    """Two bank lines, each with a proposed match to the same bill: [(line, candidate), (line, candidate)]."""
    connect, _, users, _, request = company
    with connect() as db:
        record = insert_record(db, users)
    found = []
    for _ in range(2):
        line = insert_bank_line(company)
        ok(request("POST", "/api/bank/reconciliation/candidates", "accountant",
                   json={"bankTransactionId": line, "recordId": record, "reasonCodes": ["EXACT_AMOUNT"]}), 201)
        candidate, = ok(request("GET", f"{BANK}/{line}"))["candidates"]
        found.append((line, candidate))
    return found


def _states(connect, pairs):
    with connect() as db:
        return [db.execute("SELECT status FROM reconciliation_candidates WHERE id=%s",
                           (candidate["id"],)).fetchone()["status"] for _, candidate in pairs]


@pytest.mark.parametrize("by_action", [False, True], ids=["by the route", "by an approved action"])
def test_two_confirmations_of_one_record_do_not_deadlock(company, by_action):
    connect, _, users, _, _ = company
    pairs = _two_lines_one_record(company)
    (_, first), (_, second) = pairs
    if by_action:
        row = _propose(company, _agent(company), "bank.confirm_match",
                       {"candidateId": first["id"], "expectedRevision": first["revision"]})

    def confirm_first(db):
        if by_action:
            return runner.decide(db, users["admin"], row["id"], "approved", None, registry=BANK_ONLY).status
        return bank.decide_match(db, users["accountant"], _decision(first, "confirmed"))["decision"]
    first_out, second_out = _meet(
        connect, confirm_first, lambda db: bank.decide_match(db, users["accountant"], _decision(second, "confirmed")),
        "INSERT INTO reconciliation_decisions")
    assert first_out == {"result": "executed" if by_action else "confirmed"}
    # The other one waited, then found its suggestion taken: a clear refusal, never a deadlock.
    assert isinstance(second_out.get("error"), HTTPException), second_out
    assert second_out["error"].status_code == 409 and "already been decided" in second_out["error"].detail
    assert _states(connect, pairs) == ["confirmed", "superseded"]


def test_a_confirmation_and_a_line_closed_another_way_do_not_deadlock(company):
    """The other line is being closed (matched to several records, or recorded as an expense) by its own path, which
    locks the line and then its suggestions."""
    connect, tenant, users, _, _ = company
    pairs = _two_lines_one_record(company)
    (line, _), (_, second) = pairs

    def close(db):
        accounting.mark_bank_line_matched(db, bank._lock_statement_line(db, tenant, line))
        return "closed"
    first_out, second_out = _meet(
        connect, close, lambda db: bank.decide_match(db, users["accountant"], _decision(second, "confirmed")),
        "UPDATE reconciliation_candidates")
    assert first_out == {"result": "closed"}
    assert second_out["result"]["decision"] == "confirmed"
    assert _states(connect, pairs) == ["superseded", "confirmed"]
