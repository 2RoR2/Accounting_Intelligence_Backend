"""The ``supplier_level`` fact (plan 5.5, 5.9; AG-12, docs/specs/AG-12.md).

Passes when the document links to an active supplier whose stored level for ``document.approve_under_policy`` is 1
(on its last 3 bills in a row, people approved and posted exactly what the agent had proposed, with no field edited;
``services/agents/levels.py``), and the agent proposes the same account now: ``accountId`` in the inputs is the one
account those 3 bills were posted to.

The stored level changes once a night. So when it passes, the level is worked out again from the recorded outcomes and
today's step-downs (``levels.fresh``, AG-16): a supplier flagged, reversed or edited a minute ago fails now. Both must
pass, so the second look can only stop an action.

Same form as the other facts (``fact(ctx) -> bool``, ``ctx`` a ``FactContext``, the document in
``ctx.inputs["documentId"]``). Deny by default: a missing document, no linked supplier, no stored level, an
unreadable source, or no ``accountId`` in the inputs fails the fact. Nothing here writes; the nightly job keeps the
levels.
"""
from __future__ import annotations

import logging

from services.agents.facts.policy import FactContext

log = logging.getLogger(__name__)

SUPPLIER_LEVEL = "supplier_level"

# Codes of this fact.
DOCUMENT_NOT_FOUND = "document_not_found"
NO_SUPPLIER = "no_supplier"
NO_LEVEL = "no_level"
LEVEL_TOO_LOW = "level_too_low"
ACCOUNT_NOT_GIVEN = "account_not_given"
ACCOUNT_DIFFERS = "account_differs"
CHECK_UNAVAILABLE = "check_unavailable"


def _result(codes, **details) -> dict:
    codes = list(dict.fromkeys(codes))
    return {"passed": not codes, "codes": codes, "details": details}


def result(db, tenant_id, inputs) -> dict:
    from services.agents import levels
    from services.agents.facts import suppliers
    inputs = inputs or {}
    document_id = inputs.get("documentId") or inputs.get("document_id")
    document = suppliers._document(db, tenant_id, document_id) if document_id else None
    if document is None:
        return _result([DOCUMENT_NOT_FOUND])
    try:
        with db.transaction():
            vendor, codes, _name = suppliers.linked_supplier(db, tenant_id, document)
            if vendor is None or codes:
                return _result([NO_SUPPLIER, *codes])
            stored = levels.current(db, tenant_id, vendor["id"])
            if stored is None:
                return _result([NO_LEVEL], supplierId=str(vendor["id"]))
            if stored["level"] < levels.QUALIFIED:
                return _result([LEVEL_TOO_LOW], supplierId=str(vendor["id"]), reason=stored["reason"])
            account = inputs.get("accountId") or inputs.get("account_id")
            if not account:
                return _result([ACCOUNT_NOT_GIVEN], supplierId=str(vendor["id"]))
            evidence = levels.evidence_kind(db, tenant_id)
            history = levels.bill_outcomes(db, tenant_id, evidence).get(str(vendor["id"]), [])
            if levels.qualifying_account(history) != str(account):
                return _result([ACCOUNT_DIFFERS], supplierId=str(vendor["id"]))
            now, why = levels.fresh(db, tenant_id, vendor, history, evidence)  # last: it reads the company's documents
            if now < levels.QUALIFIED:
                return _result([LEVEL_TOO_LOW], supplierId=str(vendor["id"]), reason=why)
            return _result([], supplierId=str(vendor["id"]), reason=stored["reason"])
    except Exception:  # an unreadable source is a failed fact, never a pass
        log.warning("supplier_level: the level could not be read", exc_info=True)
        return _result([CHECK_UNAVAILABLE])


def supplier_level(ctx: FactContext) -> bool:
    return result(ctx.db, ctx.tenant_id, ctx.inputs)["passed"] is True


FACTS = {SUPPLIER_LEVEL: supplier_level}
