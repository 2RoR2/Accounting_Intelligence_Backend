"""Read-only runtime schema checks and explicit administrative upgrades."""

from pathlib import Path
import re

REQUIRED_COLUMNS = {
    "documents": {"id": "uuid", "tenant_id": "uuid", "file_hash_sha256": "text", "content_revision": "int4", "excluded_at": "timestamptz"},
    "review_submissions": {"document_id": "uuid", "tenant_id": "uuid", "content_revision": "int4"},
    "review_decisions": {"approved_content_revision": "int4"},
    "pending_jobs": {"document_id": "uuid", "tenant_id": "uuid", "dispatch_token": "uuid", "claim_token": "uuid", "dispatch_expires_at": "timestamptz", "processing_expires_at": "timestamptz", "attempt_count": "int4"},
    "raw_extractions": {"document_id": "uuid", "pending_job_id": "uuid", "is_current": "bool"},
    "field_predictions": {"extraction_id": "uuid", "raw_value": "text", "current_value": "text"},
    "line_item_corrections": {"document_id": "uuid"},
    "standardised_records": {"document_id": "uuid", "is_current": "bool"},
    "bank_transactions": {"recorded_document_id": "uuid"},
    # Plan L1 (20261122_erp_module.sql): the sales/purchases module and the shared contact columns.
    "vendors": {"is_active": "bool", "fields": "jsonb", "default_expense_account_id": "uuid"},
    "customers": {"is_active": "bool", "fields": "jsonb"},
    "erp_employees": {"tenant_id": "uuid", "legal_name": "text"},
    "erp_products": {"tenant_id": "uuid", "income_account_id": "uuid", "default_tax_code": "text"},
    "erp_catalog_entries": {"tenant_id": "uuid", "kind": "text", "ledger_account_id": "uuid"},
    "erp_posting_accounts": {"tenant_id": "uuid", "account_id": "uuid"},
    "erp_number_counters": {"tenant_id": "uuid", "next_value": "int4"},
    "erp_document_headers": {"tenant_id": "uuid", "vendor_id": "uuid", "customer_id": "uuid", "journal_id": "uuid",
                             "reversal_journal_id": "uuid", "settlement_id": "uuid", "payload": "jsonb"},
    "erp_document_allocations": {"source_document_id": "uuid", "target_document_id": "uuid", "status": "text"},
    "erp_document_links": {"source_document_id": "uuid", "target_document_id": "uuid"},
    "erp_document_events": {"document_id": "uuid", "event_type": "text"},
    "erp_document_shares": {"token_hash": "text", "expires_at": "timestamptz", "revoked_at": "timestamptz"},
    "myinvois_consolidated_submissions": {"tenant_id": "uuid", "idempotency_key": "text"},
    # Plan M (20261128_planm_sales_documents.sql): issued copies and the company identity.
    "erp_document_files": {"document_id": "uuid", "revision": "int4", "content": "bytea", "sha256": "text"},
    "tenants": {"profile": "jsonb"},
    "myinvois_consolidated_documents": {"submission_id": "uuid", "document_id": "uuid"},
    # AG-03 (20261219_agent_schema.sql): agent users, the hash-chained agent log and the autonomy policy.
    "users": {"agent_key": "text"},
    "autonomy_policies": {"tenant_id": "uuid", "version": "int4", "lanes": "jsonb", "settings": "jsonb"},
    "agent_lane_state": {"tenant_id": "uuid", "lane": "text", "paused_at": "timestamptz"},
    "agent_jobs": {"tenant_id": "uuid", "status": "text", "run_after": "timestamptz", "dedupe_key": "text"},
    "agent_runs": {"tenant_id": "uuid", "agent_user_id": "uuid", "status": "text"},
    "agent_actions": {"tenant_id": "uuid", "seq": "int8", "prev_hash": "text", "row_hash": "text", "tier": "text"},
    "evidence_packs": {"tenant_id": "uuid", "version": "int4", "workbook": "bytea", "pdf": "bytea", "action_id": "uuid"},
    "agent_action_events": {"tenant_id": "uuid", "seq": "int8", "prev_hash": "text", "row_hash": "text", "action_id": "uuid"},
    "agent_review_batches": {"tenant_id": "uuid", "batch_date": "date"},
    "agent_supplier_levels": {"tenant_id": "uuid", "vendor_id": "uuid", "level": "int4"},
    # FIXES-18E (20261228_payee_accounts.sql): every approval of a supplier bill writes it.
    "payee_accounts": {"tenant_id": "uuid", "document_id": "uuid", "supplier_key": "text", "account_key": "text"},
}
REQUIRED_INDEXES = {"uq_pending_jobs_open_document": "pending_jobs", "uq_raw_extractions_current": "raw_extractions", "uq_standardised_records_current": "standardised_records"}


