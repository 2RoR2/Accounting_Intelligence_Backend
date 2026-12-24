"""FIXES-17A1 item 4: a bank charge posts exactly the journal that was approved, or nothing.

The stored plan showed only the line and the expense account. The bank side was worked out when it ran, so a charge
approved for one bank account could post to another. Runs against a disposable loopback PostgreSQL (TEST_DATABASE_URL).
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import dataclasses

import pytest

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from services.agents import runner
from services.agents.actions import bank as actions
from services.routes.bank import routes as bank
from tests.integration.test_bank_actions_postgres import (
    BANK_ONLY,
    _agent,
    _events,
    _propose,
)
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    company,
    database,
    insert_bank_line,
)

pytestmark = pytest.mark.runtime_defaults
CHARGE = "bank.record_charge"


@pytest.fixture
def charge(company):
    """A proposed charge of 3.20 to 5000, on a statement whose bank account is 1010; and another cash account, 1020."""
    connect, tenant, _, accounts, _ = company
    with connect() as db:
        accounts["1020"] = db.execute("""INSERT INTO ledger_accounts(tenant_id,code,name,account_type)
            VALUES (%s,'1020','Second bank','asset') RETURNING id""", (tenant,)).fetchone()["id"]
    line = insert_bank_line(company, amount="3.20")
    return _propose(company, _agent(company), CHARGE,
                    {"bankTransactionId": line, "ledgerAccountId": str(accounts["5000"])})


def move_bank_account(company):
    """Someone links the statement's bank account to another ledger account."""
    connect, tenant, _, accounts, _ = company
    with connect() as db:
        db.execute("UPDATE erp_catalog_entries SET ledger_account_id=%s WHERE tenant_id=%s AND kind='bank-account'",
                   (accounts["1020"], tenant))


def approve(company, proposal):
    connect, _, users, _, _ = company
    with connect() as db:
        return runner.decide(db, users["admin"], proposal["id"], "approved", None, registry=BANK_ONLY)


def written(company):
    connect, tenant, *_ = company
    with connect() as db:
        return [(row["code"], str(row["debit"]), str(row["credit"])) for row in db.execute("""
            SELECT a.code,l.debit,l.credit FROM journal_lines l JOIN ledger_accounts a ON a.id=l.account_id
            WHERE l.tenant_id=%s ORDER BY l.line_number""", (tenant,)).fetchall()]


def documents(company):
    connect, tenant, *_ = company
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM erp_document_headers WHERE tenant_id=%s", (tenant,)).fetchone()["n"]


def test_the_plan_shows_both_sides_and_that_journal_is_posted(company, charge):
    journal = charge["proposal"]["journal"]
    assert journal["canPost"] is True and journal["periodCode"] == "2026-08"
    assert [(line["code"], line["debit"], line["credit"]) for line in journal["lines"]] == [
        ("5000", "3.20", "0.00"), ("1010", "0.00", "3.20")]
    assert approve(company, charge).status == "executed"
    assert written(company) == [("5000", "3.20", "0.00"), ("1010", "0.00", "3.20")]


def test_a_bank_account_moved_after_the_proposal_posts_nothing(company, charge):
    move_bank_account(company)
    with pytest.raises(runner.RunnerRefusal) as refused:
        approve(company, charge)
    assert refused.value.status == 409
    assert (written(company), documents(company)) == ([], 0)


def test_a_bank_account_moved_after_the_runner_compared_the_plan_posts_nothing(company, charge, monkeypatch):
    """Between the runner's check and the action's own: the action compares the plan again under its locks."""
    real = actions.record_charge
    late = BANK_ONLY.actions[CHARGE]

    def run(*args):
        args[0].execute("UPDATE erp_catalog_entries SET ledger_account_id=%s WHERE tenant_id=%s AND kind='bank-account'",
                        (company[3]["1020"], company[1]))
        return real(*args)

    monkeypatch.setitem(BANK_ONLY.actions, CHARGE, dataclasses.replace(late, run=run))
    outcome = approve(company, charge)
    assert (outcome.status, outcome.error_code) == ("failed", "HTTP_409")
    assert (written(company), documents(company)) == ([], 0)
    assert _events(company, charge) == ["approved", "failed"]


def test_a_journal_that_differs_from_the_plan_is_undone(company, charge, monkeypatch):
    """The written lines are compared too, so a change after the last check cannot post either."""
    real = bank.record_expense

    def moved(db, *args, **kwargs):
        db.execute("UPDATE erp_catalog_entries SET ledger_account_id=%s WHERE tenant_id=%s AND kind='bank-account'",
                   (company[3]["1020"], company[1]))
        return real(db, *args, **kwargs)

    monkeypatch.setattr(bank, "record_expense", moved)
    outcome = approve(company, charge)
    assert (outcome.status, outcome.error_code) == ("failed", "HTTP_409")
    assert (written(company), documents(company)) == ([], 0)
