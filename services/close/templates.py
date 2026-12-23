"""The default close template (AG-34, docs/specs/AG-34.md): which steps a month-end has, who owns each, when it is due.

Two kinds of step:

- ``check``: one of the coded checks of ``services/close/checks.py``. It can be done only while its check passes. Where
  an evidence pack exists for the task (``pack``), the Close agent may tick it; everywhere else a person does.
- ``person``: work the books cannot show (fixed assets, payroll, the final review). Only a person signs it.

The owners and the due days are recommended defaults, for the owner to confirm. ``due`` counts calendar days after the
period's last day. Templates a firm edits on screen are left for later.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

AGENT_OWNER = "agent"
ACCOUNTANT = "accountant"
LOCAL_ADMIN = "local_admin"
FINAL_REVIEW = "final_review"


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    kind: str  # "check" or "person"
    position: int
    due: int
    owner: str = ACCOUNTANT
    blocking: bool = True  # must be done before the board is ready; for a check, the same as in checks.py
    pack: str | None = None  # the evidence template that proves this very task
    optional: bool = False  # listed only when its check applies to the period


STEPS = (
    Step("documents_reviewed", "All documents reviewed", "check", 10, 3),
    Step("records_posted", "Nothing approved but unposted", "check", 20, 4),
    Step("bank_matched", "Every bank line matched", "check", 30, 4),
    # The only check with a matching evidence pack today (EVD-01), so the only step the Close agent owns.
    Step("reconciliation_done", "Bank reconciliation completed", "check", 40, 5, AGENT_OWNER, pack="bank_reconciliation"),
    Step("bank_cash_positive", "No negative bank or cash balance", "check", 50, 5),
    Step("contact_balances", "No customer in credit or supplier in debit", "check", 60, 5, blocking=False),
    Step("suspense_empty", "Suspense and clearing accounts empty", "check", 70, 5),
    Step("recurring_present", "Expected recurring bills received", "check", 80, 3, blocking=False),
    Step("fraud_explained", "No unexplained Fraud Shield warnings", "check", 90, 4),
    Step("agent_postings_reviewed", "Agent postings reviewed", "check", 100, 4, optional=True),
    Step("fixed_assets", "Fixed assets and depreciation checked", "person", 200, 5),
    Step("payroll", "Payroll recorded and checked", "person", 210, 5),
    Step(FINAL_REVIEW, "Final review", "person", 900, 7, LOCAL_ADMIN),
)
BY_KEY: Mapping[str, Step] = {step.key: step for step in STEPS}
UNKNOWN_CHECK_POSITION = 150  # after the known checks, before the steps a person signs


def step_for(key: str, check: Mapping | None = None) -> Step:
    """The template's step, or one made for a check a later package added: a person's, until the template names it."""
    known = BY_KEY.get(key)
    if known:
        return known
    return Step(key, str((check or {}).get("title") or key.replace("_", " ").capitalize()), "check",
                UNKNOWN_CHECK_POSITION, 5, blocking=bool((check or {}).get("blocking", True)), optional=True)
