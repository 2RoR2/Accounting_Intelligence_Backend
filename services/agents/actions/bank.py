"""Bank actions (plan 5.4; AG-07): confirm a match, post a matched payment, record a bank charge.

Each wraps the function the bank routes call, with the actor in place of the request:
- ``bank.confirm_match`` wraps ``decide_match`` with ``decision='confirmed'`` and never posts the payment;
- ``bank.post_matched_payment`` wraps ``_post_matched_payment``;
- ``bank.record_charge`` wraps ``record_expense``, for a money-out line only.

``roles`` is the role rule of the route that does the same thing by hand. The runner applies it to the person
who approves (docs/specs/AG-04.md). With the placeholder policy every proposal is tier 3: a person approves it,
and it runs as that person.

Each action has a ``plan``: what it would do, read without writing, and the hash of that. The runner computes it
when the action is proposed and again before it runs, and refuses the run if anything it covers has changed.
``bank.post_matched_payment`` (AG-26) and ``bank.record_charge`` (FIXES-17A1) also compare it as they write.
Plans and arguments are stored in the agent log, so they hold ids, dates, amounts and account codes, never a bank
line's or a document's free text.

The route modules are reached through ``_routes()`` inside each function: discovering actions never imports the
application, and running one loads it first (a route module imported before ``main`` is a circular import).
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import TypeVar
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from services.agents import ledger
from services.agents.registry import Action

M = TypeVar("M", bound=BaseModel)
PEOPLE = frozenset({"local_admin", "accountant"})
LOCAL_ADMIN = frozenset({"local_admin"})
PLAN_CHANGED = "The journal changed since you previewed it. Preview it again."


class ConfirmMatchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidateId: UUID
    expectedRevision: int = Field(ge=1)


class PostMatchedPaymentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bankTransactionId: UUID
    journalDate: date | None = None


class RecordChargeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bankTransactionId: UUID
    ledgerAccountId: UUID


# ------------------------------------------------------------------------------------------------ reading

def _as(args: BaseModel, model: type[M]) -> M:
    """The runner passes the action's own validated model; this gives it its type."""
    if not isinstance(args, model):
        raise TypeError(f"Expected {model.__name__}, got {type(args).__name__}.")
    return args


def _field(name: str):
    return lambda args: getattr(args, name)


def _routes():
    """The bank and accounting route modules, with the application loaded first."""
    import main  # noqa: F401  (the route modules import from main, and main registers them)
    from services.routes.accounting import routes as accounting
    from services.routes.bank import routes as bank

    return bank, accounting


