"""AG-26, commit 1: the daily caps and the two-person amount of the posting lanes (docs/specs/AG-26.md).

The books, the three test lanes and the helpers are AG-42's (``test_agent_posting_postgres.py``); no shipped lane is
switched on. An earlier decision of the day is a row of the agent log, since a decision counts before it has run.
Synthetic data.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import copy
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from services.agents import policy, policy_store, runner
from tests.integration.test_agent_posting_postgres import (  # noqa: F401  (pytest fixtures)
    BILL,
    CHARGE,
    LANE,
    LEDGER_ACTIONS,
    PAYMENT,
    a_bill,
    a_charge,
    books,
    company,
    database,
    events,
    journals,
    logged,
    propose,
    run,
    subject,
    switch_live,
)

pytestmark = pytest.mark.runtime_defaults


def settings(books, **changes):
    """Save the company's figures and confirm the lanes at them."""
    with books.connect() as db:
        policy_store.save_settings(db, books.owner, books.tenant, changes)
    for lane in LANE.values():
        switch_live(books, lane)


def spent(books, kind, amount, **changes):
    """An earlier decision of today, in the lane for ``kind``, for ``amount``."""
    proposal = {"bankLine": {"amount": amount}} if kind != BILL else {
        "documentId": "x", "journalDate": "2026-08-12",
        "lines": [{"accountId": "x", "debit": amount, "credit": "0.00"},
                  {"accountId": "y", "debit": "0.00", "credit": amount}]}
    row = {"subject_id": "11111111-1111-4111-8111-111111111111", "proposal": proposal, **changes}
    return logged(books, kind, row.pop("subject_id"), **row)


def used(books):
    with books.connect() as db:
        return policy_store.usage(db, books.tenant)


def refused(books, row, why):
    before = len(journals(books))
    with pytest.raises(runner.RunnerRefusal) as stopped:
        run(books, row)
    assert (stopped.value.code, stopped.value.why) == ("AGENT_ACTION_DAILY_CAP", why)
    assert len(journals(books)) == before and events(books, row) == []


def two_people(books, amount, note="synthetic"):
    with books.connect() as db:
        policy_store.set_two_people(db, books.owner, books.tenant, amount, note)


# ------------------------------------------------------------------------------------------------ one value total

def test_the_posting_lanes_share_one_value_total(books):
    settings(books, dailyCapValue="1000.00")
    charge = propose(books, CHARGE, a_charge(books, "100.00"))
    spent(books, BILL, "600.00")
    spent(books, PAYMENT, "300.00")
    assert used(books)["*posted"] == {"items": 3, "value": Decimal("1000.00")}
    later = propose(books, CHARGE, a_charge(books, "0.01"))
    refused(books, later, "daily_value")  # one sen over what the lanes have used together
    assert run(books, charge).status == "executed"  # decided first, so it is counted beside nothing


def test_a_posting_that_just_fits_the_shared_total_runs(books):
    settings(books, dailyCapValue="1000.00")
    spent(books, BILL, "600.00")
    spent(books, PAYMENT, "300.00")
    assert run(books, propose(books, CHARGE, a_charge(books, "100.00"))).status == "executed"


def test_the_items_stay_per_lane(books):
    spent(books, BILL, "1.00")
    spent(books, PAYMENT, "1.00")
    first, second, third = (propose(books, CHARGE, a_charge(books, amount)) for amount in ("1.00", "2.00", "3.00"))
    settings(books, dailyCapItems=2)
    assert [run(books, row).status for row in (first, second)] == ["executed", "executed"]
    refused(books, third, "daily_items")


@pytest.mark.parametrize("changes", [{"mode": "shadow"}, {"tier": "tier3"}, {"tier": "tier1", "effect_class": "status"}],
                         ids=["shadow", "tier 3", "status"])
def test_only_live_postings_of_tier_2_use_the_total(books, changes):
    spent(books, BILL, "600.00", **changes)
    assert used(books)["*posted"] == {"items": 0, "value": Decimal("0.00")}


def test_another_companys_postings_do_not_count(books):
    spent(books, BILL, "600.00")
    with books.connect() as db:
        other = policy_store.usage(db, books.users["outsider"]["tenant_id"])
    assert other["*posted"] == {"items": 0, "value": Decimal("0.00")}


# ------------------------------------------------------------------------------------------------ the lane's own action

def test_a_lane_counts_only_its_own_action(books):
    """AG-16 writes three rows of one bill under one lane: the bill is one item and one value."""
    spent(books, BILL, "128.40")
    for action in ("document.submit_for_review", "document.approve_under_policy"):
        spent(books, BILL, "999.00", action=action, effect_class="status", proposal=None)
    assert used(books)[LANE[BILL]] == {"items": 1, "value": Decimal("128.40")}


def test_a_lane_that_is_no_longer_registered_still_counts(books):
    spent(books, BILL, "128.40", lane="bill.retired")
    assert used(books)["bill.retired"] == {"items": 1, "value": Decimal("128.40")}


def test_a_row_whose_action_is_not_its_lanes_own_is_refused(books):
    row = spent(books, BILL, "1.00", lane=LANE[CHARGE])
    with books.connect() as db:
        assert policy_store.cap_reached(db, books.tenant, row) == "lane_action"


# ------------------------------------------------------------------------------------------------ the amount of a bill

def line(debit="0.00", credit="0.00"):
    return {"accountId": "x", "debit": debit, "credit": credit}


