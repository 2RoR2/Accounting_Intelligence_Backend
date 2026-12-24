"""RBAC-03: the platform hold against PostgreSQL (docs/specs/RBAC-03.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema and every migration, two
synthetic companies and a Super Admin. Company A has one live tier 2 lane (``bill.known_supplier`` for
``document.post_bill``, installed for the module as in AG-05's tests). The Measure: 20 queued agent jobs that act
whenever the policy lets the lane run automatically. After a hold 0 of 20 act; with the table unreadable nothing acts;
after the lift every lane has the mode it had before and the next 20 act.

And the Done-when items: the table is append-only and records who, when, which scope, the reason and who lifted; only a
Super Admin places or lifts, each time with a reason; a hold changes none of the company's rows; placing and lifting
reach SEC-05's stop-switch rule; a Super Admin is still refused on the company policy routes and cannot resume a
company's own pause. The tests run in file order and share the module's world.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import os
import queue
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations
from services.agents import dispatcher, policy, policy_store
from services.agents import lanes as lane_registry
from services.agents.lanes import Lane
from services.agents.playbooks import bills
from services.agents.principals import ensure_agent_users
from services.alerts import rules
from services.routes.agents import platform_hold
from tests.integration.lane_evidence import proven

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
HOLDS = "/api/agents/policy/platform/holds"
LANES = "/api/agents/policy/platform/lanes"
LANE = "bill.known_supplier"
TEST_LANES = lane_registry.build([Lane(LANE, "document.post_bill", "tier2", facts=("period_open",), limit="amount",
                                       description="RBAC-03 test lane")], {"document.post_bill": "ledger"})
BILL = SimpleNamespace(name="document.post_bill", effect_class="ledger")
INPUTS = {"amount": "250.00", "date": "2026-12-15", "currency": "MYR", "agent_key": "bills"}
JOB_TYPE = "rbac03.would_act"
SUPER_NAME = "RBAC-03 Super Admin"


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
    marker = f"rbac03-{label}-{uuid.uuid4().hex[:6]}"
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
        VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
    people = {key: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant["id"], f"{marker} {key}", f"{key}.{marker}@example.test", role)).fetchone())
        for key, role in (("admin", "local_admin"), ("accountant", "accountant"))}
    db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
        VALUES (%s,'2026-12','2026-12-01','2026-12-31','open')""", (tenant["id"],))
    return {"id": tenant["id"], "people": people, "agents": ensure_agent_users(db, tenant["id"])}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _new_database("rbac03_hold_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                           "AUTH_SECRET": "synthetic-auth-secret-for-rbac03-hold-tests",
                           "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
            patch.setenv(key, value)
        patch.delenv("QUEUE_TENANT_ID", raising=False)
        patch.setattr(lane_registry, "_registry", TEST_LANES)

        @contextmanager
        def connect(autocommit=False):
            with psycopg.connect(target, row_factory=dict_row, autocommit=autocommit) as db:
                yield db

        try:
            with connect() as db:
                apply_migrations(db, SCHEMA, MIGRATIONS)
            with connect() as db:
                a, b = _company(db, "alpha"), _company(db, "bravo")
                super_admin = dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,
                    must_change_password) VALUES (NULL,%s,'super.rbac03@example.test','super_admin','active',false)
                    RETURNING *""", (SUPER_NAME,)).fetchone())
                support = db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at)
                    VALUES (%s,%s,'RBAC-03 hold test',now()+interval '1 hour') RETURNING id""",
                    (super_admin["id"], a["id"])).fetchone()["id"]
            with connect() as db, proven():  # company A's lane goes live, confirmed by its local admin at today's figures
                settings = policy_store.snapshot(db, a["id"])["settings"]
                policy_store.set_lane(db, a["people"]["admin"], a["id"], LANE, "live",
                                      confirm=policy.lane_figures(TEST_LANES[LANE], settings))
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            yield {"connect": connect, "a": a, "b": b, "super_admin": super_admin, "support": support,
                   "client": client}
        finally:
            patch.undo()
            _close_idle_connections()


