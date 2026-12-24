"""AG-42: an agent posts only inside a live tier 2 lane, against PostgreSQL (docs/specs/AG-42.md).

The posting code (``record_journal``, ``_make_ready``, ``_post_scanned_record``, the bank posting) learns which logged
action is being carried out from the runner, and reads its authority from the log. Uses the D5-D7 books (one company,
synthetic documents) and the shipped actions. The lanes are registered only here; no shipped lane is switched on.

The tests are grouped by the package's "Done when" lines, numbered 1 to 8, then the attacks and the races.
``runner.carrying_out`` is what the runner opens around an action: the tests that open it by hand ask the posting code
alone, as if the runner's own checks had let the action through.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import contextvars
import dataclasses
import json
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import lanes as lane_registry
from services.agents import ledger, policy, policy_store, runner
from services.agents.actions import documents as document_actions
from services.agents.lanes import Lane
from services.agents.principals import ensure_agent_users
from services.agents.registry import Registry, default_registry
from services.routes.accounting import routes as accounting
from services.routes.agents import platform_hold
from services.routes.bank import routes as bank
from services.routes.erp import documents as erp
from tests.integration.lane_evidence import proven
from tests.integration.test_bank_match_post_postgres import confirm, proposed_match
from tests.integration.test_document_actions_postgres import approved
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    company,
    database,
    insert_bank_line,
    ok,
)

pytestmark = pytest.mark.runtime_defaults

BILL, PAYMENT, CHARGE = "document.post_bill", "bank.post_matched_payment", "bank.record_charge"
MATCH = "bank.confirm_match"
LEDGER_ACTIONS = (BILL, PAYMENT, CHARGE)
LANE = {BILL: "bill.posting_test", PAYMENT: "payment.posting_test", CHARGE: "charge.posting_test"}
AGENT = {BILL: "bills", PAYMENT: "bank", CHARGE: "bank"}
LANES = lane_registry.build(
    [Lane(name, action, "tier2", description="AG-42 test lane") for action, name in LANE.items()]
    + [Lane("match.posting_test", MATCH, "tier1", description="AG-42 tier 1 test lane")],
    {BILL: "ledger", PAYMENT: "ledger", CHARGE: "ledger", MATCH: "status"})
REFUSAL = "Only a company admin can make a document ready (post it)."
BUSINESS_TABLES = ("journal_headers", "journal_lines", "erp_document_headers", "erp_document_events",
                   "standardised_records", "settlements", "settlement_allocations", "document_status_history",
                   "audit_logs")


# ------------------------------------------------------------------------------------------------ the books

@pytest.fixture
def books(company, monkeypatch):
    """The D5-D7 company with its agents, two more local admins and the three ledger lanes live, owned by ``owner``."""
    connect, tenant, users, accounts, request = company
    monkeypatch.setattr(lane_registry, "_registry", LANES)

    def admin(db, tenant_id, name, role="local_admin"):
        return db.execute("""INSERT INTO users(tenant_id,name,email,role,status) VALUES (%s,%s,%s,%s,'active')
            RETURNING *""", (tenant_id, name, f"{name.split()[0].lower()}.{tenant}@example.test", role)).fetchone()
    with connect() as db:
        found = SimpleNamespace(
            connect=connect, tenant=tenant, users=users, accounts=accounts, request=request, company=company,
            agents=ensure_agent_users(db, tenant), foreign=ensure_agent_users(db, users["outsider"]["tenant_id"]),
            owner=admin(db, tenant, "Farid Ismail"), second=admin(db, tenant, "Aina Rahman"),
            super_admin=admin(db, None, "Platform Admin", "super_admin"))
    for name in LANE.values():
        switch_live(found, name)
    return found


def switch_live(books, lane, person=None):
    with books.connect() as db, proven():
        settings = policy_store.snapshot(db, books.tenant)["settings"]
        policy_store.set_lane(db, person or books.owner, books.tenant, lane, "live",
                              confirm=policy.lane_figures(LANES[lane], settings))


def a_bill(books, n=1):
    """An approved supplier bill that is not saved to records yet."""
    return approved(books.company, n=n)[0]


def a_record(books, n=1):
    """An approved supplier bill saved to records, waiting to be posted."""
    document = a_bill(books, n)
    ok(books.request("POST", f"/api/records/from-document/{document}"), 201)
    return document


def a_payment(books):
    """A bank line whose match a person has confirmed; its payment is not posted."""
    line, candidate = proposed_match(books.company)
    ok(confirm(books.request, candidate), 201)
    return str(line)


def a_charge(books, amount="3.20"):
    return str(insert_bank_line(books.company, amount=amount))


def subject(books, action):
    """A subject the shipped action can run on."""
    return {BILL: a_bill, PAYMENT: a_payment, CHARGE: a_charge}[action](books)


def ready(books, action):
    """A subject the posting code itself accepts from a person."""
    return a_record(books) if action == BILL else subject(books, action)


def another(books, action):
    """A second subject, ready for the posting code."""
    return {BILL: lambda: a_record(books, n=2), PAYMENT: lambda: a_payment(books),
            CHARGE: lambda: a_charge(books, "7.70")}[action]()


def arguments(books, action, subject_id):
    if action == BILL:
        return {"documentId": subject_id}
    account = {"ledgerAccountId": str(books.accounts["5000"])} if action == CHARGE else {}
    return {"bankTransactionId": subject_id, **account}


def propose(books, action, subject_id):
    with books.connect() as db:
        return runner.propose(db, books.agents[AGENT[action]], action, arguments(books, action, subject_id))


def run(books, row, *, registry=None):
    with books.connect() as db:
        return runner.execute_as_agent(db, books.agents[row["agent_key"]], row["id"], registry=registry)


def with_run(action, function):
    """The shipped registry with one action's ``run`` replaced: an action whose code does something else."""
    registry = Registry(dict(default_registry().actions), dict(default_registry().facts))
    # The stand-in takes (db, actor, args); the runner still compares the plan before it runs.
    registry.actions[action] = dataclasses.replace(registry.actions[action], run=function, run_checks_plan=False)
    return registry


