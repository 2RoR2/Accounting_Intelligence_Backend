# Collections assistant API

Helps the accountant get customers to pay. **AccordAI never sends anything**: reminders are drafts to copy, notes
record what a person did, statements are downloads. Admin and accountant of a company workspace; every query is
scoped to the signed-in company. Amounts are MYR strings with two decimals; dates are `YYYY-MM-DD`.

Code: `services/collections/` (positions, reminders, notes, statements, inbox, config) and
`services/routes/collections/routes.py`. Stage thresholds live in `services/collections/config.py`.

## Where the numbers come from

A customer's position at `asOf` reuses the statement of account (`reporting/statement.py`) and the AR ageing report
(`financial._ageing`), matched as the statement's ageing footer matches them. On the KNT books the sum of all
positions' open items equals the tally's AR (71,450.13 at 2026-11-23).

- `overdueGross`: open invoices past their due date (or past the invoice date when there is no due date). Each
  invoice's `outstanding` already nets the payments and credit notes allocated to it.
- `unappliedCredits`: payments and credit notes not allocated to any invoice.
- `netOverdue` = max(0, `overdueGross` - `unappliedCredits`).
- `score` (ranking, RM-days) = sum of outstanding x days overdue over overdue invoices, times `netOverdue / overdueGross`.
- `stage` comes from the oldest overdue invoice: `friendly` from 1 to 14 days, `firm` from 15 to 44, `final` from 45.

## `GET /api/collections?asOf=YYYY-MM-DD`

`asOf` defaults to the company's today. Lists customers with `netOverdue > 0`, highest score first.

```json
{
  "asOf": "2026-11-29", "currency": "MYR",
  "stages": [{"key": "friendly", "label": "Friendly reminder", "fromDay": 1, "toDay": 14}, "..."],
  "summary": {"totalOverdue": "35064.35", "customersOverdue": 8, "promisedThisWeek": "0.00", "promisesThisWeek": 0,
              "brokenPromises": 0, "disputed": 0, "byStage": {"friendly": 4, "firm": 2, "final": 2}},
  "customers": [{
    "customerId": "uuid", "name": "Kuini Office Works Sdn. Bhd.", "code": "KUI", "email": "...", "phone": "...",
    "asOf": "2026-11-29", "balance": "5182.05", "openItems": "5182.05", "overdueGross": "5182.05",
    "unappliedCredits": "0.00", "netOverdue": "5182.05", "notDue": "0.00", "partPaid": "500.00", "score": 173074,
    "buckets": {"current": "0.00", "1-30": "...", "31-60": "...", "61-90": "...", "90+": "..."},
    "daysOverdue": 73, "oldest": {"number": "IV-...", "date": "...", "dueDate": "...", "daysOverdue": 73, "outstanding": "..."},
    "stage": "final", "stageLabel": "Final reminder",
    "lastPayment": {"date": "2026-10-16", "amount": "500.00"},
    "lastReminder": {"date": "...", "channel": "whatsapp", "by": "Aina", "daysAgo": 3}, "daysSinceReminder": 3,
    "promise": {"noteId": "uuid", "amount": "450.00", "promisedDate": "...", "madeOn": "...", "by": "...",
                "received": "0.00", "status": "open|kept|broken", "daysLate": 0},
    "dispute": {"reason": "...", "since": "...", "by": "..."}
  }]
}
```

`promise` and `dispute` are the newest ones not closed by a later `resolved` note (otherwise `null`). A promise is
`kept` once its amount has been received since the day it was made (or nothing is overdue any more), `open` until its
date, and `broken` after it. "Promised this week" counts open promises due from `asOf` to `asOf + 6`.

## `GET /api/collections/{customerId}?asOf=`

