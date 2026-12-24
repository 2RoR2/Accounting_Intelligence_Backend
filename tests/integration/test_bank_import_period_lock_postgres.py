"""FIXES-18F1 item 1: a bank row whose date is in a completed bank period is refused in plain words, and nothing is kept."""
# ruff: noqa: F811  (imported pytest fixtures)
import json

import pytest

import main  # noqa: F401  (loads the application before the route modules: they import from it)
from tests.integration.test_uat_d5_d7_postgres import company, database, ok  # noqa: F401  (pytest fixtures)

REF, IMPORTS = "LOCKED-1", "/api/bank/imports"
LINE = {"description": "Synthetic payment", "debit": "10.00", "currency": "MYR"}
TABLES = ("bank_imports", "bank_transactions", "reconciliation_candidates", "bank_transaction_anomalies", "audit_logs")


def period(company, *, completed=True):
    connect, tenant, users, _, _ = company
    with connect() as db:
        db.execute("""INSERT INTO bank_reconciliation_periods(tenant_id,bank_account_ref,starts_on,ends_on,opening_balance,
            closing_balance,book_balance) VALUES (%s,%s,'2026-10-01','2026-10-31',0,0,0)""", (tenant, REF))
        if completed:
            complete(db, tenant, users)


def complete(db, tenant, users):
    db.execute("""UPDATE bank_reconciliation_periods SET status='completed',signed_off_by=%s,signed_off_at=now()
        WHERE tenant_id=%s""", (users["admin"]["id"], tenant))


def stored(company):
    connect, tenant, _, _, _ = company
    with connect() as db:
        return {table: db.execute(f"SELECT * FROM {table} WHERE tenant_id=%s ORDER BY 1", (tenant,)).fetchall()
                for table in TABLES}


def upload(request, day):
    return request("POST", IMPORTS, files={"file": ("synthetic.csv", f"Date,Description,Debit,Credit\n{day},Payment,10.00,\n",
                                                    "text/csv")},
                   data={"source_bank_account_ref": REF, "date_format": "iso",
                         "mapping": json.dumps({"posted_date": "Date", "description": "Description", "debit": "Debit",
                                                "credit": "Credit"})})


def refused(response):
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert "completed" in detail and "Reopen" in detail


@pytest.mark.parametrize("way", ["rows", "file"])
def test_a_row_in_a_completed_period_is_refused_and_nothing_is_kept(company, way):
    request = company[4]
    period(company)
    before = stored(company)
    if way == "rows":  # the first row alone would be accepted: it goes too
        refused(request("POST", IMPORTS, json={"sourceBankAccountRef": REF, "rows": [
            {**LINE, "postedDate": "2026-11-02"}, {**LINE, "postedDate": "2026-10-31"}]}))
    else:
        refused(upload(request, "2026-10-31"))
    assert stored(company) == before
    # A date outside the period, and the same date on another account, are still accepted.
    ok(request("POST", IMPORTS, json={"sourceBankAccountRef": REF, "rows": [{**LINE, "postedDate": "2026-11-01"}]}), 201)
    ok(request("POST", IMPORTS, json={"sourceBankAccountRef": "OTHER", "rows": [{**LINE, "postedDate": "2026-10-31"}]}), 201)


@pytest.mark.parametrize("step", ["confirm", "discard", "preview again"])
def test_a_preview_made_before_the_period_was_completed_is_refused_the_same_way(company, step):
    connect, tenant, users, _, request = company
    period(company, completed=False)
    preview = ok(upload(request, "2026-10-31"), 201)
    with connect() as db:
        complete(db, tenant, users)
    before = stored(company)
    refused(upload(request, "2026-10-31") if step == "preview again"
            else request("POST", f"/api/bank-imports/{preview['importId']}/{step}"))
    assert stored(company) == before
