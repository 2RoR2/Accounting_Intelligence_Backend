"""The ``payee_account_same`` fact (FIXES-18E, docs/specs/FIXES-18E.md).

Passes only when the bank account printed on the bill is one stored for this supplier when an earlier bill was approved.
A changed account, an account that was not read, a supplier with none on file, a document Fraud Shield did not include
and any error all fail it, so the bill goes to a person. A supplier who prints no account always goes to a person.
"""
from __future__ import annotations

import logging

from services.agents.facts.policy import FactContext

log = logging.getLogger(__name__)

PAYEE_ACCOUNT_SAME = "payee_account_same"


def payee_account_same(ctx: FactContext) -> bool:
    from services.controls import payee_accounts, payee_check
    inputs = ctx.inputs or {}
    document_id = inputs.get("documentId") or inputs.get("document_id")
    if not document_id:
        return False
    try:
        with ctx.db.transaction():
            return payee_check.compare(ctx.db, ctx.tenant_id, document_id).answer == payee_accounts.SAME
    except Exception:  # an account that could not be compared is not the same
        log.warning("payee_account_same: the account could not be compared", exc_info=True)
        return False


FACTS = {PAYEE_ACCOUNT_SAME: payee_account_same}
