"""AG-38: a lane the policy allows can act, and a stop really stops, against PostgreSQL (docs/specs/AG-38.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema, every migration and two
synthetic companies. The action (``memo.draft``, a draft that changes nothing) and its lane (``memo.test_only``) are
registered only here, for this module; the shipped lane folder is not used and no shipped lane is switched on. One test
per Done-when line of the package:

- with no lane file, every proposal is tier 3;
- with the test lane live, a proposal that passes every fact gets tier 1, and one that fails a fact gets tier 3 with
  the reason;
- confirming the lane records the readers in use; ``model_unchanged`` passes while they stay and fails after one
  changes;
- the stored plan hash reaches the action, which checks it under the record's lock;
- a stopped, paused or held company has no job claimed, and an action decided before a stop does not run after it;
- the agent worker stops when the API stops.

The tests run in file order and build on each other. Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import os
import queue
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations
from services.agents import dispatcher, ledger, policy, policy_store, registry, runner
from services.agents import lanes as lane_registry
from services.agents.facts import controls
from services.agents.lanes import Lane
from services.agents.principals import ensure_agent_users
from services.agents.registry import Action, Registry
from tests.integration.lane_evidence import proven

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
LANE = "memo.test_only"
JOB = "memo.test_job"
READER = "lite-structure/0.1"
PROBES: list = []  # called inside the test action's plan, with the plan's connection and arguments


class Memo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    documentId: str


def plan_memo(db, actor, args):
    row = db.execute("SELECT original_filename FROM documents WHERE id=%s AND tenant_id=%s",
                     (args.documentId, actor["tenant_id"])).fetchone()
    for probe in PROBES:
        probe(db, args)
    shown = {"documentId": args.documentId, "filename": row["original_filename"] if row else None}
    return shown, ledger.row_hash("agent_actions", {"proposal": shown})


def run_memo(db, actor, args):
    return {"documentId": args.documentId}


def memo_ready(ctx):
    row = ctx.db.execute("SELECT original_filename FROM documents WHERE id=%s AND tenant_id=%s",
                         (str(ctx.inputs.get("documentId")), ctx.tenant_id)).fetchone()
    return bool(row) and not row["original_filename"].startswith("fail")


MEMO = Action(name="memo.draft", effect_class="draft", run=run_memo, args=Memo,
              roles=frozenset({"local_admin", "accountant"}), description="Synthetic AG-38 draft",
              subject_type="document", subject=lambda args: args.model_dump()["documentId"], plan=plan_memo, undo="Nothing to undo")
TEST_REGISTRY = Registry()
TEST_REGISTRY.add_action(MEMO)
TEST_REGISTRY.add_fact("memo_ready", memo_ready)
TEST_REGISTRY.add_fact(controls.MODEL_UNCHANGED, controls.FACTS[controls.MODEL_UNCHANGED])
TEST_LANES = lane_registry.build([Lane(LANE, "memo.draft", "tier1", facts=("memo_ready", controls.MODEL_UNCHANGED),
                                       description="AG-38 test lane")], {"memo.draft": "draft"})


# ------------------------------------------------------------------------------------------------ fixtures

def _loopback_url():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    return url


@contextmanager
def _new_database(prefix):
    url = _loopback_url()
    name = prefix + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield urlsplit(url)._replace(path="/" + name).geturl()
    finally:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _close_idle_connections():
    while True:
        try:
            conn, _ = app_connection._idle.get_nowait()
        except queue.Empty:
            return
        conn.close()


def _company(db, label):
    marker = f"ag38-{label}-{uuid.uuid4().hex[:6]}"
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
        VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
    people = {key: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant["id"], f"{marker} {key}", f"{key}.{marker}@example.test", role)).fetchone())
        for key, role in (("admin", "local_admin"), ("accountant", "accountant"))}
    return {"id": tenant["id"], "people": people, "agents": ensure_agent_users(db, tenant["id"])}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _new_database("ag38_stops_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                           "AUTH_SECRET": "synthetic-auth-secret-for-ag38-stop-tests",
                           "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
            patch.setenv(key, value)
        patch.delenv("QUEUE_TENANT_ID", raising=False)
        patch.setattr(lane_registry, "_registry", TEST_LANES)
        patch.setattr(registry, "_default", TEST_REGISTRY)

        @contextmanager
        def connect(autocommit=False):
            with psycopg.connect(target, row_factory=dict_row, autocommit=autocommit) as db:
                yield db

        try:
            with connect() as db:
                apply_migrations(db, SCHEMA, MIGRATIONS)
            with connect() as db:
                a, b = _company(db, "alpha"), _company(db, "bravo")
                platform_admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                    VALUES (NULL,'AG-38 Super Admin','super.ag38@example.test','super_admin','active',false)
                    RETURNING *""").fetchone()
            yield {"connect": connect, "a": a, "b": b, "super_admin": dict(platform_admin)}
        finally:
            PROBES.clear()
            patch.undo()
            _close_idle_connections()


