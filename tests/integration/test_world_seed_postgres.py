"""DATA-05 against the real schema and routes: one world company loads through the application with roster
addresses, its trial balance equals its label, nothing leaves the machine, a second run is refused, and a reset
clears the agent rows and returns the company to its start while keeping its people."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from database.schema_compatibility import apply_migrations
from services.admin.demo_company import SeedError, _remote_destination

pytestmark = pytest.mark.runtime_defaults
ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "FixtureWorld!2026"  # synthetic, this test only


@pytest.fixture
def fresh_db(monkeypatch, tmp_path):
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    if _remote_destination(url, os.environ):
        pytest.fail("World seed tests require a disposable loopback PostgreSQL database")
    name = "test_world_" + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()
    for key, value in {"DATABASE_URL": target, "APP_ENV": "development", "S3_BUCKET": "", "DB_POOL_SIZE": "0",
                       "AUTH_SECRET": "synthetic-auth-secret-for-world-seed-tests",
                       "DOCUMENT_STORAGE_PATH": str(tmp_path / "objects")}.items():
        monkeypatch.setenv(key, value)
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        from database.connection import connect

        yield connect, tmp_path
    finally:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def _counts(db, tenant_id):
    one = lambda query: db.execute(query, (tenant_id,)).fetchone()["n"]
    return {
        "journals": one("SELECT count(*) AS n FROM journal_headers WHERE tenant_id=%s"),
        "document journals": one("SELECT count(*) AS n FROM journal_headers WHERE tenant_id=%s AND source_type='document'"),
        "documents": one("SELECT count(*) AS n FROM documents WHERE tenant_id=%s"),
        "completed": one("SELECT count(*) AS n FROM documents WHERE tenant_id=%s AND status='completed'"),
        "records": one("SELECT count(*) AS n FROM standardised_records WHERE tenant_id=%s"),
        "bank lines": one("SELECT count(*) AS n FROM bank_transactions WHERE tenant_id=%s"),
        "agent jobs": one("SELECT count(*) AS n FROM agent_jobs WHERE tenant_id=%s"),
        "lane states": one("SELECT count(*) AS n FROM agent_lane_state WHERE tenant_id=%s"),
    }


def test_a_world_company_loads_refuses_a_second_run_and_resets(fresh_db, capsys):
    from services.admin import world_seed

    connect, folder = fresh_db
    roster = world_seed.read_roster(world_seed.EXAMPLE_ROSTER)
    world, book, chosen = world_seed.build("demo", codes=["co3"])
    books = chosen[0]
    entries = world_seed.loaded_entries(book, books)
    received = world_seed.received_entries(books, book)

    assert world_seed.apply(world, book, chosen, roster, folder / "out", local=True, password=PASSWORD) == 0
    printed = capsys.readouterr().out
    assert "trial balance equals the label" in printed
    assert "Model calls and other network requests during the load: 0; outside connections: 0." in printed
    assert (folder / "out" / "upload" / "co3" / "labels.json").exists()

    with connect() as db:
        tenant = world_seed.find_company(db, books)
        counts = _counts(db, tenant["id"])
        users = db.execute("SELECT id,email,role,status,password_hash FROM users WHERE tenant_id=%s ORDER BY email",
                           (tenant["id"],)).fetchall()
        vendors = db.execute("SELECT email FROM vendors WHERE tenant_id=%s", (tenant["id"],)).fetchall()
        rows = db.execute("SELECT code,net_balance FROM internal_trial_balance WHERE tenant_id=%s",
                          (tenant["id"],)).fetchall()
    # One journal per entry, and one credit note for each invoice whose customer keeps a retention.
    retained = [e for e in entries if e.kind == "sales_invoice" and any(p.account == "1105" for p in e.postings)]
    assert counts["journals"] == len(entries) + len(retained) and counts["document journals"] == len(received)
    assert counts["documents"] == counts["completed"] == counts["records"] == len(received)
    assert counts["bank lines"] == sum(len(s.lines) for s in world_seed.history_statements(book, books))
    assert {row["code"]: row["net_balance"] for row in rows if row["net_balance"]} == \
        world_seed.trial_balance_label(book, books)
    # Sign-ins are plus-addresses on the roster's reserved-domain inboxes; the uploader fixture is on world.test.
    signs_in = [u for u in users if u["status"] == "active"]
    assert len(signs_in) == len(books.logins) and all("+co3-" in u["email"] for u in signs_in)
    assert all(u["password_hash"] for u in signs_in)
    uploader = [u for u in users if u["status"] == "disabled"]
    assert [u["email"] for u in uploader] == ["co3-uploader-1@world.test"] and not uploader[0]["password_hash"]
    assert vendors and all("+co3-sup-" in v["email"] for v in vendors)

    with pytest.raises(SeedError, match="already has books.*Nothing was done"):
        world_seed.apply(world, book, chosen, roster, folder / "second", local=True, password=PASSWORD)
    assert not (folder / "second").exists()   # refused before anything was written

    with connect() as db:
        db.execute("INSERT INTO agent_jobs(tenant_id,agent_key,job_type) VALUES (%s,'bills','prepare')",
                   (tenant["id"],))
        db.execute("""INSERT INTO agent_lane_state(tenant_id,lane,paused,paused_reason,paused_at)
            VALUES (%s,'bill.prepare',true,'SAMPLE pause before a reset',now())""", (tenant["id"],))
        db.execute("INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,journal_date,"
                   "description,posted_by,status,posted_at) SELECT tenant_id,id,'tester-extra','manual',starts_on,"
                   "'A tester drafted this',%s,'draft',now() FROM accounting_periods WHERE tenant_id=%s "
                   "AND status='open' LIMIT 1", (signs_in[0]["id"], tenant["id"]))
        assert _counts(db, tenant["id"])["agent jobs"] == 1

    assert world_seed.apply(world, book, chosen, roster, folder / "out", local=True, reset=True,
                            password=PASSWORD) == 0
    assert "the agent rows" in capsys.readouterr().out
    with connect() as db:
        after = _counts(db, tenant["id"])
        kept = db.execute("SELECT id FROM users WHERE tenant_id=%s ORDER BY email", (tenant["id"],)).fetchall()
        extra = db.execute("SELECT 1 FROM journal_headers WHERE tenant_id=%s AND idempotency_key='tester-extra'",
                           (tenant["id"],)).fetchone()
    assert after == counts and extra is None
    assert [u["id"] for u in kept] == [u["id"] for u in users]
