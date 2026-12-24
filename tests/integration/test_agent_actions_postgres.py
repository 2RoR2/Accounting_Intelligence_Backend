"""AG-04: the action registry, the runner and the approvals API (docs/specs/AG-04.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema and every migration,
two synthetic companies and a small test table that the test actions write to, so each execution can be counted.
The routes run against a registry built here, installed as the default for the module. Checks:

- an agent proposes; a person lists, approves or rejects; each step is one event in the hash-chained log;
- an approved action runs on the server exactly once: two people approving at once, the same person twice at once,
  and a retry after a crash in the middle of the action;
- a failure rolls back the action's writes and is kept as a ``failed`` event;
- a wrong role, the proposer, an agent, and a Super Admin cannot decide; another company's proposal is not found;
- an agent runs an action only on a stored tier 1 or tier 2 decision with a policy and a lane, and only its own;
- a changed plan refuses the run; a ``never`` proposal cannot be approved; arguments are strict;
- every refusal carries a reason code and the request ID, and both chains verify at the end.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import os
import queue
import threading
import uuid
from contextlib import contextmanager
from decimal import Decimal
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
from services.agents import lanes as lane_registry
from services.agents import ledger, policy, policy_store, registry, runner
from services.agents.lanes import Lane
from services.agents.principals import ensure_agent_users
from services.agents.registry import Action, Registry
from tests.integration.lane_evidence import proven

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}


# ------------------------------------------------------------------------------------------------ test actions

class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str
    amount: Decimal | None = None


CRASH = {"left": 0}  # how many more runs of test.crash die mid-action


def _write(db, actor, args):
    return db.execute("INSERT INTO ag04_effects(tenant_id,actor_id,note) VALUES (%s,%s,%s) RETURNING id",
                      (actor["tenant_id"], actor["id"], args.note)).fetchone()["id"]


def run_note(db, actor, args):
    return {"effectId": _write(db, actor, args), "amount": args.amount}


def run_boom(db, actor, args):
    _write(db, actor, args)
    raise RuntimeError("synthetic failure after a write")


def run_crash(db, actor, args):
    _write(db, actor, args)
    if CRASH["left"] > 0:
        CRASH["left"] -= 1
        raise SystemExit("synthetic crash: the process dies mid-action")
    return {"effectId": "after-crash"}


def plan_from_setting(db, actor, args):
    value = db.execute("SELECT value FROM ag04_settings WHERE tenant_id=%s", (actor["tenant_id"],)).fetchone()
    shown = {"note": args.note, "setting": value["value"] if value else None}
    return shown, ledger.row_hash("agent_actions", {"proposal": shown})


def _action(name, run, *, effect="draft", roles=("local_admin", "accountant"), plan=None):
    return Action(name=name, effect_class=effect, run=run, args=Note, roles=frozenset(roles),
                  description=f"Synthetic {name} for AG-04 tests", subject_type="note",
                  subject=lambda args: args.note, plan=plan, undo="Delete the test row")


TEST_REGISTRY = Registry()
for _a in (_action("test.note", run_note), _action("test.admin_only", run_note, effect="status", roles=("local_admin",)),
           _action("test.boom", run_boom), _action("test.crash", run_crash),
           _action("test.planned", run_note, plan=plan_from_setting), _action("test.config", run_note, effect="config")):
    TEST_REGISTRY.add_action(_a)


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
    marker = f"ag04-{label}-{uuid.uuid4().hex[:6]}"
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
        VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
    people = {key: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant["id"], f"{marker} {key}", f"{key}.{marker}@example.test", role)).fetchone())
        for key, role in (("admin", "local_admin"), ("admin2", "local_admin"), ("accountant", "accountant"))}
    db.execute("INSERT INTO ag04_settings(tenant_id,value) VALUES (%s,'first')", (tenant["id"],))
    return {"id": tenant["id"], "people": people, "agents": ensure_agent_users(db, tenant["id"])}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _new_database("ag04_actions_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                           "AUTH_SECRET": "synthetic-auth-secret-for-ag04-action-tests",
                           "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
            patch.setenv(key, value)
        patch.setattr(registry, "_default", TEST_REGISTRY)
        # The app's own lanes are for actions this registry does not have, so they cannot be read against it. Without
        # this line the policy could be loaded or not, by whether an earlier test file had read the lanes already.
        patch.setattr(lane_registry, "_registry", lane_registry.build([], {}))

        @contextmanager
        def connect(autocommit=False):
            with psycopg.connect(target, row_factory=dict_row, autocommit=autocommit) as db:
                yield db

        try:
            with connect() as db:
                apply_migrations(db, SCHEMA, MIGRATIONS)
            with connect() as db:
                db.execute("""CREATE TABLE ag04_effects (id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                    tenant_id uuid NOT NULL, actor_id uuid NOT NULL, note text NOT NULL)""")
                db.execute("CREATE TABLE ag04_settings (tenant_id uuid PRIMARY KEY, value text NOT NULL)")
                a, b = _company(db, "alpha"), _company(db, "bravo")
                super_admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                    VALUES (NULL,'AG-04 Super Admin','super.ag04@example.test','super_admin','active',false)
                    RETURNING *""").fetchone()
                support = db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at)
                    VALUES (%s,%s,'AG-04 action test',now()+interval '1 hour') RETURNING id""",
                    (super_admin["id"], a["id"])).fetchone()["id"]
                platform = db.execute("SELECT * FROM autonomy_policies WHERE tenant_id IS NULL").fetchone()
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            yield {"connect": connect, "a": a, "b": b, "super_admin": super_admin, "support": support,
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


def _call(world, method, path, user_id, *, json=None, params=None, support=None):
    return world["client"].request(method, path, json=json, params=params,
                                   headers=_headers(world, user_id, support))


def _code(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code, detail
    assert detail["requestId"] and response.headers["X-Request-ID"] == detail["requestId"]


def _propose(world, company="a", name="test.note", note=None, actor=None):
    actor = actor or world[company]["agents"]["bills"]
    with world["connect"]() as db:
        return runner.propose(db, actor, name, {"note": note or f"n-{uuid.uuid4().hex[:8]}", "amount": "12.50"})


def _events(world, action_id):
    with world["connect"]() as db:
        return [r["event_type"] for r in db.execute(
            "SELECT event_type FROM agent_action_events WHERE action_id=%s ORDER BY seq", (action_id,))]


def _effects(world, note):
    with world["connect"]() as db:
        return db.execute("SELECT count(*) AS n FROM ag04_effects WHERE note=%s", (note,)).fetchone()["n"]


def _url(row, verb=""):
    return f"/api/agents/actions/{row['id']}" + (f"/{verb}" if verb else "")


# ------------------------------------------------------------------------------------------------ propose and list

def test_an_agent_proposal_is_tier_3_and_listed_for_the_company(world):
    row = _propose(world)
    assert (row["tier"], row["lane"], row["reasons"], row["actor_role"]) == ("tier3", None, ["no_lane"], "agent")
    assert row["arguments"]["amount"] == "12.50" and row["subject_type"] == "note"
    admin, accountant = world["a"]["people"]["admin"], world["a"]["people"]["accountant"]
    listed = _call(world, "GET", "/api/agents/actions", admin["id"], params={"status": "pending"})
    assert listed.status_code == 200, listed.text
    item = next(i for i in listed.json()["items"] if i["id"] == str(row["id"]))
    assert item["status"] == "pending" and item["canDecide"] and item["proposedBy"]["agentKey"] == "bills"
    assert item["description"] == "Synthetic test.note for AG-04 tests"
    detail = _call(world, "GET", _url(row), accountant["id"])
    assert detail.status_code == 200 and detail.json()["events"] == []
    other = _call(world, "GET", "/api/agents/actions", world["b"]["people"]["admin"]["id"])
    assert str(row["id"]) not in {i["id"] for i in other.json()["items"]}


def test_approval_runs_the_action_once_and_logs_each_step(world):
    row = _propose(world)
    admin = world["a"]["people"]["admin"]
    done = _call(world, "POST", _url(row, "approve"), admin["id"], json={"reason": "looks right"})
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["status"] == "executed" and not body["alreadyExecuted"] and body["result"]["amount"] == "12.50"
    assert [e["type"] for e in body["action"]["events"]] == ["approved", "executed"]
    assert body["action"]["status"] == "executed" and not body["action"]["canDecide"]
    again = _call(world, "POST", _url(row, "approve"), admin["id"])
    assert again.status_code == 200 and again.json()["alreadyExecuted"]
    assert again.json()["result"] == body["result"]
    assert _effects(world, row["arguments"]["note"]) == 1
    assert _events(world, row["id"]) == ["approved", "executed"]
    _code(_call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin2"]["id"]),
          409, "AGENT_ACTION_ALREADY_DECIDED")


def test_reject_needs_a_reason_and_is_final(world):
    row = _propose(world)
    accountant = world["a"]["people"]["accountant"]
    assert _call(world, "POST", _url(row, "reject"), accountant["id"], json={}).status_code == 422
    rejected = _call(world, "POST", _url(row, "reject"), accountant["id"], json={"reason": "wrong supplier"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    _code(_call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin"]["id"]),
          409, "AGENT_ACTION_ALREADY_DECIDED")
    assert _events(world, row["id"]) == ["rejected"] and _effects(world, row["arguments"]["note"]) == 0


# ------------------------------------------------------------------------------------------------ who may decide

def test_a_wrong_role_cannot_approve(world):
    row = _propose(world, name="test.admin_only")
    _code(_call(world, "POST", _url(row, "approve"), world["a"]["people"]["accountant"]["id"]),
          403, "AGENT_ACTION_ROLE")
    assert _events(world, row["id"]) == []
    listed = _call(world, "GET", _url(row), world["a"]["people"]["accountant"]["id"]).json()
    assert listed["canDecide"] is False
    ok = _call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin"]["id"])
    assert ok.status_code == 200 and ok.json()["status"] == "executed"


def test_the_proposer_cannot_decide_their_own_proposal(world):
    accountant = world["a"]["people"]["accountant"]
    row = _propose(world, actor=accountant)
    assert row["actor_role"] == "accountant"
    _code(_call(world, "POST", _url(row, "approve"), accountant["id"]), 403, "AGENT_ACTION_OWN_PROPOSAL")
    _code(_call(world, "POST", _url(row, "reject"), accountant["id"], json={"reason": "mine"}),
          403, "AGENT_ACTION_OWN_PROPOSAL")
    assert _events(world, row["id"]) == []
    assert _call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin"]["id"]).status_code == 200


def test_an_agent_and_a_super_admin_never_decide(world):
    row = _propose(world)
    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.decide(db, world["a"]["agents"]["controls"], row["id"], "approved")
    assert caught.value.code == "AGENT_ACTION_DECIDER"
    super_id, support = world["super_admin"]["id"], world["support"]
    # Not a support-session prefix yet (docs/specs/AG-04.md, follow-ups): refused with or without a session.
    for session in (None, support):
        _code(_call(world, "GET", "/api/agents/actions", super_id, support=session), 403, "SUPER_ADMIN_NOT_ALLOWED")
        _code(_call(world, "GET", _url(row), super_id, support=session), 403, "SUPER_ADMIN_NOT_ALLOWED")
        _code(_call(world, "POST", _url(row, "approve"), super_id, support=session), 403, "SUPER_ADMIN_NOT_ALLOWED")
    assert _events(world, row["id"]) == []


def test_another_companys_proposal_is_not_found_and_unchanged(world):
    row = _propose(world)
    b_admin = world["b"]["people"]["admin"]["id"]
    _code(_call(world, "GET", _url(row), b_admin), 404, "AGENT_ACTION_NOT_FOUND")
    _code(_call(world, "POST", _url(row, "approve"), b_admin), 404, "AGENT_ACTION_NOT_FOUND")
    _code(_call(world, "POST", _url(row, "reject"), b_admin, json={"reason": "not mine"}), 404, "AGENT_ACTION_NOT_FOUND")
    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.execute_as_agent(db, world["b"]["agents"]["bills"], row["id"])
    assert caught.value.code == "AGENT_ACTION_NOT_FOUND"
    _code(_call(world, "GET", f"/api/agents/actions/{uuid.uuid4()}", b_admin), 404, "AGENT_ACTION_NOT_FOUND")
    assert _events(world, row["id"]) == [] and _effects(world, row["arguments"]["note"]) == 0


# ------------------------------------------------------------------------------------------------ exactly once

def _race(world, row, people):
    barrier, results = threading.Barrier(len(people)), []

    def approve(person):
        with world["connect"]() as db:
            barrier.wait()
            try:
                results.append(("ok", runner.decide(db, person, row["id"], "approved")))
            except runner.RunnerRefusal as exc:
                results.append(("refused", exc.code))

    threads = [threading.Thread(target=approve, args=(p,)) for p in people]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return results


def test_two_people_approving_at_once_run_the_action_once(world):
    row = _propose(world)
    people = [world["a"]["people"]["admin"], world["a"]["people"]["admin2"], world["a"]["people"]["accountant"]]
    results = _race(world, row, people)
    assert sorted(kind for kind, _ in results) == ["ok", "refused", "refused"], results
    assert {value for kind, value in results if kind == "refused"} == {"AGENT_ACTION_ALREADY_DECIDED"}
    assert next(value for kind, value in results if kind == "ok").status == "executed"
    assert _events(world, row["id"]) == ["approved", "executed"]
    assert _effects(world, row["arguments"]["note"]) == 1


def test_the_same_person_approving_twice_at_once_runs_it_once(world):
    row = _propose(world)
    admin = world["a"]["people"]["admin"]
    results = _race(world, row, [admin, admin])
    assert [kind for kind, _ in results] == ["ok", "ok"], results
    assert sorted(outcome.already for _, outcome in results) == [False, True]
    assert _events(world, row["id"]) == ["approved", "executed"]
    assert _effects(world, row["arguments"]["note"]) == 1


def test_a_retry_after_a_crash_mid_action_runs_it_once(world):
    row = _propose(world, name="test.crash")
    note, admin = row["arguments"]["note"], world["a"]["people"]["admin"]
    CRASH["left"] = 1
    with pytest.raises(SystemExit), world["connect"]() as db:
        runner.decide(db, admin, row["id"], "approved")
    assert _events(world, row["id"]) == [] and _effects(world, note) == 0  # nothing of the dead run was kept
    retried = _call(world, "POST", _url(row, "approve"), admin["id"])
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "executed" and not retried.json()["alreadyExecuted"]
    assert _events(world, row["id"]) == ["approved", "executed"] and _effects(world, note) == 1


def test_a_failing_action_keeps_nothing_but_the_failed_event(world):
    row = _propose(world, name="test.boom")
    admin = world["a"]["people"]["admin"]
    failed = _call(world, "POST", _url(row, "approve"), admin["id"])
    _code(failed, 422, "AGENT_ACTION_FAILED")
    assert _events(world, row["id"]) == ["approved", "failed"] and _effects(world, row["arguments"]["note"]) == 0
    with world["connect"]() as db:
        detail = db.execute("SELECT detail FROM agent_action_events WHERE action_id=%s AND event_type='failed'",
                            (row["id"],)).fetchone()["detail"]
    assert detail == {"error": "RuntimeError"}  # the class name only: no message text from the action
    _code(_call(world, "POST", _url(row, "approve"), admin["id"]), 409, "AGENT_ACTION_NOT_APPROVABLE")


def test_a_second_executed_event_is_refused_by_the_database(world):
    row = _propose(world)
    assert _call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin"]["id"]).status_code == 200
    with world["connect"]() as db, pytest.raises(psycopg.errors.UniqueViolation):
        ledger.append_event(db, world["a"]["people"]["admin"], action_id=row["id"], event_type="executed")


# ------------------------------------------------------------------------------------------------ agents and policy

def test_an_agent_runs_only_on_a_stored_tier_1_or_2_decision(world, monkeypatch):
    a, bills = world["a"], world["a"]["agents"]["bills"]
    tier3 = _propose(world)
    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.execute_as_agent(db, bills, tier3["id"])
    assert caught.value.code == "AGENT_ACTION_NO_POLICY"
    # AG-38: an agent's run reads the stops and its lane again, so "test.lane" is a lane registered only in this test
    # and confirmed live by a local admin; the real stop check runs.
    test_lanes = lane_registry.build([Lane("test.lane", "test.note", "tier1", description="AG-04 test lane")],
                                     {"test.note": "draft"})
    monkeypatch.setattr(lane_registry, "_registry", test_lanes)
    with world["connect"]() as db, proven():
        settings = policy_store.snapshot(db, a["id"])["settings"]
        policy_store.set_lane(db, a["people"]["admin"], a["id"], "test.lane", "live",
                              confirm=policy.lane_figures(test_lanes["test.lane"], settings))
    note = f"auto-{uuid.uuid4().hex[:8]}"
    with world["connect"]() as db:
        unknown = ledger.append_action(db, bills, action="test.note", effect_class="draft", tier="tier1",
                                       subject=("note", note + "-u"), arguments={"note": note + "-u", "amount": None},
                                       lane="test.unregistered", lane_owner_id=a["people"]["admin"]["id"],
                                       reasons=["synthetic decision"], policy=world["platform"])
    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.execute_as_agent(db, bills, unknown["id"])  # a lane that is not registered never runs
    assert (caught.value.code, caught.value.why) == ("AGENT_ACTION_STOPPED", "stop:lane_unknown")
    assert _events(world, unknown["id"]) == [] and _effects(world, note + "-u") == 0
    with world["connect"]() as db:
        decided = ledger.append_action(db, bills, action="test.note", effect_class="draft", tier="tier1",
                                       subject=("note", note), arguments={"note": note, "amount": None},
                                       lane="test.lane", lane_owner_id=a["people"]["admin"]["id"],
                                       reasons=["synthetic decision"], policy=world["platform"])
        no_policy = ledger.append_action(db, bills, action="test.note", effect_class="draft", tier="tier1",
                                         arguments={"note": note + "-x", "amount": None}, lane="test.lane")
    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.execute_as_agent(db, a["agents"]["bank"], decided["id"])  # not the proposer
    assert caught.value.code == "AGENT_ACTION_NO_POLICY"
    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.execute_as_agent(db, bills, no_policy["id"])
    assert caught.value.code == "AGENT_ACTION_NO_POLICY"
    with world["connect"]() as db:
        first = runner.execute_as_agent(db, bills, decided["id"])
    with world["connect"]() as db:
        second = runner.execute_as_agent(db, bills, decided["id"])
    assert (first.status, first.already, second.already) == ("executed", False, True)
    assert _events(world, decided["id"]) == ["executed"] and _effects(world, note) == 1
    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
        runner.execute_as_agent(db, a["people"]["admin"], decided["id"])
    assert caught.value.code == "AGENT_ACTION_NOT_AN_AGENT"


def test_hard_rules_on_proposals(world):
    a = world["a"]
    with world["connect"]() as db:
        with pytest.raises(runner.RunnerRefusal) as caught:
            runner.propose(db, a["agents"]["bills"], "test.config", {"note": "x"})
        assert caught.value.code == "AGENT_ACTION_NEVER_AN_AGENT"
        configured = runner.propose(db, a["people"]["admin"], "test.config", {"note": "x"})
        assert configured["tier"] == "never" and configured["lane"] is None  # a person may ask; nobody can approve it
        for arguments in ({"note": "x", "tenant_id": str(a["id"])}, {"note": 5}, {}):
            with pytest.raises(runner.RunnerRefusal) as caught:
                runner.propose(db, a["agents"]["bills"], "test.note", arguments)
            assert caught.value.code == "AGENT_ACTION_ARGUMENTS"
        with pytest.raises(runner.RunnerRefusal) as caught:
            runner.propose(db, a["agents"]["bills"], "test.unregistered", {"note": "x"})
        assert caught.value.code == "AGENT_ACTION_UNKNOWN"
        with pytest.raises(runner.RunnerRefusal) as caught:
            runner.propose(db, world["super_admin"], "test.note", {"note": "x"})
        assert caught.value.code == "AGENT_ACTION_PROPOSER"


def test_a_never_proposal_cannot_be_approved(world):
    bills = world["a"]["agents"]["bills"]
    with world["connect"]() as db:
        row = ledger.append_action(db, bills, action="test.note", effect_class="draft", tier="never",
                                   arguments={"note": "never", "amount": None}, reasons=["synthetic never"])
    _code(_call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin"]["id"]),
          409, "AGENT_ACTION_NOT_APPROVABLE")
    assert _events(world, row["id"]) == []


def test_a_shadow_row_is_never_approved_rejected_or_run(world):
    """AG-11: a shadow row (here a Bills agent row, as AG-10 writes) is a record only. A person can neither approve
    nor reject it, the list does not offer it, and the agent path refuses it even with a stored tier 1 decision."""
    a, bills = world["a"], world["a"]["agents"]["bills"]
    admin, accountant = a["people"]["admin"], a["people"]["accountant"]
    note = f"shadow-{uuid.uuid4().hex[:8]}"
    with world["connect"]() as db:
        tier3 = ledger.append_action(db, bills, action="test.note", effect_class="draft", tier="tier3", mode="shadow",
                                     subject=("note", note), arguments={"note": note, "amount": "12.50"},
                                     reasons=["synthetic shadow"], policy=world["platform"])
        tier1 = ledger.append_action(db, bills, action="test.note", effect_class="draft", tier="tier1", mode="shadow",
                                     arguments={"note": note, "amount": None}, lane="test.lane",
                                     lane_owner_id=admin["id"], reasons=["synthetic shadow"],
                                     policy=world["platform"])
    for row in (tier3, tier1):
        _code(_call(world, "POST", _url(row, "approve"), admin["id"], json={"reason": "looks right"}),
              409, "AGENT_ACTION_SHADOW")
        _code(_call(world, "POST", _url(row, "reject"), accountant["id"], json={"reason": "not this one"}),
              409, "AGENT_ACTION_SHADOW")
        detail = _call(world, "GET", _url(row), admin["id"]).json()
        assert (detail["mode"], detail["status"], detail["canDecide"]) == ("shadow", "pending", False)
        with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as caught:
            runner.execute_as_agent(db, bills, row["id"])
        assert caught.value.code == "AGENT_ACTION_NO_POLICY" and "mode:shadow" in caught.value.why
        assert _events(world, row["id"]) == []
    assert _effects(world, note) == 0
    live = _propose(world)  # the live path is unchanged
    assert _call(world, "GET", _url(live), admin["id"]).json()["canDecide"] is True
    assert _call(world, "POST", _url(live, "approve"), admin["id"]).json()["status"] == "executed"


def test_a_changed_plan_refuses_the_run_and_records_nothing(world):
    row = _propose(world, name="test.planned")
    assert row["plan_hash"] and row["proposal"]["setting"] == "first"
    with world["connect"]() as db:
        db.execute("UPDATE ag04_settings SET value='second' WHERE tenant_id=%s", (world["a"]["id"],))
    try:
        _code(_call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin"]["id"]),
              409, "AGENT_ACTION_PLAN_CHANGED")
        assert _events(world, row["id"]) == [] and _effects(world, row["arguments"]["note"]) == 0
    finally:
        with world["connect"]() as db:
            db.execute("UPDATE ag04_settings SET value='first' WHERE tenant_id=%s", (world["a"]["id"],))
    assert _call(world, "POST", _url(row, "approve"), world["a"]["people"]["admin"]["id"]).status_code == 200


# ------------------------------------------------------------------------------------------------ the log

def test_both_chains_verify_for_both_companies_after_every_test(world):
    with world["connect"]() as db:
        for company in (world["a"], world["b"]):
            reports = ledger.verify_company(db, company["id"])
            assert all(report.ok for report in reports), reports
        counts = db.execute("""SELECT (SELECT count(*) FROM agent_actions WHERE tenant_id=%(a)s) AS actions,
                                      (SELECT count(*) FROM agent_action_events WHERE tenant_id=%(a)s) AS events""",
                            {"a": world["a"]["id"]}).fetchone()
    assert counts["actions"] >= 15 and counts["events"] >= 15
