"""The excluded contacts (plan 4.7; docs/specs/AG-05-settings-gap.md): ``contact_not_excluded``.

A local admin names suppliers (``excludedSupplierIds``) and customers (``excludedCustomerIds``) whose documents and bank
lines always go to a person. No lane lists this fact and none can leave it out: while either list names somebody, the
engine adds it to every lane (``policy.decide``), and the runner asks ``problem`` again right before an agent's action
runs (``policy_store.contact_excluded``).

Whose record it is, is read as widely as the company's data allows, because one contact can be on the list twice:

- a document: the supplier (or customer) its saved record is linked to, the link a person accepted on it, the approved
  supplier memory for the printed name, and **every** entry whose normalised name is the printed name, inactive ones too;
- a bank line: the same for the records it is matched to, or for the record a proposed match names.

A payable document is checked against the suppliers, a receivable one against the customers; an empty list has nothing
to check. If no contact is found for a list that is not empty, the answer is ``contact_unknown``, never "not excluded":
a person decides, as the bill lanes already do for a supplier who is not known. Nothing here writes.
"""
from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from services.agents import policy
from services.agents.facts import suppliers
from services.agents.facts.policy import FactContext
from services.insights.fraud import COUNTERPARTY_KEYS
from services.review import readiness
from validation.matching.vendor_matching import normalize_vendor_name

EXCLUDED = "contact_excluded"
UNKNOWN = "contact_unknown"
UNAVAILABLE = "check_unavailable"

# side: (the setting, the document's category, the contacts' table, its name column, the record's name column,
#        the table of links people decide, its contact column)
SIDES = {
    "supplier": ("excludedSupplierIds", "accounts_payable", "vendors", "vendor_name", "supplier_name",
                 "supplier_matches", "vendor_id"),
    "customer": ("excludedCustomerIds", "accounts_receivable", "customers", "customer_name", "buyer_name",
                 "customer_matches", "customer_id"),
}


def _uuid(value) -> str | None:
    try:
        return str(UUID(str(value)))
    except ValueError:
        return None


def _records(db, tenant_id, inputs: Mapping) -> list[Mapping] | None:
    """The saved records the action is about, or None when it does not say."""
    record_id = _uuid(inputs.get("recordId"))
    if record_id is None and _uuid(inputs.get("candidateId")):
        found = db.execute("SELECT record_id FROM reconciliation_candidates WHERE id=%s AND tenant_id=%s",
                           (_uuid(inputs["candidateId"]), tenant_id)).fetchone()
        record_id = _uuid(found["record_id"]) if found else None
    if record_id is not None:
        wanted = [record_id]
    elif _uuid(inputs.get("bankTransactionId")):
        from services.agents.facts import bank_payments
        wanted = [row["record_id"] for row in bank_payments._allocations(
            db, tenant_id, {"id": _uuid(inputs["bankTransactionId"])})]
    else:
        return None
    rows = db.execute("SELECT * FROM standardised_records WHERE tenant_id=%s AND id=ANY(%s::uuid[])",
                      (tenant_id, wanted)).fetchall()
    return rows if rows and len(rows) == len(set(map(str, wanted))) else None


def _names(document: Mapping, fields, records, side: str) -> set[str]:
    """Every name the document gives this contact, normalised: the saved record's and the reader's or a person's."""
    _key, category, _table, _column, record_column, _links, _link = SIDES[side]
    found = [record[record_column] for record in records]
    found.append(readiness._value(row) if (row := readiness._required_row(
        document, readiness.fields_by_key(fields), side)) is not None else None)
    found += [readiness._value(row) for row in fields if row["field_key"] in COUNTERPARTY_KEYS[category]]
    return {name for name in (normalize_vendor_name(str(value)) for value in found if value) if name}


def _contacts(db, tenant_id, document: Mapping, records, side: str) -> set[str]:
    """Every contact of the company this document can belong to."""
    _key, _category, table, column, _record_column, links, link = SIDES[side]
    names = _names(document, suppliers.current_fields(db, tenant_id, document["id"]), records, side)
    found = {row["id"] for row in db.execute(f"SELECT id, {column} AS name FROM {table} WHERE tenant_id=%s",
                                             (tenant_id,)).fetchall() if normalize_vendor_name(row["name"]) in names}
    found |= {row["id"] for row in db.execute(
        f"SELECT {link} AS id FROM {links} WHERE tenant_id=%s AND document_id=%s AND decision='accepted'",
        (tenant_id, document["id"])).fetchall()}
    if side == "supplier":
        found |= {record["vendor_id"] for record in records}
        found |= {row["vendor_id"] for row in db.execute(
            """SELECT vendor_id FROM ai_supplier_memory WHERE tenant_id=%s AND status='active'
               AND normalized_name=ANY(%s)""", (tenant_id, sorted(names))).fetchall()}
    return {str(value) for value in found if value}


def problem(db, tenant_id, settings: Mapping, inputs: Mapping) -> str | None:
    """Why this action has to wait for a person because of the excluded contacts, or None. An error is the caller's:
    ``gather_facts`` and ``contact_excluded`` both take one as "not passed"."""
    excluded = {side: set(settings.get(spec[0]) or ()) for side, spec in SIDES.items()}
    if not any(excluded.values()):
        return None
    if _uuid(inputs.get("documentId")):
        documents = [str(_uuid(inputs["documentId"]))]
    else:
        about = _records(db, tenant_id, inputs)
        if about is None:
            return UNKNOWN
        documents = sorted({str(record["document_id"]) for record in about})
    for document_id in documents:
        document = db.execute("SELECT * FROM documents WHERE id=%s AND tenant_id=%s",
                              (document_id, tenant_id)).fetchone()
        if document is None:
            return UNKNOWN
        records = db.execute("SELECT * FROM standardised_records WHERE tenant_id=%s AND document_id=%s AND is_current",
                             (tenant_id, document_id)).fetchall()
        categories = {document["category"], *(record["category"] for record in records)}
        for side, spec in SIDES.items():
            if spec[1] not in categories or not excluded[side]:
                continue
            found = _contacts(db, tenant_id, document, records, side)
            if found & excluded[side]:
                return f"{side}:{EXCLUDED}"
            if not found:
                return f"{side}:{UNKNOWN}"
    return None


def contact_not_excluded(ctx: FactContext) -> bool:
    return problem(ctx.db, ctx.tenant_id, ctx.snapshot["settings"], ctx.inputs or {}) is None


FACTS = {policy.CONTACT_FACT: contact_not_excluded}
