"""AG-08: the agent job queue against a real schema (docs/specs/AG-08.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the schema and every migration; synthetic
companies only. Checks:

- two workers racing on 300 due rows claim each row exactly once;
- a failing job is retried with backoff and fails for good after max_attempts;
- a crashed worker's row is released after the lease, and its stale result is refused;
- unknown job types and other companies' rows (QUEUE_TENANT_ID) are never claimed;
- a scheduled job is queued once per company and period, only where the agent user is active;
- the tick, switched on, runs a due job on the worker thread; switched off it does nothing.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from database.schema_compatibility import apply_migrations
from services.agents import dispatcher
from services.agents.principals import ensure_agent_users
from services.queue import inline

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def database():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = "ag08_agents_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with psycopg.connect(target, row_factory=dict_row) as db:
            companies = {}
            for label, agents, status in (("alpha", True, "active"), ("bravo", True, "active"),
                                          ("plain", False, "active"), ("held", True, "suspended")):
                marker = f"ag08-{label}-{uuid.uuid4().hex[:6]}"
                tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,status)
                    VALUES (%s,%s,%s,%s) RETURNING id""",
                                    (f"{marker} Trading", marker[:20], f"{marker}@example.test", status)).fetchone()["id"]
                if agents:
                    ensure_agent_users(db, tenant)
                companies[label] = tenant
        yield {"url": target, "companies": companies}
    finally:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def db_env(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database["url"])
    monkeypatch.setenv("DB_POOL_SIZE", "0")
    monkeypatch.delenv("QUEUE_TENANT_ID", raising=False)
    monkeypatch.delenv("AGENTS", raising=False)
    monkeypatch.setattr(dispatcher, "_handlers", None)

    @contextmanager
    def connect():
        with psycopg.connect(database["url"], row_factory=dict_row) as db:
            yield db

    with connect() as db:
        db.execute("DELETE FROM agent_jobs")
    dispatcher.start()  # as the API does: an earlier test may have shut one down in this process
    yield {**database, "connect": connect}
    dispatcher.stop()
    with inline._lock:
        inline._inflight.clear()


def _queue(db, tenant, job_type="test.work", count=1, max_attempts=3):
    return [db.execute("""INSERT INTO agent_jobs(tenant_id,agent_key,job_type,max_attempts)
        VALUES (%s,'bills',%s,%s) RETURNING id""", (tenant, job_type, max_attempts)).fetchone()["id"]
            for _ in range(count)]


def _row(connect, job_id):
    with connect() as db:
        return db.execute("SELECT * FROM agent_jobs WHERE id=%s", (job_id,)).fetchone()


def _handler(run, job_type="test.work"):
    return {job_type: dispatcher.Handler(job_type, "bills", run, None, "tests")}


# ------------------------------------------------------------------------------------------------ claim once

def test_two_workers_claim_every_due_row_exactly_once(db_env):
    connect, alpha = db_env["connect"], db_env["companies"]["alpha"]
    with connect() as db:
        queued = set(_queue(db, alpha, count=300))
    claimed: dict[str, list] = {"one": [], "two": []}
    start = threading.Barrier(2)

    def worker(name):
        with psycopg.connect(db_env["url"], row_factory=dict_row) as db:
            start.wait()
            while True:
                job = dispatcher.claim(db, {"test.work"})
                db.commit()
                if job is None:
                    return
                claimed[name].append(job["id"])

    threads = [threading.Thread(target=worker, args=(name,)) for name in claimed]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    one, two = claimed["one"], claimed["two"]
    assert len(one) + len(two) == 300
    assert set(one) | set(two) == queued and not set(one) & set(two)
    assert one and two  # both workers really competed
    with connect() as db:
        states = db.execute("""SELECT status, attempts, count(*) AS n FROM agent_jobs
            GROUP BY status, attempts""").fetchall()
    assert [(r["status"], r["attempts"], r["n"]) for r in states] == [("running", 1, 300)]


