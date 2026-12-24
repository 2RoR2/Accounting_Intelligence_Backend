"""AG-05: autonomy settings, stops and platform ceilings against PostgreSQL (docs/specs/AG-05.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema and every migration and
two synthetic companies. One test lane (``bill.known_supplier`` for ``document.post_bill``) is installed for the
module, since AG-05 ships none. The Measure's cases:

- a pause by an accountant, which only a local admin lifts, with a reason (also the stop switch and an agent's pause);
- a lane whose owner is no longer an active local admin is treated as shadow until another local admin confirms it;
- a raised platform ceiling waits 24 hours from the save and is logged at once; a lowered one applies at once.

And the other Done-when items: the 4.7 defaults with every lane off, settings only by a local admin and inside the
ceilings, a lane live only with its figures confirmed and its owner recorded, "two people above RM X" read from
validation_rules, and the batch stop. The tests run in file order and build on each other; the platform test runs
last because it changes the one platform row.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import json
import os
import queue
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations
from services.agents import lanes as lane_registry
from services.agents import ledger, policy, policy_store
from services.agents.lanes import Lane
from services.agents.principals import ensure_agent_users
from tests.integration.lane_evidence import proven

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
LANE = "bill.known_supplier"
TEST_LANES = lane_registry.build([Lane(LANE, "document.post_bill", "tier2", facts=("period_open",), limit="amount",
                                       description="AG-05 test lane")], {"document.post_bill": "ledger"})
BILL = SimpleNamespace(name="document.post_bill", effect_class="ledger")
INPUTS = {"amount": "250.00", "date": "2026-12-15", "currency": "MYR", "agent_key": "bills"}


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
    marker = f"ag05-{label}-{uuid.uuid4().hex[:6]}"
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
        VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
    people = {key: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant["id"], f"{marker} {key}", f"{key}.{marker}@example.test", role)).fetchone())
        for key, role in (("admin", "local_admin"), ("admin2", "local_admin"), ("accountant", "accountant"))}
    db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
        VALUES (%s,'2026-12','2026-12-01','2026-12-31','open')""", (tenant["id"],))
    return {"id": tenant["id"], "people": people, "agents": ensure_agent_users(db, tenant["id"])}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _new_database("ag05_policy_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                           "AUTH_SECRET": "synthetic-auth-secret-for-ag05-policy-tests",
                           "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
            patch.setenv(key, value)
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
                super_admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                    VALUES (NULL,'AG-05 Super Admin','super.ag05@example.test','super_admin','active',false)
                    RETURNING *""").fetchone()
                support = db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at)
                    VALUES (%s,%s,'AG-05 policy test',now()+interval '1 hour') RETURNING id""",
                    (super_admin["id"], a["id"])).fetchone()["id"]
                platform = db.execute("SELECT * FROM autonomy_policies WHERE tenant_id IS NULL").fetchone()
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            yield {"connect": connect, "a": a, "b": b, "super_admin": dict(super_admin), "support": support,
                   "client": client, "platform": dict(platform)}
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


def _person(world, company, key):
    return world[company]["people"][key]["id"]


