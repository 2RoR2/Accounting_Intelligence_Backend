"""AG-38, fixes after the independent review: a stop, a cap or a claim that races an agent's run (docs/specs/AG-38.md).

Each test puts two connections in the order the review describes and fails on the code as AG-38 merged it. The company,
the test action (``memo.draft``) and its lane (``memo.test_only``) are those of ``test_agent_stops_postgres.py``; no
shipped lane is switched on. Waiting is read from ``pg_locks``, never guessed with a sleep. Synthetic data.
"""
# ruff: noqa: F811  (the module's fixture is imported, and tests take it as a parameter of the same name)
from __future__ import annotations

import dataclasses
import threading
import time
from contextlib import contextmanager

import psycopg
import pytest

from services.agents import dispatcher, lanes, policy, policy_store, runner
from services.agents.jobs import outcomes
from services.agents.registry import Registry, default_registry
from services.routes.agents import platform_hold
from tests.integration.test_agent_stops_postgres import (  # noqa: F401  (pytest fixture)
    JOB,
    LANE,
    TEST_LANES,
    _document,
    _events,
    _job,
    _lift,
    _propose,
    _refused,
    _run,
    _switch,
    _switch_live,
    world,
)

pytestmark = pytest.mark.runtime_defaults


@pytest.fixture(autouse=True)
def live_lane(world):
    """Every test starts with the test lane live at the default figures and nothing stopped."""
    company = world["a"]
    _document(world, company)  # a reader in use, which the lane is confirmed with
    with world["connect"]() as db:
        state = policy_store.snapshot(db, company["id"])
    if not policy.lane_status(TEST_LANES[LANE], state)[0]:
        _switch_live(world, company)


def _admin(world):
    return world["a"]["people"]["admin"]


def _place(db, world, tenant_id):
    return platform_hold.place(db, world["super_admin"], "company" if tenant_id else "all", tenant_id,
                               "AG-38 synthetic hold")


def _waits(world, pid, timeout=10.0):
    """Until the backend ``pid`` waits for a lock."""
    end = time.monotonic() + timeout
    with world["connect"](autocommit=True) as db:
        while time.monotonic() < end:
            if db.execute("SELECT 1 FROM pg_locks WHERE pid=%s AND NOT granted", (pid,)).fetchone():
                return
            time.sleep(0.02)
    raise AssertionError("the other connection never waited for a lock")


@contextmanager
def _beside(work):
    """Run ``work()`` in a thread; what it returned or raised is in the dict after the block."""
    out: dict = {}

    def call():
        try:
            out["result"] = work()
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            out["error"] = exc
    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    try:
        yield out
    finally:
        thread.join(20)
    assert not thread.is_alive(), "the other connection is still waiting"


# ------------------------------------------------------------------------------------------------ 1. the clock

def test_a_lane_switched_off_after_the_run_began_is_seen(world):
    row = _propose(world, world["a"], _document(world, world["a"]))
    with world["connect"]() as running:
        running.execute("SELECT now()")  # the worker's transaction has begun
        with world["connect"]() as db:
            policy_store.set_lane(db, _admin(world), world["a"]["id"], LANE, "off")
        refused = _refused(lambda: runner.execute_as_agent(running, world["a"]["agents"]["bills"], row["id"]),
                           "AGENT_ACTION_STOPPED")
    assert refused.why == "stop:lane_off" and _events(world, row) == []


def test_settings_saved_while_a_lane_is_switched_off_do_not_switch_it_on_again(world):
    """The settings' own reads after the policy lock have the same fault: the older version is copied forward."""
    with world["connect"]() as saving:
        saving.execute("SELECT now()")  # this admin's transaction began first
        with world["connect"]() as db:
            policy_store.set_lane(db, _admin(world), world["a"]["id"], LANE, "off")
        policy_store.save_settings(saving, _admin(world), world["a"]["id"], {"messagesPerDay": 19})
    with world["connect"]() as db:
        snap = policy_store.snapshot(db, world["a"]["id"])
        policy_store.save_settings(db, _admin(world), world["a"]["id"], {"messagesPerDay": 20})
    assert snap["settings"]["messagesPerDay"] == 19
    assert snap["lanes"][LANE]["mode"] == "off"


