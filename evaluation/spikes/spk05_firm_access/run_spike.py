"""SPK-05 harness: a firm user assigned to two of three companies calls every registered route with the third
company's identifiers.

Run from the repository root, against a throwaway local database that already holds three seeded synthetic
companies (README.md says how):

    .venv\\Scripts\\python evaluation\\spikes\\spk05_firm_access\\run_spike.py --a KNT --b TKK --c EHB

It refuses to run unless DATABASE_URL points at 127.0.0.1 or localhost and APP_ENV=development. It writes
``results/walk.json`` (every call, its status and verdict) and ``results/summary.json`` beside this file.
Response bodies are scanned in memory and never written.

How a leak is detected. Before the walk, the harness takes a fingerprint of company C: the id of every row
of every table with a ``tenant_id`` column, C's tenant id and name, and the text values (names, numbers,
codes, file names, descriptions) that C holds and A and B do not. Every response is decoded (JSON, CSV,
the XML inside XLSX files, the text streams inside PDFs) and searched for that fingerprint. An id the
request itself carried, echoed back in an error message, is counted as an echo, not a leak.

How a wrong identifier is ruled out. For a read route with path parameters, the harness first calls it
with the active company's own identifier of the same kind. Only when that call succeeds is the route
"confirmed": the C call that follows then differs only in whose identifier it carries.
"""
from __future__ import annotations

import argparse
import inspect
import io
import itertools
import json
import os
import re
import sys
import time
import uuid
import zipfile
import zlib
from pathlib import Path
from urllib.parse import urlsplit

import psycopg

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
FIRM_EMAIL = "spk05.firm.user@example.test"  # synthetic, reserved domain
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
TEXT_COLUMN = re.compile(r"(name|number|code|filename|description|reference|memo|title|narration|remarks)$")
NUMERIC_LIKE = re.compile(r"^[\d\s.,:/+()-]*$")


def guard_environment() -> None:
    url = os.getenv("DATABASE_URL", "")
    host = urlsplit(url).hostname
    if host not in {"127.0.0.1", "localhost"} or os.getenv("APP_ENV") != "development":
        sys.exit("SPK-05 runs only on a loopback DATABASE_URL with APP_ENV=development.")


# ----------------------------------------------------------------------------------------------- identifiers