class SchemaCompatibilityError(RuntimeError):
    """Operator-safe schema error that never exposes connection details."""


def check_runtime_schema(db):
    rows = db.execute("""SELECT c.relname AS table_name,a.attname AS column_name,t.typname AS type_name,a.attnotnull AS not_null,pg_get_expr(d.adbin,d.adrelid) AS default_expr
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_type t ON t.oid=a.atttypid
        LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        WHERE n.nspname='public' AND c.relkind IN ('r','p') AND c.relname=ANY(%s) AND a.attnum>0 AND NOT a.attisdropped""", (list(REQUIRED_COLUMNS),)).fetchall()
    actual = {(r["table_name"], r["column_name"]): r for r in rows}
    problems = []
    for table, fields in REQUIRED_COLUMNS.items():
        for field, expected in fields.items():
            row = actual.get((table, field))
            if not row or row["type_name"] != expected:
                problems.append(f"{table}.{field}")
    for table in ("documents", "review_submissions"):
        row = actual.get((table, "content_revision"))
        if row and (not row["not_null"] or row["default_expr"] not in ("1", "1::integer")):
            problems.append(f"{table}.content_revision requires NOT NULL DEFAULT 1")
    indexes = db.execute("""SELECT idx.relname AS name,tbl.relname AS table_name,i.indisunique,i.indisvalid,i.indisready,pg_get_indexdef(i.indexrelid) AS definition,pg_get_expr(i.indpred,i.indrelid) AS predicate
        FROM pg_index i JOIN pg_class idx ON idx.oid=i.indexrelid JOIN pg_class tbl ON tbl.oid=i.indrelid JOIN pg_namespace n ON n.oid=tbl.relnamespace
        WHERE n.nspname='public' AND idx.relname=ANY(%s)""", (list(REQUIRED_INDEXES),)).fetchall()
    actual_indexes = {r["name"]: r for r in indexes}
    for name, table in REQUIRED_INDEXES.items():
        row = actual_indexes.get(name)
        if not row or row["table_name"] != table or not all(row[k] for k in ("indisunique", "indisvalid", "indisready")) or "(document_id)" not in row["definition"] or not row["predicate"]:
            problems.append(name)
        elif table == "pending_jobs" and set(re.findall(r"'([^']+)'", row["predicate"])) != {"pending", "dispatched", "processing"}:
            problems.append(name + " requires all open states")
        elif table != "pending_jobs" and row["predicate"].strip() != "is_current":
            problems.append(name + " requires is_current")
    function = db.execute("""SELECT pg_get_function_result(to_regprocedure('public.switch_current_extraction(uuid)')) AS switch_result,has_function_privilege(current_user,'pg_catalog.pg_advisory_xact_lock(bigint)','EXECUTE') AS upload_lock""").fetchone()
    if not function or function["switch_result"] != "integer" or not function["upload_lock"]:
        problems.append("extraction switch / upload transaction lock")
    if problems:
        raise SchemaCompatibilityError("DATABASE_SCHEMA_INCOMPATIBLE: " + ", ".join(problems) + ". Review the canonical schema before running services/admin/manage.py migrate.")


def apply_migrations(db, schema_path: Path, migrations_path: Path):
    """Bootstrap only an empty database, then apply optional reviewed SQL files."""
    # One transaction with no time limit: a slow backfill must not fail the deploy on the 60 s timeout every
    # transaction of connect() starts with (SEC-04). SET LOCAL ends with this transaction.
    db.execute("SET LOCAL statement_timeout = 0")
    applied = []
    exists = db.execute("SELECT to_regclass('public.tenants') AS table_name").fetchone()["table_name"]
    if exists is None:
        occupied = db.execute("""SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema' UNION ALL SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname<>'information_schema') AS occupied""").fetchone()["occupied"]
        if occupied:
            raise SchemaCompatibilityError("Refusing consolidated bootstrap on a nonempty database.")
        db.execute(schema_path.read_text(encoding="utf-8-sig"))
        applied.append("consolidated schema")
    db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
    for migration in sorted(migrations_path.glob("*.sql")):
        if not db.execute("SELECT 1 FROM schema_migrations WHERE name=%s", (migration.name,)).fetchone():
            db.execute(migration.read_text(encoding="utf-8-sig"))
            db.execute("INSERT INTO schema_migrations(name) VALUES (%s)", (migration.name,))
            applied.append(migration.name)
    check_runtime_schema(db)
    return applied
