"""EVD-01 on a real PostgreSQL: the snapshot, the stored rows, who may fetch them, and the agent log."""
from __future__ import annotations

import hashlib
import os
import queue
import socket
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date
from decimal import Decimal as D
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/unit/evidence"))
sys.path.insert(0, str(ROOT / "evaluation/spikes/spk01_evidence_pack"))

from evidence_reading import Evaluator, page_rows
from evidence_sample import picture
from scale_seed import seed_scale

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations, check_runtime_schema
from services.admin import knt_reset
from services.agents import ledger
from services.agents.principals import agent_actor, ensure_agent_users
from services.evidence import pack
from services.routes.reporting import report_pack

pytestmark = pytest.mark.runtime_defaults
SCHEMA = ROOT / "database/PostgreSQL Database schema.sql"
MIGRATIONS = ROOT / "database/migrations"
MIGRATION = MIGRATIONS / "20261224_evidence_packs.sql"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
URL = "/api/agents/evidence-packs"
START, END = date(2026, 11, 1), date(2026, 11, 30)
REF = "SYN-EVD-001"


# ------------------------------------------------------------------------------------------------ fixtures

@pytest.fixture(scope="module")
def world(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = "evd01_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch, store = pytest.MonkeyPatch(), tmp_path_factory.mktemp("objects")
    for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "", "DOCUMENT_STORAGE_PATH": str(store),
                       "AUTH_SECRET": "synthetic-auth-secret-for-evidence-pack-tests"}.items():
        patch.setenv(key, value)

    @contextmanager
    def connect(autocommit=False):
        with psycopg.connect(target, row_factory=dict_row, autocommit=autocommit) as db:
            yield db

    try:
        with connect() as db:
            apply_migrations(db, SCHEMA, MIGRATIONS)
        with connect() as db:
            super_admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (NULL,'EVD Super Admin','super.evd01@example.test','super_admin','active',false)
                RETURNING *""").fetchone()
        yield {"connect": connect, "store": store, "super_admin": super_admin,
               "client": TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)}
    finally:
        patch.undo()
        while True:
            try:
                app_connection._idle.get_nowait()[0].close()
            except queue.Empty:
                break
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


class Company:
    """One synthetic company with November's bank month.

    Opening 1,000.00. Lines: -120.10 (settlement of a scanned bill), -65.20 (not in the books), 300.00 twice on one day
    (two equal journals), 50.00 at the cut-off. Closing 1,464.70. Books: 1,000.00 -120.10 +300 +300 +50 and an
    unpresented -400.00 posted from a second scanned document, plus a reversed pair: 1,129.90.
    """

    def __init__(self, world):
        self.world, self.connect = world, world["connect"]
        marker = self.marker = "evd" + uuid.uuid4().hex[:8]
        with self.connect() as db:
            self.db = db
            self.id = self.one("INSERT INTO tenants(name,registration_number,admin_email,seat_limit) VALUES (%s,%s,%s,10) "
                               "RETURNING id", f"{marker} Trading", marker, f"{marker}@example.test")
            self.people = {label: db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
                (self.id, f"{marker} {label}", f"{label}.{marker}@example.test", role)).fetchone()
                for label, role in (("local_admin", "local_admin"), ("accountant", "accountant"), ("second", "accountant"))}
            self.admin = self.people["local_admin"]["id"]
            ensure_agent_users(db, self.id)
            self.periods = {(y, m): self.one("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on)
                VALUES (%s,%s,%s,%s) RETURNING id""", self.id, f"{y}-{m:02d}", date(y, m, 1), date(y, m, last))
                for y, m, last in ((2026, 10, 31), (2026, 11, 30), (2026, 12, 31))}
            self.bank, self.other = (self.one("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type,statement,
                normal_balance) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""", self.id, *row) for row in (
                    ("1010", "Bank - Current Account", "asset", "balance_sheet", "debit"),
                    ("6000", "Expenses", "expense", "profit_and_loss", "debit")))
            self.file_hash = hashlib.sha256(marker.encode()).hexdigest()
            self.import_id = self.one("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
                mapping_version,imported_by,row_count,status) VALUES (%s,%s,%s,'csv','evd-v1',%s,5,'confirmed')
                RETURNING id""", self.id, REF, self.file_hash, self.admin)
            self.lines = [self.line(n, *row) for n, row in enumerate((
                (3, "Payment to Batu Supplies", "-120.10", "matched"), (5, "=1+1", "-65.20", "imported"),
                (9, "Deposit", "300.00", "matched"), (9, "Deposit", "300.00", "matched"),
                (30, "Late transfer", "50.00", "matched")), 1)]
            self.bill = self.document("bill", self.people["accountant"]["id"])
            self.cheque = self.document("cheque", self.admin)
            self.opening = self.journal(date(2026, 10, 31), "Opening balance", "1000.00", key="opening-balances:")
            settlement = self.one("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,currency,
                source_type,source_id,created_by) VALUES (%s,'S-1',%s,'money_out',120.10,'MYR','bank_import',%s,%s)
                RETURNING id""", self.id, date(2026, 11, 3), self.lines[0], self.admin)
            self.paid = self.journal(date(2026, 11, 3), "Batu Supplies", "-120.10", "settlement", settlement)
            db.execute("SET LOCAL session_replication_role = replica")  # the approval steps are not what is tested here
            record = self.one("""INSERT INTO standardised_records(record_code,document_id,tenant_id,category,total_amount,
                snapshot) VALUES (%s,%s,%s,'accounts_payable',120.10,'{}') RETURNING id""", marker, self.bill, self.id)
            db.execute("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,created_by)
                VALUES (%s,%s,%s,120.10,%s)""", (self.id, settlement, record, self.admin))
            db.execute("SET LOCAL session_replication_role = origin")
            self.sales = [self.journal(date(2026, 11, 9), f"Cash sales {n}", "300.00") for n in "AB"]
            self.journal(date(2026, 11, 30), "Late transfer", "50.00")
            self.unpresented = self.journal(date(2026, 11, 28), "Cheque 700101", "-400.00", "document", self.cheque)
            twice = self.journal(date(2026, 11, 21), "Posted twice", "55.55")
            self.journal(date(2026, 11, 22), "Reversal: Posted twice", "-55.55", "reversal", None, reverses=twice)
            self.period = self.one("""INSERT INTO bank_reconciliation_periods(tenant_id,bank_account_ref,starts_on,ends_on,
                opening_balance,closing_balance,book_balance,statement_adjustment,adjustment_evidence)
                VALUES (%s,%s,%s,%s,1000.00,1464.70,1129.90,-334.80,'Unpresented cheque and one unidentified line')
                RETURNING id""", self.id, REF, START, END)

    def one(self, statement, *params):
        return self.db.execute(statement, params).fetchone()["id"]

    def line(self, row, day, description, amount, status, month=11):
        value = D(amount)
        return self.one("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,posted_date,description,reference,
            debit_decimal,credit_decimal,signed_amount_decimal,direction,currency,fingerprint,status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'MYR',%s,%s) RETURNING id""", self.id, self.import_id, row,
                        date(2026, month, day), description, f"R{row}", -value if value < 0 else None,
                        value if value > 0 else None, value, "money_in" if value > 0 else "money_out",
                        hashlib.sha256(f"{self.marker}{row}".encode()).hexdigest(), status)

    def journal(self, when, description, amount, source_type="manual", source_id=None, reverses=None, key=""):
        value = D(amount)
        journal = self.one("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
            journal_date,description,posted_by,status,posted_at,reversed_journal_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'posted',now(),%s) RETURNING id""", self.id,
                           self.periods[(when.year, when.month)], key + uuid.uuid4().hex, source_type, source_id, when,
                           description, self.admin, reverses)
        for number, (account, side) in enumerate(((self.bank, value), (self.other, -value)), 1):
            self.db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,line_number,account_id,debit,credit)
                VALUES (%s,%s,%s,%s,%s,%s)""", (self.id, journal, number, account, max(side, D(0)), max(-side, D(0))))
        return journal

    def document(self, name, owner):
        """A scanned document in the private folder, read once: a sure total, an unsure supplier, a date with no box."""
        data = picture(colour="white" if name == "bill" else "ivory")
        path = self.world["store"] / f"{self.marker}-{name}.png"
        path.write_bytes(data)
        document = self.one("""INSERT INTO documents(tenant_id,owner_id,original_filename,kind,category,storage_path,mime_type,
            file_size_bytes,file_hash_sha256,status) VALUES (%s,%s,%s,'bill','accounts_payable',%s,'image/png',%s,%s,
            'extracted') RETURNING id""", self.id, owner, f"{name}.png", str(path), len(data),
                            hashlib.sha256(data).hexdigest())
        run = self.one("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only','{}') RETURNING id""", document)
        place = {"page": 1, "bbox": {"l": 700, "t": 1200, "r": 900, "b": 1240, "coord_origin": "TOPLEFT"},
                 "page_size": {"width": 1000, "height": 1400}, "coordinate_units": "pixels"}
        for key, value, score, evidence in (("total", "120.10", "0.970", [place]), ("supplier", "Batu", "0.410", [place]),
                                            ("date", "2026-11-01", None, [])):
            self.db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,extraction_state,
                raw_value,normalized_value,current_value,confidence,evidence) VALUES (%s,%s,%s,%s,'resolved',%s,%s,%s,%s,%s)""",
                            (run, document, key, key.title(), value, value, value, score, Jsonb(evidence)))
        return document

    # -------------------------------------------------------------------------------------------- acting

    def headers(self, label):
        user = self.world["super_admin"] if label == "super_admin" else self.people[label]
        session = str(uuid.uuid4())
        with self.connect() as db:
            db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
                VALUES (%s,%s,%s,now()+interval '2 hours')""", (session, uuid.uuid4().hex, user["id"]))
        return {**HEADERS, "Cookie": f"{main.ACCESS}={main.create_access_token(str(user['id']), session)}"}

    def call(self, method, path="", label="local_admin", **kwargs):
        return self.world["client"].request(method, URL + path, headers=self.headers(label), **kwargs)

    def build(self, label="local_admin", **body):
        response = self.call("POST", label=label, json={"template": "bank_reconciliation", "asOf": "2026-11-30", **body})
        assert response.status_code == 201, response.text
        return response.json()

    def refused(self, **body):
        """(status, reason code) of a build that is refused; every refusal carries its request ID."""
        response = self.call("POST", json={"template": "bank_reconciliation", "asOf": "2026-11-30", **body})
        detail = response.json()["detail"]
        assert detail["requestId"] == response.headers["x-request-id"], detail
        return response.status_code, detail["code"]

    def snapshot(self, label="local_admin", **kwargs):
        return pack.snapshot(self.connect, self.people[label], "bank_reconciliation", END, **kwargs)

    def rows(self, statement, *params):
        with self.connect() as db:
            return db.execute(statement, params).fetchall()

    def agent_action(self, subject=None, *, mode="live", key="bank", event="executed"):
        with self.connect() as db:
            actor = agent_actor(db, self.id, key)
            action = ledger.append_action(db, actor, action="bank.confirm_match", effect_class="status", tier="tier2",
                                          mode=mode, subject=subject or ("bank_transaction", self.lines[0]))
            if event:
                ledger.append_event(db, actor, action_id=action["id"], event_type=event)
        return str(action["id"])


