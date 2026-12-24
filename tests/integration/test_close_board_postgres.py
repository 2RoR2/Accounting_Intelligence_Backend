"""AG-34: the close board against PostgreSQL (docs/specs/AG-34.md). Synthetic data only.

The company, its November bank month and the disposable database come from EVD-01's test. Its books start with one bank
line unmatched, two documents not approved and the bank reconciliation open.

- the board, its owners and due days; which periods get one; closed and calendar-only periods
- a person signs and reopens: roles, reasons, the log, the period's end, a stale screen, two people at once
- the agent ticks only with its lane live, a passing check and a current pack of the same company and period
- a pack that shows a difference proves nothing, and a person who signs over it says why
- one successor job per completion; stops and closed periods between the claim and the run
- the package's measure: a past period replayed day by day

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

import psycopg
import pytest
from test_evidence_packs_postgres import (  # noqa: F401 (world is a fixture)
    END,
    HEADERS,
    MIGRATIONS,
    REF,
    SCHEMA,
    Company,
    world,
)

from services.admin import knt_reset
from services.agents import dispatcher, ledger, policy, policy_store, runner
from services.agents import lanes as lane_registry
from services.agents.jobs import close_board as job
from services.agents.principals import agent_actor
from services.close import board, service, templates
from services.evidence import PackError, figures
from services.evidence.templates import bank_reconciliation
from tests.integration.lane_evidence import proven

pytestmark = pytest.mark.runtime_defaults
URL = "/api/agents/close-board"
LANE = "close.step_proven"
TODAY = date(2026, 12, 4)
CHECKS = [step.key for step in templates.STEPS if step.kind == "check" and not step.optional]


class Books(Company):
    """EVD-01's company with what a close needs done to it, and the board's calls."""

    def fix(self, statement, *params):
        """Change the books past the guards of steps that are not under test."""
        with self.connect() as db:
            db.execute("SET LOCAL session_replication_role = replica")
            db.execute(statement, params)

    def match_all(self):
        self.fix("UPDATE bank_transactions SET status='ignored' WHERE tenant_id=%s AND status='imported'", self.id)

    def approve_all(self):
        self.fix("UPDATE documents SET status='standardised' WHERE tenant_id=%s", self.id)

    def reconcile(self, balance="1129.90"):
        self.fix("""UPDATE bank_reconciliation_periods SET status='completed', book_balance=%s, signed_off_by=%s,
            signed_off_at='2026-12-03T01:00:00Z' WHERE id=%s""", balance, self.people["accountant"]["id"], self.period)

    def finish(self):
        self.match_all()
        self.approve_all()
        self.reconcile()

    def backdate(self, amount, day=29):
        with self.connect() as db:
            self.db = db
            self.journal(date(2026, 11, day), "Backdated", amount)

    @property
    def november(self):
        return self.periods[(2026, 11)]

    def run(self, **payload):
        return job.run({"tenant_id": self.id, "payload": payload})

    def daily(self):
        return next(item for item in self.run()["boards"] if item["period"] == "2026-11")

    def steps(self, period=None):
        return {row["step_key"]: row for row in self.rows(
            "SELECT * FROM close_steps WHERE tenant_id=%s AND period_id=%s ORDER BY position", self.id,
            period or self.november)}

    def get(self, label="local_admin", period="2026-11"):
        response = self.world["client"].get(URL, params={"period": period}, headers=self.headers(label))
        assert response.status_code == 200, response.text
        return response.json()

    def shown(self, **kwargs):
        return {step["key"]: step for step in self.get(**kwargs)["steps"]}

    def post(self, step, what="sign", label="local_admin", period="2026-11", revision=None, **body):
        if revision is None:
            row = self.steps().get(step)
            revision = row["revision"] if row else 0
        return self.world["client"].post(f"{URL}/{period}/steps/{step}/{what}", headers=self.headers(label),
                                         json={"expectedRevision": revision, **body})

    def signed(self, *steps, label="local_admin"):
        for step in steps:
            response = self.post(step, label=label)
            assert response.status_code == 200, (step, response.text)

    def refusal(self, *args, **kwargs):
        response = self.post(*args, **kwargs)
        detail = response.json()["detail"]
        assert detail["requestId"] == response.headers["x-request-id"], detail
        return response.status_code, detail["code"]

    def lane(self, mode="live"):
        with self.connect() as db, proven():
            settings = policy_store.snapshot(db, self.id)["settings"]
            confirm = policy.lane_figures(lane_registry.registry()[LANE], settings) if mode == "live" else None
            policy_store.set_lane(db, self.people["local_admin"], self.id, LANE, mode, confirm=confirm)

    def pause(self, *key):
        with self.connect() as db:
            policy_store.pause(db, self.people["local_admin"], self.id, policy_store.stop_key(*key), "Synthetic stop")

    def log(self, action="close.%"):
        return self.rows("""SELECT a.action, a.actor_role, a.actor_id, a.agent_key, a.lane, a.tier, a.effect_class,
                a.subject_id, e.event_type, e.reason, e.detail
            FROM agent_actions a JOIN agent_action_events e ON e.action_id=a.id AND e.tenant_id=a.tenant_id
            WHERE a.tenant_id=%s AND a.action LIKE %s ORDER BY e.seq""", self.id, action)

    def jobs(self):
        return self.rows("SELECT * FROM agent_jobs WHERE tenant_id=%s AND job_type=%s ORDER BY created_at, id", self.id,
                         board.JOB_TYPE)

    def ledger_rows(self):
        return self.rows("""SELECT j.id, j.status, l.id AS line, l.debit, l.credit FROM journal_headers j
            JOIN journal_lines l ON l.journal_id=j.id WHERE j.tenant_id=%s ORDER BY j.id, l.id""", self.id)

    def chained(self):
        with self.connect() as db:
            return all(report.ok for report in ledger.verify_company(db, self.id))


@pytest.fixture
def clock(monkeypatch):
    """The company's date. Tests move it."""
    now = {"today": TODAY}
    monkeypatch.setattr(board, "company_today", lambda db, tenant_id: now["today"])
    return now


