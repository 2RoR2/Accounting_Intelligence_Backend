"""AG-03: agent users, the agent tables and the hash-chained agent log (docs/specs/AG-03.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema and every migration.
Synthetic companies only. Checks:

- agent users are created once per company, also when two callers run at once;
- the database refuses a password or an authenticator on an agent, and an agent without a company;
- an agent cannot sign in, hold a session, reset a password, be invited, re-invited or managed;
- agents are absent from every people list, seat count, permission change, assignment and notification;
- 1,000 appends keep both chains whole, and tampering is detected or refused;
- UPDATE, DELETE and TRUNCATE on the two log tables and on autonomy_policies are refused;
- a row of one company cannot point at another company's agent, action or supplier;
- the platform policy row exists once; the migration runs twice and upgrades a database built without it;
- the KNT demo reset clears one company's agent rows and keeps the rest.

Skipped without TEST_DATABASE_URL.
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
from psycopg import errors, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations, check_runtime_schema
from services.admin import knt_reset
from services.agents import ledger
from services.agents.config import AGENTS, agent_email
from services.agents.principals import agent_actor, ensure_agent_users

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
MIGRATION = MIGRATIONS / "20261219_agent_schema.sql"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
AGENT_TABLES = ("agent_action_events", "agent_actions", "agent_review_batches", "agent_runs", "agent_jobs",
                "agent_lane_state", "agent_supplier_levels", "autonomy_policies")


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
    marker = f"ag03-{label}-{uuid.uuid4().hex[:6]}"
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
        VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
    people = {role: db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant["id"], f"{marker} {role}", f"{role}.{marker}@example.test", role)).fetchone()
        for role in ("local_admin", "accountant")}
    vendor = db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,%s) RETURNING id",
                        (tenant["id"], f"{marker} Supplier")).fetchone()["id"]
    agents = ensure_agent_users(db, tenant["id"])
    return {"id": tenant["id"], "people": people, "vendor": vendor, "agents": agents}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _new_database("ag03_agents_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                           "AUTH_SECRET": "synthetic-auth-secret-for-ag03-agent-tests",
                           "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
            patch.setenv(key, value)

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
                    VALUES (NULL,'AG-03 Super Admin','super.ag03@example.test','super_admin','active',false)
                    RETURNING *""").fetchone()
                support = db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at)
                    VALUES (%s,%s,'AG-03 agent test',now()+interval '1 hour') RETURNING id""",
                    (super_admin["id"], a["id"])).fetchone()["id"]
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            yield {"url": target, "connect": connect, "a": a, "b": b, "super_admin": super_admin,
                   "support": support, "client": client}
        finally:
            patch.undo()
            _close_idle_connections()


def _headers(world, user_id, support=None):
    """A real web session row and access cookie, as sign-in writes them (no second factor)."""
    session_id = str(uuid.uuid4())
    with world["connect"]() as db:
        db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
            VALUES (%s,%s,%s,now()+interval '2 hours')""", (session_id, uuid.uuid4().hex, user_id))
    headers = {**HEADERS, "Cookie": f"{main.ACCESS}={main.create_access_token(str(user_id), session_id)}"}
    if support:
        headers[main.SUPPORT_SESSION_HEADER] = str(support)
    return headers


def _call(world, method, path, user_id=None, *, json=None, params=None, support=None):
    headers = _headers(world, user_id, support) if user_id else HEADERS
    return world["client"].request(method, path, json=json, params=params, headers=headers)


def _refused(db, statement, params=()):
    with pytest.raises(psycopg.Error) as caught, db.transaction():
        db.execute(statement, params)
    return caught.value


# ------------------------------------------------------------------------------------------------ identities

def test_agent_users_are_created_once_per_company(world):
    a, b = world["a"], world["b"]
    with world["connect"]() as db:
        again = ensure_agent_users(db, a["id"])
        assert {k: r["id"] for k, r in again.items()} == {k: r["id"] for k, r in a["agents"].items()}
        for company in (a, b):
            rows = db.execute("SELECT * FROM users WHERE tenant_id=%s AND role='agent'", (company["id"],)).fetchall()
            assert sorted(r["agent_key"] for r in rows) == sorted(AGENTS)
            for row in rows:
                assert row["email"] == agent_email(company["id"], row["agent_key"])
                assert row["name"] == AGENTS[row["agent_key"]]
                assert row["password_hash"] is None and row["totp_secret_enc"] is None and not row["totp_enabled"]
        assert not {r["id"] for r in a["agents"].values()} & {r["id"] for r in b["agents"].values()}
        assert agent_actor(db, a["id"], "bills")["id"] == a["agents"]["bills"]["id"]
        with pytest.raises(LookupError):
            ensure_agent_users(db, uuid.uuid4())


