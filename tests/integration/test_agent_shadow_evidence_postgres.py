"""AG-26, commit 2: a lane in shadow collects evidence, and old open proposals do not hold it up (docs/specs/AG-26.md).

The company is the D5-D7 one. The bills and the ``bill.prepare`` lane are those of
``test_agent_bill_prepare_postgres.py``; the bank lines and the people's decisions those of
``test_agent_outcomes_postgres.py``. A lane is in shadow only inside a test. Synthetic data.
"""
# ruff: noqa: F811  (the fixtures are imported, and tests take them as parameters of the same name)
from __future__ import annotations

import pytest

from services.agents import ledger, policy_store
from services.agents.jobs import outcomes
from services.agents.lanes import bill_prepare
from services.agents.playbooks import bills
from tests.integration import test_agent_bill_prepare_postgres as prepare
from tests.integration import test_agent_outcomes_postgres as seen
from tests.integration.test_agent_bill_prepare_postgres import (  # noqa: F401  (pytest fixtures)
    books,
    company,
    database,
)
from tests.integration.test_agent_outcomes_postgres import world  # noqa: F401  (pytest fixture)
from tests.integration.test_uat_d5_d7_postgres import ok

pytestmark = pytest.mark.runtime_defaults


def _set_lane(books, mode):
    with books["connect"]() as db:
        policy_store.set_lane(db, books["admin_user"], books["tenant"], bill_prepare.NAME, mode)


def _lanes(world):
    report = ok(world.request("GET", seen.REPORT, "accountant"))
    return {item["lane"]: item for item in report["live"]["lanes"]}


# ------------------------------------------------------------------------------------------------ the lane in shadow

def test_switching_a_lane_to_shadow_stores_the_readers_in_use(books):
    prepare._bill(books)
    _set_lane(books, "shadow")
    with books["connect"]() as db:
        entry = policy_store.snapshot(db, books["tenant"])["lanes"][bill_prepare.NAME]
    assert (entry["mode"], entry["owner"], entry["confirmed"]) == ("shadow", None, None)
    assert entry["readers"] == [prepare.READER]
    _set_lane(books, "off")
    with books["connect"]() as db:
        assert policy_store.snapshot(db, books["tenant"])["lanes"][bill_prepare.NAME]["readers"] is None


def test_a_bill_whose_only_failure_is_the_mode_counts_for_the_lane_once_decided(books, world):
    prepare._bill(books)
    _set_lane(books, "shadow")
    document, revision = prepare._bill(books)
    prepare._propose(books, document, revision)
    row = prepare._not_prepared(books, document)  # nothing live was stored and nothing ran
    submit = row["proposal"]["steps"][0]
    assert (submit["tier"], submit["lane"]) == ("tier3", None)
    assert f"shadow:{bill_prepare.NAME}" in submit["reasons"], submit["reasons"]
    with world.connect() as db:
        seen._journal(db, world, document, world.users["admin"]["id"])
    seen._run(world)
    (event,) = seen._events(world)
    assert event["detail"]["wouldBeAutomatic"] is True and event["detail"]["lanes"] == {bill_prepare.NAME: "tier1"}
    assert _lanes(world)[bill_prepare.NAME]["decided"] == 1


def test_a_bill_that_fails_a_fact_as_well_is_no_evidence_for_the_lane(books, world):
    prepare._bill(books)
    _set_lane(books, "shadow")
    document, revision = prepare._bill(books, evidence=False)
    prepare._propose(books, document, revision)
    submit = prepare._rows(books, document)[bills.ACTION]["proposal"]["steps"][0]
    assert f"shadow:{bill_prepare.NAME}" not in submit["reasons"]
    with world.connect() as db:
        seen._journal(db, world, document, world.users["admin"]["id"])
    seen._run(world)
    (event,) = seen._events(world)
    assert event["detail"]["wouldBeAutomatic"] is False and event["detail"]["lanes"] == {}
    assert _lanes(world)[bill_prepare.NAME]["decided"] == 0