def _document(world, company, *, name="memo.pdf", reader=READER):
    """A synthetic extracted document with one current field read by ``reader``."""
    with world["connect"]() as db:
        doc = db.execute("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,
                mime_type,file_size_bytes,file_hash_sha256,status)
            VALUES (%s,%s,%s,'bill','accounts_payable','synthetic/ag38.pdf','application/pdf',100,
                    md5(random()::text)||md5(random()::text),'extracted') RETURNING id""",
                         (company["id"], company["people"]["admin"]["id"], name)).fetchone()["id"]
        extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only','{}'::jsonb) RETURNING id""", (doc,)).fetchone()["id"]
        db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,extraction_state,
                raw_value,normalized_value,current_value,model_name,model_version)
            VALUES (%s,%s,'total','Total','resolved','x','x','x',NULL,%s)""", (extraction, doc, reader))
    return str(doc)


def _propose(world, company, document, agent="bills"):
    with world["connect"]() as db:
        return runner.propose(db, company["agents"][agent], "memo.draft", {"documentId": document})


def _run(world, company, row, agent="bills"):
    with world["connect"]() as db:
        return runner.execute_as_agent(db, company["agents"][agent], row["id"])


def _events(world, row):
    with world["connect"]() as db:
        return [e["event_type"] for e in db.execute(
            "SELECT event_type FROM agent_action_events WHERE action_id=%s ORDER BY seq", (row["id"],))]


def _refused(call, code):
    with pytest.raises(runner.RunnerRefusal) as refused:
        call()
    assert refused.value.code == code, (refused.value.code, refused.value.why)
    return refused.value


def _switch_live(world, company):
    with world["connect"]() as db, proven():
        settings = policy_store.snapshot(db, company["id"])["settings"]
        return policy_store.set_lane(db, company["people"]["admin"], company["id"], LANE, "live",
                                     confirm=policy.lane_figures(TEST_LANES[LANE], settings))


def _switch(world, company, key, *, on):
    with world["connect"]() as db:
        call = policy_store.pause if on else policy_store.lift
        call(db, company["people"]["admin"], company["id"], key, "AG-38 synthetic stop")


# ------------------------------------------------------------------------------------------------ the tier

def test_with_no_lane_file_every_proposal_is_tier_3(world, monkeypatch):
    monkeypatch.setattr(lane_registry, "_registry", lane_registry.build([], {}))
    row = _propose(world, world["a"], _document(world, world["a"]))
    assert (row["tier"], row["lane"], row["reasons"]) == ("tier3", None, [policy.NO_LANE])
    assert row["policy_id"] is not None and row["plan_hash"]
    _refused(lambda: _run(world, world["a"], row), "AGENT_ACTION_NO_POLICY")


def test_with_the_lane_off_a_proposal_is_tier_3_naming_the_lane(world):
    row = _propose(world, world["a"], _document(world, world["a"]))
    assert (row["tier"], row["lane"]) == ("tier3", None)
    assert row["reasons"][:2] == [f"lane:{LANE}", "failed:lane_on:off"]


def test_confirming_the_lane_records_the_readers_in_use(world):
    _switch_live(world, world["a"])
    with world["connect"]() as db:
        stored = policy_store.snapshot(db, world["a"]["id"])["lanes"][LANE]
        shown = next(lane for lane in policy_store.view(db, world["a"]["id"])["lanes"] if lane["name"] == LANE)
    assert stored["readers"] == [READER] and shown["readers"] == [READER]


def test_a_proposal_that_passes_every_fact_gets_the_lanes_tier_and_runs(world):
    row = _propose(world, world["a"], _document(world, world["a"]))
    assert (row["tier"], row["lane"]) == ("tier1", LANE)
    assert row["reasons"] == ["passed:lane_on", "passed:under_limit", "passed:memo_ready",
                              f"passed:{controls.MODEL_UNCHANGED}"]
    outcome = _run(world, world["a"], row)
    assert outcome.status == "executed" and _events(world, row)[-1] == "executed"


def test_a_proposal_that_fails_a_fact_is_tier_3_with_the_reason(world):
    row = _propose(world, world["a"], _document(world, world["a"], name="fail-memo.pdf"))
    assert (row["tier"], row["lane"]) == ("tier3", None)
    assert "failed:memo_ready" in row["reasons"] and row["reasons"][0] == f"lane:{LANE}"


def test_model_unchanged_passes_while_the_readers_stay_and_fails_after_one_changes(world):
    document = _document(world, world["a"])
    assert _propose(world, world["a"], document)["tier"] == "tier1"
    with world["connect"]() as db:  # the document is read again, by a newer reader version
        db.execute("UPDATE raw_extractions SET is_current=false WHERE document_id=%s", (document,))
        extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,
                raw_json) VALUES (%s,2,true,'parser_only','{}'::jsonb) RETURNING id""", (document,)).fetchone()["id"]
        db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,extraction_state,
                raw_value,normalized_value,current_value,model_name,model_version)
            VALUES (%s,%s,'total','Total','resolved','x','x','x',NULL,'lite-structure/0.2')""", (extraction, document))
    row = _propose(world, world["a"], document)
    assert row["tier"] == "tier3" and f"failed:{controls.MODEL_UNCHANGED}" in row["reasons"]
    new = _propose(world, world["a"], _document(world, world["a"], reader="gpt-synthetic-2"))
    assert new["tier"] == "tier3" and f"failed:{controls.MODEL_UNCHANGED}" in new["reasons"]


# ------------------------------------------------------------------------------------------------ the plan hash

def test_the_plan_hash_is_checked_under_the_records_lock(world):
    document = _document(world, world["a"])
    row = _propose(world, world["a"], document)
    assert row["tier"] == "tier1" and row["plan_hash"]
    seen = []

    def probe(db, args):  # from another connection, the document cannot be locked while the plan is checked
        with world["connect"]() as other:
            try:
                other.execute("SELECT id FROM documents WHERE id=%s FOR UPDATE NOWAIT", (args.documentId,))
                seen.append("free")
            except psycopg.errors.LockNotAvailable:
                seen.append("locked")
    PROBES.append(probe)
    try:
        assert _run(world, world["a"], row).status == "executed"
    finally:
        PROBES.clear()
    assert seen == ["locked"]


def test_a_changed_record_refuses_the_run_and_writes_nothing(world):
    document = _document(world, world["a"])
    row = _propose(world, world["a"], document)
    with world["connect"]() as db:
        db.execute("UPDATE documents SET original_filename='memo-renamed.pdf' WHERE id=%s", (document,))
    _refused(lambda: _run(world, world["a"], row), "AGENT_ACTION_PLAN_CHANGED")
    assert _events(world, row) == []


# ------------------------------------------------------------------------------------------------ the stops

@pytest.mark.parametrize("key", [policy.COMPANY_STOP, LANE, f"{policy.AGENT_PAUSE_PREFIX}bills"])
def test_an_action_decided_before_a_stop_does_not_run_after_it(world, key):
    row = _propose(world, world["a"], _document(world, world["a"]))
    assert row["tier"] == "tier1"
    _switch(world, world["a"], key, on=True)
    try:
        refused = _refused(lambda: _run(world, world["a"], row), "AGENT_ACTION_STOPPED")
        assert refused.why and _events(world, row) == []
    finally:
        _switch(world, world["a"], key, on=False)
    assert _run(world, world["a"], row).status == "executed"


def test_an_action_decided_before_the_lane_is_switched_off_does_not_run_after_it(world):
    row = _propose(world, world["a"], _document(world, world["a"]))
    with world["connect"]() as db:
        policy_store.set_lane(db, world["a"]["people"]["admin"], world["a"]["id"], LANE, "off")
    refused = _refused(lambda: _run(world, world["a"], row), "AGENT_ACTION_STOPPED")
    assert refused.why == "stop:lane_off" and _events(world, row) == []
    _switch_live(world, world["a"])
    assert _run(world, world["a"], row).status == "executed"


def _hold(world, tenant_id):
    with world["connect"]() as db:
        return db.execute("""INSERT INTO platform_holds(event,tenant_id,reason,actor_id)
            VALUES ('placed',%s,'AG-38 synthetic hold',%s) RETURNING id""",
                          (tenant_id, world["super_admin"]["id"])).fetchone()["id"]


def _lift(world, hold):
    with world["connect"]() as db:
        tenant = db.execute("SELECT tenant_id FROM platform_holds WHERE id=%s", (hold,)).fetchone()["tenant_id"]
        db.execute("""INSERT INTO platform_holds(event,hold_id,tenant_id,reason,actor_id)
            VALUES ('lifted',%s,%s,'AG-38 synthetic lift',%s)""", (hold, tenant, world["super_admin"]["id"]))


def test_a_platform_hold_stops_an_action_decided_before_it(world):
    row = _propose(world, world["a"], _document(world, world["a"]))
    hold = _hold(world, world["a"]["id"])
    try:
        refused = _refused(lambda: _run(world, world["a"], row), "AGENT_ACTION_STOPPED")
        assert policy.STOP_COMPANY in refused.why
    finally:
        _lift(world, hold)
    assert _run(world, world["a"], row).status == "executed"


def test_a_stop_waits_for_an_agent_run_in_progress(world):
    """The run reads the stops under the company's stop lock; a pause set meanwhile waits for it to finish."""
    with world["connect"]() as running:
        assert policy_store.stopped(running, world["a"]["id"], agent_key="bills", lane=LANE) == ()
        with world["connect"]() as stopping:
            stopping.execute("SET lock_timeout = '300ms'")
            with pytest.raises(psycopg.errors.LockNotAvailable):
                policy_store.pause(stopping, world["a"]["people"]["admin"], world["a"]["id"], policy.COMPANY_STOP,
                                   "AG-38 synthetic stop")
    _switch(world, world["a"], policy.COMPANY_STOP, on=True)  # once the run has ended, the stop goes through
    _switch(world, world["a"], policy.COMPANY_STOP, on=False)