# ------------------------------------------------------------------------------------------------ 2. the hold

@pytest.mark.parametrize("scope", ["company", "all"])
def test_a_platform_hold_waits_for_an_agent_run_in_progress(world, scope):
    tenant = world["a"]["id"] if scope == "company" else None
    with world["connect"]() as running:
        assert policy_store.stopped(running, world["a"]["id"], agent_key="bills", lane=LANE) == ()
        with world["connect"]() as holding:
            holding.execute("SET lock_timeout = '300ms'")
            with pytest.raises(psycopg.errors.LockNotAvailable):
                _place(holding, world, tenant)
    with world["connect"]() as db:  # once the run has ended, the hold goes through
        hold = _place(db, world, tenant)
    _lift(world, hold["id"])


def test_a_run_that_waited_for_a_hold_does_not_run(world):
    row = _propose(world, world["a"], _document(world, world["a"]))
    with world["connect"]() as holding:
        hold = _place(holding, world, world["a"]["id"])
        with world["connect"]() as running:
            with _beside(lambda: runner.execute_as_agent(running, world["a"]["agents"]["bills"], row["id"])) as out:
                _waits(world, running.info.backend_pid)
                holding.commit()
            running.rollback()
    _lift(world, hold["id"])
    assert isinstance(out.get("error"), runner.RunnerRefusal), out
    assert policy.STOP_COMPANY in out["error"].why and _events(world, row) == []


def _locks_in_order(world, work):
    """The named advisory locks ``work(db)`` takes, in order (rolled back)."""
    taken = []

    class Recording(psycopg.Connection):
        def execute(self, query, params=None, **kwargs):
            if isinstance(query, str) and "pg_advisory_xact_lock" in query:
                key = str(params[0]).split(":")[0]
                if key not in taken:
                    taken.append(key)
            return super().execute(query, params, **kwargs)

    with world["connect"]() as plain:
        dsn, password = plain.info.dsn, plain.info.password  # the dsn leaves the password out
    from psycopg.rows import dict_row
    with Recording.connect(dsn, password=password, row_factory=dict_row) as db:
        work(db)
        db.rollback()
    return taken


def test_every_writer_takes_the_locks_in_the_documented_order(world):
    company = world["a"]
    row = _propose(world, company, _document(world, company))
    run = _locks_in_order(world, lambda db: runner.execute_as_agent(db, company["agents"]["bills"], row["id"]))
    off = _locks_in_order(world, lambda db: policy_store.set_lane(db, _admin(world), company["id"], LANE, "off"))
    hold = _locks_in_order(world, lambda db: _place(db, world, company["id"]))
    order = [name.rstrip(":") for name in policy_store.LOCK_ORDER]
    for taken in (run, off, hold):
        assert taken and taken == sorted(taken, key=order.index), taken
    assert run[:3] == ["platform_holds", "agent_stops", "agent_action"]
    assert off == ["agent_stops", "autonomy_policies"] and hold == ["platform_holds"]


# ------------------------------------------------------------------------------------------------ 3. the caps

@pytest.fixture
def cap_of_one_more(world):
    """The lane may take one more item today."""
    company = world["a"]

    def settle(items):
        with world["connect"]() as db:
            settings = policy_store.snapshot(db, company["id"])["settings"]
            if settings["dailyCapItems"] != items:
                policy_store.save_settings(db, _admin(world), company["id"], {"dailyCapItems": items})
        _switch_live(world, company)
    with world["connect"]() as db:
        used = policy_store.snapshot(db, company["id"])["usage"].get(LANE, {"items": 0})["items"]
    settle(used + 1)
    yield
    settle(policy_store.DEFAULT_SETTINGS["dailyCapItems"])