def _code(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code, detail
    assert detail["requestId"] and response.headers["X-Request-ID"] == detail["requestId"]


def _evaluate(world, company="a", at=None, **inputs):
    with world["connect"]() as db:
        return policy_store.evaluate(db, world[company]["id"], BILL, {**INPUTS, **inputs}, at=at)


def _confirm(world, company, key):
    """The local admin ``key`` confirms the test lane at the figures the screen shows."""
    view = _call(world, "GET", "/api/agents/policy", _person(world, company, key))
    assert view.status_code == 200, view.text
    figures = next(lane for lane in view.json()["lanes"] if lane["name"] == LANE)["figures"]
    with proven():
        return _call(world, "PUT", f"/api/agents/policy/lanes/{LANE}", _person(world, company, key),
                     json={"mode": "live", "confirm": figures})


def _audit(world, company, action):
    with world["connect"]() as db:
        tenant = world[company]["id"] if company else None
        return db.execute("""SELECT * FROM audit_logs WHERE action=%s AND tenant_id IS NOT DISTINCT FROM %s
                             ORDER BY created_at""", (action, tenant)).fetchall()


# ------------------------------------------------------------------------------------------------ tests

def test_a_company_starts_on_the_demo_defaults_with_every_lane_off(world):
    response = _call(world, "GET", "/api/agents/policy", _person(world, "b", "accountant"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source"] == "defaults"
    assert body["settings"] == policy_store.settings_json(policy_store.DEFAULT_SETTINGS)
    assert body["platform"] == {"version": 1, "amountCeiling": "5000.00", "smallItemsCeiling": "300.00",
                                "sampleFloorOneIn": 10}
    assert [(lane["name"], lane["mode"], lane["on"], lane["why"]) for lane in body["lanes"]] == [
        (LANE, "off", False, "off")]
    assert body["twoPeopleAbove"] is None and body["stops"]["company"] is False
    decision = _evaluate(world, "b")
    assert (decision.tier, decision.lane) == ("tier3", None)
    assert decision.reasons[:2] == (f"lane:{LANE}", "failed:lane_on:off")
    assert decision.policy == {"id": str(world["platform"]["id"]), "version": 1}


def test_a_super_admin_and_nobody_are_refused_the_company_routes(world):
    super_id = world["super_admin"]["id"]
    _code(_call(world, "GET", "/api/agents/policy", super_id), 403, "SUPER_ADMIN_NOT_ALLOWED")
    _code(_call(world, "GET", "/api/agents/policy", super_id, support=world["support"]), 403,
          "SUPER_ADMIN_NOT_ALLOWED")
    _code(_call(world, "POST", "/api/agents/policy/stop", super_id, json={"reason": "x"}), 403,
          "SUPER_ADMIN_NOT_ALLOWED")
    nobody = world["client"].get("/api/agents/policy", headers=HEADERS)
    assert nobody.status_code == 401


def test_only_a_local_admin_changes_settings_and_only_inside_the_ceilings(world):
    admin, accountant = _person(world, "a", "admin"), _person(world, "a", "accountant")
    path = "/api/agents/policy/settings"
    _code(_call(world, "PUT", path, accountant, json={"settings": {"amountLimit": "800.00"}}), 403,
          "AGENT_POLICY_ROLE")
    _code(_call(world, "PUT", path, admin, json={"settings": {"amountLimit": "6000.00"}}), 422,
          "AGENT_POLICY_OUTSIDE_CEILING")
    _code(_call(world, "PUT", path, admin, json={"settings": {"smallItemsLimit": "301.00"}}), 422,
          "AGENT_POLICY_OUTSIDE_CEILING")
    _code(_call(world, "PUT", path, admin, json={"settings": {"sampleOneIn": 20}}), 422,
          "AGENT_POLICY_OUTSIDE_CEILING")  # 1 in 20 checks fewer than the platform's 1 in 10
    _code(_call(world, "PUT", path, admin, json={"settings": {"dailyCapItems": 51}}), 422,
          "AGENT_POLICY_OUTSIDE_CEILING")
    _code(_call(world, "PUT", path, admin, json={"settings": {"dailyCapValue": "20000.01"}}), 422,
          "AGENT_POLICY_OUTSIDE_CEILING")
    _code(_call(world, "PUT", path, admin, json={"settings": {"reviewLapseDays": 6}}), 422,
          "AGENT_POLICY_OUTSIDE_CEILING")
    _code(_call(world, "PUT", path, admin, json={"settings": {"approvalLimitAmount": "5000.00"}}), 422,
          "AGENT_POLICY_INVALID")  # "two people above RM X" is not a second setting here
    _code(_call(world, "PUT", path, admin, json={"settings": "amountLimit=1"}), 422, "AGENT_POLICY_INVALID")
    fewer = [name for name in policy_store.DEFAULT_EXCLUDED if name != "entertainment"]
    _code(_call(world, "PUT", path, admin, json={"settings": {"excludedReceiptTypes": fewer}}), 422,
          "AGENT_POLICY_NOTE_REQUIRED")

    more = [*policy_store.DEFAULT_EXCLUDED, "alcohol"]
    saved = _call(world, "PUT", path, admin, json={"settings": {"amountLimit": "800.00", "sampleOneIn": 5,
                                                                "excludedReceiptTypes": more},
                                                   "note": "AG-05 test: check more, add a type"})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["source"] == "company" and body["version"] == 1
    assert (body["settings"]["amountLimit"], body["settings"]["sampleOneIn"]) == ("800.00", 5)
    assert body["settings"]["excludedReceiptTypes"][-1] == "alcohol"
    again = _call(world, "PUT", path, admin, json={"settings": {"excludedReceiptTypes": fewer},
                                                   "note": "Entertainment is reviewed by hand here"})
    assert again.status_code == 200, again.text
    assert again.json()["version"] == 2
    _code(_call(world, "PUT", path, admin, json={"settings": {"amountLimit": "800.00"}}), 409,
          "AGENT_POLICY_NO_CHANGE")
    versions = _call(world, "GET", "/api/agents/policy/versions", accountant).json()["items"]
    assert [item["version"] for item in versions] == [2, 1]
    assert versions[0]["note"] == "Entertainment is reviewed by hand here"
    assert len(_audit(world, "a", "agent_policy.settings_saved")) == 2


def test_a_lane_goes_live_only_with_its_figures_confirmed_and_records_its_owner(world):
    admin, accountant = _person(world, "a", "admin"), _person(world, "a", "accountant")
    path = f"/api/agents/policy/lanes/{LANE}"
    _code(_call(world, "PUT", path, accountant, json={"mode": "live"}), 403, "AGENT_POLICY_ROLE")
    _code(_call(world, "PUT", path, admin, json={"mode": "live"}), 409, "AGENT_POLICY_CONFIRM_MISMATCH")
    _code(_call(world, "PUT", path, admin, json={"mode": "live", "confirm": {"limit": "800.00"}}), 409,
          "AGENT_POLICY_CONFIRM_MISMATCH")
    _code(_call(world, "PUT", "/api/agents/policy/lanes/bill.unknown", admin, json={"mode": "live"}), 404,
          "AGENT_POLICY_LANE_UNKNOWN")
    _code(_call(world, "PUT", path, admin, json={"mode": "sideways"}), 422, "AGENT_POLICY_INVALID")
    assert _evaluate(world).tier == "tier3"

    response = _confirm(world, "a", "admin")
    assert response.status_code == 200, response.text
    lane = next(item for item in response.json()["lanes"] if item["name"] == LANE)
    assert (lane["mode"], lane["owner"], lane["on"]) == ("live", str(admin), True)
    decision = _evaluate(world)
    assert (decision.tier, decision.lane, str(decision.lane_owner_id)) == ("tier2", LANE, str(admin))
    assert decision.reasons == ("passed:lane_on", "passed:under_limit", "passed:period_open")
    assert decision.policy["version"] == response.json()["version"]
    _code(_confirm(world, "a", "admin"), 409, "AGENT_POLICY_NO_CHANGE")
    audit = _audit(world, "a", "agent_policy.lane_set")[-1]
    assert json.loads(audit["details"])["owner"] == str(admin)

    # A change to the figures leaves the lane unconfirmed until a local admin confirms again.
    changed = _call(world, "PUT", "/api/agents/policy/settings", admin, json={"settings": {"dailyCapItems": 19}})
    assert changed.status_code == 200, changed.text
    assert _evaluate(world).reasons[:2] == (f"lane:{LANE}", "failed:lane_on:unconfirmed")
    assert _confirm(world, "a", "admin").status_code == 200
    assert _evaluate(world).tier == "tier2"

    # The lane's own facts and limit still apply.
    assert "failed:period_open" in _evaluate(world, date="2025-01-15").reasons  # no period covers it
    assert "failed:period_open" in _evaluate(world, currency="USD").reasons
    assert "failed:under_limit:over_lane_limit" in _evaluate(world, amount="800.01").reasons
    assert _evaluate(world, "b").tier == "tier3"  # the other company's lane is still off


def test_a_pause_by_an_accountant_only_a_local_admin_lifts_with_a_reason(world):
    admin, accountant = _person(world, "a", "admin"), _person(world, "a", "accountant")
    assert _evaluate(world).tier == "tier2"

    stopped = _call(world, "POST", "/api/agents/policy/stop", accountant, json={"reason": "A supplier looks wrong"})
    assert stopped.status_code == 200, stopped.text
    assert (stopped.json()["paused"], stopped.json()["alreadyPaused"]) == (True, False)
    assert stopped.json()["policy"]["stops"]["company"] is True
    decision = _evaluate(world)
    assert (decision.tier, decision.lane, decision.reasons) == ("tier3", None, ("stop:company",))
    assert _evaluate(world, "b").reasons[0] != "stop:company"  # one company's switch only
    again = _call(world, "POST", "/api/agents/policy/stop", admin, json={"reason": "Second press"})
    assert again.json()["alreadyPaused"] is True
    _code(_call(world, "POST", "/api/agents/policy/stop/lift", accountant, json={"reason": "Looks fine"}), 403,
          "AGENT_POLICY_ROLE")
    _code(_call(world, "POST", "/api/agents/policy/stop/lift", admin, json={}), 422, "AGENT_POLICY_INVALID")
    _code(_call(world, "POST", "/api/agents/policy/stop/lift", admin, json={"reason": "   "}), 422,
          "AGENT_POLICY_REASON_REQUIRED")
    assert _evaluate(world).reasons == ("stop:company",)
    lifted = _call(world, "POST", "/api/agents/policy/stop/lift", admin, json={"reason": "Supplier checked"})
    assert lifted.status_code == 200, lifted.text
    assert lifted.json()["paused"] is False
    assert _evaluate(world).tier == "tier2"
    _code(_call(world, "POST", "/api/agents/policy/stop/lift", admin, json={"reason": "Twice"}), 409,
          "AGENT_POLICY_NOT_PAUSED")
    paused = _audit(world, "a", "agent_policy.paused")
    resumed = _audit(world, "a", "agent_policy.resumed")
    assert (paused[0]["user_id"], paused[0]["role"]) == (accountant, "accountant")
    assert len(paused) == 1  # the second press wrote nothing
    assert (resumed[-1]["user_id"], json.loads(resumed[-1]["details"])["reason"]) == (admin, "Supplier checked")

    # A lane's pause, the same way.
    lane_path = f"/api/agents/policy/lanes/{LANE}"
    assert _call(world, "POST", f"{lane_path}/pause", accountant, json={"reason": "Odd amounts"}).status_code == 200
    assert "failed:lane_on:paused" in _evaluate(world).reasons
    _code(_call(world, "POST", f"{lane_path}/resume", accountant, json={"reason": "ok"}), 403, "AGENT_POLICY_ROLE")
    assert _call(world, "POST", f"{lane_path}/resume", admin, json={"reason": "Amounts explained"}).status_code == 200
    assert _evaluate(world).tier == "tier2"

    # One agent's pause stops that agent only.
    agent_path = "/api/agents/policy/agents/bills"
    paused_agent = _call(world, "POST", f"{agent_path}/pause", accountant, json={"reason": "Bills agent misread"})
    assert paused_agent.status_code == 200, paused_agent.text
    assert _evaluate(world).reasons == ("stop:agent_paused",)
    assert _evaluate(world, agent_key="bank").tier == "tier2"
    _code(_call(world, "POST", "/api/agents/policy/agents/Not-An-Agent/pause", accountant, json={"reason": "x"}), 422,
          "AGENT_POLICY_INVALID")
    _code(_call(world, "POST", f"{agent_path}/resume", accountant, json={"reason": "ok"}), 403, "AGENT_POLICY_ROLE")
    assert _call(world, "POST", f"{agent_path}/resume", admin, json={"reason": "Reading fixed"}).status_code == 200
    assert _evaluate(world).tier == "tier2"


def test_a_lane_whose_owner_left_is_shadow_until_another_local_admin_confirms(world):
    admin, admin2 = _person(world, "a", "admin"), _person(world, "a", "admin2")
    assert str(_evaluate(world).lane_owner_id) == str(admin)
    with world["connect"]() as db:
        db.execute("UPDATE users SET status='disabled' WHERE id=%s", (admin,))
    try:
        decision = _evaluate(world)
        assert (decision.tier, decision.lane) == ("tier3", None)
        assert decision.reasons == (f"lane:{LANE}", "failed:lane_on:owner_left", "passed:under_limit",
                                    "passed:period_open", f"shadow:{LANE}")
        view = _call(world, "GET", "/api/agents/policy", admin2).json()
        lane = next(item for item in view["lanes"] if item["name"] == LANE)
        assert (lane["mode"], lane["ownerActive"], lane["why"]) == ("live", False, "owner_left")

        confirmed = _confirm(world, "a", "admin2")
        assert confirmed.status_code == 200, confirmed.text
        decision = _evaluate(world)
        assert (decision.tier, str(decision.lane_owner_id)) == ("tier2", str(admin2))
    finally:
        with world["connect"]() as db:
            db.execute("UPDATE users SET status='active' WHERE id=%s", (admin,))

    # An owner moved to another role has left the role too.
    with world["connect"]() as db:
        db.execute("UPDATE users SET role='accountant' WHERE id=%s", (admin2,))
    try:
        assert "failed:lane_on:owner_left" in _evaluate(world).reasons
    finally:
        with world["connect"]() as db:
            db.execute("UPDATE users SET role='local_admin' WHERE id=%s", (admin2,))
    assert _evaluate(world).tier == "tier2"


def test_two_people_above_rm_x_reads_validation_rules(world):
    admin, accountant = _person(world, "a", "admin"), _person(world, "a", "accountant")
    path = "/api/agents/policy/two-people"
    _code(_call(world, "PUT", path, accountant, json={"amount": "200.00"}), 403, "AGENT_POLICY_ROLE")
    set_limit = _call(world, "PUT", path, admin, json={"amount": "200.00"})
    assert set_limit.status_code == 200, set_limit.text
    assert set_limit.json()["twoPeopleAbove"] == "200.00"
    with world["connect"]() as db:
        row = db.execute("SELECT approval_limit_amount, approval_limit_currency FROM validation_rules "
                         "WHERE tenant_id=%s", (world["a"]["id"],)).fetchone()
        stored = db.execute("SELECT settings FROM autonomy_policies WHERE tenant_id=%s", (world["a"]["id"],)).fetchall()
    assert (str(row["approval_limit_amount"]), row["approval_limit_currency"]) == ("200.00", "MYR")
    assert not any("approval" in key.lower() or "two" in key.lower() for item in stored for key in item["settings"])
    assert _evaluate(world, amount="250.00").reasons == ("ceiling:two_people",)
    assert _evaluate(world, amount="200.00").reasons == ("ceiling:two_people",)
    assert _evaluate(world, amount="150.00").tier == "tier2"
    _code(_call(world, "PUT", path, admin, json={"amount": None}), 422, "AGENT_POLICY_NOTE_REQUIRED")
    cleared = _call(world, "PUT", path, admin, json={"amount": None, "note": "Back to one approver"})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["twoPeopleAbove"] is None
    assert _evaluate(world, amount="250.00").tier == "tier2"


def test_a_missing_or_overdue_batch_stops_automatic_actions(world, monkeypatch):
    admin2 = _person(world, "a", "admin2")
    tenant = world["a"]["id"]
    with world["connect"]() as db:
        snap = policy_store.snapshot(db, tenant)
        agent = world["a"]["agents"]["bills"]
        row = ledger.append_action(db, agent, action="document.post_bill", effect_class="ledger", tier="tier2",
                                   mode="live", arguments={"amount": "250.00"}, lane=LANE, lane_owner_id=admin2,
                                   reasons=["passed:lane_on"], policy={"id": snap["id"], "version": snap["version"]})
        ledger.append_event(db, agent, action_id=row["id"], event_type="executed")
        today = db.execute("SELECT (now() AT TIME ZONE 'Asia/Kuala_Lumpur')::date AS d").fetchone()["d"]
    assert _evaluate(world).tier == "tier2"  # today's items are reviewed in tomorrow's batch
    with world["connect"]() as db:
        assert policy_store.usage(db, tenant)[LANE]["items"] == 1
    later = datetime.now(UTC) + timedelta(days=7)
    assert _evaluate(world, at=later).reasons == ("stop:batch_missing",)
    with world["connect"]() as db:
        db.execute("INSERT INTO agent_review_batches(tenant_id,batch_date,status) VALUES (%s,%s,'open')",
                   (tenant, today))
    assert _evaluate(world, at=later).reasons == ("stop:batch_overdue",)
    assert _evaluate(world).tier == "tier2"
    with world["connect"]() as db:
        db.execute("""UPDATE agent_review_batches SET status='closed', closed_at=now(), closed_by=%s
                      WHERE tenant_id=%s AND batch_date=%s""", (admin2, tenant, today))
    assert _evaluate(world, at=later).tier == "tier2"

    # No tier 2 lane can be switched live while the batch is missing or overdue.
    lane_path = f"/api/agents/policy/lanes/{LANE}"
    assert _call(world, "PUT", lane_path, admin2, json={"mode": "shadow"}).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(policy_store, "batch_state", lambda *args, **kwargs: {
            "missing": True, "overdue": False, "today": today.isoformat(), "unreviewedDays": []})
        _code(_confirm(world, "a", "admin2"), 409, "AGENT_POLICY_BATCH_OVERDUE")
    assert _confirm(world, "a", "admin2").status_code == 200
    assert _evaluate(world).tier == "tier2"


def test_the_never_list_cannot_be_enabled(world):
    with pytest.raises(lane_registry.LaneError):
        lane_registry.build([Lane("journal.undo", "journal.reverse", "tier1")], {"journal.reverse": "ledger"})
    with pytest.raises(lane_registry.LaneError):
        lane_registry.build([Lane("payment.run", "payment.release", "tier2")], {"payment.release": "ledger"})
    with world["connect"]() as db:
        never = policy_store.evaluate(db, world["a"]["id"], SimpleNamespace(name="payment.release",
                                                                             effect_class="ledger"), INPUTS)
    assert (never.tier, never.reasons) == ("never", (policy.CEILING_NEVER_RUN,))


def test_platform_ceilings_raise_after_24_hours_and_lower_at_once(world):
    """Last: it changes the one platform row. Measure: a ceiling raised and lowered."""
    super_id, admin = world["super_admin"]["id"], _person(world, "a", "admin")
    path = "/api/agents/policy/platform"
    _code(_call(world, "GET", path, admin), 403, "AGENT_POLICY_ROLE")
    _code(_call(world, "PUT", path, admin, json={"settings": {"amountCeiling": "9000.00"}}), 403, "AGENT_POLICY_ROLE")
    start = _call(world, "GET", path, super_id).json()
    assert (start["inForce"]["version"], start["inForce"]["amountCeiling"], start["pending"]) == (1, "5000.00", [])

    raised = _call(world, "PUT", path, super_id, json={"settings": {"amountCeiling": "8000.00"},
                                                       "note": "AG-05 test raise"})
    assert raised.status_code == 200, raised.text
    body = raised.json()
    assert (body["inForce"]["version"], body["inForce"]["amountCeiling"]) == (1, "5000.00")
    assert [(item["version"], item["amountCeiling"]) for item in body["pending"]] == [(2, "8000.00")]
    with world["connect"]() as db:
        saved = db.execute("""SELECT created_at, effective_from FROM autonomy_policies
                              WHERE tenant_id IS NULL AND version=2""").fetchone()
        assert saved["effective_from"] - saved["created_at"] == timedelta(hours=24)  # counted from the save
        before = policy_store.active_platform(db, saved["created_at"] + timedelta(hours=23, minutes=59))
        after = policy_store.active_platform(db, saved["created_at"] + timedelta(hours=24))
    assert (before["amountCeiling"], after["amountCeiling"]) == (policy.money("5000.00"), policy.money("8000.00"))
    logged = _audit(world, None, "agent_policy.platform_raised")
    assert len(logged) == 1  # logged at once, before it takes effect
    assert json.loads(logged[0]["details"])["raised"] == {"amountCeiling": {"from": "5000.00", "to": "8000.00"}}
    assert logged[0]["created_at"] <= saved["created_at"] + timedelta(seconds=5)
    # A company cannot use the raise before it takes effect.
    _code(_call(world, "PUT", "/api/agents/policy/settings", admin, json={"settings": {"amountLimit": "6000.00"}}),
          422, "AGENT_POLICY_OUTSIDE_CEILING")

    lowered = _call(world, "PUT", path, super_id, json={"settings": {"amountCeiling": "500.00"}})
    assert lowered.status_code == 200, lowered.text
    body = lowered.json()
    assert (body["inForce"]["version"], body["inForce"]["amountCeiling"], body["pending"]) == (3, "500.00", [])
    assert len(_audit(world, None, "agent_policy.platform_raised")) == 1  # a lowering is no raise
    decision = _evaluate(world)  # the company's RM 800 limit is now above the ceiling, at once
    assert decision.tier == "tier3"
    assert "failed:under_limit:lane_limit_over_ceiling" in decision.reasons
    with world["connect"]() as db:
        later = policy_store.active_platform(db, datetime.now(UTC) + timedelta(hours=25))
    assert later["amountCeiling"] == policy.money("500.00")  # the lowering replaced the pending raise

    # Raise one ceiling and lower another in one save: the lowering applies now, the raise in 24 hours.
    mixed = _call(world, "PUT", path, super_id, json={"settings": {"amountCeiling": "5000.00",
                                                                   "smallItemsCeiling": "250.00"}})
    assert mixed.status_code == 200, mixed.text
    body = mixed.json()
    assert (body["inForce"]["version"], body["inForce"]["amountCeiling"], body["inForce"]["smallItemsCeiling"]) == (
        4, "500.00", "250.00")
    assert [(item["version"], item["amountCeiling"], item["smallItemsCeiling"]) for item in body["pending"]] == [
        (5, "5000.00", "250.00")]
    _code(_call(world, "PUT", path, super_id, json={"settings": {"amountCeiling": "5000.00"}}), 409,
          "AGENT_POLICY_NO_CHANGE")
    _code(_call(world, "PUT", path, super_id, json={"settings": {"smallItemsCeiling": "6000.00"}}), 422,
          "AGENT_POLICY_INVALID")
    _code(_call(world, "PUT", path, super_id, json={"settings": {"dailyCap": 5}}), 422, "AGENT_POLICY_INVALID")
