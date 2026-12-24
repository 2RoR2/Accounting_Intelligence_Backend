"""AG-17: the daily batch reviewed by risk, the lapse pause and the close check, against PostgreSQL
(docs/specs/AG-17.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema and every migration.
Each test makes its own synthetic company, so lane positions and batches never mix. One tier 2 lane
(``bill.known_supplier`` for ``document.post_bill``) is installed for the module. An automatic item is written the way
the runner writes one: a posted journal for a document, a ``tier2`` ``live`` action by the Bills agent and its
``executed`` event. Items are dated in the past by setting the agent log's clock (``ledger.datetime``).

One test per rule of the package: the three parts; the draw by the Controls agent, logged with its seed; the sample
rate never below the platform floor; every email item in a lane's first 50 live items picked; marking fine or flagged
and closing; a flag making a tier 3 reversal only a local admin approves, and putting the lane on full review for 20
items; two reversals in 30 days pausing the lane; an overdue batch stopping tier 2; period sign-off blocked while a
batch in the period is open. And the routes, with a Super Admin refused.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import math
import os
import queue
import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations
from services.agents import batches, ledger, policy, policy_store, runner
from services.agents import lanes as lane_registry
from services.agents.facts import batches as facts
from services.agents.lanes import Lane
from services.agents.principals import agent_actor, ensure_agent_users
from services.close import service as close_service
from tests.integration.lane_evidence import proven

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
LANE = "bill.known_supplier"
TEST_LANES = lane_registry.build([Lane(LANE, "document.post_bill", "tier2", facts=("period_open",), limit="amount",
                                       description="AG-17 test lane")], {"document.post_bill": "ledger"})
BILL = type("Bill", (), {"name": "document.post_bill", "effect_class": "ledger"})()
OCTOBER = "2026-10"


def at(day: int, hour: int = 2, month: int = 10) -> datetime:
    """A moment in 2026 (UTC); 02:00 UTC is 10:00 the same day in Kuala Lumpur."""
    return datetime(2026, month, day, hour, tzinfo=UTC)


# ------------------------------------------------------------------------------------------------ the clock

class _ClockType(type):
    def __instancecheck__(cls, value):  # ledger.canonical still recognises a real datetime
        return isinstance(value, datetime)


class Clock(metaclass=_ClockType):
    """Stands in for ``datetime`` inside services/agents/ledger.py, so an event can be dated in the past."""
    at: datetime | None = None

    @classmethod
    def now(cls, tz=None):
        return cls.at if cls.at is not None else datetime.now(tz)


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(ledger, "datetime", Clock)
    yield Clock
    Clock.at = None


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


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _new_database("ag17_batch_") as target:
        patch = pytest.MonkeyPatch()
        for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                           "AUTH_SECRET": "synthetic-auth-secret-for-ag17-batch-tests",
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
                super_admin = dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,
                    must_change_password) VALUES (NULL,'AG-17 Super Admin','super.ag17@example.test','super_admin',
                    'active',false) RETURNING *""").fetchone())
                today = db.execute("SELECT (now() AT TIME ZONE 'Asia/Kuala_Lumpur')::date AS d").fetchone()["d"]
            client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
            yield {"connect": connect, "client": client, "super_admin": super_admin, "today": today}
        finally:
            patch.undo()
            _close_idle_connections()


def _months(today: date) -> set[tuple[int, int]]:
    found = {(2026, 10)}
    for back in range(45):
        day = today - timedelta(days=back)
        found.add((day.year, day.month))
    return found


