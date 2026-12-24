"""AG-28: clean bills prepared for one approver (docs/specs/AG-28.md).

Uses the D5-D7 fixtures (TEST_DATABASE_URL): one company per test. Each test inserts a synthetic supplier bill as the
reader leaves it, with every field printed on page 1. The ``bill.prepare`` lane is live only inside these tests,
switched on by the company's local admin at the current figures.
"""
from __future__ import annotations

from itertools import count
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

import main  # noqa: F401  (loads the app before its route modules: they import from main)
from services.agents import policy, policy_store, runner
from services.agents.lanes import Lane, LaneError, bill_prepare, build
from services.agents.lanes import registry as lanes
from services.agents.playbooks import bills
from services.agents.principals import agent_actor, ensure_agent_users
from services.agents.registry import default_registry
from services.review.risk import spot_check
from services.routes.agents import actions as actions_route
from services.routes.reporting.workload import REVIEW_SESSION
from tests.extraction.test_multidocument import contract, source
from tests.integration import test_uat_d5_d7_postgres as d5_d7
from tests.integration.lane_evidence import proven
from tests.integration.test_bills_shadow_postgres import _fingerprint
from validation.documents.document_validation import validate_document

pytestmark = pytest.mark.runtime_defaults
database, company = d5_d7.database, d5_d7.company  # the D5-D7 fixtures, used by name

SUPPLIER = "Synthetic Utility Sdn Bhd"
BILL = ("Utility Bill", "Issuer: {supplier}", "Bill reference: SYN-Q-{n}", "Date: 2026-08-{day:02d}",
        "Currency: MYR", "Total: {total}", "Amount due: {total}", "Due date: 2026-08-31")
READER = "ag28-reader/1"
ACCOUNT = "5140 9900 2093"  # the supplier's bank account, as each bill prints it
NUMBERS = count(7001)


@pytest.fixture
def books(company, monkeypatch):
    connect, tenant, users, _accounts, request = company
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(actions_route, "connect", connect)
    with connect() as db:
        ensure_agent_users(db, tenant)
        db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,%s)", (tenant, SUPPLIER))
    return {"connect": connect, "tenant": tenant, "admin_user": users["admin"], "accountant": users["accountant"],
            "request": request}