def _headers(world, user_id, support=None):
    session_id = str(uuid.uuid4())
    with world["connect"]() as db:
        db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
            VALUES (%s,%s,%s,now()+interval '2 hours')""", (session_id, uuid.uuid4().hex, user_id))
    headers = {**HEADERS, "Cookie": f"{main.ACCESS}={main.create_access_token(str(user_id), session_id)}"}
    if support:
        headers[main.SUPPORT_SESSION_HEADER] = str(support)
    return headers


def _call(world, method, path, user_id, *, json=None, support=None):
    return world["client"].request(method, path, json=json, headers=_headers(world, user_id, support))


def _super(world, method, path, json=None, support=None):
    return _call(world, method, path, world["super_admin"]["id"], json=json, support=support)


def _code(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code, detail
    assert detail["requestId"] and response.headers["X-Request-ID"] == detail["requestId"]


def _place(world, scope="company", company="a", reason="RBAC-03: incident on the platform"):
    body = {"scope": scope, "reason": reason}
    if scope == "company":
        body["tenantId"] = str(world[company]["id"])
    response = _super(world, "POST", HOLDS, json=body)
    assert response.status_code == 200, response.text
    return response


def _lift(world, hold_id, reason="RBAC-03: incident closed"):
    response = _super(world, "POST", f"{HOLDS}/lift", json={"holdId": str(hold_id), "reason": reason})
    assert response.status_code == 200, response.text
    return response


def _stops(world, company="a"):
    with world["connect"]() as db:
        return policy_store.stops(db, world[company]["id"])


def _evaluate(world, company="a"):
    with world["connect"]() as db:
        return policy_store.evaluate(db, world[company]["id"], BILL, INPUTS)


def _company_rows(world, company="a"):
    """Every row the company's own choices live in. A hold must change none of them."""
    tenant = world[company]["id"]
    with world["connect"]() as db:
        return {
            "autonomy_policies": db.execute("""SELECT id, version, settings, lanes FROM autonomy_policies
                                               WHERE tenant_id=%s ORDER BY version""", (tenant,)).fetchall(),
            "agent_lane_state": db.execute("""SELECT * FROM agent_lane_state WHERE tenant_id=%s ORDER BY lane""",
                                           (tenant,)).fetchall(),
            "validation_rules": db.execute("SELECT * FROM validation_rules WHERE tenant_id=%s",
                                           (tenant,)).fetchall(),
        }


def _lane_modes(world, company="a"):
    with world["connect"]() as db:
        view = policy_store.view(db, world[company]["id"])
    return {lane["name"]: (lane["mode"], lane["owner"], lane["confirmed"]) for lane in view["lanes"]}


def _audit(world, company, since, action):
    with world["connect"]() as db:
        return db.execute("""SELECT * FROM audit_logs WHERE tenant_id=%s AND action=%s AND created_at >= %s
                             ORDER BY created_at""", (world[company]["id"], action, since)).fetchall()


def _db_now(world):
    with world["connect"]() as db:
        return db.execute("SELECT now() AS now").fetchone()["now"]


# ------------------------------------------------------------------------------------------------ the 20 jobs

def _queue_jobs(world, count=20, company="a"):
    with world["connect"]() as db:
        return [row["id"] for row in db.execute("""INSERT INTO agent_jobs(tenant_id, agent_key, job_type)
            SELECT %s, 'bills', %s FROM generate_series(1, %s) RETURNING id""",
            (world[company]["id"], JOB_TYPE, count)).fetchall()]


def _queued(world, jobs):
    with world["connect"]() as db:
        return db.execute("SELECT count(*) AS n FROM agent_jobs WHERE id = ANY(%s::uuid[]) AND status = 'queued'",
                          ([str(job) for job in jobs],)).fetchone()["n"]


