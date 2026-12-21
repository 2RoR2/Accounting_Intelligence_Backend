"""Near-match supplier links, in shadow mode (plan 5.13 use 1; RAG-01, docs/specs/RAG-01.md).

For each supplier bill whose supplier name matches no supplier on the company's list (``supplier_known`` fails with
``supplier_not_known``), the Bills agent looks for the supplier the bill probably belongs to
(``services/agents/retrieval/suppliers.py``: the tax number printed on the bill first, then the name with company
endings removed) and stores ONE tier 3 proposal to link the best candidate, per content revision of the document.
A person links. Nothing else changes: the document, its record and the supplier list are not touched, and
``supplier_known`` keeps failing until a person links the supplier or adds it. A near match never makes
``supplier_known`` pass.

No proposal is stored when no candidate reaches the threshold, or when the top is shared (two suppliers with the
same tax number, or the same best name score): a person picks the supplier in review, as today.

The proposal is one ``agent_actions`` row with ``mode='shadow'``, tier 3, ``effect_class='draft'`` and the action
``supplier.link_near_match``, which is deliberately not a registered action: the runner refuses to approve or run
it (``AGENT_ACTION_SHADOW``, ``AGENT_ACTION_UNKNOWN``). It holds ids, scores and bases only: the names stay in the
document and the supplier list. Each run that proposes writes one ``agent_runs`` row with no model and no tokens.

The dispatcher finds this playbook by folder (AG-08). ``queue()`` adds one job for a company; with ``AGENTS`` off,
the company stopped or the Bills agent paused, it adds nothing, and ``run()`` returns before reading anything. A run
looks at up to ``MAX_DOCUMENTS_PER_RUN`` ready bills, newest first.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime

from services.agents import ledger, policy_store
from services.agents.facts import suppliers as supplier_facts
from services.agents.playbooks import bills
from services.agents.retrieval import suppliers as retrieval

log = logging.getLogger(__name__)

JOB_TYPE = "supplier_link.shadow"
AGENT = "bills"
ACTION = "supplier.link_near_match"  # not registered on purpose: a shadow record can never be approved or run
EFFECT_CLASS = "draft"  # writes only agent tables (plan 5.4)
TIER = "tier3"  # always: a person links (plan 5.13)
MODE = "shadow"
SUBJECT = "document"
SHAPE = "supplier.link/1"
MAX_DOCUMENTS_PER_RUN = 200
LOCK = "agent_supplier_link:"
REASON = "near_match_needs_person"

AGENTS_OFF = "agents_off"
STOPPED = "stopped"
NO_AGENT_USER = "no_agent_user"

# Ready supplier bills, as the Bills agent finds them (bills.py), whose current revision has no link proposal yet.
_WAITING = """SELECT d.* FROM documents d
    WHERE d.tenant_id=%(tenant)s AND d.excluded_at IS NULL AND d.category=%(category)s
      AND d.kind = ANY(%(kinds)s) AND d.status = ANY(%(statuses)s)
      AND EXISTS (SELECT 1 FROM raw_extractions re WHERE re.document_id=d.id AND re.is_current)
      AND NOT EXISTS (SELECT 1 FROM agent_actions a WHERE a.tenant_id=d.tenant_id AND a.action=%(action)s
          AND a.subject_type='document' AND a.subject_id=d.id::text
          AND a.proposal->>'contentRevision' = d.content_revision::text)
    ORDER BY d.uploaded_at DESC, d.id
    LIMIT %(limit)s"""


def _enabled() -> bool:
    from services.agents import dispatcher
    return dispatcher.enabled()


def _stopped(db, tenant_id) -> bool:
    found = policy_store.stops(db, tenant_id)
    return bool(found["company"]) or AGENT in found["agents"]


def queue(db, tenant_id, *, created_by=None) -> bool:
    """Ask for a run for one company. Returns whether a job was added: never with ``AGENTS`` off, the company
    stopped or the Bills agent paused, never without an active Bills agent, and never twice while one is waiting
    or running."""
    if not _enabled() or _stopped(db, tenant_id):
        return False
    row = db.execute("""INSERT INTO agent_jobs(tenant_id, agent_key, job_type, dedupe_key, created_by)
        SELECT u.tenant_id, %s, %s, %s, %s FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
        WHERE u.tenant_id=%s AND u.role='agent' AND u.agent_key=%s AND u.status='active'
        ON CONFLICT DO NOTHING RETURNING id""",
                     (AGENT, JOB_TYPE, f"{JOB_TYPE}@company", created_by, tenant_id, AGENT)).fetchone()
    return row is not None


def _agent(db, tenant_id) -> Mapping | None:
    row = db.execute("""SELECT u.* FROM users u JOIN tenants t ON t.id=u.tenant_id AND t.status='active'
        WHERE u.tenant_id=%s AND u.role='agent' AND u.agent_key=%s AND u.status='active'""",
                     (tenant_id, AGENT)).fetchone()
    return dict(row) if row else None


def build(db, actor: Mapping, document: Mapping, *, minimum: float | None = None) -> dict | None:
    """The proposal for one document, or None when the document needs none (its supplier is known or inactive, it
    names no supplier, the list cannot be read) or no single candidate reaches the threshold. Reads only."""
    tenant_id = retrieval.tenant_of(actor)
    fields = supplier_facts.current_fields(db, tenant_id, document["id"])
    _vendor, codes, name = supplier_facts.linked_supplier(db, tenant_id, document, fields)
    if codes != [supplier_facts.NOT_ON_LIST]:
        return None
    floor = retrieval.threshold() if minimum is None else minimum
    found = retrieval.candidates(db, actor, name=name, tax_numbers=retrieval.document_tax_numbers(fields),
                                 minimum=floor)
    chosen = retrieval.best(found)
    if chosen is None:
        return None
    return {"shape": SHAPE, "documentId": str(document["id"]), "contentRevision": int(document["content_revision"]),
            "supplierKnown": {"passed": False, "codes": list(codes)},
            "link": chosen.as_dict(), "candidates": [c.as_dict() for c in found], "threshold": floor}


def process(tenant_id, *, job: Mapping | None = None, connect=None) -> dict:
    """One run for one company: a proposal for each waiting bill that has a single near match."""
    connect = connect or _connect
    proposed = looked = 0
    run_id = None
    with connect() as db, db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (LOCK + str(tenant_id),))
        if _stopped(db, tenant_id):
            return {"proposed": 0, "looked": 0, "skipped": STOPPED}
        actor = _agent(db, tenant_id)
        if actor is None:
            return {"proposed": 0, "looked": 0, "skipped": NO_AGENT_USER}
        waiting = db.execute(_WAITING, {"tenant": tenant_id, "category": bills.CATEGORY,
                                        "kinds": list(bills.BILL_KINDS), "statuses": list(bills.READY_STATUSES),
                                        "action": ACTION, "limit": MAX_DOCUMENTS_PER_RUN}).fetchall()
        for document in waiting:
            looked += 1
            try:
                with db.transaction():
                    proposal = build(db, actor, document)
            except Exception:  # a lookup that fails proposes nothing for this bill; the others go on
                log.warning("supplier link: document %s could not be looked up", document["id"], exc_info=True)
                continue
            if proposal is None:
                continue
            if run_id is None:
                run_id = db.execute("""INSERT INTO agent_runs(tenant_id, agent_key, agent_user_id, job_id,
                        trigger_kind, mode, model, provider)
                    VALUES (%s, %s, %s, %s, %s, %s, NULL, NULL) RETURNING id""",
                                    (tenant_id, AGENT, actor["id"], job and job.get("id"), f"job:{JOB_TYPE}",
                                     MODE)).fetchone()["id"]
            link = proposal["link"]
            ledger.append_action(
                db, actor, action=ACTION, effect_class=EFFECT_CLASS, tier=TIER, mode=MODE,
                subject=(SUBJECT, proposal["documentId"]),
                arguments={"documentId": proposal["documentId"], "contentRevision": proposal["contentRevision"],
                           "vendorId": link["vendorId"]},
                proposal=proposal, evidence={"basis": link["basis"], "score": link["score"], "modelCalls": 0},
                lane=None, reasons=[REASON, f"basis:{link['basis']}"], policy=None, run_id=run_id)
            proposed += 1
        if run_id is not None:
            db.execute("UPDATE agent_runs SET status='succeeded', finished_at=%s WHERE id=%s AND tenant_id=%s",
                       (datetime.now(UTC), run_id, tenant_id))
    log.info("SUPPLIER_LINK_SHADOW tenant=%s looked=%d proposed=%d", tenant_id, looked, proposed)
    return {"proposed": proposed, "looked": looked, "run": str(run_id) if run_id else None}


def _connect():
    from database.connection import connect
    return connect()


def run(job: dict) -> dict:
    """The dispatcher's entry point. With ``AGENTS`` off it reads nothing and stores nothing."""
    if not _enabled():
        return {"proposed": 0, "looked": 0, "skipped": AGENTS_OFF}
    return process(job["tenant_id"], job=job)
