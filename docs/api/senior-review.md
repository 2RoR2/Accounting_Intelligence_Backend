# Senior review API

Senior review looks at the **posted** books for one period and flags what an experienced senior accountant would
question. Each finding comes with its evidence and a suggested next step. A person then decides "Looks fine" or
"Needs follow-up".

- No model is used. The checks are deterministic and explainable, and every threshold is in `services/anomalies/config.py`.
- Nothing is posted, changed or hidden. The only write is the decision, which is one `audit_logs` row.
- The feature sits behind `AI_ASSIST`. When the flag is off, both endpoints answer 404 `{"code": "AI_ASSIST_OFF"}`.
- Only local admins and accountants can use it, and only for their own company.

Code: `services/anomalies/` and `services/routes/anomalies/routes.py`. Tests: `tests/unit/test_senior_review.py` and `tests/integration/test_senior_review_postgres.py`.

## The checks

| Code | Name | Fires when (defaults) | Severity |
|---|---|---|---|
| SR-AMOUNT | Unusual amount for this supplier | A posted bill is more than 3× the median of the supplier's last 10 posted bills. Needs at least 3 earlier bills and a bill of at least RM 500. | 5× or more: high. Otherwise: medium. |
| SR-ACCOUNT | Different account from this supplier's history | One expense account took at least 75% of the supplier's last 10 posted bills (minimum 4), and this bill's account was used on 10% or fewer of them. | medium |
| SR-ROUND | Round-number expense | An expense debit of at least RM 5,000 that is an exact multiple of 1,000. | low |
| SR-DATE | Unusual posting date | A payment, money in or out, transfer or journal of at least RM 100 is dated on a weekend or public holiday, or a bill or invoice is posted more than 45 days from its document date. | low. Posted before the document date: medium. |
| SR-BALANCE | Balance on the wrong side | At period end, a customer has a credit balance or a supplier has a debit balance of RM 1 or more. The balance is computed exactly as the statement of account computes it. | medium |
| SR-DUP-PAY | Same payment made twice | The same supplier is paid the same amount (at least RM 100) twice within 14 days. Covers typed payments, money out and settlements. | high |
| SR-MANUAL | Manual journal on bank, cash or suspense | A journal entry, or a manual journal that is not an opening-balance import, has a line on a bank or cash account or on a suspense, clearing or unallocated account. | medium |

### What the date check treats as a holiday

- Fixed-date national holidays.
- Sarawak's confirmed 2026 dates.

Lunar holidays are left out because the published calendars disagree on some of them. Add any date the company observes with `SENIOR_REVIEW_HOLIDAYS=2026-11-09:Deepavali (replacement),...`.

### What counts as posted

The same rules as the reports:

- A ready typed document with a posted journal. Voided documents are excluded.
- An approved scanned bill with a posted journal. Excluded if a typed document already records it.
- A settlement with a posted settlement journal.

## GET /api/review/anomalies?period=2026-11

`period` is an accounting period code. Leave it out to get the period that covers the company's today. A month with no accounting period falls back to the calendar month. The request runs in a READ ONLY transaction.

```json
{
  "generatedAt": "2026-11-29T10:00:00+08:00",
  "period": {"code": "2026-11", "startsOn": "2026-11-01", "endsOn": "2026-11-30", "status": "open"},
  "count": 8, "open": 8,
  "checks": [{"code": "SR-AMOUNT", "name": "Unusual amount for this supplier", "count": 1}, "..."],
  "findings": [{
    "id": "55aa3b835372b9c3f5e3",
    "check": "SR-AMOUNT", "checkName": "Unusual amount for this supplier", "severity": "medium",
    "period": "2026-11",
    "title": "Sejingkat Packaging Supplies Sdn Bhd SPK-1117: 4.2× their usual bill",
    "reason": "MYR 4,620.00 is 4.2× the median (MYR 1,110.60) of their last 6 posted bills.",
    "nextStep": "Check the quantities and prices against the purchase order or delivery note, ...",
    "record": {"label": "Bill", "number": "SPK-1117", "party": "Sejingkat ...", "date": "2026-11-17",
               "amount": "4620.00", "currency": "MYR", "href": "purchases/<id>?type=bill"},
    "evidence": [{"label": "Bill", "value": "SPK-1117 · 17 Nov 2026 · MYR 4,620.00", "href": "purchases/<id>?type=bill"}],
    "comparison": {"type": "amount", "currency": "MYR", "this": "4620.00", "usual": "1110.60", "ratio": "4.2",
                   "outOf": 6, "basis": "median of the last 6 posted bills",
                   "history": [{"number": "SPK-0908", "date": "2026-09-08", "amount": "1080.00", "href": "..."}]},
    "decision": null
  }]
}
```