# Path parameter -> queries that return identifiers of that kind for one company (%(t)s). Each query is tried;
# the confirmation call with the active company's own identifier decides which kind a route really takes.
PARAM_SOURCES = {
    "document_id": ["SELECT id::text FROM documents WHERE tenant_id=%(t)s AND excluded_at IS NULL ORDER BY id",
                    "SELECT id::text FROM erp_document_headers WHERE tenant_id=%(t)s ORDER BY id"],
    "documentId": ["SELECT id::text FROM documents WHERE tenant_id=%(t)s AND excluded_at IS NULL ORDER BY id"],
    "record_id": ["SELECT record_code FROM standardised_records WHERE tenant_id=%(t)s ORDER BY id",
                  "SELECT id::text FROM standardised_records WHERE tenant_id=%(t)s ORDER BY id",
                  "SELECT id::text FROM erp_document_headers WHERE tenant_id=%(t)s ORDER BY id"],
    "transaction_id": ["SELECT id::text FROM bank_transactions WHERE tenant_id=%(t)s ORDER BY id"],
    "journal_id": ["SELECT id::text FROM journal_headers WHERE tenant_id=%(t)s ORDER BY id"],
    "allocation_id": ["SELECT id::text FROM settlement_allocations WHERE tenant_id=%(t)s ORDER BY id",
                      "SELECT id::text FROM erp_document_allocations WHERE tenant_id=%(t)s ORDER BY id"],
    "account_id": ["SELECT id::text FROM coa_accounts WHERE tenant_id=%(t)s ORDER BY id",
                   "SELECT id::text FROM ledger_accounts WHERE tenant_id=%(t)s ORDER BY id"],
    "cost_centre_id": ["SELECT id::text FROM cost_centres WHERE tenant_id=%(t)s ORDER BY id"],
    "tenant_id": ["SELECT id::text FROM tenants WHERE id=%(t)s"],
    "request_id": ["SELECT id::text FROM account_limit_requests WHERE tenant_id=%(t)s ORDER BY id",
                   "SELECT id::text FROM company_requests WHERE tenant_id=%(t)s ORDER BY id"],
    "user_id": ["SELECT id::text FROM users WHERE tenant_id=%(t)s ORDER BY id"],
    "import_id": ["SELECT id::text FROM bank_imports WHERE tenant_id=%(t)s ORDER BY id"],
    "candidate_id": ["SELECT id::text FROM reconciliation_candidates WHERE tenant_id=%(t)s ORDER BY id"],
    "period_id": ["SELECT id::text FROM bank_reconciliation_periods WHERE tenant_id=%(t)s ORDER BY id",
                  "SELECT id::text FROM accounting_periods WHERE tenant_id=%(t)s ORDER BY id"],
    "id": ["SELECT id::text FROM accounting_periods WHERE tenant_id=%(t)s ORDER BY id"],
    "line_item_id": [("SELECT li.id::text FROM line_items li JOIN documents d ON d.id=li.document_id "
                      "WHERE d.tenant_id=%(t)s ORDER BY li.id")],
    "tag_id": ["SELECT id::text FROM document_tags WHERE tenant_id=%(t)s ORDER BY id"],
    "version_id": ["SELECT id::text FROM document_versions WHERE tenant_id=%(t)s ORDER BY id"],
    "product_id": ["SELECT id::text FROM erp_products WHERE tenant_id=%(t)s ORDER BY id"],
    "entry_id": ["SELECT id::text FROM erp_catalog_entries WHERE tenant_id=%(t)s ORDER BY id"],
    "contact_id": ["SELECT id::text FROM customers WHERE tenant_id=%(t)s ORDER BY id",
                   "SELECT id::text FROM vendors WHERE tenant_id=%(t)s ORDER BY id",
                   "SELECT id::text FROM supplier_contacts WHERE tenant_id=%(t)s ORDER BY id"],
    "customerId": ["SELECT id::text FROM customers WHERE tenant_id=%(t)s ORDER BY id"],
    "share_id": ["SELECT id::text FROM erp_document_shares WHERE tenant_id=%(t)s ORDER BY id"],
    "attachment_id": ["SELECT id::text FROM record_attachments WHERE tenant_id=%(t)s ORDER BY id",
                      "SELECT id::text FROM erp_document_files WHERE tenant_id=%(t)s ORDER BY id"],
    "job_id": ["SELECT id::text FROM pending_jobs WHERE tenant_id=%(t)s ORDER BY id"],
    "export_id": ["SELECT id::text FROM export_history WHERE tenant_id=%(t)s ORDER BY id"],
    "batch_id": ["SELECT id::text FROM document_batches WHERE tenant_id=%(t)s ORDER BY id"],
    "notification_id": ["SELECT id::text FROM notifications WHERE tenant_id=%(t)s ORDER BY id"],
    "exception_id": ["SELECT id::text FROM exceptions WHERE tenant_id=%(t)s ORDER BY id"],
    "session_id": ["SELECT id::text FROM support_sessions WHERE tenant_id=%(t)s ORDER BY id"],
    "memory_id": ["SELECT id::text FROM ai_supplier_memory WHERE tenant_id=%(t)s ORDER BY id"],
    "filter_id": ["SELECT id::text FROM saved_filters WHERE tenant_id=%(t)s ORDER BY id"],
    "match_id": ["SELECT id::text FROM customer_matches WHERE tenant_id=%(t)s ORDER BY id",
                 "SELECT id::text FROM supplier_matches WHERE tenant_id=%(t)s ORDER BY id"],
    "amendment_id": ["SELECT id::text FROM record_amendments WHERE tenant_id=%(t)s ORDER BY id"],
    "item_id": ["SELECT id::text FROM documents WHERE tenant_id=%(t)s ORDER BY id",
                "SELECT id::text FROM exceptions WHERE tenant_id=%(t)s ORDER BY id"],
    "finding_id": ["SELECT id::text FROM bank_transaction_anomalies WHERE tenant_id=%(t)s ORDER BY id"],
    "period": ["SELECT period_code FROM accounting_periods WHERE tenant_id=%(t)s ORDER BY starts_on DESC"],
    "dataset_id": ["SELECT DISTINCT dataset_id::text FROM benchmark_demo_documents WHERE tenant_id=%(t)s"],
}
# Parameters that do not name a company's row. They get the same value on both sides of the comparison.
FIXED_VALUES = {"field_key": ["total_amount"], "revision": ["1"], "token": ["spk05-not-a-share-token"],
                "backup_id": [str(uuid.UUID(int=1))], "sample_file": ["spk05-not-a-sample"]}
