"""AG-06: the document actions and their undo, against a disposable loopback PostgreSQL database.

Uses the D5-D7 fixtures (TEST_DATABASE_URL): one company with an open August period, accounts 2000 (payables) and
5000 (expense), an owner accountant, a colleague accountant, a local admin and another company's admin. Each test
builds a synthetic supplier bill that passes validation, through the same routes a person uses.

Checks:
- each action runs through the AG-04 runner (propose, a person approves) and does what the route does;
- each undo: return in review, withdraw an approval, reverse the journal;
- the document-access checks of the inner functions hold for the actor (an unassigned accountant, another company);
- ``document.approve_and_post`` is refused for an agent and for anyone who is not a local admin, refuses a changed
  journal, and approves and posts in one transaction (a failed post leaves nothing behind);
- a proposal writes nothing but the proposal.
"""
from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from psycopg.types.json import Jsonb

import main  # noqa: F401  (loads the app before its route modules: they import from main)
from services.agents import runner
from services.agents.actions import documents as actions
from services.agents.principals import agent_actor
from services.agents.registry import Registry
from services.routes.documents import routes as document_routes
from services.routes.erp import documents as erp
from tests.extraction.test_multidocument import contract, source
from tests.integration import test_uat_d5_d7_postgres as d5_d7
from tests.integration.test_uat_d5_d7_postgres import insert_document, ok

pytestmark = pytest.mark.runtime_defaults
database, company = d5_d7.database, d5_d7.company  # the D5-D7 fixtures, used by name

REGISTRY = Registry()
REGISTRY.add_module(actions)
BILL = ("Utility Bill", "Issuer: Synthetic Utility Sdn Bhd", "Bill reference: SYN-B-{n}", "Date: 2026-08-12",
        "Currency: MYR", "Total: 100.00", "Amount due: 100.00", "Due date: 2026-08-31")


# ------------------------------------------------------------------------------------------------ helpers

