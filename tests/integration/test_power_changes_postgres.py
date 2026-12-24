"""RBAC-05: control over who holds power, against PostgreSQL (docs/specs/RBAC-05.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the schema and every migration. Each test makes
its own synthetic company, so a used authenticator code never reaches the next test. Every rule has a case that passes
and one that is refused with its reason code, the refusal comes before any write, and the races run on real threads.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main
import services.routes.admin.routes as admin_routes
from database import connection as app_connection
from database.schema_compatibility import apply_migrations
from security import step_up
from security.authentication import (
    TOTP_PERIOD,
    encrypt_totp_secret,
    new_totp_secret,
    totp_code,
)
from services.agents import lanes as lane_registry
from services.agents import policy_store
from services.agents.jobs import security_digest
from services.agents.lanes import Lane
from services.agents.principals import ensure_agent_users
from services.notifications import mailer
from services.routes.security import routes as signin_routes
from tests.integration.lane_evidence import proven

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
LANE = "bill.known_supplier"
TEST_LANES = lane_registry.build([Lane(LANE, "document.post_bill", "tier2", facts=("period_open",), limit="amount",
                                       description="RBAC-05 test lane")], {"document.post_bill": "ledger"})
BILL = SimpleNamespace(name="document.post_bill", effect_class="ledger")
INPUTS = {"amount": "250.00", "date": "2026-12-15", "currency": "MYR", "agent_key": "bills"}
SETTINGS, TWO_PEOPLE = "/api/agents/policy/settings", "/api/agents/policy/two-people"
LANE_PATH, STEP_UP = f"/api/agents/policy/lanes/{LANE}", "/api/auth/step-up"
MAIL_DOMAIN = "power.accordai.local"  # not a reserved test domain, so capture records it; never a real inbox


# ------------------------------------------------------------------------------------------------ fixtures

@pytest.fixture(scope="module")
def world(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = "rbac05_power_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                       "AUTH_SECRET": "synthetic-auth-secret-for-rbac05-power-tests", "EMAIL_PROVIDER": "capture",
                       "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
        patch.setenv(key, value)
    patch.delenv(step_up.SETTING, raising=False)
    patch.setattr(lane_registry, "_registry", TEST_LANES)

    @contextmanager
    def connect():
        with psycopg.connect(target, row_factory=dict_row) as db:
            yield db

    try:
        with connect() as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with connect() as db:
            root = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (NULL,'RBAC-05 Super Admin',%s,'super_admin','active',false) RETURNING *""",
                              (f"root@{MAIL_DOMAIN}",)).fetchone()
        client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
        yield {"connect": connect, "client": client, "root": dict(root)}
    finally:
        patch.undo()
        while True:
            try:
                app_connection._idle.get_nowait()[0].close()
            except queue.Empty:
                break
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    """No mail leaves: invitations are recorded here, alert mails by the mailer's capture mode."""
    mails = []
    monkeypatch.setattr(admin_routes, "send_invitation_email", lambda to, **values: mails.append({"to": to, **values}))
    return mails


@pytest.fixture
def enforced(monkeypatch):
    monkeypatch.setenv(step_up.SETTING, "on")


class Person:
    """A signed-in person with one session, and an authenticator when ``seed`` is set."""

    def __init__(self, world, row, seed=None):
        self.world, self.row, self.seed, self.id = world, row, seed, str(row["id"])
        self.headers = self.new_session()

    def new_session(self):
        session = str(uuid.uuid4())
        self.refresh = uuid.uuid4().hex + uuid.uuid4().hex
        with self.world["connect"]() as db:
            db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
                VALUES (%s,%s,%s,now()+interval '2 hours')""", (session, main.digest(self.refresh), self.id))
        return {**HEADERS, "Cookie": f"{main.ACCESS}={main.create_access_token(self.id, session)}"}

    def call(self, method, path, json=None, headers=None):
        return self.world["client"].request(method, path, json=json, headers=headers or self.headers)

    def code(self, steps=0):
        return totp_code(self.seed, time.time() + steps * TOTP_PERIOD)

    def confirm(self, steps=0):
        response = self.call("POST", STEP_UP, {"code": self.code(steps)})
        assert response.status_code == 200, response.text
        return response


def _add_person(world, tenant_id, label, role, status="active", enrolled=True):
    seed = new_totp_secret() if enrolled and role == "local_admin" else None
    with world["connect"]() as db:
        row = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password,totp_enabled,
            totp_secret_enc) VALUES (%s,%s,%s,%s,%s,false,%s,%s) RETURNING *""",
                         (tenant_id, f"Synthetic {label}", f"{label}.{uuid.uuid4().hex[:8]}@{MAIL_DOMAIN}", role,
                          status, bool(seed), encrypt_totp_secret(seed) if seed else None)).fetchone()
    return Person(world, dict(row), seed)


