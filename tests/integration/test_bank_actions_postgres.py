"""AG-07: the bank actions against the real schema.

- An agent actor confirms and reverses a match through the inner function (plan 5.3: the actor is a users row).
- With no lane live, all three actions are tier 3 proposals; a person with the route's role approves and they run
  once, as that person: the match, the payment journal and the bank-charge journal.
- A plan that changed refuses the run; a refused or failed run leaves nothing behind.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import pytest
from fastapi import HTTPException

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import ledger, policy_store, runner
from services.agents.actions import bank as bank_actions
from services.agents.policy import NO_LANE
from services.agents.principals import ensure_agent_users
from services.agents.registry import Registry
from services.routes.bank import routes as bank_routes
from services.routes.bank.routes import (
    BankExpenseInput,
    BankMatchDecisionInput,
    decide_match,
    record_expense,
)
from tests.integration.test_bank_match_post_postgres import counts, proposed_match
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    DAY,
    company,
    database,
    insert_bank_line,
    journal,
)

pytestmark = pytest.mark.runtime_defaults
BANK_ONLY = Registry()
BANK_ONLY.add_module(bank_actions)
NO_SUCH_ID = "00000000-0000-0000-0000-000000000000"


def _agent(company):
    connect, tenant, _, _, _ = company
    with connect() as db:
        return ensure_agent_users(db, tenant)["bank"]


def _decision(candidate, decision, reason=None, **extra):
    return BankMatchDecisionInput(candidateId=candidate["id"], decision=decision,
                                  expectedRevision=candidate["revision"], reason=reason, **extra)


def _propose(company, actor, name, arguments):
    with company[0]() as db:
        return runner.propose(db, actor, name, arguments, registry=BANK_ONLY)


def _decide(company, person, row, decision="approved", reason=None):
    with company[0]() as db:
        return runner.decide(db, person, row["id"], decision, reason, registry=BANK_ONLY)


def _events(company, row):
    with company[0]() as db:
        return [e["event_type"] for e in db.execute(
            "SELECT event_type FROM agent_action_events WHERE action_id=%s ORDER BY seq", (row["id"],)).fetchall()]


def _bank_journals(connect, line):
    with connect() as db:
        return db.execute("""SELECT j.id,j.status,j.posted_by FROM journal_headers j JOIN settlements s
            ON s.id=j.source_id AND s.tenant_id=j.tenant_id
            WHERE j.source_type='settlement' AND s.source_type='bank_import' AND s.source_id=%s
            ORDER BY j.posted_at""", (line,)).fetchall()


def _codes(connect, journal_id):
    date, lines = journal(connect, journal_id)
    return date, [(line["code"], line["debit"], line["credit"]) for line in lines]


# ------------------------------------------------------------------------------------------------ the agent actor

def test_an_agent_actor_confirms_and_reverses_a_match(company):
    connect, tenant, _, _, _ = company
    agent = _agent(company)
    line, candidate = proposed_match(company)

    with connect() as db:
        confirmed = decide_match(db, agent, _decision(candidate, "confirmed"))
    assert confirmed["decision"] == "confirmed" and "payment" not in confirmed
    assert dict(counts(connect, line, candidate)) == {"decisions": 1, "allocations": 1, "journals": 0,
                                                      "candidate": "confirmed"}
    with connect() as db:
        decision = db.execute("SELECT reviewer_id FROM reconciliation_decisions WHERE id=%s",
                              (confirmed["id"],)).fetchone()
        settlement = db.execute("SELECT created_by FROM settlements WHERE id=%s",
                                (confirmed["settlementId"],)).fetchone()
        audit = db.execute("""SELECT user_id,role FROM audit_logs WHERE tenant_id=%s
            AND action='bank.match_confirmed'""", (tenant,)).fetchall()
    assert decision["reviewer_id"] == settlement["created_by"] == agent["id"]
    assert [(row["user_id"], row["role"]) for row in audit] == [(agent["id"], "agent")]

    # An agent never posts the payment with the match: that is a local admin's.
    with pytest.raises(HTTPException) as refused, connect() as db:
        decide_match(db, agent, _decision(candidate, "confirmed", postPayment=True))
    assert refused.value.status_code == 403

    with pytest.raises(HTTPException) as no_reason, connect() as db:
        decide_match(db, agent, _decision(candidate, "reversed"))
    assert no_reason.value.status_code == 422

    with connect() as db:
        reversed_ = decide_match(db, agent, _decision(candidate, "reversed", "SAMPLE: matched to the wrong bill"))
    assert reversed_["decision"] == "reversed"
    with connect() as db:
        allocations = db.execute("""SELECT status,created_by,reversal_reason FROM settlement_allocations
            WHERE settlement_id=%s ORDER BY created_at""", (confirmed["settlementId"],)).fetchall()
        audit = db.execute("""SELECT role FROM audit_logs WHERE tenant_id=%s AND action='bank.match_reversed'""",
                           (tenant,)).fetchall()
    assert [row["status"] for row in allocations] == ["active", "reversed"]
    assert allocations[1]["created_by"] == agent["id"]
    assert allocations[1]["reversal_reason"] == "SAMPLE: matched to the wrong bill"
    assert [row["role"] for row in audit] == ["agent"]
    assert counts(connect, line, candidate)["candidate"] == "reversed"


def test_an_agent_actor_cannot_post_a_bank_charge_itself(company):
    """The document code posts a money-out only for a local admin or an accountant. An agent actor is refused and
    nothing is written: with no lane, only a person posts the journal (docs/specs/AG-07.md, decision 5)."""
    connect, tenant, _, accounts, _ = company
    agent = _agent(company)
    fee = insert_bank_line(company, amount="3.20")
    with pytest.raises(HTTPException) as refused, connect() as db:
        record_expense(db, agent, fee, BankExpenseInput(ledgerAccountId=str(accounts["5000"])))
    assert refused.value.status_code == 403
    with connect() as db:
        line = db.execute("SELECT status,recorded_document_id FROM bank_transactions WHERE id=%s", (fee,)).fetchone()
        documents = db.execute("""SELECT count(*) AS n FROM erp_document_headers WHERE tenant_id=%s
            AND created_by=%s""", (tenant, agent["id"])).fetchone()["n"]
    assert line["recorded_document_id"] is None and line["status"] != "matched" and documents == 0


def test_another_companys_actor_cannot_reach_the_line_or_the_match(company):
    connect, _, users, accounts, _ = company
    fee = insert_bank_line(company, amount="1.00")
    _, candidate = proposed_match(company)
    outsider = users["outsider"]
    with pytest.raises(HTTPException) as line_refused, connect() as db:
        record_expense(db, outsider, fee, BankExpenseInput(ledgerAccountId=str(accounts["5000"])))
    with pytest.raises(HTTPException) as match_refused, connect() as db:
        decide_match(db, outsider, _decision(candidate, "confirmed"))
    assert line_refused.value.status_code == match_refused.value.status_code == 404


# ------------------------------------------------------------------------------------------------ through the runner

def test_with_no_lane_live_all_three_are_tier_3_proposals(company):
    connect, _, _, accounts, _ = company
    agent = _agent(company)
    line, candidate = proposed_match(company)
    fee = insert_bank_line(company, amount="2.50")
    rows = {
        "bank.confirm_match": _propose(company, agent, "bank.confirm_match",
                                       {"candidateId": candidate["id"], "expectedRevision": candidate["revision"]}),
        "bank.post_matched_payment": _propose(company, agent, "bank.post_matched_payment",
                                              {"bankTransactionId": line}),
        "bank.record_charge": _propose(company, agent, "bank.record_charge",
                                       {"bankTransactionId": fee, "ledgerAccountId": str(accounts["5000"])}),
    }
    with connect() as db:  # the company has no policy row of its own, so the decision names the platform's (AG-38)
        platform = policy_store.active_platform(db)
    for name, row in rows.items():
        assert (row["tier"], row["lane"], str(row["policy_id"]), row["policy_version"]) == (
            "tier3", None, platform["id"], platform["version"]), name
        assert row["plan_hash"], name
    # The runner asks the company's policy (AG-38): the shipped match and payment lanes are off, and BANK_ONLY registers no
    # fact; the charge has no lane. The runner gives a payment no amount: its own playbook does (AG-26).
    assert rows["bank.confirm_match"]["reasons"] == [
        "lane:bank.match.reference", "failed:lane_on:off", "passed:under_limit", "failed:bank_reference_match:missing"]
    assert rows["bank.post_matched_payment"]["reasons"] == [
        "lane:bank.payment", "failed:lane_on:off", "failed:under_limit:no_amount", *(
            f"failed:{fact}:missing" for fact in ("payment_one_full_bill", "payment_match_trusted",
                                                  "payment_line_not_flagged", "period_open"))]
    assert rows["bank.record_charge"]["reasons"] == [NO_LANE]
    assert {name: row["effect_class"] for name, row in rows.items()} == {
        "bank.confirm_match": "status", "bank.post_matched_payment": "ledger", "bank.record_charge": "ledger"}
    assert rows["bank.confirm_match"]["proposal"]["postsJournal"] is False
    assert rows["bank.record_charge"]["proposal"]["account"]["code"] == "5000"

    for row in rows.values():  # tier 3: the agent cannot run its own proposal
        with connect() as db, pytest.raises(runner.RunnerRefusal) as refused:
            runner.execute_as_agent(db, agent, row["id"], registry=BANK_ONLY)
        assert refused.value.code == "AGENT_ACTION_NO_POLICY"
        assert _events(company, row) == []
    assert dict(counts(connect, line, candidate)) == {"decisions": 0, "allocations": 0, "journals": 0,
                                                      "candidate": "proposed"}


def test_a_person_approves_the_match_then_a_local_admin_posts_its_payment_once(company):
    connect, tenant, users, _, _ = company
    agent = _agent(company)
    line, candidate = proposed_match(company)

    confirm = _propose(company, agent, "bank.confirm_match",
                       {"candidateId": candidate["id"], "expectedRevision": candidate["revision"]})
    early_payment = _propose(company, agent, "bank.post_matched_payment", {"bankTransactionId": line})
    done = _decide(company, users["accountant"], confirm)
    assert done.status == "executed" and done.result["decision"] == "confirmed"
    with connect() as db:
        reviewer = db.execute("SELECT reviewer_id FROM reconciliation_decisions WHERE candidate_id=%s",
                              (candidate["id"],)).fetchone()["reviewer_id"]
    assert reviewer == users["accountant"]["id"]  # an approved action runs as the person who approved it

    # Proposed before the match was confirmed: what it would post has changed since, so it is refused.
    with pytest.raises(runner.RunnerRefusal) as changed:
        _decide(company, users["admin"], early_payment)
    assert changed.value.code == "AGENT_ACTION_PLAN_CHANGED" and _events(company, early_payment) == []

    payment = _propose(company, agent, "bank.post_matched_payment", {"bankTransactionId": line})
    preview = payment["proposal"]["journal"]
    assert preview["canPost"] and [(row["code"], row["debit"], row["credit"]) for row in preview["lines"]] == [
        ("2000", "100.00", "0.00"), ("1010", "0.00", "100.00")]
    with pytest.raises(runner.RunnerRefusal) as role:
        _decide(company, users["accountant"], payment)  # posting a payment is a local admin's (the route's rule)
    assert role.value.code == "AGENT_ACTION_ROLE"
    assert _bank_journals(connect, line) == []

    posted = _decide(company, users["admin"], payment)
    assert posted.status == "executed" and not posted.result["idempotent"]
    assert _codes(connect, posted.result["journalId"]) == (DAY, [("2000", "100.00", "0.00"),
                                                                 ("1010", "0.00", "100.00")])
    again = _decide(company, users["admin"], payment)  # the approver's retry returns the stored result
    assert again.already and again.result == posted.result
    assert [(row["status"], row["posted_by"]) for row in _bank_journals(connect, line)] == [
        ("posted", users["admin"]["id"])]
    assert _events(company, payment) == ["approved", "executed"]
    with connect() as db:
        assert all(report.ok for report in ledger.verify_company(db, tenant))


@pytest.mark.parametrize("moment", ["after the runner's check", "after the action's own check"])
def test_an_account_changed_before_the_payment_is_written_is_refused(company, monkeypatch, moment):
    """AG-26: the payable account has no lock, so it can change after the plan was compared. The payment compares its
    plan again after its locks, and the lines it wrote with that plan: the journal nobody saw is not kept."""
    connect, tenant, users, _, _ = company
    line, candidate = proposed_match(company)
    with connect() as db:
        decide_match(db, users["admin"], _decision(candidate, "confirmed"))
    payment = _propose(company, _agent(company), "bank.post_matched_payment", {"bankTransactionId": line})
    target, name = ((runner, "check_plan") if moment == "after the runner's check"
                    else (bank_routes, "_post_matched_payment"))
    original = getattr(target, name)

    def change():
        with connect() as db:
            other = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
                VALUES (%s,'2010','Trade payables','liability') RETURNING id""", (tenant,)).fetchone()["id"]
            db.execute("INSERT INTO erp_posting_accounts(tenant_id,purpose,account_id) VALUES (%s,'payable',%s)",
                       (tenant, other))

    def around(*args):
        if target is runner:
            original(*args)
            return change()
        change()
        return original(*args)
    monkeypatch.setattr(target, name, around)
    outcome = _decide(company, users["admin"], payment)
    assert (outcome.status, outcome.error_code) == ("failed", "HTTP_409")
    assert "journal changed" in outcome.event["detail"]["message"]
    assert _bank_journals(connect, line) == []
    monkeypatch.undo()
    # The allocation still waits for its payment: a new proposal shows the new account, and posts to it.
    again = _propose(company, _agent(company), "bank.post_matched_payment", {"bankTransactionId": line})
    assert len(again["proposal"]["allocations"]) == 1
    posted = _decide(company, users["admin"], again)
    assert _codes(connect, posted.result["journalId"])[1] == [("2010", "100.00", "0.00"), ("1010", "0.00", "100.00")]