Findings are sorted most severe first, at most 60 per period. `record.href` and evidence `href` are in-app page segments, in the same form the AI Inbox uses (`purchases/<id>?type=bill`, `documents/<id>`, `contacts/<id>`, `ledger`).

### `comparison` by `type`

The frontend draws these as small charts.

| type | fields |
|---|---|
| `amount` | `this`, `usual`, `ratio`, `outOf`, `basis`, `history[]` (oldest first) |
| `account` | `outOf`, `this {code,name}`, `accounts[] {code,name,count,current}` |
| `round` | `amount`, `account {code,name}`, `threshold` |
| `date` | `ledgerDate`, `documentDate`, `weekday`, `weekend`, `holiday`, `gapDays`, `gapLimit` |
| `balance` | `side` (`customer` or `supplier`), `balance` (negative means the wrong side), `normal` |
| `pair` | `first` and `second` `{number,date,amount,href}`, `days`, `limit`, `sameBill` |
| `journal` | `lines[] {code,name,debit,credit,flag}`. `flag` is `bank`, `suspense` or null. |

`decision` is null until someone decides. After that it looks like this:

```json
{"decision": "looks_fine", "label": "Looks fine", "note": "...", "by": "Name (accountant)", "at": "..."}
```

The latest decision on a finding wins. Decisions apply to the whole company.

## POST /api/review/anomalies/{id}/decision

```json
{"decision": "looks_fine" | "needs_follow_up", "note": "optional, up to 500 characters", "period": "2026-11"}
```

The findings for `period` are recomputed, defaulting to the current period. If `id` is not among them, the answer is 404, for example because the record was corrected or belongs to another company.

On success, one `audit_logs` row is written with action `SENIOR_REVIEW_DECISION` and resource set to the finding id. Its details are `{decision, note, check, severity, title, period, record}`. The response returns the decision, with `by` and `at`.

Errors:

- 422 for a malformed id, decision or period.
- 404 for an unknown finding.
- 404 `AI_ASSIST_OFF` when the flag is off.

## In the AI Inbox

`GET /api/inbox` also lists the current period's open findings, up to 12. The inbox drops findings marked "Looks fine" and keeps those marked "Needs follow-up". Each one is an item with:

- `kind: "SENIOR_REVIEW"` and the same 20-hex `id`.
- A title prefixed `Senior review · `.
- `why`, which is the finding's reason.
- `evidence` followed by a `Next step` entry.
- `actions`: `Open record` (LINK), plus `Looks fine` and `Needs follow-up`. The last two POST to the decision endpoint with `{decision, period}` and work in the generic card too.
- An extra `review` object: `{findingId, check, checkName, period, record, comparison, nextStep, decision}`.

If a check fails, the error is logged and the rest of the inbox still loads, because the findings are read inside a savepoint.

## Demo data

The cases are fictional and run on the local database only. Run them with:

```
.venv\Scripts\python scripts\seed_ai_demo_cases.py --apply                        # all AI demo cases
.venv\Scripts\python scripts\seed_ai_demo_cases.py --senior-review-only --apply   # only these
```

They post typed documents through the API, so November 2026 raises every check. The list is in `services/anomalies/demo_cases.py`. A hosted (UAT) database needs Jonathan's approval and `--allow-remote` with `AI_DEMO_REMOTE_HOST`.