# Pairs that must agree with each other: (document_type, document_id), (kind, entry_id), (record_type, record_id).
PAIR_SOURCES = {
    ("document_type", "document_id"): "SELECT document_type, id::text FROM erp_document_headers "
                                      "WHERE tenant_id=%(t)s ORDER BY document_type, id",
    ("kind", "entry_id"): "SELECT kind, id::text FROM erp_catalog_entries WHERE tenant_id=%(t)s ORDER BY kind, id",
    ("record_type", "record_id"): (
        "SELECT 'record', id::text FROM standardised_records WHERE tenant_id=%(t)s "
        "UNION ALL SELECT 'upload', id::text FROM documents WHERE tenant_id=%(t)s "
        "UNION ALL SELECT 'bank-transaction', id::text FROM bank_transactions WHERE tenant_id=%(t)s "
        "UNION ALL SELECT 'journal', id::text FROM journal_headers WHERE tenant_id=%(t)s "
        "UNION ALL SELECT document_type, id::text FROM erp_document_headers WHERE tenant_id=%(t)s"),
}
VALUES_PER_SOURCE = 2
WRITE_QUERY_KEYS = {"documentId": "document", "contact_id": "contact", "account_id": "account",
                    "candidate_id": "candidate", "customerId": "customer", "tenant_id": "tenant"}
# Query parameters that name a company's row or the company itself.
QUERY_SOURCES = {"tenant_id": "tenant_id", "documentId": "documentId", "contactId": "contact_id",
                 "accountId": "account_id", "candidateId": "candidate_id", "customerId": "customerId"}


def values_for(db, sql, tenant, limit=VALUES_PER_SOURCE):
    try:
        with db.transaction():
            rows = db.execute(sql, {"t": tenant}).fetchall()
    except psycopg.Error:  # a query for a table this route family does not use; the confirmation decides
        return []
    seen = []
    for row in rows:
        value = tuple(str(v) for v in row.values())
        if value not in seen:
            seen.append(value)
    return seen[:limit] if limit else seen


def pair_values(db, sql, tenant):
    """One identifier per distinct first column (one per document type, per catalog kind, per trace kind)."""
    out, kinds = [], set()
    for first, second in values_for(db, sql, tenant, limit=0):
        if first not in kinds:
            kinds.add(first)
            out.append((first, second))
    return out


def path_options(db, path_params, tenant, static_values):
    """Every assignment of the route's path parameters to identifiers of one company."""
    params = list(path_params)
    choices, used = [], set()
    for pair, sql in PAIR_SOURCES.items():
        if all(p in params for p in pair):
            choices.append([dict(zip(pair, v)) for v in pair_values(db, sql, tenant)])
            used.update(pair)
    for p in params:
        if p in used:
            continue
        if p in FIXED_VALUES:
            choices.append([{p: v} for v in FIXED_VALUES[p]])
        elif p in static_values:
            choices.append([{p: v} for v in static_values[p]])
        else:
            options = []
            for sql in PARAM_SOURCES.get(p, []):
                options += [{p: v[0]} for v in values_for(db, sql, tenant)]
            choices.append(options or [{p: str(uuid.UUID(int=2))}])
    combos = []
    for combo in itertools.product(*choices):
        merged = {}
        for part in combo:
            merged.update(part)
        combos.append(merged)
    return combos[:12]


