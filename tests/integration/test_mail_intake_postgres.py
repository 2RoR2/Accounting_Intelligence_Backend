"""MAIL-02: email intake against a disposable loopback PostgreSQL database (docs/specs/MAIL-02.md).

A new database next to TEST_DATABASE_URL gets the consolidated schema and every migration (then the MAIL-02 migration
twice more), and two synthetic companies with a local admin and an accountant each. Checks:

- the migration is additive and runs again safely; ``documents.source_channel`` accepts ``email``;
- the mode is ``staff_only`` until a local admin changes it, and each change is an action in the agent log;
- a trusted attachment is filed through the upload function with ``source_channel='email'``: owned by the sending
  user when that is a company user, otherwise by the Intake agent; the type is left to the reader (``auto``);
- a held message files nothing and is a proposal of the Intake agent, which an accountant or local admin of that
  company releases or rejects, logged under their name; another company's people get "not found";
- repeats, unknown addresses and a copy held for its sender.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import os
import queue
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations
from services.agents import runner
from services.agents.principals import ensure_agent_users
from services.agents.runner import RunnerRefusal
from services.intake import filing
from services.intake.message import parse

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
MIGRATION = MIGRATIONS / "20261222_mail_intake.sql"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
WHEN = datetime(2026, 8, 3, 1, 0, tzinfo=UTC)


# ------------------------------------------------------------------------------------------------ fixtures

@contextmanager
def _new_database(prefix):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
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
    marker = f"m02-{label}-{uuid.uuid4().hex[:6]}"
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
        VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
    people = {key: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant["id"], f"{marker} {key}", f"{key}.{marker}@example.test", role)).fetchone())
        for key, role in (("admin", "local_admin"), ("accountant", "accountant"))}
    supplier = f"billing.{marker}@supplier.test"
    db.execute("INSERT INTO vendors(tenant_id,vendor_name,email) VALUES (%s,%s,%s)",
               (tenant["id"], f"{marker} Supplies Sdn Bhd", supplier))
    agents = ensure_agent_users(db, tenant["id"])
    address = filing.ensure_address(db, tenant["id"])
    return {"id": str(tenant["id"]), "people": people, "agents": agents, "supplier": supplier,
            "code": address["intake_code"], "to": filing.company_address(address["intake_code"], filing.DEFAULT_ADDRESS)}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _new_database("mail02_intake_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "", "AGENTS": "on",
                           "MAIL_INTAKE": "on", "AUTH_SECRET": "synthetic-auth-secret-for-mail02-intake-tests",
                           "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
            patch.setenv(key, value)
        patch.delenv("MAIL_INTAKE_ADDRESS", raising=False)

        @contextmanager
        def connect(autocommit=False):
            with psycopg.connect(target, row_factory=dict_row, autocommit=autocommit) as db:
                yield db

        try:
            with connect() as db:
                apply_migrations(db, SCHEMA, MIGRATIONS)
            migration = MIGRATION.read_text(encoding="utf-8")
            for _ in range(2):   # it must run again safely, as schema_compatibility runs it on every start
                with connect() as db:
                    db.execute(migration)
            with connect() as db:
                a, b = _company(db, "alpha"), _company(db, "bravo")
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            yield {"connect": connect, "a": a, "b": b, "client": client}
        finally:
            patch.undo()
            _close_idle_connections()


def _headers(world, user_id):
    session_id = str(uuid.uuid4())
    with world["connect"]() as db:
        db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
            VALUES (%s,%s,%s,now()+interval '2 hours')""", (session_id, uuid.uuid4().hex, user_id))
    return {**HEADERS, "Cookie": f"{main.ACCESS}={main.create_access_token(str(user_id), session_id)}"}


def _call(world, method, path, user_id, *, json=None):
    return world["client"].request(method, path, json=json, headers=_headers(world, user_id))