def _drain(world, jobs, acted=None):
    """Run the queued jobs through the dispatcher's claim/run/finish. A job "acts" when the policy lets the live lane
    run it automatically (tier 1 or tier 2), as a live playbook would before it executes. ``acted`` collects the
    jobs that acted even when the claim raises."""
    acted, decided = ([] if acted is None else acted), []

    def run(job):
        with world["connect"]() as db:
            decision = policy_store.evaluate(db, job["tenant_id"], BILL, INPUTS)
        decided.append(decision)
        if decision.tier in ("tier1", "tier2"):
            acted.append(job["id"])

    handlers = {JOB_TYPE: dispatcher.Handler(JOB_TYPE, "bills", run, None, __name__)}
    ran = []
    while (job := dispatcher.run_one(handlers, world["connect"])) is not None:
        ran.append(job)
    assert sorted(str(job["id"]) for job in ran) == sorted(str(job) for job in jobs)
    return acted, decided, ran


@contextmanager
def _table_unreadable(world):
    """The holds table cannot be read: renamed away for the block, then put back."""
    with world["connect"]() as db:
        db.execute("ALTER TABLE platform_holds RENAME TO platform_holds_away")
    try:
        yield
    finally:
        with world["connect"]() as db:
            db.execute("ALTER TABLE platform_holds_away RENAME TO platform_holds")


# ------------------------------------------------------------------------------------------------ tests

def test_the_lane_is_live_before_any_hold(world):
    assert _stops(world)["company"] is False and _stops(world)["platformHolds"] == []
    decision = _evaluate(world)
    assert (decision.tier, decision.lane) == ("tier2", LANE)


def test_only_a_super_admin_places_or_lifts_and_always_with_a_reason(world):
    a = world["a"]
    body = {"scope": "company", "tenantId": str(a["id"]), "reason": "not mine to place"}
    for person in ("admin", "accountant"):
        _code(_call(world, "GET", LANES, a["people"][person]["id"]), 403, "AGENT_POLICY_ROLE")
        _code(_call(world, "POST", HOLDS, a["people"][person]["id"], json=body), 403, "AGENT_POLICY_ROLE")
        _code(_call(world, "GET", HOLDS, a["people"][person]["id"]), 403, "AGENT_POLICY_ROLE")
    assert world["client"].post(HOLDS, json=body, headers=HEADERS).status_code == 401
    assert world["client"].get(LANES, headers=HEADERS).status_code == 401
    _code(_super(world, "POST", HOLDS, json={**body, "reason": ""}), 422, "AGENT_POLICY_INVALID")
    _code(_super(world, "POST", HOLDS, json={**body, "reason": "   "}), 422, "AGENT_POLICY_REASON_REQUIRED")
    _code(_super(world, "POST", HOLDS, json={"scope": "company", "reason": "which one?"}), 422, "AGENT_POLICY_INVALID")
    _code(_super(world, "POST", HOLDS, json={**body, "scope": "all"}), 422, "AGENT_POLICY_INVALID")
    _code(_super(world, "POST", HOLDS, json={**body, "tenantId": str(uuid.uuid4())}), 404,
          "PLATFORM_HOLD_COMPANY_UNKNOWN")
    assert _stops(world)["company"] is False  # nothing was placed by any refusal

    hold = _place(world).json()
    placed = _super(world, "GET", HOLDS).json()["items"][0]
    assert placed["placedByName"] == SUPER_NAME and placed["liftedByName"] is None
    assert "placedByName" not in hold and "liftedByName" not in hold
    assert (hold["scope"], hold["tenantId"], hold["inForce"]) == ("company", str(a["id"]), True)
    _code(_super(world, "POST", HOLDS, json=body), 409, "PLATFORM_HOLD_IN_FORCE")
    for person in ("admin", "accountant"):
        _code(_call(world, "POST", f"{HOLDS}/lift", a["people"][person]["id"],
                    json={"holdId": hold["id"], "reason": "let us go"}), 403, "AGENT_POLICY_ROLE")
    _code(_super(world, "POST", f"{HOLDS}/lift", json={"holdId": hold["id"], "reason": " "}), 422,
          "AGENT_POLICY_REASON_REQUIRED")
    _code(_super(world, "POST", f"{HOLDS}/lift", json={"holdId": hold["id"]}), 422, "AGENT_POLICY_INVALID")
    _code(_super(world, "POST", f"{HOLDS}/lift", json={"holdId": "not-an-id", "reason": "x"}), 422,
          "AGENT_POLICY_INVALID")
    _code(_super(world, "POST", f"{HOLDS}/lift", json={"holdId": str(uuid.uuid4()), "reason": "no such hold"}), 404,
          "PLATFORM_HOLD_UNKNOWN")
    assert _stops(world)["company"] is True  # still held after every refused lift
    lifted = _lift(world, hold["id"]).json()
    assert (lifted["inForce"], lifted["liftedBy"]) == (False, str(world["super_admin"]["id"]))
    _code(_super(world, "POST", f"{HOLDS}/lift", json={"holdId": hold["id"], "reason": "again"}), 409,
          "PLATFORM_HOLD_NOT_IN_FORCE")
    assert _stops(world)["company"] is False
    listed = _super(world, "GET", HOLDS).json()["items"]
    assert listed[0]["placedByName"] == listed[0]["liftedByName"] == SUPER_NAME
    assert listed[0]["id"] == hold["id"] and listed[0]["liftReason"] == "RBAC-03: incident closed"