def test_agent_users_created_at_once_give_seven_rows(world):
    with world["connect"]() as db:
        tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
            VALUES ('AG-03 race Trading','AG03RACE','race.ag03@example.test') RETURNING id""").fetchone()["id"]
    barrier, failures = threading.Barrier(4), []

    def create():
        try:
            with psycopg.connect(world["url"], row_factory=dict_row) as db:
                barrier.wait(timeout=10)
                ensure_agent_users(db, tenant)
        except Exception as exc:  # noqa: BLE001 - reported below
            failures.append(exc)

    threads = [threading.Thread(target=create) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not failures
    with world["connect"]() as db:
        assert db.execute("SELECT count(*) AS n FROM users WHERE tenant_id=%s AND role='agent'",
                          (tenant,)).fetchone()["n"] == len(AGENTS)


def test_database_refuses_a_password_or_authenticator_on_an_agent(world):
    a = world["a"]
    agent = a["agents"]["intake"]["id"]
    with world["connect"](autocommit=True) as db:
        for change in ("password_hash='x'", "totp_secret_enc='x'", "totp_enabled=true", "agent_key=NULL",
                       "agent_key='Not A Key'", "tenant_id=NULL"):
            error = _refused(db, f"UPDATE users SET {change} WHERE id=%s", (agent,))
            assert isinstance(error, (errors.CheckViolation, errors.NotNullViolation, errors.ForeignKeyViolation))
        error = _refused(db, "UPDATE users SET agent_key='intake2' WHERE id=%s", (a["people"]["accountant"]["id"],))
        assert isinstance(error, errors.CheckViolation)
        error = _refused(db, """INSERT INTO users(tenant_id,name,email,role,status,agent_key)
            VALUES (%s,'Copy','copy@agents.accordai.invalid','agent','active','intake')""", (a["id"],))
        assert isinstance(error, errors.UniqueViolation)


# ------------------------------------------------------------------------------------------------ kept out

def test_an_agent_cannot_sign_in(world):
    agent = world["a"]["agents"]["bills"]
    response = _call(world, "POST", "/api/auth/login", json={"email": agent["email"], "password": "Synthetic-1"})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "AUTH_INVALID_CREDENTIALS"
    with world["connect"]() as db:
        row = db.execute("""SELECT details FROM audit_logs WHERE action='SIGNIN_FAILED' AND user_id=%s
            ORDER BY created_at DESC LIMIT 1""", (agent["id"],)).fetchone()
    assert row and "reason=agent_account" in row["details"]


def test_an_agent_session_is_refused(world):
    response = _call(world, "GET", "/api/auth/me", world["a"]["agents"]["bank"]["id"])
    assert response.status_code == 401
    person = _call(world, "GET", "/api/auth/me", world["a"]["people"]["accountant"]["id"])
    assert person.status_code == 200


def test_an_agent_cannot_reset_a_password(world):
    agent = world["a"]["agents"]["close"]
    response = _call(world, "POST", "/api/auth/forgot-password", json={"email": agent["email"]})
    assert response.status_code == 200
    with world["connect"]() as db:
        assert not db.execute("SELECT 1 FROM password_challenges WHERE user_id=%s OR lower(email)=lower(%s)",
                              (agent["id"], agent["email"])).fetchone()


def test_an_agent_cannot_be_invited_or_managed(world):
    a = world["a"]
    admin, agent = a["people"]["local_admin"]["id"], a["agents"]["collections"]
    super_admin = world["super_admin"]["id"]
    assert _call(world, "POST", f"/api/users/{agent['id']}/resend-invitation", admin).status_code == 404
    assert _call(world, "POST", f"/api/users/{agent['id']}/resend-invitation", super_admin).status_code == 404
    assert _call(world, "PATCH", f"/api/users/{agent['id']}/status", admin,
                 json={"status": "disabled"}).status_code == 404
    assert _call(world, "PATCH", f"/api/users/{agent['id']}/credentials", admin,
                 json={"name": "Renamed"}).status_code == 404
    assert _call(world, "PATCH", f"/api/users/{agent['id']}/permissions", admin,
                 json={"permissionKey": "documents.export", "granted": True}).status_code == 404
    reserved = {"name": "Not An Agent", "email": "agent-new@agents.accordai.invalid"}
    assert _call(world, "POST", "/api/users/invitations", admin, json=reserved).status_code == 422
    assert _call(world, "POST", f"/api/tenants/{a['id']}/users", super_admin,
                 json={**reserved, "role": "accountant"}).status_code == 422
    with world["connect"]() as db:
        assert not db.execute("SELECT 1 FROM users WHERE email='agent-new@agents.accordai.invalid'").fetchone()
        unchanged = db.execute("SELECT name,status FROM users WHERE id=%s", (agent["id"],)).fetchone()
    assert unchanged == {"name": agent["name"], "status": "active"}


@pytest.mark.parametrize("who", ["local_admin", "accountant", "super_admin_support", "super_admin_param"])
def test_people_lists_leave_out_agents(world, who):
    a = world["a"]
    if who.startswith("super_admin"):
        support = world["support"]  # SEC-03: a Super Admin reads people only inside a support session
        params = {"tenant_id": str(a["id"])} if who == "super_admin_param" else None
        response = _call(world, "GET", "/api/users", world["super_admin"]["id"], support=support, params=params)
    else:
        response = _call(world, "GET", "/api/users", a["people"][who]["id"])
    assert response.status_code == 200
    listed = {item["id"] for item in response.json()}
    assert {str(p["id"]) for p in a["people"].values()} <= listed
    assert not listed & {str(r["id"]) for r in a["agents"].values()}
    assert all(item["role"] != "AGENT" for item in response.json())


def test_seat_counts_leave_out_agents(world):
    with world["connect"]() as db:
        company = _company(db, "seats")
    admin, super_admin = company["people"]["local_admin"]["id"], world["super_admin"]["id"]
    # Two people and seven agents: a limit of three is allowed and leaves one seat.
    assert _call(world, "PATCH", f"/api/tenants/{company['id']}/limit", super_admin,
                 json={"limit": 3}).status_code == 200
    assert _call(world, "PATCH", f"/api/tenants/{company['id']}/limit", super_admin,
                 json={"limit": 1}).status_code == 422
    first = _call(world, "POST", "/api/users/invitations", admin,
                  json={"name": "Third Person", "email": f"third.{company['id'].hex[:8]}@example.test"})
    assert first.status_code == 201, first.text
    full = _call(world, "POST", "/api/users/invitations", admin,
                 json={"name": "Fourth Person", "email": f"fourth.{company['id'].hex[:8]}@example.test"})
    assert full.status_code == 409


def test_assignment_and_notifications_leave_out_agents(world):
    from services.routes.documents import routes as documents

    a = world["a"]
    admin, accountant = a["people"]["local_admin"], a["people"]["accountant"]
    agent = a["agents"]["intake"]["id"]
    missing = str(uuid.uuid4())
    refused = _call(world, "PATCH", f"/api/exceptions/{missing}/assign", admin["id"], json={"userId": str(agent)})
    assert refused.status_code == 422
    person = _call(world, "PATCH", f"/api/exceptions/{missing}/assign", admin["id"],
                   json={"userId": str(accountant["id"])})
    assert person.status_code == 404  # the person passes the check; the exception does not exist
    # Document assignment is not filtered yet: see the follow-up in docs/specs/AG-03.md.
    with world["connect"]() as db:
        documents._notify_tenant_users(db, a["id"], admin["id"], "AG-03", "Synthetic notice.", "ag03",
                                       roles=("local_admin", "accountant", "agent"))
        recipients = {r["user_id"] for r in db.execute(
            "SELECT user_id FROM notifications WHERE tenant_id=%s AND resource='ag03'", (a["id"],))}
        db.rollback()
    assert recipients == {accountant["id"]}


# ------------------------------------------------------------------------------------------------ the log

def _actor(company, key="bills"):
    return dict(company["agents"][key])


def _person(company, role="accountant"):
    return dict(company["people"][role])


def test_a_thousand_appends_keep_both_chains_whole(world):
    with world["connect"]() as db:
        company = _company(db, "chain")
        policy = db.execute("SELECT id,version FROM autonomy_policies WHERE tenant_id IS NULL").fetchone()
        actions = []
        for n in range(700):
            row = ledger.append_action(
                db, _actor(company, ("bills", "bank", "intake")[n % 3]), action="bill.match_po",
                effect_class="status", tier="tier2", subject=("document", uuid.uuid4()),
                arguments={"amount": f"{n}.50", "supplierEmail": "ap@example.test", "lines": [n, n + 0.5]},
                proposal={"total": "12.30"}, evidence={"rule": "three_way"}, lane="bills.match",
                reasons=["within_ceiling"], policy=policy, mode="shadow" if n % 2 else "live")
            actions.append(row)
            if n % 7 == 0:
                ledger.append_event(db, ledger.system_actor(company["id"]), action_id=row["id"],
                                    event_type="expired", detail={"after": "7 days"})
        for row in actions[:200]:
            ledger.append_event(db, _person(company), action_id=row["id"], event_type="approved", reason="ok")
        db.commit()
        reports = ledger.verify_company(db, company["id"])
        counts = {r.table: r.rows for r in reports}
        assert all(r.ok for r in reports), reports
        assert counts["agent_actions"] + counts["agent_action_events"] >= 1000
        stored = db.execute("SELECT arguments FROM agent_actions WHERE tenant_id=%s AND seq=1",
                            (company["id"],)).fetchone()["arguments"]
        assert stored["supplierEmail"] == ledger.MASKED and stored["amount"] == "0.50"
        other = ledger.verify_chain(db, world["b"]["id"], "agent_actions")
        assert other.ok and other.rows == 0  # one chain per company


def test_tampering_is_detected_or_refused(world):
    with world["connect"]() as db:
        company = _company(db, "tamper")
        rows = [ledger.append_action(db, _actor(company), action="bill.draft", effect_class="draft", tier="tier1",
                                     arguments={"n": n}) for n in range(5)]
        db.commit()
        last = rows[-1]
        forged = {"id": uuid.uuid4(), "tenant_id": company["id"], "actor_role": "system", "actor_name": "System",
                  "action": "bill.draft", "effect_class": "draft", "mode": "live", "arguments": {}, "evidence": {},
                  "tier": "tier1", "reasons": [], "created_at": last["created_at"]}
        for seq, prev in ((last["seq"] + 1, "f" * 64), (last["seq"] + 2, last["row_hash"]),
                          (last["seq"], last["row_hash"])):
            row = {**forged, "seq": seq, "prev_hash": prev}
            row["row_hash"] = ledger.row_hash("agent_actions", row)
            with pytest.raises(psycopg.Error) as caught, db.transaction():
                db.execute("""INSERT INTO agent_actions(id,tenant_id,seq,prev_hash,row_hash,actor_role,actor_name,
                    action,effect_class,mode,arguments,evidence,tier,reasons,created_at)
                    VALUES (%(id)s,%(tenant_id)s,%(seq)s,%(prev_hash)s,%(row_hash)s,%(actor_role)s,%(actor_name)s,
                    %(action)s,%(effect_class)s,%(mode)s,%(arguments)s,%(evidence)s,%(tier)s,%(reasons)s,
                    %(created_at)s)""", {**row, "arguments": Jsonb({}), "evidence": Jsonb({}), "reasons": Jsonb([])})
            assert "AGENT_LOG_CHAIN_BROKEN" in str(caught.value)
        # An edit made with the guard switched off (only the table owner can) is found by verification.
        db.execute("ALTER TABLE agent_actions DISABLE TRIGGER agent_actions_append_only_row")
        db.execute("UPDATE agent_actions SET arguments='{\"n\": 99}' WHERE tenant_id=%s AND seq=3", (company["id"],))
        db.execute("ALTER TABLE agent_actions ENABLE TRIGGER agent_actions_append_only_row")
        report = ledger.verify_chain(db, company["id"], "agent_actions")
        db.rollback()
    assert (report.ok, report.first_bad_seq, report.problem) == (False, 3, "row_hash does not match the row")


@pytest.mark.parametrize("table", ["agent_actions", "agent_action_events", "autonomy_policies"])
def test_the_log_tables_refuse_update_delete_and_truncate(world, table):
    with world["connect"]() as db:
        company = _company(db, "append")
        action = ledger.append_action(db, _actor(company), action="bill.draft", effect_class="draft", tier="tier1")
        ledger.append_event(db, _person(company), action_id=action["id"], event_type="approved")
        db.execute("INSERT INTO autonomy_policies(tenant_id,version) VALUES (%s,1)", (company["id"],))
        db.commit()
    with world["connect"](autocommit=True) as db:
        target = sql.Identifier(table)
        for statement in (sql.SQL("UPDATE {} SET created_at=created_at WHERE tenant_id=%s").format(target),
                          sql.SQL("DELETE FROM {} WHERE tenant_id=%s").format(target)):
            error = _refused(db, statement, (company["id"],))
            assert isinstance(error, errors.InsufficientPrivilege) and "AGENT_LOG_APPEND_ONLY" in str(error)
        error = _refused(db, sql.SQL("TRUNCATE {} CASCADE").format(target))
        assert isinstance(error, errors.InsufficientPrivilege) and "AGENT_LOG_APPEND_ONLY" in str(error)
        assert db.execute(sql.SQL("SELECT count(*) AS n FROM {} WHERE tenant_id=%s").format(target),
                          (company["id"],)).fetchone()["n"] == 1


def test_the_ledger_refuses_actors_it_should_not_record(world):
    a = world["a"]
    with world["connect"]() as db:
        for actor in (dict(world["super_admin"]), {**_actor(a), "agent_key": None}, {"role": "system", "id": None}):
            with pytest.raises(ledger.LedgerError):
                ledger.append_action(db, actor, action="bill.draft", effect_class="draft", tier="tier1")
        with pytest.raises(ledger.LedgerError):
            ledger.append_action(db, _actor(a), action="bill.draft", effect_class="payment", tier="tier1")
        db.rollback()


def test_rows_cannot_point_at_another_company(world):
    a, b = world["a"], world["b"]
    with world["connect"]() as db:
        action = ledger.append_action(db, _actor(a), action="bill.draft", effect_class="draft", tier="tier1")
        db.commit()
        with pytest.raises(errors.ForeignKeyViolation):
            ledger.append_event(db, _person(b), action_id=action["id"], event_type="approved")
        db.rollback()
        foreign = [
            ("INSERT INTO agent_runs(tenant_id,agent_key,agent_user_id,trigger_kind,mode) VALUES (%s,'bills',%s,'t','live')",
             (b["id"], a["agents"]["bills"]["id"])),
            ("INSERT INTO agent_supplier_levels(tenant_id,vendor_id,action,reason) VALUES (%s,%s,'bill.post','r')",
             (b["id"], a["vendor"])),
            ("INSERT INTO agent_lane_state(tenant_id,lane,updated_by) VALUES (%s,'bills',%s)",
             (b["id"], a["people"]["local_admin"]["id"])),
            ("INSERT INTO agent_jobs(tenant_id,agent_key,job_type,created_by) VALUES (%s,'bills','t',%s)",
             (b["id"], a["people"]["local_admin"]["id"])),
        ]
        for statement, params in foreign:
            with pytest.raises(errors.ForeignKeyViolation), db.transaction():
                db.execute(statement, params)
        actor = {**_actor(b), "id": a["agents"]["bills"]["id"]}  # B's company, A's agent
        with pytest.raises(errors.ForeignKeyViolation):
            ledger.append_action(db, actor, action="bill.draft", effect_class="draft", tier="tier1")
        db.rollback()


# ------------------------------------------------------------------------------------------------ migration

def test_the_platform_policy_row_exists_once(world):
    with world["connect"]() as db:
        rows = db.execute("SELECT * FROM autonomy_policies WHERE tenant_id IS NULL").fetchall()
        assert len(rows) == 1
        assert rows[0]["version"] == 1
        assert rows[0]["settings"] == {"amountCeiling": "5000.00", "smallItemsCeiling": "300.00",
                                       "sampleFloorOneIn": 10}
        db.execute(MIGRATION.read_text(encoding="utf-8"))  # a third run: the fresh build already ran it twice
        assert db.execute("SELECT count(*) AS n FROM autonomy_policies WHERE tenant_id IS NULL").fetchone()["n"] == 1
        check_runtime_schema(db)
        db.rollback()


def test_the_migration_upgrades_a_database_built_without_it():
    """The schema file without its AG-03 section, plus every earlier migration, is the database before AG-03."""
    marker = "-- AG-03: agent identities, the agent tables of plan 5.6"
    text = SCHEMA.read_text(encoding="utf-8-sig")
    assert text.count(marker) == 1
    with _new_database("ag03_upgrade_") as target, psycopg.connect(target, row_factory=dict_row) as db:
        # Built by hand: apply_migrations ends with today's schema check, which a database before AG-03 fails.
        db.execute(text[:text.index(marker)])
        db.execute("CREATE TABLE schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name < MIGRATION.name:
                db.execute(path.read_text(encoding="utf-8-sig"))
                db.execute("INSERT INTO schema_migrations(name) VALUES (%s)", (path.name,))
        db.commit()
        assert not db.execute("SELECT to_regclass('agent_actions') AS t").fetchone()["t"]
        tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
            VALUES ('AG-03 upgrade Trading','AG03UP','up.ag03@example.test') RETURNING id""").fetchone()["id"]
        db.execute("""INSERT INTO users(tenant_id,name,email,role,status,password_hash) VALUES
            (%s,'Up Admin','admin.up.ag03@example.test','local_admin','active','hash'),
            (NULL,'Up Super','super.up.ag03@example.test','super_admin','active','hash')""", (tenant,))
        people = db.execute("SELECT * FROM users ORDER BY email").fetchall()
        db.commit()
        applied = apply_migrations(db, SCHEMA, MIGRATIONS)
        assert applied[0] == MIGRATION.name and all(name > MIGRATION.name for name in applied[1:])  # later ones follow
        db.execute(MIGRATION.read_text(encoding="utf-8"))
        db.commit()
        check_runtime_schema(db)
        assert db.execute("SELECT * FROM users ORDER BY email").fetchall() == [
            {**p, "agent_key": None} for p in people]
        assert len(ensure_agent_users(db, tenant)) == len(AGENTS)
        with pytest.raises(errors.CheckViolation), db.transaction():
            db.execute("UPDATE users SET tenant_id=NULL WHERE role='local_admin'")
        assert db.execute("SELECT count(*) AS n FROM autonomy_policies WHERE tenant_id IS NULL").fetchone()["n"] == 1


