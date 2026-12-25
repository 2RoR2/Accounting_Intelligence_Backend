"""FIXES-18F1 item 4: a company records a payment first and imports the statement later. The bill the payment settled is
not offered to the bank line that prints its number; the payment voucher is. One rule (``services/bank/payable.py``) for
people's screens and for the match lanes. When the voucher is voided the bill is owed again, and it is offered again.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures. Synthetic data.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
from types import SimpleNamespace

import pytest

from services.agents.playbooks import bank as playbook
from services.agents.principals import ensure_agent_users
from tests.integration.test_agent_bank_match_postgres import (  # noqa: F401  (agents_on is a pytest fixture)
    _import,
    _rows,
    _switch_on,
    agents_on,
)
from tests.integration.test_bank_shadow_postgres import _line
from tests.integration.test_reversed_bill_match_postgres import (
    EVERYWHERE,
    NOWHERE,
    NUMBER,
    offered,
)
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    BANK,
    DAY,
    company,
    database,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
VOUCHERS = "/api/erp/documents/purchase-payment"


@pytest.fixture
def world(company):
    """One approved bill of RM 500.00, and a way to import the statement line that prints its number."""
    connect, tenant, users, _accounts, call = company
    with connect() as db:
        ensure_agent_users(db, tenant)
        vendor = db.execute("INSERT INTO vendors(tenant_id,vendor_name) VALUES (%s,'Alpha Timber') RETURNING id",
                            (tenant,)).fetchone()["id"]
        record = insert_record(db, users, total="500.00", reference=NUMBER, supplier_name="Alpha Timber",
                               vendor_id=vendor, category="accounts_payable")
        bank = db.execute("SELECT id FROM erp_catalog_entries WHERE tenant_id=%s AND kind='bank-account' AND code='OPS'",
                          (tenant,)).fetchone()["id"]
    return SimpleNamespace(connect=connect, tenant=tenant, users=users, request=call, record=record, vendor=vendor,
                           bank=bank, line=None, company=company)


def pay(world, amount="500.00"):
    return ok(world.request("POST", VOUCHERS, json={
        "contactId": str(world.vendor), "documentDate": str(DAY), "amount": amount, "bankAccountId": str(world.bank),
        "referenceNo": NUMBER, "status": "ready",
        "allocations": [{"targetId": str(world.record), "source": "scanned", "amount": amount}]}), 201)["id"]


def statement(world):
    with world.connect() as db:
        batch = _import(db, world.tenant, world.users["admin"])
        world.line = _line(db, world.tenant, batch, 1, "500.00", "IBG PAYMENT ALPHA TIMBER", reference=NUMBER,
                           direction="money_out")


@pytest.mark.parametrize("stored", [False, True], ids=["statement after the payment", "candidate stored before"])
def test_a_settled_bill_is_not_offered_and_its_voucher_is(world, stored):
    if stored:
        statement(world)
        assert offered(world) == EVERYWHERE
    voucher = pay(world)
    if not stored:
        statement(world)
    assert offered(world) == NOWHERE
    found = ok(world.request("GET", f"{BANK}/{world.line}/recorded-documents", "accountant"))
    assert [(row["documentId"], row["problem"]) for row in found] == [(voucher, None)]

    ok(world.request("POST", f"{VOUCHERS}/{voucher}/transition", json={"status": "void", "reason": "SAMPLE void"}))
    assert offered(world) == EVERYWHERE  # the bill is owed again


def test_a_bill_paid_in_part_is_still_found_by_a_search(world):
    pay(world, "200.00")
    statement(world)
    found = ok(world.request("GET", f"{BANK}/{world.line}/match-search", params={"q": NUMBER}))
    assert [(row["recordId"], row["remainingAmount"]) for row in found] == [(str(world.record), "300.00")]


def test_the_reference_lane_does_not_pick_a_settled_bill(world, agents_on):
    statement(world)
    ok(world.request("GET", f"{BANK}/{world.line}"))  # the rules' candidate is stored while the bill is owed
    pay(world)
    _switch_on(world.company)
    assert playbook.process(world.tenant, connect=world.connect)["confirmed"] == 0
    proposal, = _rows(world.connect, world.tenant, "shadow")
    assert proposal["proposal"]["match"] is None
