"""AG-06: the document actions of plan section 5.4 (docs/specs/AG-06.md).

Each action calls the inner function the matching route calls, with the runner's actor in place of the signed-in
user, so every check the route makes is made here too: the company, the document-access check, the status, the
content revision, validation, set-aside, the reviewer who is not the submitter, the open period. The runner
(services/agents/runner.py) adds the hard rules: a person decides, never the proposer, and holds one of the roles.

- ``document.submit_for_review``  (status)  ``_submit_document_review``.
- ``document.approve_under_policy`` (status) ``_decide_document_review`` with ``approved``.
- ``document.post_bill``          (ledger)  standardise, then ``_post_scanned_record``.
- ``document.approve_and_post``   (ledger)  approve, standardise and post in one transaction, as the local admin who
  approves. Never an agent; the Bills agent may only propose it (AG-28).

The two ledger actions show the journal before anything is written: ``plan`` runs the same steps in a savepoint that
is always rolled back and returns the journal and its hash (the posting preview's ``planHash``). The runner compares
that hash again just before the action runs and refuses a changed journal, and the posting compares it once more with
the journal it is about to write (AG-38).

The payee hold (SEC-06, services/controls/payee_check.py): a bill whose bank account differs from the supplier's
earlier approved bills is refused by both approvals until a person's call-back confirms it. An agent never approves or
posts such a bill, also after a call-back.

Undo: ``return_in_review`` returns a submitted document; ``undo_approval`` withdraws an approval before the document
is saved to records; ``reverse_posting`` reverses a posted journal, as a local admin does from the ledger.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from services.agents.config import AGENT_ROLE
from services.agents.registry import Action
from services.agents.runner import RunnerRefusal
from services.controls import payee_check

NOTE = "Agent action (AG-06)"
BILL_KINDS = ("invoice", "bill")  # posting.SCANNED_TYPES["bill"]: supplier bills only, never a receipt or credit note
REFUSED = "DOCUMENT_ACTION_REFUSED"


# ------------------------------------------------------------------------------------------------ arguments

class ReviewArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    documentId: UUID
    expectedContentRevision: int = Field(ge=1)


class PostBillArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    documentId: UUID
    accountId: UUID | None = None  # the expense account; the supplier's default or the company's otherwise


class ApproveAndPostArgs(ReviewArgs):
    accountId: UUID | None = None


# ------------------------------------------------------------------------------------------------ helpers

def _routes():
    # Imported late: the route modules import from main, which imports the registry of every route.
    from services.routes.documents import routes
    return routes


def _erp():
    from services.routes.erp import documents
    return documents


def _review_input(args: ReviewArgs):
    import main
    return main.ReviewInput(decision="submitted", note=NOTE, expectedContentRevision=args.expectedContentRevision)


def _decision_input(args: ReviewArgs, decision: str = "approved"):
    import main
    return main.ReviewDecisionInput(decision=decision, note=NOTE, expectedContentRevision=args.expectedContentRevision)


def _refusal(exc: HTTPException) -> RunnerRefusal:
    detail = exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get("message", "Refused.")
    return RunnerRefusal(exc.status_code, _payee_code(exc) or REFUSED, str(detail)[:500], why=f"http_{exc.status_code}")


def _payee_code(exc: HTTPException) -> str | None:
    code = exc.detail.get("code") if isinstance(exc.detail, dict) else None
    return code if code in payee_check.CODES else None


def _agent_payee_check(db, actor: Mapping, document: Mapping) -> None:
    """No lane posts a bill with a changed account, also one a person approved after a call-back."""
    if actor.get("role") == AGENT_ROLE:
        payee_check.require_clear(db, actor, document)


def _never_an_agent(actor: Mapping) -> None:
    if actor.get("role") == AGENT_ROLE:
        raise RunnerRefusal(403, "AGENT_ACTION_NEVER_AN_AGENT", "An agent cannot approve and post.",
                            why="approve_and_post_by_agent")


def _may_ask(actor: Mapping) -> bool:
    """The Bills agent may put this proposal in a local admin's queue (AG-28). It still never approves or runs it:
    ``run_approve_and_post`` refuses every agent, and the policy keeps the action at tier 3."""
    return actor.get("role") == AGENT_ROLE and actor.get("agent_key") == "bills"


def _lock_bill(db, actor: Mapping, document_id) -> Mapping:
    """Lock the document for the rest of the caller's transaction and check that it is a supplier bill.

    Taken outside the dry-run savepoint, so the lock outlives the rollback: when the runner plans and then runs in
    one transaction, the document cannot change between the plan check and the action."""
    document = db.execute("""SELECT id,kind,category,status,content_revision FROM documents
        WHERE id=%s AND tenant_id=%s FOR UPDATE""", (str(document_id), actor["tenant_id"])).fetchone()
    if not document:
        raise HTTPException(404, "Document not found.")
    if document["category"] != "accounts_payable" or document["kind"] not in BILL_KINDS:
        raise HTTPException(422, "Only a supplier bill posts through this action.")
    return document


def _post_input(args, plan_hash: str | None = None):
    return _erp().ScannedPostInput(accountId=str(args.accountId) if args.accountId else None,
                                   expectedPlanHash=plan_hash)


class _DryRun(Exception):
    def __init__(self, value):
        super().__init__("dry run")
        self.value = value


def _journal(db, actor: Mapping, args, record_id) -> tuple[dict, str]:
    """The journal posting would write, as the posting preview shows it, and its hash."""
    erp = _erp()
    from services.routes.erp import posting
    record = erp._load_scanned_record(db, actor["tenant_id"], record_id)
    erp._require_scanned_postable(record)
    on, plan = erp._prepare_scanned_post(db, actor["tenant_id"], record, _post_input(args))
    posting.open_period(db, actor["tenant_id"], on)
    ids = [line.account_id for line in plan.lines]
    accounts = {str(row["id"]): row for row in db.execute(
        "SELECT id,code,name FROM ledger_accounts WHERE tenant_id=%s AND id=ANY(%s::uuid[])",
        (actor["tenant_id"], ids)).fetchall()}
    lines = [{"accountId": line.account_id, "code": accounts[line.account_id]["code"],
              "name": accounts[line.account_id]["name"], "debit": erp.money(line.debit),
              "credit": erp.money(line.credit)} for line in plan.lines]
    plan_hash = erp._scanned_plan_hash(on, ((line.account_id, line.debit, line.credit) for line in plan.lines))
    return {"documentId": str(args.documentId), "journalDate": on.isoformat(), "lines": lines}, plan_hash


def _dry_run(db, step) -> Any:
    """Run ``step`` in a savepoint that is always rolled back and return what it returned."""
    try:
        with db.transaction():
            raise _DryRun(step())
    except _DryRun as done:
        return done.value


# ------------------------------------------------------------------------------------------------ submit / approve

def run_submit(db, actor: Mapping, args: Any):
    return _routes()._submit_document_review(db, actor, str(args.documentId), _review_input(args))


def run_approve(db, actor: Mapping, args: Any):
    try:
        return _routes()._decide_document_review(db, actor, str(args.documentId), _decision_input(args))
    except HTTPException as exc:
        code = _payee_code(exc)
        if code is None:
            raise
        # The runner stores a failure's text only: put the code and the request ID in it.
        detail: Any = exc.detail
        raise HTTPException(exc.status_code,
                            f"{code}: {detail['message']} (request {detail['requestId']})") from None


def return_in_review(db, person: Mapping, document_id, expected_content_revision: int, *, decision: str = "returned"):
    """Undo of a submission: a local admin returns (or rejects) the document in review, as the review screen does."""
    if decision not in ("returned", "rejected"):
        raise ValueError(decision)
    if person.get("role") != "local_admin":
        raise HTTPException(403, "Only a local administrator decides a review.")
    args = ReviewArgs(documentId=document_id, expectedContentRevision=expected_content_revision)
    return _routes()._decide_document_review(db, person, str(document_id), _decision_input(args, decision))


def undo_approval(db, person: Mapping, document_id, reason: str):
    """Undo of an approval: a local admin withdraws it before the document is saved to records or posted.

    Writes a ``rejected`` review decision against the approved submission and returns the document to
    ``exception``, where a rejection in review leaves it; a person submits it again from there."""
    routes = _routes()
    if person.get("role") != "local_admin" or not person.get("id") or not person.get("tenant_id"):
        raise HTTPException(403, "Only a local administrator withdraws an approval.")
    if not (reason or "").strip():
        raise HTTPException(422, "Give a reason for withdrawing the approval.")
    document = routes._lock_workspace_document(db, str(document_id), person)  # company, set-aside, no record yet
    if document["status"] != "validated":
        raise HTTPException(409, "Only an approved document that is not yet saved to records can be withdrawn.")
    approval = db.execute("""SELECT id,submission_id FROM review_decisions
        WHERE document_id=%s AND tenant_id=%s AND decision='approved' AND approved_content_revision=%s
        ORDER BY reviewed_at DESC, id DESC LIMIT 1""",
                          (str(document_id), person["tenant_id"], document["content_revision"])).fetchone()
    if not approval:
        raise HTTPException(409, "This document has no approval to withdraw.")
    note = ("Approval withdrawn: " + reason.strip())[:4000]
    db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)",
               (str(person["id"]), note))
    db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,note,
            approved_content_revision) VALUES (%s,%s,%s,%s,'rejected',%s,%s)""",
               (approval["submission_id"], str(document_id), person["tenant_id"], person["id"], note,
                document["content_revision"]))
    db.execute("UPDATE documents SET status='exception',updated_at=now() WHERE id=%s AND tenant_id=%s",
               (str(document_id), person["tenant_id"]))
    routes._document_action(db, person, str(document_id), "document.approval_withdrawn",
                            {"content_revision": document["content_revision"],
                             "approval_id": str(approval["id"]), "note": note})
    return {"documentId": str(document_id), "status": "EXCEPTION"}


