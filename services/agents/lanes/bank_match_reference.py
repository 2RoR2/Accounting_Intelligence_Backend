"""The ``bank.match.reference`` lane (plan 5.5; AG-15, docs/specs/AG-15.md): the Bank agent confirms a bank match
whose amount, currency and reference agree exactly, at tier 1.

| Lane | What runs | Tier | Facts beyond ``lane_on`` | Limit |
|---|---|---|---|---|
| ``bank.match.reference`` | ``bank.confirm_match`` (a status change; no journal) | 1 | ``bank_reference_match`` | None |

``bank_reference_match`` (``services/agents/facts/bank.py``, AG-11) works the answer out again from the database for
the line and record the proposal names: the record is one the matching rules propose for the line, it is the only
open record of the line's amount, currency and direction, and the line is the only open line of that amount. The
records it counts are current, approved and not set aside; the lines are in a confirmed import, unmatched, not
ignored and not coded.

The Bank playbook (``services/agents/playbooks/bank.py``) adds what every match lane needs before the agent acts:
- the candidate the matching rules stored for the pair;
- the exact rule run again now;
- the reconciliation period still open.

The runner adds the rest:
- the plan hash, so the record is the same revision as when it was proposed;
- the line still unmatched;
- the record not set aside.

Like every lane it is off for every company until a local admin switches it on and confirms its figures
(``policy_store.set_lane``). Nothing in this package switches it on. The plan's precondition, the shadow threshold met
on the demo company (AG-12's report, section ``live`` and lane ``bank.match.reference``), is a person's decision.
"""
from __future__ import annotations

from services.agents.lanes import Lane

NAME = "bank.match.reference"
ACTION = "bank.confirm_match"
FACT = "bank_reference_match"

LANES = (
    Lane(name=NAME, action=ACTION, tier="tier1", facts=(FACT,), limit=None, start_sample="new_lane",
         description="Confirm a bank match whose amount, currency and reference agree exactly, with one record "
                     "for the line and one line for the record. Posts no journal; a person reverses it with a "
                     "reason."),
)
