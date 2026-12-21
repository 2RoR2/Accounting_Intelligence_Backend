"""The supplier facts (plan 5.5; AG-10, docs/specs/AG-10.md): ``supplier_known``, and the supplier's posted history.

``supplier_known`` passes when the document is linked to an existing supplier that is not excluded. A document is
linked the way saving it to records links it (``_standardise_document``): approved supplier memory first, then an
exact match on the normalised name (``services/review/account_suggestions.match_supplier``, which is that rule). A
supplier is excluded when it is marked inactive. A near match never passes (RAG-01 may propose a link for a person).

``history`` counts the supplier's posted bills, read through the account suggestion (no model). The Bills agent
records it with each proposal; AG-12's ``supplier_level`` reads the outcome of the agent's own proposals instead.

Same form as the other facts (``fact(ctx) -> bool``, ``ctx`` a ``FactContext``, the document in
``ctx.inputs["documentId"]``). Deny by default: a document that cannot be found, a supplier list that cannot be
read, or a name that matches nobody fails the fact. Nothing here writes.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping

from services.agents.facts.policy import FactContext
from services.review import account_suggestions, readiness

log = logging.getLogger(__name__)

SUPPLIER_KNOWN = "supplier_known"

# Codes of this fact. ``supplier_not_known`` is the review lanes' own reason code for the same check.
DOCUMENT_NOT_FOUND = "document_not_found"
NO_SUPPLIER_NAME = "no_supplier_name"
NOT_ON_LIST = "supplier_not_known"
SUPPLIER_INACTIVE = "supplier_inactive"
CHECK_UNAVAILABLE = "check_unavailable"
COUNTERPARTY = "supplier"


def _result(codes, **details) -> dict:
    codes = list(dict.fromkeys(codes))
    return {"passed": not codes, "codes": codes, "details": details}


def _document(db, tenant_id, document_id) -> Mapping | None:
    try:
        with db.transaction():
            return db.execute("""SELECT d.* FROM documents d
                WHERE d.id=%s::uuid AND d.tenant_id=%s AND d.excluded_at IS NULL""",
                              (str(document_id), tenant_id)).fetchone()
    except Exception:  # noqa: BLE001 - an id that is not a UUID is a document that cannot be found
        log.info("supplier facts: document id %r could not be read", document_id)
        return None


def current_fields(db, tenant_id, document_id) -> list[dict]:
    """The field rows of the document's current extraction (empty when it has none)."""
    rows = db.execute("""SELECT fp.* FROM field_predictions fp
        JOIN raw_extractions re ON re.id=fp.extraction_id AND re.is_current=true AND re.document_id=fp.document_id
        JOIN documents d ON d.id=fp.document_id AND d.tenant_id=%s
        WHERE fp.document_id=%s::uuid""", (tenant_id, str(document_id))).fetchall()
    return [dict(row) for row in rows]


def supplier_name(document: Mapping, fields) -> str | None:
    """The supplier the document names, as the review page and saving to records read it."""
    row = readiness._required_row(document, readiness.fields_by_key(fields), COUNTERPARTY)
    found = readiness._value(row) if row is not None else None
    text = None if found is None else str(found).strip()
    return text or None


def linked_supplier(db, tenant_id, document: Mapping, fields=None) -> tuple[Mapping | None, list[str], str | None]:
    """(vendor row, codes, the name read). The vendor is None unless the document links to exactly one supplier."""
    fields = current_fields(db, tenant_id, document["id"]) if fields is None else fields
    name = supplier_name(document, fields)
    if not name:
        return None, [NO_SUPPLIER_NAME], None
    try:
        with db.transaction():
            vendor = account_suggestions.match_supplier(db, tenant_id, name)
    except Exception:  # an unreadable supplier list is a failed fact, never a pass
        log.warning("supplier facts: the supplier list could not be read", exc_info=True)
        return None, [CHECK_UNAVAILABLE], name
    if not vendor:
        return None, [NOT_ON_LIST], name
    if not vendor["is_active"]:
        return vendor, [SUPPLIER_INACTIVE], name
    return vendor, [], name


def supplier_known_result(db, tenant_id, document: Mapping, fields=None) -> dict:
    vendor, codes, _name = linked_supplier(db, tenant_id, document, fields)
    return _result(codes, supplierId=str(vendor["id"]) if vendor else None)


def history(db, tenant_id, vendor: Mapping | None, document_id=None) -> int:
    """How many of the supplier's bills are posted (scanned and typed), this document left out. No model."""
    if not vendor:
        return 0
    return len(account_suggestions.posted_bills(db, tenant_id, vendor, exclude_document_id=document_id))


def explain(db, tenant_id, document_id) -> dict[str, dict]:
    document = _document(db, tenant_id, document_id)
    if document is None:
        return {SUPPLIER_KNOWN: _result([DOCUMENT_NOT_FOUND])}
    return {SUPPLIER_KNOWN: supplier_known_result(db, tenant_id, document)}


def supplier_known(ctx: FactContext) -> bool:
    inputs = ctx.inputs or {}
    document_id = inputs.get("documentId") or inputs.get("document_id")
    if not document_id:
        return False
    document = _document(ctx.db, ctx.tenant_id, document_id)
    return document is not None and supplier_known_result(ctx.db, ctx.tenant_id, document)["passed"] is True


FACTS = {SUPPLIER_KNOWN: supplier_known}
