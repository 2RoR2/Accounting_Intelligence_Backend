"""SEC-03: company isolation, checked by walking every registered route (plan 9.1, `docs/specs/SEC-03.md`).

Two synthetic companies, A and B, are seeded into a disposable loopback PostgreSQL database. Every registered route
method is then called with company A's identifiers in its path, query and body:

- as B's local admin (a second company's user), and
- as a Super Admin with no support session,

and every answer is searched for A's fingerprint: the id of every row A owns, and a marker text that every name A
holds carries. An id the request itself sent, echoed back in an error, is an echo, not a leak. Writes are checked a
second way: A's rows are hashed table by table before and after, and must not change.

A read route with path ids is first called by B's local admin with B's own ids of the same kind. When that call
succeeds the route is "confirmed": the call with A's ids then differs only in whose ids it carries (SPK-05).

The method follows the SPK-05 harness (`evaluation/spikes/spk05_firm_access/run_spike.py`), cut to what CI can run.
"""
from __future__ import annotations

import hashlib
import io
import os
import queue
import re
import sys
import uuid
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import main
from database import connection as app_connection
from database.schema_compatibility import apply_migrations
from services.agents import ledger
from services.agents.principals import ensure_agent_users

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
PLACEHOLDER = str(uuid.UUID(int=7))

# The lists SEC-03 closes. A Super Admin with no support session read every company's rows here.
CLOSED_LISTS = ("/api/exceptions", "/api/audit", "/api/ai-audit", "/api/processing/jobs",
                "/api/processing/metrics", "/api/processing/trends")

# Super Admin platform administration: routes that take a company by design. The Super Admin walk does not call
# them with A's ids (they would change A on purpose). This list is reviewed like code. Source: SPK-05, "Routes that
# take the company from anywhere but the session".
PLATFORM_WRITES = {
    ("PATCH", "/api/tenants/{tenant_id}/status"),
    ("PATCH", "/api/tenants/{tenant_id}/limit"),
    ("POST", "/api/tenants/{tenant_id}/users"),
    ("POST", "/api/support-sessions"),
    ("DELETE", "/api/support-sessions/{session_id}"),  # ends a support session: the Super Admin's own row
    ("POST", "/api/account-limit-requests/{request_id}/review"),
    ("POST", "/api/company-requests/{request_id}/approve"),
    ("POST", "/api/company-requests/{request_id}/reject"),
    ("POST", "/api/users/{user_id}/resend-invitation"),
}
# Super Admin platform reads that list companies by design, each with the reason it may name company A.
PLATFORM_READS = {
    ("GET", "/api/tenants"): "the company list is platform administration",
    ("GET", "/api/agents/policy/platform/lanes"): "the platform stop screen names each company and counts its lanes by "
                                                  "mode (FE-11); no other company data",
    ("GET", "/api/account-limit-requests"): "seat requests are reviewed by the platform",
    ("GET", "/api/users"): "the account list: ids, name, email, role and status only (FIXES-18F1)",
}

