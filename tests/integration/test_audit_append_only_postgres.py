"""AG-01: audit_logs is append-only (database/migrations/20261217_audit_logs_append_only.sql).

A disposable database next to TEST_DATABASE_URL (loopback only) gets the consolidated schema and every migration.
Checks: a direct UPDATE, DELETE or TRUNCATE is refused with AUDIT_LOG_APPEND_ONLY, including an UPDATE that only
sets user_id to NULL, and one made by another trigger while the company and user still exist; 'agent' is an allowed
role; deleting a user, a whole company, or a user and then its company still works and only nulls the links on the
audit rows; the migration runs again without error, leaves other checks alone, and upgrades a database built with
the old role check. Synthetic data only. Skipped without TEST_DATABASE_URL.
"""
import os
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row

from database.schema_compatibility import apply_migrations

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / 'database/PostgreSQL Database schema.sql'
MIGRATIONS = ROOT / 'database/migrations'
MIGRATION = MIGRATIONS / '20261217_audit_logs_append_only.sql'
REFUSED = 'AUDIT_LOG_APPEND_ONLY'


@contextmanager
def disposable_database():
    """A new database beside TEST_DATABASE_URL with the consolidated schema and every migration; dropped after."""
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Requires the disposable local TEST_DATABASE_URL')
    parts = urlsplit(url)
    assert parts.hostname in {'127.0.0.1', 'localhost', '::1'}
    name = 'audit_append_' + uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE {name}')
    target = parts._replace(path='/' + name).geturl()
    try:
        with psycopg.connect(target, row_factory=dict_row) as db:
            apply_migrations(db, SCHEMA, MIGRATIONS)
        yield target
    finally:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')


@pytest.fixture(scope='module')
def database():
    with disposable_database() as target:
        yield target


@pytest.fixture
def db(database):
    with psycopg.connect(database, row_factory=dict_row, autocommit=True) as connection:
        yield connection


@pytest.fixture
def fresh_db():
    """Its own database, for the test that rebuilds the pre-AG-01 table state."""
    with disposable_database() as target, psycopg.connect(target, row_factory=dict_row, autocommit=True) as connection:
        yield connection


def company(db):
    """One synthetic company with one accountant, and one audit row written by that accountant."""
    key = uuid4().hex
    tenant = db.execute("INSERT INTO tenants(name,registration_number,admin_email) VALUES (%s,%s,'a@x.test') RETURNING id",
                        ('Audit Test ' + key[:8], key[:12])).fetchone()['id']
    user = db.execute("""INSERT INTO users(tenant_id,name,email,password_hash,role,status)
        VALUES (%s,'Test Accountant',%s,'x','accountant','active') RETURNING id""", (tenant, key + '@x.test')).fetchone()['id']
    row = db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
        VALUES (%s,%s,'Test Accountant','accountant','DOCUMENT_APPROVED','BILL_100001','synthetic') RETURNING *""",
                     (tenant, user)).fetchone()
    return tenant, user, row


def refused(db, sql, params=()):
    with pytest.raises(psycopg.errors.InsufficientPrivilege) as caught:
        db.execute(sql, params)
    assert REFUSED in str(caught.value)


def test_a_direct_update_is_refused(db):
    _, _, row = company(db)
    refused(db, "UPDATE audit_logs SET action='SOMETHING_ELSE' WHERE id=%s", (row['id'],))
    refused(db, "UPDATE audit_logs SET details='' WHERE id=%s", (row['id'],))
    assert db.execute('SELECT action, details FROM audit_logs WHERE id=%s', (row['id'],)).fetchone() == \
        {'action': 'DOCUMENT_APPROVED', 'details': 'synthetic'}


def test_a_direct_update_that_only_unlinks_the_user_is_refused(db):
    """The cascade's own change, made by hand, is still refused: it only passes from inside the foreign key."""
    _, _, row = company(db)
    refused(db, 'UPDATE audit_logs SET user_id=NULL WHERE id=%s', (row['id'],))
    refused(db, 'UPDATE audit_logs SET tenant_id=NULL, user_id=NULL WHERE id=%s', (row['id'],))
    assert db.execute('SELECT user_id FROM audit_logs WHERE id=%s', (row['id'],)).fetchone()['user_id'] == row['user_id']


def test_another_trigger_cannot_unlink_rows_whose_company_and_user_still_exist(db):
    """pg_trigger_depth() > 1 alone would let any trigger blank the links; the parent rows must really be gone."""
    _, _, row = company(db)
    name = 'audit_unlink_probe_' + uuid4().hex[:8]
    db.execute(f'CREATE TABLE {name} (audit_id UUID)')
    db.execute(f"""CREATE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN UPDATE audit_logs SET tenant_id = NULL, user_id = NULL WHERE id = NEW.audit_id; RETURN NEW; END $$""")
    db.execute(f'CREATE TRIGGER {name} AFTER INSERT ON {name} FOR EACH ROW EXECUTE FUNCTION {name}()')
    try:
        refused(db, f'INSERT INTO {name}(audit_id) VALUES (%s)', (row['id'],))
    finally:
        db.execute(f'DROP TABLE {name}')
        db.execute(f'DROP FUNCTION {name}()')
    assert db.execute('SELECT * FROM audit_logs WHERE id=%s', (row['id'],)).fetchone() == row


