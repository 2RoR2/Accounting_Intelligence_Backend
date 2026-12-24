"""AG-32: the workload report against PostgreSQL (docs/specs/AG-32.md). Synthetic data only.

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema and every migration.

- ``company``: a small set built row by row, so every figure has a hand count (written beside the seed).
- the KNT demo books: the report's items and steps equal AG-02's own count, apart from the one-request rule.
- the daily job through the real queue, the company's stop switch, the route, its roles and company isolation.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import hashlib
import threading
import importlib.util
import os
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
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
from services.agents import dispatcher, ledger, policy, policy_store
from services.agents.jobs import workload
from services.agents.principals import agent_actor, ensure_agent_users

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("opportunity_report", ROOT / "scripts/agents/opportunity_report.py")
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)

START = datetime(2026, 10, 5, 2, tzinfo=UTC)


def at(minutes: int) -> datetime:
    return START + timedelta(minutes=minutes)


@contextmanager
def _database(tmp_path_factory, prefix):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = prefix + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {"DATABASE_URL": target, "APP_ENV": "development", "S3_BUCKET": "", "DB_POOL_SIZE": "0",
                       "AUTH_SECRET": "synthetic-auth-secret-for-ag32-workload-tests",
                       "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
        patch.setenv(key, value)
    patch.delenv("QUEUE_TENANT_ID", raising=False)

    def connect(autocommit=False):
        return psycopg.connect(target, row_factory=dict_row, autocommit=autocommit)

    try:
        with connect() as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        yield target, connect
    finally:
        patch.undo()
        while not app_connection._idle.empty():
            app_connection._idle.get_nowait()[0].close()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with _database(tmp_path_factory, "ag32_workload_") as (_url, connect):
        yield connect


# ------------------------------------------------------------------------------------------------ the seeded set

def _company(db) -> dict:
    marker = f"ag32-{uuid.uuid4().hex[:8]}"
    tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
        VALUES (%s,%s,%s,10) RETURNING id""", (f"{marker} Trading", marker, f"{marker}@example.test")).fetchone()["id"]
    people = {key: dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant, f"{marker} {key}", f"{key}.{marker}@example.test", role)).fetchone())
        for key, role in (("admin", "local_admin"), ("accountant", "accountant"))}
    period = db.execute("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on,status)
        VALUES (%s,'2026-10','2026-10-01','2026-10-31','open') RETURNING id""", (tenant,)).fetchone()["id"]
    ensure_agent_users(db, tenant)
    accounts = [db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
        VALUES (%s,%s,%s,%s) RETURNING id""", (tenant, code, name, kind)).fetchone()["id"]
        for code, name, kind in (("AG32-E", "Synthetic expense", "expense"), ("AG32-P", "Synthetic payable",
                                                                            "liability"))]
    return {"id": tenant, "people": people, "period": period, "marker": marker, "accounts": accounts}


def _audit(db, company, who, action, resource, when, *, role=None, details="{}"):
    person = company["people"].get(who)
    db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details,created_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
               (company["id"], person and person["id"], person["name"] if person else who,
                role or person["role"], action, str(resource), details, when))


def _journal(db, company, source_type, source_id):
    with db.transaction():  # the balance rule is checked at commit, so header and lines go in together
        journal = db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
                journal_date,description,posted_by,status,posted_at)
            VALUES (%s,%s,%s,%s,%s,'2026-10-05','AG-32 synthetic',%s,'posted',now()) RETURNING id""",
                             (company["id"], company["period"], uuid.uuid4().hex, source_type, source_id,
                              company["people"]["admin"]["id"])).fetchone()["id"]
        for number, (account, debit, credit) in enumerate(((company["accounts"][0], 10, 0),
                                                           (company["accounts"][1], 0, 10)), 1):
            db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,debit,credit)
                VALUES (%s,%s,%s,%s,%s,%s)""", (company["id"], journal, account, number, debit, credit))
    return journal


def _document(db, company, kind="bill", *, status="completed", posted=True, excluded=False) -> str:
    marker = uuid.uuid4().hex
    admin = company["people"]["admin"]["id"]
    doc = db.execute("""INSERT INTO documents(document_code,tenant_id,owner_id,original_filename,kind,category,
            storage_path,mime_type,file_size_bytes,file_hash_sha256,status,excluded_at)
        VALUES (%s,%s,%s,'x.pdf',%s,'accounts_payable',%s,'application/pdf',1000,%s,%s,%s) RETURNING id""",
                     (f"AG32-{marker[:12]}", company["id"], admin, kind, f"synthetic/{marker}.pdf", marker * 2, status,
                      START if excluded else None)).fetchone()["id"]
    if posted:
        _journal(db, company, "document", doc)
    return str(doc)


