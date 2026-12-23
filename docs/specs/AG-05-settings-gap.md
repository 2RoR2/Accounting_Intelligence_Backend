# AG-05 settings gap: excluded contacts, and the account receipts are paid from

**Status: built, 23 December 2026, on `origin/features` at `f067946`. No migration, no new route, no screen. No lane is
switched on.** Two company settings the plan promises and AG-05 did not deliver. FE-02 (round 15) needs both.

## What the plan says (`docs/plan/agentic_ai_brainstorm.md`)

- Settings screen (local admin): "the account receipts are paid from; excluded suppliers and customers".
- `autonomy_policies` holds "the account receipts are paid from", versioned per company.
- FE-02: a local admin can "choose the account receipts are paid from, exclude a supplier or a customer".

Not in this package: limits for each lane, the fresh-code check (RBAC-05, round 16), and any screen.

## The settings

Three keys more in `settings` of `autonomy_policies`, saved like the others: a new version, audited as
`agent_policy.settings_saved`, by a local admin only.

| Key | Type | Default | Rule when saved |
|---|---|---|---|
| `excludedSupplierIds` | list of ids | `[]` | Suppliers of this company, inactive ones allowed; each once; at most 200 |
| `excludedCustomerIds` | list of ids | `[]` | The same, for customers |
| `receiptPaidFromAccountId` | id or `null` | `null` | LED-01's rule: an active asset or liability of this company that is not its payable, receivable or tax account |

A version saved before this package has none of the keys and reads as the defaults. None of the three is part of a
lane's `figures`, so changing them never asks for a lane to be confirmed again.

## Request and response shapes (for FE-02)

### Read: `GET /api/agents/policy` (local admin, accountant)

The answer is as before, with three more keys in `settings`. Always present, never missing:

```json
{
  "version": 4, "source": "company", "policyId": "7c1e0c52-…",
  "settings": {
    "amountLimit": "1000.00", "…": "the other settings as before",
    "excludedReceiptTypes": ["entertainment", "…"],
    "excludedSupplierIds": ["2b0f…", "9a41…"],
    "excludedCustomerIds": [],
    "receiptPaidFromAccountId": "c3d7…"
  }
}
```

Ids are lower-case UUID text; the lists are sorted by id. Names are not included: take suppliers and customers from
`GET /api/erp/contacts?kind=supplier|customer&includeInactive=true` (`id`, `legalName`, `isActive`) and accounts from
`GET /api/ledger/accounts` (`id`, `code`, `name`, `accountType`; active ones only).

### Save: `PUT /api/agents/policy/settings` (local admin)

```json
{
  "settings": {"excludedSupplierIds": ["2b0f…", "9a41…"], "receiptPaidFromAccountId": "c3d7…"},
  "expectedPolicyId": "7c1e0c52-…",
  "note": "optional, at most 2000 characters"
}
```

- Send only the keys that change. **A list is sent whole**: it replaces the stored one. `[]` clears it, and
  `"receiptPaidFromAccountId": null` clears the account.
- **`expectedPolicyId` is new.** It is the `policyId` the screen last read. It is required when a list is in the
  request and optional otherwise, so existing calls work unchanged.
- The answer is the whole policy, as `GET` gives it, with a new `policyId` for the next save.

| Status and code | When | What the screen can do |
|---|---|---|
| `422 AGENT_POLICY_VERSION_REQUIRED` | A list without `expectedPolicyId` | A bug in the caller |
| `409 AGENT_POLICY_VERSION_CHANGED` | Another version is in force now: a setting or a lane was saved since | Read again, show the change, let the person repeat theirs |
| `422 AGENT_POLICY_CONTACT_UNKNOWN` | An added id is not a supplier (or customer) of this company | Reload the contacts |
| `422 AGENT_POLICY_ACCOUNT_INVALID` | The account breaks LED-01's rule; `message` says which part | Show `message` beside the field |
| `422 AGENT_POLICY_INVALID` | Not a list, not an id, an id twice, more than 200 | |
| `403 AGENT_POLICY_ROLE`, `409 AGENT_POLICY_NO_CHANGE`, `503 AGENT_POLICY_UNAVAILABLE` | As before | |

Every refusal is `{"detail": {"code", "message", "requestId"}}`, as on the other policy routes.

### Post a receipt: `POST /api/erp/scanned/{recordId}/post` and its preview

The shapes are unchanged. `paidFromAccountId` may now be left out (or `null`) when the company has saved an account.

- `GET /api/erp/scanned/{recordId}/post-preview` without `paidFromAccountId` shows the journal with the saved account;
  its last line is the account the receipt is paid from. Send its `planHash` as `expectedPlanHash`, and a setting
  changed in between is refused with the usual 409.
- An account the person names always wins. An empty string is not a choice and is refused as before.
- Refusals are `422` with a text `detail`; the preview gives the same text in `problem`:
  - no account named and none saved: "Choose the account the receipt was paid from." (as before);
  - the saved account can no longer be used: "The account saved in the settings for receipts can no longer be used.
    Choose the account this receipt was paid from, or ask a company admin to change the setting. (…)".

## Excluded contacts: how it is enforced

**One fact, `contact_not_excluded`** (`services/agents/facts/contacts.py`). While either list names somebody,
`policy.decide` adds it to every lane of every action. A lane cannot list it or leave it out, and
`policy_store.gather_facts` asks the function itself, not the registry, so nothing passed in can replace it. With both
lists empty it is not asked, so decisions and their stored reasons are exactly as before. It shows in `reasons` as
`passed:contact_not_excluded` or `failed:contact_not_excluded`. It is not in a lane's `facts` in the policy answer.