def test_unknown_types_future_rows_and_other_companies_are_not_claimed(db_env, monkeypatch):
    connect, alpha, bravo = db_env["connect"], db_env["companies"]["alpha"], db_env["companies"]["bravo"]
    with connect() as db:
        _queue(db, alpha, job_type="later.version")
        later = _queue(db, alpha)[0]
        db.execute("UPDATE agent_jobs SET run_after = now() + interval '1 hour' WHERE id=%s", (later,))
        theirs = _queue(db, bravo)[0]
        monkeypatch.setenv("QUEUE_TENANT_ID", str(alpha))
        assert dispatcher.claim(db, {"test.work"}) is None
        monkeypatch.delenv("QUEUE_TENANT_ID")
        assert dispatcher.claim(db, {"test.work"})["id"] == theirs
        assert dispatcher.claim(db, set()) is None


# ------------------------------------------------------------------------------------------------ retries

class Flaky(RuntimeError):
    code = "TEST_FEED_DOWN"


def test_a_failing_job_is_retried_with_backoff_then_fails_for_good(db_env):
    connect, alpha = db_env["connect"], db_env["companies"]["alpha"]
    with connect() as db:
        job_id = _queue(db, alpha, max_attempts=3)[0]
    calls = []

    def run(job):
        calls.append(job["attempts"])
        raise Flaky()

    handlers = _handler(run)
    assert dispatcher.run_one(handlers, connect)["outcome"] == "queued"
    row = _row(connect, job_id)
    assert row["attempts"] == 1 and row["last_error_code"] == "TEST_FEED_DOWN" and row["claim_token"] is None
    with connect() as db:
        wait = db.execute("SELECT run_after - now() AS wait FROM agent_jobs WHERE id=%s", (job_id,)).fetchone()["wait"]
    assert timedelta(seconds=50) < wait <= timedelta(seconds=60)
    assert dispatcher.run_one(handlers, connect) is None  # not due during the backoff
    for expected in ("queued", "failed"):
        with connect() as db:
            db.execute("UPDATE agent_jobs SET run_after = now() WHERE id=%s", (job_id,))
        assert dispatcher.run_one(handlers, connect)["outcome"] == expected
    row = _row(connect, job_id)
    assert row["status"] == "failed" and row["attempts"] == 3 and row["finished_at"] is not None
    assert calls == [1, 2, 3]
    with connect() as db:
        db.execute("UPDATE agent_jobs SET run_after = now() WHERE id=%s", (job_id,))
    assert dispatcher.run_one(handlers, connect) is None  # a failed row is never claimed again


def test_a_successful_job_is_marked_succeeded(db_env):
    connect, alpha = db_env["connect"], db_env["companies"]["alpha"]
    with connect() as db:
        job_id = _queue(db, alpha)[0]
    assert dispatcher.run_one(_handler(lambda job: None), connect)["outcome"] == "succeeded"
    row = _row(connect, job_id)
    assert row["status"] == "succeeded" and row["finished_at"] and row["last_error_code"] is None


# ------------------------------------------------------------------------------------------------ crashes

def test_a_crashed_workers_row_is_released_and_its_late_result_refused(db_env):
    connect, alpha = db_env["connect"], db_env["companies"]["alpha"]
    with connect() as db:
        _queue(db, alpha, count=2)
        crashed = dispatcher.claim(db, {"test.work"})
        spent = dispatcher.claim(db, {"test.work"})
        db.execute("UPDATE agent_jobs SET attempts = max_attempts WHERE id=%s", (spent["id"],))
        db.execute("UPDATE agent_jobs SET claimed_at = now() - interval '2 hours'")
        assert dispatcher.release_expired(db, lease=1800) == 2
        assert dispatcher.release_expired(db, lease=1800) == 0
    released = _row(connect, crashed["id"])
    assert released["status"] == "queued" and released["claim_token"] is None
    assert released["last_error_code"] == "AGENT_JOB_LEASE_EXPIRED"
    assert _row(connect, spent["id"])["status"] == "failed"
    with connect() as db:
        again = dispatcher.claim(db, {"test.work"})
        assert again["id"] == crashed["id"] and again["attempts"] == 2
        # The crashed worker comes back and records its old run: refused, and the new run stands.
        assert dispatcher.finish(db, crashed) is None
        assert dispatcher.finish(db, again) == "succeeded"