def bill(books, *, kind="bill", category="accounts_payable", n=1):
    """A synthetic supplier bill with one line, checked and revalidated by its owner accountant (status extracted)."""
    connect, _, users, _, request = books
    owner = users["accountant"]
    raw, mapped = contract(source(*(line.format(n=n) for line in BILL)))
    with connect() as db:
        # A known supplier, so the supplier-list check (EX-008) passes as it does for a real company's books.
        db.execute("""INSERT INTO vendors(tenant_id,vendor_name) SELECT %s,'Synthetic Utility Sdn Bhd'
            WHERE NOT EXISTS (SELECT 1 FROM vendors WHERE tenant_id=%s AND vendor_name='Synthetic Utility Sdn Bhd')""",
                   (owner["tenant_id"], owner["tenant_id"]))
        document = insert_document(db, owner, kind=kind, category=category)
        extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,raw_json)
            VALUES (%s,1,true,'parser_only',%s) RETURNING id""", (document, Jsonb(raw))).fetchone()["id"]
        keys = ("field_key", "field_label", "current_value", "normalized_value", "raw_value", "extraction_state",
                "resolution", "evidence", "candidates")
        for row in mapped["fields"]:
            values = [Jsonb(row[key]) if key in {"evidence", "candidates"} else row[key] for key in keys]
            db.execute("INSERT INTO field_predictions(document_id,extraction_id," + ",".join(keys) + ") VALUES ("
                       + ",".join(["%s"] * 11) + ")", [document, extraction, *values])
    revision = ok(request("POST", f"/api/documents/{document}/line-items", "accountant", json={
        "description": "Electricity July 2026", "quantity": "1", "unitPrice": "100.00", "amount": "100.00",
        "sourcePage": 1, "sourceNote": "Transcribed the source bill", "expectedContentRevision": 1,
    }), 201)["contentRevision"]
    with connect() as db:
        db.execute("""UPDATE field_predictions SET corrected_by=%s,corrected_at=now(),
            current_value=COALESCE(current_value,normalized_value) WHERE document_id=%s AND field_key IN
            ('supplier','date','currency','total','amount_due')""", (owner["id"], document))
    ok(request("POST", f"/api/documents/{document}/revalidate", "accountant"))
    return str(document), revision


def submitted(books, **kwargs):
    document, revision = bill(books, **kwargs)
    ok(books[4]("POST", f"/api/documents/{document}/review", "accountant",
                json={"decision": "submitted", "note": "ready", "expectedContentRevision": revision}))
    return document, revision


def approved(books, **kwargs):
    document, revision = submitted(books, **kwargs)
    ok(books[4]("POST", f"/api/documents/{document}/review/decision",
                json={"decision": "approved", "note": "ok", "expectedContentRevision": revision}))
    return document, revision


def agent(books, key):
    connect, tenant = books[0], books[1]
    with connect() as db:
        return agent_actor(db, tenant, key)


def propose(books, actor, name, arguments):
    with books[0]() as db:
        return runner.propose(db, actor, name, arguments, registry=REGISTRY)


def decide(books, person, row, decision="approved"):
    with books[0]() as db:
        return runner.decide(db, person, row["id"], decision, "checked", registry=REGISTRY)


def state(books, document):
    with books[0]() as db:
        doc = db.execute("SELECT status,content_revision FROM documents WHERE id=%s", (document,)).fetchone()
        decisions = [r["decision"] for r in db.execute(
            "SELECT decision FROM review_decisions WHERE document_id=%s ORDER BY reviewed_at,id", (document,))]
        record = db.execute("SELECT id FROM standardised_records WHERE document_id=%s", (document,)).fetchone()
        journals = db.execute("""SELECT id,status,source_type FROM journal_headers WHERE tenant_id=%s
            AND (source_id=%s OR source_id IN (SELECT id FROM journal_headers WHERE source_id=%s))
            ORDER BY created_at""", (books[1], document, document)).fetchall()
    return {"status": doc["status"], "revision": doc["content_revision"], "decisions": decisions,
            "record": str(record["id"]) if record else None,
            "journals": [(j["source_type"], j["status"]) for j in journals]}


def journal_lines(books, journal_id):
    with books[0]() as db:
        return [{"accountId": str(r["account_id"]), "debit": str(r["debit"]), "credit": str(r["credit"])}
                for r in db.execute("""SELECT account_id,debit,credit FROM journal_lines WHERE journal_id=%s
                    ORDER BY line_number""", (journal_id,))]


def refused(code, call, *args, **kwargs):
    with pytest.raises(runner.RunnerRefusal) as caught:
        call(*args, **kwargs)
    assert caught.value.code == code, (caught.value.code, caught.value.message)
    return caught.value


# ------------------------------------------------------------------------------------------------ submit for review

def test_submit_runs_as_the_approving_accountant_with_the_access_check_and_is_undone_in_review(company):
    connect, _, users, _, request = company
    document, revision = bill(company)
    intake = agent(company, "intake")
    args = {"documentId": document, "expectedContentRevision": revision}
    before = state(company, document)

    # The colleague is neither the owner nor assigned: the inner function does not find the document for them.
    proposal = propose(company, intake, "document.submit_for_review", args)
    assert proposal["proposal"] is None and proposal["plan_hash"] is None
    failed = decide(company, users["colleague"], proposal)
    assert failed.status == "failed" and failed.error_code == "HTTP_404"
    assert state(company, document) == before

    # A local admin cannot decide a submission (the route is accountant-only).
    proposal = propose(company, intake, "document.submit_for_review", args)
    refused("AGENT_ACTION_ROLE", decide, company, users["admin"], proposal)

    outcome = decide(company, users["accountant"], proposal)
    assert outcome.status == "executed" and outcome.result["status"] == "IN_REVIEW"
    with connect() as db:
        submission = db.execute("SELECT submitted_by FROM review_submissions WHERE document_id=%s", (document,)).fetchone()
    assert str(submission["submitted_by"]) == str(users["accountant"]["id"])

    # Undo: a local admin returns it in review; the accountant can then fix and submit it again.
    with pytest.raises(HTTPException), connect() as db:
        actions.return_in_review(db, users["accountant"], document, revision)
    with connect() as db:
        assert actions.return_in_review(db, users["admin"], document, revision)["status"] == "EXCEPTION"
    assert state(company, document) == {"status": "exception", "revision": revision, "decisions": ["returned"],
                                        "record": None, "journals": []}
    ok(request("POST", f"/api/documents/{document}/review", "accountant",
               json={"decision": "submitted", "note": "again", "expectedContentRevision": revision}))


def test_an_agent_actor_sees_its_own_company_only(company):
    connect, _, users, _, _ = company
    document, revision = bill(company)
    args = actions.ReviewArgs(documentId=document, expectedContentRevision=revision)
    with connect() as db:
        foreign = agent_actor(db, users["outsider"]["tenant_id"], "intake")
        with pytest.raises(HTTPException) as missing:
            actions.run_submit(db, foreign, args)
    assert missing.value.status_code == 404
    with connect() as db:
        assert actions.run_submit(db, agent(company, "intake"), args)["status"] == "IN_REVIEW"
    with connect() as db:
        roles = {r["role"] for r in db.execute(
            "SELECT role FROM audit_logs WHERE resource=%s AND action='document.submitted'", (document,))}
    assert roles == {"agent"}


# ------------------------------------------------------------------------------------------------ approve under policy

def test_approve_under_policy_and_withdraw_the_approval_before_posting(company):
    connect, _, users, _, request = company
    document, revision = submitted(company)
    controls = agent(company, "controls")
    proposal = propose(company, controls, "document.approve_under_policy",
                       {"documentId": document, "expectedContentRevision": revision})
    refused("AGENT_ACTION_ROLE", decide, company, users["colleague"], proposal)
    outcome = decide(company, users["admin"], proposal)
    assert outcome.status == "executed" and outcome.result["status"] == "VALIDATED"
    assert state(company, document)["decisions"] == ["approved"]

    # Only a local admin withdraws an approval, with a reason.
    for person, reason in ((users["accountant"], "wrong"), (controls, "wrong"), (users["admin"], " ")):
        with pytest.raises(HTTPException), connect() as db:
            actions.undo_approval(db, person, document, reason)
    with connect() as db:
        actions.undo_approval(db, users["admin"], document, "Wrong supplier")
    after = state(company, document)
    assert after["status"] == "exception" and after["decisions"] == ["approved", "rejected"] and not after["record"]
    # It can no longer be saved to records, and a person can submit it again.
    assert request("POST", f"/api/records/from-document/{document}").status_code == 422
    ok(request("POST", f"/api/documents/{document}/review", "accountant",
               json={"decision": "submitted", "note": "again", "expectedContentRevision": revision}))
    with connect() as db:
        action = db.execute("SELECT role,details FROM audit_logs WHERE resource=%s AND action='document.approval_withdrawn'",
                            (document,)).fetchone()
    details = action["details"] if isinstance(action["details"], dict) else json.loads(action["details"])
    assert action["role"] == "local_admin" and "Wrong supplier" in details["note"]


def test_an_approval_cannot_be_withdrawn_once_saved_to_records(company):
    connect, _, users, _, request = company
    document, _ = approved(company)
    ok(request("POST", f"/api/records/from-document/{document}"), 201)
    with pytest.raises(HTTPException) as saved, connect() as db:
        actions.undo_approval(db, users["admin"], document, "Too late")
    assert saved.value.status_code == 409


def test_the_controls_agent_approves_only_what_a_reviewer_may(company):
    connect, _, _, _, _ = company
    document, revision = submitted(company)
    args = actions.ReviewArgs(documentId=document, expectedContentRevision=revision)
    stale = actions.ReviewArgs(documentId=document, expectedContentRevision=revision + 1)
    controls = agent(company, "controls")
    with connect() as db, pytest.raises(HTTPException) as changed:
        actions.run_approve(db, controls, stale)
    assert changed.value.status_code == 409 and state(company, document)["decisions"] == []
    with connect() as db:
        assert actions.run_approve(db, controls, args)["status"] == "VALIDATED"


# ------------------------------------------------------------------------------------------------ post a bill

def test_post_bill_shows_the_journal_writes_nothing_on_proposal_then_posts_and_is_reversed(company):
    connect, _, users, _, request = company
    document, _ = approved(company)
    before = state(company, document)
    bills = agent(company, "bills")
    proposal = propose(company, bills, "document.post_bill", {"documentId": document})
    assert state(company, document) == before  # the dry run left no record, decision or status change
    shown = proposal["proposal"]
    assert shown["journalDate"] == "2026-08-12"
    assert [(line["code"], line["debit"], line["credit"]) for line in shown["lines"]] == [
        ("5000", "100.00", "0.00"), ("2000", "0.00", "100.00")]

    outcome = decide(company, users["admin"], proposal)
    assert outcome.status == "executed"
    after = state(company, document)
    assert after["status"] == "completed" and after["record"] == outcome.result["recordId"]
    assert after["journals"] == [("document", "posted")]
    assert journal_lines(company, outcome.result["journalId"]) == [
        {"accountId": line["accountId"], "debit": line["debit"], "credit": line["credit"]} for line in shown["lines"]]
    # The posting preview of the new record shows the same journal and hash.
    preview = ok(request("GET", f"/api/erp/scanned/{after['record']}/post-preview"))
    assert preview["alreadyPosted"] and preview["planHash"] == proposal["plan_hash"]

    # Undo: a local admin reverses the journal.
    with pytest.raises(HTTPException), connect() as db:
        actions.reverse_posting(db, users["accountant"], outcome.result["journalId"], "Duplicate")
    with connect() as db:
        reversal = actions.reverse_posting(db, users["admin"], outcome.result["journalId"], "Duplicate")
    assert journal_lines(company, reversal) == [
        {"accountId": line["accountId"], "debit": line["credit"], "credit": line["debit"]} for line in shown["lines"]]
    assert state(company, document)["journals"] == [("document", "reversed"), ("reversal", "posted")]


def test_post_bill_refuses_a_changed_journal_and_what_is_not_a_supplier_bill(company):
    connect, tenant, users, _, _ = company
    document, _ = approved(company)
    bills = agent(company, "bills")
    proposal = propose(company, bills, "document.post_bill", {"documentId": document})
    with connect() as db:  # someone changes the company's expense account after the proposal was shown
        other = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,'5100','Utilities','expense') RETURNING id""", (tenant,)).fetchone()["id"]
        db.execute("INSERT INTO erp_posting_accounts(tenant_id,purpose,account_id) VALUES (%s,'expense',%s)",
                   (tenant, other))
    refused("AGENT_ACTION_PLAN_CHANGED", decide, company, users["admin"], proposal)
    after = state(company, document)
    assert after["status"] == "validated" and not after["record"] and not after["journals"]

    receipt, _ = approved(company, n=2)
    with connect() as db:  # an approved document that is not a supplier bill: the action's own kind check refuses it
        db.execute("UPDATE documents SET kind='receipt' WHERE id=%s", (receipt,))
    assert refused("DOCUMENT_ACTION_REFUSED", propose, company, bills, "document.post_bill",
                   {"documentId": receipt}).status == 422
    not_approved, _ = submitted(company, n=3)
    assert refused("DOCUMENT_ACTION_REFUSED", propose, company, bills, "document.post_bill",
                   {"documentId": not_approved}).status == 409
    with connect() as db:
        foreign = agent_actor(db, users["outsider"]["tenant_id"], "bills")
    assert refused("DOCUMENT_ACTION_REFUSED", propose, company, foreign, "document.post_bill",
                   {"documentId": document}).status == 404


