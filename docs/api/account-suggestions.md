# Suggested expense account (review page)

Behind `AI_ASSIST` (default off), like the other AI features. With it off both endpoints answer
`403 {"code": "AI_ASSIST_OFF"}` and the review page shows nothing. No AI model is called: the suggestion is counted from
this company's own posted bills, so it is deterministic and explains itself.

Roles: accountants (their own or assigned documents) and local admins of the document's company. Another company,
or an accountant who cannot see the document, gets `404`.

## How a scanned bill gets its expense account today

A scanned bill or supplier invoice posts its net amount to **one** expense account
(`services/routes/erp/posting.plan_for_scanned`):

1. the supplier's default expense account (`vendors.default_expense_account_id`, set on the contact page);
2. otherwise the company's default expense account (posting accounts, else ledger account 5000).

Scanned lines have no account of their own, so the suggestion is for the whole document (`"scope": "document"`).

## `GET /api/documents/{document_id}/account-suggestions`

Read only (READ ONLY transaction). The supplier is the one the bill names on its current version, matched like
standardisation does (approved supplier memory, then an exact normalised name). History is the supplier's last 10
posted bills, scanned (approved records with a posted journal) and typed (`bill` documents), counting the active
expense accounts each one debited.

```json
{
  "documentId": "…", "contentRevision": 3, "scope": "document",
  "status": "suggested",
  "message": null,
  "supplier": {"id": "…", "name": "Samarahan Steel Trading Sdn. Bhd."},
  "outOf": 9,
  "suggestion": {
    "accountId": "…", "code": "5000", "name": "Purchases", "confidence": "high",
    "reasons": ["Used on 9 of the last 9 posted Samarahan Steel Trading Sdn. Bhd. bills, last on 24 Oct 2026"],
    "usedOn": 9, "lastUsed": "2026-10-24", "isSupplierDefault": false
  },
  "alternatives": [],
  "currentAccount": {"accountId": "…", "code": "5000", "name": "Purchases", "source": "company_default"}
}
```

`status`:

| status | meaning |
|---|---|
| `suggested` | the best account is not the supplier default yet: Apply would change what the bill posts to |
| `applied` | the best account is already the supplier default (the bill posts there) |
| `no_history` | the supplier is known but has no posted bills and no default |
| `no_supplier` | the supplier on the bill is not on the supplier list |
| `not_applicable` | not a supplier bill or invoice (receipts, credit notes, customer documents) |

Confidence (simple rules, `services/review/account_suggestions.confidence`): **high** = at least 3 of the recent bills
and at least 80% of them; **medium** = at least 2 and at least half, or the supplier default set by a person;
**low** = anything else (one bill, or a minority).

## `POST /api/documents/{document_id}/account-suggestions/apply`

Body `{"accountId": "…"}`: one of the accounts in `suggestion` or `alternatives` (anything else is `409`). It sets the
supplier's default expense account, the same field the contact page edits, so this bill and the supplier's other
unposted bills post there. Nothing is posted and no posting rule changes. In the same transaction it writes two
`audit_logs` rows:

- `contact.supplier_updated` (`via: "account_suggestion"`), so the contact's history shows it;
- `ai.account_suggestion_applied` on the document: account id, code and name, previous account and its source,
  confidence, reasons, counts and the document's content revision. No document text.

Applying the account that is already the default changes nothing and records nothing (`"applied": false`).
The response is the refreshed GET body with `"applied": true|false`.
