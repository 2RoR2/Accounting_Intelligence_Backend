"""AG-39: work enters the real agent queue on a disposable loopback PostgreSQL."""
# ruff: noqa: F811  (imported pytest fixtures)
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

import main  # noqa: F401  (load the app before its routes)
from services.agents import dispatcher, ledger, policy_store
from services.agents.jobs import batch_prepare, bills_scan
from services.agents.playbooks import bank, bills, supplier_link
from services.agents.principals import agent_actor, ensure_agent_users
from services.routes.bank import routes
from tests.integration.test_agent_batches_postgres import clock  # noqa: F401
from tests.integration.test_bank_shadow_postgres import _import, _line
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401
    company,
    database,
    insert_document,
    ok,
)

pytestmark = pytest.mark.runtime_defaults


@pytest.fixture
def books(company, monkeypatch):
    connect, tenant, users, _, request = company
    other = users["outsider"]["tenant_id"]
    with connect() as db:
        for key in (tenant, other):
            ensure_agent_users(db, key)
    monkeypatch.setenv("QUEUE_TENANT_ID", str(tenant))
    monkeypatch.setenv("AGENTS", "on")
    for module in (dispatcher, bills_scan, batch_prepare):
        monkeypatch.setattr(module, "_connect", connect)
    # Run the worker steps synchronously so we can examine the queue between them.
    monkeypatch.setattr(dispatcher, "_ensure_worker", lambda: None)
    monkeypatch.setattr(dispatcher, "documents_running", lambda: False)
    return connect, tenant, other, users, request


def _jobs(db, tenant):
    return db.execute("SELECT * FROM agent_jobs WHERE tenant_id=%s ORDER BY job_type", (tenant,)).fetchall()


def _preview(db, tenant, user):
    batch = _import(db, tenant, user, status="previewed")
    _line(db, tenant, batch, 1, "25.00", "SYNTHETIC BANK FEE", status="ignored")
    return batch


@pytest.mark.parametrize("enabled", [True, False])
def test_confirm_queues_once_for_the_importing_company(books, monkeypatch, enabled):
    connect, tenant, other, users, request = books
    monkeypatch.setenv("AGENTS", "on" if enabled else "off")
    with connect() as db:
        batch = _preview(db, tenant, users["admin"])
    path = f"/api/bank-imports/{batch}/confirm"
    assert request("POST", path, actor="outsider").status_code == 404
    assert ok(request("POST", path))["status"] == "confirmed"
    assert request("POST", path).status_code == 409
    with connect() as db:
        assert not _jobs(db, other)
        jobs = _jobs(db, tenant)
        if not enabled:
            assert not jobs
            return
        job, = jobs
        assert (job["job_type"], job["agent_key"], job["status"]) == (bank.JOB_TYPE, "bank", "queued")
        assert (job["subject_type"], job["subject_id"]) == ("bank_import", str(batch))
        assert job["dedupe_key"] == f"bank.shadow@import:{batch}"
        assert job["created_by"] == users["admin"]["id"]


def test_late_failure_rolls_back_confirmation_and_bank_job(books, monkeypatch):
    connect, tenant, _, users, request = books
    with connect() as db:
        batch = _preview(db, tenant, users["admin"])

    def fail_audit(db, *args):
        job, = _jobs(db, tenant)
        assert job["subject_id"] == str(batch)
        with connect() as observer:
            assert not _jobs(observer, tenant)
        raise HTTPException(503, "Synthetic audit failure")

    audit = Mock(side_effect=fail_audit)
    monkeypatch.setattr(routes, "_bank_audit", audit)
    assert request("POST", f"/api/bank-imports/{batch}/confirm").status_code == 503
    audit.assert_called_once()
    with connect() as db:
        assert not _jobs(db, tenant)
        assert db.execute("SELECT status FROM bank_imports WHERE tenant_id=%s AND id=%s",
                          (tenant, batch)).fetchone()["status"] == "previewed"


def _schedule(monkeypatch, module, enabled):
    handler = dispatcher.discover()[module.JOB_TYPE]
    handlers = {handler.job_type: handler}
    monkeypatch.setattr(dispatcher, "_handlers", handlers)
    monkeypatch.setenv("AGENTS", "on" if enabled else "off")
    if enabled:
        assert dispatcher.tick() == {"released": 0, "scheduled": 1}
    else:
        # Neither an idle tick nor a handler invoked after switch-off may even connect.
        connect = Mock(side_effect=AssertionError("agents off"))
        for target in (dispatcher, module):
            monkeypatch.setattr(target, "_connect", connect)
        assert dispatcher.tick() is None
        assert module.run({})["skipped"] == "agents_off"
        connect.assert_not_called()
    return handlers


@pytest.mark.parametrize("enabled", [True, False])
def test_hourly_scan_queues_bills_and_one_supplier_link(books, monkeypatch, enabled):
    connect, tenant, other, users, _ = books
    with connect() as db:
        document = insert_document(db, users["admin"])
        db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only','{}')""", (document,))
    handlers = _schedule(monkeypatch, bills_scan, enabled)
    assert handlers[bills_scan.JOB_TYPE].every == timedelta(hours=1)
    if enabled:
        job = dispatcher.run_one(handlers, connect)
        assert job["outcome"] == "succeeded"
        bills_scan.run(job)  # a retry while the two child jobs are still waiting
    with connect() as db:
        assert not _jobs(db, other)
        jobs = _jobs(db, tenant)
        if not enabled:
            assert not jobs
            return
        assert [(j["job_type"], j["status"]) for j in jobs] == [
            (bills_scan.JOB_TYPE, "succeeded"), (bills.JOB_TYPE, "queued"), (supplier_link.JOB_TYPE, "queued")]
        assert jobs[1]["subject_id"] == str(document)
        assert jobs[2]["dedupe_key"] == "supplier_link.shadow@company"


