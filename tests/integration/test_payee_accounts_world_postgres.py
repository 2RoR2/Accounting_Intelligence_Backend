"""FIXES-18E on the seeded UAT companies: from a clean load, the staged bills with new bank details are held.

UAT-01 found them approved and posted with ``accountChanged=false``: no earlier bill had an account on file. Loads co2
and co5 of the UAT world as the hosted demo does (TEST_DATABASE_URL), then submits each staged bill as an upload.
"""
# ruff: noqa: F811  (the fixture is imported, and tests take it as a parameter of the same name)
from __future__ import annotations

import copy
import re
import shutil
import time
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from services.controls import payee_accounts, payee_check
from services.insights import fraud
from tests.integration.test_world_seed_postgres import PASSWORD, fresh_db  # noqa: F401  (a pytest fixture)

pytestmark = pytest.mark.runtime_defaults


class StandIn:
    """Answers for the text model from what the page is known to print. It gives no payment account."""
    name, model = "scripted", "scripted-test-model"

    def __init__(self, doc, supplier):
        self.requests, self.doc, self.supplier = 0, doc, supplier

    def complete_json(self, _system, _user, *, max_tokens=4000):
        doc, self.requests = self.doc, self.requests + 1
        said = lambda value, raw=None: {"value": value, "raw": raw or value}
        money = lambda value: format(Decimal(value).quantize(Decimal("0.01")), "f")
        day = lambda value: said(value, "/".join(reversed(value.split("-"))))
        fields = {"seller_name": said(self.supplier), "document_number": said(doc.number), "document_date": day(doc.issued),
                  "due_date": day(doc.due), "currency": said("MYR", "RM"), "subtotal": said(money(doc.subtotal)),
                  "total_amount": said(money(doc.total)), **({"tax_amount": said(money(doc.tax))} if doc.tax else {})}
        lines = [{"description": line.description, "quantity": format(line.quantity.normalize(), "f"),
                  "unit_price": money(line.unit_price), "line_total": money(line.net)} for line in doc.lines]
        return {"document_type": "invoice", "fields": fields, "line_items": lines}, {
            "provider": self.name, "model": self.model, "local": True, "status": 200, "attempts": 1, "seconds": 0.0,
            "prompt_tokens": None, "completion_tokens": None}


def from_upload_to_approval(connect, books, doc, supplier, tenant, monkeypatch):
    """FIXES-18E2: the staged bill, its account printed in a stranger's name. A person uploads the page, the real reader
    reads it, a person submits it, and an administrator tries to approve it before and after a recorded call."""
    from fastapi.testclient import TestClient

    import main
    from ai.synthetic.world.styles import layout
    from services.admin import world_seed
    from services.admin.demo_company import Api
    from services.extraction.ai import text_llm

    doc = replace(doc, number=doc.number + "9")  # this test captured two bills with the staged number before
    payment = layout.payment

    def in_another_name(sheet, y, view, languages):
        view = copy.copy(view)
        cell = view.fields["supplier_name"]
        view.fields = {**view.fields, "supplier_name": cell.model_copy(update={"printed_text": "Someone Else"})}
        return payment(sheet, y, view, languages)

    monkeypatch.setattr(layout, "payment", in_another_name)
    extension, page = world_seed.rendered_file(doc, books, seed=18, finish="clean")
    model = StandIn(doc, supplier)
    for key, value in {"AI_EXTRACTION": "text", "AI_PREFILL": "verified", "EXTRACTION_ENGINE": "lite"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(text_llm, "configured_providers", lambda *args, **kwargs: [model])
    with connect() as db:
        db.execute("UPDATE vendors SET phone='+60 82 555 010' WHERE tenant_id=%s AND vendor_name=%s", (tenant, supplier))
        people = {role: db.execute("SELECT * FROM users WHERE tenant_id=%s AND role=%s AND status='active' ORDER BY email "
                                   "LIMIT 1", (tenant, role)).fetchone() for role in ("accountant", "local_admin")}
    tokens, _sessions = world_seed.issue_tokens(people)
    run = None
    try:
        with TestClient(main.app, base_url="http://127.0.0.1") as client:
            api = Api(client, tokens)
            document = api.call("accountant", "POST", "/api/documents", params={"kind": "bill", "category": "accounts_payable"},
                                files={"file": (f"bill.{extension}", page, "image/jpeg")}).json()["id"]
            for _ in range(240):
                with connect() as db:
                    job = db.execute("SELECT status FROM pending_jobs WHERE document_id=%s", (document,)).fetchone()
                if job["status"] not in ("pending", "dispatched", "processing"):
                    break
                time.sleep(0.5)
            with connect() as db:
                raw = db.execute("SELECT raw_json FROM raw_extractions WHERE document_id=%s AND is_current",
                                 (document,)).fetchone()["raw_json"]
                run = raw["provenance"]["service_run_id"]
                fields = db.execute("SELECT field_key FROM field_predictions WHERE document_id=%s", (document,)).fetchall()
            assert model.requests == 1 and "payment_account_number" not in {row["field_key"] for row in fields}

            number = fraud.digits_only(doc.pay_to.number)
            shown = api.call("accountant", "GET", f"/api/agents/payee/documents/{document}").json()
            assert (shown["accountCheck"], shown["held"], shown["accountLast4"]) == ("changed", True, number[-4:])
            assert "Someone Else" in {row["value"] for row in shown["flag"]["evidence"]}

            world_seed.settle_findings(api, "accountant", document)  # the bill prints no tax: a person confirms it
            shown = api.call("accountant", "GET", f"/api/agents/payee/documents/{document}").json()
            revision = shown["contentRevision"]
            api.call("accountant", "POST", f"/api/documents/{document}/review",
                     json={"decision": "submitted", "note": "ready", "expectedContentRevision": revision})
            decision = {"decision": "approved", "note": "ok", "expectedContentRevision": revision}
            path = f"/api/documents/{document}/review/decision"
            refused = api.call("local_admin", "POST", path, expected=(409,), json=decision).json()["detail"]
            assert refused["code"] == "PAYEE_ACCOUNT_HELD"

            api.call("accountant", "POST", f"/api/agents/payee/documents/{document}/call-backs", json={
                "numberId": shown["numbers"][0]["id"], "calledAt": datetime.now(UTC).isoformat(),
                "answeredBy": "Synthetic Person, accounts", "result": "confirmed", "expectedContentRevision": revision,
                "accountLast4": number[-4:]})
            api.call("local_admin", "POST", path, json=decision)
        with connect() as db:
            [row] = db.execute("SELECT * FROM payee_accounts WHERE document_id=%s", (document,)).fetchall()
        assert row["account_key"] == payee_accounts.account_key(tenant, row["supplier_key"], number, other_name=True)
    finally:
        if run and re.fullmatch(r"[A-Za-z0-9_-]+", run):
            shutil.rmtree(fraud.ROOT / "runs" / run, ignore_errors=True)  # the reading this test made


@pytest.mark.parametrize("code, item", [("co2", "co2-case-bill-03"), ("co5", "co5-case-bill-01")])
def test_the_staged_bill_with_new_bank_details_is_held_from_a_clean_load(fresh_db, monkeypatch, code, item):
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
    if code == "co5":  # on the same books: loading them takes most of the time
        from_upload_to_approval(connect, books, doc, contact.name, tenant, monkeypatch)