def logged(books, ledger_action, subject_id, **changes):
    """A row in the agent log that differs from a live tier 2 decision only by ``changes``."""
    with books.connect() as db:
        snap = policy_store.snapshot(db, books.tenant)
        row = {"action": ledger_action, "effect_class": "ledger", "tier": "tier2", "mode": "live",
               "subject": ("document" if ledger_action == BILL else "bank_transaction", subject_id),
               "arguments": arguments(books, ledger_action, subject_id), "lane": LANE[ledger_action],
               "lane_owner_id": books.owner["id"], "policy": {"id": snap["id"], "version": snap["version"]}}
        return ledger.append_action(db, books.agents[AGENT[ledger_action]], **{**row, **changes})


def post_directly(books, db, actor, action, subject_id):
    """Call the posting code itself, with no runner."""
    if action == BILL:
        record = db.execute("SELECT id FROM standardised_records WHERE document_id=%s AND tenant_id=%s",
                            (subject_id, books.tenant)).fetchone()
        return erp._post_scanned_record(db, actor, record["id"], erp.ScannedPostInput())
    if action == PAYMENT:
        return bank._post_matched_payment(db, actor, subject_id, None)
    return bank.record_expense(db, actor, subject_id,
                               bank.BankExpenseInput(ledgerAccountId=str(books.accounts["5000"])))


def document_from_bank(books, db, actor, line_id):
    line = db.execute("SELECT * FROM bank_transactions WHERE id=%s", (line_id,)).fetchone()
    account = db.execute("SELECT id FROM erp_catalog_entries WHERE tenant_id=%s AND kind='bank-account'",
                         (books.tenant,)).fetchone()
    return erp.create_document_from_bank(db, actor, line, account["id"], books.accounts["5000"], "Synthetic fee")


def a_journal(books, db, key, source_type="manual", source_id=None):
    period = db.execute("SELECT id FROM accounting_periods WHERE tenant_id=%s AND status='open'",
                        (books.tenant,)).fetchone()
    return accounting.JournalInput(
        periodId=str(period["id"]), idempotencyKey=key, sourceType=source_type, sourceId=source_id,
        journalDate="2026-08-12", description="Synthetic AG-42 journal", lines=[
            accounting.JournalLineInput(accountId=str(books.accounts["5000"]), debit="1.00"),
            accounting.JournalLineInput(accountId=str(books.accounts["1010"]), credit="1.00")])


def written(books):
    """How many rows the company has in every table a post writes to, and its bank lines' states."""
    with books.connect() as db:
        found = {table: db.execute(f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s",
                                   (books.tenant,)).fetchone()["n"] for table in BUSINESS_TABLES}
        found["lines"] = [tuple(row.values()) for row in db.execute(
            "SELECT id,status,recorded_document_id FROM bank_transactions WHERE tenant_id=%s ORDER BY id",
            (books.tenant,))]
    return found


def journals(books):
    with books.connect() as db:
        return db.execute("SELECT id,posted_by,status FROM journal_headers WHERE tenant_id=%s ORDER BY created_at",
                          (books.tenant,)).fetchall()


def events(books, row):
    with books.connect() as db:
        return [e["event_type"] for e in db.execute(
            "SELECT event_type FROM agent_action_events WHERE action_id=%s ORDER BY seq", (row["id"],))]