# ------------------------------------------------------------------------------------------------ approve and post

def test_approve_and_post_is_never_an_agent_and_only_a_local_admin(company):
    connect, _, users, _, _ = company
    document, revision = submitted(company)
    args = {"documentId": document, "expectedContentRevision": revision}
    for key in ("controls", "intake"):
        refused("AGENT_ACTION_NEVER_AN_AGENT", propose, company, agent(company, key), "document.approve_and_post", args)
    parsed = actions.ApproveAndPostArgs(**args)
    with connect() as db:
        for key in ("controls", "bills", "intake"):
            refused("AGENT_ACTION_NEVER_AN_AGENT", actions.run_approve_and_post, db, agent(company, key), parsed)
        refused("AGENT_ACTION_ROLE", actions.run_approve_and_post, db, users["colleague"], parsed)
    # The Bills agent may ask for it (AG-28), at tier 3; it cannot approve it or run it itself.
    asked = propose(company, agent(company, "bills"), "document.approve_and_post", args)
    assert asked["tier"] == "tier3"
    refused("AGENT_ACTION_DECIDER", decide, company, agent(company, "bills"), asked)
    with connect() as db:
        refused("AGENT_ACTION_NO_POLICY", runner.execute_as_agent, db, agent(company, "bills"), asked["id"],
                registry=REGISTRY)
    # An accountant may propose it; only a local admin who did not propose it approves it.
    proposal = propose(company, users["accountant"], "document.approve_and_post", args)
    refused("AGENT_ACTION_ROLE", decide, company, users["colleague"], proposal)
    assert state(company, document)["status"] == "in_review"