@pytest.fixture
def books(world, clock, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.delenv("AI_ASSIST", raising=False)
    monkeypatch.setattr(job, "_connect", world["connect"])
    company = Books(world)
    yield company
    with world["connect"]() as db:  # jobs left waiting must not reach another test's queue
        db.execute("DELETE FROM agent_jobs WHERE tenant_id=%s", (company.id,))


# ------------------------------------------------------------------------------------------------ the board

def test_each_open_period_gets_one_board_and_a_closed_one_none(books):
    books.fix("UPDATE accounting_periods SET status='closed' WHERE id=%s", books.periods[(2026, 10)])
    assert [item["period"] for item in books.run()["boards"]] == ["2026-11", "2026-12"]
    books.run()
    keys = [step.key for step in templates.STEPS if not step.optional]
    for month, count in ((10, 0), (11, len(keys)), (12, len(keys))):
        assert list(books.steps(books.periods[(2026, month)])) == keys[:count]
    steps = books.steps()
    assert (steps["payroll"]["owner_role"], steps["fixed_assets"]["owner_role"]) == ("accountant", "accountant")
    assert steps["final_review"]["owner_role"] == "local_admin"
    assert steps["final_review"]["due_on"] == END + timedelta(days=7)
    assert len(books.log("close.open_board")) == 2 and books.chained()


def test_the_coded_steps_carry_the_close_pages_own_answers(books):
    books.run()
    with books.connect() as db:
        page = service.build_close(db, books.people["local_admin"], "2026-11", today=TODAY)
    steps, shown = books.steps(), books.shown()
    for check in page["checks"]:
        assert (steps[check["key"]]["check_status"], steps[check["key"]]["check_count"]) == (check["status"], check["count"])
        assert shown[check["key"]]["check"]["detail"] == check["detail"]
        assert steps[check["key"]]["status"] == {"pass": "ready", "fail": "open", "off": "off"}[check["status"]]
    assert {check["status"] for check in page["checks"]} == {"pass", "fail", "off"}


def test_the_board_reads_the_same_before_any_run_and_with_agents_off_and_writes_nothing(books, monkeypatch):
    monkeypatch.setenv("AGENTS", "off")
    assert books.run() == {"boards": [], "skipped": "agents_off"}
    before = books.get()
    assert books.steps() == {} and books.log() == []
    monkeypatch.setenv("AGENTS", "on")
    books.run()
    assert [(step["key"], step["status"]) for step in books.get()["steps"]] == [
        (step["key"], step["status"]) for step in before["steps"]]


def test_what_the_screen_needs_is_there_with_exceptions_first(books, clock):
    books.finish()
    books.backdate("-5000.00")  # the bank account is below zero
    clock["today"] = END + timedelta(days=6)
    found = books.get("accountant")
    assert found["exceptions"] == [step["key"] for step in found["steps"][:len(found["exceptions"])]]
    first = found["steps"][0]
    assert first["exception"] and not found["steps"][-1]["exception"]
    steps = {step["key"]: step for step in found["steps"]}
    cash = steps["bank_cash_positive"]
    assert (cash["status"], cash["waitingFor"], cash["overdue"], cash["dueOn"]) == ("open", "check", True, "2026-12-05")
    assert cash["owner"] == {"role": "accountant", "agentKey": None, "name": "Accountant"}
    with books.connect() as db:  # the close page's own figure, to the sen
        page = service.build_close(db, books.people["accountant"], "2026-11", today=clock["today"])
    assert cash["check"]["evidence"] == next(c for c in page["checks"] if c["key"] == "bank_cash_positive")["evidence"]
    assert steps["reconciliation_done"]["owner"]["agentKey"] == "close"
    assert steps["payroll"]["canSign"] and not steps["final_review"]["canSign"]
    assert steps["final_review"]["waitingFor"] == "earlier_steps"
    assert steps["fraud_explained"]["status"] == "off" and not steps["fraud_explained"]["exception"]
    assert found["sources"][0]["key"] == "bank" and found["sources"][0]["read"]
    assert {item["code"] for item in found["periods"]} == {"2026-10", "2026-11", "2026-12"}


def test_a_calendar_month_with_no_period_has_no_board_to_sign(books):
    found = books.get(period="2027-03")
    assert (found["period"]["periodId"], found["steps"], found["live"]) == (None, [], False)
    assert books.refusal("payroll", period="2027-03") == (409, "CLOSE_NO_PERIOD")
    assert books.refusal("payroll", period="nope") == (404, "CLOSE_PERIOD_NOT_FOUND")


def test_a_period_with_no_books_at_all_still_works(books, clock):
    clock["today"] = date(2027, 1, 5)
    books.run()
    steps = books.steps(books.periods[(2026, 12)])
    assert steps["documents_reviewed"]["status"] in ("ready", "open") and steps["payroll"]["status"] == "ready"


# ------------------------------------------------------------------------------------------------ a person signs

def test_a_persons_signature_records_who_and_when_in_their_own_name(books):
    response = books.post("payroll", label="accountant", note="Checked against the payslips")
    assert response.status_code == 200, response.text
    row, accountant = books.steps()["payroll"], books.people["accountant"]
    assert (row["status"], row["done_by"], row["done_by_role"], row["done_on"]) == ("done", accountant["id"], "accountant",
                                                                                    TODAY)
    assert row["done_at"] is not None
    (entry,) = books.log("close.sign_step")
    assert (entry["actor_id"], entry["event_type"], entry["reason"]) == (accountant["id"], "executed",
                                                                         "Checked against the payslips")
    step = next(step for step in response.json()["steps"] if step["key"] == "payroll")
    assert step["doneBy"] == {"kind": "person", "role": "accountant", "name": accountant["name"], "agentKey": None}
    assert step["canReopen"] and not step["canSign"]
    assert books.refusal("payroll") == (409, "CLOSE_STEP_ALREADY_DONE") and books.chained()


def test_what_a_person_may_not_sign(books, clock):
    assert books.refusal("bank_matched") == (409, "CLOSE_STEP_CHECK_FAILS")
    assert books.refusal("fraud_explained") == (409, "CLOSE_STEP_CHECK_OFF")
    assert books.refusal("final_review", label="accountant") == (403, "CLOSE_STEP_ROLE")
    assert books.refusal("final_review") == (409, "CLOSE_STEP_NOT_READY")
    assert books.refusal("no_such_step") == (404, "CLOSE_STEP_NOT_FOUND")
    assert books.refusal("payroll", revision=7) == (409, "CLOSE_STEP_CHANGED")
    clock["today"] = END
    assert books.refusal("payroll") == (409, "CLOSE_PERIOD_NOT_ENDED")
    assert books.refusal("payroll", label="super_admin") == (403, "SUPER_ADMIN_NOT_ALLOWED")
    assert books.steps() == {} and books.log() == []  # a refusal keeps nothing


def test_reopening_needs_a_reason_is_recorded_and_reopens_the_final_review(books):
    books.finish()
    books.signed("documents_reviewed", "records_posted", "bank_matched", "reconciliation_done", "bank_cash_positive",
                 "suspense_empty", "fixed_assets", "payroll", "final_review")
    assert books.get()["metrics"] == {"ready": True, "readyOn": "2026-12-04", "daysFromPeriodEndToReady": 4,
                                      "stepsReopened": 0, "reopenings": 0, "stepsDone": 9, "stepsCounted": 10}
    assert books.refusal("payroll", "reopen", reason="   ") == (422, "CLOSE_REASON_REQUIRED")
    response = books.post("payroll", "reopen", label="accountant", reason="A payslip was missing")
    assert response.status_code == 200, response.text
    steps = books.steps()
    assert (steps["payroll"]["status"], steps["payroll"]["reopened_count"], steps["payroll"]["reopen_reason"]) == (
        "ready", 1, "A payslip was missing")
    assert steps["payroll"]["done_by"] is None
    assert (steps["final_review"]["status"], steps["final_review"]["reopened_count"]) == ("open", 1)
    (entry,) = books.log("close.reopen_step")
    assert (entry["actor_id"], entry["reason"]) == (books.people["accountant"]["id"], "A payslip was missing")
    found = response.json()
    assert found["metrics"]["stepsReopened"] == 2 and not found["metrics"]["ready"]
    assert "payroll" in found["exceptions"]
    assert books.refusal("payroll", "reopen", reason="again") == (409, "CLOSE_STEP_NOT_DONE") and books.chained()


def test_a_done_step_stops_being_done_when_its_check_fails_on_screen_at_once_and_in_the_next_run(books):
    books.finish()
    books.signed("bank_cash_positive")
    books.backdate("-5000.00")
    shown = books.shown()["bank_cash_positive"]
    assert (shown["status"], shown["changedSinceLastRun"], shown["doneBy"]) == ("open", "check_failed", None)
    assert books.steps()["bank_cash_positive"]["status"] == "done"  # reading changed nothing
    books.run()
    row = books.steps()["bank_cash_positive"]
    assert (row["status"], row["reopened_count"], row["done_by"]) == ("open", 1, None)
    entry = next(item for item in books.log("close.update_step") if item["subject_id"] == str(row["id"])
                 and item["detail"]["from"] == "done")
    assert entry["actor_role"] == "system" and entry["detail"]["why"] == "check_failed"
    assert entry["reason"].startswith("The check no longer passes.")


def test_two_people_signing_at_once_leave_one_signature_and_one_job(books):
    books.run()
    gate, answers = threading.Barrier(2), []

    def sign(label):
        with books.connect() as db:
            gate.wait()
            try:
                board.sign(db, books.people[label], books.november, "fixed_assets", expected_revision=0)
                answers.append("signed")
            except board.BoardRefusal as refused:
                db.rollback()
                answers.append(refused.code)
    threads = [threading.Thread(target=sign, args=(label,)) for label in ("accountant", "local_admin")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(answers) == ["CLOSE_STEP_CHANGED", "signed"]
    assert len(books.log("close.sign_step")) == 1 and len(books.jobs()) == 1


def test_another_companys_board_cannot_be_reached(books, world):  # noqa: F811
    other = Books(world)
    books.run()
    with books.connect() as db:
        with pytest.raises(board.BoardRefusal) as refused:
            board.sign(db, other.people["local_admin"], books.november, "payroll", expected_revision=0)
        db.rollback()
        assert refused.value.status_code == 404
        assert board.provable(db, other.id, books.steps()["reconciliation_done"]["id"]) is False
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # nor can a row be made that joins the two
            db.execute("""INSERT INTO close_steps(tenant_id, period_id, step_key, kind, position, blocking, owner_role, due_on)
                VALUES (%s,%s,'x','person',1,true,'accountant','2026-12-01')""", (other.id, books.november))
        db.rollback()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            db.execute("""UPDATE close_steps SET status='done', done_by=%s, done_by_role='accountant', done_at=now(),
                done_on='2026-12-04' WHERE id=%s""", (other.people["accountant"]["id"], books.steps()["payroll"]["id"]))


# ------------------------------------------------------------------------------------------------ the agent

def _ready_with_pack(books, lane=True):
    books.finish()
    made = books.build()
    if lane:
        books.lane()
    return made


def test_with_the_lane_off_as_it_ships_the_agent_ticks_nothing(books):
    made = _ready_with_pack(books, lane=False)
    assert books.daily()["ticked"] == []
    assert books.steps()["reconciliation_done"]["status"] == "ready" and books.log("close.complete_step") == []
    shown = books.shown()["reconciliation_done"]
    assert [item["id"] for item in shown["packs"]] == [made["id"]] and shown["canSign"]
    books.signed("reconciliation_done")  # a person signs it, and the pack is kept with the signature
    assert [str(i) for i in books.steps()["reconciliation_done"]["pack_ids"]] == [made["id"]]


def test_the_agent_ticks_the_one_step_a_pack_proves_and_no_other(books):
    before = books.ledger_rows()
    made = _ready_with_pack(books)
    assert books.daily()["ticked"] == ["reconciliation_done"]
    steps = books.steps()
    assert {key for key, row in steps.items() if row["status"] == "done"} == {"reconciliation_done"}
    row = steps["reconciliation_done"]
    assert row["done_by_role"] == "agent" and [str(i) for i in row["pack_ids"]] == [made["id"]]
    (entry,) = books.log("close.complete_step")
    assert (entry["agent_key"], entry["lane"], entry["tier"], entry["effect_class"], entry["event_type"]) == (
        "close", LANE, "tier1", "status", "executed")
    assert books.shown()["reconciliation_done"]["doneBy"]["name"] == "Close agent"
    assert books.daily()["ticked"] == [] and len(books.log("close.complete_step")) == 1
    assert books.ledger_rows() == before and books.chained()
    assert books.rows("SELECT status FROM accounting_periods WHERE id=%s", books.november) == [{"status": "open"}]


@pytest.mark.parametrize("problem", ["no_pack", "failing_check", "pending_pack", "other_period", "books_changed",
                                     "second_account", "paused", "agents_off", "company_stopped", "not_ended"])
def test_the_agent_does_not_tick_when(books, clock, monkeypatch, problem):
    if problem == "no_pack":
        books.finish()
    elif problem == "failing_check":
        books.build()
    elif problem == "pending_pack":  # built before the reconciliation was signed off
        books.build()
        books.finish()
    elif problem == "other_period":
        books.finish()
        books.build(asOf="2026-12-31")
    else:
        books.finish()
        books.build()
    books.lane()
    if problem == "books_changed":
        books.backdate("-1.00")
    elif problem == "second_account":
        with books.connect() as db:
            db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,mapping_version,
                imported_by,row_count,status) VALUES (%s,'SYN-EVD-002',%s,'csv','evd-v1',%s,0,'confirmed')""",
                       (books.id, uuid.uuid4().hex * 2, books.admin))
            db.execute("""INSERT INTO bank_reconciliation_periods(tenant_id,bank_account_ref,starts_on,ends_on,
                opening_balance,closing_balance,book_balance,status,signed_off_by,signed_off_at)
                VALUES (%s,'SYN-EVD-002','2026-11-01','2026-11-30',0,0,0,'completed',%s,now())""", (books.id, books.admin))
    elif problem in ("paused", "company_stopped"):
        books.pause(*(("lane", LANE) if problem == "paused" else ("company",)))
    elif problem == "agents_off":
        monkeypatch.setenv("AGENTS", "off")
    elif problem == "not_ended":
        clock["today"] = END
    result = books.run()
    assert books.log("close.complete_step") == [], result
    assert books.steps().get("reconciliation_done", {}).get("status") != "done"


def _statement(books, balance):
    """The closing balance a person typed. The base books agree at 1,464.70."""
    books.fix("UPDATE bank_reconciliation_periods SET closing_balance=%s WHERE id=%s", balance, books.period)


def _build_as_before(books, monkeypatch):
    """A pack stored before a difference mattered: signed off, so "reviewed", whatever its figures say."""
    now = bank_reconciliation._review

    def before(period, report):
        return now(period, {**report, "summary": {**report["summary"], "difference": Decimal("0.00")}})

    with monkeypatch.context() as patch:
        patch.setattr(bank_reconciliation, "_review", before)
        made = books.build()
    assert made["review"]["status"] == "reviewed"
    return made


@pytest.mark.parametrize("balance", ["19464.70", "1464.71", "1464.69"])
@pytest.mark.parametrize("stored_before", [False, True])
def test_the_agent_does_not_tick_on_a_pack_with_a_difference(books, monkeypatch, balance, stored_before):
    books.finish()
    _statement(books, balance)
    if stored_before:
        _build_as_before(books, monkeypatch)
    else:
        assert books.build()["review"]["status"] == "pending"
    books.lane()
    assert books.daily()["ticked"] == [] and books.log("close.complete_step") == []
    step = books.steps()["reconciliation_done"]
    assert step["status"] == "ready"
    with books.connect() as db:
        assert board.provable(db, books.id, step["id"]) is False
        with pytest.raises(board.BoardRefusal) as refused:  # nor when a person approves the agent's proposal
            board.complete(db, books.people["local_admin"], step["id"], step["revision"])
        db.rollback()
    assert refused.value.code == "CLOSE_STEP_NO_PROOF"


def test_a_tick_that_rested_on_a_pack_with_a_difference_reopens_and_the_pack_is_not_edited(books, monkeypatch):
    books.finish()
    _statement(books, "1465.70")
    books.lane()
    now = bank_reconciliation._review
    monkeypatch.setattr(bank_reconciliation, "_review", lambda period, report: now(
        period, {**report, "summary": {**report["summary"], "difference": Decimal("0.00")}}))
    books.build()
    assert books.daily()["ticked"] == ["reconciliation_done"]
    kept = books.rows("SELECT * FROM evidence_packs WHERE tenant_id=%s", books.id)
    monkeypatch.setattr(bank_reconciliation, "_review", now)
    shown = books.shown()["reconciliation_done"]
    assert (shown["status"], shown["noteRequired"]) == ("ready", True)
    assert books.daily()["ticked"] == [] and books.steps()["reconciliation_done"]["status"] == "ready"
    assert books.rows("SELECT * FROM evidence_packs WHERE tenant_id=%s", books.id) == kept


@pytest.mark.parametrize("stored_before", [False, True])
def test_a_person_signs_over_a_difference_only_with_a_note(books, monkeypatch, stored_before):
    books.finish()
    _statement(books, "19464.70")
    _build_as_before(books, monkeypatch) if stored_before else books.build()
    reason = f"The newest evidence pack for {REF} shows a difference of RM 18,000.00."
    shown = books.shown()
    assert (shown["reconciliation_done"]["noteRequired"], shown["reconciliation_done"]["noteReason"]) == (True, reason)
    assert [key for key, step in shown.items() if step["noteRequired"]] == ["reconciliation_done"]
    for body in ({}, {"note": None}, {"note": ""}, {"note": " \t\n\u00a0 "}):
        response = books.post("reconciliation_done", **body)
        detail = response.json()["detail"]
        assert (response.status_code, detail["code"]) == (409, "CLOSE_NOTE_REQUIRED"), body
        assert reason in detail["message"] and "note" in detail["message"]
    assert books.log("close.sign_step") == []
    assert books.steps().get("reconciliation_done", {}).get("status") != "done"
    response = books.post("reconciliation_done", label="accountant", note="  Opening typed as a plain journal  ")
    assert response.status_code == 200, response.text
    (entry,) = books.log("close.sign_step")
    assert (entry["reason"], entry["detail"]["noteReason"]) == ("Opening typed as a plain journal", reason)
    row = books.steps()["reconciliation_done"]
    assert (row["status"], row["pack_ids"]) == ("done", [])
    done = books.shown()["reconciliation_done"]
    assert (done["noteRequired"], done["noteReason"]) == (False, None)


def test_a_pack_that_does_not_know_the_statement_balance_needs_a_note_too(books):
    held = books.rows("SELECT * FROM bank_reconciliation_periods WHERE id=%s", books.period)[0]
    books.fix("UPDATE bank_reconciliation_periods SET bank_account_ref='elsewhere' WHERE id=%s", books.period)
    books.build()
    books.fix("UPDATE bank_reconciliation_periods SET bank_account_ref=%s WHERE id=%s", held["bank_account_ref"], books.period)
    books.finish()
    shown = books.shown()["reconciliation_done"]
    assert shown["noteReason"] == f"The newest evidence pack for {REF} does not know the statement balance."
    assert books.refusal("reconciliation_done") == (409, "CLOSE_NOTE_REQUIRED")


def test_a_stored_pack_that_cannot_be_read_needs_a_note(books, monkeypatch):
    books.finish()
    books.build()

    def broken(content):
        raise PackError("The stored file is not a workbook.")

    monkeypatch.setattr(figures, "read_difference", broken)
    shown = books.shown()["reconciliation_done"]
    assert shown["noteReason"] == f"The newest evidence pack for {REF} cannot be read."
    assert books.refusal("reconciliation_done") == (409, "CLOSE_NOTE_REQUIRED")


def test_a_newer_pack_that_agrees_needs_no_note_and_neither_does_a_step_without_a_pack(books):
    books.finish()
    assert books.shown()["reconciliation_done"]["noteRequired"] is False  # no pack at all, as before
    _statement(books, "1465.70")
    books.build()
    assert books.shown()["reconciliation_done"]["noteRequired"] is True
    _statement(books, "1464.70")
    made = books.build()
    assert books.shown()["reconciliation_done"]["noteRequired"] is False
    books.signed("reconciliation_done")
    assert [str(i) for i in books.steps()["reconciliation_done"]["pack_ids"]] == [made["id"]]


def test_the_agent_never_signs_a_persons_step_or_a_step_a_person_reopened(books):
    _ready_with_pack(books)
    books.run()
    steps = books.steps()
    with books.connect() as db:
        agent = agent_actor(db, books.id, "close")
        for key in ("payroll", "fixed_assets", "final_review"):
            with pytest.raises(board.BoardRefusal) as refused:
                board.complete(db, agent, steps[key]["id"], steps[key]["revision"])
            assert refused.value.code == "CLOSE_STEP_NEEDS_PERSON"
            # Even a proposal of its own gets no tier it could run on.
            row = runner.propose(db, agent, board.ACTION, {"stepId": str(steps[key]["id"]), "expectedRevision": 0})
            assert row["tier"] == "tier3"
            with pytest.raises(runner.RunnerRefusal):
                runner.execute_as_agent(db, agent, row["id"])
            with pytest.raises(psycopg.errors.CheckViolation), db.transaction():  # and the table refuses it too
                db.execute("""UPDATE close_steps SET status='done', done_by=%s, done_by_role='agent', done_at=now(),
                    done_on='2026-12-04' WHERE id=%s""", (agent["id"], steps[key]["id"]))
        db.rollback()
    assert books.post("reconciliation_done", "reopen", reason="I want to look again").status_code == 200
    assert books.daily()["ticked"] == []
    shown = books.shown()["reconciliation_done"]
    assert (shown["status"], shown["personOnly"]) == ("ready", True)
    books.signed("reconciliation_done", label="accountant")
    assert books.steps()["reconciliation_done"]["done_by_role"] == "accountant"


def test_an_agents_tick_reopens_when_the_books_leave_its_pack_behind(books):
    _ready_with_pack(books)
    books.run()
    books.backdate("-1.00")
    shown = books.shown()["reconciliation_done"]
    assert (shown["status"], shown["changedSinceLastRun"], shown["packs"]) == ("ready", "proof_changed", [])
    assert books.daily()["ticked"] == []
    row = books.steps()["reconciliation_done"]
    assert (row["status"], row["reopened_count"], row["reopen_reason"]) == (
        "ready", 1, "The evidence pack no longer matches the books.")


# ------------------------------------------------------------------------------------------------ the queue

def _claim(books):
    with books.connect() as db:
        db.execute("UPDATE agent_jobs SET run_after=now()-interval '1 day' WHERE tenant_id=%s AND status='queued'", (books.id,))
    return dispatcher.run_one({job.JOB_TYPE: dispatcher.discover()[job.JOB_TYPE]}, connect=books.connect)


def test_each_completion_queues_the_next_step_once_and_the_daily_job_is_scheduled(books):
    books.signed("fixed_assets")
    (first,) = books.jobs()
    assert first["payload"] == {"periodId": str(books.november), "stepKey": "payroll", "after": "fixed_assets", "revision": 1}
    assert _claim(books) is not None and books.jobs()[0]["status"] == "succeeded"
    with books.connect() as db:  # a retry of the same completion, after its job has finished
        period = board.lock_period(db, books.id, books.november)
        rows = board._rows(db, books.id, period)
        assert board.enqueue_next(db, books.id, period, rows, books.steps()["fixed_assets"]) is False
    assert books.post("fixed_assets", "reopen", reason="Again").status_code == 200
    books.signed("fixed_assets")  # a new completion is a new job
    assert [item["payload"]["revision"] for item in books.jobs()] == [1, 3]
    handler = dispatcher.discover()[job.JOB_TYPE]
    assert (handler.agent, handler.every) == ("close", timedelta(days=1))


def test_the_job_a_completion_queues_lets_the_agent_tick_its_step(books):
    _ready_with_pack(books)
    books.signed("bank_matched")
    (queued,) = books.jobs()
    assert queued["payload"]["stepKey"] == "reconciliation_done"
    _claim(books)
    assert books.steps()["reconciliation_done"]["done_by_role"] == "agent"
    assert books.jobs()[-1]["payload"]["stepKey"] == "bank_cash_positive"


def test_a_job_for_a_period_closed_or_a_company_stopped_since_does_nothing(books):
    _ready_with_pack(books)
    books.fix("UPDATE accounting_periods SET status='closed' WHERE id=%s", books.november)
    assert books.run(periodId=str(books.november), stepKey="reconciliation_done")["boards"] == [
        {"period": "2026-11", "skipped": "period_not_open"}]
    assert books.run(periodId=str(uuid.uuid4()))["boards"][0]["skipped"] == "period_not_open"
    books.fix("UPDATE accounting_periods SET status='open' WHERE id=%s", books.november)
    books.pause("agent", "close")
    assert books.run() == {"boards": [], "skipped": "stopped"}
    assert books.steps() == {}


def test_a_closed_period_keeps_its_board_as_it_was_left_and_unfinished_steps_do_not_stop_the_sign_off(books):
    books.finish()
    books.signed("payroll")
    with books.connect() as db:  # today's sign-off, with the final review not signed
        assert service.sign_off(db, books.people["local_admin"], "2026-11", None, today=TODAY)["closed"]
    found = books.get()
    steps = {step["key"]: step for step in found["steps"]}
    assert (found["live"], steps["payroll"]["status"], steps["final_review"]["status"]) == (False, "done", "open")
    assert not any(step["canSign"] or step["canReopen"] for step in found["steps"])
    assert books.refusal("fixed_assets") == (409, "CLOSE_PERIOD_CLOSED")
    assert books.refusal("payroll", "reopen", reason="Late") == (409, "CLOSE_PERIOD_CLOSED")


def test_a_period_closing_while_a_person_signs_is_seen(books):
    books.run()
    codes = []

    def sign():
        with books.connect() as db:
            try:
                board.sign(db, books.people["accountant"], books.november, "payroll", expected_revision=0)
            except board.BoardRefusal as refused:
                db.rollback()
                codes.append(refused.code)
    with books.connect() as db:
        db.execute("SELECT 1 FROM accounting_periods WHERE id=%s FOR UPDATE", (books.november,))
        thread = threading.Thread(target=sign)
        thread.start()
        thread.join(0.5)
        assert thread.is_alive()  # it waits for the period's row
        db.execute("UPDATE accounting_periods SET status='closed' WHERE id=%s", (books.november,))
    thread.join(30)
    assert codes == ["CLOSE_PERIOD_CLOSED"]


# ------------------------------------------------------------------------------------------------ the measure

def test_the_replay_of_a_past_period_day_by_day(books, clock, capsys):
    """29 November to 12 December. Each day the books change, the daily job runs and people sign what is ready. Then the
    board, stored and shown, is compared with the books: the close page's own checks and the pack's own input."""
    books.lane()

    def rework():  # a backdated entry: the reconciliation is signed off again on the new balance, and a new pack built
        books.reconcile("1128.90")
        books.build()
    events = {date(2026, 12, 1): books.approve_all, date(2026, 12, 2): books.match_all, date(2026, 12, 3): books.reconcile,
              date(2026, 12, 4): books.build, date(2026, 12, 6): lambda: books.backdate("-1.00"),
              date(2026, 12, 8): rework, date(2026, 12, 9): lambda: books.backdate("-5000.00", 28),
              date(2026, 12, 10): lambda: (books.backdate("5000.00", 28), rework())}
    signing = [step.key for step in templates.STEPS if step.key != "reconciliation_done"]
    history, wrong, ready_days = [], [], []
    for offset in range(14):
        today = clock["today"] = date(2026, 11, 29) + timedelta(days=offset)
        if today in events:
            events[today]()
        books.run()
        for key in signing:
            step = books.shown().get(key)
            if step and step["canSign"]:
                books.signed(key)
        books.run()
        with books.connect() as db:
            truth = {check["key"]: check["status"] for check in service.build_close(
                db, books.people["local_admin"], "2026-11", today=today)["checks"]}
            period = next(item for item in board.open_periods(db, books.id) if item.code == "2026-11")
            proven = board.proof(db, books.id, period, "bank_reconciliation") is not None
        shown = books.get()
        for name, done in (("stored", {k: r["done_by_role"] for k, r in books.steps().items() if r["status"] == "done"}),
                           ("shown", {s["key"]: s["doneBy"]["role"] for s in shown["steps"] if s["status"] == "done"})):
            wrong += [(today, name, key) for key, role in done.items()
                      if today <= END or truth.get(key, "pass") != "pass" or (role == "agent" and not proven)]
        history.append((today.isoformat(), len(done), shown["metrics"]["ready"], shown["metrics"]["reopenings"]))
        if shown["metrics"]["ready"]:
            ready_days.append(today)
    final = shown["metrics"]
    with capsys.disabled():
        print("\nAG-34 replay (day, steps done, ready, reopenings):", *history, f"wrong={wrong}", final, sep="\n  ")
    assert wrong == []
    assert history[0][1] == history[1][1] == 0  # nothing before the period ended
    assert ready_days[0] == date(2026, 12, 4) and ready_days[-1] == date(2026, 12, 12)
    assert not {date(2026, 12, 6), date(2026, 12, 7), date(2026, 12, 9)} & set(ready_days)
    assert (final["ready"], final["daysFromPeriodEndToReady"]) == (True, 10)
    reopened = {key: row["reopened_count"] for key, row in books.steps().items() if row["reopened_count"]}
    assert final["stepsReopened"] == len(reopened) and final["reopenings"] == sum(reopened.values())
    assert set(reopened) == {"reconciliation_done", "bank_cash_positive", "final_review"}
    assert books.chained()


# ------------------------------------------------------------------------------------------------ schema

def test_the_migration_is_in_the_schema_file_and_runs_twice(books):
    text = (MIGRATIONS / "20261226_close_steps.sql").read_text(encoding="utf-8")
    books.signed("payroll")
    before = books.steps()
    with books.connect() as db:
        db.execute(text)
        db.execute(text)
    assert books.steps() == before
    assert text.strip() in SCHEMA.read_text(encoding="utf-8-sig")


def test_the_demo_reset_removes_one_companys_board_only(books, world):  # noqa: F811
    other = Books(world)
    for company in (books, other):
        company.signed("payroll")
    with books.connect() as db:
        knt_reset.wipe(db, books.id)
    count = "SELECT count(*) AS n FROM close_steps WHERE tenant_id=%s"
    assert books.rows(count, books.id) == [{"n": 0}] and books.rows(count, other.id)[0]["n"] > 0


def test_every_write_needs_the_request_header(books):
    headers = {key: value for key, value in books.headers("local_admin").items() if key not in HEADERS}
    response = books.world["client"].post(f"{URL}/2026-11/steps/payroll/sign", headers=headers, json={"expectedRevision": 0})
    assert response.status_code == 403