@contextmanager
def refused_with_403():
    with pytest.raises(HTTPException) as caught:
        yield
    assert (caught.value.status_code, caught.value.detail) == (403, REFUSAL)


def failed_with_403(outcome):
    """The runner turns the posting code's 403 into the action's ``failed`` event."""
    assert (outcome.status, outcome.error_code) == ("failed", "HTTP_403"), (outcome.status, outcome.error_code)
    assert outcome.event["detail"]["message"] == REFUSAL
    return True


def opened(books, row, call, *, agent=None):
    """Open the action by hand and call the posting code: only the posting code's own check can refuse."""
    with books.connect() as db, runner.carrying_out(db, agent or books.agents[row["agent_key"]], row):
        return call(db)


def sentence(row, agent, what):
    return (f"Posted by the {agent} under the lane for {what}, owned by Farid Ismail, "
            f"policy version {row['policy_version']}")


# ------------------------------------------------------------------------------------------------ 1. outside an action

@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_an_agent_outside_an_action_gets_403_and_writes_nothing(books, action):
    """Even with the lane live and a decided action waiting in the log: nothing is carrying it out."""
    subject_id = ready(books, action)
    logged(books, action, subject_id)
    before = written(books)
    with refused_with_403(), books.connect() as db:
        post_directly(books, db, books.agents[AGENT[action]], action, subject_id)
    assert written(books) == before


def test_an_agent_cannot_call_the_journal_writer_or_the_document_code_itself(books):
    fee = a_charge(books)
    before = written(books)
    with refused_with_403(), books.connect() as db:
        accounting.record_journal(db, books.agents["bank"], a_journal(books, db, "ag42-direct"))
    with refused_with_403(), books.connect() as db:
        document_from_bank(books, db, books.agents["bank"], fee)
    assert written(books) == before


@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_an_agent_is_not_told_of_a_journal_that_is_there_already(books, action):
    """The check comes before the answer a repeated post gets."""
    subject_id = ready(books, action)
    with books.connect() as db:
        post_directly(books, db, books.users["admin"], action, subject_id)
    with refused_with_403(), books.connect() as db:
        post_directly(books, db, books.agents[AGENT[action]], action, subject_id)


# ------------------------------------------------------------------------------------------------ 2. a live tier 2 action

@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_a_live_tier_2_action_posts_as_the_agent(books, action):
    row = propose(books, action, subject(books, action))
    agent = books.agents[AGENT[action]]
    assert (row["tier"], row["lane"], row["lane_owner_id"]) == ("tier2", LANE[action], books.owner["id"])
    outcome = run(books, row)
    assert outcome.status == "executed", outcome.event
    posted, = journals(books)
    assert str(posted["id"]) == outcome.result["journalId"]
    assert (posted["status"], posted["posted_by"]) == ("posted", agent["id"])
    with books.connect() as db:
        assert {r["role"] for r in db.execute("SELECT role FROM audit_logs WHERE tenant_id=%s AND user_id=%s",
                                              (books.tenant, agent["id"]))} == {"agent"}
        assert all(report.ok for report in ledger.verify_company(db, books.tenant))
    # The same request again returns the stored result and posts nothing.
    assert run(books, row).already and len(journals(books)) == 1


# ------------------------------------------------------------------------------------------------ 3. any other decision

@pytest.mark.parametrize("changes", [
    {"tier": "tier3"}, {"tier": "tier3", "lane": None, "lane_owner_id": None}, {"tier": "never"}, {"tier": "tier1"},
    {"mode": "shadow"}, {"lane": None}, {"lane": "no.such_lane"}, {"lane": "match.posting_test"},
    {"lane_owner_id": None}, {"policy": None}, {"effect_class": "status"}, {"action": "document.approve_and_post"},
    {"subject": None},
], ids=lambda changes: ",".join(f"{key}={value}" for key, value in changes.items()))
@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_the_posting_code_refuses_every_other_decision(books, action, changes):
    subject_id, agent = ready(books, action), books.agents[AGENT[action]]
    row = logged(books, action, subject_id, **changes)
    before = written(books)
    with refused_with_403():
        opened(books, row, lambda db: post_directly(books, db, agent, action, subject_id))
    assert written(books) == before
    # The control: the same call on the unchanged decision is accepted, so it is the change that was refused.
    row = logged(books, action, subject_id)
    opened(books, row, lambda db: post_directly(books, db, agent, action, subject_id))
    assert len(journals(books)) == 1


