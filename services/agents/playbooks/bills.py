"""The Bills agent: a shadow proposal for every ready bill (AG-10), clean bills prepared for one approver (AG-28), and
clean bills of known suppliers posted (AG-16).

Plan 4.5 item 1, 5.5, 5.7, 9.3; docs/specs/AG-10.md, AG-28.md and AG-16.md. By default it records what the agent would
do and changes nothing.

For each supplier bill that is ready (read, unedited, waiting to be submitted), the agent stores ONE shadow proposal
for the whole chain, submit, approve and post, per content revision of the document. The proposal holds:

- the account the bill would post to, from the account suggestion (``services/review/account_suggestions.py``);
- the journal ``posting.plan_for_scanned`` would build with that account, and its plan hash, worked out by reading
  only: the record is built in memory the way saving to records builds it, so nothing is saved, approved or posted;
- every common fact of plan 5.5 with its codes (AG-09's controls facts, ``supplier_known``, AG-05's ``period_open``,
  and ``lane_on`` and ``under_limit`` as the policy worked them out for each step);
- for each step, the tier, lane and reasons that AG-05's ``decide()`` gives under the company's policy.

How documents are found: the hourly scheduled job ``services/agents/jobs/bills_scan.py`` calls ``queue_ready``, which
queues one ``bills.shadow`` job per ready document and revision that has no proposal yet. The dispatcher (AG-08) runs
``run(job)`` for each. Nothing hooks into extraction.

The proposal is one ``agent_actions`` row (AG-03/AG-04) with ``mode='shadow'``, ``effect_class='draft'`` and the
action ``bills.shadow_chain``, which is deliberately not a registered action: the runner refuses to approve it
(``AGENT_ACTION_UNKNOWN``), so a shadow record can never be run, by an agent or by a person approving it. Each run
also writes one ``agent_runs`` row in shadow mode with no model and no tokens: this agent calls no model.

**Live (AG-28).** Only while a local admin has the ``bill.prepare`` lane live, and only for a bill that passes every fact
of the lane, the agent also, in the same transaction and with the document locked:
- submits the bill for approval as itself, through the runner (``document.submit_for_review``, tier 1);
- puts one ``document.approve_and_post`` proposal (tier 3) in the local admin's queue, with the journal, the pages, the
  verified fields and the reasons.

Both are kept or neither is, and the agent does not approve or post on this path. The shadow proposal is stored as
before, because the outcomes and supplier levels (AG-12) are read from it; its evidence says what the agent did, or why
it did not (``notActed``). A bill the agent does not submit waits for an accountant, as today.

**Posting (AG-16).** This path is tried first. When the policy answers ``document.post_bill`` with tier 2 in a lane that
covers the submission and the approval (``bill.known_supplier``, off for every company until a local admin switches it
on), the Bills agent submits, the Controls agent approves and the Bills agent posts one journal, in one savepoint. The
playbook names no lane, so a later lane with the same ``covers`` needs no change here. The facts were read once, with
the bill's row locked, and each step asks for the stops and caps again (``runner.execute_as_agent``). If a step is
refused or fails, all three are undone, the reason is kept (``notPosted``) and the bill takes the path above.

With ``AGENTS`` off nothing runs. While the company's stop switch is set or the Bills agent is paused, nothing is
queued or proposed.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException

from services.agents import ledger, policy, policy_store
from services.agents.facts import controls, suppliers
from services.agents.facts.policy import FactContext, period_open
from services.agents.lanes import bill_prepare
from services.agents.registry import default_registry
from services.review import account_suggestions

log = logging.getLogger(__name__)

JOB_TYPE = "bills.shadow"
AGENT = "bills"

ACTION = "bills.shadow_chain"  # not registered on purpose: a shadow record can never be approved or run
EFFECT_CLASS = "draft"  # writes only agent tables (plan 5.4)
MODE = "shadow"
TRIGGER = "scan"
SHAPE = "bills.chain/1"
SUBJECT = "document"

CATEGORY = "accounts_payable"
BILL_KINDS = ("invoice", "bill")  # posting.SCANNED_TYPES["bill"]: supplier bills only
READY_STATUSES = ("extracted", "exception")  # read and checked, waiting to be submitted, not edited by a person
SCAN_LIMIT = 200  # documents queued per company per scan; the rest wait for the next scan
LEDGER_CURRENCY = "MYR"

POST_ACTION = "document.post_bill"
STEPS = (("submit", "document.submit_for_review"), ("approve", "document.approve_under_policy"), ("post", POST_ACTION))
COMMON_FACTS = ("lane_on", "supplier_known", "fields_verified", "no_flags", "under_limit", "period_open",
                "not_sampled", "model_unchanged")  # plan 5.5, in its order
COMPUTED = ("lane_on", "under_limit")  # per lane; the engine works them out for each step

# Why a queued document got no proposal. Each is a plain result, never an error: the job succeeds.
NOT_READY = "not_ready"
ALREADY_PROPOSED = "already_proposed"
NO_AGENT_USER = "no_agent_user"
STOPPED = "stopped"
AGENTS_OFF = "agents_off"

# Why a bill a lane would let through was not submitted (the shadow proposal's evidence, ``notActed``) or not posted
# (``notPosted``).
NO_JOURNAL = "no_journal"  # posting would refuse it, so one approver could not finish it
SENT_BACK_BEFORE = "sent_back_before"  # a person returned or rejected this document in review
JOURNAL_DIFFERS = "journal_differs"
NO_AMOUNT = "no_amount"
LIVE = "live"
# Fields whose values the approval shows. The others (names, numbers) are named with their page and read from the
# document, so no document text enters the agent log (AG-10 decision 8).
SHOWN_VALUES = ("date", "due", "currency", "subtotal", "tax", "discount", "total")

# One document's eligibility, in SQL so the scan and the run apply exactly the same rule. "Edited" is AG-09's rule.
_ELIGIBLE = """d.tenant_id=%(tenant)s AND d.excluded_at IS NULL AND d.category=%(category)s
    AND d.kind = ANY(%(kinds)s) AND d.status = ANY(%(statuses)s)
    AND EXISTS (SELECT 1 FROM raw_extractions re WHERE re.document_id=d.id AND re.is_current)
    AND NOT EXISTS (SELECT 1 FROM field_predictions p
        JOIN raw_extractions e ON e.id=p.extraction_id AND e.document_id=p.document_id AND e.is_current
        WHERE p.document_id=d.id AND (p.corrected_by IS NOT NULL OR p.corrected_at IS NOT NULL
            OR EXISTS (SELECT 1 FROM field_corrections c WHERE c.field_prediction_id=p.id)))"""
_PROPOSED = """EXISTS (SELECT 1 FROM agent_actions a WHERE a.tenant_id=d.tenant_id AND a.action=%(action)s
    AND a.subject_type='document' AND a.subject_id=d.id::text
    AND a.proposal->>'contentRevision' = d.content_revision::text)"""


def _params(tenant_id, **extra) -> dict:
    return {"tenant": tenant_id, "category": CATEGORY, "kinds": list(BILL_KINDS), "statuses": list(READY_STATUSES),
            "action": ACTION, **extra}


def dedupe_key(document_id, revision: int) -> str:
    return f"{JOB_TYPE}:{document_id}:{revision}"


def _enabled() -> bool:
    from services.agents import dispatcher
    return dispatcher.enabled()


def _stopped(db, tenant_id) -> bool:
    found = policy_store.stops(db, tenant_id)
    return bool(found["company"]) or AGENT in found["agents"]


# ------------------------------------------------------------------------------------------------ the scan

def queue_ready(db, tenant_id, *, limit: int = SCAN_LIMIT) -> int:
    """Queue one ``bills.shadow`` job for each ready bill of the company whose current revision has no proposal and
    no job yet. A job that failed or was cancelled is not queued again for the same revision (no retry loop); one
    that finished without a proposal (the company was stopped) is. Returns how many jobs were queued."""
    if not _enabled() or _stopped(db, tenant_id):
        return 0
    rows = db.execute(f"""INSERT INTO agent_jobs(tenant_id, agent_key, job_type, subject_type, subject_id, payload,
            dedupe_key)
        SELECT d.tenant_id, %(agent)s, %(type)s, 'document', d.id::text,
            jsonb_build_object('documentId', d.id::text, 'contentRevision', d.content_revision),
            %(type)s || ':' || d.id::text || ':' || d.content_revision::text
        FROM documents d
        WHERE {_ELIGIBLE} AND NOT {_PROPOSED}
          AND NOT EXISTS (SELECT 1 FROM agent_jobs j WHERE j.tenant_id=d.tenant_id
              AND j.dedupe_key = %(type)s || ':' || d.id::text || ':' || d.content_revision::text
              AND j.status IN ('queued', 'running', 'failed', 'cancelled'))
        ORDER BY d.uploaded_at, d.id
        LIMIT %(limit)s
        ON CONFLICT DO NOTHING
        RETURNING id""", _params(tenant_id, agent=AGENT, type=JOB_TYPE, limit=limit)).fetchall()
    return len(rows)


# ------------------------------------------------------------------------------------------------ reading

def _eligible(db, tenant_id, document_id, revision: int) -> Mapping | None:
    return db.execute(f"""SELECT d.* FROM documents d WHERE d.id=%(document)s::uuid AND {_ELIGIBLE}
        AND d.content_revision=%(revision)s""", _params(tenant_id, document=str(document_id),
                                                         revision=revision)).fetchone()


def _proposed(db, tenant_id, document_id, revision: int) -> bool:
    row = db.execute("""SELECT 1 FROM agent_actions WHERE tenant_id=%s AND action=%s AND subject_type='document'
        AND subject_id=%s AND proposal->>'contentRevision' = %s LIMIT 1""",
                     (tenant_id, ACTION, str(document_id), str(revision))).fetchone()
    return row is not None


def _agent(db, tenant_id, key: str = AGENT) -> Mapping | None:
    """The company's agent user, if it is active. Never created here: shadow mode writes only agent tables."""
    row = db.execute("""SELECT * FROM users WHERE tenant_id=%s AND role='agent' AND agent_key=%s
        AND status='active'""", (tenant_id, key)).fetchone()
    return dict(row) if row else None


