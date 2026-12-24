"""Store the bank account of bills approved before FIXES-18E, once (docs/specs/FIXES-18E.md).

Only an account that can still be read is stored: from the document's saved fields, else from its private OCR file when
it is still on this server. A bill whose account cannot be read gets no row and stays "not known". ``run`` is the whole
of it; ``scripts/ops/fill_in_payee_accounts.py`` is the command, and a dry run is its default.
"""
from __future__ import annotations

from services.controls import payee_accounts
from services.insights import fraud


def run(db, tenant_id, *, apply: bool) -> dict:
    """One company, in the caller's transaction. Returns counts only."""
    # No approval of this company runs meanwhile, so none stores a row between the look and the write.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{payee_accounts.LOCK}{tenant_id}",))
    ctx = fraud.load_documents(db, {"tenant_id": tenant_id, "role": "local_admin", "id": None})
    revisions = {str(row["id"]): row["content_revision"] for row in db.execute(
        "SELECT id, content_revision FROM documents WHERE tenant_id=%s", (tenant_id,)).fetchall()}
    have = {str(row["document_id"]) for row in db.execute(
        "SELECT DISTINCT document_id FROM payee_accounts WHERE tenant_id=%s", (tenant_id,)).fetchall()}
    bills = [doc for doc in ctx.docs if doc.category == "accounts_payable" and doc.approved]
    readings = [(doc, fraud.reading(doc, ctx)) for doc in bills if doc.id not in have]
    todo = [(doc, found) for doc, found in readings
            if found.supplier and len(found.digits or "") >= payee_accounts.LAST]
    if apply:
        for doc, found in todo:
            payee_accounts.store(db, None, doc.id, revisions[doc.id], found, tenant_id=tenant_id)
    accounts: dict[str, set[str]] = {}
    for _doc, found in todo:
        accounts.setdefault(found.supplier, set()).add(found.digits or "")
    return {"approvedBills": len(bills), "stored": sum(doc.id in have for doc in bills), "toStore": len(todo),
            "notRead": len(readings) - len(todo), "written": len(todo) if apply else 0,
            "suppliersWithSeveralAccounts": sum(len(found) > 1 for found in accounts.values()),
            "beyondTheCheck": max(0, len(revisions) - fraud.MAX_DOCUMENTS)}
