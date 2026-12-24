# Month-end close assistant: API contract

Status: new on 29 Nov 2026 (branch `claude/ai-close-assistant-5987e6`). Code: `services/close/`, routes in
`services/routes/close/routes.py`. Additive changes only from here on.

AccordAI does the work up to the decision (finding what is missing, checking whether the month is ready, drafting the
request to the client); the accountant makes the decision (sign-off). Nothing here posts, pays or sends.

## Rules

- **Roles:** `local_admin` and `accountant` of a company workspace read; only `local_admin` signs off (only a local admin
  can close an accounting period today). Everyone else gets 403.
- **Tenant-scoped.** Every query filters on the signed-in user's company. Another company's period code returns that
  company's own (empty) close.
- **Read-only GETs**, run in a `READ ONLY` transaction. The POST writes the period status and two `audit_logs` rows.
- **Numbers come from the database.** Amounts and dates are stored values. Tax is never calculated.
- **Bank account numbers:** only the last 4 digits appear (`…9901`).
- **Copy only.** The request list is a draft to paste into WhatsApp or email. No email or message is sent.

## `AI_ASSIST` (default off): how to turn the AI parts off

| With `AI_ASSIST` off (default) | With `AI_ASSIST=on` |
|---|---|
| The close page works: 7 bookkeeping checks, bank-based missing documents (payments and cash withdrawals with no document), template request list, sign-off. | Adds the recurring-bill prediction (missing document kind `recurring_bill`, check `recurring_present`) and the Fraud Shield check (`fraud_explained`, blocking). |
| The two AI checks show `status: "off"` and are not counted in the score ("3 of 7 checks pass"). | Score out of 9. |
| The AI Inbox is off (existing behaviour), so no close cards. | The AI Inbox shows `CLOSE_MISSING_DOCS` and `CLOSE_READY` cards. |

`CLOSE_REQUEST_WORDING=model` (default `template`, needs `AI_ASSIST=on`) lets the configured text model reword the
request list's greeting and closing only. It sees placeholder names (`{{client}}`, `{{period}}`, `{{sender}}`), never the
client, amounts or items; its text passes the assistant's number guard (`bind_numbers`) or the template is used.

## `GET /api/close/{period}` and `GET /api/close`

`period` is an accounting period code (`2026-11`) or a calendar month `YYYY-MM` with no period (then sign-off is not
possible). `GET /api/close` uses the suggested period: the latest open accounting period that has ended, otherwise the
one containing today. Optional `?asOf=YYYY-MM-DD` sets "today" (company time zone by default). 422 for a malformed
code, 404 for an unknown non-month code.

```json
{
  "generatedAt": "2026-12-02T09:00:00+08:00", "asOf": "2026-12-02", "aiAssist": true,
  "period": {"code": "2026-11", "label": "November 2026", "startsOn": "2026-11-01", "endsOn": "2026-11-30",
             "status": "open", "periodId": "uuid", "source": "accounting_period"},
  "periods": [{"code": "2026-11", "...": "..."}],
  "score": {"passed": 3, "total": 9, "percent": 33, "label": "3 of 9 checks pass",
            "blockingFailures": ["documents_reviewed", "bank_matched"]},
  "ready": false,
  "checks": [{"key": "bank_matched", "title": "Every bank line matched", "status": "fail", "blocking": true,
              "detail": "6 bank lines in November 2026 still to match, classify or ignore.", "count": 6,
              "fix": {"label": "Match bank lines", "path": "reconciliation?status=unmatched"},
              "evidence": [{"label": "26 Nov 2026", "value": "RM -1,850.00 · IBG TRF ...", "href": "reconciliation?status=unmatched"}]}],
  "missingDocuments": {"count": 3, "summary": "1 bank payment with no document, ...", "items": [
    {"id": "20 hex", "kind": "recurring_bill", "severity": "medium", "date": "2026-11-24", "amount": "460.00",
     "currency": "MYR", "payee": "Kenyalang Cleaning Services", "need": "the November bill",
     "reason": "Kenyalang Cleaning Services billed 3 of the last 3 months (Aug, Sep, Oct) around the 24th, about RM 460.00; nothing for November yet.",
     "evidence": [{"label": "24 Aug 2026 bill", "value": "KCS-0824 · RM 455.00", "href": "documents/uuid"}],
     "fix": {"label": "Upload the bill", "path": "upload"}, "basis": "Pattern"}]},
  "requestList": {"subject": "Documents needed to close November 2026", "body": "Hi ... team,\n\n...\n\n1. ...",
                  "lines": ["around 24 Nov 2026 · about RM 460.00 · Kenyalang Cleaning Services · the November bill"],
                  "count": 3, "wording": "template", "note": "A draft to copy ... AccordAI does not send it."},
  "signOff": {"allowed": false, "reason": "Fix the checks marked as blocking first.",
              "history": [{"action": "signed_off", "by": "Name (local admin)", "at": "...", "score": "9 of 9 checks pass", "note": "..."}]}
}
```

Links (`fix.path`, `evidence.href`) are page paths relative to the role's base (`/workspace/…`, `/company/…`), as in
the AI Inbox. `#missing` means the missing-documents list on the close page itself.