def test_two_workers_at_once_do_not_pass_the_daily_cap(world, cap_of_one_more):
    """Both decide while the lane has room for one more; the second one to run is refused. Two proposals can only be
    decided at once when the action has no plan: with one, the log's lock comes first (AG-16, the test below)."""
    company = world["a"]
    memo = default_registry().action("memo.draft")
    no_plan = Registry({"memo.draft": dataclasses.replace(memo, plan=None)}, dict(default_registry().facts))
    first_doc, second_doc = _document(world, company), _document(world, company)
    agent = company["agents"]["bills"]
    with world["connect"]() as one, world["connect"]() as two:
        for db in (one, two):
            db.execute("SELECT 1")  # in a transaction, as in a job: the log's lock is kept until it ends
        first = runner.propose(one, agent, "memo.draft", {"documentId": first_doc}, registry=no_plan)  # holds the log

        def second():
            row = runner.propose(two, agent, "memo.draft", {"documentId": second_doc},
                                 registry=no_plan)  # decided, waits for the log
            assert row["tier"] == "tier1"
            return runner.execute_as_agent(two, agent, row["id"], registry=no_plan)
        with _beside(second) as out:
            _waits(world, two.info.backend_pid)
            assert runner.execute_as_agent(one, agent, first["id"], registry=no_plan).status == "executed"
            one.commit()
        two.rollback()
    assert isinstance(out.get("error"), runner.RunnerRefusal), out
    assert (out["error"].code, out["error"].why) == ("AGENT_ACTION_DAILY_CAP", "daily_items")


def test_an_action_with_a_plan_waits_and_is_decided_after_the_cap_is_used(world, cap_of_one_more):
    """AG-16: the proposal takes the log's lock before its plan, so the second one counts the first."""
    company = world["a"]
    first_doc, second_doc = _document(world, company), _document(world, company)
    agent = company["agents"]["bills"]
    with world["connect"]() as one, world["connect"]() as two:
        first = runner.propose(one, agent, "memo.draft", {"documentId": first_doc})
        with _beside(lambda: runner.propose(two, agent, "memo.draft", {"documentId": second_doc})) as out:
            _waits(world, two.info.backend_pid)
            assert runner.execute_as_agent(one, agent, first["id"]).status == "executed"
            one.commit()
        two.rollback()
    assert out["result"]["tier"] == "tier3" and "failed:under_limit:daily_items" in out["result"]["reasons"], out


def test_an_action_decided_within_the_cap_still_runs(world, cap_of_one_more):
    """The run does not count its own row against the cap."""
    row = _propose(world, world["a"], _document(world, world["a"]))
    assert row["tier"] == "tier1"
    assert _run(world, world["a"], row).status == "executed"


def test_an_action_decided_yesterday_uses_todays_cap(world, cap_of_one_more):
    """Decisions carried over from yesterday count on the day they run, so they cannot double a day's cap."""
    company = world["a"]
    old = _propose(world, company, _document(world, company))
    with world["connect"]() as db:  # as if decided yesterday; the log is append only, so its guard is off for this row
        db.execute("SET session_replication_role = replica")
        db.execute("UPDATE agent_actions SET created_at = created_at - interval '1 day' WHERE id=%s", (old["id"],))
    try:
        new = _propose(world, company, _document(world, company))
        assert new["tier"] == "tier1"
        assert _run(world, company, new).status == "executed"
        refused = _refused(lambda: _run(world, company, old), "AGENT_ACTION_DAILY_CAP")
        assert refused.why == "daily_items"
    finally:
        with world["connect"]() as db:
            db.execute("SET session_replication_role = replica")
            db.execute("UPDATE agent_actions SET created_at = created_at + interval '1 day' WHERE id=%s", (old["id"],))


# ------------------------------------------------------------------------------------------------ 7. the claim