def _bill(books, *, picked=False, supplier=SUPPLIER, evidence=True, account=ACCOUNT):
    """A supplier bill as the reader leaves it, unedited. Returns (document id, revision)."""
    n, owner = next(NUMBERS), books["accountant"]
    total = f"{n % 89 + 40}.{n % 90 + 10}"
    raw, mapped = contract(source(*(line.format(n=n, supplier=supplier, day=1 + n % 27, total=total)
                                    for line in BILL)))
    # A document id the 1-in-20 spot check picks, or does not pick, at revision 1.
    document = next(found for found in iter(uuid4, None) if spot_check(found, 1) is picked)
    with books["connect"]() as db:
        db.execute("""INSERT INTO documents(id,tenant_id,owner_id,original_filename,kind,category,storage_path,
                mime_type,file_size_bytes,file_hash_sha256,status,page_count)
            VALUES (%s,%s,%s,%s,'bill','accounts_payable','synthetic/ag28.pdf','application/pdf',100,%s,'extracted',1)""",
                   (document, books["tenant"], owner["id"], f"bill-{n}.pdf", uuid4().hex * 2))
        extraction = db.execute("""INSERT INTO raw_extractions(document_id,run_number,is_current,routing_decision,
            raw_json) VALUES (%s,1,true,'parser_only',%s) RETURNING id""", (document, Jsonb(raw))).fetchone()["id"]
        for row in mapped["fields"]:
            proof = [{**item, "page": 1, "from_ocr": False} for item in row["evidence"]] if evidence else []
            db.execute("""INSERT INTO field_predictions(document_id,extraction_id,field_key,field_label,current_value,
                    normalized_value,raw_value,extraction_state,resolution,evidence,candidates,model_version)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                       (document, extraction, row["field_key"], row["field_label"],
                        row["current_value"] or row["normalized_value"], row["normalized_value"], row["raw_value"],
                        row["extraction_state"], row["resolution"], Jsonb(proof), Jsonb(row["candidates"]), READER))
        if account:
            db.execute("""INSERT INTO field_predictions(document_id,extraction_id,field_key,field_label,current_value,
                    normalized_value,raw_value,extraction_state,resolution,evidence,candidates,model_version)
                VALUES (%s,%s,'payment_account_number','Payment account',%s,%s,%s,'resolved','parser_preserved',%s,%s,%s)""",
                       (document, extraction, account, account, account, Jsonb([]), Jsonb([]), READER))
        db.execute("""INSERT INTO line_items(extraction_id,document_id,line_number,description,quantity,unit_price,amount)
            VALUES (%s,%s,1,'Electricity July 2026',1,%s,%s)""", (extraction, document, total, total))
        validate_document(db, str(document), owner)
        row = db.execute("SELECT status,content_revision FROM documents WHERE id=%s", (document,)).fetchone()
        assert row["content_revision"] == 1
    return str(document), 1


def _switch_on(books, **settings):
    """The lane live, confirmed by the local admin with this test's reader in use."""
    _bill(books)
    with books["connect"]() as db, proven():
        if settings:
            policy_store.save_settings(db, books["admin_user"], books["tenant"], settings, note="test")
        settings = policy_store.snapshot(db, books["tenant"])["settings"]
        policy_store.set_lane(db, books["admin_user"], books["tenant"], bill_prepare.NAME, "live",
                              confirm=policy.lane_figures(lanes()[bill_prepare.NAME], settings))
    return books


@pytest.fixture
def live(books):
    return _switch_on(books)


def _propose(books, document, revision):
    with books["connect"]() as db, db.transaction():
        return bills.propose(db, books["tenant"], document, revision)


def _rows(books, document):
    with books["connect"]() as db:
        rows = db.execute("SELECT * FROM agent_actions WHERE tenant_id=%s AND subject_id=%s ORDER BY seq",
                          (books["tenant"], document)).fetchall()
        return {row["action"]: dict(row) for row in rows}


def _one(books, statement, *params):
    with books["connect"]() as db:
        return db.execute(statement, params).fetchone()


def _status(books, document):
    return _one(books, "SELECT status FROM documents WHERE id=%s", document)["status"]


def _call(books, method, path, **kwargs):
    return books["request"](method, path, "admin", **kwargs)


def _not_prepared(books, document, before="extracted"):
    """Nothing live was stored and the document still waits for an accountant."""
    found = _rows(books, document)
    assert set(found) <= {bills.ACTION}
    assert _status(books, document) == before
    assert _one(books, "SELECT count(*) AS n FROM review_submissions WHERE document_id=%s", document)["n"] == 0
    return found.get(bills.ACTION)


# ------------------------------------------------------------------------------------------------ the queue

def test_a_clean_bill_is_submitted_and_waits_in_the_local_admins_queue(live):
    document, revision = _bill(live)
    done = _propose(live, document, revision)
    rows = _rows(live, document)
    assert done.get("submitted") is True, rows[bills.ACTION]["proposal"]["steps"][0]
    assert _status(live, document) == "in_review"

    submit, ask, shadow = rows[bill_prepare.ACTION], rows[bill_prepare.APPROVAL], rows[bills.ACTION]
    assert (submit["mode"], submit["tier"], submit["lane"]) == ("live", "tier1", bill_prepare.NAME)
    assert submit["policy_version"] is not None
    assert (ask["mode"], ask["tier"], shadow["mode"]) == ("live", "tier3", "shadow")  # the bill stays at tier 3
    assert shadow["evidence"]["acted"] == {"submitActionId": str(submit["id"]), "approvalActionId": str(ask["id"])}

    listed = _call(live, "GET", "/api/agents/actions", params={"status": "pending", "limit": 100})
    assert listed.status_code == 200, listed.text[:300]
    assert str(ask["id"]) in listed.text
    detail = _call(live, "GET", f"/api/agents/actions/{ask['id']}").json()
    evidence = detail["evidence"]
    assert detail["canDecide"] is True
    assert evidence["document"] == {"id": document, "contentRevision": revision, "pageCount": 1,
                                    "file": f"/api/documents/{document}/file"}
    fields = {item["key"]: item for item in evidence["fields"]}
    assert set(fields) == {"reference", "supplier", "date", "currency", "total"}
    assert all(item["pages"] == [1] and item["fieldId"] for item in fields.values())
    assert fields["total"]["value"] and fields["supplier"]["value"] is None  # no document text in the agent log
    assert detail["proposal"]["lines"] and detail["reasons"]
    assert {f"passed:{name}" for name in bill_prepare.FACTS} <= set(evidence["submittedBecause"])
    assert all(evidence["facts"][name]["passed"] for name in bill_prepare.FACTS)
    assert ask["plan_hash"] == shadow["plan_hash"]


def test_one_action_approves_and_posts_as_that_admin(live):
    document, revision = _bill(live)
    approval = _propose(live, document, revision)["approvalActionId"]
    admin = live["admin_user"]["id"]
    with live["connect"]() as db:
        before = bill_prepare.approval_figures(db, live["tenant"])
        db.execute("""INSERT INTO audit_logs(tenant_id,user_id,user_name,role,action,resource,details)
            VALUES (%s,NULL,'Reviewer','local_admin',%s,%s,'{"activeSeconds": 12.5}')""",
                   (live["tenant"], REVIEW_SESSION, document))
    response = _call(live, "POST", f"/api/agents/actions/{approval}/approve", json={})
    assert response.status_code == 200, response.text[:400]

    decision = _one(live, "SELECT reviewed_by,decision FROM review_decisions WHERE document_id=%s", document)
    assert (decision["reviewed_by"], decision["decision"]) == (admin, "approved")
    journal = _one(live, """SELECT status,posted_by FROM journal_headers WHERE tenant_id=%s AND source_type='document'
        AND source_id=%s""", live["tenant"], document)
    assert (journal["status"], journal["posted_by"]) == ("posted", admin)

    # Human steps per clean bill: the submission is the agent's, and the one approval is the only act of a person.
    people = _one(live, """SELECT
        (SELECT count(*) FROM review_submissions s JOIN users u ON u.id=s.submitted_by
            WHERE s.document_id=%s AND u.role<>'agent')
        + (SELECT count(*) FROM agent_action_events e JOIN agent_actions a ON a.id=e.action_id
            JOIN users u ON u.id=e.actor_id
            WHERE a.subject_id=%s AND e.event_type='approved' AND u.role<>'agent') AS steps""", document, document)
    assert people["steps"] == 1
    with live["connect"]() as db:
        figures = bill_prepare.approval_figures(db, live["tenant"])
    assert figures["approvals"] == before["approvals"] + 1
    assert figures["withoutOpening"] == before["withoutOpening"]
    assert figures["medianSeconds"] == 12.5

    # An approval with no review session counts as not opened.
    other, other_revision = _bill(live)
    ask = _propose(live, other, other_revision)["approvalActionId"]
    assert _call(live, "POST", f"/api/agents/actions/{ask}/approve", json={}).status_code == 200
    with live["connect"]() as db:
        assert bill_prepare.approval_figures(db, live["tenant"])["withoutOpening"] == figures["withoutOpening"] + 1


def test_the_agent_cannot_approve_or_run_its_own_request(live):
    document, revision = _bill(live)
    approval = _propose(live, document, revision)["approvalActionId"]
    with live["connect"]() as db:
        agent = agent_actor(db, live["tenant"], "bills")
        with pytest.raises(runner.RunnerRefusal) as refused:
            runner.decide(db, agent, approval, "approved")
        assert refused.value.code == "AGENT_ACTION_DECIDER"
    with live["connect"]() as db, pytest.raises(runner.RunnerRefusal):
        runner.execute_as_agent(db, agent, approval)
    assert _status(live, document) == "in_review"


def test_only_a_local_admin_approves_and_it_is_never_decided_below_tier_3(live):
    document, revision = _bill(live)
    done = _propose(live, document, revision)
    refused = live["request"]("POST", f"/api/agents/actions/{done['approvalActionId']}/approve", "accountant", json={})
    assert refused.status_code == 403, refused.text[:300]
    assert _status(live, document) == "in_review"

    # An agent that calls the function directly is refused, whatever the runner would have said.
    action = default_registry().action(bill_prepare.APPROVAL)
    args = action.args(documentId=document, expectedContentRevision=revision)
    with live["connect"]() as db:
        agent = agent_actor(db, live["tenant"], "bills")
        with pytest.raises(runner.RunnerRefusal) as direct:
            action.run(db, agent, args)
        assert direct.value.code == "AGENT_ACTION_NEVER_AN_AGENT"

    # Never tier 1 or 2: it is on the never-list, and no lane can be made for it.
    assert bill_prepare.APPROVAL in policy.NEVER_LIST_ACTIONS
    for tier in ("tier1", "tier2"):
        with pytest.raises(LaneError):
            build([Lane("bill.test", bill_prepare.APPROVAL, tier)], {bill_prepare.APPROVAL: "ledger"})


def test_a_proposer_cannot_approve_their_own_request(live):
    document, revision = _bill(live)
    _propose(live, document, revision)
    with live["connect"]() as db:
        own = runner.propose(db, live["admin_user"], bill_prepare.APPROVAL,
                             {"documentId": document, "expectedContentRevision": revision})
        with pytest.raises(runner.RunnerRefusal):
            runner.decide(db, live["admin_user"], own["id"], "approved")
    assert _status(live, document) == "in_review"


# ------------------------------------------------------------------------------------------------ to an accountant

@pytest.mark.parametrize("settings, why", [({"dailyCapItems": 1}, "daily_items"),
                                           ({"dailyCapValue": "150.00"}, "daily_value")])
def test_a_bill_over_a_daily_cap_goes_to_an_accountant(books, settings, why):
    _switch_on(books, **settings)
    sent = []
    for _ in range(4):  # each bill is RM 40 to RM 129
        document, revision = _bill(books)
        if "submitted" not in _propose(books, document, revision):
            break
        sent.append(document)
    else:
        pytest.fail("the daily cap never stopped a bill")
    assert sent, "the first bill is under the cap"
    submit = _not_prepared(books, document)["proposal"]["steps"][0]
    assert submit["tier"] == "tier3" and f"failed:under_limit:{why}" in submit["reasons"], submit["reasons"]
    total = _one(books, """SELECT sum((evidence->>'amount')::numeric) AS value, count(*) AS n FROM agent_actions
        WHERE tenant_id=%s AND lane=%s AND mode='live'""", books["tenant"], bill_prepare.NAME)
    assert total["n"] == len(sent)
    assert why == "daily_items" or total["value"] <= 150


def test_a_bill_the_one_in_twenty_check_picks_goes_to_an_accountant_first(live):
    document, revision = _bill(live, picked=True)
    assert "submitted" not in _propose(live, document, revision)
    shadow = _not_prepared(live, document)
    submit = shadow["proposal"]["steps"][0]
    assert submit["tier"] == "tier3"
    failed = [reason for reason in submit["reasons"] if reason.startswith("failed:")]
    assert len(failed) == 1 and failed[0].startswith("failed:not_sampled"), submit["reasons"]
    sent = live["request"]("POST", f"/api/documents/{document}/review", "accountant",
                           json={"decision": "submitted", "note": "checked", "expectedContentRevision": revision})
    assert sent.status_code == 200, sent.text[:300]
    assert _status(live, document) == "in_review"


@pytest.mark.parametrize("case", ["unverified", "unknown_supplier", "person_flagged", "above_two_people"])
def test_an_unclean_bill_is_never_submitted(live, case):
    options = {"unverified": {"evidence": False}, "unknown_supplier": {"supplier": "Nobody Listed Trading"}}
    document, revision = _bill(live, **options.get(case, {}))
    if case == "person_flagged":  # an open validation exception
        with live["connect"]() as db:
            db.execute("UPDATE documents SET status='exception' WHERE id=%s", (document,))
    before = _status(live, document)
    if case == "above_two_people":
        with live["connect"]() as db:
            policy_store.set_two_people(db, live["admin_user"], live["tenant"], "10.00")
    try:
        assert "submitted" not in _propose(live, document, revision)
    finally:
        if case == "above_two_people":
            with live["connect"]() as db:
                policy_store.set_two_people(db, live["admin_user"], live["tenant"], None, note="test")
    assert _not_prepared(live, document, before)["proposal"]["steps"][0]["tier"] == "tier3"


def test_an_edited_bill_is_never_submitted(live):
    document, revision = _bill(live)
    with live["connect"]() as db:
        db.execute("""UPDATE field_predictions SET corrected_at=now(),corrected_by=%s
            WHERE document_id=%s AND field_key='total'""", (live["accountant"]["id"], document))
    assert _propose(live, document, revision) == {"status": bills.NOT_READY}
    assert _not_prepared(live, document) is None


def test_a_bill_a_person_sent_back_is_left_to_people(live):
    document, revision = _bill(live)
    admin = live["admin_user"]["id"]
    with live["connect"]() as db:
        submission = db.execute("""INSERT INTO review_submissions(document_id,tenant_id,submitted_by,decision,
            content_revision) VALUES (%s,%s,%s,'submitted',%s) RETURNING id""",
                                (document, live["tenant"], admin, revision)).fetchone()["id"]
        db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision)
            VALUES (%s,%s,%s,%s,'returned')""", (submission, document, live["tenant"], admin))
        status = db.execute("SELECT status FROM documents WHERE id=%s", (document,)).fetchone()["status"]
    assert "submitted" not in _propose(live, document, revision)
    rows = _rows(live, document)
    assert set(rows) == {bills.ACTION}
    assert rows[bills.ACTION]["evidence"]["notActed"] == bills.SENT_BACK_BEFORE
    assert _status(live, document) == status


def test_when_the_approval_cannot_be_asked_for_the_submission_is_undone(live, monkeypatch):
    document, revision = _bill(live)

    def refuse(*_args, **_kwargs):
        raise runner.RunnerRefusal(409, "AGENT_ACTION_TEST", "No.", why="test")
    with monkeypatch.context() as patch:
        patch.setattr(runner, "propose", refuse)
        assert "submitted" not in _propose(live, document, revision)
    shadow = _not_prepared(live, document)
    assert shadow["evidence"]["notActed"] == "refused:AGENT_ACTION_TEST"


# ------------------------------------------------------------------------------------------------ off

def test_with_the_lane_off_everything_is_as_today(books):
    document, revision = _bill(books)
    with books["connect"]() as db:
        assert (policy_store.snapshot(db, books["tenant"])["lanes"].get(bill_prepare.NAME) or {}).get("mode") != "live"
        before = _fingerprint(db)
    assert "submitted" not in _propose(books, document, revision)
    shadow = _not_prepared(books, document)
    assert (shadow["mode"], shadow["proposal"]["steps"][0]["tier"]) == ("shadow", "tier3")
    assert "acted" not in shadow["evidence"] and "notActed" not in shadow["evidence"]
    with books["connect"]() as db:
        assert _fingerprint(db) == before  # no table but the agent tables changed