def test_a_live_claim_inside_the_lease_is_left_alone(db_env):
    connect, alpha = db_env["connect"], db_env["companies"]["alpha"]
    with connect() as db:
        _queue(db, alpha)
        dispatcher.claim(db, {"test.work"})
        assert dispatcher.release_expired(db, lease=1800) == 0


# ------------------------------------------------------------------------------------------------ the clock

def test_a_scheduled_job_is_queued_once_per_company_and_period(db_env, monkeypatch):
    connect, companies = db_env["connect"], db_env["companies"]
    daily = {"collections.ageing": dispatcher.Handler("collections.ageing", "collections", lambda job: None,
                                                      timedelta(days=1), "tests")}
    now = datetime(2026, 12, 20, 9, tzinfo=UTC)
    with connect() as db:
        assert dispatcher.schedule_due(db, daily, now) == 2  # alpha and bravo; not plain (no agents), not held
        assert dispatcher.schedule_due(db, daily, now + timedelta(hours=5)) == 0
        db.execute("UPDATE agent_jobs SET status='succeeded'")
        assert dispatcher.schedule_due(db, daily, now + timedelta(hours=6)) == 0  # a finished period stays done
        rows = db.execute("SELECT tenant_id, dedupe_key FROM agent_jobs").fetchall()
        assert {r["tenant_id"] for r in rows} == {companies["alpha"], companies["bravo"]}
        assert {r["dedupe_key"] for r in rows} == {"collections.ageing@2026-12-20T00:00:00+00:00"}
        assert dispatcher.schedule_due(db, daily, now + timedelta(days=1)) == 2  # the next day
        db.execute("""UPDATE users SET status='disabled' WHERE tenant_id=%s AND role='agent'
            AND agent_key='collections'""", (companies["bravo"],))
        monkeypatch.setenv("QUEUE_TENANT_ID", str(companies["alpha"]))
        assert dispatcher.schedule_due(db, daily, now + timedelta(days=2)) == 1
        monkeypatch.delenv("QUEUE_TENANT_ID")
        assert dispatcher.schedule_due(db, daily, now + timedelta(days=2)) == 0  # bravo's agent is disabled
        assert dispatcher.schedule_due(db, _handler(lambda job: None), now) == 0  # a playbook is never scheduled


# ------------------------------------------------------------------------------------------------ the tick

def test_the_tick_runs_due_jobs_on_the_worker_thread_only_when_switched_on(db_env, monkeypatch):
    connect, alpha = db_env["connect"], db_env["companies"]["alpha"]
    with connect() as db:
        job_id = _queue(db, alpha)[0]
    ran = threading.Event()
    monkeypatch.setattr(dispatcher, "_handlers", _handler(lambda job: ran.set()))
    assert dispatcher.tick() is None  # AGENTS off
    assert not ran.wait(0.5) and _row(connect, job_id)["status"] == "queued"
    monkeypatch.setenv("AGENTS", "on")
    with inline._lock:
        inline._inflight.add("document-token")
    assert dispatcher.tick() is None  # a document is extracting
    assert not ran.wait(0.5)
    with inline._lock:
        inline._inflight.clear()
    assert dispatcher.tick() == {"released": 0, "scheduled": 0}
    assert ran.wait(10)
    deadline = time.monotonic() + 10
    while _row(connect, job_id)["status"] != "succeeded" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _row(connect, job_id)["status"] == "succeeded"