def test_the_table_is_append_only_and_records_who_when_which_scope_the_reason_and_who_lifted(world):
    hold = _place(world, reason="RBAC-03: record check").json()
    _lift(world, hold["id"], reason="RBAC-03: record check done")
    with world["connect"]() as db:
        rows = db.execute("""SELECT * FROM platform_holds WHERE id=%s OR hold_id=%s ORDER BY created_at""",
                          (hold["id"], hold["id"])).fetchall()
    placed, lifted = rows
    assert (placed["event"], placed["tenant_id"], placed["actor_id"], placed["reason"]) == (
        "placed", world["a"]["id"], world["super_admin"]["id"], "RBAC-03: record check")
    assert (lifted["event"], lifted["hold_id"], lifted["tenant_id"], lifted["actor_id"], lifted["reason"]) == (
        "lifted", placed["id"], world["a"]["id"], world["super_admin"]["id"], "RBAC-03: record check done")
    assert placed["created_at"] <= lifted["created_at"]

    for statement in ("UPDATE platform_holds SET reason='changed'", "DELETE FROM platform_holds",
                      "TRUNCATE platform_holds"):
        with world["connect"]() as db, pytest.raises(psycopg.errors.InsufficientPrivilege) as caught:
            db.execute(statement)
        assert "AGENT_LOG_APPEND_ONLY" in str(caught.value)
    with world["connect"]() as db, pytest.raises(psycopg.errors.CheckViolation) as caught:
        db.execute("""INSERT INTO platform_holds(event, tenant_id, reason, actor_id)
                      VALUES ('placed', %s, 'by a company admin', %s)""",
                   (world["a"]["id"], world["a"]["people"]["admin"]["id"]))
    assert "PLATFORM_HOLD_ACTOR" in str(caught.value)
    with world["connect"]() as db, pytest.raises(psycopg.errors.CheckViolation) as caught:
        db.execute("""INSERT INTO platform_holds(event, hold_id, tenant_id, reason, actor_id)
                      VALUES ('lifted', %s, %s, 'other scope', %s)""",
                   (placed["id"], world["b"]["id"], world["super_admin"]["id"]))
    assert "PLATFORM_HOLD_LIFT" in str(caught.value)
    with world["connect"]() as db, pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("""INSERT INTO platform_holds(event, hold_id, tenant_id, reason, actor_id)
                      VALUES ('lifted', %s, %s, 'a second lift', %s)""",
                   (placed["id"], world["a"]["id"], world["super_admin"]["id"]))
    with world["connect"]() as db, pytest.raises(psycopg.errors.CheckViolation):
        db.execute("""INSERT INTO platform_holds(event, tenant_id, reason, actor_id) VALUES ('placed', %s, ' ', %s)""",
                   (world["a"]["id"], world["super_admin"]["id"]))