def _job(world, company, agent="bills"):
    with world["connect"]() as db:
        return str(db.execute("""INSERT INTO agent_jobs(tenant_id,agent_key,job_type) VALUES (%s,%s,%s)
            RETURNING id""", (company["id"], agent, JOB)).fetchone()["id"])


def _claim(world):
    with world["connect"]() as db:
        job = dispatcher.claim(db, [JOB])
        if job:
            db.execute("UPDATE agent_jobs SET status='succeeded', finished_at=now() WHERE id=%s", (job["id"],))
        return str(job["id"]) if job else None


@pytest.mark.parametrize("key", [policy.COMPANY_STOP, f"{policy.AGENT_PAUSE_PREFIX}bills"])
def test_a_stopped_or_paused_company_has_no_job_claimed(world, key):
    job = _job(world, world["a"])
    _switch(world, world["a"], key, on=True)
    try:
        assert _claim(world) is None
        other = _job(world, world["b"])  # another company is not stopped
        assert _claim(world) == other
    finally:
        _switch(world, world["a"], key, on=False)
    assert _claim(world) == job


def test_another_agents_pause_does_not_stop_this_agents_job(world):
    job = _job(world, world["a"], agent="bank")
    _switch(world, world["a"], f"{policy.AGENT_PAUSE_PREFIX}bills", on=True)
    try:
        assert _claim(world) == job
    finally:
        _switch(world, world["a"], f"{policy.AGENT_PAUSE_PREFIX}bills", on=False)