def _code(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code, detail
    assert detail["requestId"] and response.headers["X-Request-ID"] == detail["requestId"]


def eml(sender, to, *, files=1, message_id=None, body="Please file the attached bill.") -> bytes:
    mail = EmailMessage()
    mail["Message-ID"] = message_id or f"<{uuid.uuid4().hex}@mail.test>"
    mail["From"] = f"SAMPLE Sender <{sender}>"
    mail["To"] = to
    mail["Subject"] = "Invoice"
    mail.set_content(body)
    for _ in range(files):
        mail.add_attachment(b"%PDF-1.7\nSAMPLE " + uuid.uuid4().hex.encode() + b"\n", maintype="application",
                            subtype="pdf", filename="bill.pdf")
    return mail.as_bytes(policy=SMTP)


def receive(world, raw, *, checks="pass", when=WHEN):
    with world["connect"]() as db:
        return filing.receive(db, parse(raw, sender_checks=checks, received_at=when))


def one(world, query, *args):
    with world["connect"]() as db:
        return db.execute(query, args).fetchone()


def documents_of(world, message_id):
    with world["connect"]() as db:
        return db.execute("""SELECT d.* FROM documents d JOIN inbound_attachments a ON a.document_id = d.id
            WHERE a.message_id=%s ORDER BY a.position""", (message_id,)).fetchall()


# ------------------------------------------------------------------------------------------------ the migration

def test_the_migration_is_additive_and_widens_the_source_channel(world):
    with world["connect"]() as db:
        checks = db.execute("""SELECT conname, convalidated, pg_get_constraintdef(c.oid) AS definition
            FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
            WHERE c.conrelid = 'documents'::regclass AND c.contype = 'c' AND a.attname = 'source_channel'""").fetchall()
        assert len(checks) == 1 and "'email'" in checks[0]["definition"] and "'upload'" in checks[0]["definition"]
        for table in ("intake_addresses", "inbound_messages", "inbound_attachments"):
            assert db.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"]
    text = MIGRATION.read_text(encoding="utf-8")
    assert "lock_timeout" in text and "NOT VALID" in text
    for destructive in ("DROP TABLE", "DROP COLUMN", "TRUNCATE", "DELETE FROM", "ALTER COLUMN"):
        assert destructive not in text.upper()


# ------------------------------------------------------------------------------------------------ the mode

def code_given(why):
    """A fresh code that was already checked, for the tests that widen the mode on purpose."""


def test_the_mode_is_staff_only_until_a_local_admin_changes_it(world):
    company = world["a"]
    assert one(world, "SELECT mode FROM intake_addresses WHERE tenant_id=%s", company["id"])["mode"] == "staff_only"
    with world["connect"]() as db:
        with pytest.raises(filing.IntakeRefusal) as refused:
            filing.act(db, company["people"]["accountant"], "intake.set_mode", {"mode": "staff_and_known_suppliers"})
        assert refused.value.code == "INTAKE_ACTION_ROLE"
        with pytest.raises(filing.IntakeRefusal):
            filing.act(db, company["agents"]["intake"], "intake.set_mode", {"mode": "staff_and_known_suppliers"})
        with pytest.raises(RunnerRefusal) as never:   # an agent cannot even propose a config action
            runner.propose(db, company["agents"]["intake"], "intake.set_mode", {"mode": "staff_only"})
        assert never.value.code == "AGENT_ACTION_NEVER_AN_AGENT"
        with pytest.raises(filing.IntakeRefusal):
            filing.act(db, company["people"]["admin"], "intake.set_mode", {"mode": "everyone"})
    assert one(world, "SELECT mode FROM intake_addresses WHERE tenant_id=%s", company["id"])["mode"] == "staff_only"

    with world["connect"]() as db:
        changed = filing.act(db, company["people"]["admin"], "intake.set_mode", {"mode": "staff_and_known_suppliers"},
                             fresh_code=code_given)
        back = filing.act(db, company["people"]["admin"], "intake.set_mode", {"mode": "staff_only"})
    assert (changed["previousMode"], changed["mode"], back["mode"]) == ("staff_only", "staff_and_known_suppliers",
                                                                     "staff_only")
    with world["connect"]() as db:
        logged = db.execute("""SELECT a.*, (SELECT array_agg(event_type ORDER BY seq) FROM agent_action_events e
            WHERE e.action_id = a.id) AS events FROM agent_actions a
            WHERE a.tenant_id=%s AND a.action='intake.set_mode' ORDER BY a.created_at""", (company["id"],)).fetchall()
        row = db.execute("SELECT * FROM intake_addresses WHERE tenant_id=%s", (company["id"],)).fetchone()
    assert [r["arguments"]["mode"] for r in logged] == ["staff_and_known_suppliers", "staff_only"]
    assert all(str(r["actor_id"]) == str(company["people"]["admin"]["id"]) and r["events"] == ["executed"]
               and r["effect_class"] == "config" for r in logged)
    assert str(row["updated_by"]) == str(company["people"]["admin"]["id"])
    other = one(world, "SELECT mode FROM intake_addresses WHERE tenant_id=%s", world["b"]["id"])
    assert other["mode"] == "staff_only"   # a change is for the admin's own company only


# ------------------------------------------------------------------------------------------------ filing

def test_a_staff_email_is_filed_as_an_upload_owned_by_the_sender(world):
    company = world["a"]
    accountant = company["people"]["accountant"]
    received = receive(world, eml(accountant["email"].upper(), company["to"], files=2,
                                  body="<b>hi</b> " + "x" * 3000))
    assert received.decision.outcome == "filed" and len(received.documents) == 2 and len(received.jobs) == 2
    docs = documents_of(world, received.message_id)
    assert {d["source_channel"] for d in docs} == {"email"}
    assert {str(d["owner_id"]) for d in docs} == {str(accountant["id"])}
    assert {d["status"] for d in docs} == {"queued"} and all(d["document_code"].startswith("DOC_") for d in docs)
    message = one(world, "SELECT * FROM inbound_messages WHERE id=%s", received.message_id)
    assert (message["outcome"], message["sender_kind"], str(message["sender_user_id"])) == ("filed", "staff",
                                                                                         str(accountant["id"]))
    assert len(message["body_text"]) <= 2000 and message["proposal_id"] is None
    kept = one(world, "SELECT count(*) AS n FROM inbound_attachments WHERE message_id=%s AND content IS NOT NULL",
               received.message_id)
    assert kept["n"] == 0   # a filed file lives in document storage only


def test_a_supplier_email_in_the_wider_mode_is_owned_by_the_intake_agent(world):
    company = world["b"]
    with world["connect"]() as db:
        filing.act(db, company["people"]["admin"], "intake.set_mode", {"mode": "staff_and_known_suppliers"},
                   fresh_code=code_given)
    try:
        received = receive(world, eml(company["supplier"], company["to"]))
        assert received.decision.outcome == "filed"
        doc = documents_of(world, received.message_id)[0]
        assert str(doc["owner_id"]) == str(company["agents"]["intake"]["id"]) and doc["source_channel"] == "email"
        # A forged sender check (fail) is held whatever the mode.
        held = receive(world, eml(company["supplier"], company["to"]), checks="fail")
        assert (held.decision.outcome, held.decision.reason) == ("held", "sender_not_genuine")
    finally:
        with world["connect"]() as db:
            filing.act(db, company["people"]["admin"], "intake.set_mode", {"mode": "staff_only"})


def test_a_repeat_is_a_duplicate_and_an_unknown_address_keeps_nothing(world):
    company = world["a"]
    raw = eml(company["people"]["admin"]["email"], company["to"], message_id="<repeat-1@mail.test>")
    first, again = receive(world, raw), receive(world, raw)
    assert first.decision.outcome == "filed"
    assert (again.decision.outcome, again.decision.reason, again.documents) == ("duplicate", "same_message", [])
    nowhere = receive(world, eml(company["people"]["admin"]["email"], "intake+0000000000000000@intake.world.test"))
    assert (nowhere.decision.outcome, nowhere.tenant_id) == ("not_processed", None)
    row = one(world, "SELECT * FROM inbound_messages WHERE id=%s", nowhere.message_id)
    assert row["tenant_id"] is None and row["from_address"] is None and row["subject"] is None
    assert row["body_text"] is None and row["message_id"].startswith("sha256:")
    assert one(world, "SELECT count(*) AS n FROM inbound_attachments WHERE message_id=%s", nowhere.message_id)["n"] == 0


def test_another_companys_user_is_a_stranger(world):
    """Company A's accountant writing to company B's address is not B's staff."""
    received = receive(world, eml(world["a"]["people"]["accountant"]["email"], world["b"]["to"]))
    assert (received.decision.outcome, received.decision.reason) == ("held", "sender_not_allowed")
    assert received.tenant_id == world["b"]["id"]


# ------------------------------------------------------------------------------------------------ held messages

def held(world, company="a", **options):
    received = receive(world, eml("someone@elsewhere.test", world[company]["to"], **options))
    assert (received.decision.outcome, received.decision.reason) == ("held", "sender_not_allowed")
    return received


def test_a_held_message_files_nothing_and_is_a_proposal_of_the_intake_agent(world):
    received = held(world, files=2)
    assert received.documents == [] and documents_of(world, received.message_id) == []
    action = one(world, "SELECT * FROM agent_actions WHERE id=%s", received.proposal_id)
    assert action["action"] == "intake.release" and str(action["actor_id"]) == str(world["a"]["agents"]["intake"]["id"])
    assert action["subject_type"] == "inbound_message" and str(action["subject_id"]) == received.message_id
    logged = str(dict(action))
    for private in ("someone@elsewhere.test", "Invoice", "Please file", "bill.pdf"):
        assert private not in logged   # nothing private goes into the agent log
    kept = one(world, "SELECT count(*) AS n FROM inbound_attachments WHERE message_id=%s AND content IS NOT NULL",
               received.message_id)
    assert kept["n"] == 2


def test_an_accountant_releases_a_held_message_and_it_is_logged_under_their_name(world):
    received = held(world)
    accountant = world["a"]["people"]["accountant"]
    done = _call(world, "POST", f"/api/agents/actions/{received.proposal_id}/approve", accountant["id"],
                 json={"reason": "known supplier, new address"})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "executed" and done.json()["result"]["filed"] == 1
    docs = documents_of(world, received.message_id)
    assert len(docs) == 1 and docs[0]["source_channel"] == "email"
    assert str(docs[0]["owner_id"]) == str(world["a"]["agents"]["intake"]["id"])   # a stranger's file: the agent's
    message = one(world, "SELECT * FROM inbound_messages WHERE id=%s", received.message_id)
    assert (message["decision"], str(message["decided_by"])) == ("released", str(accountant["id"]))
    events = one(world, """SELECT array_agg(event_type ORDER BY seq) AS types, array_agg(DISTINCT actor_id) AS actors
        FROM agent_action_events WHERE action_id=%s""", received.proposal_id)
    assert events["types"] == ["approved", "executed"] and [str(a) for a in events["actors"]] == [str(accountant["id"])]
    assert one(world, "SELECT count(*) AS n FROM inbound_attachments WHERE message_id=%s AND content IS NOT NULL",
               received.message_id)["n"] == 0
    again = _call(world, "POST", f"/api/agents/actions/{received.proposal_id}/approve", accountant["id"])
    assert again.status_code == 200 and again.json()["alreadyExecuted"]
    assert len(documents_of(world, received.message_id)) == 1


def test_a_local_admin_rejects_a_held_message_and_nothing_is_filed(world):
    received = held(world)
    admin = world["a"]["people"]["admin"]
    with world["connect"]() as db:
        result = filing.reject(db, admin, received.message_id, "not ours")
    assert result["rejected"] and result["actionId"]
    message = one(world, "SELECT * FROM inbound_messages WHERE id=%s", received.message_id)
    assert (message["decision"], str(message["decided_by"])) == ("rejected", str(admin["id"]))
    assert documents_of(world, received.message_id) == []
    assert one(world, "SELECT count(*) AS n FROM inbound_attachments WHERE message_id=%s AND content IS NOT NULL",
               received.message_id)["n"] == 0
    proposal = one(world, "SELECT array_agg(event_type ORDER BY seq) AS t, array_agg(DISTINCT actor_id) AS a "
                          "FROM agent_action_events WHERE action_id=%s", received.proposal_id)
    assert proposal["t"] == ["rejected"] and [str(x) for x in proposal["a"]] == [str(admin["id"])]
    taken = one(world, "SELECT * FROM agent_actions WHERE id=%s", result["actionId"])
    assert taken["action"] == "intake.reject" and str(taken["actor_id"]) == str(admin["id"])
    late = _call(world, "POST", f"/api/agents/actions/{received.proposal_id}/approve", admin["id"])
    assert late.status_code == 409   # a rejected proposal cannot be approved afterwards


def test_a_rejection_through_the_actions_route_is_settled_at_the_next_message(world):
    received = held(world)
    accountant = world["a"]["people"]["accountant"]
    rejected = _call(world, "POST", f"/api/agents/actions/{received.proposal_id}/reject", accountant["id"],
                     json={"reason": "spam"})
    assert rejected.status_code == 200, rejected.text
    receive(world, eml(world["a"]["people"]["admin"]["email"], world["a"]["to"]))   # the company's next message
    message = one(world, "SELECT * FROM inbound_messages WHERE id=%s", received.message_id)
    assert (message["decision"], str(message["decided_by"])) == ("rejected", str(accountant["id"]))
    assert one(world, "SELECT count(*) AS n FROM inbound_attachments WHERE message_id=%s AND content IS NOT NULL",
               received.message_id)["n"] == 0


def test_another_company_cannot_see_release_or_reject_a_held_message(world):
    received = held(world)
    outsider = world["b"]["people"]["admin"]
    _code(_call(world, "POST", f"/api/agents/actions/{received.proposal_id}/approve", outsider["id"],
                json={"reason": "not mine"}),
          404, "AGENT_ACTION_NOT_FOUND")
    _code(_call(world, "POST", f"/api/agents/actions/{received.proposal_id}/reject", outsider["id"],
                json={"reason": "not mine"}),
          404, "AGENT_ACTION_NOT_FOUND")
    _code(_call(world, "GET", f"/api/agents/actions/{received.proposal_id}", outsider["id"]),
          404, "AGENT_ACTION_NOT_FOUND")
    with world["connect"]() as db:
        with pytest.raises(filing.IntakeRefusal) as refused:
            filing.reject(db, outsider, received.message_id)
        assert (refused.value.status, refused.value.code) == (404, "INTAKE_MESSAGE_NOT_FOUND")
        with pytest.raises(filing.IntakeRefusal):
            filing.act(db, outsider, "intake.reject", {"messageId": received.message_id})
    # An agent of the same company never releases.
    with world["connect"]() as db, pytest.raises(RunnerRefusal):
        runner.decide(db, world["a"]["agents"]["bills"], received.proposal_id, "approved")
    message = one(world, "SELECT * FROM inbound_messages WHERE id=%s", received.message_id)
    assert message["decision"] is None and documents_of(world, received.message_id) == []
    logged = one(world, "SELECT count(*) AS n FROM agent_actions WHERE actor_id=%s AND subject_id=%s",
                 outsider["id"], received.message_id)
    assert logged["n"] == 0   # a refused action leaves nothing in the log


def test_a_copy_held_for_its_sender_can_arrive_again(world):
    raw = eml("someone@elsewhere.test", world["a"]["to"], message_id="<held-twice@mail.test>")
    first, second = receive(world, raw), receive(world, raw)
    assert first.decision.reason == second.decision.reason == "sender_not_allowed"
    assert first.message_id != second.message_id


def test_the_daily_cap_holds_a_whole_message(world, monkeypatch):
    monkeypatch.setenv("MAIL_INTAKE_DAILY_DOCUMENTS", "1")
    company = world["b"]
    when = datetime(2026, 9, 1, 2, 0, tzinfo=UTC)
    first = receive(world, eml(company["people"]["accountant"]["email"], company["to"]), when=when)
    capped = receive(world, eml(company["people"]["accountant"]["email"], company["to"], files=2), when=when)
    assert first.decision.outcome == "filed"
    assert (capped.decision.outcome, capped.decision.reason, capped.documents) == ("held", "daily_cap", [])
    # A cap hold is released by a person; the files then belong to the sending staff member.
    done = _call(world, "POST", f"/api/agents/actions/{capped.proposal_id}/approve", company["people"]["admin"]["id"])
    assert done.status_code == 200, done.text
    owners = {str(d["owner_id"]) for d in documents_of(world, capped.message_id)}
    assert owners == {str(company["people"]["accountant"]["id"])}