def _correction(db, company, document_id, who, when):
    extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
        VALUES (%s,1,true,'parser_only','{}'::jsonb) RETURNING id""", (document_id,)).fetchone()["id"]
    prediction = db.execute("""INSERT INTO field_predictions(document_id,extraction_id,field_key,field_label,
            extraction_state,current_value) VALUES (%s,%s,'total','Total','resolved','10.00') RETURNING id""",
                            (document_id, extraction)).fetchone()["id"]
    db.execute("""INSERT INTO field_corrections(field_prediction_id,old_value,new_value,corrected_by,corrected_at)
        VALUES (%s,'1.00','10.00',%s,%s)""", (prediction, company["people"][who]["id"], when))


def _line(db, company, batch, row, status) -> str:
    return str(db.execute("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,
            debit_decimal,signed_amount_decimal,direction,currency,fingerprint,status)
        VALUES (%s,%s,%s,'2026-10-05','AG-32 line','70.00','-70.00','money_out','MYR',%s,%s) RETURNING id""",
                          (company["id"], batch, row, hashlib.sha256(uuid.uuid4().bytes).hexdigest(), status)
                          ).fetchone()["id"])


def _agent_ran(db, company, agent_key, action, subject, *, lane=None, mode="live", outcome="executed",
               tier="tier2") -> str:
    agent = agent_actor(db, company["id"], agent_key)
    row = ledger.append_action(db, agent, action=action, effect_class="status", tier=tier, mode=mode, subject=subject,
                               lane=lane)
    if outcome:
        ledger.append_event(db, agent, action_id=row["id"], event_type=outcome)
    return row["id"]


def _person_event(db, company, who, action_id, event_type, detail=None):
    person = {**company["people"][who], "tenant_id": company["id"]}
    ledger.append_event(db, person, action_id=action_id, event_type=event_type, detail=detail)


def _seed(db) -> dict:
    """The hand count. Steps are human steps; bill four is not posted.

    bills: one 0 (lane bill.known_supplier), two 1 (approve-and-post, lane bill.prepare), three 2 (no lane),
    four 2 (unfinished: a type choice and a field correction). A set-aside bill is no item.
    bank lines: one 0 (lane bank.match.unique), two 1 (matched, payment journal waiting: unfinished), three 1
    (ignored), four 0 (untouched: unfinished). The statement import: 1.
    typed: an invoice made ready, 1; a draft quotation, 0.
    """
    company = _company(db)
    one, two, three = (_document(db, company) for _ in range(3))
    four = _document(db, company, status="extracted", posted=False)
    gone = _document(db, company, excluded=True)
    _audit(db, company, "admin", "document.excluded", gone, at(1))

    # Bill one: the agents did everything. An agent audit row, a timer and a batch review add no step.
    _audit(db, company, "Bills agent", "erp.scanned_posted", one, at(2), role="agent")
    _audit(db, company, "accountant", "review.session", one, at(3))
    _agent_ran(db, company, "controls", "document.approve_under_policy", ("document", one),
               lane="bill.known_supplier", tier="tier1")
    posting = _agent_ran(db, company, "bills", "document.post_bill", ("document", one), lane="bill.known_supplier")
    _person_event(db, company, "accountant", posting, "reviewed", {"batchId": "synthetic"})

    # Bill two: the agent submitted; one click by the admin wrote three audit rows.
    _agent_ran(db, company, "bills", "document.submit_for_review", ("document", two), lane="bill.prepare",
               tier="tier1")
    for action in ("document.approved", "document.standardised", "erp.scanned_posted"):
        _audit(db, company, "admin", action, two, at(10))

    # Bill three: two people, two requests. A shadow proposal and a failed run give it no lane.
    _audit(db, company, "accountant", "document.submitted", three, at(20))
    _audit(db, company, "admin", "document.approved", three, at(21))
    _agent_ran(db, company, "bills", "bills.shadow_chain", ("document", three), lane="bill.prepare", mode="shadow",
               outcome=None, tier="tier3")
    _agent_ran(db, company, "bills", "document.submit_for_review", ("document", three), lane="bill.prepare",
               outcome="failed", tier="tier1")

    _audit(db, company, "accountant", "document.kind_chosen", four, at(30))
    _correction(db, company, four, "accountant", at(31))

    batch = db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,row_count,status)
        VALUES (%s,'SYNTHETIC-1',%s,'csv','v1',%s,4,'confirmed') RETURNING id""",
                       (company["id"], hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
                        company["people"]["accountant"]["id"])).fetchone()["id"]
    _audit(db, company, "accountant", "bank.import_confirmed", batch, at(40))
    first, second, third, fourth = (_line(db, company, batch, row, status) for row, status in
                                    ((1, "matched"), (2, "matched"), (3, "ignored"), (4, "imported")))
    _agent_ran(db, company, "bank", "bank.confirm_match", ("bank_transaction", first), lane="bank.match.unique",
               tier="tier1")
    _audit(db, company, "accountant", "bank.match_confirmed", second, at(41))
    db.execute("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,currency,
            source_type,source_id,created_by) VALUES (%s,'AG32-S1','2026-10-05','money_out',70,'MYR','bank_import',
            %s,%s)""", (company["id"], second, company["people"]["accountant"]["id"]))
    # Named only in the details, as the posting routes write it.
    _audit(db, company, "accountant", "bank.line_ignored", "statement", at(42),
           details=f'{{"transactionId": "{third}"}}')

    for kind, number, status in (("invoice", "INV-1", "ready"), ("quotation", "QT-1", "draft")):
        header = db.execute("""INSERT INTO erp_document_headers(tenant_id,document_type,document_number,status)
            VALUES (%s,%s,%s,%s) RETURNING id""", (company["id"], kind, number, status)).fetchone()["id"]
        if status == "ready":
            _audit(db, company, "accountant", "erp.document_ready", header, at(50))
    return {**company, "bills": (one, two, three, four), "lines": (first, second, third, fourth)}