def test_delete_and_truncate_are_refused(db):
    _, _, row = company(db)
    refused(db, 'DELETE FROM audit_logs WHERE id=%s', (row['id'],))
    refused(db, 'TRUNCATE audit_logs')
    assert db.execute('SELECT count(*) AS n FROM audit_logs WHERE id=%s', (row['id'],)).fetchone()['n'] == 1


def test_agent_is_an_allowed_role_and_unknown_roles_are_not(db):
    tenant, _, _ = company(db)
    db.execute("""INSERT INTO audit_logs(tenant_id,user_name,role,action,resource)
        VALUES (%s,'Bank matching agent','agent','AGENT_PROPOSAL','bank_line:1')""", (tenant,))
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("INSERT INTO audit_logs(tenant_id,user_name,role,action,resource) VALUES (%s,'x','robot','X','y')", (tenant,))


def test_deleting_a_test_user_still_works_and_only_unlinks_the_audit_row(db):
    tenant, user, row = company(db)
    db.execute('DELETE FROM users WHERE id=%s', (user,))
    after = db.execute('SELECT * FROM audit_logs WHERE id=%s', (row['id'],)).fetchone()
    assert after == {**row, 'user_id': None}
    assert after['tenant_id'] == tenant and after['user_name'] == 'Test Accountant'


def test_deleting_a_company_still_works_and_keeps_its_audit_rows(db):
    """The company delete cascades to its users (CASCADE) and both links on the audit row (SET NULL)."""
    tenant, _, row = company(db)
    db.execute('DELETE FROM tenants WHERE id=%s', (tenant,))
    after = db.execute('SELECT * FROM audit_logs WHERE id=%s', (row['id'],)).fetchone()
    assert after == {**row, 'tenant_id': None, 'user_id': None}


def test_deleting_a_user_and_then_its_company_still_works(db):
    tenant, user, row = company(db)
    db.execute('DELETE FROM users WHERE id=%s', (user,))
    db.execute('DELETE FROM tenants WHERE id=%s', (tenant,))
    after = db.execute('SELECT * FROM audit_logs WHERE id=%s', (row['id'],)).fetchone()
    assert after == {**row, 'tenant_id': None, 'user_id': None}


def test_the_migration_can_run_again(db):
    """A re-run replaces only audit_logs_role_check, never another check that mentions a role."""
    db.execute("ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_agent_role_probe CHECK (role <> 'agent_role')")
    try:
        db.execute(MIGRATION.read_text(encoding='utf-8-sig'))
        names = {r['conname'] for r in db.execute(
            "SELECT conname FROM pg_constraint WHERE conrelid='audit_logs'::regclass AND contype='c'").fetchall()}
        assert {'audit_logs_role_check', 'audit_logs_agent_role_probe'} <= names
    finally:
        db.execute('ALTER TABLE audit_logs DROP CONSTRAINT audit_logs_agent_role_probe')
    triggers = {r['tgname'] for r in db.execute(
        "SELECT tgname FROM pg_trigger WHERE tgrelid='audit_logs'::regclass AND NOT tgisinternal").fetchall()}
    assert triggers == {'audit_logs_append_only_row', 'audit_logs_append_only_truncate'}
    checks = db.execute("""SELECT count(*) AS n FROM pg_constraint
        WHERE conrelid='audit_logs'::regclass AND contype='c' AND pg_get_constraintdef(oid) LIKE '%role%'""").fetchone()
    assert checks['n'] == 1


def test_the_migration_upgrades_a_database_with_the_old_role_check(fresh_db):
    db = fresh_db
    """A database built before AG-01 has an unnamed role check without 'agent' and no triggers."""
    db.execute('DROP TRIGGER audit_logs_append_only_row ON audit_logs')
    db.execute('DROP TRIGGER audit_logs_append_only_truncate ON audit_logs')
    db.execute('ALTER TABLE audit_logs DROP CONSTRAINT audit_logs_role_check')
    db.execute("ALTER TABLE audit_logs ADD CHECK (role IN ('super_admin', 'local_admin', 'accountant', 'system'))")
    # Postgres generates the same name for this check as for the inline one on features; the migration drops it by name.
    assert db.execute("SELECT count(*) AS n FROM pg_constraint WHERE conname='audit_logs_role_check'").fetchone()['n'] == 1
    _, _, row = company(db)
    db.execute(MIGRATION.read_text(encoding='utf-8-sig'))
    refused(db, "UPDATE audit_logs SET action='X' WHERE id=%s", (row['id'],))
    db.execute("INSERT INTO audit_logs(user_name,role,action,resource) VALUES ('Agent','agent','AGENT_PROPOSAL','x')")