def test_a_reversed_payment_is_not_posted_again_by_an_action(company):
    connect, _, users, _, request = company
    agent = _agent(company)
    line, candidate = proposed_match(company)
    posted = request("POST", "/api/bank/reconciliation/decisions", json={
        "candidateId": candidate["id"], "decision": "confirmed", "expectedRevision": candidate["revision"],
        "postPayment": True}).json()["payment"]
    assert request("POST", f"/api/ledger/journals/{posted['journalId']}/reverse", json={}).status_code == 201

    proposal = _propose(company, agent, "bank.post_matched_payment", {"bankTransactionId": line})
    assert proposal["proposal"]["paymentReversedBefore"] is True
    outcome = _decide(company, users["admin"], proposal)
    assert outcome.status == "failed" and outcome.error_code == "HTTP_409"
    assert [row["status"] for row in _bank_journals(connect, line)] == ["reversed"]


def test_a_bank_charge_is_recorded_once_by_the_approver(company):
    connect, tenant, users, accounts, _ = company
    agent = _agent(company)
    fee = insert_bank_line(company, amount="2.50")
    row = _propose(company, agent, "bank.record_charge",
                   {"bankTransactionId": fee, "ledgerAccountId": str(accounts["5000"])})
    assert row["proposal"]["bankLine"]["amount"] == "-2.50" and row["subject_id"] == fee

    done = _decide(company, users["accountant"], row)
    assert done.status == "executed" and done.result["bankTransactionStatus"] == "matched"
    assert _codes(connect, done.result["journalId"]) == (DAY, [("5000", "2.50", "0.00"), ("1010", "0.00", "2.50")])
    again = _decide(company, users["accountant"], row)
    assert again.already and again.result == done.result
    with connect() as db:
        recorded = db.execute("""SELECT count(*) AS n FROM audit_logs WHERE tenant_id=%s
            AND action='bank.expense_recorded'""", (tenant,)).fetchone()["n"]
        poster = db.execute("SELECT posted_by FROM journal_headers WHERE id=%s",
                            (done.result["journalId"],)).fetchone()["posted_by"]
    assert recorded == 1 and poster == users["accountant"]["id"]


