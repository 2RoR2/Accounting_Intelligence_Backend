"""The ``bill.prepare`` lane (plan 4.5 item 1 and 5.5; AG-28, docs/specs/AG-28.md): the Bills agent submits a clean
supplier bill for approval, so one person approves and posts it instead of two people handling it.

| Lane | What runs | Tier | Facts beyond ``lane_on`` | Limit |
|---|---|---|---|---|
| ``bill.prepare`` | ``document.submit_for_review`` (a status change; no journal) | 1 | the six in ``FACTS`` | None |

The bill itself stays at tier 3: a local admin approves and posts it. An agent never does. The Bills playbook
(``services/agents/playbooks/bills.py``) submits the bill and puts one ``document.approve_and_post`` proposal in the
local admin's queue. A bill that fails any fact, one the 1-in-20 spot check picks included, goes to an accountant.

"Two people above RM X" (4.8, ``validation_rules.approval_limit_amount``) is the amount above which the accountant
submits: the policy engine answers tier 3 at or above it. The company's daily caps apply too, as to every lane.

Like every lane it is off for every company until a local admin switches it on and confirms its figures
(``policy_store.set_lane``). Nothing in this package switches it on.
"""
from __future__ import annotations

from services.agents.lanes import Lane

NAME = "bill.prepare"
ACTION = "document.submit_for_review"
APPROVAL = "document.approve_and_post"  # what the local admin is then asked to approve; never run by an agent
FACTS = ("supplier_known", "fields_verified", "no_flags", "period_open", "not_sampled", "model_unchanged")

LANES = (
    Lane(name=NAME, action=ACTION, tier="tier1", facts=FACTS, limit=None, start_sample="new_lane",
         description="Submit a clean supplier bill for approval, so one local administrator approves and posts it. "
                     "Posts no journal; a local administrator returns or rejects the bill in review."),
)


def approval_figures(db, tenant_id) -> dict:
    """The package's measure, read only: the one-step approvals people made on the Bills agent's proposals.

    ``medianSeconds`` is the active time of the bill's review sessions (the ``workload.review_session`` rows the review
    page records) between the proposal and its approval. ``withoutOpening`` counts approvals with no such session, so
    until the approval screen records sessions (FE-02) every approval counts as not opened."""
    from services.routes.reporting.workload import REVIEW_SESSION
    row = db.execute("""
        WITH approvals AS (
            SELECT a.id, a.subject_id, a.created_at AS asked_at, e.created_at AS approved_at
            FROM agent_actions a JOIN agent_action_events e ON e.tenant_id=a.tenant_id AND e.action_id=a.id
                AND e.event_type='approved'
            WHERE a.tenant_id=%(tenant)s AND a.agent_key='bills' AND a.action=%(action)s AND a.mode='live'
              AND EXISTS (SELECT 1 FROM agent_action_events x WHERE x.tenant_id=a.tenant_id AND x.action_id=a.id
                  AND x.event_type='executed')),
        timed AS (
            SELECT p.id, (SELECT sum((l.details::jsonb->>'activeSeconds')::numeric) FROM audit_logs l
                WHERE l.tenant_id=%(tenant)s AND l.action=%(session)s AND l.resource=p.subject_id
                  AND l.created_at BETWEEN p.asked_at AND p.approved_at) AS seconds
            FROM approvals p)
        SELECT count(*) AS approvals, count(*) FILTER (WHERE seconds IS NULL) AS unopened,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) AS median FROM timed""",
                     {"tenant": tenant_id, "action": APPROVAL, "session": REVIEW_SESSION}).fetchone()
    total, unopened = row["approvals"], row["unopened"]
    return {"approvals": total, "withoutOpening": unopened,
            "withoutOpeningRate": round(unopened / total, 4) if total else None,
            "medianSeconds": None if row["median"] is None else round(float(row["median"]), 1)}