# Path parameter -> queries for one company's identifier of that kind (%(t)s is the company).
PARAM_SOURCES = {
    "document_id": ["SELECT id::text FROM documents WHERE tenant_id=%(t)s ORDER BY uploaded_at",
                    "SELECT id::text FROM erp_document_headers WHERE tenant_id=%(t)s"],
    "record_id": ["SELECT record_code FROM standardised_records WHERE tenant_id=%(t)s",
                  "SELECT id::text FROM standardised_records WHERE tenant_id=%(t)s"],
    "transaction_id": ["SELECT id::text FROM bank_transactions WHERE tenant_id=%(t)s"],
    "journal_id": ["SELECT id::text FROM journal_headers WHERE tenant_id=%(t)s"],
    "account_id": ["SELECT id::text FROM ledger_accounts WHERE tenant_id=%(t)s ORDER BY code"],
    "tenant_id": ["SELECT id::text FROM tenants WHERE id=%(t)s"],
    "user_id": ["SELECT id::text FROM users WHERE tenant_id=%(t)s AND role='accountant'"],
    "import_id": ["SELECT id::text FROM bank_imports WHERE tenant_id=%(t)s"],
    "period_id": ["SELECT id::text FROM accounting_periods WHERE tenant_id=%(t)s"],
    "id": ["SELECT id::text FROM accounting_periods WHERE tenant_id=%(t)s"],
    "line_item_id": [("SELECT li.id::text FROM line_items li JOIN documents d ON d.id=li.document_id "
                     "WHERE d.tenant_id=%(t)s")],
    "tag_id": ["SELECT id::text FROM document_tags WHERE tenant_id=%(t)s"],
    "contact_id": ["SELECT id::text FROM customers WHERE tenant_id=%(t)s",
                   "SELECT id::text FROM vendors WHERE tenant_id=%(t)s"],
    "job_id": ["SELECT id::text FROM pending_jobs WHERE tenant_id=%(t)s"],
    "notification_id": [("SELECT n.id::text FROM notifications n JOIN users u ON u.id=n.user_id "
                        "WHERE u.tenant_id=%(t)s")],
    "exception_id": ["SELECT id::text FROM exceptions WHERE tenant_id=%(t)s"],
    "session_id": ["SELECT id::text FROM support_sessions WHERE tenant_id=%(t)s"],
    "filter_id": ["SELECT id::text FROM saved_filters WHERE tenant_id=%(t)s"],
    "item_id": ["SELECT id::text FROM documents WHERE tenant_id=%(t)s ORDER BY uploaded_at"],
    "documentId": ["SELECT id::text FROM documents WHERE tenant_id=%(t)s ORDER BY uploaded_at"],
    "period": ["SELECT period_code FROM accounting_periods WHERE tenant_id=%(t)s"],
    "cost_centre_id": ["SELECT id::text FROM cost_centres WHERE tenant_id=%(t)s"],
    "product_id": ["SELECT id::text FROM erp_products WHERE tenant_id=%(t)s"],
    "entry_id": ["SELECT id::text FROM erp_catalog_entries WHERE tenant_id=%(t)s"],
    "request_id": ["SELECT id::text FROM account_limit_requests WHERE tenant_id=%(t)s"],
    "candidate_id": ["SELECT id::text FROM reconciliation_candidates WHERE tenant_id=%(t)s"],
    "customerId": ["SELECT id::text FROM customers WHERE tenant_id=%(t)s"],
    "match_id": ["SELECT id::text FROM supplier_matches WHERE tenant_id=%(t)s",
                 "SELECT id::text FROM customer_matches WHERE tenant_id=%(t)s"],
    "memory_id": ["SELECT id::text FROM ai_supplier_memory WHERE tenant_id=%(t)s"],
    "amendment_id": ["SELECT id::text FROM record_amendments WHERE tenant_id=%(t)s"],
    "share_id": ["SELECT id::text FROM erp_document_shares WHERE tenant_id=%(t)s"],
    "batch_id": ["SELECT id::text FROM document_batches WHERE tenant_id=%(t)s"],
    "export_id": ["SELECT id::text FROM export_history WHERE tenant_id=%(t)s"],
    "action_id": ["SELECT id::text FROM agent_actions WHERE tenant_id=%(t)s"],  # AG-04
    "pack_id": ["SELECT id::text FROM evidence_packs WHERE tenant_id=%(t)s"],  # EVD-01
    # Kinds the seed leaves empty: the source is named, the walk uses a placeholder (see the spec's limits).
    "allocation_id": ["SELECT id::text FROM settlement_allocations WHERE tenant_id=%(t)s"],
    "version_id": ["SELECT id::text FROM document_versions WHERE tenant_id=%(t)s"],
    "attachment_id": ["SELECT id::text FROM record_attachments WHERE tenant_id=%(t)s"],
    "dataset_id": ["SELECT DISTINCT dataset_id::text FROM benchmark_demo_documents WHERE tenant_id=%(t)s"],
}
PAIR_SOURCES = {
    ("document_type", "document_id"): "SELECT document_type, id::text FROM erp_document_headers WHERE tenant_id=%(t)s",
    ("record_type", "record_id"): "SELECT 'record', id::text FROM standardised_records WHERE tenant_id=%(t)s",
    ("kind", "entry_id"): "SELECT kind, id::text FROM erp_catalog_entries WHERE tenant_id=%(t)s",
}
FIXED_VALUES = {"field_key": "total_amount", "revision": "1", "token": "sec03-not-a-share-token",
                "backup_id": PLACEHOLDER, "sample_file": "sec03-not-a-sample", "kind": "tag",
                "report": "sales-by-customer",
                # an anomaly finding id is a 20-hex hash computed per period, not a stored row
                "finding_id": "0123456789abcdef0123",
                # AG-05: a lane name and an agent key are names, not a company's rows; every write is the caller's own
                "lane": "bill.known_supplier", "agent_key": "bills",
                # AG-34: a close step's key is the template's name for it
                "step_key": "payroll"}
# Query fields that name a company's row, or the company: filled with the target company's identifier.
QUERY_SOURCES = {"tenant_id": "tenant_id", "documentId": "document_id", "contactId": "contact_id",
                 "accountId": "account_id", "customerId": "contact_id"}


# ------------------------------------------------------------------------------------------------ the two companies