@pytest.fixture
def company(world):
    return Company(world)


def _text(content):
    return "\n".join(" ".join(t for _, t, _ in row) for row in page_rows(content))


# ------------------------------------------------------------------------------------------------ the report's trace

def test_the_trace_explains_every_line_and_entry_and_leaves_the_report_alone(company):
    with company.connect() as db:
        plain = report_pack.bank_reconciliation(db, company.id, END)
        traced = report_pack.bank_reconciliation(db, company.id, END, trace=True)
    trace = traced.pop("trace")
    assert traced == plain
    assert [(r["sourceRow"], r["cleared"]) for r in trace["statementLines"]] == [
        (1, "linked"), (2, "none"), (3, "same-date-and-amount"), (4, "same-date-and-amount"), (5, "same-date-and-amount")]
    assert trace["statementLines"][0]["journalIds"] == [str(company.paid)]
    # Two equal deposits on one day take two different journals.
    assert {r["journalIds"][0] for r in trace["statementLines"][2:4]} == {str(j) for j in company.sales}
    states = {r["description"]: r["state"] for r in trace["bookEntries"]}
    assert states == {"Opening balance": "opening", "Batu Supplies": "linked", "Cash sales A": "same-date-and-amount",
                      "Cash sales B": "same-date-and-amount", "Late transfer": "same-date-and-amount",
                      "Cheque 700101": "not-on-statement", "Posted twice": "reversed",
                      "Reversal: Posted twice": "reversed"}
    assert trace["bookEntries"][0]["bankTransactionIds"] == []