@pytest.fixture
def company(world):
    marker = f"ag17-{uuid.uuid4().hex[:8]}"
    with world["connect"]() as db:
        tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
            VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
        people = {key: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
            VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
            (tenant["id"], f"{marker} {key}", f"{key}.{marker}@example.test", role)).fetchone())
            for key, role in (("admin", "local_admin"), ("accountant", "accountant"))}
        for year, month in sorted(_months(world["today"])):
            end = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1))
            db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
                VALUES (%s,%s,%s,%s,'open')""", (tenant["id"], f"{year}-{month:02d}", date(year, month, 1), end))
        accounts = {key: db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,%s,%s,%s) RETURNING id""", (tenant["id"], code, name, kind)).fetchone()["id"]
            for key, code, name, kind in (("expense", "6100", "Office supplies", "expense"),
                                          ("payable", "2100", "Trade payables", "liability"))}
        agents = ensure_agent_users(db, tenant["id"])
    return {"id": tenant["id"], "people": people, "accounts": accounts, "agents": agents, "marker": marker}


def _person(company, key):
    return {**company["people"][key], "tenant_id": company["id"]}


def _items(world, company, clock, when: datetime, count=1, *, amount="100.00", channel="upload",
           supplier="Ace Supplies Sdn Bhd") -> list[dict]:
    """Automatic bill postings, written as the runner writes them, executed at ``when`` (one second apart)."""
    made = []
    with world["connect"]() as db:
        agent = agent_actor(db, company["id"], "bills")
        for n in range(count):
            moment = when + timedelta(seconds=n)
            clock.at = moment
            marker = uuid.uuid4().hex
            local_day = (moment + timedelta(hours=8)).date()
            doc = db.execute("""INSERT INTO documents(document_code,tenant_id,owner_id,original_filename,kind,category,
                    storage_path,mime_type,file_size_bytes,file_hash_sha256,source_channel,status)
                VALUES (%s,%s,%s,'bill.pdf','bill','accounts_payable',%s,'application/pdf',1000,%s,%s,'completed')
                RETURNING id""", (f"AG17-{marker[:12]}", company["id"], company["people"]["admin"]["id"],
                                  f"synthetic/{marker}.pdf", marker * 2, channel)).fetchone()["id"]
            admin = company["people"]["admin"]["id"]
            submission = db.execute("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,
                content_revision) VALUES (%s,%s,%s,'submitted',1) RETURNING id""",
                                    (doc, company["id"], admin)).fetchone()["id"]
            db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,
                approved_content_revision) VALUES (%s,%s,%s,%s,'approved',1)""", (submission, doc, company["id"], admin))
            db.execute("""INSERT INTO standardised_records(record_code,document_id,tenant_id,category,supplier_name,
                    total_amount,snapshot) VALUES (%s,%s,%s,'accounts_payable',%s,%s,'{}'::jsonb)""",
                       (f"REC-{marker[:12]}", doc, company["id"], supplier, amount))
            period = db.execute("""SELECT id FROM accounting_periods WHERE tenant_id=%s AND %s BETWEEN starts_on
                                   AND ends_on""", (company["id"], local_day)).fetchone()["id"]
            journal = db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,
                    source_id,journal_date,description,posted_by,status,posted_at)
                VALUES (%s,%s,%s,'document',%s,%s,'AG-17 synthetic bill',%s,'posted',now()) RETURNING id""",
                                 (company["id"], period, f"ag17:{marker}", doc, local_day, agent["id"])).fetchone()["id"]
            for number, (account, debit, credit) in enumerate(((company["accounts"]["expense"], amount, 0),
                                                               (company["accounts"]["payable"], 0, amount)), 1):
                db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,description,debit,
                        credit) VALUES (%s,%s,%s,%s,'AG-17 line',%s,%s)""",
                           (company["id"], journal, account, number, debit, credit))
            action = ledger.append_action(db, agent, action="document.post_bill", effect_class="ledger", tier="tier2",
                                          mode="live", subject=("document", str(doc)),
                                          arguments={"documentId": str(doc)}, lane=LANE, reasons=[f"lane:{LANE}"])
            ledger.append_event(db, agent, action_id=action["id"], event_type="executed",
                                detail={"result": {"documentId": str(doc), "journalId": str(journal)}})
            made.append({"actionId": str(action["id"]), "journalId": str(journal), "documentId": str(doc)})
    clock.at = None
    return made