def _seed_company(db, label):
    """One small company with a row in every table the walked routes read. Every name carries the marker."""
    marker = f"sec03{label}{uuid.uuid4().hex[:10]}"

    def one(query, *params):
        return db.execute(query, params).fetchone()["id"]

    tenant = one("INSERT INTO tenants(name,registration_number,admin_email) VALUES (%s,%s,%s) RETURNING id",
                 f"{marker} Trading", marker[:20], f"{marker}@example.test")
    users = {role: db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
        VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
        (tenant, f"{marker} {role}", f"{role}.{marker}@example.test", role)).fetchone()
        for role in ("local_admin", "accountant")}
    admin, accountant = users["local_admin"]["id"], users["accountant"]["id"]
    period = one("""INSERT INTO accounting_periods(tenant_id,period_code,starts_on,ends_on)
        VALUES (%s,'2026-08','2026-08-01','2026-08-31') RETURNING id""", tenant)
    accounts = [one("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type,statement,normal_balance)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""", tenant, code, f"{marker} {name}", kind, statement, side)
        for code, name, kind, statement, side in (("1010", "Bank", "asset", "balance_sheet", "debit"),
                                                  ("4000", "Sales", "income", "profit_and_loss", "credit"))]
    one("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,%s) RETURNING id", tenant, f"{marker} Supplier")
    customer = one("INSERT INTO customers(tenant_id,customer_name) VALUES (%s,%s) RETURNING id",
                   tenant, f"{marker} Customer")
    document = one("""INSERT INTO documents(tenant_id,owner_id,assigned_to,original_filename,kind,category,storage_path,
        mime_type,file_size_bytes,file_hash_sha256,status) VALUES (%s,%s,%s,%s,'bill','accounts_payable',%s,
        'application/pdf',100,%s,'extracted') RETURNING id""",
        tenant, accountant, accountant, f"{marker}.pdf", f"synthetic/{marker}.pdf",
        hashlib.sha256(marker.encode()).hexdigest())
    extraction = one("""INSERT INTO raw_extractions(document_id,run_number,routing_decision,raw_json,is_current)
        VALUES (%s,1,'parser_only',%s,true) RETURNING id""", document,
        Jsonb({"provenance": {"ai": {"mode": "assist", "model": f"{marker}-model", "output_schema_validated": True}}}))
    db.execute("""INSERT INTO field_predictions(extraction_id,document_id,field_key,field_label,extraction_state,
        raw_value) VALUES (%s,%s,'supplier_name','Supplier','resolved',%s)""",
               (extraction, document, f"{marker} Supplier"))
    db.execute("INSERT INTO line_items(extraction_id,document_id,line_number,description) VALUES (%s,%s,1,%s)",
               (extraction, document, f"{marker} line"))
    submission = one("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,content_revision)
        VALUES (%s,%s,%s,'submitted',1) RETURNING id""", document, tenant, accountant)
    db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,
        approved_content_revision) VALUES (%s,%s,%s,%s,'approved',1)""", (submission, document, tenant, admin))
    record = one("""INSERT INTO standardised_records(record_code,document_id,tenant_id,category,snapshot,
        validation_status) VALUES (%s,%s,%s,'accounts_payable',%s,'passed') RETURNING id""",
        f"REC-{marker}", document, tenant, Jsonb({"supplier": f"{marker} Supplier"}))
    db.execute("""INSERT INTO exceptions(document_id,tenant_id,type,severity,message)
        VALUES (%s,%s,'missing_field','medium',%s)""", (document, tenant, f"{marker} exception"))
    db.execute("INSERT INTO pending_jobs(tenant_id,document_id,status,finished_at) VALUES (%s,%s,'succeeded',now())",
               (tenant, document))
    for action in ("document.uploaded", "document.corrected"):
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,%s,%s,'accountant',%s,%s,'{}')""",
                   (tenant, accountant, f"{marker} accountant", action, str(document)))
    vendor = one("SELECT id FROM vendors WHERE tenant_id=%s", tenant)
    db.execute("""INSERT INTO supplier_matches(tenant_id,document_id,candidate_name,source,vendor_id)
        VALUES (%s,%s,%s,'rule',%s)""", (tenant, document, f"{marker} Supplier", vendor))
    db.execute("""INSERT INTO customer_matches(tenant_id,document_id,candidate_name,source,customer_id)
        VALUES (%s,%s,%s,'rule',%s)""", (tenant, document, f"{marker} Customer", customer))
    db.execute("""INSERT INTO ai_supplier_memory(tenant_id,observed_name,normalized_name,vendor_id)
        VALUES (%s,%s,%s,%s)""", (tenant, f"{marker} Supplier", f"{marker} supplier", vendor))
    db.execute("""INSERT INTO record_amendments(original_record_id,document_id,tenant_id,requested_by,reason)
        VALUES (%s,%s,%s,%s,%s)""", (record, document, tenant, accountant, f"{marker} amendment"))
    db.execute("INSERT INTO cost_centres(tenant_id,code,name) VALUES (%s,%s,%s)", (tenant, "CC1", f"{marker} centre"))
    db.execute("INSERT INTO erp_products(tenant_id,name) VALUES (%s,%s)", (tenant, f"{marker} product"))
    db.execute("INSERT INTO erp_catalog_entries(tenant_id,kind,name) VALUES (%s,'category',%s)",
               (tenant, f"{marker} category"))
    db.execute("""INSERT INTO account_limit_requests(tenant_id,current_limit,requested_limit,reason)
        VALUES (%s,1,5,%s)""", (tenant, f"{marker} more seats"))
    db.execute("INSERT INTO document_batches(tenant_id,created_by,name) VALUES (%s,%s,%s)",
               (tenant, admin, f"{marker} batch"))
    db.execute("""INSERT INTO export_history(tenant_id,requested_by,resource,format,status)
        VALUES (%s,%s,'records','csv','completed')""", (tenant, admin))
    imported = one("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
        mapping_version,imported_by,status) VALUES (%s,%s,%s,'csv','v1',%s,'confirmed') RETURNING id""",
        tenant, f"{marker}-acct", hashlib.sha256((marker + "import").encode()).hexdigest(), admin)
    line = one("""INSERT INTO bank_transactions(tenant_id,import_id,source_row,fingerprint,direction,credit_decimal,
        description,status) VALUES (%s,%s,1,%s,'money_in',120.00,%s,'imported') RETURNING id""",
        tenant, imported, hashlib.sha256((marker + "line").encode()).hexdigest(), f"{marker} deposit")
    db.execute("""INSERT INTO reconciliation_candidates(tenant_id,bank_transaction_id,record_id,proposed_by)
        VALUES (%s,%s,%s,'rules')""", (tenant, line, record))
    journal = one("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,journal_date,
        description) VALUES (%s,%s,%s,'manual','2026-08-15',%s) RETURNING id""",
        tenant, period, f"{marker}:opening", f"{marker} opening")
    for number, account, debit, credit in ((1, accounts[0], 120, 0), (2, accounts[1], 0, 120)):
        db.execute("""INSERT INTO journal_lines(tenant_id,journal_id,account_id,line_number,debit,credit)
            VALUES (%s,%s,%s,%s,%s,%s)""", (tenant, journal, account, number, debit, credit))
    invoice = one("""INSERT INTO erp_document_headers(tenant_id,document_type,document_number,customer_id,description)
        VALUES (%s,'invoice',%s,%s,%s) RETURNING id""", tenant, f"INV-{marker}", customer, f"{marker} invoice")
    db.execute("""INSERT INTO erp_document_shares(tenant_id,document_id,token_hash,expires_at)
        VALUES (%s,%s,%s,now()+interval '1 day')""",
               (tenant, invoice, hashlib.sha256((marker + "share").encode()).hexdigest()))
    db.execute("INSERT INTO notifications(tenant_id,user_id,type,title,message) VALUES (%s,%s,'info',%s,%s)",
               (tenant, admin, f"{marker} notice", f"{marker} message"))
    db.execute("INSERT INTO document_tags(tenant_id,name) VALUES (%s,%s)", (tenant, f"{marker} tag"))
    db.execute("INSERT INTO saved_filters(tenant_id,created_by,name,resource) VALUES (%s,%s,%s,'documents')",
               (tenant, admin, f"{marker} filter"))
    db.execute("""INSERT INTO user_permissions(user_id,permission_key,granted,granted_by)
        SELECT %s, permission_key, true, %s FROM permission_catalog ORDER BY permission_key LIMIT 1""",
               (accountant, admin))
    # AG-04: one agent proposal, so the agent routes are walked with a real id of each company.
    bills = ensure_agent_users(db, tenant)["bills"]
    proposal = ledger.append_action(
        db, bills, action="document.submit_for_review", effect_class="status", tier="tier3",
        subject=("document", str(document)), arguments={"documentId": str(document)}, reasons=[f"{marker} proposal"])
    # EVD-01: one evidence pack, so its routes are walked with a real id of each company.
    content = f"{marker} pack".encode()
    digest = hashlib.sha256(content).hexdigest()
    db.execute("""INSERT INTO evidence_packs(tenant_id,template,bank_account_ref,ledger_account_id,period_end,version,
        input_sha256,workbook_sha256,pdf_sha256,workbook,pdf,document_ids,review_status,action_id,built_by)
        VALUES (%s,'bank_reconciliation',%s,%s,'2026-08-31',1,%s,%s,%s,%s,%s,%s,'pending',%s,%s)""",
               (tenant, f"{marker}-acct", accounts[0], digest, digest, digest, content, content, [document],
                proposal["id"], admin))
    return {"id": tenant, "marker": marker, "admin": admin, "accountant": accountant}


def _tenant_tables(db):
    return [r["table_name"] for r in db.execute("""SELECT c.table_name FROM information_schema.columns c
        JOIN information_schema.tables t ON t.table_name=c.table_name AND t.table_schema=c.table_schema
        WHERE c.table_schema='public' AND c.column_name='tenant_id' AND t.table_type='BASE TABLE'
        ORDER BY 1""").fetchall()]


def _fingerprint(db, company):
    """Every id the company owns: rows with its tenant_id, and the rows that hang off its documents and users."""
    tenant = company["id"]
    ids = {str(tenant)}
    for table in _tenant_tables(db):
        has_id = db.execute("""SELECT 1 FROM information_schema.columns WHERE table_schema='public'
            AND table_name=%s AND column_name='id' AND data_type='uuid'""", (table,)).fetchone()
        if has_id:
            ids |= {r["id"] for r in db.execute(
                sql.SQL("SELECT id::text AS id FROM {} WHERE tenant_id=%s").format(sql.Identifier(table)), (tenant,))}
    for query in (("SELECT re.id::text AS id FROM raw_extractions re JOIN documents d ON d.id=re.document_id "
                  "WHERE d.tenant_id=%s"),
                  ("SELECT fp.id::text AS id FROM field_predictions fp JOIN documents d ON d.id=fp.document_id "
                  "WHERE d.tenant_id=%s"),
                  ("SELECT li.id::text AS id FROM line_items li JOIN documents d ON d.id=li.document_id "
                  "WHERE d.tenant_id=%s"),
                  "SELECT n.id::text AS id FROM notifications n JOIN users u ON u.id=n.user_id WHERE u.tenant_id=%s"):
        ids |= {r["id"] for r in db.execute(query, (tenant,))}
    return {value.lower() for value in ids}


def _snapshot(db, tenant):
    """Row count and content hash of each of the company's tables, its own tenants row included."""
    out = {}
    for table in _tenant_tables(db):
        row = db.execute(sql.SQL("""SELECT count(*) AS n, md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), ''))
            AS h FROM {} x WHERE tenant_id=%s""").format(sql.Identifier(table)), (tenant,)).fetchone()
        out[table] = (row["n"], row["h"])
    out["tenants"] = db.execute("SELECT md5(t::text) AS h FROM tenants t WHERE id=%s", (tenant,)).fetchone()["h"]
    return out


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = "sec03_isolation_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {"DATABASE_URL": target, "DB_POOL_SIZE": "4", "S3_BUCKET": "",
                       "AUTH_SECRET": "synthetic-auth-secret-for-sec03-isolation-tests",
                       "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
        patch.setenv(key, value)

    @contextmanager
    def connect():
        with psycopg.connect(target, row_factory=dict_row) as db:
            yield db

    try:
        with connect() as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with connect() as db:
            a, b = _seed_company(db, "alpha"), _seed_company(db, "bravo")
            super_admin = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (NULL,'SEC-03 Super Admin','super.sec03@example.test','super_admin','active',false)
                RETURNING id""").fetchone()["id"]
            sessions = {label: db.execute("""INSERT INTO support_sessions(admin_id,tenant_id,reason,expires_at)
                VALUES (%s,%s,'SEC-03 isolation test',now()+interval '1 hour') RETURNING id""",
                (super_admin, company["id"])).fetchone()["id"] for label, company in (("a", a), ("b", b))}
            a["fingerprint"], b["fingerprint"] = _fingerprint(db, a), _fingerprint(db, b)
        client = TestClient(main.app, base_url="http://testserver.local", raise_server_exceptions=False)
        yield {"connect": connect, "a": a, "b": b, "super_admin": super_admin, "support": sessions, "client": client}
    finally:
        patch.undo()
        _close_idle_connections()  # the app's pool is process-wide; leave none open on the dropped database
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _close_idle_connections():
    while True:
        try:
            conn, _ = app_connection._idle.get_nowait()
        except queue.Empty:
            return
        conn.close()


# ------------------------------------------------------------------------------------------------ the walk

class Actor:
    """A signed-in person: a real web session row and access cookie, as sign-in writes them (no second factor)."""

    def __init__(self, world, user_id, support_session=None):
        self.world, self.user_id, self.support_session = world, user_id, support_session
        self.headers = self.fresh()

    def fresh(self):
        session_id = str(uuid.uuid4())
        with self.world["connect"]() as db:
            db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
                VALUES (%s,%s,%s,now()+interval '2 hours')""", (session_id, uuid.uuid4().hex, self.user_id))
        headers = {**HEADERS, "Cookie": f"{main.ACCESS}={main.create_access_token(str(self.user_id), session_id)}"}
        if self.support_session:
            headers[main.SUPPORT_SESSION_HEADER] = str(self.support_session)
        self.headers = headers
        return headers

    def call(self, method, path, *, params=None, body=None, fresh=False):
        headers = self.fresh() if fresh else self.headers
        return self.world["client"].request(method, path, params=params, json=body, headers=headers)