def test_approve_and_post_approves_saves_and_posts_in_one_step_and_is_reversed(company):
    connect, _, users, _, _ = company
    document, revision = submitted(company)
    proposal = propose(company, users["accountant"], "document.approve_and_post",
                       {"documentId": document, "expectedContentRevision": revision})
    assert state(company, document) == {"status": "in_review", "revision": revision, "decisions": [], "record": None,
                                        "journals": []}
    assert [(line["code"], line["debit"], line["credit"]) for line in proposal["proposal"]["lines"]] == [
        ("5000", "100.00", "0.00"), ("2000", "0.00", "100.00")]
    outcome = decide(company, users["admin"], proposal)
    assert outcome.status == "executed"
    after = state(company, document)
    assert after | {"record": None} == {"status": "completed", "revision": revision, "decisions": ["approved"],
                                        "record": None, "journals": [("document", "posted")]}
    with connect() as db:
        reviewer = db.execute("SELECT reviewed_by FROM review_decisions WHERE document_id=%s", (document,)).fetchone()
    assert str(reviewer["reviewed_by"]) == str(users["admin"]["id"])  # as the local admin who approved
    with connect() as db:
        actions.reverse_posting(db, users["admin"], outcome.result["journalId"], "Entered twice")
    assert state(company, document)["journals"] == [("document", "reversed"), ("reversal", "posted")]