@pytest.mark.parametrize("change", ["role='accountant'", "status='disabled'"])
@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_an_owner_who_is_no_longer_an_active_local_admin_stops_the_post(books, action, change):
    subject_id = ready(books, action)
    row = logged(books, action, subject_id)
    with books.connect() as db:
        db.execute(f"UPDATE users SET {change} WHERE id=%s", (books.owner["id"],))
    before = written(books)
    with refused_with_403():
        opened(books, row, lambda db: post_directly(books, db, books.agents[AGENT[action]], action, subject_id))
    with pytest.raises(runner.RunnerRefusal) as stopped:  # and the runner refuses it before that
        run(books, row)
    assert (stopped.value.code, stopped.value.why) == ("AGENT_ACTION_STOPPED", "stop:lane_owner_left")
    assert written(books) == before


def test_a_lane_another_admin_has_confirmed_since_does_not_carry_the_old_decision(books):
    """The decision names one owner. When another admin owns the lane now, no one stands behind the old decision."""
    fee = a_charge(books)
    row = propose(books, CHARGE, fee)
    switch_live(books, LANE[CHARGE], books.second)
    assert failed_with_403(run(books, row)) and journals(books) == []
    again = propose(books, CHARGE, fee)
    assert again["lane_owner_id"] == books.second["id"] and run(books, again).status == "executed"


# ------------------------------------------------------------------------------------------------ 4. one action, one subject

@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_a_second_document_in_the_same_run_is_refused(books, action):
    own, other = subject(books, action), another(books, action)
    row = propose(books, action, own)
    shipped = default_registry().actions[action].run

    def both(db, actor, args):
        result = shipped(db, actor, args)
        post_directly(books, db, actor, action, other)
        return result
    before = written(books)
    assert failed_with_403(run(books, row, registry=with_run(action, both)))
    assert written(books) == before  # the first post is rolled back with it


@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_another_subject_instead_of_the_logged_one_is_refused(books, action):
    own, other = subject(books, action), another(books, action)
    row = propose(books, action, own)
    before = written(books)
    swapped = with_run(action, lambda db, actor, args: post_directly(books, db, actor, action, other))
    assert failed_with_403(run(books, row, registry=swapped)) and written(books) == before


def test_a_second_journal_for_the_same_subject_under_another_key_is_refused(books):
    document = a_bill(books)
    row = propose(books, BILL, document)

    def twice(db, actor, args):
        result = document_actions.run_post_bill(db, actor, args)
        accounting.record_journal(db, actor, a_journal(books, db, "ag42-again", "document", document))
        return result
    assert failed_with_403(run(books, row, registry=with_run(BILL, twice))) and journals(books) == []


@pytest.mark.parametrize("source", ["manual", "erp_document", "settlement", "adjustment", "reversal", "bank_transaction"])
def test_the_journal_writer_accepts_only_the_logged_source(books, source):
    """A journal of another kind, or for a document the run did not make from its bank line, is refused."""
    fee = a_charge(books)
    row = propose(books, CHARGE, fee)

    def forged(db, actor, args):
        return accounting.record_journal(
            db, actor, a_journal(books, db, "ag42-forged", source, None if source == "manual" else fee))
    before = written(books)
    assert failed_with_403(run(books, row, registry=with_run(CHARGE, forged))) and written(books) == before


def a_draft(books, db, actor, line_id, *, kind=None, amount=None, day=None):
    """A money document in draft with the bank line's own details, but for what is changed."""
    line = db.execute("SELECT * FROM bank_transactions WHERE id=%s", (line_id,)).fetchone()
    account = db.execute("SELECT id FROM erp_catalog_entries WHERE tenant_id=%s AND kind='bank-account'",
                         (books.tenant,)).fetchone()
    income = kind == "money-in"
    return erp._create_typed_document(db, actor, kind or "money-out", erp.DocumentInput(
        documentDate=day or line["posted_date"], bankAccountId=str(account["id"]), description="Synthetic draft",
        lines=[erp.LineInput(description="Synthetic draft", unitPrice=amount or abs(line["signed_amount_decimal"]),
                             accountId=str(books.accounts["4000" if income else "5000"]))]))


def test_a_draft_that_was_there_before_the_run_does_not_post_as_the_lines_own(books):
    """The run names its own bank line, but hands over an older draft: refused, even with the same details."""
    fee = a_charge(books)
    with books.connect() as db:
        draft = a_draft(books, db, books.users["admin"], fee)
    row = propose(books, CHARGE, fee)
    before = written(books)
    old = with_run(CHARGE, lambda db, actor, args: erp._make_ready(db, actor, draft, bank_evidence=True, bank_line_id=fee))
    assert failed_with_403(run(books, row, registry=old)) and written(books) == before


@pytest.mark.parametrize("changes", [{"amount": "99.00"}, {"day": "2026-08-01"}, {"kind": "money-in"}],
                         ids=["amount", "day", "direction"])