def _prepare(world, company, when: datetime | None = None, **kwargs) -> list[dict]:
    with world["connect"]() as db:
        return batches.prepare(db, company["id"], at=when, **kwargs)


def _batch(world, company, day: date) -> dict:
    with world["connect"]() as db:
        return dict(db.execute("SELECT * FROM agent_review_batches WHERE tenant_id=%s AND batch_date=%s",
                               (company["id"], day)).fetchone())


def _mark_all(world, company, batch_id, person_key="accountant", verdict="fine"):
    with world["connect"]() as db:
        view = batches.view(db, company["id"], batch_id)
        for entry in view["picked"] + view["sample"]:
            if not entry["verdict"]:
                batches.mark(db, _person(company, person_key), company["id"], batch_id, entry["actionId"], verdict,
                             "checked" if verdict == "flagged" else None)


# ------------------------------------------------------------------------------------------------ the batch

def test_the_batch_has_three_parts_and_the_random_draw_is_made_by_the_controls_agent_and_logged(world, company, clock):
    made = _items(world, company, clock, at(13), 30)
    prepared = _prepare(world, company, at(14))
    assert [row["batch_date"] for row in prepared] == [date(2026, 10, 13)]
    assert _prepare(world, company, at(14)) == []  # a day's batch is made once

    batch = _batch(world, company, date(2026, 10, 13))
    counts = batch["counts"]
    # The first 5 of the supplier are picked; the other 25 are in the lane's first 50 items: 1 in 5, so 5 drawn.
    assert (counts["posted"], counts["risk"], counts["random"], counts["rest"]) == (30, 5, 5, 20)
    assert counts["draw"] == [{"lane": LANE, "newLane": True, "oneIn": 5, "items": 25, "drawn": 5,
                               "platformFloorOneIn": 10}]
    assert counts["drawnBy"] == "controls" and counts["selectedOverPosted"] == round(10 / 30, 4)
    assert len(batch["draw_seed"]) == 32 and batch["status"] == "open"
    assert {entry["actionId"] for entry in batch["selection"]} == {item["actionId"] for item in made}

    with world["connect"]() as db:
        controls = agent_actor(db, company["id"], "controls")
        sampled = db.execute("""SELECT action_id::text, actor_id, actor_role, detail FROM agent_action_events
                                WHERE tenant_id=%s AND event_type='sampled' ORDER BY seq""",
                             (company["id"],)).fetchall()
        audit = db.execute("""SELECT user_id, role, details FROM audit_logs WHERE tenant_id=%s
                              AND action='agent_batch.prepared'""", (company["id"],)).fetchall()
        view = batches.view(db, company["id"], batch["id"])
        history = [i for i in facts.history(db, company["id"], at(14)) if i.day == date(2026, 10, 13)]
    assert len(sampled) == 10 and {(row["actor_id"], row["actor_role"]) for row in sampled} == {(controls["id"], "agent")}
    drawn = [row for row in sampled if row["detail"]["part"] == "random"]
    assert len(drawn) == 5 and {(row["detail"]["seed"], row["detail"]["oneIn"]) for row in drawn} == {
        (batch["draw_seed"], 5)}
    assert [(row["user_id"], row["role"]) for row in audit] == [(controls["id"], "agent")]
    assert audit[0]["details"] and batch["draw_seed"] in audit[0]["details"]
    # The recorded seed reproduces the draw.
    rest = [i for i in history if i.party_position > facts.FIRST_PARTY_ITEMS]
    again = batches.draw(rest, 5, batch["draw_seed"], f"{LANE}:new:5")
    assert sorted(i.action_id for i in again) == sorted(row["action_id"] for row in drawn)
    # Part 3: one collapsed list with totals.
    assert (len(view["picked"]), len(view["sample"]), view["notSelected"]["items"]) == (5, 5, 20)
    assert view["notSelected"]["value"] == "2000.00" and view["toMark"] == 10


