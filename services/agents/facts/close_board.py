"""The fact behind the close board's lane (AG-34, docs/specs/AG-34.md), worked out from the books for the step named."""
from __future__ import annotations

from services.close import board


def close_step_proven(ctx) -> bool:
    """The step's coded check passes now, and a current, reviewed evidence pack of the same task proves it."""
    step_id = ctx.inputs.get("stepId")
    return bool(step_id) and board.provable(ctx.db, ctx.tenant_id, step_id)


FACTS = {"close_step_proven": close_step_proven}