def _money(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount.is_finite() else None


def _day(value) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return None


def _values(fields) -> dict:
    from services.extraction.contracts.accounting_contract import record_values
    return record_values(fields)


# ------------------------------------------------------------------------------------------------ the proposal parts

def proposed_account(suggestion: Mapping) -> dict | None:
    """The account the agent proposes: the suggestion when there is one, else the account the bill posts to today."""
    if suggestion.get("status") in ("suggested", "applied") and suggestion.get("suggestion"):
        found = suggestion["suggestion"]
        return {"accountId": found["accountId"], "code": found["code"], "name": found["name"], "source": "suggestion",
                "confidence": found["confidence"], "reasons": list(found["reasons"]), "usedOn": found["usedOn"],
                "outOf": suggestion.get("outOf", 0)}
    current = suggestion.get("currentAccount")
    if current:
        return {"accountId": current["accountId"], "code": current["code"], "name": current["name"],
                "source": current["source"], "confidence": None, "reasons": [], "usedOn": 0,
                "outOf": suggestion.get("outOf", 0)}
    return None


def _record(db, tenant_id, document: Mapping, fields, vendor: Mapping | None) -> dict:
    """The standardised record saving this document to records would write, built in memory and never saved. The
    same steps as ``_standardise_document``; raises ValueError or HTTPException where that would refuse."""
    from services.extraction.contracts.accounting_contract import approved_snapshot
    from services.extraction.persistence.kind_choice import chosen_classification
    extraction = db.execute("""SELECT * FROM raw_extractions WHERE document_id=%s AND is_current=true
        ORDER BY run_number DESC LIMIT 1""", (document["id"],)).fetchone()
    if not extraction:
        raise HTTPException(422, "The document has no current extraction.")
    items = db.execute("SELECT * FROM line_items WHERE document_id=%s AND extraction_id=%s ORDER BY line_number",
                       (document["id"], extraction["id"])).fetchall()
    values = _values(fields)
    snapshot = approved_snapshot(document, extraction, fields, items,
                                 classification=chosen_classification(db, dict(document), extraction))
    if document["kind"] == "bill" and values.get("reference") is None:
        values["reference"] = values.get("bill_number") or values.get("bill_reference") or values.get("account_number")
    elif document["kind"] == "invoice" and values.get("reference") is None:
        values["reference"] = values.get("invoice_reference")
    return {"id": None, "document_id": document["id"], "tenant_id": tenant_id, "category": document["category"],
            "kind": document["kind"], "vendor_id": vendor["id"] if vendor else None,
            "supplier_name": values.get("supplier"), "invoice_number": values.get("invoice"),
            "reference_number": values.get("reference"), "buyer_name": values.get("customer"),
            "invoice_date": _day(values.get("date")), "due_date": _day(values.get("due")),
            "currency": values.get("currency"), "total_amount": _money(values.get("total")),
            "subtotal": _money(values.get("subtotal")), "tax_amount": _money(values.get("tax")),
            "discount": _money(values.get("discount")), "snapshot": snapshot, "revision_number": None,
            "validation_status": "passed", "is_current": True, "excluded_at": None}


def journal(db, tenant_id, document: Mapping, fields, vendor: Mapping | None, account: Mapping | None) -> dict:
    """The journal posting this bill would write with the proposed account, and its plan hash (the posting
    preview's ``planHash``), or ``{"error", "message"}`` when posting would refuse it. Reads only."""
    import main  # noqa: F401  the route modules import from main, which imports every route: main first
    from services.routes.erp import documents as erp
    from services.routes.erp import posting
    try:
        with db.transaction():
            record = _record(db, tenant_id, document, fields, vendor)
            if str(record["currency"] or "").strip().upper() != LEDGER_CURRENCY:
                raise HTTPException(409, "Posting supports MYR only.")
            if record["total_amount"] is None:
                raise HTTPException(422, "The document has no total amount.")
            posting.refuse_if_typed_copy(db, tenant_id, record)
            on = record["invoice_date"]
            if on is None:
                raise HTTPException(422, "The document has no date, so the journal has no date.")
            plan = posting.plan_for_scanned(db, tenant_id, record, account["accountId"] if account else None)
            ids = [str(line.account_id) for line in plan.lines]
            names = {str(row["id"]): row for row in db.execute(
                "SELECT id,code,name FROM ledger_accounts WHERE tenant_id=%s AND id=ANY(%s::uuid[])",
                (tenant_id, ids)).fetchall()}
            lines = [{"accountId": str(line.account_id), "code": names[str(line.account_id)]["code"],
                      "name": names[str(line.account_id)]["name"], "debit": erp.money(line.debit),
                      "credit": erp.money(line.credit)} for line in plan.lines]
            plan_hash = erp._scanned_plan_hash(on, ((line.account_id, line.debit, line.credit) for line in plan.lines))
            return {"journalDate": on.isoformat(), "lines": lines, "planHash": plan_hash}
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get("message", "Refused.")
        return {"error": f"HTTP_{exc.status_code}", "message": str(detail)[:300]}
    except ValueError as exc:
        return {"error": "RECORD_REFUSED", "message": str(exc)[:300]}


def _summary(result: Mapping) -> dict:
    """A fact as the proposal stores it: passed and codes. Details stay out (they can carry document text)."""
    return {"passed": result.get("passed") is True, "codes": list(result.get("codes") or [])}


def _period_open(db, tenant_id, snap, inputs: Mapping) -> dict:
    if str(inputs.get("currency") or "").upper() != LEDGER_CURRENCY:
        return {"passed": False, "codes": ["currency_not_myr"]}
    if inputs.get("date") is None:
        return {"passed": False, "codes": ["no_date"]}
    try:
        with db.transaction():
            ok = period_open(FactContext(db=db, tenant_id=tenant_id, snapshot=snap or {}, inputs=inputs))
    except Exception:  # a period that cannot be read is not open
        log.warning("bills shadow: the period check failed", exc_info=True)
        return {"passed": False, "codes": ["check_unavailable"]}
    return {"passed": ok is True, "codes": [] if ok is True else ["period_not_open"]}


def _from_reasons(name: str, reasons) -> dict:
    """``lane_on`` or ``under_limit`` for one step, read from the engine's reasons for its nearest lane."""
    for reason in reasons:
        parts = str(reason).split(":")
        if len(parts) >= 2 and parts[1] == name:
            return {"passed": parts[0] == "passed", "codes": [] if parts[0] == "passed" else [":".join(parts[2:])
                                                                                              or "failed"]}
    return {"passed": False, "codes": [next((str(r) for r in reasons if str(r).startswith(("stop:", "ceiling:"))),
                                            policy.NO_LANE) if reasons else policy.NO_LANE]}


def decide_steps(db, tenant_id, inputs: Mapping, snap: Mapping | None, account: Mapping | None) -> list[dict]:
    """The tier, lane and reasons ``decide()`` gives each step of the chain under the company's policy."""
    registry = default_registry()
    out = []
    for step, name in STEPS:
        action = registry.action(name)
        if action is None or snap is None:
            decision = policy.decide(action or _Missing(name), {}, None)
        else:
            try:
                facts = policy_store.gather_facts(db, tenant_id, action, inputs, snap)
            except Exception:  # facts that cannot be read leave the step with a person
                log.warning("bills shadow: facts for %s could not be read", name, exc_info=True)
                facts = {}
            decision = policy.decide(action, facts, snap)
        arguments: dict[str, Any] = {"documentId": inputs["documentId"]}
        if step == "post":
            arguments["accountId"] = account["accountId"] if account else None
        else:
            arguments["expectedContentRevision"] = inputs["contentRevision"]
        out.append({"step": step, "action": name, "arguments": arguments, "tier": decision.tier,
                    "lane": decision.lane, "reasons": list(decision.reasons),
                    "laneOwnerId": str(decision.lane_owner_id) if decision.lane_owner_id else None,
                    "policy": dict(decision.policy) if decision.policy else None})
    return out


class _Missing:
    """An action the registry no longer has: decided with no policy, so tier 3."""

    effect_class = "ledger"

    def __init__(self, name: str):
        self.name = name


def build(db, tenant_id, document: Mapping, snap: Mapping | None) -> dict:
    """Everything one shadow proposal holds, for one ready document. Reads only."""
    document_id, revision = str(document["id"]), int(document["content_revision"])
    fields = suppliers.current_fields(db, tenant_id, document_id)
    vendor, supplier_codes, name = suppliers.linked_supplier(db, tenant_id, document, fields)
    with db.transaction():
        suggestion = account_suggestions.suggestions(db, tenant_id, document, name)
    account = proposed_account(suggestion)
    plan = journal(db, tenant_id, document, fields, vendor, account)
    values = {}
    try:
        values = _values(fields)
    except ValueError:
        pass
    amount = _money(values.get("total"))
    inputs = {"documentId": document_id, "contentRevision": revision, "agent_key": AGENT,
              "amount": None if amount is None else f"{amount:.2f}", "date": _day(values.get("date")),
              "currency": values.get("currency"), "accountId": account["accountId"] if account else None}
    steps = decide_steps(db, tenant_id, inputs, snap, account)
    # The readers the live lane was confirmed with (AG-38), so model_unchanged here is the lane's own answer.
    reader_snap = policy_store._facts_snapshot(snap, bill_prepare.ACTION) if snap else snap
    controls_facts = controls.explain(db, tenant_id, document_id, snapshot=reader_snap)
    facts = {
        "supplier_known": {"passed": not supplier_codes, "codes": list(supplier_codes)},
        "period_open": _period_open(db, tenant_id, snap, inputs),
        **{key: _summary(controls_facts[key]) for key in controls.NAMES},
    }
    for computed in COMPUTED:
        per_step = {step["step"]: _from_reasons(computed, step["reasons"]) for step in steps}
        facts[computed] = {"passed": all(item["passed"] for item in per_step.values()),
                           "codes": [f"{step}:{code}" for step, item in per_step.items() for code in item["codes"]]}
    return {
        "shape": SHAPE, "documentId": document_id, "contentRevision": revision,
        "supplier": {"id": str(vendor["id"]) if vendor else None, "known": not supplier_codes,
                     "postedBills": suppliers.history(db, tenant_id, vendor, document_id) if vendor else 0},
        "account": account, "accountSuggestion": suggestion.get("status"),
        "journal": plan, "planHash": plan.get("planHash"),
        "facts": {key: facts[key] for key in COMMON_FACTS},
        "steps": steps,
    }


def chain_tier(steps) -> str:
    """The row's tier: the step that needs the most human control decides it."""
    return max((step["tier"] for step in steps), key=lambda tier: policy.RANK[tier])


# ------------------------------------------------------------------------------------------------ acting

class _NotActed(Exception):
    """The bill cannot be posted, or prepared for one approver: everything written for it is rolled back."""


def _lane_live(snap: Mapping | None) -> bool:
    """Whether any lane that could act on a bill, by submitting or by posting it, is live."""
    return any(policy.lane_status(lane, snap)[0] for lane in (snap or {}).get("definitions", {}).values()
               if lane.action in (bill_prepare.ACTION, POST_ACTION))


def _posting_lane(step: Mapping, snap: Mapping | None):
    """The lane that lets the agents post this bill: tier 2, under a policy row, and covering the two steps before the
    posting. None when there is none."""
    lane = (snap or {}).get("definitions", {}).get(step["lane"])
    if step["tier"] != "tier2" or not step["policy"] or lane is None or lane.action != POST_ACTION:
        return None
    return lane if set(dict(lane.covers)) == {name for _step, name in STEPS if name != POST_ACTION} else None


def runnable(step: Mapping) -> bool:
    """The policy lets the agent submit: tier 1, under a policy row, through ``bill.prepare``."""
    return step["action"] == bill_prepare.ACTION and step["tier"] == "tier1" and bool(step["policy"]) \
        and step["lane"] == bill_prepare.NAME


def _sent_back(db, tenant_id, document_id) -> bool:
    return db.execute("""SELECT 1 FROM review_decisions WHERE tenant_id=%s AND document_id=%s::uuid
        AND decision IN ('returned','rejected') LIMIT 1""", (tenant_id, str(document_id))).fetchone() is not None


def verified_fields(document: Mapping, fields) -> list[dict]:
    """The bill's required fields that are verified against the page: which field, on which pages, and the value of
    dates and amounts."""
    from services.review import readiness
    keyed = readiness.fields_by_key(fields)
    out = []
    for key in readiness.required_fields(document):
        row = readiness._required_row(document, keyed, key)
        if row is None or readiness._value(row) is None or not readiness.field_is_verified(row):
            continue
        pages = sorted({item["page"] for item in row.get("evidence") or []
                        if isinstance(item, dict) and isinstance(item.get("page"), int)})
        out.append({"key": key, "fieldId": str(row["id"]), "pages": pages,
                    "value": str(readiness._value(row)) if key in SHOWN_VALUES else None})
    return out


def _check_for_people(db, tenant_id, document: Mapping, proposal: Mapping) -> None:
    """What only a person may take further, whichever lane would act."""
    if not proposal["planHash"]:
        raise _NotActed(NO_JOURNAL)
    if _sent_back(db, tenant_id, document["id"]):
        raise _NotActed(SENT_BACK_BEFORE)


def _post(db, tenant_id, agent: Mapping, document: Mapping, proposal: Mapping, evidence: Mapping, run_id,
          lane) -> dict:
    """Submit, approve and post the bill, each step by its own agent. Raises when any of them cannot be done. The three
    rows are stored first: a covered step runs only beside its own posting, still pending."""
    from services.agents import runner
    _check_for_people(db, tenant_id, document, proposal)
    registry, plan = default_registry(), proposal["journal"]
    [posting] = [step for step in proposal["steps"] if step["action"] == POST_ACTION]
    decided = policy.Decision(tier=posting["tier"], lane=posting["lane"], reasons=tuple(posting["reasons"]),
                              lane_owner_id=posting["laneOwnerId"], policy=posting["policy"])
    rows = []
    for step in proposal["steps"]:
        action, last = registry.action(step["action"]), step is posting
        actor = agent if last else _agent(db, tenant_id, dict(lane.covers)[step["action"]])
        if action is None or actor is None:
            raise _NotActed(f"{step['action']}:unavailable")
        decision = decided if last else policy.cover(decided, lane, action)
        rows.append((actor, ledger.append_action(
            db, actor, action=action.name, effect_class=action.effect_class, tier=decision.tier, mode=LIVE,
            subject=(SUBJECT, str(document["id"])), arguments=step["arguments"],
            # The journal is what the daily caps read the amount from, and what the posting has to match.
            proposal={"documentId": str(document["id"]), "journalDate": plan["journalDate"],
                      "lines": plan["lines"]} if last else None,
            plan_hash=proposal["planHash"] if last else None,
            evidence={**evidence, **({"facts": proposal["facts"], "supplier": proposal["supplier"],
                                      "account": proposal["account"]} if last else {})},
            lane=decision.lane, lane_owner_id=decision.lane_owner_id, reasons=decision.reasons,
            policy=decision.policy, run_id=run_id)))
    for actor, row in rows:
        try:
            done = runner.execute_as_agent(db, actor, row["id"])
        except runner.RunnerRefusal as refused:
            raise _NotActed(f"{row['action']}:refused:{refused.code}") from None
        if done.status != "executed":
            raise _NotActed(f"{row['action']}:failed:{done.error_code}")
    submitted, approved, posted = (str(row["id"]) for _actor, row in rows)
    return {"submitActionId": submitted, "approveActionId": approved, "postActionId": posted,
            "journalId": str(done.result["journalId"])}


def _act(db, tenant_id, agent: Mapping, document: Mapping, proposal: Mapping, evidence: Mapping, run_id,
         not_posted: str | None) -> dict:
    """Submit the bill as the agent and ask a local admin to approve and post it. Raises when either cannot be done.
    ``not_posted``: why the agents tried to post it and could not."""
    from services.agents import runner
    submit = proposal["steps"][0]
    _check_for_people(db, tenant_id, document, proposal)
    current = suppliers.current_fields(db, tenant_id, document["id"])
    fields, amount = verified_fields(document, current), _money(_values(current).get("total"))
    if amount is None or amount <= 0:  # it could not be counted against the daily total
        raise _NotActed(NO_AMOUNT)
    action = default_registry().action(bill_prepare.ACTION)
    if action is None:
        raise _NotActed("action_not_registered")
    row = ledger.append_action(
        db, agent, action=action.name, effect_class=action.effect_class, tier=submit["tier"], mode=LIVE,
        subject=(SUBJECT, str(document["id"])), arguments=submit["arguments"],
        evidence={**evidence, "amount": f"{amount:.2f}"}, lane=submit["lane"],
        lane_owner_id=submit["laneOwnerId"], reasons=submit["reasons"], policy=submit["policy"], run_id=run_id)
    done = runner.execute_as_agent(db, agent, row["id"])
    if done.status != "executed":
        raise _NotActed(f"failed:{done.error_code}")
    account = proposal["account"]
    ask = runner.propose(
        db, agent, bill_prepare.APPROVAL,
        {**submit["arguments"], "accountId": account["accountId"] if account else None}, run_id=run_id,
        evidence={**evidence, "document": {"id": str(document["id"]), "contentRevision": proposal["contentRevision"],
                                           "pageCount": document["page_count"],
                                           "file": f"/api/documents/{document['id']}/file"},
                  "fields": fields, "facts": proposal["facts"], "submittedBecause": list(submit["reasons"]),
                  "notPostedBecause": [not_posted] if not_posted else list(proposal["steps"][-1]["reasons"]),
                  "supplier": proposal["supplier"], "account": account, "submitActionId": str(row["id"])})
    if ask["plan_hash"] != proposal["planHash"]:
        raise _NotActed(JOURNAL_DIFFERS)
    return {"submitActionId": str(row["id"]), "approvalActionId": str(ask["id"])}


def _attempt(db, tenant_id, document: Mapping, work) -> tuple[dict | None, str | None]:
    """(what ``work`` did, or None; why not, or None). When it is not done, its savepoint leaves nothing behind."""
    from services.agents import runner
    try:
        with db.transaction():
            return work(), None
    except _NotActed as why:
        reason = str(why)
    except runner.RunnerRefusal as refused:
        reason = f"refused:{refused.code}"
    log.warning("BILLS_AGENT_NOT_ACTED tenant=%s document=%s why=%s", tenant_id, document["id"], reason)
    return None, reason


# ------------------------------------------------------------------------------------------------ writing

def _lock(db, tenant_id, document_id) -> None:
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{JOB_TYPE}:{tenant_id}:{document_id}",))


def _snapshot(db, tenant_id) -> Mapping | None:
    try:
        with db.transaction():
            return policy_store.snapshot(db, tenant_id)
    except Exception:  # no policy: every step is tier 3 with "stop:policy_unavailable"
        log.warning("bills shadow: the policy could not be loaded for company %s", tenant_id, exc_info=True)
        return None


def propose(db, tenant_id, document_id, revision: int, *, job_id=None) -> dict:
    """Store the one shadow proposal for this document and revision, in the caller's transaction. Safe to run again:
    a second call for the same revision stores nothing. Returns what it did.

    The locks follow ``policy_store.LOCK_ORDER``: the stops, the policy, this job's own, the agent log, then the bill's
    row. The policy's is shared and taken for every bill: whether a lane is live is not known yet, and a lock that comes
    earlier in the order cannot be taken later."""
    policy_store.share_stops(db, tenant_id)
    policy_store.share_policy(db, tenant_id)
    _lock(db, tenant_id, document_id)
    if _stopped(db, tenant_id):
        return {"status": STOPPED}
    document = _eligible(db, tenant_id, document_id, revision)
    if document is None:
        return {"status": NOT_READY}
    if _proposed(db, tenant_id, document_id, revision):
        return {"status": ALREADY_PROPOSED}
    agent = _agent(db, tenant_id)
    if agent is None:
        return {"status": NO_AGENT_USER}
    snap = _snapshot(db, tenant_id)
    if _lane_live(snap):
        # One bill of a company at a time from here, so two workers cannot both take the last of a daily cap: the
        # policy and today's usage are read afresh under the lock every decision is written under.
        ledger.lock(db, tenant_id)
        snap = _snapshot(db, tenant_id)
        # No person edits the bill between the facts and the last step.
        db.execute("SELECT id FROM documents WHERE id=%s AND tenant_id=%s FOR UPDATE", (str(document_id), tenant_id))
        document = _eligible(db, tenant_id, document_id, revision)
        if document is None:
            return {"status": NOT_READY}
    proposal = build(db, tenant_id, document, snap)
    run = db.execute("""INSERT INTO agent_runs(tenant_id, agent_key, agent_user_id, job_id, trigger_kind, subject_type,
            subject_id, mode, model, provider, status, finished_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NULL, NULL, 'succeeded', clock_timestamp()) RETURNING id""",
                     (tenant_id, AGENT, agent["id"], job_id, TRIGGER, SUBJECT, str(document_id), MODE)).fetchone()
    steps = proposal["steps"]
    evidence = {"trigger": TRIGGER, "jobId": str(job_id) if job_id else None, "modelCalls": 0,
                "supplierPostedBills": proposal["supplier"]["postedBills"]}  # modelCalls as AG-11 records it
    args = (db, tenant_id, agent, document, proposal, evidence, run["id"])
    posted = acted = not_posted = why_not = None
    lane = _posting_lane(steps[-1], snap)
    if lane is not None:
        posted, not_posted = _attempt(db, tenant_id, document, lambda: _post(*args, lane))
    if not posted and runnable(steps[0]):
        acted, why_not = _attempt(db, tenant_id, document, lambda: _act(*args, not_posted))
    acted = posted or acted
    if acted:
        db.execute("UPDATE agent_runs SET mode=%s WHERE id=%s AND tenant_id=%s", (LIVE, run["id"], tenant_id))
    ref = next((step["policy"] for step in steps if step["policy"]), None)
    row = ledger.append_action(
        db, agent, action=ACTION, effect_class=EFFECT_CLASS, tier=chain_tier(steps), mode=MODE,
        subject=(SUBJECT, str(document_id)),
        arguments={"documentId": str(document_id), "contentRevision": int(revision)}, proposal=proposal,
        evidence={**evidence, **({"acted": acted} if acted else {}), **({"notActed": why_not} if why_not else {}),
                  **({"notPosted": not_posted} if not_posted else {})},
        lane=None, reasons=[f"{step['step']}:{step['tier']}" + (f":{step['lane']}" if step["lane"] else "")
                            for step in steps],
        policy=ref, run_id=run["id"], plan_hash=proposal["planHash"])
    return {"status": "proposed", "actionId": str(row["id"]), "runId": str(run["id"]), "tier": row["tier"],
            **({"submitted": True, **acted} if acted else {}), **({"posted": True} if posted else {})}


def _connect():
    from database.connection import connect
    return connect()


def run(job: dict) -> dict:
    """The dispatcher's entry point for one queued document. With ``AGENTS`` off it reads nothing."""
    if not _enabled():
        return {"status": AGENTS_OFF}
    payload = job.get("payload") or {}
    with _connect() as db, db.transaction():
        return propose(db, job["tenant_id"], payload["documentId"], int(payload["contentRevision"]),
                       job_id=job.get("id"))