def test_the_sample_rate_never_goes_below_the_platform_floor(world, company, clock, monkeypatch):
    real = policy_store.snapshot

    def loose(db, tenant_id, at=None):  # a company figure looser than the floor, and a short new period
        snap = real(db, tenant_id, at)
        return {**snap, "settings": {**snap["settings"], "sampleOneIn": 40, "newLaneItems": 5}}

    monkeypatch.setattr(policy_store, "snapshot", loose)
    _items(world, company, clock, at(13), 30)
    _prepare(world, company, at(14))
    counts = _batch(world, company, date(2026, 10, 13))["counts"]
    assert counts["draw"] == [{"lane": LANE, "newLane": False, "oneIn": 10, "items": 25, "drawn": 3,
                               "platformFloorOneIn": 10}]
    assert counts["random"] == math.ceil(25 / 10)


def test_every_email_item_in_the_lanes_first_50_live_items_is_picked(world, company, clock):
    _items(world, company, clock, at(12), 48)
    late = _items(world, company, clock, at(13), 3, channel="email") + _items(world, company, clock, at(13, 3), 1)
    _prepare(world, company, at(14))
    selection = {e["actionId"]: e for e in _batch(world, company, date(2026, 10, 13))["selection"]}
    rules = [selection[item["actionId"]]["rules"] for item in late]
    assert [facts.EMAIL_WHILE_NEW in found for found in rules] == [True, True, False, False]  # items 49, 50 | 51, 52
    assert [selection[item["actionId"]]["sourceChannel"] for item in late] == ["email", "email", "email", "upload"]
    assert [selection[item["actionId"]]["lanePosition"] for item in late] == [49, 50, 51, 52]
    assert selection[late[0]["actionId"]]["part"] == "risk"


def test_a_reviewer_marks_each_item_fine_or_flagged_and_closes_the_batch(world, company, clock):
    _items(world, company, clock, at(13), 6)
    _prepare(world, company, at(14))
    batch = _batch(world, company, date(2026, 10, 13))
    entries = [e for e in batch["selection"] if e["part"] != "rest"]
    accountant = _person(company, "accountant")
    with world["connect"]() as db:
        with pytest.raises(batches.BatchRefusal) as refused:
            batches.close(db, accountant, company["id"], batch["id"])
        assert refused.value.code == "AGENT_BATCH_UNMARKED"
        with pytest.raises(batches.BatchRefusal) as refused:
            batches.mark(db, accountant, company["id"], batch["id"], entries[0]["actionId"], "flagged", " ")
        assert refused.value.code == "AGENT_BATCH_REASON_REQUIRED"
        with pytest.raises(batches.BatchRefusal) as refused:
            batches.mark(db, {**agent_actor(db, company["id"], "controls"), "tenant_id": company["id"]},
                         company["id"], batch["id"], entries[0]["actionId"], "fine")
        assert refused.value.code == "AGENT_BATCH_ROLE"
    _mark_all(world, company, batch["id"])
    with world["connect"]() as db:
        closed = batches.close(db, accountant, company["id"], batch["id"])
        reviewed = db.execute("""SELECT count(*) AS n FROM agent_action_events WHERE tenant_id=%s
                                 AND event_type='reviewed' AND actor_id=%s""",
                              (company["id"], accountant["id"])).fetchone()["n"]
        with pytest.raises(batches.BatchRefusal) as refused:
            batches.mark(db, accountant, company["id"], batch["id"], entries[0]["actionId"], "flagged", "late")
        assert refused.value.code == "AGENT_BATCH_CLOSED"
    assert closed["status"] == "closed" and closed["closedBy"] == str(accountant["id"])
    assert closed["counts"]["fine"] == len(entries) == reviewed
    assert isinstance(closed["counts"]["reviewSeconds"], int) and closed["counts"]["reviewSeconds"] >= 0


