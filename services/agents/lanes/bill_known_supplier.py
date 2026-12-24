"""The ``bill.known_supplier`` lane (plan 4.5 item 1 and 5.5; AG-16, docs/specs/AG-16.md): agents submit, approve and
post a clean bill of a supplier whose bills people have posted exactly as proposed, at tier 2.

| Lane | What runs | Tier | Facts beyond ``lane_on`` | Limit |
|---|---|---|---|---|
| ``bill.known_supplier`` | ``document.post_bill``: one journal | 2 | the eight in ``FACTS`` | the amount limit |

One switch gives one permission: the posting. The two status changes that come before it are ``covers``: the Bills
agent submits and the Controls agent approves, so the approver is never the submitter. Each runs only beside its own
posting, decided in this lane for the same bill in the same run and still to be carried out
(``runner.execute_as_agent``). ``document.approve_and_post`` stays closed to agents.

The Bills playbook (``services/agents/playbooks/bills.py``) carries out all three steps or none. A bill that fails a
fact goes to one approver (``bill.prepare``) or to an accountant, with the reasons. A person reviews what was posted in
the daily batch (AG-17), and a local administrator reverses a journal.

``supplier_level`` is the lane's own fact: on the supplier's last 3 bills in a row, people posted what the agent had
proposed. A bill an agent posted never counts towards it. ``payee_account_same`` (FIXES-18E): the printed bank account is
one stored at an earlier approval; a bill whose account is not known goes to a person.

Like every lane it is off for every company until a local admin switches it on and confirms its figures
(``policy_store.set_lane``). Nothing in this package switches it on.
"""
from __future__ import annotations

from services.agents.lanes import Lane

NAME = "bill.known_supplier"
ACTION = "document.post_bill"
FACTS = ("supplier_known", "fields_verified", "no_flags", "period_open", "not_sampled", "model_unchanged",
         "supplier_level", "payee_account_same")
COVERS = (("document.submit_for_review", "bills"), ("document.approve_under_policy", "controls"))

LANES = (
    Lane(name=NAME, action=ACTION, tier="tier2", facts=FACTS, limit="amount", start_sample="new_lane", covers=COVERS,
         description="Submit, approve and post a clean bill of a supplier whose last 3 bills people posted exactly as "
                     "proposed. Posts one journal; a local administrator reverses it."),
)