# ------------------------------------------------------------------------------------------------ post a bill

def plan_post_bill(db, actor: Mapping, args: Any):
    try:
        document = _lock_bill(db, actor, args.documentId)
        if document["status"] != "validated":
            raise HTTPException(409, "Only an approved bill that is not yet saved to records can be posted here.")
        _agent_payee_check(db, actor, document)

        def step():
            record = _routes()._standardise_document(db, actor, str(args.documentId))
            return _journal(db, actor, args, record["id"])
        return _dry_run(db, step)
    except HTTPException as exc:
        raise _refusal(exc) from None


def run_post_bill(db, actor: Mapping, args: Any, plan_hash: str | None = None):
    _agent_payee_check(db, actor, _lock_bill(db, actor, args.documentId))
    record = _routes()._standardise_document(db, actor, str(args.documentId))
    posted = _erp()._post_scanned_record(db, actor, record["id"], _post_input(args, plan_hash))
    return {"documentId": str(args.documentId), "recordId": str(record["id"]), "journalId": str(posted["id"])}


def reverse_posting(db, person: Mapping, journal_id, reason: str):
    """Undo of a posting: a local admin reverses the journal (``POST /api/ledger/journals/{id}/reverse``)."""
    from services.routes.erp import posting
    if person.get("role") != "local_admin":
        raise HTTPException(403, "Only a local administrator reverses a journal.")
    if not (reason or "").strip():
        raise HTTPException(422, "Give a reason for the reversal.")
    return posting.reverse_in_transaction(db, person, journal_id, reason=reason.strip())