def test_a_flag_makes_a_tier_3_reversal_only_a_local_admin_approves_and_puts_the_lane_on_full_review(
        world, company, clock):
    made = _items(world, company, clock, at(13), 6)
    _prepare(world, company, at(14))
    batch = _batch(world, company, date(2026, 10, 13))
    flagged = next(e for e in batch["selection"] if e["part"] == "risk")
    clock.at = at(14, 3)  # the flag is written the next morning
    with world["connect"]() as db:
        marked = batches.mark(db, _person(company, "accountant"), company["id"], batch["id"], flagged["actionId"],
                              "flagged", "Wrong supplier on this bill")
    clock.at = None
    request_id = marked["item"]["reversalActionId"]
    with world["connect"]() as db:
        row, _events = runner.load(db, company["id"], request_id)
        controls = agent_actor(db, company["id"], "controls")
        lane_state = db.execute("SELECT * FROM agent_lane_state WHERE tenant_id=%s AND lane=%s",
                                (company["id"], LANE)).fetchone()
    assert (row["action"], row["tier"], row["actor_id"], row["actor_role"]) == (
        "journal.reverse", "tier3", controls["id"], "agent")
    assert row["arguments"]["journalId"] == flagged["journalId"] and row["arguments"]["flaggedActionId"] == flagged[
        "actionId"]
    assert lane_state["full_review_remaining"] == batches.FULL_REVIEW_ITEMS == 20

    with world["connect"]() as db, pytest.raises(runner.RunnerRefusal) as refused:
        runner.decide(db, _person(company, "accountant"), request_id, "approved")
    assert refused.value.code == "AGENT_ACTION_ROLE"
    with world["connect"]() as db:
        outcome = runner.decide(db, _person(company, "admin"), request_id, "approved")
        original = db.execute("SELECT status FROM journal_headers WHERE id=%s", (flagged["journalId"],)).fetchone()
        reversal = db.execute("""SELECT posted_by, source_type FROM journal_headers WHERE reversed_journal_id=%s""",
                              (flagged["journalId"],)).fetchone()
        undone = db.execute("""SELECT actor_id FROM agent_action_events WHERE action_id=%s AND event_type='undone'""",
                            (flagged["actionId"],)).fetchall()
    assert outcome.status == "executed" and outcome.result["lanePaused"] is False
    assert original["status"] == "reversed" and reversal["source_type"] == "reversal"
    assert reversal["posted_by"] == company["people"]["admin"]["id"]  # run as the approving admin
    assert [r["actor_id"] for r in undone] == [company["people"]["admin"]["id"]]
    assert flagged["actionId"] in {m["actionId"] for m in made}

    # The lane's next 20 items, after the flag, are all picked; the 21st and later go back to the normal rules.
    later = _items(world, company, clock, at(15), 25)
    _prepare(world, company, at(16))
    selection = {e["actionId"]: e for e in _batch(world, company, date(2026, 10, 15))["selection"]}
    on_review = [facts.FULL_REVIEW in selection[item["actionId"]]["rules"] for item in later]
    assert on_review == [True] * 20 + [False] * 5
    with world["connect"]() as db:
        remaining = db.execute("SELECT full_review_remaining FROM agent_lane_state WHERE tenant_id=%s AND lane=%s",
                               (company["id"], LANE)).fetchone()["full_review_remaining"]
    assert remaining == 0