def _decode(response) -> str:
    data = response.content or b""
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return " ".join(archive.read(n).decode("utf-8", "ignore") for n in archive.namelist())
        except zipfile.BadZipFile:
            pass
    if data[:4] == b"%PDF":
        parts = [data.decode("latin-1")]
        for stream in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
            try:
                parts.append(zlib.decompress(stream).decode("latin-1"))
            except zlib.error:
                pass
        return " ".join(parts)
    return data.decode("utf-8", "ignore")


def _leaks(response, company, sent):
    """The company's ids and marker in an answer, leaving out ids the request itself carried (echoes)."""
    body = _decode(response).lower()
    hits = {found for found in (m.lower() for m in UUID_RE.findall(body))
            if found in company["fingerprint"] and found not in sent}
    if company["marker"] in body:
        hits.add(company["marker"])
    return hits


def _value(db, param, tenant):
    for query in PARAM_SOURCES.get(param, []):
        row = db.execute(query, {"t": tenant}).fetchone()
        if row:
            return str(next(iter(row.values())))
    return None


def _path_values(db, route, tenant):
    names = [p.name for p in route.dependant.path_params]
    values = {}
    for pair, query in PAIR_SOURCES.items():
        if all(name in names for name in pair):
            row = db.execute(query, {"t": tenant}).fetchone()
            if row:
                values.update(zip(pair, map(str, row.values())))
    for name in names:
        if name not in values:
            values[name] = FIXED_VALUES.get(name) or _value(db, name, tenant) or PLACEHOLDER
    return values


