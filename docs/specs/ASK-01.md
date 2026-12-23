# ASK-01: Question cards in Ask

Plan round 16. Backend only; the cards on screen are FE-04.

## Package

> - Goal and tier: show ready-made questions grouped by topic, with a plain explanation of each ratio. Tier 1,
>   read only.
> - Touches: `services/assistant/suggestions.py`.
> - Needs: nothing. Parallel with everything. The ratios already exist (`services/assistant/insight_tools.py`:
>   gross and net margin, current ratio, working capital, debtor and creditor days), and so does the cash
>   projection (`services/insights/overview.py`).
> - Done when: the suggestions come back grouped as cash, profit, money owed to us, money we owe and
>   efficiency; every card is answered by an existing tool and by the fallback router with the model off.
> - Measure: each card returns an answer on the demo company with `AI_ASSIST` off and on.

The builder's brief added these files, approved by the coordinator: `services/routes/assistant/routes.py`,
`tests/unit/assistant/test_assistant_golden.py`, `tests/unit/assistant/test_assistant_routes.py`,
`tests/integration/test_assistant_postgres.py`, `docs/api/assistant.md` and this spec.

## What was built

| Part | File |
|---|---|
| The cards (`CARD_GROUPS`) and `question_groups()` | `services/assistant/suggestions.py` |
| `groups` in `GET /api/assistant/suggestions` | `services/routes/assistant/routes.py` |
| Response contract | `docs/api/assistant.md` |

`page` and `suggestions` in the response, `GENERAL`, `PAGES`, `FOLLOW_UPS` and `suggestions_for()` are unchanged.

| Topic | Card | Tool |
|---|---|---|
| Cash | What are our bank balances? | `bank_balances` |
| Cash | What is our working capital? | `financial_ratio` |
| Cash | What is our current ratio? | `financial_ratio` |
| Cash | Show cash in and out for the last two months | `cash_in_out_by_month` |
| Profit | How much profit did we make this month? | `profit_and_loss` |
| Profit | What is our gross margin this year? | `financial_ratio` |
| Profit | What is our net margin this year? | `financial_ratio` |
| Profit | How do expenses this month compare with last month? | `compare_periods` |
| Money owed to us | Which invoices are overdue? | `due_soon` |
| Money owed to us | Which customers owe us the most overdue money? | `top_overdue` |
| Money owed to us | Which invoices are due in the next two weeks? | `due_soon` |
| Money we owe | Which bills are due next week? | `due_soon` |
| Money we owe | Which bills are overdue? | `due_soon` |
| Money we owe | Which suppliers do we owe the most overdue money? | `top_overdue` |
| Efficiency | What are our debtor days? | `financial_ratio` |
| Efficiency | What are our creditor days? | `financial_ratio` |

## Decisions

Recommended defaults from the brief, **for the owner to confirm**:

1. **"`AI_ASSIST` off" in the Measure means the model is unavailable, not the feature switched off**
   (recommended default, for the owner to confirm). With the flag off both endpoints still return
   `403 AI_ASSIST_OFF`, as existing tests require. The measure was run with the flag on and the provider failing.
2. **The extra files are touched and `groups` is added beside the existing string list** (recommended default, for
   the owner to confirm). Drawing the cards is left to FE-04.

Made while building:

- Only ratio cards have an `explanation`; the others are `null`. The wording follows the formulas in
  `services/assistant/insight_tools.py`, including that debtor and creditor days are measured against 12 months.
- Margins ask for "this year": a month with no income yet has no margin.
- Cash in and out asks for two months. The model-off text stops after eight lines, so the default six months showed
  only the oldest, empty ones.
- The overdue cards say "overdue money" because `top_overdue` ranks overdue amounts, not everything owed.
- The comparison card avoids "why". On a page with a document open, "why" sends the question to
  `explain_document`.
- No cash projection card: the fallback router rejects forecast questions on purpose.

## How it was checked

Local PostgreSQL 16 in a throwaway Docker container, KNT demo books, date fixed at 23 November 2026.

- `tests/unit/assistant`: every card is recognised by `route_question()` and `agent.plan()` with the expected tool
  and arguments, with and without a document open; five topics; six explanations; page suggestions unchanged.
- `tests/integration/test_assistant_postgres.py`: every card returns facts and an answer with the provider failing
  and with a scripted provider (route-first left at its default), and gives another company none of the KNT figures.
- Each card's model-off answer was read once: all carried real figures.

Not checked: a live model; the screen (FE-04); the hosted environment.

## Follow-ups (not changed here)

- Debtor and creditor days divide by the last 12 months even when the books hold less, so the demo books give
  large figures (249 and 275 days).
- The model-off text for cash in and out shows the first eight lines, which are the oldest months.
- On a page with a document open, a typed question containing "why" about the whole company is answered by
  `explain_document`.