def test_two_reversals_in_30_days_pause_the_lane(world, company, clock):
    _items(world, company, clock, at(13), 8)
    _prepare(world, company, at(14))
    batch = _batch(world, company, date(2026, 10, 13))
    picked = [e for e in batch["selection"] if e["part"] == "risk"][:2]
    results = []
    for entry in picked:
        with world["connect"]() as db:
            marked = batches.mark(db, _person(company, "accountant"), company["id"], batch["id"], entry["actionId"],
                                  "flagged", "Posted to the wrong account")
        with world["connect"]() as db:
            results.append(runner.decide(db, _person(company, "admin"), marked["item"]["reversalActionId"],
                                         "approved").result)
    assert [r["lanePaused"] for r in results] == [False, True]
    with world["connect"]() as db:
        controls = agent_actor(db, company["id"], "controls")
        state = db.execute("SELECT * FROM agent_lane_state WHERE tenant_id=%s AND lane=%s",
                           (company["id"], LANE)).fetchone()
        audit = db.execute("""SELECT user_id, role, resource FROM audit_logs WHERE tenant_id=%s
                              AND action='agent_policy.paused'""", (company["id"],)).fetchall()
        stopped = policy_store.stops(db, company["id"])
        assert batches.pause_after_reversals(db, company["id"]) == []  # already paused: no second pause
    assert state["paused"] and state["paused_by"] == controls["id"]
    assert state["paused_reason"] == batches.REVERSAL_PAUSE_REASON
    assert [(r["user_id"], r["role"], r["resource"]) for r in audit] == [
        (controls["id"], "agent", f"agent_lane_state:{LANE}")]
    assert LANE in stopped["lanes"]


# ------------------------------------------------------------------------------------------------ the noon rule (AG-26)

MINUTE = timedelta(minutes=1)


def _noon(day: date) -> datetime:
    """12:00 in Kuala Lumpur on ``day``."""
    return datetime(day.year, day.month, day.day, 4, tzinfo=UTC)


def _state(world, company, when) -> dict:
    with world["connect"]() as db:
        return policy_store.batch_state(db, company["id"], 2, when)


def test_a_day_with_no_batch_is_missing_from_noon_the_next_day(world, company, clock):
    day = world["today"]
    noon = _noon(day + timedelta(days=1))
    _items(world, company, clock, _noon(day), 1)
    assert _state(world, company, _noon(day) + timedelta(hours=2))["unreviewedDays"] == []  # the day itself
    before = _state(world, company, noon - MINUTE)
    assert before["missing"] is False and before["unreviewedDays"] == [day.isoformat()]  # listed from midnight
    assert _state(world, company, noon)["missing"] is True
    assert _state(world, company, noon + timedelta(hours=13))["missing"] is True  # the hour matters on that day only


def test_an_older_day_with_no_batch_is_missing_at_any_hour(world, company, clock):
    day = world["today"]
    older = day - timedelta(days=3)
    _items(world, company, clock, _noon(older), 1)
    _items(world, company, clock, _noon(day), 1)
    morning = _noon(day + timedelta(days=1)) - timedelta(hours=11)
    assert _state(world, company, morning)["missing"] is True
    _prepare(world, company, _noon(older + timedelta(days=1)))
    state = _state(world, company, morning)
    assert (state["missing"], state["unreviewedDays"]) == (False, [older.isoformat(), day.isoformat()])


def test_an_open_batch_is_overdue_on_the_same_day_and_hour_as_before(world, company, clock):
    day = world["today"]
    _items(world, company, clock, _noon(day), 1)
    _prepare(world, company, _noon(day + timedelta(days=1)))
    lapse = next(found for found in (day + timedelta(days=n) for n in range(1, 9))
                 if policy_store.working_days_after(day, found) == 2)
    midnight = _noon(lapse) - timedelta(hours=12)
    assert _state(world, company, midnight - MINUTE)["overdue"] is False
    assert _state(world, company, midnight) == {"missing": False, "overdue": True, "today": lapse.isoformat(),
                                                "unreviewedDays": [day.isoformat()]}