def test_a_hold_is_a_layer_and_lifting_gives_back_what_the_company_chose(world):
    before_rows, before_modes = _company_rows(world), _lane_modes(world)
    assert before_modes[LANE][0] == "live"
    with world["connect"]() as db:
        before_view = policy_store.view(db, world["a"]["id"])
    hold = _place(world).json()

    held = _evaluate(world)
    assert (held.tier, held.reasons) == ("tier3", (policy.STOP_COMPANY,))  # it can only lower a tier
    with world["connect"]() as db:
        view = policy_store.view(db, world["a"]["id"])
        assert bills._stopped(db, world["a"]["id"]) is True  # the Bills playbook skips the company
        assert bills._stopped(db, world["b"]["id"]) is False  # another company runs on
    assert view["stops"]["company"] is True and view["stops"]["platformHold"] is True
    assert view["stops"]["details"] == []  # the company's own stop switch was never set
    assert _company_rows(world) == before_rows and _lane_modes(world) == before_modes

    _lift(world, hold["id"])
    with world["connect"]() as db:
        after_view = policy_store.view(db, world["a"]["id"])
    assert _company_rows(world) == before_rows and _lane_modes(world) == before_modes
    assert after_view == before_view
    assert _evaluate(world).tier == "tier2"


def test_a_hold_on_every_company_holds_each_and_lifting_it_frees_each(world):
    since = _db_now(world)
    hold = _place(world, scope="all", reason="RBAC-03: platform-wide incident").json()
    with world["connect"]() as db:
        active = db.execute("SELECT count(*) AS n FROM tenants WHERE status='active'").fetchone()["n"]
    assert hold["auditRows"] == active >= 2
    assert hold["tenantId"] is None and hold["scope"] == "all"
    assert _stops(world, "a")["company"] is True and _stops(world, "b")["company"] is True
    company_hold = _place(world, company="b", reason="RBAC-03: B alone").json()  # a second layer, its own scope
    _lift(world, hold["id"])
    assert _stops(world, "a")["company"] is False and _stops(world, "b")["company"] is True  # B's own hold stays
    _lift(world, company_hold["id"])
    assert _stops(world, "b")["company"] is False
    assert len(_audit(world, "a", since, "agent_policy.paused")) == 1
    assert len(_audit(world, "b", since, "agent_policy.paused")) == 2


def test_placing_and_lifting_reach_sec05s_stop_switch_rule(world):
    since = _db_now(world)
    placed = _place(world, reason="RBAC-03: alert check")
    lifted = _lift(world, placed.json()["id"], reason="RBAC-03: alert check done")
    rows = {action: _audit(world, "a", since, action) for action in ("agent_policy.paused", "agent_policy.resumed")}
    assert all(len(found) == 1 for found in rows.values())
    paused = rows["agent_policy.paused"][0]
    assert (paused["role"], paused["user_id"], paused["resource"]) == (
        "super_admin", world["super_admin"]["id"], f"platform_holds:{placed.json()['id']}")
    with world["connect"]() as db:
        alerts = [alert for alert in rules.collect(db, world["a"]["id"], datetime.now(UTC) + timedelta(minutes=1))
                  if alert.rule == "stop_switch" and alert.at >= since]
    assert [alert.summary for alert in alerts] == [f"{SUPER_NAME} set the company's stop switch.",
                                                   f"{SUPER_NAME} lifted the company's stop switch."]
    assert placed.headers["X-Request-ID"] in alerts[0].ref and lifted.headers["X-Request-ID"] in alerts[1].ref


