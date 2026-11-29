"""Senior review: deterministic checks of posted books that flag what an experienced senior accountant would question.

Nothing here posts, changes or hides a record. Every finding carries its evidence (the record and the history it was
compared with) and a suggested next step; a person decides "Looks fine" or "Needs follow-up", and that decision is
the only write (one `audit_logs` row). Behind AI_ASSIST like the other AI features, although no model is used.

    config      every threshold in one place
    detectors   the seven checks as pure functions over plain records (unit-tested without a database)
    books       tenant-scoped reads of posted journals, bills, payments and contact balances
    review      findings for a period, decisions, and the AI Inbox items
"""