@pytest.mark.parametrize("kind", ["company", "agent", "hold"])
def test_a_stop_set_while_a_job_is_claimed_puts_the_job_back(world, kind):
    """The claim's own statement ran before the stop was committed; the job must not start."""
    company = world["a"]
    job = _job(world, company)
    held = None
    with world["connect"]() as stopping, world["connect"]() as claiming:
        if kind == "hold":
            held = _place(stopping, world, company["id"])["id"]
        else:
            key = policy.COMPANY_STOP if kind == "company" else f"{policy.AGENT_PAUSE_PREFIX}bills"
            policy_store.pause(stopping, _admin(world), company["id"], key, "AG-38 synthetic stop")
        with _beside(lambda: dispatcher.claim(claiming, [JOB])) as out:
            _waits(world, claiming.info.backend_pid)
            stopping.commit()
        claiming.commit()
    try:
        assert "error" not in out and out["result"] is None
        with world["connect"]() as db:
            row = db.execute("SELECT * FROM agent_jobs WHERE id=%s", (job,)).fetchone()
        assert (row["status"], row["attempts"], row["claim_token"], row["claimed_at"]) == ("queued", 0, None, None)
    finally:
        if held:
            _lift(world, held)
        else:
            _switch(world, company, key, on=False)
        with world["connect"]() as db:
            assert str(dispatcher.claim(db, [JOB])["id"]) == job  # claimed again after the lift, its attempts intact
            db.execute("UPDATE agent_jobs SET status='succeeded', finished_at=now() WHERE id=%s", (job,))


def test_the_claim_goes_on_to_another_companys_job(world):
    """Putting one company's job back does not end the worker's round for the others."""
    job, other = _job(world, world["a"]), _job(world, world["b"])
    with world["connect"]() as stopping, world["connect"]() as claiming:
        policy_store.pause(stopping, _admin(world), world["a"]["id"], policy.COMPANY_STOP, "AG-38 synthetic stop")
        with _beside(lambda: dispatcher.claim(claiming, [JOB])) as out:
            _waits(world, claiming.info.backend_pid)
            stopping.commit()
        claiming.commit()
    try:
        assert str(out["result"]["id"]) == other
    finally:
        _switch(world, world["a"], policy.COMPANY_STOP, on=False)
        with world["connect"]() as db:
            db.execute("UPDATE agent_jobs SET status='succeeded', finished_at=now() WHERE id = ANY(%s::uuid[])",
                       ([job, other],))


def test_a_job_put_back_once_is_not_claimed_again_in_the_same_round(world, monkeypatch):
    """If the claim's statement ever missed a stop the second reading sees, the worker must not go round for ever."""
    job, readings = _job(world, world["a"]), []

    def stopped(db, claimed):
        readings.append(str(claimed["id"]))
        assert len(readings) < 5, "the same job goes round and round"
        return True
    with monkeypatch.context() as patch, world["connect"]() as db:
        patch.setattr(dispatcher, "_stopped", stopped)
        assert dispatcher.claim(db, [JOB]) is None
    with world["connect"]() as db:
        row = db.execute("SELECT status, attempts FROM agent_jobs WHERE id=%s", (job,)).fetchone()
        db.execute("UPDATE agent_jobs SET status='succeeded', finished_at=now() WHERE id=%s", (job,))
    assert (row["status"], row["attempts"]) == ("queued", 0)


@pytest.mark.parametrize("scope", ["company", "all"])
def test_the_nightly_outcomes_stop_under_a_platform_hold(world, scope):
    with world["connect"]() as db:
        hold = _place(db, world, world["a"]["id"] if scope == "company" else None)
    try:
        with world["connect"]() as db:
            assert outcomes.process(db, world["a"]["id"]) == {"recorded": 0, "skipped": outcomes.STOPPED}
    finally:
        _lift(world, hold["id"])
    with world["connect"]() as db:
        assert "skipped" not in outcomes.process(db, world["a"]["id"])


def test_no_shipped_lane_is_switched_on(world):
    with world["connect"]() as db:
        assert set(policy_store.snapshot(db, world["a"]["id"])["lanes"]) <= {LANE}
    assert lanes.registry() is TEST_LANES