# ------------------------------------------------------------------------------------------------ the snapshot

def test_the_snapshot_holds_the_books_the_sources_and_no_storage_path(company):
    snap, paths = company.snapshot()
    summary = snap["report"]["summary"]
    assert (summary["statementBalance"], summary["bookBalance"], summary["difference"]) == (
        D("1464.70"), D("1129.90"), D("0.00"))
    bill = next(d for d in snap["documents"] if d["id"] == str(company.bill))
    assert bill["journals"] == [{"journalId": str(company.paid), "amount": D("120.10")}] and bill["outside"]
    total = next(f for f in bill["figures"] if f["key"] == "total")
    assert (total["page"], total["box"], total["pageSize"], total["score"]) == (
        1, {"l": 700, "t": 1200, "r": 900, "b": 1240}, {"width": 1000, "height": 1400}, D("0.970"))
    assert next(f for f in bill["figures"] if f["key"] == "date")["box"] is None
    text = pack.canonical(snap)
    assert company.world["store"].name.encode() not in text and f"{company.marker}-bill".encode() not in text
    assert set(paths) == {str(company.bill), str(company.cheque)}
    assert snap["agent"] is None and snap["review"]["status"] == "pending"


def test_the_snapshot_transaction_is_read_only_and_ignores_a_write_that_lands_while_it_reads(company, monkeypatch):
    original, before = report_pack.bank_reconciliation, pack.canonical(company.snapshot()[0])
    modes = []

    def slow(db, *args, **kwargs):
        report = original(db, *args, **kwargs)
        modes.append((db.execute("SHOW transaction_isolation").fetchone(), db.execute("SHOW transaction_read_only").fetchone()))
        with company.connect() as other:  # committed after the report was read and before the documents are
            other.execute("UPDATE field_predictions SET current_value='999.99' WHERE document_id=%s AND field_key='total'",
                          (company.bill,))
            other.execute("UPDATE tenants SET name='Renamed meanwhile' WHERE id=%s", (company.id,))
        return report

    monkeypatch.setattr(report_pack, "bank_reconciliation", slow)
    during = pack.canonical(company.snapshot()[0])
    monkeypatch.setattr(report_pack, "bank_reconciliation", original)
    assert during == before
    assert modes == [({"transaction_isolation": "repeatable read"}, {"transaction_read_only": "on"})]
    assert pack.canonical(company.snapshot()[0]) != before