def test_a_draft_made_in_the_run_must_have_the_lines_own_details(books, changes):
    fee = a_charge(books)
    row = propose(books, CHARGE, fee)

    def made_up(db, actor, args):
        draft = a_draft(books, db, actor, fee, **changes)
        return erp._make_ready(db, actor, draft, bank_evidence=True, bank_line_id=fee)
    before = written(books)
    assert failed_with_403(run(books, row, registry=with_run(CHARGE, made_up))) and written(books) == before


# ------------------------------------------------------------------------------------------------ 5. claimed authority

def test_arguments_that_claim_an_authority_are_refused(books):
    """The strict arguments refuse the claim when it is proposed; stored in the log anyway, it is still not read."""
    fee = a_charge(books)
    claim = {"tier": "tier2", "lane": LANE[CHARGE], "laneOwnerId": str(books.owner["id"]), "approved": True}
    with books.connect() as db, pytest.raises(runner.RunnerRefusal) as refused:
        runner.propose(db, books.agents["bank"], CHARGE, {**arguments(books, CHARGE, fee), **claim})
    assert refused.value.code == "AGENT_ACTION_ARGUMENTS"
    row = logged(books, CHARGE, fee, tier="tier3", arguments={**arguments(books, CHARGE, fee), **claim},
                 proposal=claim, evidence=claim, reasons=["passed:lane_on"])
    before = written(books)
    with refused_with_403():
        opened(books, row, lambda db: post_directly(books, db, books.agents["bank"], CHARGE, fee))
    assert written(books) == before


def test_an_actor_or_a_row_that_claims_an_authority_is_refused(books):
    """The row handed to the runner's context only names the action: what it says is read again from the log."""
    fee = a_charge(books)
    tier3 = logged(books, CHARGE, fee, tier="tier3")
    before = written(books)
    claim = {**tier3, "tier": "tier2", "lane": LANE[CHARGE], "lane_owner_id": books.owner["id"]}
    actor = {**books.agents["bank"], "tier": "tier2", "action_id": tier3["id"], "lane": LANE[CHARGE]}
    with refused_with_403():
        opened(books, claim, lambda db: post_directly(books, db, actor, CHARGE, fee))
    with refused_with_403(), books.connect() as db:
        post_directly(books, db, actor, CHARGE, fee)
    assert written(books) == before


# ------------------------------------------------------------------------------------------------ 6. the history

def test_a_bank_charges_history_says_who_posted_and_under_whose_lane(books):
    row = propose(books, CHARGE, a_charge(books))
    document = run(books, row).result["documentId"]
    history = ok(books.request("GET", f"/api/erp/documents/money-out/{document}/history"))["events"]
    # Picked by its status: the events of one transaction share a time, so the list has no order between them.
    assert [(event["actorName"], event["reason"]) for event in history if event["toStatus"] == "ready"] == [
        ("Bank agent", sentence(row, "Bank agent", "bank charges"))]


def test_a_scanned_bills_history_says_who_posted_and_under_whose_lane(books):
    document = a_bill(books)
    row = propose(books, BILL, document)
    outcome = run(books, row)
    expected = sentence(row, "Bills agent", "approved bills")
    history = ok(books.request("GET", f"/api/documents/{document}/status-history"))
    assert (history[-1]["oldStatus"], history[-1]["newStatus"], history[-1]["reason"]) == (
        "completed", "completed", expected)
    assert [entry["reason"] for entry in history].count(expected) == 1
    with books.connect() as db:
        changed_by = db.execute("SELECT changed_by FROM document_status_history WHERE document_id=%s AND reason=%s",
                                (document, expected)).fetchone()["changed_by"]
        details = json.loads(db.execute("""SELECT details FROM audit_logs WHERE tenant_id=%s
            AND action='erp.scanned_posted'""", (books.tenant,)).fetchone()["details"])
    assert changed_by == books.agents["bills"]["id"]
    assert details["journalId"] == outcome.result["journalId"]
    assert details["agentPosting"] == {
        "note": expected, "actionId": str(row["id"]), "lane": LANE[BILL], "laneOwnerId": str(books.owner["id"]),
        "policyVersion": row["policy_version"]}


def test_a_matched_payments_history_says_who_posted_and_under_whose_lane(books):
    line = a_payment(books)
    row = propose(books, PAYMENT, line)
    assert run(books, row).status == "executed"
    expected = sentence(row, "Bank agent", "confirmed payments")
    with books.connect() as db:
        document = db.execute("""SELECT r.document_id FROM settlement_allocations a
            JOIN settlements s ON s.id=a.settlement_id JOIN standardised_records r ON r.id=a.record_id
            WHERE s.source_id=%s""", (line,)).fetchone()["document_id"]
        details = json.loads(db.execute("""SELECT details FROM audit_logs WHERE tenant_id=%s
            AND action='ledger.supplier_payment_posted'""", (books.tenant,)).fetchone()["details"])
    last = ok(books.request("GET", f"/api/documents/{document}/status-history"))[-1]
    assert last["reason"] == expected and last["oldStatus"] == last["newStatus"]
    assert details["agentPosting"]["note"] == expected


