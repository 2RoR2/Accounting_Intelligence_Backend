"""AG-02: the opportunity report against a real schema (docs/specs/AG-02.md).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the schema, every migration and the KNT demo
books (synthetic). Checks:

- the report's connection is read-only: PostgreSQL refuses INSERT, UPDATE, DELETE, DDL and a switch to read-write;
- the report on KNT gives the step counts and lane figures the seed implies;
- another company's audit rows never count for KNT, even when they name KNT's documents or bank lines;
- the command line writes the report and leaves the database unchanged.

Skipped without TEST_DATABASE_URL.
"""
from __future__ import annotations

import importlib.util
import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from psycopg import errors, sql
from psycopg.rows import dict_row

from database.schema_compatibility import apply_migrations

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("opportunity_report", ROOT / "scripts/agents/opportunity_report.py")
report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report)


@pytest.fixture(scope="module")
def knt(tmp_path_factory):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    name = "ag02_report_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    patch = pytest.MonkeyPatch()
    for key, value in {"DATABASE_URL": target, "APP_ENV": "development", "S3_BUCKET": "", "DB_POOL_SIZE": "0",
                       "AUTH_SECRET": "synthetic-auth-secret-for-ag02-report-tests",
                       "DOCUMENT_STORAGE_PATH": str(tmp_path_factory.mktemp("objects"))}.items():
        patch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        from services.admin.knt_reset import reset
        from services.admin.knt_seed import locked_database

        with locked_database() as connect:
            reset(connect, tmp_path_factory.mktemp("pack"), "FixtureDemo!2026")
        yield target
    finally:
        patch.undo()
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _knt(result):
    return next(c for c in result["companies"] if c["code"] == "KNT")


def _row_counts(url):
    with psycopg.connect(url, row_factory=dict_row) as db:
        return {table: db.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table))).fetchone()["n"]
                for table in ("audit_logs", "documents", "bank_transactions", "journal_headers", "tenants")}


@pytest.mark.parametrize("statement", [
    "INSERT INTO tenants(name,registration_number,admin_email) VALUES ('x','AG02-X','x@example.test')",
    "UPDATE tenants SET name = name",
    "DELETE FROM audit_logs",
    "CREATE TABLE ag02_should_not_exist(id int)",
    "SET TRANSACTION READ WRITE",
])
def test_the_report_connection_refuses_every_write(knt, statement):
    conn = report.open_read_only(knt)
    try:
        # open_read_only has already run a query in this transaction, so it can no longer be switched to read-write.
        assert conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on"
        with pytest.raises((errors.ReadOnlySqlTransaction, errors.ActiveSqlTransaction,
                            errors.InvalidTransactionState)):
            conn.execute(statement)
    finally:
        conn.rollback()
        conn.close()


def test_the_report_on_knt_counts_the_seeded_steps_and_lanes(knt):
    result = report.database_report(knt)
    assert result["read_only"] is True
    company = _knt(result)
    steps = company["steps_per_item"]
    assert steps["scanned bill"]["items"] == 3 and steps["scanned bill"]["steps"] == 12
    assert steps["scanned bill"]["mean"] == 4.0
    assert set(steps["scanned bill"]["by_action"]) >= {"approve", "submit", "erp.scanned_posted"}
    assert steps["bank line"]["items"] == 17 and steps["bank line"]["steps"] == 13
    assert steps["bank statement import"]["with_steps"]["count"] == steps["bank statement import"]["items"]
    assert steps["typed invoice"]["mean"] == 1.0 and steps["typed quotation"]["steps"] == 0
    assert company["bills"]["known_supplier"] == {"count": 3, "of": 9, "share": 0.3333}
    assert company["bills"]["under_amount_limit"]["of"] == 9 and company["bills"]["no_amount_yet"] == 0
    assert company["receipts"]["under_small_limit"] == {"count": 3, "of": 3, "share": 1.0}
    assert company["bank_lines"]["looks_like_charge_or_interest"] == {"count": 3, "of": 17, "share": 0.1765}
    assert company["fully_verified"]["fully_verified"]["of"] == 14
    assert company["reminders"]["first_stage"]["count"] == 4
    assert all(load["days_over_item_cap"] == 0 for load in company["daily_caps"]["per_lane"].values())


def test_another_companys_audit_rows_never_count_for_knt(knt):
    before = _knt(report.database_report(knt))["steps_per_item"]
    with psycopg.connect(knt, row_factory=dict_row) as db:
        knt_id = db.execute("SELECT id FROM tenants WHERE tenant_code='KNT'").fetchone()["id"]
        line = db.execute("SELECT id FROM bank_transactions WHERE tenant_id=%s LIMIT 1", (knt_id,)).fetchone()["id"]
        document = db.execute("SELECT id FROM documents WHERE tenant_id=%s AND kind='bill' LIMIT 1",
                              (knt_id,)).fetchone()["id"]
        other = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
            VALUES ('AG-02 Other Company','AG02-OTHER','other.ag02@example.test') RETURNING id""").fetchone()["id"]
        for resource, action in ((str(line), "bank.match_many"), (str(document), "erp.scanned_posted"),
                                 (str(document), "document.approved")):
            db.execute("""INSERT INTO audit_logs(tenant_id,user_name,role,action,resource,details)
                VALUES (%s,'Other accountant','accountant',%s,%s,%s)""",
                       (other, action, resource, f'{{"transactionId": "{line}"}}'))
    after = _knt(report.database_report(knt))["steps_per_item"]
    assert after == before


def test_the_command_writes_the_report_and_changes_nothing(knt, tmp_path):
    before = _row_counts(knt)
    out, data = tmp_path / "report.md", tmp_path / "report.json"
    code = report.main(["--database-url", knt, "--company", "KNT", "--no-known-answers", "--out", str(out),
                        "--json", str(data)])
    assert code == 0
    text = out.read_text(encoding="utf-8")
    assert "## Ketapang Nibong Trading Sdn. Bhd. (KNT)" in text
    assert "| Bills from a supplier with 3 or more earlier approvals | 3 / 9 (33.3%) |" in text
    assert '"read_only": true' in data.read_text(encoding="utf-8")
    assert _row_counts(knt) == before
