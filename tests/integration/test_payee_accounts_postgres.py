"""FIXES-18E: a supplier's bank account that is "not known" is never taken for "the same" (docs/specs/FIXES-18E.md).

Uses the SEC-06 helpers (TEST_DATABASE_URL): synthetic supplier bills approved through the routes a person uses.

Checks: an approval stores the account's one-way key, its last four digits and how it was read, on every path and in the
approval's own transaction; the answer is same, changed or not known; the stored row outlives the OCR file; which row
counts after an undo, a second approval or a reversal; companies never see each other; the rows are append-only; the
fill-in for earlier bills writes nothing on a dry run and nothing twice.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import json

import psycopg
import pytest

from services.agents.actions import documents as actions
from services.controls import payee_check
from services.insights import fraud
from tests.integration import test_document_actions_postgres as ag06
from tests.integration.test_document_actions_postgres import (
    bill,
    decide,
    propose,
    state,
)
from tests.integration.test_payee_check_postgres import (  # noqa: F401  (pytest fixtures)
    NEW,
    OLD,
    OTHER,
    ROOT,
    SUPPLIER,
    approve,
    coded,
    company,
    d5_company,
    database,
    hold_of,
    print_account,
    submitted,
    supplier,
)
from tests.integration.test_uat_d5_d7_postgres import insert_document, ok

pytestmark = pytest.mark.runtime_defaults
MIGRATION = ROOT / "database/migrations/20261228_payee_accounts.sql"


def rows(books, document=None):
    with books[0]() as db:
        found = db.execute("SELECT * FROM payee_accounts WHERE tenant_id=%s ORDER BY seq", (books[1],)).fetchall()
    return [row for row in found if document is None or str(row["document_id"]) == str(document)]


def answer(books, number, n):
    """What a new bill that prints ``number`` is told."""
    document, _revision = submitted(books, number, n)
    return hold_of(books, document)


def approved(books, number, n):
    document, revision = submitted(books, number, n)
    ok(approve(books, document, revision))
    return document


def withdraw(books, document):
    with books[0]() as db:
        actions.undo_approval(db, books[2]["admin"], document, "synthetic mistake")


def warnings(books, document):
    return ok(books[4]("GET", f"/api/insights/fraud?documentId={document}"))


# ------------------------------------------------------------------------------------------------ stored at approval

def test_an_approval_stores_the_accounts_key_and_last_four_digits_never_the_number(company):
    document = approved(company, OLD, 1)
    [row] = rows(company, document)
    assert (row["account_last4"], row["source"], row["content_revision"]) == ("2093", "person", 2)
    assert len(row["account_key"]) == 64 and str(row["recorded_by"]) == str(company[2]["admin"]["id"])
    assert fraud.digits_only(OLD) not in json.dumps(row, default=str)


def test_how_the_account_was_read_is_stored(company, monkeypatch):
    def approved_as_read(n, number=None):  # nobody touches the account's field
        document, revision = bill(company, n=n)
        if number:
            print_account(company, document, number)
        ok(company[4]("POST", f"/api/documents/{document}/review", "accountant",
                      json={"decision": "submitted", "note": "ready", "expectedContentRevision": revision}))
        ok(approve(company, document, revision))
        [row] = rows(company, document)
        return row["source"], row["account_last4"], row["account_key"] is not None

    assert approved_as_read(1, OLD) == ("field", "2093", True)
    assert approved_as_read(2) == ("none", None, False)
    monkeypatch.setattr(fraud, "ocr_rows", lambda *_args: ["Maybank", f"Account No: {OLD}"])
    assert approved_as_read(3) == ("ocr", "2093", True)


def test_every_path_that_approves_a_bill_stores_the_account(company):
    _connect, _tenant, users, _accounts, request = company
    supplier(company)
    done = []
    document, revision = submitted(company, OLD, 1)
    ok(request("POST", "/api/documents/review/bulk-decision", json={
        "items": [{"documentId": document, "expectedContentRevision": revision}], "decision": "approved"}))
    done.append(document)
    for n, save in ((2, False), (3, True)):
        document, revision = submitted(company, OLD, n)
        ok(request("POST", "/api/review/bulk-approve", json={
            "items": [{"documentId": document, "contentRevision": revision}], "saveToRecords": save}))
        done.append(document)
    for n, name in ((4, "document.approve_and_post"), (5, "document.approve_under_policy")):
        document, revision = submitted(company, OLD, n)
        proposal = propose(company, users["accountant"], name,
                           {"documentId": document, "expectedContentRevision": revision})
        assert rows(company, document) == []  # a proposal's dry run stores nothing
        assert decide(company, users["admin"], proposal).status == "executed"
        done.append(document)
    document, revision = submitted(company, OLD, 6)
    with company[0]() as db:
        actions.run_approve(db, ag06.agent(company, "controls"),
                            actions.ReviewArgs(documentId=document, expectedContentRevision=revision))
    done.append(document)
    assert [[row["account_last4"] for row in rows(company, item)] for item in done] == [["2093"]] * 6


def test_the_account_and_the_approval_are_saved_together_or_not_at_all(company):
    document, revision = submitted(company, OLD, 1)
    with company[0]() as db:
        db.execute("ALTER TABLE payee_accounts ADD CONSTRAINT synthetic_refusal CHECK (account_last4 <> '2093') NOT VALID")
    try:
        with pytest.raises(psycopg.errors.CheckViolation, match="synthetic_refusal"):
            approve(company, document, revision)
    finally:
        with company[0]() as db:
            db.execute("ALTER TABLE payee_accounts DROP CONSTRAINT synthetic_refusal")
    assert state(company, document)["status"] == "in_review" and rows(company) == []


def test_returning_a_bill_stores_nothing(company):
    document, revision = submitted(company, OLD, 1)
    ok(company[4]("POST", f"/api/documents/{document}/review/decision",
                  json={"decision": "returned", "note": "Ask", "expectedContentRevision": revision}))
    assert rows(company) == []


# ------------------------------------------------------------------------------------------------ three answers

def test_same_changed_and_not_known(company):
    supplier(company)
    first = answer(company, OLD, 1)
    assert (first["accountCheck"], first["checked"], first["accountChanged"], first["held"]) == \
        ("not_known", False, False, False)
    approved(company, OLD, 2)

    same = answer(company, OLD.replace(" ", "-"), 3)
    assert (same["accountCheck"], same["checked"], same["held"], same["notice"]) == ("same", True, False, None)
    changed = answer(company, NEW, 4)
    assert (changed["accountCheck"], changed["checked"], changed["accountChanged"], changed["held"]) == \
        ("changed", True, True, True)
    assert changed["flag"]["code"] == "FS-BANK-CHANGE" and changed["notice"] is None
    unread = answer(company, None, 5)
    assert (unread["accountCheck"], unread["checked"], unread["held"]) == ("not_known", False, False)


def test_not_known_is_a_plain_line_and_never_a_block(company, monkeypatch):
    monkeypatch.setenv("AI_ASSIST", "on")
    monkeypatch.setattr("services.routes.insights.routes.connect", company[0])
    supplier(company)
    first, revision = submitted(company, NEW, 1)
    line = hold_of(company, first)["notice"]
    assert line["title"] == "Bank account not compared" and "ending 4417" in line["text"]
    shield = warnings(company, first)
    assert shield["notes"] == [{"code": "PAYEE-NOT-KNOWN", **line}]
    assert "FS-BANK-CHANGE" not in {flag["code"] for flag in shield["flags"]}
    ok(approve(company, first, revision))
    assert warnings(company, first)["notes"] == [] and hold_of(company, first)["notice"] is None  # decided

    unread, revision = submitted(company, None, 2)
    assert "No bank account was read on this bill" in hold_of(company, unread)["notice"]["text"]
    ok(approve(company, unread, revision))
    assert answer(company, NEW, 3)["accountCheck"] == "same"  # the unread bill takes nothing away


def test_a_changed_account_is_held_when_the_earlier_bills_ocr_files_are_gone(company, monkeypatch):
    """A restart of the hosted server loses them. On ``features`` this bill passed in silence."""
    supplier(company)
    with monkeypatch.context() as patch:
        patch.setattr(fraud, "ocr_rows", lambda *_args: ["Maybank", f"Account No: {OLD}"])
        approved(company, None, 1)
    document, revision = submitted(company, NEW, 2)
    shown = hold_of(company, document)
    assert "2093" in shown["flag"]["message"] and "4417" in shown["flag"]["message"]
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")
    assert answer(company, OLD, 3)["accountCheck"] == "same"


def test_an_earlier_bill_with_no_stored_account_still_holds_a_change_but_never_answers_same(company):
    """Bills approved before this package, until the fill-in runs."""
    supplier(company)
    approved(company, OLD, 1)
    forget(company)
    assert answer(company, NEW, 2)["accountCheck"] == "changed"
    shown = answer(company, OLD, 3)
    assert shown["accountCheck"] == "not_known"
    assert "also printed on an earlier approved bill" in shown["notice"]["text"]
    assert "No bank account is on record" not in shown["notice"]["text"]


def forget(books):
    with books[0]() as db:
        db.execute("ALTER TABLE payee_accounts DISABLE TRIGGER payee_accounts_append_only_row")
        db.execute("DELETE FROM payee_accounts WHERE tenant_id=%s", (books[1],))
        db.execute("ALTER TABLE payee_accounts ENABLE TRIGGER payee_accounts_append_only_row")


# ------------------------------------------------------------------------------------------------ which row counts

def test_a_withdrawn_approval_does_not_count_and_a_second_approval_does(company):
    supplier(company)
    document = approved(company, OLD, 1)
    withdraw(company, document)
    assert len(rows(company, document)) == 1  # the row stays: it is a record
    assert answer(company, OLD, 2)["accountCheck"] == answer(company, NEW, 3)["accountCheck"] == "not_known"

    print_account(company, document, NEW)  # the person corrects the account; the bill is approved again
    revision = state(company, document)["revision"]
    ok(company[4]("POST", f"/api/documents/{document}/review", "accountant",
                  json={"decision": "submitted", "note": "corrected", "expectedContentRevision": revision}))
    ok(approve(company, document, revision))
    assert [row["account_last4"] for row in rows(company, document)] == ["2093", "4417"]
    assert answer(company, NEW, 4)["accountCheck"] == "same"
    assert answer(company, OLD, 5)["accountCheck"] == "changed"


def posted(books, number, n):
    users = books[2]
    document, revision = submitted(books, number, n)
    done = decide(books, users["admin"], propose(books, users["accountant"], "document.approve_and_post", {
        "documentId": document, "expectedContentRevision": revision}))
    return document, done.result["journalId"]


def reversed_bill(books, number, n):
    """Approved, posted, and its posting reversed."""
    document, journal = posted(books, number, n)
    ok(books[4]("POST", f"/api/ledger/journals/{journal}/reverse", json={"reason": "wrong account"}), 201)
    return document


def test_an_account_only_on_a_reversed_bill_is_not_known_and_the_line_says_so(company):
    supplier(company)
    reversed_bill(company, OLD, 1)
    shown = answer(company, OLD, 2)
    assert (shown["accountCheck"], shown["checked"], shown["held"]) == ("not_known", False, False)
    assert "ending 2093" in shown["notice"]["text"] and "reversed" in shown["notice"]["text"]
    assert "No bank account is on record" not in shown["notice"]["text"]
    assert answer(company, NEW, 3)["accountCheck"] == "changed"  # the hold for a person is as it was


@pytest.mark.parametrize("stored", [True, False], ids=["stored", "before_the_fill_in"])
def test_the_second_bill_after_a_caught_fraud_is_held(company, stored):
    """Two good bills carry one account and a reversed one another: a new bill with that other account is changed."""
    supplier(company)
    approved(company, OLD, 1)
    posted(company, OLD, 2)
    with company[0]() as db:  # the false bill came in while the hold was off
        payee_check.set_hold(db, company[2]["admin"], False, "synthetic: hold off")
    reversed_bill(company, NEW, 3)
    with company[0]() as db:
        payee_check.set_hold(db, company[2]["admin"], True, "synthetic: hold on")
    if not stored:
        forget(company)
    document, revision = submitted(company, NEW, 4)
    shown = hold_of(company, document)
    assert (shown["accountCheck"], shown["accountChanged"], shown["held"], shown["notice"]) == \
        ("changed", True, True, None)
    assert "2093" in shown["flag"]["message"] and "last 2 approved documents" in shown["flag"]["message"]
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")
    assert answer(company, OLD, 5)["accountCheck"] == ("same" if stored else "not_known")


def in_the_name(patch, name, number):
    """The page prints this account in this name. It counts for the documents whose account is this number."""
    patch.setattr(fraud, "ocr_rows", lambda *_args: [
        "Bank", "Bank Teladan Berhad", "Nama Akaun", name, "No. Akaun", fraud.digits_only(number)])


def test_a_strangers_account_is_held_when_the_supplier_has_another(company, monkeypatch):
    supplier(company)
    approved(company, OLD, 1)
    in_the_name(monkeypatch, "Someone Else", NEW)
    document, revision = submitted(company, None, 2)  # the number is only on the page
    shown = hold_of(company, document)
    assert (shown["accountCheck"], shown["held"], shown["notice"]) == ("changed", True, None)
    assert "Someone Else" in {row["value"] for row in shown["flag"]["evidence"]}
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")


def test_the_suppliers_own_account_in_a_misread_name_costs_a_look_and_no_hold(company, monkeypatch):
    supplier(company)
    approved(company, OLD, 1)
    assert answer(company, OLD, 2)["accountCheck"] == "same"
    in_the_name(monkeypatch, SUPPLIER.replace("i", "l", 1), OLD)
    document, revision = submitted(company, OLD, 3)
    shown = hold_of(company, document)
    assert (shown["accountCheck"], shown["checked"], shown["held"]) == ("not_known", False, False)
    assert "does not match this supplier's name" in shown["notice"]["text"]
    ok(approve(company, document, revision))


def test_one_approval_of_an_account_in_another_name_never_makes_a_later_bill_the_same(company, monkeypatch):
    supplier(company)
    with monkeypatch.context() as patch:
        in_the_name(patch, "Someone Else", NEW)
        document, revision = submitted(company, NEW, 1)
        shown = hold_of(company, document)
        assert (shown["accountCheck"], shown["held"]) == ("not_known", False)
        assert 'in the name "Someone Else"' in shown["notice"]["text"] and "ending 4417" in shown["notice"]["text"]
        ok(approve(company, document, revision))
        [row] = rows(company, document)
        assert (row["account_last4"], row["source"]) == ("4417", "person")
        again = answer(company, NEW, 2)  # the same name again
        assert (again["accountCheck"], again["held"]) == ("not_known", False)
    later = answer(company, NEW, 3)  # and with no name on the page, or the OCR files gone
    assert (later["accountCheck"], later["held"]) == ("not_known", False)
    assert "on record only from a bill" in later["notice"]["text"]
    assert answer(company, OLD, 4)["accountCheck"] == "changed"
    approved(company, NEW, 5)  # a person approves it on a bill that gives no other name
    assert answer(company, NEW, 6)["accountCheck"] == "same"


def test_a_bill_set_aside_does_not_count(company):
    supplier(company)
    document = approved(company, OLD, 1)
    with company[0]() as db:
        db.execute("UPDATE documents SET excluded_at=now(),excluded_reason='SAMPLE' WHERE id=%s", (document,))
    assert answer(company, OLD, 2)["accountCheck"] == "not_known"


def test_another_companys_rows_are_never_read(company):
    connect, _tenant, users, *_ = company
    other = users["outsider"]
    supplier(company)
    approved(company, OLD, 1)
    with connect() as db:  # the same supplier, account and key, stored for another company
        document = insert_document(db, other, kind="bill", category="accounts_payable", status="validated")
        db.execute("""INSERT INTO payee_accounts(tenant_id,document_id,content_revision,supplier_key,account_key,
                account_last4,source) SELECT %s,%s,1,supplier_key,%s,'9988','field' FROM payee_accounts LIMIT 1""",
                   (other["tenant_id"], document, "a" * 64))
    shown = answer(company, OTHER, 2)
    assert shown["accountCheck"] == "changed" and "9988" not in shown["flag"]["evidence"][1]["value"]
    with connect() as db:
        ours = fraud.load_documents(db, {"tenant_id": company[1], "role": "local_admin", "id": None}).on_file
        theirs = fraud.load_documents(db, {**other, "role": "local_admin"}).on_file
    assert {item.last4 for found in ours.values() for item in found} == {"2093"}
    assert {item.last4 for found in theirs.values() for item in found} == {"9988"}
    with pytest.raises(psycopg.errors.ForeignKeyViolation), connect() as db:  # nor written across companies
        db.execute("""INSERT INTO payee_accounts(tenant_id,document_id,content_revision,supplier_key,source)
            VALUES (%s,%s,1,'x','none')""", (company[1], document))


# ------------------------------------------------------------------------------------------------ the table

def test_the_rows_are_append_only_and_hold_an_account_or_none(company):
    connect, tenant, *_ = company
    document = approved(company, OLD, 1)
    for statement in ("UPDATE payee_accounts SET source='ocr'", "DELETE FROM payee_accounts", "TRUNCATE payee_accounts"):
        with pytest.raises(psycopg.Error, match="AGENT_LOG_APPEND_ONLY"), connect() as db:
            db.execute(statement)
    for key, last4, source in ((None, None, "field"), ("a" * 64, "1234", "none"), ("a" * 64, None, "field"),
                               (fraud.digits_only(OLD), "2093", "field"), ("a" * 64, "2093", "guess")):
        with pytest.raises(psycopg.errors.CheckViolation), connect() as db:
            db.execute("""INSERT INTO payee_accounts(tenant_id,document_id,content_revision,supplier_key,account_key,
                account_last4,source) VALUES (%s,%s,1,'x',%s,%s,%s)""", (tenant, document, key, last4, source))


def test_the_migration_is_in_the_schema_file_and_runs_twice(company):
    text = MIGRATION.read_text(encoding="utf-8")
    assert text.strip() in (ROOT / "database/PostgreSQL Database schema.sql").read_text(encoding="utf-8-sig")
    approved(company, OLD, 1)
    before = rows(company)
    with company[0]() as db:
        db.execute(text)
        db.execute(text)
    assert rows(company) == before


# ------------------------------------------------------------------------------------------------ earlier bills

def test_the_fill_in_writes_nothing_on_a_dry_run_and_nothing_twice(company):
    from services.controls import payee_fill_in

    supplier(company)
    read, unread = approved(company, OLD, 1), approved(company, None, 2)
    waiting, _revision = submitted(company, OLD, 3)
    forget(company)
    with company[0]() as db:
        plan = payee_fill_in.run(db, company[1], apply=False)
    assert (plan["approvedBills"], plan["stored"], plan["toStore"], plan["notRead"]) == (2, 0, 1, 1)
    assert rows(company) == []

    with company[0]() as db:
        assert payee_fill_in.run(db, company[1], apply=True)["written"] == 1
    [row] = rows(company)
    assert (str(row["document_id"]), row["account_last4"], row["recorded_by"]) == (read, "2093", None)
    assert hold_of(company, waiting)["accountCheck"] == "same"
    with company[0]() as db:
        assert payee_fill_in.run(db, company[1], apply=True)["written"] == 0
    assert rows(company, unread) == []


def test_the_supplier_name_read_differently_is_not_known(company):
    supplier(company)
    approved(company, OLD, 1)
    document, _revision = submitted(company, NEW, 2)
    with company[0]() as db:
        db.execute("""UPDATE field_predictions SET current_value='Synthetic Utillty Bhd'
            WHERE document_id=%s AND field_key='supplier'""", (document,))
    assert hold_of(company, document)["accountCheck"] == "not_known"
    assert SUPPLIER not in hold_of(company, document)["notice"]["text"]


def test_the_fill_in_command_refuses_a_database_that_is_not_on_this_machine(monkeypatch, capsys):
    from scripts.ops import fill_in_payee_accounts as command

    monkeypatch.setenv("DATABASE_URL", "postgresql://demo@uat.example.invalid/accounting")
    monkeypatch.setattr("database.connection.connect", lambda: pytest.fail("it connected"))
    assert command.main(["--apply"]) == 2 and "Nothing was done" in capsys.readouterr().err
