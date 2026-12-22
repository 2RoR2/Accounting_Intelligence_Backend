"""AG-38 fixes with AG-28, AG-39 and SEC-06 beside them: the Bills agent, the batch job and a stop or a cap that race
(docs/specs/AG-38.md, "Fixes after the independent review").

The company, the bills and the ``bill.prepare`` lane are those of ``test_agent_bill_prepare_postgres.py``: the lane is
live only inside these tests. Waiting is read from ``pg_locks``. Synthetic data.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest

from services.agents import batches, dispatcher, ledger, policy_store, runner
from services.agents.jobs import batch_prepare
from services.agents.lanes import bill_prepare
from services.agents.playbooks import bills
from services.agents.principals import agent_actor
from services.routes.agents import platform_hold
from tests.integration.test_agent_bill_prepare_postgres import (  # noqa: F401  (pytest fixtures)
    _bill,
    _one,
    _status,
    _switch_on,
    books,
    company,
    database,
    live,
)

pytestmark = pytest.mark.runtime_defaults


class _Beside:
    """``work(db)`` on its own connection in a thread, committed when it returns."""

    def __init__(self, books, work):
        self.books, self.work, self.pid, self.result, self.error = books, work, None, None, None
        self.thread = threading.Thread(target=self._call, daemon=True)

    def _call(self):
        try:
            with self.books["connect"]() as db:
                self.pid = db.info.backend_pid
                self.result = self.work(db)
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            self.error = exc

    def until_it_waits(self, timeout=15.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end and self.thread.is_alive():
            if self.pid and _one(self.books, "SELECT 1 FROM pg_locks WHERE pid=%s AND NOT granted", self.pid):
                return
            time.sleep(0.02)
        raise AssertionError(f"it never waited for a lock: {self.result} {self.error!r}")

    def done(self):
        self.thread.join(20)
        assert not self.thread.is_alive(), "the other connection is still waiting"
        if self.error:
            raise self.error
        return self.result


@contextmanager
def _started(books, work):
    beside = _Beside(books, work)
    beside.thread.start()
    try:
        yield beside
    finally:
        beside.thread.join(20)


def _prepare(books, document, revision):
    return lambda db: bills.propose(db, books["tenant"], document, revision)


def _take_row(db, document):
    """What an agent's run does with its record."""
    db.execute("SET LOCAL lock_timeout = '10s'")
    db.execute("SELECT id FROM documents WHERE id=%s FOR UPDATE", (document,))


# ------------------------------------------------------------------------------------------------ the lock order

def test_a_run_a_pause_and_the_bills_job_do_not_wait_for_each_other(live):
    """A run holds the stops shared and needs the bill's row; a pause waits for the run; the bills job comes last. When
    the job took the row before the stop locks, all three stood still until PostgreSQL's deadlock check let the job
    overtake the pause, and the bill was submitted after the stop was asked for."""
    document, revision = _bill(live)
    with live["connect"]() as run:
        policy_store.share_stops(run, live["tenant"])
        with _started(live, lambda db: policy_store.pause(db, live["admin_user"], live["tenant"],
                                                          policy_store.stop_key("company"), "synthetic")) as pause:
            pause.until_it_waits()
            with _started(live, _prepare(live, document, revision)) as job:
                job.until_it_waits()
                _take_row(run, document)
                run.commit()
                pause.done()
                assert job.done() == {"status": bills.STOPPED}
    assert _status(live, document) == "extracted"


def test_a_run_and_the_bills_job_on_one_bill_do_not_wait_for_each_other(live):
    """Every run takes the agent log's lock before its record's row, so the bills job must too."""
    document, revision = _bill(live)
    with live["connect"]() as run:
        ledger.lock(run, live["tenant"])
        with _started(live, _prepare(live, document, revision)) as job:
            job.until_it_waits()
            _take_row(run, document)
            run.commit()
            assert job.done()["submitted"] is True
    assert _status(live, document) == "in_review"


# ------------------------------------------------------------------------------------------------ the value cap

def _decide(db, books, document, revision):
    """The lane's decision to submit one bill."""
    tenant = books["tenant"]
    found = bills._eligible(db, tenant, document, revision)
    submit = bills.build(db, tenant, found, policy_store.snapshot(db, tenant))["steps"][0]
    assert bills.runnable(submit), submit["reasons"]
    return submit


