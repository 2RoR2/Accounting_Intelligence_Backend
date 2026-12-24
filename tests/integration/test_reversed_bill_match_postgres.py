"""FIXES-17A1 item 2: a bill whose journal was reversed is not offered as a match, and no lane confirms one, until the
bill is posted again. One rule (``services/bank/payable.py``) for people's screens and for the lanes' facts. A sales
invoice and the money that comes in for it follow the same rule, so every test runs in both directions.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import threading
import time
from types import SimpleNamespace

import pytest

from services.agents.playbooks import bank as playbook
from services.agents.principals import ensure_agent_users
from services.insights import inbox
from tests.integration.test_agent_bank_match_postgres import (  # noqa: F401  (agents_on is a pytest fixture)
    _import,
    _rows,
    _switch_on,
    agents_on,
)
from tests.integration.test_agent_bank_match_unique_postgres import journal, reverse
from tests.integration.test_bank_shadow_postgres import _line
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    BANK,
    company,
    database,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
NUMBER = "INV-7001"


@pytest.fixture(params=["accounts_payable", "accounts_receivable"], ids=["bill", "sales invoice"])
def world(company, request):
    """One line that prints the number of the one bill (or sales invoice) of its amount: an exact match."""
    category, direction = request.param, "money_out" if request.param == "accounts_payable" else "money_in"
    connect, tenant, users, accounts, call = company
    with connect() as db:
        ensure_agent_users(db, tenant)
        record = insert_record(db, users, total="500.00", reference=NUMBER, supplier_name="Alpha Timber",
                               category=category)
        batch = _import(db, tenant, users["admin"])
        line = _line(db, tenant, batch, 1, "500.00", "IBG PAYMENT ALPHA TIMBER", reference=NUMBER,
                     direction=direction)
    return SimpleNamespace(connect=connect, tenant=tenant, users=users, accounts=accounts, request=call, category=category,
                           record=record, line=line, company=company)


def offered(world) -> dict[str, bool]:
    """Whether each place a person picks a match from offers the bill."""
    own = str(world.record)
    line = ok(world.request("GET", f"{BANK}/{world.line}"))
    suggestions = ok(world.request("GET", "/api/bank/reconciliation/suggestions"))["suggestions"]
    search = ok(world.request("GET", f"{BANK}/{world.line}/match-search", params={"q": NUMBER}))
    with world.connect() as db:
        items = inbox.bank_items(db, world.users["accountant"])
        document = str(db.execute("SELECT document_id FROM standardised_records WHERE id=%s",
                                  (own,)).fetchone()["document_id"])
    return {"line": own in [item["recordId"] for item in line["candidates"]],
            "suggestions": own in [item["recordId"] for item in suggestions],
            "search": own in [item["recordId"] for item in search],
            "inbox": any(document in str(item) for item in items)}


NOWHERE = dict.fromkeys(("line", "suggestions", "search", "inbox"), False)
EVERYWHERE = dict.fromkeys(NOWHERE, True)


@pytest.mark.parametrize("stored", [True, False], ids=["candidate stored before", "no candidate yet"])
def test_a_reversed_bill_is_offered_only_when_it_is_posted_again(world, stored):
    posted = journal(world, world.record)
    if stored:
        assert offered(world) == EVERYWHERE
    reverse(world, posted)
    assert offered(world) == NOWHERE
    journal(world, world.record)
    assert offered(world) == EVERYWHERE


def test_a_record_approved_but_never_posted_is_offered(world):
    assert offered(world) == EVERYWHERE


def test_the_reference_lane_does_not_confirm_a_reversed_bill(world, agents_on):
    posted = journal(world, world.record)
    ok(world.request("GET", f"{BANK}/{world.line}"))  # the rules' candidate is stored while the bill stands
    reverse(world, posted)
    _switch_on(world.company)
    assert playbook.process(world.tenant, connect=world.connect)["confirmed"] == 0
    proposal, = _rows(world.connect, world.tenant, "shadow")
    assert proposal["proposal"]["match"] is None


def test_the_reference_lane_confirms_a_bill_posted_again(world, agents_on):
    reverse(world, journal(world, world.record))
    journal(world, world.record)
    ok(world.request("GET", f"{BANK}/{world.line}"))
    _switch_on(world.company)
    assert playbook.process(world.tenant, connect=world.connect)["confirmed"] == 1


def test_a_reversed_bill_of_the_same_amount_still_stops_the_lane(world, agents_on):
    """Not a match, but still a second explanation of the payment: a person decides."""
    with world.connect() as db:
        other = insert_record(db, world.users, total="500.00", reference="ZZ-1", supplier_name="Beta",
                              category=world.category)
    reverse(world, journal(world, other))
    ok(world.request("GET", f"{BANK}/{world.line}"))
    _switch_on(world.company)
    assert playbook.process(world.tenant, connect=world.connect)["confirmed"] == 0
    proposal, = _rows(world.connect, world.tenant, "shadow")
    assert proposal["proposal"]["match"]["recordId"] == world.record


# ------------------------------------------------------------------------------------------------ a page left open
# (FIXES-17A2: the bill is reversed after the page was opened, and the person then matches it from that page.)

REVERSED = "was reversed"


def candidate(world) -> str:
    ok(world.request("GET", f"{BANK}/{world.line}"))  # opening the line stores the candidate
    with world.connect() as db:
        return str(db.execute("SELECT id FROM reconciliation_candidates WHERE record_id=%s", (world.record,)).fetchone()["id"])


def decide(world, chosen, decision, **more):
    reason = None if decision == "confirmed" else "SAMPLE"
    with world.connect() as db:
        revision = db.execute("SELECT revision_number AS n FROM standardised_records WHERE id=%s",
                              (world.record,)).fetchone()["n"]
    return world.request("POST", f"/api/bank/reconciliation/candidates/{chosen}/decision",
                         json={"candidateId": chosen, "expectedRevision": revision, "decision": decision,
                               "reason": reason, **more})


def match_many(world):
    return world.request("POST", f"{BANK}/{world.line}/match-many", json={
        "expectedAllocated": "0.00", "allocations": [{"recordId": str(world.record), "amount": "500.00"}]})


def is_refused(world, answer):
    assert answer.status_code == 409 and REVERSED in answer.text, answer.text
    with world.connect() as db:
        assert db.execute("SELECT count(*) AS n FROM settlement_allocations WHERE record_id=%s",
                          (world.record,)).fetchone()["n"] == 0


@pytest.mark.parametrize("post", [False, True], ids=["match", "match and post"])
def test_a_candidate_stored_before_the_reversal_is_not_confirmed(world, post):
    posted, chosen = journal(world, world.record), candidate(world)
    reverse(world, posted)
    is_refused(world, decide(world, chosen, "confirmed", postPayment=post))
    journal(world, world.record)
    ok(decide(world, chosen, "confirmed"), 201)


def test_such_a_candidate_can_still_be_rejected(world):
    posted, chosen = journal(world, world.record), candidate(world)
    reverse(world, posted)
    ok(decide(world, chosen, "rejected"), 201)


def test_a_match_confirmed_before_the_reversal_can_be_retried_and_undone(world):
    posted, chosen = journal(world, world.record), candidate(world)
    ok(decide(world, chosen, "confirmed"), 201)
    before = decide(world, chosen, "confirmed")  # what a retry answers while the bill stands
    reverse(world, posted)
    after = decide(world, chosen, "confirmed")
    assert (after.status_code, REVERSED in after.text) == (before.status_code, False)
    ok(decide(world, chosen, "reversed"), 201)


def test_match_many_does_not_allocate_to_a_reversed_bill(world):
    posted = journal(world, world.record)
    reverse(world, posted)
    is_refused(world, match_many(world))
    journal(world, world.record)
    ok(match_many(world), 201)


def test_an_allocation_made_by_hand_is_refused_too(world):
    posted = journal(world, world.record)
    with world.connect() as db:
        settlement = db.execute("""INSERT INTO settlements(tenant_id,settlement_ref,settlement_date,direction,amount,currency,
                source_type,source_id,created_by)
            SELECT tenant_id,'BANK-'||id,posted_date,direction,abs(signed_amount_decimal),currency,'bank_import',id,%s
            FROM bank_transactions WHERE id=%s RETURNING id""", (world.users["admin"]["id"], world.line)).fetchone()["id"]

    def allocate():
        return world.request("POST", "/api/ledger/allocations", json={
            "settlementId": str(settlement), "recordId": str(world.record), "amount": "500.00"})
    reverse(world, posted)
    is_refused(world, allocate())
    journal(world, world.record)
    ok(allocate(), 201)


@pytest.mark.parametrize("way", ["candidate", "match-many"])
def test_a_reversal_about_to_commit_is_waited_for(world, way):
    posted, chosen = journal(world, world.record), candidate(world)
    answers = []
    match = {"candidate": lambda: decide(world, chosen, "confirmed"), "match-many": lambda: match_many(world)}[way]
    with world.connect() as reversing:
        reversing.execute("""INSERT INTO journal_headers(tenant_id,period_id,idempotency_key,source_type,source_id,
                journal_date,description,posted_by,status,posted_at,reversed_journal_id)
            SELECT tenant_id,period_id,'reversal:'||id,'reversal',id,journal_date,'SAMPLE',posted_by,'posted',now(),id
            FROM journal_headers WHERE id=%s""", (posted,))
        reversing.execute("""INSERT INTO journal_lines(tenant_id,journal_id,line_number,account_id,description,debit,credit)
            SELECT l.tenant_id,new.id,l.line_number,l.account_id,'SAMPLE',l.credit,l.debit FROM journal_lines l
            JOIN journal_headers new ON new.reversed_journal_id=l.journal_id WHERE l.journal_id=%s""", (posted,))
        reversing.execute("UPDATE journal_headers SET status='reversed' WHERE id=%s", (posted,))
        person = threading.Thread(target=lambda: answers.append(match()))
        person.start()
        time.sleep(1.5)
        assert answers == []
        reversing.commit()
        person.join(20)
    is_refused(world, answers[0])