# ------------------------------------------------------------------------------------------------ approve and post

def _simulate_approval(db, actor: Mapping, args: ApproveAndPostArgs) -> None:
    """The approval ``_decide_document_review`` would record, with its checks, for the dry run only.

    The proposer may be the accountant who submitted the document, whom the real function refuses as a reviewer; the
    real function runs, as the approving local admin, when the action runs."""
    routes = _routes()
    document = routes._lock_review_document(db, str(args.documentId), actor)
    routes._require_current_extraction(db, str(args.documentId))
    if document["status"] != "in_review":
        raise HTTPException(409, "Only documents currently in review can be approved or returned.")
    if args.expectedContentRevision != document["content_revision"]:
        raise HTTPException(409, "The document changed. Refresh it before deciding this review.")
    submission = db.execute("""SELECT id FROM review_submissions WHERE document_id=%s AND tenant_id=%s
        AND decision='submitted' AND content_revision=%s ORDER BY created_at DESC, id DESC LIMIT 1""",
                            (str(args.documentId), actor["tenant_id"], document["content_revision"])).fetchone()
    if not submission:
        raise HTTPException(422, "The document has not been submitted for approval.")
    routes._require_approvable_document(db, document, actor)
    payee_check.require_clear(db, actor, document)
    db.execute("SELECT set_config('app.user_id',%s,true), set_config('app.status_reason',%s,true)",
               (str(actor["id"]), "Dry run of approve and post"))
    db.execute("""INSERT INTO review_decisions(submission_id,document_id,tenant_id,reviewed_by,decision,note,
            approved_content_revision) VALUES (%s,%s,%s,%s,'approved',%s,%s)""",
               (submission["id"], str(args.documentId), actor["tenant_id"], actor["id"], NOTE,
                document["content_revision"]))
    db.execute("UPDATE documents SET status='validated',updated_at=now() WHERE id=%s AND tenant_id=%s",
               (str(args.documentId), actor["tenant_id"]))