# ------------------------------------------------------------------------------------------------ 7. stops

@pytest.mark.parametrize("stop", ["company", "agent", "lane", "off", "shadow", "hold", "hold_all", "figures"])
@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_a_stop_a_pause_or_a_hold_refuses_the_post(books, action, stop):
    subject_id = ready(books, action)
    row = logged(books, action, subject_id)
    lane, agent, held = LANE[action], AGENT[action], None
    with books.connect() as db:
        if stop in ("off", "shadow"):
            policy_store.set_lane(db, books.owner, books.tenant, lane, stop)
        elif stop in ("hold", "hold_all"):
            scope = ("company", books.tenant) if stop == "hold" else ("all", None)
            held = platform_hold.place(db, books.super_admin, *scope, "AG-42 synthetic hold")
        elif stop == "figures":  # the lane is confirmed at figures that are no longer the company's
            policy_store.save_settings(db, books.owner, books.tenant, {"dailyCapItems": 7})
        else:
            key = policy_store.stop_key(stop, {"agent": agent, "lane": lane}.get(stop))
            policy_store.pause(db, books.owner, books.tenant, key, "AG-42 synthetic stop")
    before = written(books)
    try:
        with pytest.raises(runner.RunnerRefusal) as stopped:
            run(books, row)
        assert stopped.value.code == "AGENT_ACTION_STOPPED" and events(books, row) == []
        with refused_with_403():
            opened(books, row, lambda db: post_directly(books, db, books.agents[agent], action, subject_id))
        assert written(books) == before
    finally:
        if held:
            with books.connect() as db:
                platform_hold.lift(db, books.super_admin, held["id"], "AG-42 test over")


# ------------------------------------------------------------------------------------------------ 8. people

@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_a_person_who_approves_the_same_proposal_posts_as_before(books, action):
    """The lane is live, but a person approved it: the post is theirs and the history has the words it always had."""
    row = propose(books, action, subject(books, action))
    with books.connect() as db:
        outcome = runner.decide(db, books.users["admin"], row["id"], "approved", "checked")
    assert outcome.status == "executed"
    assert [j["posted_by"] for j in journals(books)] == [books.users["admin"]["id"]]
    with books.connect() as db:
        reasons = [r["reason"] or "" for r in db.execute("""SELECT reason FROM erp_document_events WHERE tenant_id=%(t)s
            UNION ALL SELECT reason FROM document_status_history WHERE tenant_id=%(t)s""", {"t": books.tenant})]
        details = [r["details"] or "" for r in db.execute("SELECT details FROM audit_logs WHERE tenant_id=%s",
                                                          (books.tenant,))]
    assert not any("Posted by the" in reason for reason in reasons)
    assert not any("agentPosting" in detail for detail in details)
    assert ("Posted to the ledger" in reasons) == (action == CHARGE)


def test_a_person_posts_without_a_question_to_the_agent_log_or_the_policy(books):
    fee, asked = a_charge(books), []
    with books.connect() as db:
        execute = db.execute

        def recording(query, *args, **kwargs):
            asked.append(str(query))
            return execute(query, *args, **kwargs)
        db.execute = recording
        post_directly(books, db, books.users["accountant"], CHARGE, fee)
    assert asked and not [query for query in asked
                          if any(name in query for name in ("agent_", "autonomy_policies", "platform_holds"))]
    assert [j["posted_by"] for j in journals(books)] == [books.users["accountant"]["id"]]


# ------------------------------------------------------------------------------------------------ attacks

def test_another_companys_agent_or_action_gives_no_authority(books):
    fee = a_charge(books)
    row = logged(books, CHARGE, fee)
    with books.connect() as db:
        theirs = ledger.append_action(
            db, books.foreign["bank"], action=CHARGE, effect_class="ledger", tier="tier2", lane=LANE[CHARGE],
            lane_owner_id=books.users["outsider"]["id"], subject=("bank_transaction", fee),
            arguments=arguments(books, CHARGE, fee), policy={"id": row["policy_id"], "version": 1})
    before = written(books)
    for actor in (books.foreign["bank"], {**books.foreign["bank"], "tenant_id": books.tenant}):  # their agent, our action
        with refused_with_403():
            opened(books, row, lambda db, who=actor: document_from_bank(books, db, who, fee), agent=actor)
    with refused_with_403():  # our agent, their action
        opened(books, theirs, lambda db: post_directly(books, db, books.agents["bank"], CHARGE, fee),
               agent=books.agents["bank"])
    assert written(books) == before


