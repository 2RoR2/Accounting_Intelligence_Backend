"""MAIL-03: the mailbox job and the intake routes against a disposable loopback PostgreSQL database and a fake mail
server on this machine (docs/specs/MAIL-03.md). Synthetic mail and companies only; skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import hashlib
import queue
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

import main
from database.schema_compatibility import apply_migrations
from services.agents import dispatcher, policy_store
from services.agents.jobs import mail_intake
from services.intake import filing, imap_source
from services.intake.imap_source import MailboxError
from tests.integration import test_mail_intake_postgres as mail02
from tests.integration.test_mail_intake_postgres import _call, _code, one
from tests.unit.intake.fake_imap import (
    ADDRESS,
    PASSWORD,
    FakeImap,
    delivered,
    eml,
    genuine,
    results,
)

pytestmark = pytest.mark.runtime_defaults
MIGRATION = mail02.MIGRATIONS / "20261227_mail_checkpoint.sql"
MAILBOX = hashlib.sha256(ADDRESS.encode()).hexdigest()


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with mail02._new_database("mail03_mailbox_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "", "AGENTS": "on",
                           "MAIL_INTAKE": "on", "MAIL_INTAKE_ADDRESS": ADDRESS, "MAIL_INTAKE_PASSWORD": PASSWORD,
                           "AUTH_SECRET": "synthetic-auth-secret-for-mail03-mailbox-tests",
                           "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
            patch.setenv(key, value)
        patch.delenv("QUEUE_TENANT_ID", raising=False)

        @contextmanager
        def connect(autocommit=False):
            with psycopg.connect(target, row_factory=dict_row, autocommit=autocommit) as db:
                yield db

        try:
            with connect() as db:
                apply_migrations(db, mail02.SCHEMA, mail02.MIGRATIONS)
            for _ in range(2):
                with connect() as db:
                    db.execute(MIGRATION.read_text(encoding="utf-8"))
            with connect() as db:
                a, b = mail02._company(db, "alpha"), mail02._company(db, "bravo")
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            yield {"connect": connect, "a": a, "b": b, "client": client}
        finally:
            patch.undo()
            mail02._close_idle_connections()


@pytest.fixture
def box(world, monkeypatch):
    """An empty mailbox that was never read, with nothing really started for the filed documents."""
    with world["connect"]() as db:
        for table in ("mail_deferred", "mail_checkpoints"):
            db.execute(f"DELETE FROM {table}")
        for company in (world["a"], world["b"]):
            row = db.execute("SELECT intake_code FROM intake_addresses WHERE tenant_id=%s", (company["id"],)).fetchone()
            company["to"] = filing.company_address(row["intake_code"], ADDRESS)
    fake = FakeImap().use(monkeypatch)
    fake.started = []
    monkeypatch.setattr(mail_intake, "_start_documents", fake.started.append)
    monkeypatch.setattr(mail_intake, "_documents_running", lambda: False)
    monkeypatch.setattr(mail_intake, "RETRY", timedelta(0))
    yield fake
    fake.close()


def poll(world, **options):
    """One run, as if in a new hour."""
    return mail_intake.poll(imap_source.settings(), options.pop("since", datetime.now(UTC) + timedelta(hours=1)),
                            options.pop("connect", world["connect"]))


def staff(world, company="a"):
    return world[company]["people"]["accountant"]["email"]


def rows(world, tenant_id=None):
    with world["connect"]() as db:
        return db.execute("""SELECT * FROM inbound_messages WHERE source='mailbox'
            AND tenant_id IS NOT DISTINCT FROM %s::uuid ORDER BY received_at, id""", (tenant_id,)).fetchall()


def new(world, before, company="a"):
    known = {r["id"] for r in before}
    return [r for r in rows(world, world[company]["id"]) if r["id"] not in known]


def place(world):
    return one(world, "SELECT * FROM mail_checkpoints WHERE mailbox=%s", MAILBOX)


def deferred(world):
    with world["connect"]() as db:
        return db.execute("SELECT uid, reason, attempts, tenant_id::text FROM mail_deferred ORDER BY uid").fetchall()


# ------------------------------------------------------------------------------------------------ reading

def test_new_mail_of_every_company_is_filed_once_in_one_run(world, box):
    a, b = rows(world, world["a"]["id"]), rows(world, world["b"]["id"])
    box.add(genuine(staff(world), world["a"]["to"], files=2))
    box.add(genuine(staff(world, "b"), world["b"]["to"]))
    assert poll(world) == {"status": "read", "filed": 2}
    mine, other = new(world, a), new(world, b, "b")
    assert [m["outcome"] for m in mine + other] == ["filed", "filed"]
    assert mine[0]["sender_checks"] == "pass" and mine[0]["received_at"] == datetime(2026, 8, 3, 1, 0, tzinfo=UTC)
    docs = mail02.documents_of(world, mine[0]["id"])
    assert len(docs) == 2 and {d["source_channel"] for d in docs} == {"email"}
    assert {str(d["tenant_id"]) for d in docs} == {world["a"]["id"]}
    assert len(box.started) == 1 and place(world)["last_uid"] == 2 and place(world)["claim_token"] is None

    assert poll(world) == {"status": "read"}                             # nothing new
    assert len(box.sent("BODY.PEEK[]")) == 2
    connections = len(box.connections)
    assert poll(world, since=datetime.now(UTC) - timedelta(hours=1)) == {"status": "not_due"}
    assert len(box.connections) == connections                           # another company's job in the same hour


def test_a_repeated_message_is_a_duplicate(world, box):
    before = rows(world, world["a"]["id"])
    raw = genuine(staff(world), world["a"]["to"])
    box.add(raw), box.add(raw, "03-Aug-2026 10:00:00 +0800")
    assert poll(world) == {"status": "read", "filed": 1, "duplicate": 1}
    assert [(m["outcome"], m["reason"]) for m in new(world, before)] == [("filed", None), ("duplicate", "same_message")]


def test_a_forged_result_header_is_held(world, box):
    before = rows(world, world["a"]["id"])
    domain = staff(world).partition("@")[2]
    forged = eml(staff(world), world["a"]["to"], top=[f"Authentication-Results: {results(domain)}"])
    box.add(delivered(forged, world["a"]["to"], results(domain, spf="fail", dkim="fail", dmarc="fail")))
    box.add(delivered(forged, world["a"]["to"], None), "03-Aug-2026 10:00:00 +0800")
    assert poll(world) == {"status": "read", "held": 2}
    assert [(m["sender_checks"], m["reason"]) for m in new(world, before)] == [
        ("fail", "sender_not_genuine"), ("none", "sender_not_genuine")]


def test_mail_for_no_company_is_counted_and_its_body_is_never_read(world, box):
    before = len(rows(world))
    box.add(genuine(staff(world), "intake+0000000000000000@intake.world.test"))
    box.add(b"")
    box.add(b"not an email\r\n")
    box.add(delivered(eml(staff(world), f"{world['a']['to']}, {world['b']['to']}"), None, None))   # two companies
    assert poll(world) == {"status": "read", "not_processed": 4}
    kept = rows(world)[before:]
    assert len(kept) == 4 and not any(m["from_address"] or m["subject"] or m["body_text"] for m in kept)
    assert not box.sent("BODY.PEEK[]")


def test_the_daily_cap_counts_days_in_kuala_lumpur(world, box, monkeypatch):
    monkeypatch.setenv("MAIL_INTAKE_DAILY_DOCUMENTS", "1")
    before = rows(world, world["a"]["id"])
    for when in ("10-Aug-2026 23:59:59 +0800", "10-Aug-2026 16:00:00 +0000", "11-Aug-2026 23:59:59 +0800"):
        box.add(genuine(staff(world), world["a"]["to"]), when)
    assert poll(world) == {"status": "read", "filed": 2, "held": 1}
    assert [m["reason"] for m in new(world, before)] == [None, None, "daily_cap"]


# ------------------------------------------------------------------------------------------------ the size cap

def test_a_message_over_the_cap_is_held_unread_and_can_only_be_rejected(world, box, monkeypatch):
    before = rows(world, world["a"]["id"])
    raw = genuine(staff(world), world["a"]["to"])
    box.add(raw), box.add(raw.replace(b"SAMPLE", b"SAMPLE!", 1).replace(b"Message-ID: <", b"Message-ID: <x", 1))
    at_cap, over = (len(box.messages[uid][0]) for uid in (1, 2))
    assert over > at_cap
    monkeypatch.setenv("MAIL_INTAKE_MESSAGE_BYTES", str(at_cap))
    assert poll(world) == {"status": "read", "filed": 1, "held": 1}
    assert [c.split()[2] for c in box.sent("BODY.PEEK[]")] == ["1"]       # only headers of the second were fetched
    held = next(m for m in new(world, before) if m["outcome"] == "held")
    assert (held["reason"], held["size_bytes"], held["body_text"], held["raw_sha256"]) == (
        "message_too_large", over, "", None)
    assert held["subject"] == "Invoice" and held["from_address"] == staff(world)

    accountant = world["a"]["people"]["accountant"]["id"]
    path = f"/api/agents/actions/{held['proposal_id']}"
    _code(_call(world, "POST", f"{path}/approve", accountant, json={}), 409, "INTAKE_MESSAGE_TOO_LARGE")
    assert _call(world, "POST", f"{path}/reject", accountant, json={"reason": "send a smaller one"}).status_code == 200
    box.add(genuine(staff(world), world["a"]["to"]), "03-Aug-2026 11:00:00 +0800")
    monkeypatch.delenv("MAIL_INTAKE_MESSAGE_BYTES")
    poll(world)
    assert one(world, "SELECT decision FROM inbound_messages WHERE id=%s", held["id"])["decision"] == "rejected"


# ------------------------------------------------------------------------------------------------ failures

def test_a_lost_connection_keeps_what_was_read_and_the_next_run_goes_on(world, box):
    before = rows(world, world["a"]["id"])
    for hour in (9, 10):
        box.add(genuine(staff(world), world["a"]["to"]), f"04-Aug-2026 {hour:02}:00:00 +0800")
    box.drop_on = "FETCH 2 "
    with pytest.raises(MailboxError):
        poll(world)
    state = place(world)
    assert (state["last_uid"], state["last_error_code"], state["claim_token"], state["completed_at"]) == (
        1, "MAIL_INTAKE_READ_FAILED", None, None)
    assert len(new(world, before)) == 1 and len(box.started) == 1          # the first one's documents still start
    box.drop_on = None
    assert poll(world) == {"status": "read", "filed": 1}
    assert len(new(world, before)) == 2 and place(world)["last_error_code"] is None


def test_other_companies_jobs_do_not_repeat_a_failed_login(world, box, monkeypatch):
    monkeypatch.setattr(mail_intake, "RETRY", timedelta(seconds=50))
    box.refuse_login = True
    with pytest.raises(MailboxError):
        poll(world)
    assert poll(world) == {"status": "not_due"} and len(box.connections) == 1
    with world["connect"]() as db:
        db.execute("UPDATE mail_checkpoints SET failed_at = failed_at - interval '1 minute'")
    box.refuse_login = False
    assert poll(world) == {"status": "read"}


def test_a_failed_job_is_queued_again_by_the_dispatcher(world, box, monkeypatch):
    monkeypatch.setattr(mail_intake, "_connect", world["connect"])
    box.refuse_connection = True
    handler = {"mail.intake": dispatcher.discover()["mail.intake"]}
    with world["connect"]() as db:
        assert dispatcher.schedule_due(db, handler) == 2                   # one per company
    first = dispatcher.run_one(handler, world["connect"])
    assert first["outcome"] == "queued"
    row = one(world, "SELECT * FROM agent_jobs WHERE id=%s", first["id"])
    assert row["last_error_code"] == "MAIL_INTAKE_CONNECT_FAILED" and row["run_after"] > datetime.now(UTC)
    box.refuse_connection = False
    assert dispatcher.run_one(handler, world["connect"])["outcome"] == "succeeded"
    with world["connect"]() as db:
        db.execute("DELETE FROM agent_jobs")


def test_one_message_that_fails_does_not_block_the_others(world, box, monkeypatch):
    before = rows(world, world["a"]["id"])
    for hour in (9, 10):
        box.add(genuine(staff(world), world["a"]["to"]), f"05-Aug-2026 {hour:02}:00:00 +0800")
    receive, failing = filing.receive, [True]

    def flaky(db, message, **options):
        got = receive(db, message, **options)
        if failing[0] and message.received_at.hour == 1:
            raise RuntimeError("the storage is away")
        return got

    monkeypatch.setattr(filing, "receive", flaky)
    assert poll(world) == {"status": "read", "failed": 1, "filed": 1}
    assert len(new(world, before)) == 1                                    # the failed one left nothing behind
    assert deferred(world) == [{"uid": 1, "reason": "failed", "attempts": 1, "tenant_id": world["a"]["id"]}]
    for _ in range(mail_intake.MAX_FAILURES - 1):
        assert poll(world) == {"status": "read", "failed": 1}
    assert poll(world) == {"status": "read"}                               # given up, still counted for the company
    view = _call(world, "GET", "/api/agents/intake", world["a"]["people"]["admin"]["id"]).json()
    assert view["waiting"] == {"stopped": 0, "failed": 1}
    with world["connect"]() as db:
        db.execute("UPDATE mail_deferred SET attempts = 1")
    failing[0] = False
    assert poll(world) == {"status": "read", "filed": 1} and deferred(world) == []


@pytest.fixture
def stuck(world, box, monkeypatch):
    """One message of company a that failed ``MAX_FAILURES`` times. ``stuck.away`` False: the storage is back."""
    box.add(genuine(staff(world), world["a"]["to"]), "05-Aug-2026 12:00:00 +0800")
    receive, state = filing.receive, SimpleNamespace(away=True, before=rows(world, world["a"]["id"]))

    def flaky(db, message, **options):
        got = receive(db, message, **options)
        if state.away:
            raise RuntimeError("the storage is away")
        return got

    monkeypatch.setattr(filing, "receive", flaky)
    for _ in range(mail_intake.MAX_FAILURES):
        assert poll(world) == {"status": "read", "failed": 1}
    assert poll(world) == {"status": "read"}                               # given up
    return state


def retry(world, company="a", person="admin"):
    return _call(world, "POST", "/api/agents/intake/retry", world[company]["people"][person]["id"])


def test_an_admin_has_a_stuck_message_tried_again(world, box, stuck):
    stuck.away = False
    answer = retry(world)
    assert answer.status_code == 200, answer.text
    assert answer.json()["retrying"] == 1 and answer.json()["waiting"] == {"stopped": 0, "failed": 1}
    assert poll(world) == {"status": "read", "filed": 1} and deferred(world) == []
    assert [m["outcome"] for m in new(world, stuck.before)] == ["filed"]
    logged = one(world, """SELECT user_id, role, details FROM audit_logs WHERE tenant_id=%s
        AND action='intake.retry_requested' ORDER BY created_at DESC LIMIT 1""", world["a"]["id"])
    assert (logged["user_id"], logged["role"], logged["details"]) == (
        world["a"]["people"]["admin"]["id"], "local_admin", '{"messages": 1}')   # a count, never an address or subject


def test_one_request_gives_one_more_try(world, box, stuck):
    assert [retry(world).json()["retrying"] for _ in range(2)] == [1, 0]   # a double click asks for one try
    assert poll(world) == {"status": "read", "failed": 1}
    assert poll(world) == {"status": "read"}                               # given up again
    assert deferred(world)[0]["attempts"] == mail_intake.MAX_FAILURES
    assert retry(world).json()["retrying"] == 1                            # and it can be asked for again


def test_a_message_that_arrives_again_is_filed_once_after_a_retry(world, box, stuck):
    raw = box.messages[1][0]
    stuck.away = False
    box.add(raw, "05-Aug-2026 13:00:00 +0800")                             # the sender sends the same email again
    assert poll(world) == {"status": "read", "filed": 1}
    assert retry(world).json()["retrying"] == 1
    assert poll(world) == {"status": "read", "duplicate": 1} and deferred(world) == []
    kept = new(world, stuck.before)
    assert sorted((m["outcome"], m["reason"]) for m in kept) == [("duplicate", "same_message"), ("filed", None)]
    assert sum(len(mail02.documents_of(world, m["id"])) for m in kept) == 1


def test_a_retry_that_meets_two_workers_files_the_message_once(world, box, stuck):
    stuck.away = False
    assert retry(world).json()["retrying"] == 1
    second = []

    def overtake(command):   # the first worker's claim runs out while it reads, and another worker handles the message
        if "BODY.PEEK[]" in command and not second:
            second.append(None)
            with world["connect"]() as db:
                db.execute("UPDATE mail_checkpoints SET claimed_at = claimed_at - interval '1 hour'")
            second[0] = poll(world)

    box.before_fetch = overtake
    with pytest.raises(mail_intake.Interrupted):
        poll(world)
    assert second == [{"status": "read", "filed": 1}] and len(new(world, stuck.before)) == 1


def test_only_the_companys_own_admin_asks_for_a_retry(world, box, stuck):
    _code(retry(world, person="accountant"), 403, "AGENT_POLICY_ROLE")
    assert retry(world, "b").json()["retrying"] == 0                       # another company's mail is not touched
    assert deferred(world)[0]["attempts"] == mail_intake.MAX_FAILURES
    with world["connect"]() as db:                                         # nor is one still being tried
        db.execute("UPDATE mail_deferred SET attempts = 2")
    assert retry(world).json()["retrying"] == 0 and deferred(world)[0]["attempts"] == 2


def test_a_crash_around_the_commit_files_a_message_once(world, box):
    before = rows(world, world["a"]["id"])
    box.add(genuine(staff(world), world["a"]["to"]), "06-Aug-2026 09:00:00 +0800")

    class Crash(BaseException):
        pass

    @contextmanager
    def crash_before_commit():
        with world["connect"]() as db:
            yield db
            if db.execute("SELECT 1 FROM mail_checkpoints WHERE last_uid = 1").fetchone():
                raise Crash

    with pytest.raises(Crash):
        poll(world, connect=crash_before_commit)
    assert new(world, before) == [] and place(world)["last_uid"] == 0

    @contextmanager
    def crash_after_commit():
        with world["connect"]() as db:
            yield db
            moved = db.execute("SELECT 1 FROM mail_checkpoints WHERE last_uid = 1").fetchone()
        if moved:
            raise Crash

    with pytest.raises(Crash):
        poll(world, connect=crash_after_commit)
    assert poll(world) == {"status": "read"} and len(new(world, before)) == 1


def test_a_worker_that_lost_its_claim_writes_nothing(world, box):
    before = rows(world, world["a"]["id"])
    box.add(genuine(staff(world), world["a"]["to"]), "07-Aug-2026 09:00:00 +0800")
    second = []

    def overtake(command):   # while the first worker reads the body, its claim runs out and another one takes over
        if "BODY.PEEK[]" in command and not second:
            second.append(None)
            with world["connect"]() as db:
                db.execute("UPDATE mail_checkpoints SET claimed_at = claimed_at - interval '1 hour'")
            second[0] = poll(world)

    box.before_fetch = overtake
    with pytest.raises(mail_intake.Interrupted) as lost:
        poll(world)
    assert lost.value.code == "MAIL_INTAKE_CLAIM_LOST" and second == [{"status": "read", "filed": 1}]
    assert len(new(world, before)) == 1


def test_only_one_worker_gets_the_claim(world, box):
    since, got = datetime.now(UTC), queue.Queue()
    gate = threading.Barrier(4)

    def claim():
        with world["connect"]() as db:
            gate.wait()
            got.put(mail_intake._claim(db, MAILBOX, since))

    threads = [threading.Thread(target=claim) for _ in range(4)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert sum(got.get() is not None for _ in threads) == 1


def test_a_renumbered_mailbox_is_read_again_and_nothing_is_recorded_twice(world, box):
    before, nowhere = rows(world, world["a"]["id"]), len(rows(world))
    box.add(genuine(staff(world), world["a"]["to"]), "08-Aug-2026 09:00:00 +0800")
    box.add(genuine("stranger@else.test", world["a"]["to"]), "08-Aug-2026 10:00:00 +0800")
    box.add(genuine(staff(world), "intake+0000000000000000@intake.world.test"), "08-Aug-2026 11:00:00 +0800")
    assert poll(world) == {"status": "read", "filed": 1, "held": 1, "not_processed": 1}
    box.uid_validity = 8
    assert poll(world) == {"status": "read", "known": 3}
    assert len(new(world, before)) == 2 and len(rows(world)) == nowhere + 1
    assert (place(world)["uid_validity"], place(world)["last_uid"]) == (8, 3)


def test_documents_come_first(world, box, monkeypatch):
    before = rows(world, world["a"]["id"])
    box.add(genuine(staff(world), world["a"]["to"]), "09-Aug-2026 09:00:00 +0800")
    monkeypatch.setattr(mail_intake, "_documents_running", lambda: True)
    with pytest.raises(mail_intake.Interrupted) as waits:
        poll(world)
    assert waits.value.code == "MAIL_INTAKE_WAITS_FOR_DOCUMENTS"
    assert new(world, before) == [] and place(world)["claim_token"] is None
    monkeypatch.setattr(mail_intake, "_documents_running", lambda: False)
    assert poll(world) == {"status": "read", "filed": 1}


# ------------------------------------------------------------------------------------------------ stops

@pytest.mark.parametrize("stop", ["*", "agent.intake", "platform"])
def test_a_stopped_companys_mail_waits_and_others_go_on(world, box, stop):
    admin, a = world["a"]["people"]["admin"], world["a"]["id"]
    before = rows(world, a)
    when = {"*": 12, "agent.intake": 13, "platform": 14}[stop]
    box.add(genuine(staff(world), world["a"]["to"]), f"{when}-Aug-2026 09:00:00 +0800")
    box.add(genuine(staff(world, "b"), world["b"]["to"]), f"{when}-Aug-2026 09:00:00 +0800")
    with world["connect"]() as db:
        if stop == "platform":
            root = db.execute("""INSERT INTO users(name,email,role,status,must_change_password)
                VALUES ('Root','root.m03@example.test','super_admin','active',false) RETURNING id""").fetchone()["id"]
            db.commit()
            assert _place_hold(world, root, a).status_code == 200
        else:
            policy_store.pause(db, admin, a, stop, "checking")
    assert poll(world) == {"status": "read", "waiting": 1, "filed": 1}
    assert new(world, before) == [] and [c.split()[2] for c in box.sent("BODY.PEEK[]")] == ["2"]
    assert deferred(world) == [{"uid": 1, "reason": "stopped", "attempts": 0, "tenant_id": a}]
    fetched = len(box.sent("FETCH"))
    assert poll(world) == {"status": "read"} and len(box.sent("FETCH")) == fetched      # still stopped: left alone
    with world["connect"]() as db:
        if stop == "platform":
            hold = db.execute("SELECT id FROM platform_holds WHERE event='placed'").fetchone()["id"]
            assert _call(world, "POST", "/api/agents/policy/platform/holds/lift", root,
                         json={"holdId": str(hold), "reason": "done"}).status_code == 200
        else:
            policy_store.lift(db, admin, a, stop, "done")
    assert poll(world) == {"status": "read", "filed": 1}
    assert [m["outcome"] for m in new(world, before)] == ["filed"] and deferred(world) == []


def _place_hold(world, root, tenant_id):
    return _call(world, "POST", "/api/agents/policy/platform/holds", root,
                 json={"scope": "company", "tenantId": tenant_id, "reason": "checking"})


# ------------------------------------------------------------------------------------------------ the routes

def test_a_local_admin_sees_the_address_and_replaces_its_code(world, box):
    admin, accountant = (world["a"]["people"][k]["id"] for k in ("admin", "accountant"))
    seen = _call(world, "GET", "/api/agents/intake", accountant).json()
    assert seen == {"on": True, "address": world["a"]["to"], "mode": "staff_only", "waiting": {"stopped": 0, "failed": 0}}
    _code(_call(world, "POST", "/api/agents/intake/code", accountant), 403, "AGENT_POLICY_ROLE")
    done = _call(world, "POST", "/api/agents/intake/code", admin)
    assert done.status_code == 200 and done.json()["address"] != seen["address"]
    logged = one(world, "SELECT * FROM audit_logs WHERE action='intake.code_replaced' AND tenant_id=%s", world["a"]["id"])
    assert str(logged["user_id"]) == str(admin)
    code = done.json()["address"].partition("+")[2].partition("@")[0]
    assert code not in str(logged) and seen["address"].partition("+")[2][:16] not in str(logged)
    before = rows(world, world["a"]["id"])
    box.add(genuine(staff(world), seen["address"]), "20-Aug-2026 09:00:00 +0800")
    box.add(genuine(staff(world), done.json()["address"]), "20-Aug-2026 10:00:00 +0800")
    assert poll(world) == {"status": "read", "not_processed": 1, "filed": 1}
    assert len(new(world, before)) == 1
    assert _call(world, "GET", "/api/agents/intake", world["b"]["people"]["admin"]["id"]).json()["address"] == world["b"]["to"]


def test_a_code_replaced_while_a_message_waits_for_the_company_stops_it(world, box):
    raw = eml(staff(world), world["a"]["to"])
    message = mail02.parse(raw, sender_checks="pass", received_at=mail02.WHEN)
    got = []

    def file():
        with world["connect"]() as db:
            got.append(filing.receive(db, message, source="mailbox", address=ADDRESS))

    with world["connect"]() as db:
        filing.replace_code(db, {**world["a"]["people"]["admin"], "tenant_id": world["a"]["id"]})
        worker = threading.Thread(target=file)
        worker.start()
        worker.join(timeout=1)
        assert worker.is_alive()          # it found the company by the old code and waits for the lock
    worker.join(timeout=10)
    assert got[0].decision.outcome == "not_processed" and got[0].documents == []


def test_a_local_admin_switches_the_mode(world, box):
    admin, accountant = (world["a"]["people"][k]["id"] for k in ("admin", "accountant"))
    path, wide = "/api/agents/intake/mode", {"mode": "staff_and_known_suppliers"}
    _code(_call(world, "PUT", path, accountant, json=wide), 403, "AGENT_POLICY_ROLE")
    for wrong in ({"mode": "everyone"}, {}, {**wide, "tenantId": world["b"]["id"]}):
        _code(_call(world, "PUT", path, admin, json=wrong), 422, "INTAKE_MODE_UNKNOWN")
    assert _call(world, "PUT", path, admin, json=wide).json()["mode"] == "staff_and_known_suppliers"
    box.add(genuine(world["a"]["supplier"], world["a"]["to"]), "21-Aug-2026 09:00:00 +0800")
    assert poll(world) == {"status": "read", "filed": 1}
    logged = one(world, """SELECT a.actor_id FROM agent_actions a JOIN agent_action_events e ON e.action_id = a.id
        AND e.event_type='executed' WHERE a.action='intake.set_mode' AND a.tenant_id=%s""", world["a"]["id"])
    assert str(logged["actor_id"]) == str(admin)
    assert _call(world, "PUT", path, admin, json={"mode": "staff_only"}).status_code == 200
    assert one(world, "SELECT mode FROM intake_addresses WHERE tenant_id=%s", world["b"]["id"])["mode"] == "staff_only"


def test_the_message_list_is_the_companys_own(world, box):
    box.add(genuine("stranger@else.test", world["a"]["to"]), "22-Aug-2026 09:00:00 +0800")
    poll(world)
    mine = _call(world, "GET", "/api/agents/intake/messages?limit=1", world["a"]["people"]["accountant"]["id"]).json()
    (item,) = mine["items"]
    assert (item["from"], item["outcome"], item["reason"]) == ("stranger@else.test", "held", "sender_not_allowed")
    assert item["proposalId"] and item["bodyText"].startswith("Please file")
    assert [f["filename"] for f in item["attachments"]] == ["bill.pdf"]
    other = _call(world, "GET", "/api/agents/intake/messages?limit=200", world["b"]["people"]["admin"]["id"])
    assert other.status_code == 200 and "stranger@else.test" not in other.text


def test_without_a_mailbox_no_address_is_shown(world, box, monkeypatch):
    monkeypatch.delenv("MAIL_INTAKE_ADDRESS")
    assert _call(world, "GET", "/api/agents/intake", world["a"]["people"]["admin"]["id"]).json()["address"] is None