def test_a_charge_on_money_in_or_to_an_income_account_fails_and_writes_nothing(company):
    connect, _, users, accounts, _ = company
    agent = _agent(company)
    interest = insert_bank_line(company, amount="4.00", direction="money_in")
    fee = insert_bank_line(company, amount="1.50")
    for line, account in ((interest, accounts["5000"]), (fee, accounts["4000"])):
        row = _propose(company, agent, "bank.record_charge",
                       {"bankTransactionId": line, "ledgerAccountId": str(account)})
        outcome = _decide(company, users["admin"], row)
        assert outcome.status == "failed" and outcome.error_code.startswith("HTTP_4"), outcome.error_code
        with connect() as db:
            state = db.execute("SELECT status,recorded_document_id FROM bank_transactions WHERE id=%s",
                               (line,)).fetchone()
        assert state["recorded_document_id"] is None and state["status"] != "matched"


def test_arguments_are_strict_and_name_no_company(company):
    agent = _agent(company)
    with pytest.raises(runner.RunnerRefusal) as extra:
        _propose(company, agent, "bank.record_charge", {"bankTransactionId": insert_bank_line(company),
                                                        "ledgerAccountId": NO_SUCH_ID, "tenantId": NO_SUCH_ID})
    assert extra.value.code == "AGENT_ACTION_ARGUMENTS"
    row = _propose(company, agent, "bank.confirm_match", {"candidateId": NO_SUCH_ID, "expectedRevision": 1})
    assert row["proposal"] == {"found": False, "candidateId": NO_SUCH_ID}
    assert row["arguments"] == {"candidateId": NO_SUCH_ID, "expectedRevision": 1}
