"""FIXES-17A1 item 1: the posting routes for approved records refuse a document that is not in ringgit.

The books are in MYR and nothing converts, so a USD 100 bill posted here became RM 100. The scanned and typed document
routes and the posting preview already refused it. Runs against a disposable loopback PostgreSQL (TEST_DATABASE_URL).
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import pytest

from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    company,
    database,
    insert_record,
    ok,
)

pytestmark = pytest.mark.runtime_defaults
REFUSED = "Posting supports MYR only; foreign-currency conversion is not configured."
ROUTES = {
    "from-supplier-bill": ("accounts_payable", {"expenseAccountId": "5000", "payableAccountId": "2000"}),
    "from-customer-invoice": ("accounts_receivable", {"receivableAccountId": "1140", "revenueAccountId": "4000"}),
    "from-adjustment": ("accounts_payable", {"debitAccountId": "2000", "creditAccountId": "5000"}),
}


def _post(company, route, currency):
    connect, tenant, users, accounts, request = company
    category, chosen = ROUTES[route]
    with connect() as db:
        record = insert_record(db, users, category=category)
        db.execute("SET LOCAL session_replication_role=replica")  # approved records are immutable: test data only
        db.execute("UPDATE standardised_records SET currency=%s WHERE id=%s", (currency, record))
        db.execute("SET LOCAL session_replication_role=origin")
        period = db.execute("SELECT id FROM accounting_periods WHERE tenant_id=%s AND status='open'",
                            (tenant,)).fetchone()["id"]
    body = {"periodId": str(period), "journalDate": "2026-08-12",
            **{key: str(accounts[code]) for key, code in chosen.items()}}
    if route == "from-adjustment":
        body.update(adjustmentKind="credit_note", amount="10.00", description="SAMPLE adjustment")
    return request("POST", f"/api/ledger/journals/{route}/{record}", json=body)


def _journals(company):
    connect, tenant, *_ = company
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM journal_headers WHERE tenant_id=%s", (tenant,)).fetchone()["n"]


@pytest.mark.parametrize("currency", ["USD", "SGD", ""])
@pytest.mark.parametrize("route", sorted(ROUTES))
def test_a_record_not_in_ringgit_is_refused_and_nothing_is_written(company, route, currency):
    response = _post(company, route, currency)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == REFUSED
    assert _journals(company) == 0


@pytest.mark.parametrize("currency", ["MYR", "myr"])
@pytest.mark.parametrize("route", ["from-adjustment", "from-supplier-bill"])  # a captured sale never posts there
def test_a_record_in_ringgit_still_posts(company, route, currency):
    assert ok(_post(company, route, currency), 201)["status"] == "posted"
    assert _journals(company) == 1