def test_the_wrong_agent_gives_no_authority(books):
    fee = a_charge(books)
    row = propose(books, CHARGE, fee)
    before = written(books)
    for opener in ("bills", "bank"):  # the Bills agent opens the Bank agent's action; or only posts inside it
        with refused_with_403():
            opened(books, row, lambda db: post_directly(books, db, books.agents["bills"], CHARGE, fee),
                   agent=books.agents[opener])
    assert written(books) == before


def test_an_agents_run_cannot_post_in_a_persons_name(books):
    fee = a_charge(books)
    row = propose(books, CHARGE, fee)
    as_admin = with_run(CHARGE, lambda db, actor, args: post_directly(books, db, books.users["admin"], CHARGE, fee))
    before = written(books)
    assert failed_with_403(run(books, row, registry=as_admin)) and written(books) == before


def test_an_agents_run_cannot_post_through_a_persons_approval(books):
    """An approval called from inside an agent's run does not open the ledger to it."""
    row, other = propose(books, CHARGE, a_charge(books)), propose(books, CHARGE, a_charge(books, "7.70"))
    inner = []

    def approve(db, actor, args):
        inner.append(runner.decide(db, books.users["admin"], other["id"], "approved", "forged"))
        return {}
    run(books, row, registry=with_run(CHARGE, approve))
    assert failed_with_403(inner[0]) and journals(books) == []


def test_a_tier_1_action_cannot_post(books):
    switch_live(books, "match.posting_test")
    _, candidate = proposed_match(books.company)
    fee = a_charge(books)
    with books.connect() as db:
        row = runner.propose(db, books.agents["bank"], MATCH, {"candidateId": candidate["id"],
                                                               "expectedRevision": candidate["revision"]})
    assert row["tier"] == "tier1"
    posting = with_run(MATCH, lambda db, actor, args: post_directly(books, db, actor, CHARGE, fee))
    before = written(books)
    assert failed_with_403(run(books, row, registry=posting)) and written(books) == before


@pytest.mark.parametrize("error", [ValueError("synthetic"), KeyboardInterrupt()], ids=["failure", "crash"])
def test_nothing_is_left_behind_after_an_exception(books, error):
    """Neither a failure the runner records nor a crash that passes through it leaves an authority behind."""
    fee, agent = a_charge(books), books.agents["bank"]
    row = propose(books, CHARGE, fee)

    def crash(db, actor, args):
        raise error
    with books.connect() as db:
        if isinstance(error, Exception):
            assert runner.execute_as_agent(db, agent, row["id"], registry=with_run(CHARGE, crash)).status == "failed"
        else:
            with pytest.raises(KeyboardInterrupt):
                runner.execute_as_agent(db, agent, row["id"], registry=with_run(CHARGE, crash))
        with refused_with_403():
            post_directly(books, db, agent, CHARGE, fee)
        post_directly(books, db, books.users["admin"], CHARGE, fee)  # and a person is not held up by it
    assert [j["posted_by"] for j in journals(books)] == [books.users["admin"]["id"]]


def test_a_copy_of_the_context_is_dead_once_the_run_has_ended(books):
    fee, agent, kept = a_charge(books), books.agents["bank"], []
    row = logged(books, CHARGE, fee)
    with books.connect() as db:
        with runner.carrying_out(db, agent, row):  # the action stays undecided, so only the ended run can refuse
            kept.append(contextvars.copy_context())
        with refused_with_403():
            kept[0].run(post_directly, books, db, agent, CHARGE, fee)
    assert journals(books) == []


def test_another_connection_in_the_same_run_gives_no_authority(books):
    fee = a_charge(books)
    row = propose(books, CHARGE, fee)

    def elsewhere(db, actor, args):
        with books.connect() as other:
            return document_from_bank(books, other, actor, fee)
    before = written(books)
    assert failed_with_403(run(books, row, registry=with_run(CHARGE, elsewhere))) and written(books) == before


def test_an_action_that_has_run_or_failed_gives_no_authority_again(books):
    fee, other = a_charge(books), a_charge(books, "7.70")
    done, failed = propose(books, CHARGE, fee), propose(books, CHARGE, other)
    assert run(books, done).status == "executed"
    assert run(books, failed, registry=with_run(CHARGE, lambda *_: 1 / 0)).status == "failed"
    before = written(books)
    for row, line in ((done, fee), (failed, other)):
        with refused_with_403():
            opened(books, row, lambda db, line=line: post_directly(books, db, books.agents["bank"], CHARGE, line))
    assert written(books) == before


# ------------------------------------------------------------------------------------------------ races

