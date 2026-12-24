"""FIXES-17A1 item 2: a bill whose journal was reversed is not offered as a match, and no lane confirms one, until the
bill is posted again. One rule (``services/bank/payable.py``) for people's screens and for the lanes' facts. A sales
invoice and the money that comes in for it follow the same rule, so every test runs in both directions.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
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