def _hash(proposal) -> str:
    text = json.dumps(ledger.canonical(proposal), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _line(db, tenant_id, transaction_id):
    """A confirmed statement line of the actor's company, or None. Read only: the action locks it when it runs."""
    return db.execute("""SELECT t.*,i.source_bank_account_ref FROM bank_transactions t
        JOIN bank_imports i ON i.id=t.import_id AND i.tenant_id=t.tenant_id
        WHERE t.id=%s AND t.tenant_id=%s AND i.status='confirmed'""", (transaction_id, tenant_id)).fetchone()


def _line_summary(line) -> dict | None:
    if not line:
        return None
    return {"id": str(line["id"]), "postedDate": line["posted_date"], "direction": line["direction"],
            "amount": line["signed_amount_decimal"], "currency": line["currency"], "status": line["status"],
            "recordedDocumentId": line["recorded_document_id"] and str(line["recorded_document_id"])}


def _payment_reversed_before(db, tenant_id, transaction_id) -> bool:
    """A payment journal for this line was posted and then reversed (the rule decide_match applies to a retry)."""
    return bool(db.execute("""SELECT 1 FROM journal_headers j JOIN settlements s
            ON s.id=j.source_id AND s.tenant_id=j.tenant_id AND s.source_type='bank_import'
        WHERE j.tenant_id=%s AND j.source_type='settlement' AND s.source_id=%s AND j.status='reversed'
        LIMIT 1""", (tenant_id, transaction_id)).fetchone())


def _journal_summary(preview) -> dict:
    """The payment preview without its line texts and account names: what would post, by account code."""
    return {"canPost": preview["canPost"], "blockedReason": preview["blockedReason"],
            "journalDate": preview["journalDate"], "periodCode": preview["periodCode"],
            "lines": [{"accountId": line["accountId"], "code": line["code"], "debit": line["debit"],
                       "credit": line["credit"]} for line in preview["lines"]]}


# ------------------------------------------------------------------------------------------------ confirm_match

def plan_confirm_match(db, actor, args: BaseModel):
    """The candidate, its bank line and its record as they are now."""
    args = _as(args, ConfirmMatchArgs)
    row = db.execute("""SELECT c.id,c.status,c.bank_transaction_id,r.id AS record_id,r.category,r.total_amount,
            r.amount_due,r.currency AS record_currency,r.revision_number,r.is_current,r.validation_status
        FROM reconciliation_candidates c
        JOIN standardised_records r ON r.id=c.record_id AND r.tenant_id=c.tenant_id
        WHERE c.id=%s AND c.tenant_id=%s""", (args.candidateId, actor["tenant_id"])).fetchone()
    if not row:
        proposal = {"found": False, "candidateId": str(args.candidateId)}
        return proposal, _hash(proposal)
    proposal = {
        "found": True, "candidateId": str(row["id"]), "candidateStatus": row["status"],
        "expectedRevision": args.expectedRevision,
        "bankLine": _line_summary(_line(db, actor["tenant_id"], row["bank_transaction_id"])),
        "record": {"id": str(row["record_id"]), "category": row["category"], "total": row["total_amount"],
                   "amountDue": row["amount_due"], "currency": row["record_currency"],
                   "revision": row["revision_number"], "current": row["is_current"],
                   "validation": row["validation_status"]},
        "postsJournal": False,
    }
    return proposal, _hash(proposal)


def confirm_match(db, actor, args: BaseModel):
    args = _as(args, ConfirmMatchArgs)
    bank, _ = _routes()
    return bank.decide_match(db, actor, bank.BankMatchDecisionInput(
        candidateId=str(args.candidateId), decision="confirmed", expectedRevision=args.expectedRevision,
        postPayment=False))


# ------------------------------------------------------------------------------------------------ post_matched_payment

def plan_post_matched_payment(db, actor, args: BaseModel):
    """The line, the matched allocations still waiting for their payment, and the journal posting would write."""
    args = _as(args, PostMatchedPaymentArgs)
    bank, accounting = _routes()
    tenant_id = actor["tenant_id"]
    line = _line(db, tenant_id, args.bankTransactionId)
    proposal: dict = {"bankLine": _line_summary(line), "journalDate": args.journalDate}
    if line:
        settlement = bank._existing_bank_settlement(db, line)
        pending = accounting.unposted_bank_allocations(db, tenant_id, settlement["id"] if settlement else None)
        proposal["allocations"] = sorted(({"id": str(row["id"]), "amount": row["amount"]} for row in pending),
                                         key=lambda row: row["id"])
        proposal["paymentReversedBefore"] = _payment_reversed_before(db, tenant_id, line["id"])
        proposal["journal"] = _journal_summary(
            accounting.bank_payment_preview(db, tenant_id, line, pending, args.journalDate,
                                            lambda: bank._statement_catalog_account(db, line))) if pending else None
    return proposal, _hash(proposal)


def _same_journal(written, planned) -> bool:
    """The written lines are the planned ones: account, code, debit and credit, in order."""
    keys = ("accountId", "code", "debit", "credit")
    return [[line[key] for key in keys] for line in written] == [[line[key] for key in keys] for line in planned]


def post_matched_payment(db, actor, args: BaseModel, plan_hash: str | None = None):
    """Post the payment ``plan_hash`` describes, or refuse. The payables account comes from the bill's journal or the
    company's setting, which nothing locks here, so another transaction may change it after the runner compared the
    plan. The plan is therefore compared again after the locks, and the lines that were written are compared with it
    (AG-26); a refusal undoes the journal with the runner's savepoint. The runner always passes the stored hash; without
    one, only the written lines are compared, as ``document.post_bill`` does."""
    from psycopg.errors import RaiseException

    args = _as(args, PostMatchedPaymentArgs)
    bank, _ = _routes()
    # The line, its settlement and its journals are locked first, in the posting's own order: a reversal that is being
    # committed is waited for and then seen below. Read before the lock, it was missed and the payment posted twice.
    line = bank._lock_statement_line(db, actor["tenant_id"], str(args.bankTransactionId))
    settlement = bank._existing_bank_settlement(db, line, lock=True)
    if settlement:
        bank.lock_payment_journals(db, actor["tenant_id"], settlement["id"])
    if _payment_reversed_before(db, actor["tenant_id"], args.bankTransactionId):
        # Posting again after a person reversed the payment would pay twice; that is a person's explicit choice.
        raise HTTPException(409, "The payment for this bank line was posted and then reversed. A person posts it "
                                 "again from the bank line if that is meant.")
    proposal, now = plan_post_matched_payment(db, actor, args)
    if plan_hash is not None and now != plan_hash:
        raise HTTPException(409, PLAN_CHANGED)
    try:
        result = bank._post_matched_payment(db, actor, str(args.bankTransactionId), args.journalDate)
    except RaiseException as error:
        raise HTTPException(409, error.diag.message_primary) from error
    if not result["idempotent"] and not _same_journal(result["lines"], (proposal["journal"] or {}).get("lines", [])):
        raise HTTPException(409, PLAN_CHANGED)
    return result


# ------------------------------------------------------------------------------------------------ record_charge

def _charge_journal(db, tenant_id, line, account) -> dict:
    """The journal the charge would write, or why it would not: the expense against the statement's own bank account.
    Resolved with the posting's own functions, so an account that moved shows here (FIXES-17A1)."""
    from services.routes.erp import posting
    from services.routes.erp.common import money

    bank, _ = _routes()
    try:
        bank._require_unmatched_bank_line(line)
        period = posting.open_period(db, tenant_id, line["posted_date"])
        expense = posting.ledger_account(db, tenant_id, account["id"], expected="expense", label="expense")
        paid_from = posting.bank_ledger_account(db, tenant_id, bank._statement_catalog_account(db, line))
    except HTTPException as error:
        return {"canPost": False, "blockedReason": str(error.detail), "journalDate": None, "periodCode": None,
                "lines": []}
    amount, nothing = money(abs(line["signed_amount_decimal"])), money(0)
    return {"canPost": True, "blockedReason": None, "journalDate": line["posted_date"],
            "periodCode": period["period_code"],
            "lines": [{"accountId": str(row["id"]), "code": row["code"], "debit": debit, "credit": credit}
                      for row, debit, credit in ((expense, amount, nothing), (paid_from, nothing, amount))]}


def plan_record_charge(db, actor, args: BaseModel):
    """The line, the expense account and the journal the charge would write, with its bank account."""
    args = _as(args, RecordChargeArgs)
    line = _line(db, actor["tenant_id"], args.bankTransactionId)
    account = db.execute("""SELECT id,code,name,account_type FROM ledger_accounts WHERE id=%s AND tenant_id=%s""",
                         (args.ledgerAccountId, actor["tenant_id"])).fetchone()
    proposal = {"bankLine": _line_summary(line),
                "account": account and {"id": str(account["id"]), "code": account["code"], "name": account["name"],
                                        "type": account["account_type"]},
                "journal": _charge_journal(db, actor["tenant_id"], line, account) if line and account else None}
    return proposal, _hash(proposal)


def record_charge(db, actor, args: BaseModel, plan_hash: str | None = None):
    """Post the charge ``plan_hash`` describes, or refuse, as ``post_matched_payment`` does: the statement's bank account
    can be linked to another ledger account after the runner compared the plan. The plan is compared again with the line
    locked, and the lines that were written are compared with it; a refusal undoes the document and its journal with
    the runner's savepoint."""
    args = _as(args, RecordChargeArgs)
    bank, accounting = _routes()
    line = bank._lock_statement_line(db, actor["tenant_id"], str(args.bankTransactionId))
    if line["direction"] != "money_out":
        raise HTTPException(409, "A bank charge is money out. Record money in from the bank line.")
    proposal, now = plan_record_charge(db, actor, args)
    if plan_hash is not None and now != plan_hash:
        raise HTTPException(409, PLAN_CHANGED)
    recorded_before = line["recorded_document_id"] is not None  # then the same document is returned, nothing is written
    # No bank account and no description: the statement's own bank account and the line's own text, as the route
    # uses when they are left out.
    result = bank.record_expense(db, actor, str(args.bankTransactionId),
                                 bank.BankExpenseInput(ledgerAccountId=str(args.ledgerAccountId)))
    if not recorded_before and not _same_journal(
            accounting._payment_journal_lines(db, actor["tenant_id"], result["journalId"]),
            (proposal["journal"] or {}).get("lines", [])):
        raise HTTPException(409, PLAN_CHANGED)
    return result


ACTIONS = (
    Action(name="bank.confirm_match", effect_class="status", run=confirm_match, args=ConfirmMatchArgs,
           roles=PEOPLE, plan=plan_confirm_match,
           subject_type="reconciliation_candidate", subject=_field("candidateId"),
           description="Confirm a suggested full-amount match between a bank line and an approved record. "
                       "Posts no journal.",
           undo="Reverse the match with a reason"),
    Action(name="bank.post_matched_payment", effect_class="ledger", run=post_matched_payment,
           args=PostMatchedPaymentArgs, roles=LOCAL_ADMIN, plan=plan_post_matched_payment, run_checks_plan=True,
           subject_type="bank_transaction", subject=_field("bankTransactionId"),
           description="Post the payment journal for a bank line whose match is confirmed.",
           undo="A local admin reverses the journal"),
    Action(name="bank.record_charge", effect_class="ledger", run=record_charge, args=RecordChargeArgs,
           roles=PEOPLE, plan=plan_record_charge, run_checks_plan=True,
           subject_type="bank_transaction", subject=_field("bankTransactionId"),
           description="Record a money-out bank line, such as a bank fee, as an expense and post its journal.",
           undo="A local admin reverses the journal"),
)