def _waits(books, pid, timeout=15.0):
    """Until the backend ``pid`` waits for a lock."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with books.connect() as db:
            if db.execute("SELECT 1 FROM pg_locks WHERE pid=%s AND NOT granted", (pid,)).fetchone():
                return
        time.sleep(0.02)
    raise AssertionError("the other connection never waited for a lock")


@contextmanager
def _beside(work):
    """Run ``work()`` in a thread; what it returned or raised is in the dict after the block."""
    out: dict = {}

    def call():
        try:
            out["result"] = work()
        except BaseException as exc:  # noqa: BLE001 - handed to the test
            out["error"] = exc
    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    try:
        yield out
    finally:
        thread.join(30)
    assert not thread.is_alive(), "the other connection is still waiting"


def _still_open(db):
    """Begin the caller's transaction, so the run is inside it and its locks last until the test commits."""
    db.execute("SELECT 1")
    return db


def _demote(books, db):
    db.execute("UPDATE users SET role='accountant' WHERE id=%s AND tenant_id=%s", (books.owner["id"], books.tenant))


@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_the_owner_is_demoted_first(books, action):
    """The run reads the owner as an admin while the demotion is not committed; it waits for it and is refused."""
    row = propose(books, action, subject(books, action))
    before = written(books)
    with books.connect() as demoting, books.connect() as running:
        _demote(books, demoting)
        with _beside(lambda: runner.execute_as_agent(running, books.agents[AGENT[action]], row["id"])) as out:
            _waits(books, running.info.backend_pid)
            demoting.commit()
    assert "error" not in out, out
    assert failed_with_403(out["result"]) and written(books) == before


@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_the_run_posts_first_and_the_demotion_waits_for_it(books, action):
    row = propose(books, action, subject(books, action))
    with books.connect() as running, books.connect() as demoting:
        assert runner.execute_as_agent(_still_open(running), books.agents[AGENT[action]], row["id"]).status == "executed"
        with _beside(lambda: _demote(books, demoting)) as out:
            _waits(books, demoting.info.backend_pid)
            running.commit()  # the owner was an active local admin until here
    assert "error" not in out and len(journals(books)) == 1


def test_a_lane_confirmed_by_another_admin_waits_for_a_tier_2_run(books):
    """A save of the lanes or the settings commits before the run reads them or after the run has committed."""
    row = propose(books, CHARGE, a_charge(books))
    with books.connect() as running, books.connect() as confirming, proven():
        assert runner.execute_as_agent(_still_open(running), books.agents["bank"], row["id"]).status == "executed"
        settings = policy_store.snapshot(confirming, books.tenant)["settings"]
        figures = policy.lane_figures(LANES[LANE[CHARGE]], settings)
        with _beside(lambda: policy_store.set_lane(confirming, books.second, books.tenant, LANE[CHARGE], "live",
                                                   confirm=figures)) as out:
            _waits(books, confirming.info.backend_pid)
            running.commit()
    assert "error" not in out and len(journals(books)) == 1


def test_a_tier_2_run_waits_for_settings_that_are_being_saved(books):
    row = propose(books, CHARGE, a_charge(books))
    with books.connect() as saving, books.connect() as running:
        policy_store.save_settings(saving, books.owner, books.tenant, {"dailyCapItems": 7})
        with _beside(lambda: runner.execute_as_agent(running, books.agents["bank"], row["id"])) as out:
            _waits(books, running.info.backend_pid)
            saving.commit()
    assert isinstance(out.get("error"), runner.RunnerRefusal), out
    assert out["error"].why == "stop:lane_unconfirmed" and journals(books) == [] and events(books, row) == []


def test_a_tier_2_run_takes_its_locks_in_the_documented_order(books):
    row = propose(books, CHARGE, a_charge(books))
    taken = []
    with books.connect() as db:
        execute = db.execute

        def recording(query, params=None, **kwargs):
            if "pg_advisory_xact_lock" in str(query):
                key = str(params[0]).split(":")[0]
                if key not in taken:
                    taken.append(key)
            return execute(query, params, **kwargs)
        db.execute = recording
        assert runner.execute_as_agent(db, books.agents["bank"], row["id"]).status == "executed"
    assert taken == ["platform_holds", "agent_stops", "autonomy_policies", "agent_action", "agent_log"]


def test_two_runs_of_one_action_post_once(books):
    row = propose(books, CHARGE, a_charge(books))
    with books.connect() as one, books.connect() as two:
        assert runner.execute_as_agent(_still_open(one), books.agents["bank"], row["id"]).status == "executed"
        with _beside(lambda: runner.execute_as_agent(two, books.agents["bank"], row["id"])) as out:
            _waits(books, two.info.backend_pid)
            one.commit()
    assert out["result"].already and len(journals(books)) == 1