def test_the_day_after_the_cut_off_is_left_out(company):
    before = pack.canonical(company.snapshot()[0])
    with company.connect() as db:
        company.db = db
        company.line(6, 1, "December", "10.00", "imported", month=12)
        company.journal(date(2026, 12, 1), "December", "10.00")
    assert pack.canonical(company.snapshot()[0]) == before


# ------------------------------------------------------------------------------------------------ building and storing

def test_a_pack_is_built_stored_and_served(company):
    made = company.build()
    assert made["version"] == 1 and made["review"]["status"] == "pending" and made["periodEnd"] == "2026-11-30"
    workbook = company.call("GET", f"/{made['id']}/workbook")
    page = company.call("GET", f"/{made['id']}/page")
    assert hashlib.sha256(workbook.content).hexdigest() == made["workbookSha256"]
    assert hashlib.sha256(page.content).hexdigest() == made["pdfSha256"]
    assert page.headers["content-type"] == "application/pdf" and "attachment" in workbook.headers["content-disposition"]
    assert "no-store" in page.headers["cache-control"] and page.headers["x-content-type-options"] == "nosniff"
    book = load_workbook(BytesIO(workbook.content))
    reader, summary = Evaluator(book), book["Summary"]
    values = {summary.cell(r, 5).value: reader.cell("Summary", 2, r) for r in range(6, 16)}
    assert (values["difference"], values["bookOnlyTotal"], values["statementOnlyTotal"]) == (D("0.00"), D("-400.00"), D("-65.20"))
    assert len(book["Source pages"]._images) == 2
    text = _text(page.content)
    assert made["inputSha256"] in text and made["workbookSha256"] in text and "Reviewed by: Review pending" in text
    assert [item["id"] for item in company.call("GET").json()["items"]] == [made["id"]]
    assert company.call("GET", f"/{made['id']}").json() == made


def test_the_same_books_give_the_same_bytes_in_a_new_row_and_changed_books_a_new_hash(company):
    one, two = company.build(), company.build()
    keys = ("inputSha256", "workbookSha256", "pdfSha256")
    assert [one[k] for k in keys] == [two[k] for k in keys] and (one["version"], two["version"]) == (1, 2)
    with company.connect() as db:
        company.db = db
        company.journal(date(2026, 11, 29), "One more cheque", "-0.01")
    three = company.build()
    assert three["version"] == 3 and three["inputSha256"] != one["inputSha256"]
    stored = company.rows("SELECT version, workbook_sha256 FROM evidence_packs WHERE tenant_id=%s ORDER BY version", company.id)
    assert [r["version"] for r in stored] == [1, 2, 3] and stored[0]["workbook_sha256"] == one["workbookSha256"]


def test_building_changes_nothing_but_the_pack_and_the_log(company):
    tables = ("journal_headers", "journal_lines", "bank_transactions", "documents", "settlements", "field_predictions",
              "bank_reconciliation_periods", "agent_lane_state", "pending_jobs")
    marks = " UNION ALL ".join(f"SELECT '{t}' AS t, count(*) AS n, md5(string_agg(x::text,'' ORDER BY x::text)) AS h FROM {t} x"
                               for t in tables)
    before = company.rows(marks)
    company.build()
    assert company.rows(marks) == before


def test_building_opens_no_connection_but_to_the_local_database(company, monkeypatch):
    """No model can be called without a connection, whichever client library would make it."""
    real, places = socket.socket.connect, []

    def watched(self, address):
        places.append(address)
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", watched)
    pack.create(company.connect, company.people["local_admin"], template="bank_reconciliation", as_of=END)
    assert {a[0] for a in places if isinstance(a, tuple)} <= {"127.0.0.1", "::1", "localhost"}