@pytest.fixture
def seeded(world):
    with world() as db:
        return _seed(db)


def _report(world, tenant_id) -> dict:
    with world() as db:
        return workload.build(db, tenant_id)


def _by(rows, key):
    return {row[key]: row for row in rows}


def _short(group):
    """(items, completed, steps over completed, touchless count, one-touch count)."""
    return (group["items"], group["completed"], group["stepsPerItem"]["steps"], group["touchless"]["count"],
            group["oneTouch"]["count"])


def test_the_figures_equal_the_hand_count(world, seeded):
    report = _report(world, seeded["id"])
    types = _by(report["types"], "type")
    assert {name: _short(row) for name, row in types.items()} == {
        "scanned bill": (4, 3, 3, 1, 2),
        "bank line": (4, 2, 1, 1, 2),
        "bank statement import": (1, 1, 1, 0, 1),
        "typed invoice": (1, 1, 1, 0, 1),
        "typed quotation": (1, 0, 0, 0, 0),
    }
    bills = types["scanned bill"]
    assert bills["stepsPerItem"]["mean"] == 1.0 and bills["touchless"] == {"count": 1, "of": 3, "share": 0.3333}
    assert bills["oneTouch"] == {"count": 2, "of": 3, "share": 0.6667}
    assert bills["allItems"] == {"steps": 5, "items": 4, "mean": 1.25}
    assert types["bank line"]["allItems"] == {"steps": 2, "items": 4, "mean": 0.5}
    assert types["typed quotation"]["touchless"] == {"count": 0, "of": 0, "share": None}
    assert {name: _short(row) for name, row in _by(report["lanes"], "lane").items()} == {
        "bill.known_supplier": (1, 1, 0, 1, 1),
        "bill.prepare": (1, 1, 1, 0, 1),
        "bank.match.unique": (1, 1, 0, 1, 1),
    }
    assert report["agentWork"] == "present" and report["reviewedInBatch"] == 1
    assert report["noLane"]["items"] == 8 and report["overall"]["items"] == 11


def test_an_undone_action_gives_no_lane_and_the_undo_is_a_step(world, seeded):
    first = seeded["lines"][0]
    with world() as db:
        action = db.execute("SELECT id FROM agent_actions WHERE tenant_id=%s AND subject_id=%s",
                            (seeded["id"], first)).fetchone()["id"]
        _person_event(db, seeded, "admin", action, "undone")
    report = _report(world, seeded["id"])
    assert "bank.match.unique" not in _by(report["lanes"], "lane")
    assert _by(report["types"], "type")["bank line"]["allItems"]["steps"] == 3


def test_an_approval_in_the_agent_log_and_its_audit_rows_are_one_step(world, seeded):
    bill = seeded["bills"][0]
    before = _by(_report(world, seeded["id"])["types"], "type")["scanned bill"]["allItems"]["steps"]
    with world() as db:  # one transaction, as the approve route: the events carry the app's clock, the row now()
        action = _agent_ran(db, seeded, "bills", "document.approve_and_post", ("document", bill), outcome=None,
                            tier="tier3")
        _person_event(db, seeded, "admin", action, "approved")
        _audit(db, seeded, "admin", "document.approved", bill, datetime.now(UTC))
        _person_event(db, seeded, "admin", action, "executed")
    after = _by(_report(world, seeded["id"])["types"], "type")["scanned bill"]["allItems"]["steps"]
    assert after == before + 1