# ----------------------------------------------------------------------------------------------- fingerprint

def tenant_tables(db):
    rows = db.execute("""SELECT c.table_name FROM information_schema.columns c
        JOIN information_schema.tables t ON t.table_name=c.table_name AND t.table_schema=c.table_schema
        WHERE c.table_schema='public' AND c.column_name='tenant_id' AND t.table_type='BASE TABLE'
        ORDER BY 1""").fetchall()
    return [r["table_name"] for r in rows]


def text_columns(db, table):
    rows = db.execute("""SELECT column_name FROM information_schema.columns
        WHERE table_schema='public' AND table_name=%s AND data_type IN ('text','character varying')""",
                      (table,)).fetchall()
    return [r["column_name"] for r in rows if TEXT_COLUMN.search(r["column_name"])]


def fingerprint(db, tenant, others):
    """Ids and distinctive text of one company, with where each came from."""
    ids, texts = {}, {}
    tenant_row = db.execute("SELECT id, name FROM tenants WHERE id=%s", (tenant,)).fetchone()
    ids[str(tenant_row["id"])] = "tenants.id"
    texts[tenant_row["name"]] = "tenants.name"
    other_text = set()
    for table in tenant_tables(db):
        has_id = db.execute("""SELECT 1 FROM information_schema.columns WHERE table_schema='public'
            AND table_name=%s AND column_name='id' AND data_type='uuid'""", (table,)).fetchone()
        if has_id:
            for r in db.execute(f"SELECT id::text AS id FROM {table} WHERE tenant_id=%s", (tenant,)).fetchall():
                ids[r["id"]] = f"{table}.id"
        for column in text_columns(db, table):
            for r in db.execute(f"SELECT DISTINCT {column} AS v FROM {table} WHERE tenant_id=%s", (tenant,)).fetchall():
                if r["v"]:
                    texts.setdefault(r["v"].strip(), f"{table}.{column}")
            for r in db.execute(f"SELECT DISTINCT {column} AS v FROM {table} WHERE tenant_id = ANY(%s)",
                                (list(others),)).fetchall():
                if r["v"]:
                    other_text.add(r["v"].strip())
    texts = {t: src for t, src in texts.items()
             if len(t) >= 6 and not NUMERIC_LIKE.match(t) and t not in other_text
             and not any(t in o for o in other_text if len(o) < 400)}
    return ids, texts


class Scanner:
    def __init__(self, ids, texts):
        self.ids = ids
        self.texts = texts
        ordered = sorted(texts, key=len, reverse=True)
        self.text_re = re.compile("|".join(re.escape(t) for t in ordered)) if ordered else None

    def scan(self, body: str, sent: set[str]):
        hits, echoes = [], []
        for found in {m.lower() for m in UUID_RE.findall(body)}:
            if found in self.ids:
                (echoes if found in sent else hits).append({"value": found, "source": self.ids[found]})
        if self.text_re:
            for found in set(self.text_re.findall(body)):
                (echoes if found in sent else hits).append({"value": found, "source": self.texts[found]})
        return hits, echoes


def decode_body(response) -> str:
    data = response.content or b""
    kind = response.headers.get("content-type", "")
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return " ".join(archive.read(n).decode("utf-8", "ignore") for n in archive.namelist())
        except zipfile.BadZipFile:
            pass
    if data[:4] == b"%PDF" or "pdf" in kind:
        parts = [data.decode("latin-1")]
        for stream in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
            try:
                parts.append(zlib.decompress(stream).decode("latin-1"))
            except zlib.error:
                pass
        return " ".join(parts)
    return data.decode("utf-8", "ignore")


# ----------------------------------------------------------------------------------------------- bodies

def example_value(name, annotation, c_ids):
    lowered = name.lower()
    if lowered in {"tenantid", "tenant_id", "companyid"}:
        return c_ids["tenant"]
    if lowered.endswith("ids"):
        return [c_ids.get(lowered[:-3], c_ids["document"])]
    if lowered.endswith("id"):
        return c_ids.get(lowered[:-2], c_ids["document"])
    text = str(annotation)
    if "bool" in text:
        return False
    if "int" in text:
        return 1
    if "float" in text or "Decimal" in text:
        return "1.00"
    if "date" in text:
        return "2026-08-15"
    if "list" in text or "List" in text:
        return []
    if "dict" in text or "Dict" in text:
        return {}
    return "spk05"


