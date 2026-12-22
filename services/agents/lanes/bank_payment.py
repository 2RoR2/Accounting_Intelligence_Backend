"""The ``bank.payment`` lane (plan 5.5; AG-26, docs/specs/AG-26.md): the Bank agent posts the payment journal of a
confirmed match, at tier 2.

| Lane | What runs | Tier | Facts beyond ``lane_on`` and ``under_limit`` | Limit |
|---|---|---|---|---|
| ``bank.payment`` | ``bank.post_matched_payment`` (a journal) | 2 | ``payment_one_full_bill``, ``payment_match_trusted``, ``payment_line_not_flagged``, ``period_open`` | The company's amount limit |

The payment has already left the bank: the line is on a confirmed statement. The agent records it and never starts one.

The facts are in ``services/agents/facts/bank_payments.py``, the work in ``services/agents/playbooks/bank_payments.py``.
A partial, split or many-to-one payment never passes ``payment_one_full_bill``, so a local admin always decides it.

Like every lane it is off for every company until a local admin switches it on and confirms its figures
(``policy_store.set_lane``). Nothing in this package switches it on.
"""
from __future__ import annotations

from services.agents.lanes import Lane

NAME = "bank.payment"
ACTION = "bank.post_matched_payment"
FACTS = ("payment_one_full_bill", "payment_match_trusted", "payment_line_not_flagged", "period_open")

LANES = (
    Lane(name=NAME, action=ACTION, tier="tier2", facts=FACTS, limit="amount", start_sample="new_lane",
         description="Post the payment journal for a bank line that pays one posted bill in full, when a person made "
                     "the match or its match lane has proved itself in this company. A person checks it afterwards; "
                     "a local admin reverses the journal."),
)