The same position plus `invoices` (each open item: `id`, `source` typed/scanned/opening, `number`, `date`, `dueDate`,
`total`, `paid` (paid or credited), `outstanding`, `daysOverdue`, `overdue`, `bucket`) and `notes` (newest first, up to
50: `id`, `type`, `amount`, `promisedDate`, `channel`, `text`, `by`, `role`, `at`). 404 for another company's customer.

## `GET /api/collections/{customerId}/reminder?channel=email|whatsapp&lang=en|ms&asOf=`

A copy-only draft. 409 `NOTHING_OVERDUE` when nothing is overdue.

```json
{"customerId": "uuid", "customerName": "...", "asOf": "...", "stage": "friendly", "stageLabel": "Friendly reminder",
 "channel": "email", "language": "en", "to": "ap@customer.test", "subject": "Friendly reminder: RM 13,379.90 ...",
 "body": "Dear ...", "wording": "template|model",
 "fallbackReason": "ai_disabled|provider_unavailable|invalid_answer|language_template_only|null",
 "facts": [{"name": "total_overdue", "value": "RM 13,379.90"}, "..."], "warnings": ["Open dispute since ..."],
 "sendsNothing": true, "notice": "AccordAI does not send this. ...",
 "statement": {"from": "2026-10-01", "to": "2026-11-29", "pdfPath": "/api/contacts/{id}/statement?from=...&format=pdf"}}
```

`subject` is `null` for WhatsApp. Drafts list each overdue invoice (number, date, due date, outstanding, and what was
already received), thank the customer for part-payments, mention unapplied credits already deducted, and point to the
attached statement of account. Bahasa Melayu (`lang=ms`) uses the template.

**Number binding.** Templates have `{{placeholders}}`; the server fills every one. With `AI_ASSIST=on`, the
commentary/Ask providers may reword the English template once per stage and channel (cached 6 hours, failures 5
minutes). The model sees only the template and placeholder names: no customer name, amount, date or number. Its answer
is used only if it keeps exactly the same placeholders and passes `security/assistant_guard.bind_numbers` (no digit,
number word, link or markup outside a placeholder), plus no ordinal count words, `@` or URLs. Otherwise the template
is used. Each model call writes one `AI_COLLECTIONS_WORDING` audit row (no customer data). With `AI_ASSIST` off nothing
calls a model.

## `POST /api/collections/{customerId}/notes` → 201

```json
{"type": "promise", "amount": "450.00", "promisedDate": "2026-12-05", "text": "Call with Ali"}
{"type": "dispute", "text": "Goods short-delivered on DO-114"}
{"type": "reminder", "channel": "email|whatsapp|phone|letter|other", "stage": "firm", "text": "optional"}
{"type": "note", "text": "..."}
{"type": "resolved", "text": "optional: closes the open promise or dispute"}
```

Stored as one `audit_logs` row (`action=COLLECTIONS_NOTE`, `resource=customer:<id>`, details = the note) through
`services/routes/erp/common.audit`. No table and no migration. 422 for a promise in the past or more than a year ahead,
an amount that is not positive or has more than two decimals, a dispute without a reason, a reminder without a channel,
or an empty note.

## `GET /api/collections/statements?period=YYYY-MM|<period code>&format=zip|xlsx|json`

Statements of account for every customer with a closing balance at the period end or a transaction in the period.
`from`/`to` may replace `period`. `zip` has one PDF per customer (the contact page's statement PDF) and a summary CSV.
`xlsx` has a Summary sheet and one sheet per customer. `json` lists the customers (`customerId`, `name`,
`closingBalance`, `overdue`, `reconciles`).

## AI Inbox: `COLLECTIONS_PROMISE`

Registered in `services/insights/inbox.build_inbox` (behind `AI_ASSIST`, like the rest of the inbox). One item per
broken promise: severity `high` after 7 days late, else `medium`. It has one `LINK` action to
`collections?customer=<id>` and a `promise` object: `customerId`, `customerName`, `amount`, `promisedDate`, `madeOn`,
`received`, `netOverdue`, `daysLate`, `stage`.