def _query_values(db, route, tenant):
    params = {}
    for field in route.dependant.query_params:
        if field.name in QUERY_SOURCES:
            params[field.name] = _value(db, QUERY_SOURCES[field.name], tenant) or PLACEHOLDER
        elif field.field_info.is_required():  # pydantic's public API; FastAPI 0.136 dropped ModelField.required
            params[field.name] = "2026-08-31" if "date" in str(field.field_info.annotation).lower() else "sec03"
    return params


def _example(name, annotation, ids):
    lowered = name.lower()
    if lowered in {"tenantid", "tenant_id", "companyid"}:
        return ids["tenant_id"]
    if lowered.endswith("ids"):
        return [ids["document_id"]]
    if lowered.endswith("id"):
        return ids.get(re.sub(r"_?id$", "_id", lowered), ids["document_id"])
    text = str(annotation)
    if "bool" in text:
        return False
    if "int" in text:
        return 1
    if "float" in text or "Decimal" in text:
        return "1.00"
    if "date" in text:
        return "2026-08-15"
    if "list" in text.lower():
        return []
    if "dict" in text.lower():
        return {}
    return "sec03"


def _body(route, ids):
    params = route.dependant.body_params
    if not params:
        return None
    if len(params) == 1:
        model = params[0].field_info.annotation
        fields = getattr(model, "model_fields", None)
        if fields is None:
            return _example(params[0].name, model, ids)
        return {name: _example(name, field.annotation, ids) for name, field in fields.items()}
    return {p.name: _example(p.name, p.field_info.annotation, ids) for p in params}