def test_builds_at_the_same_time_each_keep_their_row(company):
    barrier, made, failed = threading.Barrier(4), [], []

    def build():
        try:
            barrier.wait(timeout=20)
            made.append(pack.create(company.connect, company.people["local_admin"], template="bank_reconciliation", as_of=END))
        except Exception as exc:  # noqa: BLE001 - reported below
            failed.append(exc)

    threads = [threading.Thread(target=build) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not failed and sorted(row["version"] for row in made) == [1, 2, 3, 4]
    with company.connect() as db:
        assert all(report.ok for report in ledger.verify_company(db, company.id))


@pytest.mark.parametrize("breaks", ["append_action", "append_event"])
def test_a_failed_write_leaves_nothing_behind_and_a_retry_works(company, monkeypatch, breaks):
    real = getattr(ledger, breaks)

    def fail(*args, **kwargs):
        raise RuntimeError("injected")

    monkeypatch.setattr(ledger, breaks, fail)
    with pytest.raises(RuntimeError):
        pack.create(company.connect, company.people["local_admin"], template="bank_reconciliation", as_of=END)
    monkeypatch.setattr(ledger, breaks, real)
    for table in ("evidence_packs", "agent_actions", "agent_action_events"):
        assert company.rows(f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s", company.id) == [{"n": 0}]
    assert company.build()["version"] == 1


def test_a_stored_pack_cannot_be_changed_or_stored_with_a_wrong_hash(company):
    made = company.build()
    for statement in ("UPDATE evidence_packs SET version=9 WHERE id=%s", "DELETE FROM evidence_packs WHERE id=%s"):
        with pytest.raises(psycopg.Error, match="AGENT_LOG_APPEND_ONLY"), company.connect() as db:
            db.execute(statement, (made["id"],))
    columns = ",".join(r["column_name"] for r in company.rows("""SELECT column_name FROM information_schema.columns
        WHERE table_name='evidence_packs' AND column_name NOT IN ('id','version','pdf') ORDER BY ordinal_position"""))
    with pytest.raises(psycopg.errors.CheckViolation), company.connect() as db:
        db.execute(f"""INSERT INTO evidence_packs(id,version,pdf,{columns})
            SELECT gen_random_uuid(),99,'x'::bytea,{columns} FROM evidence_packs WHERE id=%s""", (made["id"],))


# ------------------------------------------------------------------------------------------------ agent and log

def _log(company, action_id):
    return company.rows("SELECT event_type,actor_id,detail FROM agent_action_events WHERE action_id=%s ORDER BY seq", action_id)


def test_a_pack_for_an_agents_action_names_the_agent_and_logs_all_three_hashes_on_it(company):
    action = company.agent_action()
    made = company.build(actionId=action)
    assert made["actionId"] == action and made["agentKey"] == "bank"
    events = _log(company, action)
    assert [e["event_type"] for e in events] == ["executed", "pack_built"] and events[1]["actor_id"] == company.admin
    assert events[1]["detail"] == {"packId": made["id"], "template": "bank_reconciliation", "version": 1,
                                   "inputSha256": made["inputSha256"], "workbookSha256": made["workbookSha256"],
                                   "pdfSha256": made["pdfSha256"]}
    assert "Prepared by: Bank agent (agent log action" in _text(company.call("GET", f"/{made['id']}/page").content)
    with company.connect() as db:
        assert all(report.ok for report in ledger.verify_company(db, company.id))


def test_without_an_agents_action_the_request_gets_its_own_entry(company):
    made = company.build()
    action = company.rows("SELECT * FROM agent_actions WHERE id=%s", made["actionId"])[0]
    assert (action["action"], action["actor_id"], action["agent_key"], action["effect_class"], action["subject_id"]) == (
        "evidence.build_pack", company.admin, None, "read", made["id"])
    assert REF not in str(action["arguments"])
    assert [e["event_type"] for e in _log(company, made["actionId"])] == ["executed", "pack_built"]
    assert made["agentKey"] is None


def test_an_action_that_did_not_do_this_work_is_refused(company, world):
    other = Company(world)
    for action, status, code in (
            (other.agent_action(), 404, "EVIDENCE_ACTION_NOT_FOUND"), (str(uuid.uuid4()), 404, "EVIDENCE_ACTION_NOT_FOUND"),
            (company.agent_action(mode="shadow"), 404, "EVIDENCE_ACTION_NOT_FOUND"),
            (company.agent_action(key="bills"), 404, "EVIDENCE_ACTION_NOT_FOUND"),
            (company.agent_action(event=None), 409, "EVIDENCE_ACTION_NOT_DONE"),
            (company.agent_action(event="undone"), 409, "EVIDENCE_ACTION_NOT_DONE"),
            (company.agent_action(("bank_transaction", uuid.uuid4())), 409, "EVIDENCE_ACTION_OTHER_WORK")):
        assert company.refused(actionId=action) == (status, code)
    assert company.rows("SELECT count(*) AS n FROM evidence_packs WHERE tenant_id=%s", company.id) == [{"n": 0}]


# ------------------------------------------------------------------------------------------------ review

def _sign_off(company, label="accountant"):
    with company.connect() as db:
        db.execute("""UPDATE bank_reconciliation_periods SET status='completed',signed_off_by=%s,
            signed_off_at='2026-12-01T01:00:00Z' WHERE id=%s""", (company.people[label]["id"], company.period))


def test_after_the_sign_off_a_rebuild_names_the_reviewer_and_keeps_the_first_pack(company):
    first = company.build()
    _sign_off(company)
    second = company.build()
    assert second["review"] == {"status": "reviewed", "reviewer": company.people["accountant"]["name"], "reviewedOn": "2026-12-01"}
    assert second["version"] == 2 and second["inputSha256"] != first["inputSha256"]
    assert company.call("GET", f"/{first['id']}").json()["review"]["status"] == "pending"


def test_a_sign_off_does_not_cover_books_that_changed_after_it(company):
    _sign_off(company)
    with company.connect() as db:
        company.db = db
        company.journal(date(2026, 11, 29), "Backdated", "-1.00")
    review = company.snapshot()[0]["review"]
    assert review["status"] == "pending" and "different balance" in review["reason"]


@pytest.mark.parametrize("closing, words", [("19464.70", "RM 18,000.00"), ("1464.71", "RM 0.01"), ("1464.69", "RM -0.01")])
def test_a_signed_off_pack_with_a_difference_is_not_reviewed(company, closing, words):
    _sign_off(company)
    with company.connect() as db:
        db.execute("SET LOCAL session_replication_role = replica")
        db.execute("UPDATE bank_reconciliation_periods SET closing_balance=%s WHERE id=%s", (closing, company.period))
    assert company.snapshot()[0]["review"] == {"status": "pending", "reviewer": None, "reviewedOn": None,
                                               "reason": f"the pack shows a difference of {words}"}
    assert company.build()["review"]["status"] == "pending"


# ------------------------------------------------------------------------------------------------ who may do what

def test_another_company_cannot_find_a_pack(company, world):
    made, other = company.build(), Company(world)
    for path in ("", "/workbook", "/page"):
        for response in (other.call("GET", f"/{made['id']}{path}"), other.call("GET", f"/{uuid.uuid4()}{path}")):
            assert (response.status_code, response.json()["detail"]["code"]) == (404, "EVIDENCE_PACK_NOT_FOUND")
    assert other.call("GET").json()["items"] == []
    assert other.refused(accountId=str(company.bank)) == (422, "EVIDENCE_NO_RECONCILIATION")
    assert other.refused(bankAccountRef="SOMEONE-ELSES") == (404, "EVIDENCE_NO_RECONCILIATION")


def test_a_super_admin_an_anonymous_caller_and_a_cross_site_post_are_refused(company):
    made = company.build()
    for method, path in (("POST", ""), ("GET", ""), ("GET", f"/{made['id']}"), ("GET", f"/{made['id']}/page")):
        body = {"json": {"template": "bank_reconciliation", "asOf": "2026-11-30"}} if method == "POST" else {}
        assert company.call(method, path, "super_admin", **body).status_code == 403
        assert company.world["client"].request(method, URL + path, headers=HEADERS, **body).status_code == 401
    assert company.world["client"].post(URL, json={}).status_code == 403


def test_an_accountants_pack_leaves_out_documents_they_may_not_open(company):
    made = company.build(label="accountant")
    book = load_workbook(BytesIO(company.call("GET", f"/{made['id']}/workbook", "accountant").content))
    rows = list(book["Sources"].iter_rows(values_only=True))
    assert any(r[3] == "bill.png" and r[6] == "120.10" for r in rows)
    assert not any(r[3] == "cheque.png" for r in rows) and any("may not open" in str(r[12]) for r in rows)
    assert len(book["Source pages"]._images) == 1


def test_an_accountant_cannot_fetch_a_workbook_with_documents_they_may_not_open(company):
    made = company.build()
    refused = company.call("GET", f"/{made['id']}/workbook", "accountant")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "EVIDENCE_DOCUMENT_NOT_ALLOWED")
    assert company.call("GET", f"/{made['id']}/page", "accountant").status_code == 200
    own = company.build(label="accountant")
    assert company.call("GET", f"/{own['id']}/workbook", "second").status_code == 403


@pytest.mark.parametrize("body", [{"template": "payroll"}, {"asOf": "soon"}, {"extra": 1}, {"actionId": "x"}])
def test_a_request_that_makes_no_sense_is_refused(company, body):
    response = company.call("POST", json={"template": "bank_reconciliation", "asOf": "2026-11-30", **body})
    assert response.status_code == 422


# ------------------------------------------------------------------------------------------------ figures

def _figures(company, made, label="local_admin", **params):
    return company.call("GET", f"/{made['id']}/figures", label, params=params)


def test_the_figures_are_the_reports_and_stay_so_after_the_ledger_changes(company):
    first = company.build()
    with company.connect() as db:
        report = report_pack.bank_reconciliation(db, company.id, END)
    before = {key: _figures(company, first, figure=key).json() for key in ("statementLines", "bookBalance", "bookOnlyTotal")}
    figures = before["bookBalance"]["figures"]
    assert len(figures) == 7 and {f["key"]: D(f["amount"]) for f in figures} == {
        f["key"]: report["summary"][f["key"]] for f in figures}
    assert before["bookBalance"]["workbookSha256"] == first["workbookSha256"]
    with company.connect() as db:
        company.db = db
        added = str(company.journal(date(2026, 11, 29), "One more cheque", "-7.00"))
        db.execute("UPDATE documents SET original_filename='renamed.png' WHERE id=%s", (company.cheque,))
    second = company.build()
    assert {key: _figures(company, first, figure=key).json() for key in before} == before  # the older version
    assert added in {i["id"] for i in _figures(company, second, figure="bookOnlyTotal").json()["entries"]["items"]}
    item = before["bookOnlyTotal"]["entries"]["items"][0]
    assert (item["id"], item["amount"], item["exception"]) == (str(company.unpresented), "-400.00", True)
    assert [(d["id"], d["fileName"]) for d in item["documents"]] == [(str(company.cheque), "cheque.png")]


def test_the_figures_follow_the_workbooks_access_rules(company, world):
    made, other = company.build(), Company(world)
    for response in (_figures(other, made), _figures(other, {"id": uuid.uuid4()})):
        assert (response.status_code, response.json()["detail"]["code"]) == (404, "EVIDENCE_PACK_NOT_FOUND")
    refused = _figures(company, made, "accountant")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "EVIDENCE_DOCUMENT_NOT_ALLOWED")
    assert _figures(company, made, "super_admin").status_code == 403
    assert world["client"].get(f"{URL}/{made['id']}/figures", headers=HEADERS).status_code == 401
    own = _figures(company, company.build(label="accountant"), "accountant", figure="bookOnlyTotal").json()
    hidden = own["entries"]["items"][0]["documents"][0]
    assert hidden["id"] is None and hidden["fileName"] is None and "may not open" in hidden["note"]


