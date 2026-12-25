"""FIXES-18F1 item 7: a header amount the books cannot hold exactly is refused when it is typed, and one that is
already stored is shown as needing correction instead of closing the review page.

Runs against a disposable loopback PostgreSQL database (TEST_DATABASE_URL), with the D5-D7 fixtures.
"""
# ruff: noqa: F811  (the D5-D7 fixtures are imported, and tests take them as parameters of the same name)
import pytest

import main  # noqa: F401  (first: the routes import it)
from services.routes.documents.routes import CORRECTABLE_MONEY_FIELDS
from tests.integration.test_uat_d5_d7_postgres import (  # noqa: F401  (pytest fixtures)
    company,
    database,
    ok,
    review_document,
)

pytestmark = pytest.mark.runtime_defaults


def patch(company, document, key, value):
    connect, _, _, _, request = company
    with connect() as db:
        revision = db.execute("SELECT content_revision FROM documents WHERE id=%s", (document,)).fetchone()["content_revision"]
    return request("PATCH", f"/api/documents/{document}/extraction/{key}", "accountant",
                   json={"value": value, "expectedContentRevision": revision})


def extraction(company, document):
    body = ok(company[4]("GET", f"/api/documents/{document}/extraction", "accountant"))
    return {field["key"]: field for field in body["fields"]}


def store(company, document, key, value):
    """A value saved before the check existed: written past the route, as a person's correction."""
    connect, _, users, _, _ = company
    with connect() as db:
        changed = db.execute("""UPDATE field_predictions fp SET current_value=%s,corrected_by=%s,corrected_at=now()
            FROM raw_extractions re WHERE re.id=fp.extraction_id AND re.is_current AND fp.document_id=%s
              AND fp.field_key=%s""", (value, users["accountant"]["id"], document, key)).rowcount
        assert changed == 1


def test_a_total_with_four_decimals_is_refused_and_the_page_still_opens(company):
    document = review_document(company)["documentId"]
    before = extraction(company, document)["total"]["value"]
    refused = patch(company, document, "total", "757.7165")
    assert refused.status_code == 422 and refused.json()["detail"] == "Use at most two decimals for RM."
    assert extraction(company, document)["total"]["value"] == before
    ok(patch(company, document, "total", "757.71"))
    assert extraction(company, document)["total"]["value"] == "757.71"


def test_every_header_amount_follows_the_rule(company):
    document = review_document(company)["documentId"]
    for key in sorted(CORRECTABLE_MONEY_FIELDS):
        refused = patch(company, document, key, "-0.005")
        assert (key, refused.status_code, refused.json()["detail"]) == (key, 422, "Use at most two decimals for RM.")
    large = patch(company, document, "total", "1000000000000.00")
    assert large.status_code == 422 and "too large" in large.json()["detail"]


def test_the_currency_decides_the_decimals_and_cannot_strand_a_saved_amount(company):
    document = review_document(company)["documentId"]
    ok(patch(company, document, "total", "757.71"))
    stranded = patch(company, document, "currency", "JPY")
    assert stranded.status_code == 422
    assert "JPY" in stranded.json()["detail"] and "757.71" in stranded.json()["detail"]
    fields = extraction(company, document)
    assert fields["currency"]["value"] == "MYR" and fields["total"]["value"] == "757.71"

    for key, field in fields.items():  # whole amounts everywhere, so yen fits
        if key in CORRECTABLE_MONEY_FIELDS and field["value"] is not None:
            ok(patch(company, document, key, "700.00"))
    ok(patch(company, document, "currency", "JPY"))
    yen = patch(company, document, "total", "700.50")
    assert yen.status_code == 422 and yen.json()["detail"] == "Use a whole amount for JPY, without decimals."
    ok(patch(company, document, "currency", "BHD"))  # three decimals exist, but the books hold two
    dinar = patch(company, document, "total", "700.505")
    assert dinar.status_code == 422 and dinar.json()["detail"] == "Use at most two decimals for BHD."


def test_a_bad_amount_already_stored_is_marked_and_can_be_repaired(company):
    _, _, _, _, request = company
    document = review_document(company)["documentId"]
    assert extraction(company, document)["total"]["needsCorrection"] is None
    store(company, document, "total", "757.7165")
    field = extraction(company, document)["total"]
    assert field["value"] is None and field["currentValue"] == "757.7165"
    assert field["needsCorrection"] == "Use at most two decimals for RM."
    assert field["reviewSignal"] == "check"
    assert "NEEDS_CORRECTION" in [warning["code"] for warning in field["warnings"]]
    # The rest of the review page opens too, and the document cannot pass its checks with the bad amount.
    checks = ok(request("GET", f"/api/documents/{document}/validation", "accountant"))
    assert not checks["validationPassed"]
    ok(request("GET", f"/api/documents/{document}/suggested-fixes", "accountant"))
    # The bad amount does not stop another field, the currency included, from being corrected.
    ok(patch(company, document, "currency", "SGD"))
    ok(patch(company, document, "total", "757.71"))
    fixed = extraction(company, document)["total"]
    assert fixed["value"] == "757.71" and fixed["needsCorrection"] is None