def _company(world, admins=2, seats=10):
    marker = "rbac05-" + uuid.uuid4().hex[:10]
    with world["connect"]() as db:
        tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
            VALUES (%s,%s,%s,%s) RETURNING id""", (f"{marker} Trading", marker, f"{marker}@example.test", seats)
                            ).fetchone()["id"]
        db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
            VALUES (%s,'2026-12','2026-12-01','2026-12-31','open')""", (tenant,))
        ensure_agent_users(db, tenant)
    return SimpleNamespace(id=str(tenant), name=f"{marker} Trading",
                           admins=[_add_person(world, tenant, f"admin{i}", "local_admin") for i in range(admins)],
                           accountant=_add_person(world, tenant, "accountant", "accountant"))


@pytest.fixture
def company(world):
    return _company(world)


@pytest.fixture
def root(world):
    return Person(world, world["root"])


def _refused(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code, detail
    assert detail["message"] and detail["requestId"] == response.headers["X-Request-ID"]
    return detail


def _audit(world, tenant_id, action=None):
    with world["connect"]() as db:
        rows = db.execute("""SELECT * FROM audit_logs WHERE tenant_id=%s AND (%s::text IS NULL OR action=%s)
            ORDER BY created_at, id""", (tenant_id, action, action)).fetchall()
    return rows


def _details(row):
    return json.loads(row["details"])


def _user(world, user_id):
    with world["connect"]() as db:
        return db.execute("SELECT * FROM users WHERE id=%s", (user_id,)).fetchone()


def _people(world, tenant_id, role="local_admin", status=None):
    with world["connect"]() as db:
        return db.execute("""SELECT count(*) AS n FROM users WHERE tenant_id=%s AND role=%s
            AND (%s::text IS NULL OR status=%s)""", (tenant_id, role, status, status)).fetchone()["n"]


def _versions(world, tenant_id):
    with world["connect"]() as db:
        return db.execute("SELECT count(*) AS n FROM autonomy_policies WHERE tenant_id=%s", (tenant_id,)).fetchone()["n"]


def _age(world, tenant_id, action, interval):
    """Make the company's rows of one action older. The log is append-only, so this goes past its trigger."""
    with world["connect"]() as db:
        db.execute("SET LOCAL session_replication_role = replica")
        db.execute("UPDATE audit_logs SET created_at = created_at - %s::interval WHERE tenant_id=%s AND action=%s",
                   (interval, tenant_id, action))


def _new_email(label="new"):
    return f"{label}.{uuid.uuid4().hex[:8]}@{MAIL_DOMAIN}"


def _ask(person, email, role="local_admin", reason="We need a second approver"):
    return person.call("POST", "/api/users/add-requests", {"email": email, "role": role, "reason": reason})


def _add(root, company, email, role="local_admin"):
    return root.call("POST", f"/api/tenants/{company.id}/users", {"name": "New Person", "email": email, "role": role})


def _disable(person, target, reason="Left the company"):
    return person.call("POST", f"/api/users/{target.id}/disable", {"reason": reason})


def _ask_disable(person, target, reason="Left the company"):
    return person.call("POST", f"/api/users/{target.id}/disable-requests", {"reason": reason})


def _platform_disable(root, company, target, reason="Asked for by the company"):
    return root.call("POST", f"/api/tenants/{company.id}/users/{target.id}/disable", {"reason": reason})


def _go_live(person):
    view = person.call("GET", "/api/agents/policy").json()
    figures = next(lane for lane in view["lanes"] if lane["name"] == LANE)["figures"]
    with proven():
        return person.call("PUT", LANE_PATH, {"mode": "live", "confirm": figures})


def _evaluate(world, company):
    with world["connect"]() as db:
        return policy_store.evaluate(db, company.id, BILL, INPUTS)


def _together(*calls):
    """Run the calls at the same moment, each on its own thread, and return their answers in order."""
    barrier, answers = threading.Barrier(len(calls)), [None] * len(calls)

    def run(index, call):
        barrier.wait(10)
        answers[index] = call()

    threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert None not in answers
    return answers


# ------------------------------------------------------------------------------------------------ asking for a person

@pytest.mark.parametrize("role", ["local_admin", "accountant"])
def test_the_super_admin_adds_a_person_the_company_asked_for_once(world, company, root, sent, role):
    email = _new_email()
    asked = _ask(company.admins[0], email.upper(), role)  # an address is compared without its case
    assert asked.status_code == 201, asked.text
    assert (asked.json()["email"], asked.json()["role"]) == (email, role.upper())
    added = _add(root, company, email, role)
    assert added.status_code == 201, added.text
    assert (added.json()["role"], added.json()["status"], added.json()["tenantId"]) == (
        role.upper(), "INVITED", company.id)
    assert [mail["to"] for mail in sent] == [email]
    request_row, = _audit(world, company.id, "user.add_requested")
    used, = _audit(world, company.id, "user.request_used")
    assert str(request_row["id"]) == asked.json()["id"] == used["resource"]
    assert str(request_row["user_id"]) == company.admins[0].id and used["role"] == "super_admin"
    assert _details(request_row)["reason"] == "We need a second approver"
    # Used once: with the invited account gone, the same request does not add it a second time.
    with world["connect"]() as db:
        db.execute("DELETE FROM users WHERE email=%s", (email,))
    _refused(_add(root, company, email, role), 409, "COMPANY_REQUEST_REQUIRED")


@pytest.mark.parametrize("role", ["local_admin", "accountant"])
def test_the_super_admin_adds_nobody_without_a_request(world, company, root, sent, role):
    before = len(_audit(world, company.id))
    _refused(_add(root, company, _new_email(), role), 409, "COMPANY_REQUEST_REQUIRED")
    assert (_people(world, company.id, role, "invited"), len(_audit(world, company.id)), sent) == (0, before, [])


def test_a_request_covers_only_its_own_address_role_and_company(world, company, root):
    email, other = _new_email(), _company(world)
    assert _ask(company.admins[0], email, "accountant").status_code == 201
    _refused(_add(root, company, email, "local_admin"), 409, "COMPANY_REQUEST_REQUIRED")
    _refused(_add(root, company, _new_email(), "accountant"), 409, "COMPANY_REQUEST_REQUIRED")
    _refused(_add(root, other, email, "accountant"), 409, "COMPANY_REQUEST_REQUIRED")
    assert _add(root, company, email, "accountant").status_code == 201


def test_a_request_is_good_for_24_hours(world, company, root):
    early, late = _new_email("early"), _new_email("late")
    assert _ask(company.admins[0], early).status_code == 201
    _age(world, company.id, "user.add_requested", "23 hours 59 minutes")
    assert _add(root, company, early).status_code == 201
    assert _ask(company.admins[0], late).status_code == 201
    _age(world, company.id, "user.add_requested", "24 hours")
    _refused(_add(root, company, late), 409, "COMPANY_REQUEST_REQUIRED")


def test_a_request_dies_with_its_requesters_power(world, company, root):
    email = _new_email()
    assert _ask(company.admins[1], email).status_code == 201
    assert _disable(company.admins[0], company.admins[1]).status_code == 200
    _refused(_add(root, company, email), 409, "COMPANY_REQUEST_REQUIRED")
    assert _ask(company.admins[0], email).status_code == 201
    assert _add(root, company, email).status_code == 201


def test_only_a_local_admin_asks_and_gives_a_reason(world, company, root):
    before = len(_audit(world, company.id))
    assert _ask(company.accountant, _new_email()).status_code == 403
    assert _ask(root, _new_email()).status_code == 403
    _refused(_ask(company.admins[0], _new_email(), reason="   "), 422, "REASON_REQUIRED")
    assert _ask(company.admins[0], _new_email(), role="super_admin").status_code == 422
    assert len(_audit(world, company.id)) == before


def test_a_failed_add_keeps_the_request(world, root):
    company, email = _company(world, admins=1, seats=2), _new_email()  # both seats are taken
    assert _ask(company.admins[0], email).status_code == 201
    assert _add(root, company, email).status_code == 409
    with world["connect"]() as db:
        db.execute("UPDATE tenants SET seat_limit=3 WHERE id=%s", (company.id,))
    assert _add(root, company, email).status_code == 201


def test_one_request_used_by_two_calls_at_once_adds_one_person(world, company, root):
    email = _new_email()
    assert _ask(company.admins[0], email).status_code == 201
    answers = _together(*[lambda: _add(root, company, email)] * 2)
    assert sorted(answer.status_code for answer in answers) == [201, 409]
    assert len(_audit(world, company.id, "user.request_used")) == 1


# ------------------------------------------------------------------------------------------------ the first admin

def test_a_companys_first_admin_needs_no_request_and_the_second_does(world, root):
    company = _company(world, admins=0)
    _refused(_add(root, company, _new_email(), "accountant"), 409, "COMPANY_REQUEST_REQUIRED")
    first = _add(root, company, _new_email("first"))
    assert first.status_code == 201, first.text
    _refused(_add(root, company, _new_email("second")), 409, "COMPANY_REQUEST_REQUIRED")
    with world["connect"]() as db:  # the invitation ran out before anyone used it: still no first admin
        db.execute("UPDATE users SET invitation_expires_at=now()-interval '1 minute' WHERE id=%s", (first.json()["id"],))
    assert _add(root, company, _new_email("third")).status_code == 201
    # The one that ran out is closed, so sending it again does not add a second admin nobody asked for.
    assert root.call("POST", f"/api/users/{first.json()['id']}/resend-invitation").status_code == 409
    assert _people(world, company.id, status="invited") == 1


def test_a_company_that_once_had_an_admin_is_not_new(world, root):
    company = _company(world, admins=1)
    with world["connect"]() as db:
        db.execute("UPDATE users SET status='disabled', password_hash='x' WHERE id=%s", (company.admins[0].id,))
    _refused(_add(root, company, _new_email()), 409, "COMPANY_REQUEST_REQUIRED")


def test_two_first_admins_at_once_leave_one(world, root):
    company = _company(world, admins=0)
    answers = _together(*[lambda: _add(root, company, _new_email())] * 2)
    assert sorted(answer.status_code for answer in answers) == [201, 409]
    assert _people(world, company.id) == 1


# ------------------------------------------------------------------------------------------------ disabling an admin

def test_a_local_admin_disables_another_at_once(world, company):
    first, second = company.admins
    answer = _disable(first, second, "Left on Friday")
    assert answer.status_code == 200, answer.text
    assert (answer.json()["id"], answer.json()["status"]) == (second.id, "DISABLED")
    assert second.call("GET", "/api/auth/me").status_code == 401  # signed out everywhere
    with world["connect"]() as db:
        assert db.execute("SELECT count(*) AS n FROM web_sessions WHERE user_id=%s", (second.id,)).fetchone()["n"] == 0
    row, = _audit(world, company.id, "user.admin_disabled")
    assert (str(row["user_id"]), row["resource"], _details(row)["reason"]) == (first.id, second.id, "Left on Friday")
    _refused(_disable(first, second), 409, "ADMIN_ALREADY_DISABLED")
    assert len(_audit(world, company.id, "user.admin_disabled")) == 1


def test_a_disable_is_refused_for_the_wrong_person_or_without_a_reason(world, company):
    first, second = company.admins
    other = _company(world)
    before = len(_audit(world, company.id))
    _refused(_disable(first, second, "  "), 422, "REASON_REQUIRED")
    _refused(_disable(first, first), 409, "ADMIN_SELF_DISABLE")
    _refused(_disable(first, other.admins[0]), 404, "ADMIN_NOT_FOUND")  # another company's admin
    _refused(_disable(first, company.accountant), 404, "ADMIN_NOT_FOUND")  # accountants keep their own route
    assert _disable(company.accountant, second).status_code == 403
    assert {_user(world, person.id)["status"] for person in (first, second, other.admins[0], company.accountant)} == {
        "active"}
    assert len(_audit(world, company.id)) == before and _audit(world, other.id) == []


def test_an_invited_admin_can_be_stopped_before_they_start(world, company, root):
    email = _new_email()
    assert _ask(company.admins[0], email).status_code == 201
    invited = SimpleNamespace(id=_add(root, company, email).json()["id"])
    assert _disable(company.admins[0], invited, "Wrong address").status_code == 200
    with world["connect"]() as db:
        assert db.execute("SELECT count(*) AS n FROM auth_tokens WHERE user_id=%s AND used_at IS NULL",
                          (invited.id,)).fetchone()["n"] == 0


def test_the_super_admin_disables_an_admin_on_the_companys_request_only(world, company, root):
    first, second = company.admins
    _refused(_platform_disable(root, company, second), 409, "COMPANY_REQUEST_REQUIRED")
    asked = _ask_disable(first, second, "They cannot be reached")
    assert asked.status_code == 201, asked.text
    _refused(_platform_disable(root, company, first), 409, "COMPANY_REQUEST_REQUIRED")  # it names the other admin
    _refused(_platform_disable(root, company, second, " "), 422, "REASON_REQUIRED")
    assert _platform_disable(first, company, second).status_code == 403  # the platform's route
    done = _platform_disable(root, company, second, "Company request by phone")
    assert done.status_code == 200, done.text
    row, = _audit(world, company.id, "user.admin_disabled")
    assert (row["role"], _details(row)["reason"], _details(row)["companyRequest"]) == (
        "super_admin", "Company request by phone", asked.json()["id"])
    used, = _audit(world, company.id, "user.request_used")
    assert used["resource"] == asked.json()["id"]


def test_a_disable_request_expires_and_names_a_person_of_that_company(world, company, root):
    other = _company(world)
    _refused(_ask_disable(company.admins[0], other.admins[0]), 404, "ADMIN_NOT_FOUND")
    _refused(_ask_disable(company.admins[0], company.admins[1], ""), 422, "REASON_REQUIRED")
    assert _ask_disable(company.accountant, company.admins[1]).status_code == 403
    assert _ask_disable(company.admins[0], company.admins[1]).status_code == 201
    _refused(_platform_disable(root, other, company.admins[1]), 404, "ADMIN_NOT_FOUND")
    _age(world, company.id, "user.disable_requested", "24 hours")
    _refused(_platform_disable(root, company, company.admins[1]), 409, "COMPANY_REQUEST_REQUIRED")
    assert _user(world, company.admins[1].id)["status"] == "active"


def test_nobody_disables_the_last_active_admin(world, root):
    company = _company(world, admins=1)
    last = company.admins[0]
    _add_person(world, company.id, "invited", "local_admin", status="invited")  # an invitation is not an active admin
    _refused(_disable(last, last), 409, "ADMIN_SELF_DISABLE")
    assert _ask_disable(last, last, "I am leaving").status_code == 201  # an admin may ask for their own account
    _refused(_platform_disable(root, company, last), 409, "LAST_ACTIVE_ADMIN")
    assert _user(world, last.id)["status"] == "active" and _audit(world, company.id, "user.request_used") == []
    _add_person(world, company.id, "next", "local_admin")
    assert _platform_disable(root, company, last).status_code == 200


@pytest.mark.parametrize("admins", [2, 3])
def test_two_admins_who_disable_each_other_at_once_leave_one_of_them(world, admins):
    company = _company(world, admins=admins)
    first, second = company.admins[:2]
    answers = _together(lambda: _disable(first, second), lambda: _disable(second, first))
    assert sum(answer.status_code == 200 for answer in answers) == 1, [answer.text for answer in answers]
    assert _people(world, company.id, status="active") == admins - 1
    assert len(_audit(world, company.id, "user.admin_disabled")) == 1


def test_an_admin_disabled_while_their_own_call_waits_changes_nothing(world):
    """The second call passed the sign-in check, then waited for the company's lock while its caller was disabled."""
    company = _company(world, admins=3)
    _first, second, third = company.admins
    with world["connect"]() as db:
        policy_store._stop_lock(db, company.id, shared=False)
        answers = []
        waiting = threading.Thread(target=lambda: answers.append(_disable(second, third)))
        waiting.start()
        deadline = time.monotonic() + 20
        while not db.execute("""SELECT 1 FROM pg_locks WHERE locktype='advisory' AND NOT granted
                AND database=(SELECT oid FROM pg_database WHERE datname=current_database())""").fetchone():
            assert time.monotonic() < deadline, "the call never reached the lock"
            time.sleep(0.02)
        db.execute("UPDATE users SET status='disabled' WHERE id=%s", (second.id,))
    waiting.join(30)
    _refused(answers[0], 403, "ADMIN_NOT_ACTIVE")
    assert _user(world, third.id)["status"] == "active"


# ------------------------------------------------------------------------------------------------ the owner of a lane

def test_a_lane_reads_shadow_on_the_first_decision_after_its_owner_is_disabled(world, company, root):
    owner, other = company.admins
    assert _go_live(owner).status_code == 200
    assert _evaluate(world, company).tier == "tier2"
    assert company.accountant.call("POST", "/api/agents/policy/lanes/" + LANE + "/pause",
                                   {"reason": "Odd amounts"}).status_code == 200
    assert _disable(other, owner).status_code == 200
    decision = _evaluate(world, company)
    assert decision.tier == "tier3" and "failed:lane_on:paused" in decision.reasons  # a stop stays a stop
    assert other.call("POST", f"/api/agents/policy/lanes/{LANE}/resume", {"reason": "Explained"}).status_code == 200
    decision = _evaluate(world, company)
    assert decision.tier == "tier3"
    assert {"failed:lane_on:owner_left", f"shadow:{LANE}"} <= set(decision.reasons)

    event, = _audit(world, company.id, "agent_policy.owner_left")
    assert (_details(event)["lanes"], _details(event)["owner"]) == ([LANE], owner.id)
    first = security_digest.process(company.id)
    assert first["alerts"] == 2 and first["failed"] == 0  # the pause, and the owner who left
    with world["connect"]() as db:
        raised = db.execute("SELECT details FROM audit_logs WHERE action='security_alert.raised' AND resource=%s",
                            (f"audit_logs:{event['id']}",)).fetchall()
        mailed = db.execute("""SELECT details FROM audit_logs WHERE action='security_alert.mailed' AND tenant_id=%s
            AND resource='mail:alert'""", (company.id,)).fetchall()
    assert [json.loads(row["details"])["rule"] for row in raised] == ["lane_owner_left"]
    assert sorted(json.loads(row["details"])["to"] for row in mailed) == sorted(
        mailer.mask_recipient(email) for email in (other.row["email"], root.row["email"]))  # not the one who left
    _refused(_disable(other, owner), 409, "ADMIN_ALREADY_DISABLED")
    assert security_digest.process(company.id)["alerts"] == 0

    assert _go_live(other).status_code == 200  # another admin confirms, and the lane is theirs
    decision = _evaluate(world, company)
    assert (decision.tier, str(decision.lane_owner_id)) == ("tier2", other.id)


def test_disabling_an_admin_who_owns_no_live_lane_raises_no_owner_event(world, company):
    owner, other = company.admins
    assert _go_live(owner).status_code == 200
    assert _disable(owner, other).status_code == 200
    assert _audit(world, company.id, "agent_policy.owner_left") == []
    assert _evaluate(world, company).tier == "tier2"


def test_an_unreadable_policy_does_not_keep_an_admin_in_power(world, company):
    with world["connect"]() as db:
        db.execute("""INSERT INTO autonomy_policies(tenant_id,version,lanes,settings,created_by)
            VALUES (%s,1,'{"bill.known_supplier": 7}'::jsonb,'{}'::jsonb,%s)""", (company.id, company.admins[0].id))
    assert _disable(*company.admins).status_code == 200
    assert _user(world, company.admins[1].id)["status"] == "disabled"


# ------------------------------------------------------------------------------------------------ the fresh code

def _powers(world, person):
    """The changes that ask for a code, each a call that would succeed with one."""
    return {
        "lane_live": lambda: _go_live(person),
        "limit": lambda: person.call("PUT", SETTINGS, {"settings": {"amountLimit": "1000.01"}}),
        "small_items": lambda: person.call("PUT", SETTINGS, {"settings": {"smallItemsLimit": "100.01"}}),
        "two_people": lambda: person.call("PUT", TWO_PEOPLE, {"amount": "200.01"}),
        "two_people_cleared": lambda: person.call("PUT", TWO_PEOPLE, {"amount": None, "note": "One approver again"}),
        "new_admin": lambda: _ask(person, _new_email()),
    }


POWERS = ("lane_live", "limit", "small_items", "two_people", "two_people_cleared", "new_admin")


def _two_people_200(person):
    """A two-person amount to raise or clear, which needs no code to set: it only adds a check."""
    assert person.call("PUT", TWO_PEOPLE, {"amount": "200.00"}).status_code == 200


def _state(world, company):
    return _versions(world, company.id), len(_audit(world, company.id)), str(
        _scalar(world, "SELECT approval_limit_amount FROM validation_rules WHERE tenant_id=%s", company.id))


def _scalar(world, query, *params):
    with world["connect"]() as db:
        row = db.execute(query, params).fetchone()
    return next(iter(row.values())) if row else None


@pytest.mark.parametrize("power", POWERS)
def test_the_rule_is_off_by_default(world, company, power):
    person = company.admins[0]
    _two_people_200(person)
    assert _powers(world, person)[power]().status_code in (200, 201)


@pytest.mark.parametrize("power", POWERS)
def test_a_power_change_needs_a_code_from_the_last_five_minutes(world, company, enforced, power):
    person = company.admins[0]
    _two_people_200(person)
    before = _state(world, company)
    change = _powers(world, person)[power]
    _refused(change(), 403, "STEP_UP_REQUIRED")
    assert _state(world, company) == before  # refused before any write
    assert datetime.fromisoformat(person.confirm().json()["verifiedUntil"]).tzinfo is not None
    assert change().status_code in (200, 201)


@pytest.mark.parametrize("power", POWERS)
def test_a_proof_five_minutes_old_is_too_old(world, company, enforced, monkeypatch, power):
    person = company.admins[0]
    _two_people_200(person)
    verified = datetime(2026, 12, 23, 15, 57, 0, tzinfo=main.timezone.utc)  # 23:57 in Kuching
    monkeypatch.setattr(step_up, "_now", lambda db: verified)
    assert datetime.fromisoformat(person.confirm().json()["verifiedUntil"]) == verified + timedelta(minutes=5)
    change = _powers(world, person)[power]
    monkeypatch.setattr(step_up, "_now", lambda db: verified + timedelta(minutes=5))  # 00:02 the next day
    _refused(change(), 403, "STEP_UP_REQUIRED")
    monkeypatch.setattr(step_up, "_now", lambda db: verified + timedelta(minutes=4, seconds=59))
    assert change().status_code in (200, 201)


def test_changes_that_give_no_power_ask_for_no_code(world, company, enforced):
    person = company.admins[0]
    for settings in ({"amountLimit": "999.99"}, {"smallItemsLimit": "99.99"}, {"sampleOneIn": 5}):
        answer = person.call("PUT", SETTINGS, {"settings": settings})
        assert answer.status_code == 200, answer.text
    _two_people_200(person)
    assert person.call("PUT", TWO_PEOPLE, {"amount": "150.00"}).status_code == 200
    assert person.call("PUT", LANE_PATH, {"mode": "shadow"}).status_code == 200
    assert person.call("PUT", LANE_PATH, {"mode": "off"}).status_code == 200
    assert person.call("POST", "/api/agents/policy/stop", {"reason": "x"}).status_code == 200
    assert person.call("POST", "/api/agents/policy/stop/lift", {"reason": "x"}).status_code == 200
    assert _ask(person, _new_email(), "accountant").status_code == 201
    assert _disable(person, company.admins[1]).status_code == 200


def test_a_wrong_figure_is_refused_as_before_and_not_as_a_missing_code(world, company, enforced):
    person = company.admins[0]
    _refused(person.call("PUT", SETTINGS, {"settings": {"amountLimit": "1000.001"}}), 422, "AGENT_POLICY_INVALID")
    _refused(person.call("PUT", SETTINGS, {"settings": {}}), 422, "AGENT_POLICY_INVALID")
    _refused(person.call("PUT", SETTINGS, {"settings": {"amountLimit": "1000.00"}}), 409, "AGENT_POLICY_NO_CHANGE")
    _refused(person.call("PUT", LANE_PATH, {"mode": "live"}), 409, "AGENT_POLICY_CONFIRM_MISMATCH")


def test_a_raise_is_measured_against_the_figure_saved_a_moment_before(world, company, enforced):
    """One admin lowers the limit while another, whose screen still shows the old one, saves a figure between them."""
    lowers, raises = company.admins
    with world["connect"]() as db:
        policy_store._lock(db, company.id)
        answers = []
        waiting = threading.Thread(target=lambda: answers.append(
            raises.call("PUT", SETTINGS, {"settings": {"amountLimit": "900.00"}})))  # lower than the 1,000.00 it saw
        waiting.start()
        deadline = time.monotonic() + 20
        while not db.execute("""SELECT 1 FROM pg_locks WHERE locktype='advisory' AND NOT granted
                AND database=(SELECT oid FROM pg_database WHERE datname=current_database())""").fetchone():
            assert time.monotonic() < deadline, "the save never reached the lock"
            time.sleep(0.02)
        policy_store.save_settings(db, lowers.row, company.id, {"amountLimit": "500.00"})
    waiting.join(30)
    _refused(answers[0], 403, "STEP_UP_REQUIRED")
    assert _versions(world, company.id) == 1


def test_two_raises_at_once_each_need_their_own_persons_code(world, company, enforced):
    first, second = company.admins
    first.confirm()
    answers = _together(lambda: first.call("PUT", SETTINGS, {"settings": {"amountLimit": "1100.00"}}),
                        lambda: second.call("PUT", SETTINGS, {"settings": {"amountLimit": "1200.00"}}))
    assert answers[0].status_code == 200, answers[0].text
    _refused(answers[1], 403, "STEP_UP_REQUIRED")


def test_the_proof_belongs_to_the_session_and_survives_its_refresh(world, company, enforced):
    person = company.admins[0]
    person.confirm()
    elsewhere = person.new_session()
    _refused(person.call("POST", "/api/users/add-requests",
                         {"email": _new_email(), "role": "local_admin", "reason": "x"}, elsewhere),
             403, "STEP_UP_REQUIRED")  # the same person in another browser
    browser = TestClient(main.app, base_url="http://testserver.local", headers=HEADERS)
    # The newest session, which has no proof of its own. The cookie is set as the server sets it, so a refresh replaces it.
    browser.cookies.set(main.REFRESH, person.refresh, domain="testserver.local", path="/api/auth")
    assert browser.post("/api/auth/refresh").status_code == 200
    body = {"email": _new_email(), "role": "local_admin", "reason": "x"}
    _refused(browser.post("/api/users/add-requests", json=body), 403, "STEP_UP_REQUIRED")
    assert browser.post(STEP_UP, json={"code": person.code(1)}).status_code == 200
    assert browser.post("/api/auth/refresh").status_code == 200  # a new access token for the same session
    assert browser.post("/api/users/add-requests", json=body).status_code == 201


def test_one_persons_proof_is_nobody_elses(world, company, enforced):
    company.admins[0].confirm()
    _refused(_ask(company.admins[1], _new_email()), 403, "STEP_UP_REQUIRED")


def test_wrong_and_used_codes_are_refused_and_never_written_down(world, company, enforced, caplog):
    person = company.admins[0]
    good = person.code()
    wrong = f"{(int(good) + 1) % 1_000_000:06d}"
    while wrong in {person.code(-1), good, person.code(1)}:
        wrong = f"{(int(wrong) + 1) % 1_000_000:06d}"
    caplog.set_level("INFO")
    _refused(person.call("POST", STEP_UP, {"code": wrong}), 403, "STEP_UP_CODE_INVALID")
    for bad in ({}, {"code": 123456}, {"code": "12345"}, {"code": "ABCD1234-EF567890"}):
        _refused(person.call("POST", STEP_UP, bad), 403, "STEP_UP_CODE_INVALID")
    assert person.call("POST", STEP_UP, {"code": good}).status_code == 200
    _refused(person.call("POST", STEP_UP, {"code": good}), 403, "STEP_UP_CODE_INVALID")  # a code works once
    assert _ask(person, _new_email()).status_code == 201  # the refused second try did not take the proof away
    with world["connect"]() as db:
        written = " ".join(row["details"] + row["resource"] for row in db.execute(
            "SELECT details, resource FROM audit_logs WHERE tenant_id=%s AND action IN "
            "('STEP_UP_CONFIRMED','MFA_CODE_REJECTED')", (company.id,)).fetchall())
        stored = " ".join(row["key"] for row in db.execute("SELECT key FROM auth_rate_limits").fetchall())
    assert "via=step_up" in written and "reason=code_already_used" in written
    for code in (good, wrong):
        assert code not in written and code not in stored and code not in caplog.text


def test_a_code_used_to_sign_in_is_not_a_fresh_one(world, company, enforced):
    person = company.admins[0]
    with world["connect"]() as db:  # what sign-in does with the code
        assert signin_routes._check_stored_totp(db, person.row, person.code()) == (True, None)
    _refused(person.call("POST", STEP_UP, {"code": person.code()}), 403, "STEP_UP_CODE_INVALID")


def test_an_account_without_an_authenticator_is_told_so(world, company, enforced):
    person = _add_person(world, company.id, "bare", "local_admin", enrolled=False)
    _refused(_ask(person, _new_email()), 403, "STEP_UP_REQUIRED")
    _refused(person.call("POST", STEP_UP, {"code": "123456"}), 403, "STEP_UP_NOT_ENROLLED")
    assert company.accountant.call("POST", STEP_UP, {"code": "123456"}).status_code == 403
    assert world["client"].post(STEP_UP, json={"code": "123456"}, headers=HEADERS).status_code == 401


def test_an_unreadable_seed_is_a_server_fault_and_not_a_wrong_code(world, company, enforced):
    person = company.admins[0]
    with world["connect"]() as db:
        db.execute("UPDATE users SET totp_secret_enc='not-a-seed' WHERE id=%s", (person.id,))
    _refused(person.call("POST", STEP_UP, {"code": person.code()}), 503, "AUTH_SEED_KEY_UNAVAILABLE")
    _refused(_ask(person, _new_email()), 403, "STEP_UP_REQUIRED")


def test_guessing_stops_at_the_sign_in_limit(world, company, enforced):
    person = company.admins[0]
    assert step_up.CODE_FAILURES == signin_routes.MFA_ACCOUNT_FAILURES  # one allowance for guesses, wherever made
    for _ in range(step_up.CODE_FAILURES[0]):
        _refused(person.call("POST", STEP_UP, {"code": "00000x"}), 403, "STEP_UP_CODE_INVALID")
    limited = person.call("POST", STEP_UP, {"code": person.code()})
    _refused(limited, 429, "AUTH_TOO_MANY_ATTEMPTS")
    assert int(limited.headers["Retry-After"]) > 0
    with world["connect"]() as db:
        assert signin_routes._over(db, "mfa-account:" + person.id, signin_routes.MFA_ACCOUNT_FAILURES)
    _refused(_ask(person, _new_email()), 403, "STEP_UP_REQUIRED")


@pytest.mark.parametrize("value, on", [(None, False), ("", False), ("off", False), ("FALSE", False), ("0", False),
                                       ("no", False), ("on", True), ("true", True), ("1", True), ("onn", True)])
def test_the_setting_is_off_by_default_and_a_misspelt_value_is_on(monkeypatch, value, on):
    monkeypatch.delenv(step_up.SETTING, raising=False)
    if value is not None:
        monkeypatch.setenv(step_up.SETTING, value)
    assert step_up.enabled() is on