### Missing documents (`services/close/missing.py`)

| kind | when | severity |
|---|---|---|
| `bank_payment` | money out in the period, not matched / ignored / classified / recorded, no settlement, and no open bill (scanned or typed) of exactly that amount (that is a matching job for the bank-match card) | high from RM 1,000, else medium |
| `cash_withdrawal` | the same, for ATM / CDM / counter cash withdrawals: the client needs receipts for what the cash paid | medium |
| `recurring_bill` (AI) | a supplier billed (scanned or typed, received or approved) in each of the last 3 months and nothing is dated in this period. Expected day and amount are medians; in the current month it is expected only from its usual day + 3 days | medium |

### Checks (`services/close/checks.py`)

| key | blocking | AI | passes when |
|---|---|---|---|
| `documents_reviewed` | yes | | every document dated in the period is approved |
| `records_posted` | yes | | no approved record and no matched bank payment waits to be posted |
| `bank_matched` | yes | | every bank line in the period is matched, classified or ignored |
| `reconciliation_done` | yes | | each bank account's reconciliation periods for the month are completed and reach the month end |
| `bank_cash_positive` | yes | | no bank or cash ledger account is below zero at the month end, in ringgit; the detail says how many entries in another currency were left out |
| `contact_balances` | no | | no customer in credit and no supplier in debit (confirmed with the statement of account) |
| `suspense_empty` | yes | | accounts named suspense / clearing / unallocated / unidentified / holding are zero at the month end, in ringgit and in every other currency they hold (never added together) |
| `recurring_present` | no | yes | no `recurring_bill` item |
| `fraud_explained` | yes | yes | every high/medium Fraud Shield warning on a document dated in the period has an acknowledgement |

Non-blocking checks are judgement calls (a deposit, a supplier who stopped): they show and count in the score but do
not stop the sign-off.

## `POST /api/close/{period}/sign-off`

Body (optional): `{"note": "Reviewed with the client"}` (max 500). Local admin only.

Inside one transaction it locks the accounting period, re-runs every check, and:

- `409 {"code": "CLOSE_BLOCKED", "message": "...", "failing": ["bank_matched"], "score": "3 of 9 checks pass"}` while a
  blocking check fails;
- `409 CLOSE_NO_PERIOD` when no accounting period covers the month; `409 CLOSE_ALREADY_CLOSED` when it is closed;
- otherwise writes `audit_logs` `close.signed_off` (resource = period id; details = the score, each check's key, status
  and count, the missing-document count and the note), then closes the period through the ledger's existing
  `_set_period_status` (`audit_logs` `ledger.period_closed`, reason = the note). From then on the ledger refuses
  journals dated in the period; reopening is the existing `POST /api/ledger/periods/{id}/reopen` with a reason.

`200 {"period": {...,"status": "closed"}, "signedOffBy": "Name (local admin)", "signedOffAt": "...", "score": {...}, "closed": true}`

**Second person:** the existing sign-offs (closing an accounting period, completing a bank reconciliation) do not
require someone other than the preparer, so this one does not either; who signed off and what the checks said are kept.
No migration: it reuses `accounting_periods.status` and `audit_logs`.

## AI Inbox cards (`services/close/inbox.py`)

Registered in `services/insights/inbox.build_inbox` (one import, one line). For the suggested period:

- `CLOSE_MISSING_DOCS` (high if any item is high, else medium): title `"November 2026 close: 3 documents to ask the
  client for"`, evidence = the first 5 items, actions = `COPY` (the request list in `draft`) and a `LINK` to
  `close?period=2026-11`, `basis` = `["Bank statement", "Pattern"]`.
- `CLOSE_READY` (low): every blocking check passes and the period is open: `"November 2026 is ready to sign off · 9 of
  9 checks pass"`, a `LINK` to the close page.

- `CLOSE_BLOCKER` (medium, since the audit of 29 Nov, R1): the suggested period has blocking checks: title
  `"Close October 2026: 3 checks block · 6 of 9 checks pass"`, evidence = each blocking check (title, detail, fix
  link), actions = the fix links (up to 3) and `LINK` `close?period=…`. It replaces the old card that counted the
  Today page's month-end steps for the current month, so the inbox and the close page no longer show two periods.

Every close card carries `close`, the close status (`service.status_dto`): `period`, `passed`, `total`, `percent`,
`scoreLabel`, `blocking`, `ready`, `blockingChecks`, `missingDocuments`, `headline`, `link`. The AI Inbox summary tile
and `GET /api/home/summary` → `close` (the Dashboard's one month-end line) read the same status; `GET /api/close` returns
it as `status`. A failure in the close assistant is caught in a savepoint and the inbox loads without these cards (the
home summary returns `close: {available: false, reason, link}`).

## Demo data (local only)

`scripts/seed_close_demo_cases.py --apply` after `seed-knt` (and optionally `scripts/seed_ai_demo_cases.py --apply`)
adds Kenyalang Cleaning Services' Aug–Oct bills (approved, none for November), an RM 300.00 ATM withdrawal on 25 Nov
and an RM 1,850.00 payment to Borneo Office Furniture on 26 Nov with no bill. It refuses any non-loopback database.