def test_approve_and_post_refuses_a_changed_journal(company):
    connect, tenant, users, _, _ = company
    document, revision = submitted(company)
    proposal = propose(company, users["accountant"], "document.approve_and_post",
                       {"documentId": document, "expectedContentRevision": revision})
    with connect() as db:
        other = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,'2010','Trade payables','liability') RETURNING id""", (tenant,)).fetchone()["id"]
        db.execute("INSERT INTO erp_posting_accounts(tenant_id,purpose,account_id) VALUES (%s,'payable',%s)",
                   (tenant, other))
    refused("AGENT_ACTION_PLAN_CHANGED", decide, company, users["admin"], proposal)
    assert state(company, document) == {"status": "in_review", "revision": revision, "decisions": [], "record": None,
                                        "journals": []}


@pytest.mark.parametrize("name", ["document.post_bill", "document.approve_and_post"])
def test_an_account_changed_between_the_check_and_the_posting_is_refused(company, monkeypatch, name):
    """AG-38, finding 4: the runner has compared the plan, and the payable account changes before the journal is
    written. The posting compares the stored hash again, so the journal nobody saw is not posted."""
    connect, tenant, users, _, _ = company
    if name == "document.post_bill":
        document, revision = approved(company)
        proposal = propose(company, agent(company, "bills"), name, {"documentId": document})
    else:
        document, revision = submitted(company)
        proposal = propose(company, users["accountant"], name,
                           {"documentId": document, "expectedContentRevision": revision})
    before, check = state(company, document), runner.check_plan

    def check_then_change(*args):
        check(*args)
        with connect() as db:
            other = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
                VALUES (%s,'2010','Trade payables','liability') RETURNING id""", (tenant,)).fetchone()["id"]
            db.execute("INSERT INTO erp_posting_accounts(tenant_id,purpose,account_id) VALUES (%s,'payable',%s)",
                       (tenant, other))
    monkeypatch.setattr(runner, "check_plan", check_then_change)
    outcome = decide(company, users["admin"], proposal)
    assert (outcome.status, outcome.error_code) == ("failed", "HTTP_409")
    assert "journal changed" in outcome.event["detail"]["message"]
    assert state(company, document) == before  # not approved, not saved to records, not posted


def test_approve_and_post_is_one_transaction(company, monkeypatch):
    connect, _, users, _, _ = company
    document, revision = submitted(company)
    proposal = propose(company, users["accountant"], "document.approve_and_post",
                       {"documentId": document, "expectedContentRevision": revision})

    def failing_post(*args, **kwargs):
        raise HTTPException(409, "Synthetic posting failure after the approval and the record")
    monkeypatch.setattr(erp, "_post_scanned_record", failing_post)
    outcome = decide(company, users["admin"], proposal)
    assert outcome.status == "failed" and outcome.error_code == "HTTP_409"
    # Neither the approval nor the record was kept.
    assert state(company, document) == {"status": "in_review", "revision": revision, "decisions": [], "record": None,
                                        "journals": []}
    with connect() as db:
        assert not db.execute("""SELECT 1 FROM audit_logs WHERE resource=%s
            AND action IN ('document.approved','document.standardised')""", (document,)).fetchone()


def test_the_standardise_route_is_unchanged(company):
    _, tenant, _, _, request = company
    document, _ = approved(company)
    assert request("POST", f"/api/records/from-document/{document}", "outsider").status_code == 422
    saved = ok(request("POST", f"/api/records/from-document/{document}", "accountant"), 201)
    assert set(saved) == {"id", "documentId", "tenantId", "category", "validation", "status", "createdAt"}
    assert saved["documentId"] == document and saved["tenantId"] == str(tenant) and saved["status"] == "COMPLETED"
    assert request("POST", f"/api/records/from-document/{document}").status_code == 422  # no longer validated
    assert callable(document_routes._standardise_document)  # the inner function the actions call