@pytest.mark.parametrize("scope", ["company", "all"])
def test_a_held_company_has_no_job_claimed(world, scope):
    job = _job(world, world["a"])
    hold = _hold(world, world["a"]["id"] if scope == "company" else None)
    try:
        assert _claim(world) is None
    finally:
        _lift(world, hold)
    assert _claim(world) == job


def _forbid(name):
    def refuse(*args, **kwargs):
        raise AssertionError(f"a report-only job reached {name}")
    return refuse


def _stop(world, kind, *, on):
    """The three stops a claim honours: the company's switch, its agents paused, a platform hold over it."""
    company = world["a"]
    if kind == "company":
        _switch(world, company, policy.COMPANY_STOP, on=on)
    elif kind == "agents":
        for agent in ("controls", "bills"):  # the agents of every job queued in the test below
            _switch(world, company, f"{policy.AGENT_PAUSE_PREFIX}{agent}", on=on)
    elif on:
        world["held"] = _hold(world, company["id"])
    else:
        _lift(world, world.pop("held"))


@pytest.mark.parametrize("kind", ["company", "agents", "hold"])
def test_only_the_report_only_security_digest_is_claimed_while_stopped(world, monkeypatch, kind):
    """AG-38's one exception (``dispatcher.RUNS_WHILE_STOPPED``): the SEC-05 digest, which tells the admins that the
    stop switch is on, is still claimed and run under a stop; it takes no agent action, makes no proposal, calls no
    model and never reaches the runner. Every other job of the company stays queued."""
    from services.extraction.ai import text_llm
    from services.notifications import mailer

    assert dispatcher.RUNS_WHILE_STOPPED == frozenset({"security.digest"})
    for target, name in ((runner, "execute_as_agent"), (runner, "propose"), (runner, "check_plan"),
                         (policy, "decide"), (policy_store, "evaluate"), (text_llm, "complete_json"),
                         (text_llm.TextModelProvider, "complete_json")):
        monkeypatch.setattr(target, name, _forbid(f"{target.__name__}.{name}"))
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setenv("EMAIL_PROVIDER", "capture")
    monkeypatch.delenv("EMAIL_ALLOWLIST", raising=False)
    monkeypatch.setattr(mailer, "_capture", lambda recipient, subject, text, reason: None)
    found = {key: handler for key, handler in dispatcher.discover().items()
             if key in {"security.digest", "bills.scan", "agents.outcomes", "bills.shadow"}}
    assert set(found) == {"security.digest", "bills.scan", "agents.outcomes", "bills.shadow"}
    company = world["a"]

    def counts():
        with world["connect"]() as db:
            return tuple(db.execute(f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s",
                                    (company["id"],)).fetchone()["n"]
                         for table in ("agent_actions", "agent_action_events", "agent_runs"))

    with world["connect"]() as db:
        queued = {key: str(db.execute("""INSERT INTO agent_jobs(tenant_id,agent_key,job_type) VALUES (%s,%s,%s)
            RETURNING id""", (company["id"], handler.agent, key)).fetchone()["id"]) for key, handler in found.items()}
    before = counts()
    _stop(world, kind, on=True)
    try:
        ran = dispatcher.run_one(found, connect=world["connect"])
        assert (ran["job_type"], str(ran["id"]), ran["outcome"]) == ("security.digest", queued["security.digest"],
                                                                      "succeeded")
        assert dispatcher.run_one(found, connect=world["connect"]) is None  # the other three stay queued
        with world["connect"]() as db:
            left = {row["job_type"] for row in db.execute(
                "SELECT job_type FROM agent_jobs WHERE id = ANY(%s::uuid[]) AND status = 'queued'",
                (list(queued.values()),)).fetchall()}
        assert left == {"bills.scan", "agents.outcomes", "bills.shadow"}
        assert counts() == before  # no agent action, event or run was written
    finally:
        _stop(world, kind, on=False)
    with world["connect"]() as db:  # after the lift the others are claimed again (not run here)
        claimed = set()
        while (job := dispatcher.claim(db, [key for key in found if key != "security.digest"])) is not None:
            claimed.add(job["job_type"])
            db.execute("UPDATE agent_jobs SET status='succeeded', finished_at=now() WHERE id=%s", (job["id"],))
    assert claimed == {"bills.scan", "agents.outcomes", "bills.shadow"}


# ------------------------------------------------------------------------------------------------ the worker

def test_the_agent_worker_stops_when_the_api_stops(world, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("OCR_WARM_ON_START", "false")
    drained = threading.Event()
    monkeypatch.setattr(dispatcher, "drain", lambda handlers: drained.set())
    with TestClient(main.app, base_url="http://testserver.local"):
        dispatcher._ensure_worker()  # what a supervisor tick does
        assert drained.wait(5)
        worker = dispatcher._worker
        assert worker is not None and worker.is_alive()
    assert not worker.is_alive() and dispatcher._worker is None


def test_both_chains_still_verify(world):
    with world["connect"]() as db:
        for company in (world["a"], world["b"]):
            reports = ledger.verify_company(db, company["id"])
            assert all(report.ok for report in reports), reports