def test_a_stored_workbook_that_does_not_match_its_hash_is_refused(company):
    made = company.build()
    with company.connect() as db:  # only the database's owner could do this: the table refuses it to everybody else
        rule = db.execute("""SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint
            WHERE conname='evidence_packs_workbook_check'""").fetchone()["d"]
        db.execute("ALTER TABLE evidence_packs DROP CONSTRAINT evidence_packs_workbook_check")
        db.execute("SET LOCAL session_replication_role = replica")
        db.execute("UPDATE evidence_packs SET workbook=workbook||'x'::bytea WHERE id=%s", (made["id"],))
    try:
        response = _figures(company, made)
        assert (response.status_code, response.json()["detail"]["code"]) == (409, "EVIDENCE_PACK_CHANGED")
        assert "figures" not in response.json()
    finally:
        with company.connect() as db:
            db.execute(f"ALTER TABLE evidence_packs ADD CONSTRAINT evidence_packs_workbook_check {rule} NOT VALID")


@pytest.mark.parametrize("params", [{"figure": "nothing"}, {"figure": "difference"}, {"limit": 501}, {"limit": 0}, {"offset": -1}])
def test_a_figures_request_that_makes_no_sense_is_refused(company, params):
    assert _figures(company, company.build(), **params).status_code == 422


