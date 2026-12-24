"""The KNT reset must know every company table: a new one is listed, cascaded or kept on purpose."""
import os

import pytest

from services.admin import knt_reset
from tests.integration.test_agent_workload_postgres import (
    _company,
    _database,
    _document,
    _line,
)

pytestmark = pytest.mark.runtime_defaults


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("Requires a disposable loopback TEST_DATABASE_URL")
    with _database(tmp_path_factory, "knt_reset_") as (_url, connect):
        yield connect


DELETED = set(knt_reset.TENANT_TABLES) | set(knt_reset.CATALOG_TABLES) | {"documents", "document_batches", "pending_jobs"}


def test_every_company_table_is_deleted_cascaded_or_kept(world):
    with world() as db:
        have = {row["table_name"] for row in db.execute("""SELECT c.table_name FROM information_schema.columns c
            JOIN information_schema.tables t USING (table_schema, table_name)
            WHERE c.table_schema='public' AND c.column_name='tenant_id' AND t.table_type='BASE TABLE'""").fetchall()}
        cascades = {(row["child"], row["parent"]) for row in db.execute("""SELECT conrelid::regclass::text AS child,
            confrelid::regclass::text AS parent FROM pg_constraint WHERE contype='f' AND confdeltype='c'""").fetchall()}
    known = DELETED | knt_reset.CASCADED_TABLES | knt_reset.KEPT_TABLES
    assert have - known == set(), "add the new table to services/admin/knt_reset.py"
    assert knt_reset.CASCADED_TABLES <= {child for child, parent in cascades
                                         if parent in DELETED | knt_reset.CASCADED_TABLES}


def test_wipe_removes_phone_numbers_call_backs_holds_and_mail(world):
    with world() as db:
        company = _company(db)
        tenant, admin = company["id"], company["people"]["admin"]["id"]
        document = _document(db, company)
        vendor = db.execute("INSERT INTO vendors(tenant_id,vendor_name,phone) VALUES (%s,'Call Back Supplies',"
                            "'03-0000 0000') RETURNING id", (tenant,)).fetchone()["id"]
        number = db.execute("SELECT id FROM supplier_phone_log WHERE source_id=%s", (vendor,)).fetchone()["id"]
        db.commit()  # the number was on file before the document arrived
        db.execute("""INSERT INTO payee_call_backs(tenant_id,document_id,content_revision,account_key,account_last4,
            supplier_name,document_received_at,called_by,number_id,called_at,result)
            VALUES (%s,%s,1,%s,'0000','Call Back Supplies',clock_timestamp() - interval '1 millisecond',%s,%s,clock_timestamp(),'no_answer')""",
                   (tenant, document, "a" * 64, admin, number))
        db.execute("INSERT INTO payee_hold_switches(tenant_id,enabled,reason,actor_id) VALUES (%s,TRUE,'reset test',%s)",
                   (tenant, admin))
        batch = db.execute("""INSERT INTO bank_imports(tenant_id,source_bank_account_ref,source_hash,input_format,
            mapping_version,imported_by,row_count,status) VALUES (%s,'SYNTHETIC-1',%s,'csv','v1',%s,1,'confirmed')
            RETURNING id""", (tenant, "b" * 64, admin)).fetchone()["id"]
        line = _line(db, company, batch, 1, "matched")
        header = db.execute("""INSERT INTO erp_document_headers(tenant_id,document_type,document_number,
            document_date,currency,status) VALUES (%s,'invoice','RESET-1',current_date,'MYR','draft')
            RETURNING id""", (tenant,)).fetchone()["id"]
        db.execute("INSERT INTO bank_document_matches(tenant_id,bank_transaction_id,document_id) VALUES (%s,%s,%s)",
                   (tenant, line, header))
        message = db.execute("""INSERT INTO inbound_messages(tenant_id,source,message_id,sender_checks,outcome)
            VALUES (%s,'folder','reset-test','none','held') RETURNING id""", (tenant,)).fetchone()["id"]
        db.execute("""INSERT INTO inbound_attachments(tenant_id,message_id,position,filename,content_type,size_bytes,
            outcome,file_check,document_id) VALUES (%s,%s,1,'a.pdf','application/pdf',1,'filed','document',%s)""",
                   (tenant, message, document))
    with world() as db:
        knt_reset.wipe(db, tenant)
        for table in ("supplier_phone_log", "payee_call_backs", "payee_hold_switches", "bank_document_matches",
                      "inbound_messages", "inbound_attachments"):
            assert db.execute(f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s", (tenant,)).fetchone()["n"] == 0
