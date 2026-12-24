"""FIXES-18E on the seeded UAT companies: from a clean load, the staged bills with new bank details are held.

UAT-01 found them approved and posted with ``accountChanged=false``: no earlier bill had an account on file. Loads co2
and co5 of the UAT world as the hosted demo does (TEST_DATABASE_URL), then submits each staged bill as an upload.
"""
# ruff: noqa: F811  (the fixture is imported, and tests take it as a parameter of the same name)
from __future__ import annotations

import pytest

from services.controls import payee_accounts, payee_check
from services.insights import fraud
from tests.integration.test_world_seed_postgres import PASSWORD, fresh_db  # noqa: F401  (a pytest fixture)

pytestmark = pytest.mark.runtime_defaults


@pytest.mark.parametrize("code, item", [("co2", "co2-case-bill-03"), ("co5", "co5-case-bill-01")])
def test_the_staged_bill_with_new_bank_details_is_held_from_a_clean_load(fresh_db, code, item):
    from services.admin import world_seed
    from services.admin.company_seed import capture_document

    connect, folder = fresh_db
    world, book, chosen = world_seed.build("uat", codes=[code])
    books = chosen[0]
    roster = world_seed.read_roster(world_seed.EXAMPLE_ROSTER)
    assert world_seed.apply(world, book, chosen, roster, folder / "out", local=True, password=PASSWORD) == 0
    doc = next(staged for staged in world_seed.upload_items(book, books)[0] if staged.item_id == item)
    contact = next(found for found in books.contacts if found.slot == doc.contact)
    with connect() as db:
        tenant = world_seed.find_company(db, books)["id"]
        uploader = db.execute("SELECT * FROM users WHERE tenant_id=%s AND role='local_admin' LIMIT 1", (tenant,)).fetchone()
        stored = db.execute("SELECT count(*) AS n FROM payee_accounts WHERE tenant_id=%s AND source='field'",
                            (tenant,)).fetchone()["n"]
    labelled = [d for _entry, d in world_seed.received_entries(books, book) if d.pay_to]
    assert stored == len(labelled) > 0  # one for each label that names an account, and none invented

    def upload(number):
        values, number_field = world_seed.document_values(books, doc, contact)
        source = folder / "staged.pdf"
        source.write_bytes(b"%PDF-1.4 SAMPLE " + number.encode())
        document = capture_document(connect, uploader, {**values, "payment_account_number": number}, number_field, source,
                                    kind="invoice", description="SAMPLE", subtotal=str(doc.subtotal), mode="world_fixture",
                                    extra={"world_item": item})
        with connect() as db:
            row = db.execute("SELECT * FROM documents WHERE id=%s", (document,)).fetchone()
            return payee_check.document_state(db, tenant, row), payee_check.compare(db, tenant, document).answer

    state, answer = upload(doc.pay_to.number)
    assert (answer, state["checked"], state["accountChanged"], state["held"]) == (payee_accounts.CHANGED, True, True, True)
    assert state["accountLast4"] == fraud.digits_only(doc.pay_to.number)[-4:]
    earlier = [d for d in labelled if d.contact == doc.contact]
    assert upload(earlier[-1].pay_to.number)[1] == payee_accounts.SAME