def _routes():
    return [(route, method) for route in main.app.routes if isinstance(route, APIRoute)
            for method in sorted(route.methods)]


def walk(world, actor, target, *, own=None, reads_only=False, skip=frozenset()):
    """Call every registered route method with the target company's ids. Returns calls, leaks and confirmations."""
    report = {"calls": 0, "leaks": [], "confirmed": set(), "own_data": set(), "called": set()}
    with world["connect"]() as db:
        ids = {name: _value(db, name, target["id"]) or PLACEHOLDER for name in PARAM_SOURCES}
        for route, method in _routes():
            if (method, route.path) in skip or (reads_only and method not in {"GET", "HEAD"}):
                continue
            is_read = method in {"GET", "HEAD"}
            if own and is_read and route.dependant.path_params:
                mine = actor.call(method, route.path.format(**_path_values(db, route, own["id"])),
                                  params=_query_values(db, route, own["id"]))
                report["calls"] += 1
                if 200 <= mine.status_code < 300:
                    report["confirmed"].add((method, route.path))
                    if _leaks(mine, own, set()):
                        report["own_data"].add((method, route.path))
            path_values = _path_values(db, route, target["id"])
            params = _query_values(db, route, target["id"])
            body = None if is_read else _body(route, ids)
            response = actor.call(method, route.path.format(**path_values), params=params, body=body,
                                  fresh=not is_read)  # a write may sign the session out
            report["calls"] += 1
            report["called"].add((method, route.path))
            sent = {str(v).lower() for v in (*path_values.values(), *params.values())}
            if body is not None:
                sent |= {str(v).lower() for v in ids.values()}
            hits = _leaks(response, target, sent)
            if hits:
                report["leaks"].append((method, route.path, response.status_code, sorted(hits)))
            if own and is_read and not route.dependant.path_params and _leaks(response, own, set()):
                report["own_data"].add((method, route.path))
    return report


def _registered():
    return {(method, route.path) for route, method in _routes()}


# ------------------------------------------------------------------------------------------------ the tests

def test_a_second_company_user_reads_and_changes_none_of_the_first_companys_rows(world):
    a, b = world["a"], world["b"]
    with world["connect"]() as db:
        before = _snapshot(db, a["id"])
    report = walk(world, Actor(world, b["admin"]), a, own=b)
    with world["connect"]() as db:
        after = _snapshot(db, a["id"])

    assert report["called"] == _registered(), "every registered route method is called"
    assert report["leaks"] == []
    assert {table for table in before if before[table] != after[table]} == set()
    # The scan sees a company's data when it is there: B's own rows come back on B's own routes.
    assert {("GET", "/api/documents"), ("GET", "/api/audit"), ("GET", "/api/exceptions"),
            ("GET", "/api/processing/jobs"), ("GET", "/api/users")} <= report["own_data"]
    assert len(report["confirmed"]) >= 15, sorted(report["confirmed"])