def _store(db, books, document, submit):
    """The decision stored but not run yet, as ``bills._act`` stores it."""
    return ledger.append_action(
        db, agent_actor(db, books["tenant"], "bills"), action=bill_prepare.ACTION, effect_class="status", tier=submit["tier"],
        mode="live", subject=("document", document), arguments=submit["arguments"],
        evidence={"amount": submit_amount(db, document)}, lane=submit["lane"], lane_owner_id=submit["laneOwnerId"],
        reasons=submit["reasons"], policy=submit["policy"])


def submit_amount(db, document) -> str:
    return str(db.execute("""SELECT current_value FROM field_predictions WHERE document_id=%s
        AND field_key='total'""", (document,)).fetchone()["current_value"])


def test_the_daily_value_cap_holds_when_the_submission_runs(books):
    """Two bills decided at the same moment, each within the cap: only one of them still fits when they run."""
    first, second = _bill(books), _bill(books)
    with books["connect"]() as db:
        amounts = [Decimal(submit_amount(db, item[0])) for item in (first, second)]
    _switch_on(books, dailyCapValue=f"{sum(amounts) - 1:.2f}")
    with books["connect"]() as db:
        decisions = [_decide(db, books, *item) for item in (first, second)]  # both before either is stored
        rows = [_store(db, books, item[0], submit) for item, submit in zip((first, second), decisions, strict=True)]
    with books["connect"]() as db:
        agent = agent_actor(db, books["tenant"], "bills")
        assert runner.execute_as_agent(db, agent, rows[0]["id"]).status == "executed"
    with books["connect"]() as db, pytest.raises(runner.RunnerRefusal) as refused:
        runner.execute_as_agent(db, agent, rows[1]["id"])
    assert (refused.value.code, refused.value.why) == ("AGENT_ACTION_DAILY_CAP", "daily_value")
    assert [_status(books, item[0]) for item in (first, second)] == ["in_review", "extracted"]


def test_only_the_bills_agents_own_figure_counts(live):
    """An amount in another action's evidence is not the lane's value."""
    document, revision = _bill(live)
    with live["connect"]() as db:
        bills.propose(db, live["tenant"], document, revision)
        expected = Decimal(submit_amount(db, document))
        assert policy_store.usage(db, live["tenant"])[bill_prepare.NAME] == {"items": 1, "value": expected}
        for key, action in (("bank", bill_prepare.ACTION), ("bills", "document.approve_under_policy")):
            ledger.append_action(db, agent_actor(db, live["tenant"], key), action=action, effect_class="status",
                                 tier="tier1", mode="live", subject=("document", document),
                                 arguments={"documentId": document, "contentRevision": revision},
                                 evidence={"amount": "999.00"}, lane=bill_prepare.NAME, reasons=["synthetic"])
        # The other agent's submission is the lane's own action, so it is an item; the approval is not (AG-26).
        assert policy_store.usage(db, live["tenant"])[bill_prepare.NAME] == {"items": 2, "value": expected}


# ------------------------------------------------------------------------------------------------ AG-39's batch job

@pytest.mark.parametrize("scope", ["company", "all"])
def test_a_platform_hold_waits_for_the_batch_job(books, monkeypatch, scope):
    monkeypatch.setattr(batch_prepare, "_connect", books["connect"])
    monkeypatch.setattr(dispatcher, "enabled", lambda: True)
    placed = []
    with books["connect"]() as db:
        platform_admin = db.execute("""INSERT INTO users(email,password_hash,name,role)
            VALUES (%s,'unused','Synthetic platform admin','super_admin') RETURNING *""",
                                    (f"platform-{uuid4().hex}@example.test",)).fetchone()

    def prepare(db, tenant_id):  # a hold is placed while the batch is being prepared
        with books["connect"]() as other:
            other.execute("SET lock_timeout = '300ms'")
            try:
                platform_hold.place(other, platform_admin, scope, books["tenant"] if scope == "company" else None,
                                    "synthetic hold")
            except psycopg.errors.LockNotAvailable:
                placed.append("waited")
            other.rollback()
        return []
    monkeypatch.setattr(batches, "prepare", prepare)
    assert batch_prepare.run({"tenant_id": books["tenant"]}) == {"prepared": 0}
    assert placed == ["waited"]