# ------------------------------------------------------------------------------------------------ odd books

def test_a_missing_original_is_said_and_the_pack_is_still_made(company):
    (company.world["store"] / f"{company.marker}-bill.png").unlink()
    (company.world["store"] / f"{company.marker}-cheque.png").write_bytes(picture(10, 10))
    made = company.build()
    book = load_workbook(BytesIO(company.call("GET", f"/{made['id']}/workbook").content))
    text = " ".join(str(c) for row in book["Source pages"].iter_rows(values_only=True) for c in row if c)
    assert "could not be opened" in text and "its SHA-256 differs" in text and not book["Source pages"]._images


def test_without_a_period_the_statement_balance_is_not_known(company):
    with company.connect() as db:
        db.execute("DELETE FROM bank_reconciliation_periods WHERE id=%s", (company.period,))
    made = company.build()
    assert made["periodStart"] is None
    assert "Cannot be reconciled: no statement balance" in _text(company.call("GET", f"/{made['id']}/page").content)


def test_a_company_with_no_statement_or_no_ledger_account_is_told_so(company):
    assert company.refused(accountId=str(uuid.uuid4())) == (422, "EVIDENCE_NO_RECONCILIATION")
    with company.connect() as db:
        db.execute("SET LOCAL session_replication_role = replica")  # a company that has imported nothing
        db.execute("UPDATE bank_imports SET status='previewed' WHERE tenant_id=%s", (company.id,))
    assert company.refused() == (404, "EVIDENCE_NO_RECONCILIATION")


