"""The ``close.step_proven`` lane (plan 5.5; AG-34, docs/specs/AG-34.md): the Close agent ticks a coded close step whose
check passes and whose evidence pack is current, at tier 1.

Like every lane it is off for every company until a local admin switches it on (``policy_store.set_lane``). Nothing in
this package switches it on. While it is off, a person signs those steps too.
"""
from __future__ import annotations

from services.agents.lanes import Lane

LANES = (
    Lane(name="close.step_proven", action="close.complete_step", tier="tier1", facts=("close_step_proven",), limit=None,
         start_sample="new_lane",
         description="Mark a close step done when its check passes and a reviewed evidence pack matches the books. "
                     "Changes no ledger entry and never signs off a period; a person reopens the step with a reason."),
)