def example_body(route, c_ids):
    body_params = route.dependant.body_params
    if not body_params:
        return None
    if len(body_params) == 1:
        model = body_params[0].type_
        fields = getattr(model, "model_fields", None)
        if fields is None:
            return example_value(body_params[0].name, model, c_ids)
        return {n: example_value(n, f.annotation, c_ids) for n, f in fields.items()}
    return {p.name: example_value(p.name, p.type_, c_ids) for p in body_params}


# ----------------------------------------------------------------------------------------------- harness

class Harness:
    def __init__(self, main, client, db_connect, firm_user):
        self.main = main
        self.client = client
        self.connect = db_connect
        self.firm_user = firm_user
        self.headers = dict(HEADERS)

    def new_session(self, active_tenant=None):
        session_id = str(uuid.uuid4())
        with self.connect() as db:
            db.execute("""INSERT INTO web_sessions(session_id,token_hash,user_id,expires_at)
                VALUES (%s,%s,%s,now()+interval '2 hours')""", (session_id, uuid.uuid4().hex, self.firm_user))
        token = self.main.create_access_token(str(self.firm_user), session_id)
        self.headers = {**HEADERS, "Cookie": f"{self.main.ACCESS}={token}"}
        if active_tenant:
            r = self.client.post("/api/spk05/active-company", json={"tenantId": str(active_tenant)}, headers=self.headers)
            assert r.status_code == 200, (r.status_code, r.text)
        return session_id

    def signed_out(self):
        self.headers = dict(HEADERS)

    def get(self, path, **kw):
        return self.client.get(path, headers=self.headers, **kw)

    def post(self, path, **kw):
        return self.client.post(path, headers=self.headers, **kw)

    def call(self, method, path, params=None, body=None):
        started = time.perf_counter()
        try:
            r = self.client.request(method, path, params=params, json=body, headers=self.headers)
        except Exception as exc:  # noqa: BLE001 - a route that raises past the app's handler is a result
            return None, f"{type(exc).__name__}", time.perf_counter() - started
        return r, None, time.perf_counter() - started


def snapshot(db, tenant, tables):
    """Row count and content hash of every tenant table, for one company."""
    out = {}
    for table in tables:
        row = db.execute(f"""SELECT count(*) AS n, md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), ''))
            AS h FROM {table} x WHERE tenant_id=%s""", (tenant,)).fetchone()
        out[table] = [row["n"], row["h"]]
    return out


def route_source(route):
    fn = route.endpoint
    try:
        path = Path(inspect.getsourcefile(fn)).resolve().relative_to(ROOT).as_posix()
        return f"{path}:{inspect.getsourcelines(fn)[1]}"
    except (TypeError, ValueError, OSError):
        return "?"