def test_a_reversed_journal_leaves_the_bill_unfinished(world, seeded):
    with world() as db, db.transaction():  # as the books do it: a reversal journal, then the original is marked
        original = db.execute("SELECT id FROM journal_headers WHERE tenant_id=%s AND source_id=%s",
                              (seeded["id"], seeded["bills"][0])).fetchone()["id"]
        reversal = db.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
                journal_date,description,posted_by,status,posted_at,reversed_journal_id)
            VALUES (%s,%s,%s,'reversal',%s,'2026-10-06','AG-32 reversal',%s,'posted',now(),%s) RETURNING id""",
                              (seeded["id"], seeded["period"], uuid.uuid4().hex, original,
                               seeded["people"]["admin"]["id"], original)).fetchone()["id"]
        for number, (account, debit, credit) in enumerate(((seeded["accounts"][0], 0, 10),
                                                           (seeded["accounts"][1], 10, 0)), 1):
            db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,debit,credit)
                VALUES (%s,%s,%s,%s,%s,%s)""", (seeded["id"], reversal, account, number, debit, credit))
        db.execute("UPDATE journal_headers SET status='reversed' WHERE id=%s", (original,))
    assert _by(_report(world, seeded["id"])["types"], "type")["scanned bill"]["completed"] == 2


def test_another_companys_rows_never_count(world, seeded):
    before = _report(world, seeded["id"])
    with world() as db:
        other = _company(db)
        _audit(db, other, "admin", "document.approved", seeded["bills"][0], at(60))
        _audit(db, other, "admin", "bank.match_many", seeded["lines"][3], at(61),
               details=f'{{"transactionId": "{seeded["lines"][3]}"}}')
        _agent_ran(db, other, "bills", "document.post_bill", ("document", seeded["bills"][2]), lane="bill.prepare")
    after = _report(world, seeded["id"])
    for key in ("overall", "types", "lanes"):
        assert after[key] == before[key]
    assert _report(world, other["id"])["overall"]["items"] == 0


def test_with_no_agent_work_no_lane_figure_is_made_up(world):
    with world() as db:
        company = _company(db)
        bill = _document(db, company)
        _audit(db, company, "admin", "document.approved", bill, at(1))
    report = _report(world, company["id"])
    assert report["agentWork"] == "none" and report["lanes"] == []
    assert report["overall"]["touchless"] == {"count": 0, "of": 1, "share": 0.0}


# ------------------------------------------------------------------------------------------------ the job

def _handlers():
    return {"workload.report": dispatcher.discover()["workload.report"]}


def _snapshots(connect, tenant_id):
    with connect() as db:
        return db.execute("SELECT * FROM agent_workload_reports WHERE tenant_id=%s ORDER BY report_date",
                          (tenant_id,)).fetchall()


def test_the_daily_job_stores_one_snapshot_per_company_day(world, seeded, monkeypatch):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setenv("QUEUE_TENANT_ID", str(seeded["id"]))  # other tests' companies are left alone
    monkeypatch.setattr(workload, "_connect", world)
    with world() as db:
        assert dispatcher.schedule_due(db, _handlers()) == 1
    assert dispatcher.run_one(_handlers(), world)["outcome"] == "succeeded"
    row, = _snapshots(world, seeded["id"])
    assert row["method_version"] == "ag32/1" and row["report"]["overall"]["items"] == 11

    with world() as db:  # the same period is never queued again
        assert dispatcher.schedule_due(db, _handlers()) == 0
    assert workload.run({"tenant_id": seeded["id"]})["saved"] is True  # a second run replaces the day's row
    assert len(_snapshots(world, seeded["id"])) == 1


def test_a_stopped_company_stores_nothing(world, seeded, monkeypatch):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(workload, "_connect", world)
    with world() as db:
        db.execute("""INSERT INTO agent_lane_state(tenant_id,lane,paused,paused_reason,paused_at)
            VALUES (%s,%s,TRUE,'AG-32 test stop',now())""", (seeded["id"], policy.COMPANY_STOP))
    assert workload.run({"tenant_id": seeded["id"]}) == {"saved": False, "skipped": "stopped"}
    assert _snapshots(world, seeded["id"]) == []