def test_a_super_admin_is_refused_on_company_policy_routes_and_cannot_resume_a_companys_pause(world):
    a = world["a"]
    accountant, admin = a["people"]["accountant"], a["people"]["admin"]
    assert _call(world, "POST", "/api/agents/policy/stop", accountant["id"],
                 json={"reason": "RBAC-03: the company stops itself"}).status_code == 200
    hold = _place(world).json()
    for support in (None, world["support"]):
        _code(_super(world, "POST", "/api/agents/policy/stop/lift", json={"reason": "resume"}, support=support),
              403, "SUPER_ADMIN_NOT_ALLOWED")
        _code(_super(world, "POST", f"/api/agents/policy/lanes/{LANE}/resume", json={"reason": "resume"},
                     support=support), 403, "SUPER_ADMIN_NOT_ALLOWED")
        _code(_super(world, "GET", "/api/agents/policy", support=support), 403, "SUPER_ADMIN_NOT_ALLOWED")
        _code(_super(world, "PUT", f"/api/agents/policy/lanes/{LANE}", json={"mode": "off"}, support=support),
              403, "SUPER_ADMIN_NOT_ALLOWED")
    with world["connect"]() as db, pytest.raises(policy_store.PolicyRefusal) as caught:
        policy_store.lift(db, world["super_admin"], a["id"], policy_store.stop_key("company"), "resume")
    assert caught.value.code == "AGENT_POLICY_ROLE"

    _lift(world, hold["id"])
    stops = _stops(world)
    assert stops["company"] is True and stops["platformHolds"] == []  # the company's own stop is untouched
    assert [detail["key"] for detail in stops["details"]] == ["*"]
    assert _call(world, "POST", "/api/agents/policy/stop/lift", admin["id"],
                 json={"reason": "RBAC-03: the company resumes itself"}).status_code == 200
    assert _stops(world)["company"] is False and _evaluate(world).tier == "tier2"


def test_if_the_table_cannot_be_read_nothing_runs(world):
    with _table_unreadable(world):
        _code(_super(world, "GET", LANES), 503, "AGENT_POLICY_UNAVAILABLE")
        with world["connect"]() as db, pytest.raises(policy_store.PolicyUnavailable):
            policy_store.stops(db, world["a"]["id"])
        with world["connect"]() as db, pytest.raises(policy_store.PolicyUnavailable):
            bills._stopped(db, world["b"]["id"])  # the Bills playbook's run fails, and does nothing
        decision = _evaluate(world)
        assert (decision.tier, decision.reasons) == ("tier3", (policy.POLICY_UNAVAILABLE,))
        _code(_call(world, "GET", "/api/agents/policy", world["a"]["people"]["admin"]["id"]), 503,
              "AGENT_POLICY_UNAVAILABLE")
    assert _evaluate(world).tier == "tier2"


def test_measure_twenty_queued_jobs_with_a_live_lane(world):
    before_modes = _lane_modes(world)
    assert before_modes[LANE][0] == "live" and _evaluate(world).tier == "tier2"

    # RBAC-03's point stays: under a hold, or with the holds table unreadable, nothing acts. Since AG-38 the measure
    # proves the stronger rule: a held company has no job claimed at all, and the claim fails closed when the holds
    # cannot be read; the jobs stay queued and run after the lift.
    hold = _place(world, reason="RBAC-03 measure: hold").json()
    held_jobs = _queue_jobs(world)
    assert _evaluate(world).reasons == (policy.STOP_COMPANY,)  # the policy's own answer under the hold
    acted, _decided, ran = _drain(world, [])
    held = (len(acted), len(ran), _queued(world, held_jobs))
    assert held == (0, 0, 20)

    _lift(world, hold["id"], reason="RBAC-03 measure: lift before the unreadable table")
    with _table_unreadable(world):
        unreadable_jobs = _queue_jobs(world)
        assert _evaluate(world).reasons == (policy.POLICY_UNAVAILABLE,)
        acted = []
        with pytest.raises(psycopg.errors.UndefinedTable):  # the claim reads the holds: it fails closed
            _drain(world, [], acted)
    unreadable = (len(acted), _queued(world, held_jobs + unreadable_jobs))
    assert unreadable == (0, 40)

    after_modes = _lane_modes(world)
    assert after_modes == before_modes
    jobs = held_jobs + unreadable_jobs + _queue_jobs(world)
    acted, _decided, ran = _drain(world, jobs)
    lifted = (len(acted), len(ran))
    assert lifted == (60, 60) and {job["outcome"] for job in ran} == {"succeeded"}
    print(f"\nRBAC-03 measure (AG-38 rule): held {held[1]} of 20 claimed, {held[0]} acted, {held[2]} still queued; "
          f"table unreadable {unreadable[0]} acted, {unreadable[1]} of 40 still queued; after the lift {lifted[0]} of "
          f"{lifted[1]} acted; lane modes before/after {before_modes == after_modes}")