# ------------------------------------------------------------------------------------------------ demo reset

def test_the_demo_reset_clears_one_company_and_keeps_the_rest(world):
    with world["connect"]() as db:
        target, other = _company(db, "reset"), _company(db, "kept")
        for company in (target, other):
            action = ledger.append_action(db, _actor(company), action="bill.draft", effect_class="draft",
                                          tier="tier1")
            ledger.append_event(db, _person(company), action_id=action["id"], event_type="approved")
            tenant, admin = company["id"], company["people"]["local_admin"]["id"]
            db.execute("INSERT INTO autonomy_policies(tenant_id,version,created_by) VALUES (%s,1,%s)", (tenant, admin))
            db.execute("INSERT INTO agent_lane_state(tenant_id,lane,updated_by) VALUES (%s,'*',%s)", (tenant, admin))
            job = db.execute("INSERT INTO agent_jobs(tenant_id,agent_key,job_type) VALUES (%s,'bills','t') RETURNING id",
                             (tenant,)).fetchone()["id"]
            db.execute("""INSERT INTO agent_runs(tenant_id,agent_key,agent_user_id,job_id,trigger_kind,mode)
                VALUES (%s,'bills',%s,%s,'job','shadow')""", (tenant, company["agents"]["bills"]["id"], job))
            db.execute("INSERT INTO agent_review_batches(tenant_id,batch_date,reviewer_id) VALUES (%s,current_date,%s)",
                       (tenant, admin))
            db.execute("INSERT INTO agent_supplier_levels(tenant_id,vendor_id,action,reason) "
                       "VALUES (%s,%s,'bill.post','r')", (tenant, company["vendor"]))
        db.commit()

        def counts(tenant):
            return {table: db.execute(sql.SQL("SELECT count(*) AS n FROM {} WHERE tenant_id=%s")
                                      .format(sql.Identifier(table)), (tenant,)).fetchone()["n"]
                    for table in AGENT_TABLES}

        kept_before = counts(other["id"])
        assert all(kept_before.values())
        knt_reset.wipe(db, target["id"])
        db.commit()
        assert not any(counts(target["id"]).values())
        assert counts(other["id"]) == kept_before
        assert db.execute("SELECT count(*) AS n FROM autonomy_policies WHERE tenant_id IS NULL").fetchone()["n"] == 1
        assert db.execute("SELECT count(*) AS n FROM users WHERE tenant_id=%s AND role='agent'",
                          (target["id"],)).fetchone()["n"] == len(AGENTS)
        error = _refused(db, "DELETE FROM agent_actions WHERE tenant_id=%s", (other["id"],))  # guard is back on
        assert "AGENT_LOG_APPEND_ONLY" in str(error)
        db.rollback()
        restarted = ledger.append_action(db, _actor(target), action="bill.draft", effect_class="draft", tier="tier1")
        assert (restarted["seq"], restarted["prev_hash"]) == (1, ledger.GENESIS_HASH)
        db.rollback()