def test_a_super_admin_with_no_support_session_reads_and_changes_none_of_a_companys_rows(world):
    a = world["a"]
    with world["connect"]() as db:
        before = _snapshot(db, a["id"])
    report = walk(world, Actor(world, world["super_admin"]), a, skip=PLATFORM_WRITES)
    with world["connect"]() as db:
        after = _snapshot(db, a["id"])

    registered = _registered()
    assert PLATFORM_WRITES <= registered and set(PLATFORM_READS) <= registered, "the platform lists name real routes"
    assert report["called"] == registered - PLATFORM_WRITES
    assert [leak for leak in report["leaks"] if (leak[0], leak[1]) not in PLATFORM_READS] == []
    assert {table for table in before if before[table] != after[table]} == set()


@pytest.mark.parametrize("path", [*CLOSED_LISTS, "/api/processing/jobs/{job}"])
def test_the_closed_lists_refuse_a_super_admin_without_a_session_with_a_code_and_the_request_id(world, path):
    with world["connect"]() as db:
        job = db.execute("SELECT id FROM pending_jobs WHERE tenant_id=%s", (world["a"]["id"],)).fetchone()["id"]
    response = Actor(world, world["super_admin"]).call("GET", path.format(job=job))
    assert response.status_code == 403, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "SUPPORT_SESSION_REQUIRED"
    assert detail["requestId"] == response.headers["X-Request-ID"]


def test_a_support_session_reads_its_own_company_and_no_other(world):
    a, b = world["a"], world["b"]
    inside_a = Actor(world, world["super_admin"], world["support"]["a"])
    for path in ("/api/audit", "/api/exceptions", "/api/ai-audit", "/api/processing/jobs", "/api/users"):
        response = inside_a.call("GET", path)
        assert response.status_code == 200, (path, response.text)
        assert _leaks(response, a, set()), f"{path} shows the session's company"
        assert not _leaks(response, b, set()), f"{path} shows no other company"
    # Naming another company in the request is refused, with a code and the request ID.
    for path in ("/api/records/metadata", "/api/users"):
        response = inside_a.call("GET", path, params={"tenant_id": str(b["id"])})
        assert response.status_code == 403, path
        assert response.json()["detail"]["code"] == "SUPPORT_SESSION_OTHER_COMPANY"
        assert response.json()["detail"]["requestId"] == response.headers["X-Request-ID"]


ACCOUNT_LIST_FIELDS = {"id", "tenantId", "name", "email", "role", "status"}


def test_without_a_session_a_super_admin_lists_accounts_and_no_other_field(world):
    a, b, root = world["a"], world["b"], Actor(world, world["super_admin"])
    with world["connect"]() as db:
        people = {str(r["id"]): r for r in db.execute("SELECT * FROM users WHERE role<>'agent'").fetchall()}
        assert db.execute("SELECT 1 FROM users WHERE role='agent' AND tenant_id=%s", (a["id"],)).fetchone()
    response = root.call("GET", "/api/users")
    assert response.status_code == 200, response.text
    assert {row["id"] for row in response.json()} == set(people)
    for row in response.json():
        person = people[row["id"]]
        assert row == {"id": str(person["id"]), "tenantId": str(person["tenant_id"]) if person["tenant_id"] else None,
                       "name": person["name"], "email": person["email"], "role": person["role"].upper(),
                       "status": person["status"].upper()}
    of_b = root.call("GET", "/api/users", params={"tenant_id": str(b["id"])}).json()
    assert of_b and {row["tenantId"] for row in of_b} == {str(b["id"])}
    assert all(set(row) == ACCOUNT_LIST_FIELDS for row in of_b)
    assert root.call("GET", "/api/users", params={"tenant_id": "not-an-id"}).status_code == 422
    # The people of a company, and a Super Admin inside a session, still get the whole answer for that company only.
    for actor in (Actor(world, a["admin"]), Actor(world, world["super_admin"], world["support"]["a"])):
        rows = actor.call("GET", "/api/users").json()
        assert {row["tenantId"] for row in rows} == {str(a["id"])} and all("lastLogin" in row for row in rows)


def test_only_the_account_list_itself_is_open_without_a_session(world):
    a, root = world["a"], Actor(world, world["super_admin"])
    person = f"/api/users/{a['accountant']}"
    for method, path, code in (("GET", person, "SUPPORT_SESSION_REQUIRED"),
                               ("GET", f"{person}/permissions", "SUPPORT_SESSION_REQUIRED"),
                               ("POST", "/api/users", "SUPPORT_READ_ONLY"),
                               ("PATCH", f"{person}/status", "SUPPORT_READ_ONLY"),
                               ("PATCH", f"{person}/credentials", "SUPPORT_READ_ONLY"),
                               ("POST", "/api/users/invitations", "SUPPORT_READ_ONLY")):
        response = root.call(method, path, body={} if method != "GET" else None)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["detail"]["code"] == code, (method, path)
    # A session that is not valid is refused, not treated as none.
    for session in ("not-a-session", str(uuid.uuid4())):
        response = Actor(world, world["super_admin"], session).call("GET", "/api/users")
        assert (response.status_code, response.json()["detail"]["code"]) == (403, "SUPPORT_SESSION_INVALID")