def test_deciding_running_and_switching_on_follow_the_noon_rule(world, company, clock, monkeypatch):
    day, admin = world["today"], _person(company, "admin")
    noon = _noon(day + timedelta(days=1))
    inputs = {"amount": "250.00", "date": day.isoformat(), "currency": "MYR", "agent_key": "bills"}

    def switch(mode):
        with world["connect"]() as db, proven():
            figures = policy.lane_figures(TEST_LANES[LANE], policy_store.snapshot(db, company["id"])["settings"])
            policy_store.set_lane(db, admin, company["id"], LANE, mode, confirm=figures if mode == "live" else None)

    def reasons(when):
        with world["connect"]() as db:
            decided = policy_store.evaluate(db, company["id"], BILL, inputs, at=when)
        monkeypatch.setattr(policy_store, "_clock", lambda _db: when)
        with world["connect"]() as db:
            return decided.tier, policy_store.stopped(db, company["id"], agent_key="bills", lane=LANE)

    _items(world, company, clock, _noon(day), 1)
    monkeypatch.setattr(policy_store, "_clock", lambda _db: noon - MINUTE)
    switch("live")
    assert reasons(noon - MINUTE) == ("tier2", ())
    assert reasons(noon) == ("tier3", (policy.STOP_BATCH_MISSING,))
    switch("off")
    with pytest.raises(policy_store.PolicyRefusal) as refused:
        switch("live")
    assert (refused.value.code, refused.value.why) == ("AGENT_POLICY_BATCH_OVERDUE", "batch_missing")


def test_an_overdue_batch_pauses_tier_2(world, company, clock):
    today = world["today"]
    with world["connect"]() as db, proven():
        settings = policy_store.snapshot(db, company["id"])["settings"]
        policy_store.set_lane(db, _person(company, "admin"), company["id"], LANE, "live",
                              confirm=policy.lane_figures(TEST_LANES[LANE], settings))
    inputs = {"amount": "250.00", "date": today.isoformat(), "currency": "MYR", "agent_key": "bills"}

    def evaluate(at=None):
        with world["connect"]() as db:
            return policy_store.evaluate(db, company["id"], BILL, inputs, at=at)

    assert evaluate().tier == "tier2"
    yesterday = datetime.combine(today - timedelta(days=1), datetime.min.time(), UTC) + timedelta(hours=2)
    _items(world, company, clock, yesterday, 2)
    afternoon = max(_noon(today), datetime.now(UTC))  # not before this test's platform policy took effect
    assert evaluate(afternoon).reasons == ("stop:batch_missing",)  # items, no batch: from noon the next day (AG-26)
    _prepare(world, company)
    assert evaluate().tier == "tier2"  # open, within the lapse of 2 working days

    old = yesterday - timedelta(days=9)  # at least 2 working days before today
    _items(world, company, clock, old, 2)
    _prepare(world, company)
    decision = evaluate()
    assert (decision.tier, decision.reasons) == ("tier3", ("stop:batch_overdue",))

    batch = _batch(world, company, (old + timedelta(hours=8)).date())
    _mark_all(world, company, batch["id"])
    with world["connect"]() as db:
        batches.close(db, _person(company, "accountant"), company["id"], batch["id"])
    assert evaluate().tier == "tier2"


def test_period_sign_off_is_blocked_while_a_batch_in_the_period_is_open(world, company, clock):
    admin = _person(company, "admin")

    def agent_check():
        with world["connect"]() as db:
            close = close_service.build_close(db, admin, OCTOBER, today=date(2026, 11, 5))
        return next((c for c in close["checks"] if c["key"] == "agent_postings_reviewed"), None)

    assert agent_check() is None  # no agent posting in the period: the nine checks stay nine
    _items(world, company, clock, at(13), 3, amount="120.00")
    missing = agent_check()
    assert missing["status"] == "fail" and missing["blocking"] and "no batch" in missing["detail"]
    _prepare(world, company, at(14))
    still_open = agent_check()
    assert still_open["status"] == "fail" and "is open" in still_open["detail"]
    assert still_open["evidence"] == [
        {"label": "2100 Trade payables", "value": "debit RM 0.00 · credit RM 360.00", "href": None},
        {"label": "6100 Office supplies", "value": "debit RM 360.00 · credit RM 0.00", "href": None}]
    with world["connect"]() as db, pytest.raises(HTTPException) as refused:
        close_service.sign_off(db, admin, OCTOBER, None, today=date(2026, 11, 5))
    assert refused.value.status_code == 409 and "agent_postings_reviewed" in refused.value.detail["failing"]

    batch = _batch(world, company, date(2026, 10, 13))
    _mark_all(world, company, batch["id"])
    with world["connect"]() as db:
        batches.close(db, _person(company, "accountant"), company["id"], batch["id"])
    assert agent_check()["status"] == "pass"
    with world["connect"]() as db:  # the batch closed, nothing else blocks this synthetic month: it signs off
        close_service.sign_off(db, admin, OCTOBER, None, today=date(2026, 11, 5))
        status = db.execute("SELECT status FROM accounting_periods WHERE tenant_id=%s AND period_code=%s",
                            (company["id"], OCTOBER)).fetchone()["status"]
    assert status == "closed"