def _platform_items(world):
    response = _super(world, "GET", LANES)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"items"}
    for item in body["items"]:
        assert set(item) == {"tenantId", "companyName", "held", "lanes"}
        assert type(item["held"]) is bool
        assert set(item["lanes"]) == {"off", "shadow", "live"}
    return body["items"]


def test_platform_counts_follow_policy_even_when_stopped_or_held(world, monkeypatch):
    a, b = world["a"], world["b"]
    extra = Lane("bill.unset", "document.post_bill", "tier2", limit="amount")
    monkeypatch.setattr(lane_registry, "_registry", {**TEST_LANES, extra.name: extra})
    with world["connect"]() as db:
        policy_store.set_lane(db, b["people"]["admin"], b["id"], LANE, "shadow")
        companies = db.execute("SELECT id, name FROM tenants WHERE status='active' ORDER BY name, id").fetchall()
    before = _platform_items(world)
    assert [(item["tenantId"], item["companyName"]) for item in before] == [
        (str(row["id"]), row["name"]) for row in companies]
    by_id = {item["tenantId"]: item for item in before}
    assert by_id[str(a["id"])]["lanes"] == {"off": 1, "shadow": 0, "live": 1}
    assert by_id[str(b["id"])]["lanes"] == {"off": 1, "shadow": 1, "live": 0}
    assert not any(item["held"] for item in before)

    company = _place(world).json()["id"]
    assert _platform_items(world) == [
        {**item, "held": item["tenantId"] == str(a["id"])} for item in before]
    everyone = _place(world, scope="all").json()["id"]
    assert _platform_items(world) == [{**item, "held": True} for item in before]
    _lift(world, company)
    assert _platform_items(world) == [{**item, "held": True} for item in before]
    _lift(world, everyone)
    assert _platform_items(world) == before

    for key in (policy_store.stop_key("lane", LANE), policy_store.stop_key("company")):
        with world["connect"]() as db:
            policy_store.pause(db, a["people"]["admin"], a["id"], key, "FE-11 pause")
        assert _platform_items(world) == before
        with world["connect"]() as db:
            policy_store.lift(db, a["people"]["admin"], a["id"], key, "FE-11 resume")


def test_no_registered_lanes_still_lists_companies(world, monkeypatch):
    monkeypatch.setattr(lane_registry, "_registry", {})
    items = _platform_items(world)
    assert len(items) >= 2
    assert all(item["lanes"] == {"off": 0, "shadow": 0, "live": 0} for item in items)


def test_platform_lanes_reads_once_and_skips_inactive_companies(world):
    with world["connect"]() as db, db.transaction(force_rollback=True):
        counted = Mock(wraps=db)
        before = platform_hold.platform_lanes(counted)
        assert counted.execute.call_count == 1
        added = db.execute("""INSERT INTO tenants(name, registration_number, admin_email, status)
            SELECT 'FE11 ' || n, 'fe11-' || n, 'fe11@example.test',
                   CASE WHEN n = 0 THEN 'suspended' ELSE 'active' END
            FROM generate_series(0, 10) n RETURNING id, status""").fetchall()
        counted.reset_mock()
        after = platform_hold.platform_lanes(counted)
        assert counted.execute.call_count == 1
        assert len(after) == len(before) + 10
        by_id = {item["tenantId"]: item for item in after}
        for row in added:
            if row["status"] == "suspended":
                assert str(row["id"]) not in by_id
            else:
                assert by_id[str(row["id"])]["lanes"] == {"off": 1, "shadow": 0, "live": 0}