def plan_approve_and_post(db, actor: Mapping, args: Any):
    if not _may_ask(actor):
        _never_an_agent(actor)
    try:
        _lock_bill(db, actor, args.documentId)

        def step():
            _simulate_approval(db, actor, args)
            record = _routes()._standardise_document(db, actor, str(args.documentId))
            return _journal(db, actor, args, record["id"])
        return _dry_run(db, step)
    except HTTPException as exc:
        raise _refusal(exc) from None


def run_approve_and_post(db, actor: Mapping, args: Any, plan_hash: str | None = None):
    """Approve, save to records and post, all in the caller's transaction (the runner's savepoint)."""
    _never_an_agent(actor)
    if actor.get("role") != "local_admin":
        raise RunnerRefusal(403, "AGENT_ACTION_ROLE", "Only a local administrator approves and posts.",
                            why=f"role:{actor.get('role')}")
    _lock_bill(db, actor, args.documentId)
    routes = _routes()
    routes._decide_document_review(db, actor, str(args.documentId), _decision_input(args))
    record = routes._standardise_document(db, actor, str(args.documentId))
    posted = _erp()._post_scanned_record(db, actor, record["id"], _post_input(args, plan_hash))
    return {"documentId": str(args.documentId), "recordId": str(record["id"]), "journalId": str(posted["id"])}


# ------------------------------------------------------------------------------------------------ registry

def _document(args) -> str:
    return str(args.documentId)


ACTIONS = (
    Action(name="document.submit_for_review", effect_class="status", run=run_submit, args=ReviewArgs,
           roles=frozenset({"accountant"}), subject_type="document", subject=_document,
           description="Submit a checked document for a local administrator's approval.",
           undo="A local administrator returns or rejects it in review."),
    Action(name="document.approve_under_policy", effect_class="status", run=run_approve, args=ReviewArgs,
           roles=frozenset({"local_admin"}), subject_type="document", subject=_document,
           description="Approve a submitted document. It is not saved to records or posted.",
           undo="A local administrator withdraws the approval before it is saved to records or posted."),
    Action(name="document.post_bill", effect_class="ledger", run=run_post_bill, args=PostBillArgs,
           roles=frozenset({"local_admin"}), subject_type="document", subject=_document, plan=plan_post_bill,
           run_checks_plan=True,
           description="Save an approved supplier bill to records and post the journal shown.",
           undo="A local administrator reverses the journal."),
    Action(name="document.approve_and_post", effect_class="ledger", run=run_approve_and_post,
           args=ApproveAndPostArgs, roles=frozenset({"local_admin"}), subject_type="document", subject=_document,
           plan=plan_approve_and_post, run_checks_plan=True,
           description="Approve a submitted supplier bill, save it to records and post the journal shown, in one "
                       "step. Never an agent.",
           undo="A local administrator reverses the journal."),
)