def test_books_too_large_for_one_pack_are_refused(company, monkeypatch):
    monkeypatch.setattr(pack, "MAX_ROWS", 5)
    assert company.refused() == (422, "EVIDENCE_TOO_LARGE")


def test_figures_that_do_not_agree_with_the_rows_are_refused_and_nothing_is_stored(company, monkeypatch):
    original = report_pack.bank_reconciliation

    def wrong(*args, **kwargs):
        report = original(*args, **kwargs)
        report["summary"]["bookBalance"] += D("1.00")
        return report

    monkeypatch.setattr(report_pack, "bank_reconciliation", wrong)
    assert company.refused() == (422, "EVIDENCE_NOT_FAITHFUL")
    assert company.rows("SELECT count(*) AS n FROM evidence_packs WHERE tenant_id=%s", company.id) == [{"n": 0}]


# ------------------------------------------------------------------------------------------------ schema

def test_the_migration_is_in_the_schema_file_and_runs_twice(company):
    text = MIGRATION.read_text(encoding="utf-8")
    company.build()
    before = company.rows("SELECT count(*) AS n FROM evidence_packs")
    with company.connect() as db:
        db.execute(text)
        db.execute(text)
    with company.connect() as db:
        check_runtime_schema(db)
    assert company.rows("SELECT count(*) AS n FROM evidence_packs") == before
    assert text.strip() in SCHEMA.read_text(encoding="utf-8-sig")


def test_an_older_database_learns_the_new_log_event(company):
    name = "agent_action_events_event_type_check"
    with company.connect() as db:
        db.execute(f"ALTER TABLE agent_action_events DROP CONSTRAINT {name}")
        db.execute(f"""ALTER TABLE agent_action_events ADD CONSTRAINT {name} CHECK (event_type IN ('approved','rejected',
            'executed','sent','failed','sampled','reviewed','flagged','undone','expired','outcome_recorded')) NOT VALID""")
        db.execute(MIGRATION.read_text(encoding="utf-8"))
        rule = db.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint WHERE conname=%s", (name,)).fetchall()
        db.rollback()
    assert len(rule) == 1 and all(f"'{event}'" in rule[0]["d"] for event in ledger.EVENT_TYPES)


def test_the_demo_reset_removes_one_companys_packs_only(company, world):
    other = Company(world)
    company.build()
    other.build()
    with company.connect() as db:
        knt_reset.wipe(db, company.id)
    count = "SELECT count(*) AS n FROM evidence_packs WHERE tenant_id=%s"
    assert company.rows(count, company.id) == [{"n": 0}] and company.rows(count, other.id) == [{"n": 1}]
    with pytest.raises(psycopg.Error, match="AGENT_LOG_APPEND_ONLY"), company.connect() as db:
        db.execute("DELETE FROM evidence_packs WHERE tenant_id=%s", (other.id,))


# ------------------------------------------------------------------------------------------------ time

def test_500_lines_build_in_under_5_seconds(world):
    with world["connect"]() as db:
        tenant, end = seed_scale(db)
        user = db.execute("SELECT * FROM users WHERE tenant_id=%s", (tenant,)).fetchone()
    began = time.perf_counter()
    made = pack.create(world["connect"], user, template="bank_reconciliation", as_of=end)
    took = time.perf_counter() - began
    with world["connect"]() as db:
        data = bytes(pack.fetch_pack(db, user, made["id"], "workbook")["workbook"])
    print(f"EVD-01: 500 bank lines built and stored in {took:.2f} s, workbook {len(data)} bytes")
    assert took < 5
    book = load_workbook(BytesIO(data))
    reader = Evaluator(book)
    assert all(reader.cell("Summary", 4, r) is True for r in range(6, 16))
    assert reader.cell("Summary", 2, 13) == 500 and book["Exceptions"].max_row == 1 + 30 + 12