# ------------------------------------------------------------------------------------------------ the route

def _client():
    return TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)


def _get(connect, user, path="/api/agents/workload"):
    session_id = str(uuid.uuid4())
    with connect() as db:
        db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
            VALUES (%s,%s,%s,now()+interval '2 hours')""", (session_id, uuid.uuid4().hex, user["id"]))
    token = main.create_access_token(str(user["id"]), session_id)
    return _client().get(path, headers={"Cookie": f"{main.ACCESS}={token}"})


def test_the_route_gives_the_companys_own_figures_and_snapshots(world, seeded):
    with world() as db:
        workload.save(db, seeded["id"], workload.build(db, seeded["id"]))
        other = _company(db)
    response = _get(world, seeded["people"]["accountant"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["overall"]["items"] == 11 and body["agentWork"] == "present"
    assert [row["overall"]["items"] for row in body["snapshots"]] == [11]
    theirs = _get(world, other["people"]["admin"]).json()
    assert theirs["overall"]["items"] == 0 and theirs["snapshots"] == []
    assert _get(world, seeded["people"]["admin"], "/api/agents/workload?days=0").status_code == 422


def test_the_route_refuses_a_super_admin_and_no_sign_in(world):
    with world() as db:
        boss = dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
            VALUES (NULL,'AG-32 Super Admin',%s,'super_admin','active',false) RETURNING *""",
            (f"super.{uuid.uuid4().hex[:8]}@example.test",)).fetchone())
    response = _get(world, boss)
    assert response.status_code == 403 and response.json()["detail"]["code"] == "SUPER_ADMIN_NOT_ALLOWED"
    assert _client().get("/api/agents/workload").status_code == 401


# ------------------------------------------------------------------------------------------------ against AG-02

def test_on_the_knt_books_the_count_is_ag02s(tmp_path_factory):
    with _database(tmp_path_factory, "ag32_knt_") as (url, connect):
        from services.admin.knt_reset import reset
        from services.admin.knt_seed import locked_database

        with locked_database() as locked:
            reset(locked, tmp_path_factory.mktemp("pack"), "FixtureDemo!2026")
        company = next(row for row in baseline.database_report(url)["companies"] if row["code"] == "KNT")
        theirs = company["steps_per_item"]
        with connect() as db:
            tenant = db.execute("SELECT id FROM tenants WHERE tenant_code='KNT'").fetchone()["id"]
            ours = _by(workload.build(db, tenant)["types"], "type")
    assert {name: row["items"] for name, row in ours.items()} == {name: row["items"] for name, row in theirs.items()}
    assert {name: row["allItems"]["steps"] for name, row in ours.items()} == {
        name: row["steps"] for name, row in theirs.items()}


def test_a_stop_that_lands_while_the_job_waits_is_seen(world, seeded, monkeypatch):
    """The job waits for the stop lock; its figures must not come from a snapshot taken before the stop."""
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(workload, "_connect", world)
    results = []
    worker = threading.Thread(target=lambda: results.append(workload.run({"tenant_id": seeded["id"]})))
    with world() as db:
        policy_store._stop_lock(db, seeded["id"], shared=False)  # a stop in progress
        db.execute("""INSERT INTO agent_lane_state(tenant_id,lane,paused,paused_reason,paused_at)
            VALUES (%s,%s,TRUE,'race test',now())""", (seeded["id"], policy.COMPANY_STOP))
        worker.start()
        worker.join(2)
        assert worker.is_alive()  # waiting for the stop
    worker.join(30)
    assert results == [{"saved": False, "skipped": "stopped"}]
    assert _snapshots(world, seeded["id"]) == []


def test_the_workload_report_counts_people_only(world):
    """AG-03 gave agents their own audit rows: they are not a reviewer's work (FIXES-17B)."""
    from services.routes.reporting import workload as report

    with world() as db:
        company = _company(db)
        document = _document(db, company)
        _audit(db, company, "accountant", "document.approved", document, at(1))
        agent = ensure_agent_users(db, company["id"])["bills"]
        before = report.metrics(report.collect(db, company["id"])[1])["touchTotals"]
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,'Bills agent','agent','document.approved',%s,'{}')""", (company["id"], agent["id"], document))
        company["people"]["agent"] = agent
        _correction(db, company, document, "agent", at(2))
        docs = report.collect(db, company["id"])[1]
    assert report.metrics(docs)["touchTotals"] == before == {"fieldEdits": 0, "lineItemChanges": 0,
                                                              "typeChoices": 0, "decisions": 1}
    assert docs[0]["correctedFields"] == []