@pytest.mark.parametrize("lines", [
    None, [], "128.40", {"debit": "128.40"}, ["128.40"], [{"accountId": "x", "debit": "128.40"}],
    [line("128.40"), line(credit="128.4")], [line("-128.40"), line(credit="128.40")],
    [line("1,128.40"), line(credit="1128.40")], [line(""), line(credit="128.40")],
], ids=["missing", "empty", "text", "object", "texts", "no credit", "one decimal", "sign", "separator", "blank"])
def test_malformed_lines_give_no_amount(books, lines):
    spent(books, BILL, "0.00", proposal={"documentId": "x", "journalDate": "2026-08-12", "lines": lines})
    assert used(books)[LANE[BILL]] == {"items": 1, "value": Decimal("0.00")}


def test_the_debits_of_a_bill_are_its_amount(books):
    row = propose(books, BILL, a_bill(books))
    debits = sum(Decimal(item["debit"]) for item in row["proposal"]["lines"])
    assert debits > 0 and used(books)[LANE[BILL]] == {"items": 1, "value": debits}


def test_the_lines_of_another_action_are_not_an_amount(books):
    spent(books, CHARGE, "3.20", proposal={"bankLine": {"amount": "3.20"}, "lines": [line("500.00")]})
    assert used(books)[LANE[CHARGE]] == {"items": 1, "value": Decimal("3.20")}


# ------------------------------------------------------------------------------------------------ the stored plan

def smaller(action, proposal):
    """The same proposal with a smaller amount, as only a fault in our own code could store it."""
    changed = copy.deepcopy(proposal)
    if action == BILL:
        for item in changed["lines"]:
            item.update({key: "0.01" for key in ("debit", "credit") if item[key] != "0.00"})
    else:
        changed["bankLine"]["amount"] = "0.01"
    return changed


@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_an_amount_that_does_not_belong_to_the_plan_hash_is_refused(books, action):
    honest = propose(books, action, subject(books, action))
    row = logged(books, action, honest["subject_id"], plan_hash=honest["plan_hash"],
                 proposal=smaller(action, honest["proposal"]))
    refused(books, row, "stored_plan")
    assert run(books, honest).status == "executed"  # the control: the row the runner stored passes


@pytest.mark.parametrize("proposal", [None, {}, [], {"lines": [{}], "journalDate": "soon"}])
@pytest.mark.parametrize("action", LEDGER_ACTIONS)
def test_a_posting_without_a_readable_plan_is_refused(books, action, proposal):
    row = logged(books, action, "11111111-1111-4111-8111-111111111111", plan_hash="0" * 64, proposal=proposal)
    with books.connect() as db:
        assert policy_store.cap_reached(db, books.tenant, row) == "stored_plan"


# ------------------------------------------------------------------------------------------------ the two-person amount

@pytest.mark.parametrize(("limit", "fits"), [("3.19", False), ("3.20", False), ("3.21", True)])
def test_a_two_person_amount_saved_after_the_decision_is_read_at_the_run(books, limit, fits):
    row = propose(books, CHARGE, a_charge(books, "3.20"))
    assert row["tier"] == "tier2"
    two_people(books, limit)
    if fits:
        assert run(books, row).status == "executed"
    else:
        refused(books, row, "two_people")


def test_the_two_person_amount_waits_for_a_posting_that_decides_and_runs_at_once(books):
    """The payment lane decides and posts in one transaction: the saved amount comes wholly before or after it."""
    line_id = a_charge(books, "3.20")
    with books.connect() as running:
        policy_store.share_stops(running, books.tenant)
        policy_store.share_policy(running, books.tenant)
        row = runner.propose(running, books.agents["bank"], CHARGE, {
            "bankTransactionId": line_id, "ledgerAccountId": str(books.accounts["5000"])})
        with books.connect() as saving:
            saving.execute("SET lock_timeout = '300ms'")
            with pytest.raises(psycopg.errors.LockNotAvailable):
                policy_store.set_two_people(saving, books.owner, books.tenant, "1.00", "synthetic")
        assert runner.execute_as_agent(running, books.agents["bank"], row["id"]).status == "executed"
    two_people(books, "1.00")
    after = propose(books, CHARGE, a_charge(books, "3.20"))
    assert (after["tier"], after["reasons"]) == ("tier3", [policy.CEILING_TWO_PEOPLE])


def test_the_plan_of_a_bill_is_hashed_in_a_process_that_has_not_loaded_the_application():
    """The posting code imports from ``main``, so loading it first is this function's own job."""
    code = ("from services.agents.policy_store import _stored_plan_hash as h; "
            "print(h('document.post_bill', {'journalDate': '2026-08-12', 'lines': []}))")
    env = {**os.environ, "DATABASE_URL": "postgresql://postgres@127.0.0.1:1/never_connected"}
    found = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[2], env=env,
                           capture_output=True, text=True, timeout=120, check=False)
    assert found.returncode == 0, found.stderr[-2000:]
    assert len(found.stdout.strip().splitlines()[-1]) == 64


@pytest.mark.parametrize("figure", ["abc", "", None, "1e3", [], "NaN"])
def test_a_figure_that_is_not_an_amount_never_raises(figure):
    lines = [{"accountId": "x", "debit": figure, "credit": "0.00"}]
    found = policy_store._stored_plan_hash("document.post_bill", {"journalDate": "2026-08-12", "lines": lines})
    assert found is None or len(found) == 64