def test_a_match_counts_for_the_match_lane_in_shadow(world):
    record = seen._record(world, "210.00", "Synthetic Freight Sdn Bhd", seen._vendor(world, "Synthetic Freight Sdn Bhd"))
    line = seen._bank_line(world, "210.00")
    with world.connect() as db:
        ledger.append_action(db, world.agents["bank"], action=outcomes.BANK_ACTION, effect_class="status", tier="tier3",
                             mode="shadow", subject=("bank_transaction", line), proposal={"match": {"recordId": record}},
                             reasons=["lane:bank.match.reference", "failed:lane_on:shadow", "shadow:bank.match.reference"])
    seen._confirm(world, line, record)
    seen._run(world)
    found = _lanes(world)["bank.match.reference"]
    assert (found["decided"], found["agreed"], found["wouldBeAutomaticErrors"]) == (1, 1, 0)


# ------------------------------------------------------------------------------------------------ old open proposals

def _open_and_decided(world):
    """Three open proposals of each agent, then one decided in every way a rule knows. Returns the decided ids."""
    vendor = seen._vendor(world, "Synthetic Supply Sdn Bhd")

    def bill():
        with world.connect() as db:
            document = seen._document_of(db, seen.insert_record(db, world.users, supplier_name="Synthetic Supply Sdn Bhd",
                                                                vendor_id=vendor))
        return document, seen._propose_bill(world, document, vendor=vendor)

    def line(amount):
        found = seen._bank_line(world, amount)
        return found, seen._propose_line(world, found)
    for number in range(3):
        bill()
        line(f"{number + 1}.10")
    posted, aside = bill(), bill()
    with world.connect() as db:
        seen._journal(db, world, posted[0], world.users["admin"]["id"])
    seen._set_aside(world, aside[0])
    matched, coded, recorded, ignored, paid = (line(amount) for amount in ("210.00", "5.00", "6.00", "7.00", "8.00"))
    seen._confirm(world, matched[0], seen._record(world, "210.00", "Synthetic Supply Sdn Bhd", vendor))
    account = str(world.accounts["5000"])
    ok(world.request("POST", f"/api/bank/transactions/{recorded[0]}/record-expense", json={"ledgerAccountId": account}),
       201)
    with world.connect() as db:
        coding = db.execute("""INSERT INTO coa_accounts(tenant_id,code,name,account_class)
            VALUES (%s,'5000','Bank fees','expense') RETURNING id""", (world.tenant,)).fetchone()["id"]
        db.execute("""INSERT INTO bank_coding_decisions(tenant_id,bank_transaction_id,account_id,user_id,decision,
            reason) VALUES (%s,%s,%s,%s,'manual','synthetic')""", (world.tenant, coded[0], coding, world.users["admin"]["id"]))
        db.execute("UPDATE bank_transactions SET status='ignored' WHERE id=%s", (ignored[0],))
        settlement = db.execute("""INSERT INTO settlements(tenant_id,settlement_ref,source_type,source_id,direction,
            settlement_date,amount,currency,created_by) VALUES (%s,'AG26-1','bank_import',%s,'money_out',%s,'8.00','MYR',%s)
            RETURNING id""", (world.tenant, paid[0], seen.DAY, world.users["admin"]["id"])).fetchone()["id"]
        db.execute("""INSERT INTO settlement_allocations(tenant_id,settlement_id,record_id,amount,status,created_by)
            VALUES (%s,%s,%s,'8.00','active',%s)""",
                   (world.tenant, settlement, seen.insert_record(db, world.users, total="8.00"),
                    world.users["admin"]["id"]))
    return {found[1] for found in (posted, aside, matched, coded, recorded, ignored, paid)}


def test_decided_proposals_are_not_held_up_by_older_open_ones(world):
    decided = _open_and_decided(world)
    recorded = []
    for _night in range(4):  # a limit of 2 a night, with 6 older proposals nobody has decided
        with world.connect() as db:
            recorded.append(outcomes.record(db, world.tenant, limit=2)["recorded"])
    assert recorded == [2, 2, 2, 1]
    assert {str(event["action_id"]) for event in seen._events(world)} == decided


def test_the_sql_condition_and_the_rule_agree_on_what_is_decided(world):
    decided = _open_and_decided(world)
    with world.connect() as db:
        rows = db.execute(f"""SELECT a.*, {outcomes.DECIDED_SQL} AS decided FROM agent_actions a WHERE a.tenant_id=%s""",
                          (world.tenant,)).fetchall()
        assert {str(row["id"]) for row in rows if row["decided"]} == decided
        for row in rows:
            found = outcomes.RULES[row["action"]](db, world.tenant, row)
            assert (found is not None) is row["decided"], row["action"]