# ------------------------------------------------------------------------------------------------ the routes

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


def test_the_routes_prepare_show_mark_and_close_a_batch(world, company, clock):
    yesterday = datetime.combine(world["today"] - timedelta(days=1), datetime.min.time(), UTC) + timedelta(hours=2)
    _items(world, company, clock, yesterday, 6)
    accountant, admin = company["people"]["accountant"]["id"], company["people"]["admin"]["id"]

    prepared = _call(world, "POST", "/api/agents/batches/prepare", accountant)
    assert prepared.status_code == 200, prepared.text
    batch_id = prepared.json()["prepared"][0]["id"]
    listed = _call(world, "GET", "/api/agents/batches", admin).json()
    assert [b["id"] for b in listed["items"]] == [batch_id] and listed["missing"] is False
    view = _call(world, "GET", f"/api/agents/batches/{batch_id}", accountant).json()
    selected = view["picked"] + view["sample"]
    assert len(selected) == 6 and view["notSelected"]["items"] == 0

    early = _call(world, "POST", f"/api/agents/batches/{batch_id}/close", accountant)
    assert early.status_code == 409 and early.json()["detail"]["code"] == "AGENT_BATCH_UNMARKED"
    no_reason = _call(world, "POST", f"/api/agents/batches/{batch_id}/items/{selected[0]['actionId']}", accountant,
                      json={"decision": "flagged"})
    assert no_reason.status_code == 422 and no_reason.json()["detail"]["code"] == "AGENT_BATCH_REASON_REQUIRED"
    for entry in selected[:-1]:
        answer = _call(world, "POST", f"/api/agents/batches/{batch_id}/items/{entry['actionId']}", accountant,
                       json={"decision": "fine"})
        assert answer.status_code == 200, answer.text
    flag = _call(world, "POST", f"/api/agents/batches/{batch_id}/items/{selected[-1]['actionId']}", admin,
                 json={"decision": "flagged", "reason": "Duplicate of an earlier bill"})
    assert flag.status_code == 200 and flag.json()["item"]["reversalActionId"]
    closed = _call(world, "POST", f"/api/agents/batches/{batch_id}/close", accountant)
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    assert closed.json()["counts"]["flagged"] == 1 and closed.json()["counts"]["fine"] == 5

    other = _call(world, "GET", f"/api/agents/batches/{uuid.uuid4()}", accountant)
    assert other.status_code == 404 and other.json()["detail"]["code"] == "AGENT_BATCH_NOT_FOUND"


def test_a_super_admin_is_refused_with_or_without_a_support_session(world, company):
    super_admin = world["super_admin"]
    with world["connect"]() as db:
        support = db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at)
            VALUES (%s,%s,'AG-17 test',now()+interval '1 hour') RETURNING id""",
                             (super_admin["id"], company["id"])).fetchone()["id"]
    for session in (None, support):
        answer = _call(world, "GET", "/api/agents/batches", super_admin["id"], support=session)
        assert answer.status_code == 403
        assert answer.json()["detail"]["code"] in {"SUPER_ADMIN_NOT_ALLOWED", "SUPPORT_SESSION_REQUIRED"}
        assert answer.headers.get("X-Request-ID") or answer.json()["detail"].get("requestId")