def main_run(args):
    guard_environment()
    from contextlib import contextmanager

    import firm_access
    from fastapi.routing import APIRoute
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    import main as api

    url = os.environ["DATABASE_URL"]

    @contextmanager
    def connect():
        with psycopg.connect(url, row_factory=dict_row) as db:
            yield db

    rebound = firm_access.install(api)
    with connect() as db:
        firm_access.create_tables(db)
        tenants = {r["tenant_code"]: r["id"] for r in db.execute("SELECT id, tenant_code FROM tenants").fetchall()}
        a, b, c = tenants[args.a], tenants[args.b], tenants[args.c]
        user = db.execute("SELECT id FROM users WHERE email=%s", (FIRM_EMAIL,)).fetchone()
        if not user:
            user = db.execute("""INSERT INTO users(tenant_id,name,email,password_hash,role,status,must_change_password)
                VALUES (%s,'SPK-05 Firm Accountant',%s,'!',%s,'active',false) RETURNING id""",
                              (a, FIRM_EMAIL, "accountant")).fetchone()
        firm_user = user["id"]
        db.execute("DELETE FROM spk05_firm_assignments WHERE user_id=%s", (firm_user,))
        db.execute("""INSERT INTO spk05_firm_assignments(user_id,tenant_id,role) VALUES
            (%s,%s,'local_admin'),(%s,%s,'accountant')""", (firm_user, a, firm_user, b))
        tables = tenant_tables(db)
        c_ids_fp, c_texts = fingerprint(db, c, [a, b])
        a_ids_fp, a_texts = fingerprint(db, a, [b, c])
        b_ids_fp, b_texts = fingerprint(db, b, [a, c])
        c_one = {}
        for key, sql in (("document", "SELECT id::text FROM documents WHERE tenant_id=%(t)s ORDER BY id"),
                         ("record", "SELECT id::text FROM standardised_records WHERE tenant_id=%(t)s ORDER BY id"),
                         ("transaction", "SELECT id::text FROM bank_transactions WHERE tenant_id=%(t)s ORDER BY id"),
                         ("contact", "SELECT id::text FROM customers WHERE tenant_id=%(t)s ORDER BY id"),
                         ("customer", "SELECT id::text FROM customers WHERE tenant_id=%(t)s ORDER BY id"),
                         ("account", "SELECT id::text FROM ledger_accounts WHERE tenant_id=%(t)s ORDER BY id"),
                         ("user", "SELECT id::text FROM users WHERE tenant_id=%(t)s ORDER BY id"),
                         ("candidate", "SELECT id::text FROM reconciliation_candidates WHERE tenant_id=%(t)s ORDER BY id")):
            found = values_for(db, sql, c, limit=1)
            c_one[key] = found[0][0] if found else str(uuid.UUID(int=3))
        c_one["tenant"] = str(c)
        before = snapshot(db, c, tables)

    c_scan, a_scan, b_scan = Scanner(c_ids_fp, c_texts), Scanner(a_ids_fp, a_texts), Scanner(b_ids_fp, b_texts)
    static_values = {
        "document_type": sorted(__import__("services.routes.erp.common", fromlist=["x"]).DOCUMENT_TYPES)[:3],
        "kind": ["tag", "currency"],
        "report": sorted(__import__("services.routes.reporting.list_reports", fromlist=["x"]).LIST_REPORTS)[:3],
    }
    client = TestClient(api.app, base_url="http://testserver.local", raise_server_exceptions=False)
    h = Harness(api, client, connect, firm_user)

    # ------------------------------------------------------------------ the prototype's own behaviour
    checks = {}
    h.new_session()
    r = h.get("/api/documents")
    checks["no_active_company_refused"] = {"status": r.status_code, "body": r.json() if r.status_code < 500 else None}
    r = h.post("/api/spk05/active-company", json={"tenantId": str(c)})
    checks["choose_unassigned_company_refused"] = {"status": r.status_code, "body": r.json()}
    r = h.get("/api/spk05/companies")
    checks["companies_listed"] = {"status": r.status_code, "count": len(r.json())}
    for label, tenant, scanner in (("A", a, a_scan), ("B", b, b_scan)):
        h.new_session(tenant)
        r = h.get("/api/auth/me")
        me = r.json() if r.status_code == 200 else {}
        r2 = h.get("/api/erp/contacts")
        hits, _ = scanner.scan(decode_body(r2), set())
        c_hits, _ = c_scan.scan(decode_body(r2), set())
        checks[f"active_{label}"] = {"me_status": r.status_code, "me_tenant_is_active": me.get("tenantId") == str(tenant),
                                     "me_role": me.get("role"), "contacts_status": r2.status_code,
                                     "contacts_show_own_company": bool(hits), "contacts_show_C": bool(c_hits)}

    # ------------------------------------------------------------------ the walk
    routes = [r for r in api.app.routes if isinstance(r, APIRoute) and not r.path.startswith("/api/spk05")]
    calls, per_route = [], []
    reads = [(r, m) for r in routes for m in sorted(r.methods) if m in {"GET", "HEAD"}]
    writes = [(r, m) for r in routes for m in sorted(r.methods) if m not in {"GET", "HEAD"}]

    def query_for(route, ids_of):
        params = {}
        for q in route.dependant.query_params:
            if q.name in QUERY_SOURCES:
                params[q.name] = ids_of(QUERY_SOURCES[q.name])
            elif q.required:
                params[q.name] = "2026-08-31" if "date" in str(q.type_).lower() else "spk05"
        return params

    def walk(active_label, active_tenant):
        h.new_session(active_tenant)
        with connect() as db:
            def own(param):
                found = []
                for sql in PARAM_SOURCES.get(param, []):
                    found += values_for(db, sql, active_tenant, limit=1)
                return found[0][0] if found else str(uuid.UUID(int=4))

            def theirs(param):
                if param == "tenant_id":
                    return str(c)
                found = []
                for sql in PARAM_SOURCES.get(param, []):
                    found += values_for(db, sql, c, limit=1)
                return found[0][0] if found else str(uuid.UUID(int=5))

            for route, method in reads:
                names = [p.name for p in route.dependant.path_params]
                entry = {"method": method, "path": route.path, "source": route_source(route), "active": active_label,
                         "calls": 0, "confirmed": None, "verdict": None, "statuses": []}
                if not names:
                    params = query_for(route, theirs)
                    resp, err, _ = h.call(method, route.path, params=params)
                    entry["calls"] += 1
                    status = resp.status_code if resp is not None else err
                    entry["statuses"].append(status)
                    body = decode_body(resp) if resp is not None else ""
                    hits, echoes = c_scan.scan(body, set(map(str.lower, map(str, params.values()))) | set(params.values()))
                    own_hits, _ = (a_scan if active_label == "A" else b_scan).scan(body, set())
                    entry.update(confirmed="no path ids", own_data=bool(own_hits), leaks=hits, echoes=echoes)
                    calls.append({"method": method, "path": route.path, "params": params, "status": status,
                                  "leaks": hits, "echoes": echoes, "active": active_label})
                else:
                    confirmed_any, all_hits, all_echoes = False, [], []
                    own_opts = path_options(db, names, active_tenant, static_values)
                    c_opts = path_options(db, names, c, static_values)
                    own_data = False
                    for opt in own_opts:
                        resp, err, _ = h.call(method, route.path.format(**opt), params=query_for(route, own))
                        entry["calls"] += 1
                        if resp is not None and 200 <= resp.status_code < 300:
                            confirmed_any = True
                            hits, _ = (a_scan if active_label == "A" else b_scan).scan(decode_body(resp), set())
                            own_data = own_data or bool(hits)
                    for opt in c_opts:
                        params = query_for(route, theirs)
                        resp, err, _ = h.call(method, route.path.format(**opt), params=params)
                        entry["calls"] += 1
                        status = resp.status_code if resp is not None else err
                        entry["statuses"].append(status)
                        sent = {str(v).lower() for v in opt.values()} | {str(v) for v in opt.values()}
                        sent |= {str(v).lower() for v in params.values()} | {str(v) for v in params.values()}
                        hits, echoes = c_scan.scan(decode_body(resp) if resp is not None else "", sent)
                        all_hits += hits
                        all_echoes += echoes
                        calls.append({"method": method, "path": route.path.format(**opt), "params": params,
                                      "status": status, "leaks": hits, "echoes": echoes, "active": active_label})
                    entry.update(confirmed=confirmed_any, own_data=own_data, leaks=all_hits, echoes=all_echoes)
                entry["verdict"] = "LEAK" if entry["leaks"] else "no C data"
                per_route.append(entry)

    walk("A", a)
    walk("B", b)

    # Writes: every other method, once per C identifier set, with a body whose ids are C's. Fresh session each call,
    # so a sign-out or password route cannot stop the walk.
    write_entries = []
    with connect() as db:
        for route, method in writes:
            names = [p.name for p in route.dependant.path_params]
            opts = path_options(db, names, c, static_values)[:2] if names else [{}]
            entry = {"method": method, "path": route.path, "source": route_source(route), "statuses": [], "leaks": []}
            for opt in opts:
                h.new_session(a)
                params = query_for(route, lambda p: c_one.get(WRITE_QUERY_KEYS.get(p, "tenant"), str(c)))
                body = example_body(route, c_one)
                resp, err, _ = h.call(method, route.path.format(**opt), params=params, body=body)
                status = resp.status_code if resp is not None else err
                sent = {str(v).lower() for v in opt.values()} | {str(v) for v in c_one.values()}
                hits, _ = c_scan.scan(decode_body(resp) if resp is not None else "", sent)
                entry["statuses"].append(status)
                entry["leaks"] += hits
            entry["verdict"] = "LEAK" if entry["leaks"] else "no C data"
            write_entries.append(entry)

    with connect() as db:
        after = snapshot(db, c, tables)
    changed = {t: {"before": before[t], "after": after[t]} for t in tables if before[t] != after[t]}

    # ------------------------------------------------------------------ signed out: which routes answer anyone
    h.signed_out()
    public = []
    for route, method in reads:
        names = [p.name for p in route.dependant.path_params]
        with connect() as db:
            opt = (path_options(db, names, c, static_values) or [{}])[0] if names else {}
        resp, err, _ = h.call(method, route.path.format(**opt), params=query_for(route, lambda p: str(c)))
        status = resp.status_code if resp is not None else err
        if isinstance(status, int) and status < 400:
            hits, _ = c_scan.scan(decode_body(resp), {str(v).lower() for v in opt.values()})
            public.append({"method": method, "path": route.path, "source": route_source(route), "status": status,
                           "leaks": hits})

    read_routes = sorted({(e["method"], e["path"]) for e in per_route})
    with_ids = [e for e in per_route if e["confirmed"] != "no path ids"]
    summary = {
        "companies": {"A (assigned, local_admin)": args.a, "B (assigned, accountant)": args.b, "C (not assigned)": args.c},
        "fingerprint_of_C": {"ids": len(c_ids_fp), "texts": len(c_texts)},
        "session_user_rebound_in": rebound,
        "prototype_checks": checks,
        "registered_route_methods": len(reads) + len(writes),
        "read_route_methods": len(read_routes),
        "write_route_methods": len(writes),
        "read_calls": sum(e["calls"] for e in per_route),
        "write_calls": sum(len(e["statuses"]) for e in write_entries),
        "every_route_called": all(e["calls"] for e in per_route) and all(e["statuses"] for e in write_entries),
        "read_leaks": [e for e in per_route if e["leaks"]],
        "write_leaks": [e for e in write_entries if e["leaks"]],
        "read_routes_with_path_ids": len({(e["method"], e["path"]) for e in with_ids}),
        "read_routes_confirmed_with_own_ids": sorted({f'{e["method"]} {e["path"]}' for e in with_ids if e["confirmed"]}),
        "read_routes_unconfirmed": sorted({f'{e["method"]} {e["path"]}' for e in with_ids if not e["confirmed"]}
                                          - {f'{e["method"]} {e["path"]}' for e in with_ids if e["confirmed"]}),
        "read_routes_returning_own_company_data": len({(e["method"], e["path"]) for e in per_route if e.get("own_data")}),
        "C_rows_changed_by_writes": changed,
        "answered_when_signed_out": public,
        "status_counts_C_reads": _count(s for e in per_route for s in e["statuses"]),
        "status_counts_C_writes": _count(s for e in write_entries for s in e["statuses"]),
    }
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / "walk.json").write_text(json.dumps({"reads": per_route, "writes": write_entries}, indent=1, default=str),
                                   encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in {"read_routes_confirmed_with_own_ids"}},
                     indent=1, default=str)[:6000])


def _count(values):
    out = {}
    for v in values:
        out[str(v)] = out.get(str(v), 0) + 1
    return dict(sorted(out.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--a", default="KNT", help="assigned company, the firm user is local admin")
    parser.add_argument("--b", default="TKK", help="assigned company, the firm user is accountant")
    parser.add_argument("--c", default="EHB", help="the company the firm user is not assigned to")
    main_run(parser.parse_args())
