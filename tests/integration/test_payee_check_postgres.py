"""SEC-06: the bank-detail change hold, against a disposable loopback PostgreSQL database (docs/specs/SEC-06.md).

Uses the D5-D7 fixtures (TEST_DATABASE_URL) and the AG-06 helpers: synthetic supplier bills that pass validation and
go through the same routes a person uses. The supplier's earlier approved bill prints one account; the bill under
test prints another.

Checks: every approval path refuses the bill with a code and the request ID; the lanes' facts fail on it; only a
person's confirmed call-back, on a number that was on file before the bill arrived, lifts the hold; the records are
append-only; the switch is logged; companies never see each other; approvals and call-backs do not overlap; the
migration runs twice.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi import HTTPException
from psycopg.types.json import Jsonb

import main
from services.agents.actions import documents as actions
from services.agents.facts import controls
from services.controls import payee_check
from services.insights import fraud
from services.routes.agents import payee
from services.routes.documents import routes as document_routes
from services.routes.review import lanes
from tests.integration import test_document_actions_postgres as ag06
from tests.integration import test_uat_d5_d7_postgres as d5_d7
from tests.integration.test_document_actions_postgres import (
    bill,
    decide,
    propose,
    refused,
    state,
)
from tests.integration.test_uat_d5_d7_postgres import ok
from validation.matching.vendor_matching import normalize_vendor_name

pytestmark = pytest.mark.runtime_defaults
database, d5_company = d5_d7.database, d5_d7.company  # the D5-D7 fixtures, used by name
ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "database/migrations/20261223_payee_call_backs.sql"
SUPPLIER = "Synthetic Utility Sdn Bhd"
OLD, NEW, OTHER = "5140 9900 2093", "8604 1233 4417", "7711 2222 9988"
PHONE = "+60 82 555 010"


@pytest.fixture
def company(database, d5_company, monkeypatch):
    for module in (payee, lanes, document_routes):
        monkeypatch.setattr(module, "connect", database)
    return d5_company


# ------------------------------------------------------------------------------------------------ helpers

def supplier(books, phone=PHONE, tenant=None):
    with books[0]() as db:
        return db.execute("INSERT INTO vendors(tenant_id,vendor_name,phone) VALUES (%s,%s,%s) RETURNING id",
                          (tenant or books[1], SUPPLIER, phone)).fetchone()["id"]


def print_account(books, document, number, field="payment_account_number"):
    with books[0]() as db:  # a second call corrects the value, as a person does: what was read stays as it was
        done = db.execute("""UPDATE field_predictions SET current_value=%s,corrected_by=%s,corrected_at=now()
            WHERE document_id=%s AND field_key=%s""", (number, books[2]["accountant"]["id"], document, field)).rowcount
        if not done:
            db.execute("""INSERT INTO field_predictions(document_id,extraction_id,field_key,field_label,current_value,
                    normalized_value,raw_value,extraction_state,resolution,evidence,candidates)
                SELECT %s,id,%s,'Payment account',%s,%s,%s,'resolved','parser_preserved',%s,%s FROM raw_extractions
                WHERE document_id=%s AND is_current""",
                       (document, field, number, number, number, Jsonb([]), Jsonb([]), document))


def submitted(books, number, n):
    document, revision = bill(books, n=n)
    if number:
        print_account(books, document, number)
    with books[0]() as db:  # the accountant checked every field, as the review lanes' bulk approval requires
        db.execute("""UPDATE field_predictions SET current_value=COALESCE(current_value,normalized_value),corrected_by=%s,
            corrected_at=now() WHERE document_id=%s""", (books[2]["accountant"]["id"], document))
    ok(books[4]("POST", f"/api/documents/{document}/review", "accountant",
                json={"decision": "submitted", "note": "ready", "expectedContentRevision": revision}))
    return document, revision


def approve(books, document, revision, actor="admin"):
    return books[4]("POST", f"/api/documents/{document}/review/decision", actor,
                    json={"decision": "approved", "note": "ok", "expectedContentRevision": revision})


def held_bill(books, phone=PHONE, number=NEW):
    """One approved bill on the old account, then a submitted bill on another. The number is on file before both."""
    supplier(books, phone)
    ok(approve(books, *submitted(books, OLD, 1)))
    return submitted(books, number, 2)


def hold_of(books, document, actor="accountant"):
    return ok(books[4]("GET", f"/api/agents/payee/documents/{document}", actor))


def call_body(books, document, result="confirmed", **changes):
    shown = hold_of(books, document)
    body = {"numberId": shown["numbers"][0]["id"] if shown["numbers"] else str(uuid4()),
            "calledAt": datetime.now(UTC).isoformat(),
            "answeredBy": None if result == "no_answer" else "Synthetic Person, accounts", "result": result,
            "expectedContentRevision": shown["contentRevision"], "accountLast4": shown["accountLast4"] or "0000"}
    return {**body, **changes}


def call(books, document, result="confirmed", actor="accountant", **changes):
    return books[4]("POST", f"/api/agents/payee/documents/{document}/call-backs", actor,
                    json=call_body(books, document, result, **changes))


def switch(books, enabled, actor="admin", reason="Synthetic reason"):
    return books[4]("PUT", "/api/agents/payee/hold", actor, json={"enabled": enabled, "reason": reason})


def coded(response, status, code):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code and detail["requestId"] and detail["message"], detail
    return detail


def audits(books, action, resource=None):
    with books[0]() as db:
        rows = db.execute("""SELECT user_id,role,resource,details FROM audit_logs WHERE tenant_id=%s AND action=%s
            ORDER BY created_at""", (books[1], action)).fetchall()
    return [{**row, "details": row["details"] if isinstance(row["details"], dict) else json.loads(row["details"])}
            for row in rows if resource is None or row["resource"] == str(resource)]


def undecided(books, document):
    now = state(books, document)
    return now["status"] == "in_review" and now["decisions"] == [] and not now["record"] and not now["journals"]


# ------------------------------------------------------------------------------------------------ every approval path

@pytest.mark.parametrize("ai_assist", ["off", "on"])
def test_a_changed_account_cannot_be_approved_through_any_route_or_action(company, monkeypatch, caplog, ai_assist):
    monkeypatch.setenv("AI_ASSIST", ai_assist)
    connect, _, users, _, request = company
    document, revision = held_bill(company)
    item = {"documentId": document, "expectedContentRevision": revision}
    lane_item = {"documentId": document, "contentRevision": revision}

    assert "4417" in coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")["message"]
    assert approve(company, document, revision, "colleague").status_code >= 400
    assert undecided(company, document)

    answer = ok(request("POST", "/api/documents/review/bulk-decision", json={"items": [item], "decision": "approved"}))
    result = answer["results"][0]
    assert result["ok"] is False and result["code"] == "PAYEE_ACCOUNT_HELD"
    assert result["requestId"] in caplog.text  # the same ID as in the server log
    assert isinstance(result["reason"], str) and undecided(company, document)

    for save in (False, True):  # the review lanes' bulk approval, with and without saving to records
        answer = ok(request("POST", "/api/review/bulk-approve", json={"items": [lane_item], "saveToRecords": save}))
        reason = answer["results"][0]["reason"]
        assert reason["code"] == "PAYEE_ACCOUNT_HELD" and reason["message"], answer
        assert reason["details"]["requestId"] in caplog.text
        assert undecided(company, document)

    # The policy lane: the agent itself, and a person approving its proposal.
    args = {"documentId": document, "expectedContentRevision": revision}
    agent = ag06.agent(company, "controls")
    with pytest.raises(HTTPException) as lane, connect() as db:
        actions.run_approve(db, agent, actions.ReviewArgs(**args))
    assert lane.value.status_code == 409
    assert "PAYEE_ACCOUNT_HELD" in lane.value.detail and "request " in lane.value.detail
    outcome = decide(company, users["admin"], propose(company, agent, "document.approve_under_policy", args))
    assert outcome.status == "failed" and undecided(company, document)

    # Approve and post in one step is refused before anything is proposed, and when it runs.
    refused("PAYEE_ACCOUNT_HELD", propose, company, users["accountant"], "document.approve_and_post", args)
    with pytest.raises(HTTPException) as posted, connect() as db:
        actions.run_approve_and_post(db, users["admin"], actions.ApproveAndPostArgs(**args))
    assert "PAYEE_ACCOUNT_HELD" in str(posted.value.detail) and undecided(company, document)
    assert request("POST", f"/api/records/from-document/{document}").status_code >= 400
    assert undecided(company, document)


def test_the_lanes_facts_fail_on_a_changed_account_and_not_on_the_usual_one(company):
    connect, tenant, *_ = company
    document, _ = held_bill(company)
    usual, _ = submitted(company, OLD, 3)
    with connect() as db:
        changed, same = (controls.explain(db, tenant, item)["no_flags"] for item in (document, usual))
    assert changed["passed"] is False and "FS-BANK-CHANGE" in changed["codes"]
    assert "FS-BANK-CHANGE" not in same["codes"]


def test_the_usual_account_a_first_bill_and_a_bill_with_no_account_are_not_held(company):
    supplier(company)
    for n, number in enumerate((OLD, OLD.replace(" ", "-"), None), start=1):
        ok(approve(company, *submitted(company, number, n)))
    assert audits(company, payee_check.LIFTED) == []


def test_returning_a_held_bill_needs_no_call(company):
    document, revision = held_bill(company)
    ok(company[4]("POST", f"/api/documents/{document}/review/decision",
                  json={"decision": "returned", "note": "Ask the supplier", "expectedContentRevision": revision}))
    assert state(company, document)["decisions"] == ["returned"]


# ------------------------------------------------------------------------------------------------ the call-back

def test_a_confirmed_call_lifts_the_hold_for_a_person_and_never_for_an_agent(company):
    connect, _, users, _, _ = company
    document, revision = held_bill(company)
    shown = hold_of(company, document)
    assert shown["held"] and shown["accountLast4"] == "4417" and [n["phone"] for n in shown["numbers"]] == [PHONE]
    record = ok(call(company, document), 201)
    assert record["numberUsed"] == PHONE and record["calledBy"] == str(users["accountant"]["id"])
    assert record["answeredBy"] and record["calledAt"] and record["result"] == "confirmed"
    assert hold_of(company, document)["held"] is False

    agent, args = ag06.agent(company, "controls"), {"documentId": document, "expectedContentRevision": revision}
    with pytest.raises(HTTPException, match="PAYEE_ACCOUNT_HELD"), connect() as db:
        actions.run_approve(db, agent, actions.ReviewArgs(**args))
    assert undecided(company, document)

    ok(approve(company, document, revision))
    assert state(company, document)["decisions"] == ["approved"]
    assert audits(company, payee_check.LIFTED, document)[0]["details"]["callBackId"] == record["id"]
    assert audits(company, payee_check.CALLED, document)[0]["details"]["requestId"] != "-"
    # Once approved there is no hold left to call about.
    coded(call(company, document), 409, "PAYEE_NOT_HELD")


def test_after_a_confirmed_call_the_bulk_routes_and_approve_and_post_work_for_a_person(company):
    _, _, users, _, request = company
    document, revision = held_bill(company)
    ok(call(company, document), 201)
    answer = ok(request("POST", "/api/review/bulk-approve", json={
        "items": [{"documentId": document, "contentRevision": revision}], "saveToRecords": False}))
    assert state(company, document)["decisions"] == ["approved"], answer

    second, revision = submitted(company, OTHER, 3)
    ok(call(company, second), 201)
    proposal = propose(company, users["accountant"], "document.approve_and_post",
                       {"documentId": second, "expectedContentRevision": revision})
    assert decide(company, users["admin"], proposal).status == "executed"
    assert state(company, second)["journals"] == [("document", "posted")]


def test_no_lane_posts_a_bill_whose_account_differs_even_after_a_person_approved_it(company):
    connect, *_ = company
    document, revision = held_bill(company)
    ok(switch(company, False))
    ok(approve(company, document, revision))
    bills = ag06.agent(company, "bills")
    refused("PAYEE_ACCOUNT_HELD", propose, company, bills, "document.post_bill", {"documentId": document})
    with pytest.raises(HTTPException) as posted, connect() as db:
        actions.run_post_bill(db, bills, actions.PostBillArgs(documentId=document))
    assert posted.value.status_code == 409 and not state(company, document)["record"]


@pytest.mark.parametrize("result", ["not_confirmed", "no_answer"])
def test_a_call_that_did_not_confirm_keeps_the_hold_and_the_newest_result_decides(company, result):
    document, revision = held_bill(company)
    ok(call(company, document, result), 201)
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")
    ok(call(company, document), 201)
    ok(call(company, document, result), 201)  # a later call takes the confirmation back
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")
    ok(call(company, document), 201)
    ok(approve(company, document, revision))


def test_a_call_about_one_account_never_lifts_the_hold_for_another_account_or_document(company):
    document, revision = held_bill(company)
    ok(call(company, document), 201)
    print_account(company, document, OTHER)  # the account on the bill is now a third one
    revision = state(company, document)["revision"]
    assert hold_of(company, document)["held"] is True
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")
    coded(call(company, document, accountLast4="4417"), 409, "PAYEE_DOCUMENT_CHANGED")
    coded(call(company, document, expectedContentRevision=revision + 1), 409, "PAYEE_DOCUMENT_CHANGED")

    same_account, its_revision = submitted(company, NEW, 3)  # another bill needs its own call
    coded(approve(company, same_account, its_revision), 409, "PAYEE_ACCOUNT_HELD")


def test_the_account_key_depends_on_the_company_and_the_supplier(company):
    connect, tenant, *_ = company
    document, _ = held_bill(company)
    with connect() as db:
        key = payee_check.find_change(db, tenant, document).account_key
    digits = fraud.digits_only(NEW)
    assert key == payee_check._account_key(tenant, normalize_vendor_name(SUPPLIER), digits)
    assert key != payee_check._account_key(tenant, normalize_vendor_name("Another Supplier Sdn Bhd"), digits)
    assert key != payee_check._account_key(uuid4(), normalize_vendor_name(SUPPLIER), digits)


# ------------------------------------------------------------------------------------------------ the number

def test_only_a_number_on_file_before_the_document_arrived_can_be_used(company):
    connect, tenant, *_ = company
    vendor = supplier(company)
    ok(approve(company, *submitted(company, OLD, 1)))
    document, _ = submitted(company, NEW, 2)
    with connect() as db:  # after the bill arrived, somebody "updates" the supplier's phone and adds a contact
        db.execute("UPDATE vendors SET phone='+60 11 999 9999' WHERE id=%s", (vendor,))
        db.execute("""INSERT INTO supplier_contacts(tenant_id,vendor_id,contact_name,phone)
            VALUES (%s,%s,'New contact','+60 11 888 8888')""", (tenant, vendor))
        late = [str(r["id"]) for r in db.execute(
            "SELECT id FROM supplier_phone_log WHERE vendor_id=%s AND phone LIKE '+60 11%%'", (vendor,))]
    assert [n["phone"] for n in hold_of(company, document)["numbers"]] == [PHONE]
    assert len(late) == 2
    for number in (*late, str(uuid4())):
        coded(call(company, document, numberId=number), 422, "PAYEE_NUMBER_NOT_ON_FILE")
    # A number typed from the document is not a field of the request, under any name, nor an id.
    for typed in ({"number": "+60 11 999 9999"}, {"numberUsed": "+60 11 999 9999"}, {"numberId": "+60 11 999 9999"}):
        coded(call(company, document, **typed), 422, "PAYEE_INVALID")
    assert undecided(company, document)
    assert ok(call(company, document), 201)["numberUsed"] == PHONE  # the old number, although the supplier row changed


def test_a_contacts_number_counts_and_a_removed_one_does_not(company):
    connect, tenant, *_ = company
    vendor = supplier(company, phone=None)
    with connect() as db:
        for name, phone in (("Kept", "+60 82 555 020"), ("Removed", "+60 82 555 030")):
            db.execute("INSERT INTO supplier_contacts(tenant_id,vendor_id,contact_name,phone) VALUES (%s,%s,%s,%s)",
                       (tenant, vendor, name, phone))
    with connect() as db:
        db.execute("UPDATE supplier_contacts SET phone=NULL WHERE vendor_id=%s AND contact_name='Removed'", (vendor,))
    ok(approve(company, *submitted(company, OLD, 1)))
    document, _ = submitted(company, NEW, 2)
    assert [(n["name"], n["phone"]) for n in hold_of(company, document)["numbers"]] == [("Kept", "+60 82 555 020")]


def test_a_supplier_with_no_number_on_file_stays_held(company):
    document, revision = held_bill(company, phone=None)
    assert hold_of(company, document)["numbers"] == []
    coded(call(company, document), 422, "PAYEE_NUMBER_NOT_ON_FILE")
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")


def test_a_bill_from_a_held_email_arrived_when_the_email_did(company):
    connect, tenant, *_ = company
    document, _ = held_bill(company)
    past = datetime.now(UTC) - timedelta(days=3)
    with connect() as db:
        digest = db.execute("SELECT file_hash_sha256 FROM documents WHERE id=%s", (document,)).fetchone()["file_hash_sha256"]
        message = db.execute("""INSERT INTO inbound_messages(tenant_id,source,message_id,sender_checks,outcome,received_at)
            VALUES (%s,'folder',%s,'none','held',%s) RETURNING id""", (tenant, uuid4().hex, past)).fetchone()["id"]
        db.execute("""INSERT INTO inbound_attachments(tenant_id,message_id,position,filename,content_type,size_bytes,
                sha256,outcome,file_check) VALUES (%s,%s,1,'bill.pdf','application/pdf',100,%s,'held','document')""",
                   (tenant, message, digest))
        assert payee_check.received_at(db, tenant, document) == past
    # The number on file today was entered after the email came in, so it is not offered.
    assert hold_of(company, document)["numbers"] == []


def test_the_call_time_and_who_answered_are_checked(company):
    document, _ = held_bill(company)
    now = datetime.now(UTC)
    for called_at in (now - timedelta(days=1), now + timedelta(hours=1)):
        coded(call(company, document, calledAt=called_at.isoformat()), 422, "PAYEE_CALL_TIME")
    coded(call(company, document, calledAt="2026-12-22T10:00:00"), 422, "PAYEE_INVALID")  # no time zone
    coded(call(company, document, answeredBy="  "), 422, "PAYEE_ANSWERED_BY")
    coded(call(company, document, "no_answer", answeredBy="Somebody"), 422, "PAYEE_ANSWERED_BY")


# ------------------------------------------------------------------------------------------------ who, and which company

COPY_CALL = """INSERT INTO payee_call_backs(tenant_id,document_id,content_revision,account_key,account_last4,
        supplier_name,document_received_at,called_by,number_id,number_used,called_at,answered_by,result)
    SELECT tenant_id,document_id,content_revision,account_key,account_last4,supplier_name,document_received_at,
        COALESCE(%s,called_by),COALESCE(%s,number_id),number_used,called_at,answered_by,result
    FROM payee_call_backs WHERE document_id=%s"""


def test_roles_and_document_access(company):
    connect, tenant, users, _, request = company
    document, _ = held_bill(company)
    body = call_body(company, document)
    path = f"/api/agents/payee/documents/{document}"
    coded(request("GET", path, "colleague"), 404, "PAYEE_DOCUMENT_NOT_FOUND")  # neither owner nor assigned
    coded(request("POST", f"{path}/call-backs", "colleague", json=body), 404, "PAYEE_DOCUMENT_NOT_FOUND")
    coded(switch(company, False, "accountant"), 403, "AGENT_POLICY_ROLE")
    coded(switch(company, False, reason="  "), 422, "PAYEE_INVALID")
    ok(call(company, document, actor="admin"), 201)
    # The database holds the same lines: an agent is never the caller, and only a local admin switches.
    agent = ag06.agent(company, "controls")
    with pytest.raises(payee_check.PayeeRefusal), connect() as db:
        payee_check.set_hold(db, agent, False, "x")
    with pytest.raises(psycopg.errors.CheckViolation, match="PAYEE_HOLD_ACTOR"), connect() as db:
        db.execute("INSERT INTO payee_hold_switches(tenant_id,enabled,reason,actor_id) VALUES (%s,false,'x',%s)",
                   (tenant, users["accountant"]["id"]))
    with pytest.raises(psycopg.errors.CheckViolation, match="PAYEE_CALL_BACK_CALLER"), connect() as db:
        db.execute(COPY_CALL, (agent["id"], None, document))


def test_another_company_sees_and_uses_nothing_of_this_one(company):
    connect, _, users, _, request = company
    other = users["outsider"]["tenant_id"]
    document, _ = held_bill(company)
    body = call_body(company, document)
    path = f"/api/agents/payee/documents/{document}"
    coded(request("GET", path, "outsider"), 404, "PAYEE_DOCUMENT_NOT_FOUND")
    coded(request("POST", f"{path}/call-backs", "outsider", json=body), 404, "PAYEE_DOCUMENT_NOT_FOUND")
    supplier(company, "+60 82 777 777", tenant=other)
    with connect() as db:
        foreign = db.execute("SELECT id FROM supplier_phone_log WHERE tenant_id=%s", (other,)).fetchone()["id"]
    coded(call(company, document, numberId=str(foreign)), 422, "PAYEE_NUMBER_NOT_ON_FILE")
    ok(call(company, document), 201)
    ok(switch(company, False, "outsider"))  # the other company's switch
    assert ok(request("GET", "/api/agents/payee/hold", "admin"))["enabled"] is True
    assert ok(request("GET", "/api/agents/payee/report", "outsider"))["changedAccountBills"] == 0
    with pytest.raises(psycopg.errors.CheckViolation, match="PAYEE_CALL_BACK_NUMBER"), connect() as db:
        db.execute(COPY_CALL, (None, foreign, document))


# ------------------------------------------------------------------------------------------------ records and the switch

def test_the_records_are_append_only(company):
    connect, tenant, *_ = company
    document, _ = held_bill(company)
    ok(call(company, document), 201)
    ok(switch(company, False))
    for table, change in (("payee_call_backs", "result='confirmed'"), ("payee_hold_switches", "enabled=true"),
                          ("supplier_phone_log", "phone='1'")):
        for statement in (f"UPDATE {table} SET {change} WHERE tenant_id=%s", f"DELETE FROM {table} WHERE tenant_id=%s"):
            with pytest.raises(psycopg.Error, match="AGENT_LOG_APPEND_ONLY"), connect() as db:
                db.execute(statement, (tenant,))
        with pytest.raises(psycopg.Error, match="AGENT_LOG_APPEND_ONLY"), connect() as db:
            db.execute(f"TRUNCATE {table} CASCADE")


def test_a_company_can_switch_the_hold_off_and_on_and_both_are_logged(company):
    connect, _, users, _, request = company
    document, revision = held_bill(company)
    coded(switch(company, True), 409, "PAYEE_HOLD_UNCHANGED")
    shown = ok(switch(company, False, reason="Supplier list is being cleaned"))
    assert shown["enabled"] is False and shown["reason"] == "Supplier list is being cleaned"
    ok(switch(company, True))
    coded(approve(company, document, revision), 409, "PAYEE_ACCOUNT_HELD")
    ok(switch(company, False))
    # Off is for people: the lane is still refused.
    with pytest.raises(HTTPException, match="PAYEE_ACCOUNT_HELD"), connect() as db:
        actions.run_approve(db, ag06.agent(company, "controls"),
                            actions.ReviewArgs(documentId=document, expectedContentRevision=revision))
    ok(approve(company, document, revision))
    off, on = audits(company, payee_check.SWITCHED_OFF), audits(company, payee_check.SWITCHED_ON)
    assert len(off) == 2 and len(on) == 1 and str(off[0]["user_id"]) == str(users["admin"]["id"])
    assert off[0]["details"]["reason"] == "Supplier list is being cleaned" and off[0]["details"]["requestId"] != "-"
    assert audits(company, payee_check.NOT_HELD, document)[0]["details"]["code"] == "PAYEE_ACCOUNT_HELD"
    report = ok(request("GET", "/api/agents/payee/report"))
    assert report["approvedWithoutConfirmedCall"] == 1 and report["hold"]["enabled"] is False


def test_the_call_back_rate_is_reported(company):
    request = company[4]
    first, revision = held_bill(company)
    submitted(company, OTHER, 3)
    before = ok(request("GET", "/api/agents/payee/report"))
    assert (before["changedAccountBills"], before["calledBack"], before["callBackRate"]) == (2, 0, 0.0)
    ok(call(company, first), 201)
    ok(approve(company, first, revision))
    after = ok(request("GET", "/api/agents/payee/report?days=30"))
    assert (after["changedAccountBills"], after["calledBack"], after["callBackRate"]) == (2, 1, 0.5)
    assert after["latestResults"]["confirmed"] == 1 and after["approvedWithoutConfirmedCall"] == 0
    coded(request("GET", "/api/agents/payee/report?days=0"), 422, "PAYEE_INVALID")


def test_a_bill_the_check_could_not_include_is_refused(company, monkeypatch):
    document, revision = held_bill(company)
    submitted(company, OLD, 3)  # newer, so with a cap of one the bill under test is left out
    monkeypatch.setattr(fraud, "MAX_DOCUMENTS", 1)
    coded(approve(company, document, revision), 409, "PAYEE_CHECK_UNAVAILABLE")
    shown = hold_of(company, document)
    assert shown["held"] and shown["checked"] is False
    assert undecided(company, document)


# ------------------------------------------------------------------------------------------------ at the same moment

def _waits(future):
    with pytest.raises(TimeoutError):
        future.result(timeout=1.5)


@pytest.mark.parametrize("result,status", [("confirmed", 200), ("not_confirmed", 409)])
def test_an_approval_waits_for_a_call_back_being_recorded(company, result, status):
    connect, _, users, _, _ = company
    document, revision = held_bill(company)
    if result == "not_confirmed":
        ok(call(company, document), 201)  # confirmed first; the call being recorded now takes it back
    body = call_body(company, document, result)
    with ThreadPoolExecutor(1) as pool, connect() as db:
        row = main._lock_workspace_document(db, document, users["accountant"])
        payee_check.record_call_back(db, users["accountant"], row, number_id=body["numberId"],
                                     called_at=datetime.now(UTC), answered_by=body["answeredBy"], result=result,
                                     content_revision=revision, account_last4="4417")
        future = pool.submit(approve, company, document, revision)
        try:
            _waits(future)
        finally:
            db.commit()
        assert future.result(timeout=20).status_code == status


def test_two_first_bills_with_different_accounts_are_not_both_approved(company):
    connect, _, users, _, _ = company
    supplier(company)
    (first, one), (second, two) = submitted(company, OLD, 1), submitted(company, NEW, 2)
    with ThreadPoolExecutor(1) as pool, connect() as db:
        document_routes._decide_document_review(db, users["admin"], first, main.ReviewDecisionInput(
            decision="approved", note="ok", expectedContentRevision=one))
        future = pool.submit(approve, company, second, two)
        try:
            _waits(future)
        finally:
            db.commit()
        coded(future.result(timeout=20), 409, "PAYEE_ACCOUNT_HELD")


# ------------------------------------------------------------------------------------------------ the migration

def test_the_migration_is_in_the_schema_file_and_runs_twice_without_changing_a_row(company):
    connect, tenant, *_ = company
    text = MIGRATION.read_text(encoding="utf-8")
    assert text.strip() in (ROOT / "database/PostgreSQL Database schema.sql").read_text(encoding="utf-8-sig")
    document, _ = held_bill(company)
    ok(call(company, document), 201)
    count = """SELECT (SELECT count(*) FROM supplier_phone_log) AS a, (SELECT count(*) FROM payee_call_backs) AS b,
        (SELECT count(*) FROM payee_hold_switches) AS c"""
    with connect() as db:
        before = db.execute(count).fetchone()
        db.execute(text)
        db.execute(text)
        assert db.execute(count).fetchone() == before
    with pytest.raises(psycopg.Error, match="AGENT_LOG_APPEND_ONLY"), connect() as db:
        db.execute("DELETE FROM payee_call_backs WHERE tenant_id=%s", (tenant,))


def test_numbers_already_on_file_are_logged_as_of_their_last_change(company):
    connect, tenant, *_ = company
    with connect() as db:  # a company from before this package: rows, but no log
        db.execute("DROP TRIGGER vendors_phone_log ON vendors")
        db.execute("DROP TRIGGER supplier_contacts_phone_log ON supplier_contacts")
        vendor = db.execute("""INSERT INTO vendors(tenant_id,vendor_name,phone,created_at,updated_at)
            VALUES (%s,'Old Supplier',' 082 111 222 ','2026-01-01','2026-06-01') RETURNING id""", (tenant,)).fetchone()["id"]
        db.execute("""INSERT INTO supplier_contacts(tenant_id,vendor_id,contact_name,phone,created_at,updated_at)
            VALUES (%s,%s,'Contact','082 333 444','2026-02-01','2026-02-01'),(%s,%s,'None',' ','2026-02-01','2026-02-01')""",
                   (tenant, vendor, tenant, vendor))
        db.execute(MIGRATION.read_text(encoding="utf-8"))
        rows = db.execute("SELECT source,phone,valid_from::date::text AS day FROM supplier_phone_log WHERE vendor_id=%s ORDER BY seq",
                          (vendor,)).fetchall()
        assert [tuple(row.values()) for row in rows] == [("supplier", "082 111 222", "2026-06-01"),
                                                         ("contact", "082 333 444", "2026-02-01")]
        assert db.execute("""SELECT count(*) AS n FROM pg_trigger WHERE tgname IN
            ('vendors_phone_log','supplier_contacts_phone_log')""").fetchone()["n"] == 2