**Again right before the run.** `runner._execute` asks the same function with the action's stored arguments, after the
record's row is locked and against the lists as they are at that moment. It refuses with `409
AGENT_ACTION_CONTACT_EXCLUDED` and writes nothing, so a person decides. This covers each step of the known-supplier
chain (submit, approve, post). It applies to agents only: a person can still approve or post for an excluded contact.

**Whose record it is.** A payable document is checked against the suppliers and a receivable one against the customers.
The contact is every one of these, and one excluded match is enough:

- the supplier the saved record is linked to, and a link a person accepted on the document;
- the approved supplier memory for the printed name;
- every contact whose normalised name is the printed name, inactive ones included.

A bank line belongs to the records it is matched to, or to the record a proposed match names.

**If no contact is found**, and that side's list is not empty, the answer is `contact_unknown` and a person decides.
This is the bill lanes' rule for a supplier who is not known. It has a cost for the two match lanes, which do not need a
known supplier today: once one supplier is excluded, a match with a bill whose supplier is not on the list also waits.

### Merged, renamed and inactive contacts

There is no merge of contacts in the code. What exists is two entries for one supplier, and the memory that links a
printed name to an entry; excluding either entry covers both when the normalised names agree. A contact that is made
inactive stays excluded and can be added to a list. After a rename, a bill with the old name is either linked by the
memory or is unknown; both go to a person.

### Saves that meet a run

- **Posting runs (tier 2) and their covered steps** hold the company's policy lock, shared, until they commit. A save
  waits for them; a run that starts after the save sees it.
- **Tier 1 runs** (confirm a match, submit a bill) do not take that lock (AG-42's lock order). A save that commits in
  the moment between the check and the run's commit counts as after it. Neither posts a journal, and any later posting
  step checks again.

## Two people saving at once

The settings merge key by key, and saves are taken one after the other. But a list is sent whole: without a check, the
second save would silently put back a contact the first person had just excluded. That is why a list needs
`expectedPolicyId`. A single value (the account, an amount) stays "last save wins", with both versions kept.

## The account receipts are paid from

**What the receipt lane uses today: there is no receipt lane.** `receipt.small` is AG-30, and `document.post_receipt` is
only a name in `policy.LISTED`; no action is registered. `document.post_bill` refuses a receipt. Receipts are posted by
a person through LED-01's route, which until now always needed `paidFromAccountId`.

This package gives that route the setting, through the one function a post, its preview and a bulk post share
(`_prepare_scanned_post`). LED-01's check is now `posting.receipt_paid_from_account`, used when the setting is saved and
again each time it is used. An invalid saved account is refused; no other account takes its place.

**Bulk posting changes for a company that saves an account.** It never asked for an account, so every receipt in a bulk
post was refused. With the setting, receipts are posted from the saved account.

**For AG-30**: leave `paidFromAccountId` out of the call and the setting is used and checked. **For AG-27**: a charge
line has no record, so while a contact is excluded `bank.charge` would find `contact_unknown` and wait for a person.
AG-27 has to decide whose line a bank charge is.

## Decisions

1. No migration: settings are JSON in a versioned row, and defaults fill the missing keys.
2. The fact is asked only when a list is not empty, so companies without the settings see no difference at all.
3. Unknown means a person, also for the match lanes (above).
4. Inactive contacts can be excluded, because a bill can still arrive from one.
5. An id already saved is not checked again when another setting is saved, so a deactivated account never blocks an
   unrelated change. It is checked when used.
6. 200 contacts in each list. A company that needs more should switch the lane off.

## What was checked

On Windows, Python 3.13, with a private local PostgreSQL 18, at `6f0b363`:

| Check | Result |
|---|---|
| `pytest tests/unit/agents tests/unit/docs` | 566 passed |
| `pytest tests/integration`, in three parts, each with its own database | 1,349 passed, 60 failed, 20 skipped, 1 xfailed |
| `ruff check` | Agent code and its tests clean; no new finding in `posting.py` or `documents.py` |
| `mypy` on the four changed policy and runner modules | Clean |

**The 60 failures were not compared with a full run on `features`**: that run was stopped to free the laptop's memory.
The pull request's CI, which runs the whole suite with PostgreSQL, is the check. What is known about the 60: 58 are on
CI's own list (`.github/known-test-failures.txt`). The other two (`test_schema_remediation.py::StartupTests`) fail
because `APP_ENV` was not set; both fail the same way on `features` and pass on both sides with `APP_ENV=test`, as CI
sets it. None is a policy, runner, contact or receipt-posting test.

The new tests cover: ids of another company; every lane (registered lanes, and a check that none can list or skip the
fact); an exclusion saved between the decision and the run; a second entry for the same supplier, a renamed and an
inactive one; a contact that cannot be told; a stored version without the keys; two people saving at once; a saved
account that became invalid, at the preview and the post. A bulk post is tested with a valid saved account only; it
goes through the same function.

## Not tested

- The non-database tests outside `tests/unit/agents` and `tests/unit/docs`: left to CI.
- The FE-02 screens; they are not built yet.
- The hosted environment, and a model: none was run.
- Speed with a very long contact list: the check reads the company's contact names once for each document.

## Follow-ups (not in this change)

- AG-27: whose line a bank charge is (above).
- The two-person rule and the other single settings are still "last save wins".