def _executed(db, tenant, clock, when):
    clock.at = when
    actor = agent_actor(db, tenant, "bills")
    action = ledger.append_action(db, actor, action="document.post_bill", effect_class="ledger",
                                  lane="bill.known_supplier", tier="tier2", mode="live")
    ledger.append_event(db, actor, action_id=action["id"], event_type="executed")
    clock.at = None
    return str(action["id"])


def _batches(db, tenant):
    rows = db.execute("""SELECT batch_date, selection FROM agent_review_batches
        WHERE tenant_id=%s ORDER BY batch_date""", (tenant,)).fetchall()
    return [(row["batch_date"], [entry["actionId"] for entry in row["selection"]]) for row in rows]


@pytest.mark.parametrize("enabled", [True, False])
def test_daily_controls_job_prepares_only_finished_kuala_lumpur_days(books, monkeypatch, clock, enabled):
    connect, tenant, other, _, _ = books
    with connect() as db:
        today = db.execute("SELECT (now() AT TIME ZONE 'Asia/Kuala_Lumpur')::date AS d").fetchone()["d"]
        midnight = db.execute("SELECT %s::date::timestamp AT TIME ZONE 'Asia/Kuala_Lumpur' AS t",
                              (today,)).fetchone()["t"]
        earlier = _executed(db, tenant, clock, midnight - timedelta(days=2))
        last = _executed(db, tenant, clock, midnight - timedelta(seconds=1))
        _executed(db, tenant, clock, midnight)
        theirs = _executed(db, other, clock, midnight - timedelta(seconds=1))

    handlers = _schedule(monkeypatch, batch_prepare, enabled)
    handler = handlers[batch_prepare.JOB_TYPE]
    assert (handler.agent, handler.every) == ("controls", timedelta(days=1))
    if not enabled:
        with connect() as db:
            for key in (tenant, other):
                assert not _jobs(db, key) and not _batches(db, key)
        return

    with connect() as first, connect() as second:
        job = dispatcher.claim(first, handlers)
        assert job["tenant_id"] == tenant
        second.execute("SET LOCAL lock_timeout = '2s'")
        assert dispatcher.claim(second, handlers) is None  # the first worker still holds the row
    assert handler.run(job)["prepared"] == 2
    assert handler.run(job)["prepared"] == 0  # retry after preparation committed
    with connect() as db:
        assert dispatcher.finish(db, job) == "succeeded"
        assert dispatcher.schedule_due(db, handlers, job["run_after"]) == 0
        assert _batches(db, tenant) == [(today - timedelta(days=2), [earlier]), (today - timedelta(days=1), [last])]
        assert not _jobs(db, other) and not _batches(db, other)

    monkeypatch.setenv("QUEUE_TENANT_ID", str(other))
    assert dispatcher.tick()["scheduled"] == 1
    assert dispatcher.run_one(handlers, connect)["outcome"] == "succeeded"
    with connect() as db:
        assert _batches(db, other) == [(today - timedelta(days=1), [theirs])]


@pytest.mark.parametrize("stop", ["*", "agent.controls", "hold"])
def test_stops_block_claim_and_a_late_stop_blocks_preparation(books, monkeypatch, clock, stop):
    connect, tenant, _, users, request = books
    handlers = _schedule(monkeypatch, batch_prepare, True)
    with connect() as db:
        _executed(db, tenant, clock, db.execute("SELECT now() - interval '2 days' AS t").fetchone()["t"])
        batch = _preview(db, tenant, users["admin"])
        if stop == "hold":
            admin = db.execute("""INSERT INTO users(name,email,role,status)
                VALUES ('Synthetic admin',%s,'super_admin','active') RETURNING id""",
                               (f"{uuid4().hex}@example.test",)).fetchone()["id"]
            db.execute("""INSERT INTO platform_holds(event,tenant_id,reason,actor_id)
                VALUES ('placed',%s,'Synthetic hold',%s)""", (tenant, admin))
        else:
            policy_store.pause(db, users["admin"], tenant, stop, "Synthetic stop")
    with connect() as db:
        assert dispatcher.claim(db, handlers) is None
        job, = _jobs(db, tenant)
        assert job["status"] == "queued"
    assert batch_prepare.run(job)["skipped"] == "stopped"
    with connect() as db:
        assert not _batches(db, tenant)

    if stop in {"*", "hold"}:
        # The confirmation must survive a stop. The Bank job waits for the lift.
        assert ok(request("POST", f"/api/bank-imports/{batch}/confirm"))["status"] == "confirmed"
        bills_scan.run({"tenant_id": tenant})
        with connect() as db:
            assert dispatcher.claim(db, [bank.JOB_TYPE]) is None
            assert {(j["job_type"], j["status"]) for j in _jobs(db, tenant)} == {
                (bank.JOB_TYPE, "queued"), (batch_prepare.JOB_TYPE, "queued")}