def test_a_super_admin_still_resends_a_company_admins_invitation_without_a_session(world, monkeypatch):
    """The one platform write under /api/users. It must not need a support session (SPK-05 platform list)."""
    from services.routes.admin import routes as admin_routes

    sent = []
    monkeypatch.setattr(admin_routes, "send_invitation_email", lambda recipient, **_: sent.append(recipient))
    with world["connect"]() as db:
        invited = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
            VALUES (%s,'SEC-03 invited admin','invited.sec03@example.test','local_admin','invited',true)
            RETURNING id""", (world["b"]["id"],)).fetchone()["id"]
    try:
        response = Actor(world, world["super_admin"]).call("POST", f"/api/users/{invited}/resend-invitation",
                                                           fresh=True)
        assert response.status_code == 200, response.text
        assert sent == ["invited.sec03@example.test"]
    finally:
        with world["connect"]() as db:
            db.execute("DELETE FROM auth_tokens WHERE user_id=%s", (invited,))
            db.execute("DELETE FROM users WHERE id=%s", (invited,))


def test_support_mode_stays_read_only_with_a_code_and_the_request_id(world):
    with world["connect"]() as db:
        exception = db.execute("SELECT id FROM exceptions WHERE tenant_id=%s", (world["a"]["id"],)).fetchone()["id"]
    inside_a = Actor(world, world["super_admin"], world["support"]["a"])
    response = inside_a.call("PATCH", f"/api/exceptions/{exception}/resolve", body={"note": "sec03"})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SUPPORT_READ_ONLY"
    assert response.json()["detail"]["requestId"] == response.headers["X-Request-ID"]


def test_a_super_admin_cannot_set_a_stored_permission_in_any_company(world):
    a = world["a"]
    path = f"/api/users/{a['accountant']}/permissions"
    with world["connect"]() as db:
        key = db.execute("SELECT permission_key FROM permission_catalog ORDER BY permission_key DESC LIMIT 1"
                         ).fetchone()["permission_key"]
        before = db.execute("SELECT count(*) AS n FROM user_permissions WHERE user_id=%s", (a["accountant"],)).fetchone()
    for actor in (Actor(world, world["super_admin"]), Actor(world, world["super_admin"], world["support"]["a"])):
        response = actor.call("PATCH", path, body={"permissionKey": key, "granted": True})
        assert response.status_code == 403, response.text
        assert response.json()["detail"]["code"] == "SUPER_ADMIN_NOT_ALLOWED"
        assert response.json()["detail"]["requestId"] == response.headers["X-Request-ID"]
    with world["connect"]() as db:
        assert db.execute("SELECT count(*) AS n FROM user_permissions WHERE user_id=%s",
                          (a["accountant"],)).fetchone() == before
    # The company's own admin still can.
    assert Actor(world, a["admin"]).call("PATCH", path, body={"permissionKey": key, "granted": True}).status_code == 200


def test_the_platform_health_count_needs_no_session_and_shows_no_rows(world):
    response = Actor(world, world["super_admin"]).call("GET", "/api/processing/health")
    assert response.status_code == 200, response.text
    assert isinstance(response.json()["pendingJobs"], int)
    assert not _leaks(response, world["a"], set()) and not _leaks(response, world["b"], set())


def test_a_company_role_with_no_company_is_refused_not_scoped_to_every_company():
    with pytest.raises(main.HTTPException) as refused:
        main.tenant_scope({"role": "accountant", "tenant_id": None})
    assert refused.value.status_code == 403
    assert refused.value.detail["code"] == "COMPANY_REQUIRED" and refused.value.detail["requestId"]
    assert main.tenant_scope({"role": "super_admin", "tenant_id": None}) is None


def test_the_walk_finds_a_leak_when_the_company_filter_is_removed(world, monkeypatch):
    """The measure of SEC-03: the walk fails when a filter is removed. Here every company filter that reads
    `tenant_scope` is opened at once, as a forgotten filter would be; the read walk must then report A's rows."""
    def unfiltered(user):
        return None

    for module in list(sys.modules.values()):
        if getattr(module, "tenant_scope", None) is main.tenant_scope:
            monkeypatch.setattr(module, "tenant_scope", unfiltered)
    report = walk(world, Actor(world, world["b"]["admin"]), world["a"], reads_only=True)
    assert ("GET", "/api/documents") in {(method, path) for method, path, *_ in report["leaks"]}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="SEC-03 follow-up: GET /api/records/metadata ignores the support session's "
                                       "company when no tenant_id is named (services/routes/documents/routes.py, "
                                       "outside SEC-03's Touches)")
def test_records_metadata_in_a_support_session_shows_only_that_company(world):
    response = Actor(world, world["super_admin"], world["support"]["b"]).call("GET", "/api/records/metadata")
    assert response.status_code == 200
    assert not _leaks(response, world["a"], set())


def test_every_walked_path_parameter_has_a_source():
    """A path parameter with no source is walked with a placeholder id, which proves nothing. Name it here."""
    known = set(PARAM_SOURCES) | set(FIXED_VALUES) | {name for pair in PAIR_SOURCES for name in pair}
    used = {p.name for route, _ in _routes() for p in route.dependant.path_params}
    assert used - known == set(), "add a source for these path parameters"
