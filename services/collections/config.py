"""Collections settings in one place: reminder stages, note types and limits.

Stages follow the days the customer's oldest overdue invoice is past its due date. Change the thresholds here only;
the ranking, the reminder drafts, the inbox and the tests read them from this module.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    first_day: int  # the first day overdue this stage applies to (inclusive)


# friendly 1-14 days overdue, firm 15-44, final 45 and over.
STAGES = (
    Stage('friendly', 'Friendly reminder', 1),
    Stage('firm', 'Firm reminder', 15),
    Stage('final', 'Final reminder', 45),
)
CHANNELS = ('email', 'whatsapp')
LANGUAGES = ('en', 'ms')

NOTE_ACTION = 'COLLECTIONS_NOTE'
NOTE_TYPES = ('promise', 'dispute', 'reminder', 'note', 'resolved')
NOTE_CHANNELS = ('email', 'whatsapp', 'phone', 'letter', 'other')
NOTE_TEXT_LIMIT = 500
NOTES_SHOWN = 50
PROMISE_HORIZON_DAYS = 6  # "promised this week": promised dates from as-of to as-of + 6 days


def stage_for(days_overdue: int) -> Stage | None:
    """The reminder stage for the oldest overdue invoice; None when nothing is overdue yet."""
    found = None
    for stage in STAGES:
        if days_overdue >= stage.first_day:
            found = stage
    return found


def stage_ranges() -> list[dict]:
    """The thresholds as the API shows them, e.g. friendly 1-14, firm 15-44, final 45+."""
    ranges = []
    for index, stage in enumerate(STAGES):
        last = STAGES[index + 1].first_day - 1 if index + 1 < len(STAGES) else None
        ranges.append({'key': stage.key, 'label': stage.label, 'fromDay': stage.first_day, 'toDay': last})
    return ranges
