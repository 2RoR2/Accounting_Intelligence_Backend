"""FIXES-18C item 2: a payment, a payment voucher or a credit note is not allocated to a scanned bill or invoice whose
journal was reversed, until it is posted again. The rule is ``services/bank/payable.py`` (FIXES-17A1), read under the
same locks as for a bank match, and nothing is written when it refuses.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import threading
import time
from types import SimpleNamespace

import pytest

from tests.integration.test_agent_bank_match_unique_postgres import journal, reverse
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    company,
    database,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
NAME = "Alpha Timber"
DOCUMENTS = "/api/erp/documents"


@pytest.fixture(params=["bill", "sales invoice"])
def world(company, request):
    """One posted scanned bill (or sales invoice) of RM 500.00, and the kind of document that settles it."""
    connect, tenant, users, accounts, call = company
    bill = request.param == "bill"
    with connect() as db:
        accounts["1100"] = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,'1100','Receivables','asset') RETURNING id""", (tenant,)).fetchone()["id"]
        table, column = ("vendors", "vendor_name") if bill else ("customers", "customer_name")
        contact = db.execute(f"INSERT INTO {table}(tenant_id,{column}) VALUES (%s,%s) RETURNING id",
                             (tenant, NAME)).fetchone()["id"]
        record = insert_record(db, users, total="500.00", reference="INV-7001", supplier_name=NAME, buyer_name=NAME,
                               vendor_id=contact if bill else None,
                               category="accounts_payable" if bill else "accounts_receivable")
        bank = db.execute("""SELECT id FROM erp_catalog_entries WHERE tenant_id=%s AND kind='bank-account'""",
                          (tenant,)).fetchone()["id"]
    return SimpleNamespace(connect=connect, tenant=tenant, users=users, accounts=accounts, request=call, record=record,
                           contact=str(contact), bank=str(bank), kind="purchase-payment" if bill else "payment")


def pay(world, status="ready", kind=None, **more):
    return world.request("POST", f"{DOCUMENTS}/{kind or world.kind}", json={
        "contactId": world.contact, "documentDate": "2026-08-25", "amount": "500.00", "bankAccountId": world.bank,
        "allocations": [{"targetId": world.record, "source": "scanned", "amount": "500.00"}], "status": status, **more})


def make_ready(world, document):
    return world.request("POST", f"{DOCUMENTS}/{world.kind}/{document}/transition", json={"status": "ready"})


def written(world) -> tuple:
    """What a payment writes: journals, settlements, allocations and documents that are ready."""
    with world.connect() as db:
        return tuple(db.execute(f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s {more}",
                                (world.tenant,)).fetchone()["n"]
                     for table, more in (("journal_headers", ""), ("settlements", ""), ("settlement_allocations", ""),
                                         ("erp_document_headers", "AND status='ready'")))


def is_refused(world, answer, before):
    assert answer.status_code == 409, answer.text
    assert "was reversed" in answer.text and "bank line" not in answer.text, answer.text
    assert written(world) == before


def test_a_reversed_bill_is_not_paid_until_it_is_posted_again(world):
    posted = journal(world, world.record)
    reverse(world, posted)
    before = written(world)
    is_refused(world, pay(world), before)
    journal(world, world.record)
    ok(pay(world), 201)


def test_a_draft_saved_before_the_reversal_is_not_made_ready(world):
    posted = journal(world, world.record)
    draft = ok(pay(world, status="draft"), 201)["id"]
    reverse(world, posted)
    before = written(world)
    is_refused(world, make_ready(world, draft), before)
    journal(world, world.record)
    ok(make_ready(world, draft))


def test_a_bill_approved_but_never_posted_is_still_paid(world):
    ok(pay(world), 201)


@pytest.mark.parametrize("world", ["bill"], indirect=True)
def test_a_supplier_credit_note_is_not_set_against_a_reversed_bill(world):
    note = {"kind": "purchase-credit-note", "bankAccountId": None, "amount": None,
            "lines": [{"description": "SAMPLE return", "quantity": "1", "unitPrice": "500",
                       "accountId": str(world.accounts["5000"])}]}
    reverse(world, journal(world, world.record))
    before = written(world)
    is_refused(world, pay(world, **note), before)
    journal(world, world.record)
    ok(pay(world, **note), 201)


def test_a_payment_made_before_the_reversal_can_still_be_voided(world):
    posted = journal(world, world.record)
    paid = ok(pay(world), 201)["id"]
    reverse(world, posted)
    ok(world.request("POST", f"{DOCUMENTS}/{world.kind}/{paid}/transition", json={"status": "void", "reason": "SAMPLE"}))


def test_a_reversal_about_to_commit_is_waited_for(world):
    posted, answers = journal(world, world.record), []
    with world.connect() as reversing:
        reversing.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
                journal_date,description,posted_by,status,posted_at,reversed_journal_id)
            SELECT tenant_id,period_id,'reversal:'||id,'reversal',id,journal_date,'SAMPLE',posted_by,'posted',now(),id
            FROM journal_headers WHERE id=%s""", (posted,))
        reversing.execute("""INSERT INTO journal_lines(tenant_id,journal_id,line_number,account_id,description,debit,credit)
            SELECT l.tenant_id,new.id,l.line_number,l.account_id,'SAMPLE',l.credit,l.debit FROM journal_lines l
            JOIN journal_headers new ON new.reversed_journal_id=l.journal_id WHERE l.journal_id=%s""", (posted,))
        reversing.execute("UPDATE journal_headers SET status='reversed' WHERE id=%s", (posted,))
        person = threading.Thread(target=lambda: answers.append(pay(world)))
        person.start()
        time.sleep(1.5)
        assert answers == []
        reversing.commit()
        person.join(20)
    with world.connect() as db:
        assert db.execute("SELECT count(*) AS n FROM settlement_allocations WHERE record_id=%s",
                          (world.record,)).fetchone()["n"] == 0
    assert answers[0].status_code == 409 and "was reversed" in answers[0].text, answers[0].text
