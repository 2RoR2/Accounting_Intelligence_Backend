# Agents API

The routes under `/api/agents` as they exist on `features` on 21 December 2026: agent proposals and their approval,
the company's autonomy policy, the platform ceilings and the platform hold. How the runtime behind them works is in
`docs/AGENT_RUNTIME.md`; the security controls are in `docs/AI_SECURITY.md` ("Agents").

- Code: `services/routes/agents/actions.py`, `services/routes/agents/policy.py`, `services/routes/agents/platform_hold.py`.
  Every module in `services/routes/agents/` is registered by folder (`services/routes/agents/__init__.py`).
- Who may call each route: `security/role_matrix/agents.actions.toml`, `security/role_matrix/agents.policy.toml` and
  `security/role_matrix/agents.platform_hold.toml` (RBAC-01 walks every route against them).
- Tests: `tests/integration/test_agent_actions_postgres.py`, `tests/integration/test_agent_policy_postgres.py`,
  `tests/integration/test_platform_hold_postgres.py`.

## Common rules

- **Sign-in.** Every route needs a signed-in user. Every non-GET request also needs the header
  `X-Requested-With: AccountingIntelligence` and an allowed `Origin`, or the middleware answers 403.
- **Company.** The company routes act on the caller's own company only. Another company's id answers 404, like a
  missing one.
- **Super Admin.** A Super Admin is refused on every company route with `403 SUPER_ADMIN_NOT_ALLOWED`, with or
  without a support session: `/api/agents` is not a support-session prefix, so no session binds a company here. The
  platform routes are the Super Admin's only (`403 AGENT_POLICY_ROLE` for anyone else).
- **Refusals.** A refusal answers `{"detail": {"code": ..., "message": ..., "requestId": ...}}`, with the same ID in
  the `X-Request-ID` header and on the server's log line (`security/refusals.py`). A body that fails FastAPI's own
  validation on the action routes answers FastAPI's standard 422; the policy and hold routes read the body after
  the role check and answer `422 AGENT_POLICY_INVALID`.
- **Nothing runs on its own yet.** No lane ships on `features`, so every agent proposal is tier 3 (a person
  decides), and `AGENTS` is `off` by default, so no agent job runs.

## Proposals ("Needs you")

An agent, or a person, proposes an action; a person approves or rejects it. Approving runs the action on the
server at once, in the same transaction (`services/agents/runner.py`).

| Route | Who | What |
|---|---|---|
| `GET /api/agents/actions` | local admin, accountant | The company's proposals, newest first. Query: `status` (`pending`, `approved`, `rejected`, `executed`, `failed`) and `limit` (1 to 200, default 50). Answers `{"items": [...]}` |
| `GET /api/agents/actions/{action_id}` | local admin, accountant | One proposal with its `events` |
| `POST /api/agents/actions/{action_id}/approve` | local admin, accountant, narrowed by the action's own roles | Approve and run it. Body optional: `{"reason": "..."}` (at most 2,000 characters) |
| `POST /api/agents/actions/{action_id}/reject` | local admin, accountant, narrowed by the action's own roles | Reject it. Body: `{"reason": "..."}` (1 to 2,000 characters) |

**A proposal** has these fields: `id`, `seq` (its place in the company's agent log), `action`, `description` and
`undo` (from the action registry; `null` for an action that is not registered), `effectClass` (`read`, `draft`,
`status`, `ledger`, `external` or `config`), `mode` (`live` or `shadow`), `tier` (`tier1`, `tier2`, `tier3` or
`never`), `lane`, `reasons` (the policy's "why this needs you"), `status`, `proposedBy` (`id`, `name`, `role`, and
`agentKey` for an agent), `subject` (`type` and `id`, or `null`), `arguments`, `proposal`, `evidence`, `planHash`,
`policyVersion`, `createdAt` and `canDecide` (whether this caller may approve or reject it now).

**Status** is never stored. It is worked out from the events: `executed`, else `failed`, else `rejected`, else
`approved`, else `pending`. An **event** has `id`, `seq`, `type`, `actor`, `reason`, `detail` and `createdAt`.

**Approve** answers `{"action": <the proposal with its events>, "status": "executed", "result": ...,
"alreadyExecuted": false}`. The same approver sending the same approval again gets the stored result with
`"alreadyExecuted": true`, and nothing runs twice. **Reject** answers the same shape with `"status": "rejected"`.

If the action raises an error, its own writes are rolled back, the approval and a `failed` event are kept, and the
route answers `422 AGENT_ACTION_FAILED`. `failed` is final: a person proposes the action again.

### Shadow proposals: `409 AGENT_ACTION_SHADOW`

A proposal with `mode: "shadow"` is a record of what an agent would have done (the Bills agent, AG-10; the Bank
agent, AG-11; the near-match supplier link, RAG-01). No one can approve, reject or run it. Approve and reject answer
`409 AGENT_ACTION_SHADOW`, checked under the proposal's lock before anything is written. Shadow proposals show in
the list and the detail like any other, so a screen can show what the agent would have done.

### Refusals on these routes

| Status and code | When |
|---|---|
| `403 SUPER_ADMIN_NOT_ALLOWED` | The caller is a Super Admin |
| `403 AGENT_ACTION_ROLE` | The caller's role cannot use the route, or is not one of the action's roles |
| `403 AGENT_ACTION_OWN_PROPOSAL` | The caller proposed this action |
| `403 AGENT_ACTION_DECIDER` | The caller is not a company person (an agent, the system) |
| `404 AGENT_ACTION_NOT_FOUND` | No proposal with that id in the caller's company |
| `409 AGENT_ACTION_SHADOW` | The proposal is a shadow record |
| `409 AGENT_ACTION_ALREADY_DECIDED` | The proposal was already rejected, or executed on another person's approval |
| `409 AGENT_ACTION_NOT_APPROVABLE` | The proposal is tier `never`, or it already failed |
| `409 AGENT_ACTION_UNKNOWN` | The action is no longer registered, or its stored arguments no longer fit it (only a local admin may reject an unregistered one) |
| `409 AGENT_ACTION_PLAN_CHANGED` | What the action would do now (its journal, by `planHash`) differs from what was proposed |
| `422 AGENT_ACTION_FAILED` | The action ran and failed; it changed nothing |

## The company's autonomy policy

The figures, lanes, stop switch and pauses of one company (`services/agents/policy_store.py`). Every change is a new
version in `autonomy_policies` or a row in `agent_lane_state`, and is written to `audit_logs`.

| Route | Who | Body | What |
|---|---|---|---|
| `GET /api/agents/policy` | local admin, accountant | | The policy now (below) |
| `GET /api/agents/policy/versions` | local admin, accountant | | The company's saved versions, newest first (`{"items": [...]}`, at most 50) |
| `PUT /api/agents/policy/settings` | local admin | `{"settings": {...}, "expectedPolicyId": "...", "note": "..."}` | Change one or more settings; a new version. `expectedPolicyId` (the `policyId` last read) is required with a list of excluded contacts |
| `PUT /api/agents/policy/lanes/{lane}` | local admin | `{"mode": "off" \| "shadow" \| "live", "confirm": {...}, "note": "..."}` | Switch a lane |
| `PUT /api/agents/policy/two-people` | local admin | `{"amount": "5000.00" \| null, "note": "..."}` | "Two people above RM X" (`validation_rules.approval_limit_amount`) |
| `POST /api/agents/policy/stop` | local admin, accountant | `{"reason": "..."}` | Set the company's stop switch |
| `POST /api/agents/policy/stop/lift` | local admin | `{"reason": "..."}` | Lift it |
| `POST /api/agents/policy/lanes/{lane}/pause` | local admin, accountant | `{"reason": "..."}` | Pause one lane |
| `POST /api/agents/policy/lanes/{lane}/resume` | local admin | `{"reason": "..."}` | Lift that pause |
| `POST /api/agents/policy/agents/{agent_key}/pause` | local admin, accountant | `{"reason": "..."}` | Pause one agent (`intake`, `bills`, `bank`, `close`, `collections`, `controls`, `analyst`) |
| `POST /api/agents/policy/agents/{agent_key}/resume` | local admin | `{"reason": "..."}` | Lift that pause |

The stop, pause, lift and resume routes answer `{"key", "paused"}` (a stop or pause also `alreadyPaused`) plus
`"policy"`, the policy now. Setting a pause already set keeps its first reason and writes nothing. The other changes
answer the policy now.

**`GET /api/agents/policy`** answers:

- `version`, `source` (`company`, or `defaults` while the company has saved nothing) and `policyId`;
- `settings`: `amountLimit`, `smallItemsLimit`, `sampleOneIn`, `newLaneSampleOneIn`, `newLaneItems`,
  `smallReceiptSampleOneIn`, `smallReceiptItems`, `dailyCapItems`, `dailyCapValue`, `messagesPerDay`,
  `reviewLapseDays` and `excludedReceiptTypes` (money as text such as `"1000.00"`); `excludedSupplierIds` and
  `excludedCustomerIds` (lists of ids) and `receiptPaidFromAccountId` (an id or `null`), described in
  [the AG-05 settings gap spec](../specs/AG-05-settings-gap.md);
- `platform`: the platform ceilings in force (`version`, `amountCeiling`, `smallItemsCeiling`, `sampleFloorOneIn`);
- `lanes`: each registered lane with `name`, `action`, `tier`, `facts`, `limit`, `description`, `mode`, `owner`,
  `ownerActive`, `confirmed`, `confirmedAt`, `figures` (what switching it live must confirm), `on`, `why`, `paused` and
  `evidence` (below). The list is empty on `features` today;
- `stops`: `company` (true while the company's stop switch or a platform hold is in force), `platformHold` (true while
  a platform hold is in force), `lanes`, `agents` and `details` (each pause's `key`, `reason`, `pausedBy`, `pausedAt`);
- `batch` (the daily review batch: `missing`, `overdue`, `today`, `unreviewedDays`), `twoPeopleAbove` and `usage`
  (today's items and value per lane).

**Switching a lane live** needs `confirm` equal to the lane's `figures` as they stand now; the admin who confirms
becomes the lane's owner. Switching it off or to shadow clears the owner. A tier 2 lane cannot go live while the
daily review batch is missing or overdue.

**A lane goes live on evidence** (`services/agents/evidence.py`). People must have decided `needed` of the lane's own
shadow proposals (50, or 100 for `receipt.small`), all as the lane would have. A lane that no outcome rule judges cannot
go live. A real company counts live outcomes only; a demo company counts its replay outcomes, and `kind` says which.
Each lane's `evidence` holds `kind`, `checked`, `needed`, `missing`, `disagreements`, `ready`, `why` (`too_few_checked`,
`disagreement`, `new_reader`, `no_outcome_rule` or `null`), `message` (plain words for the screen), `since` (when the count began),
`earlierDisagreements`, `restarted` (such as "Restarted on 2026-12-24, 1 earlier disagreement") and `restartNote`.
From `off` to `shadow` starts a new count; after a disagreement that needs a `note`. From `live` to `shadow` does not.
For `bill.prepare` and `bill.known_supplier` a count belongs to the readers in use when it began: with another reader in
use, going live or confirming again is refused (`new_reader`) until a new count. A reader no longer in use is no reason to
refuse.

| Status and code | When |
|---|---|
| `403 SUPER_ADMIN_NOT_ALLOWED` | The caller is a Super Admin |
| `403 AGENT_POLICY_ROLE` | The caller's role cannot use the route |
| `422 AGENT_POLICY_INVALID` | The body is not valid (an unknown setting, a malformed lane name or agent key, a bad amount) |
| `422 AGENT_POLICY_REASON_REQUIRED` | A stop, pause or lift without a reason |
| `422 AGENT_POLICY_OUTSIDE_CEILING` | A figure outside the platform ceilings or the fixed caps |
| `422 AGENT_POLICY_NOTE_REQUIRED` | Removing a default excluded receipt type, or clearing the two-person limit, without a note; or switching a lane from off to shadow after a disagreement without one |
| `422 AGENT_POLICY_CONTACT_UNKNOWN` | An excluded supplier or customer that is not this company's |
| `422 AGENT_POLICY_ACCOUNT_INVALID` | An account receipts cannot be paid from; the message says why |
| `422 AGENT_POLICY_VERSION_REQUIRED` | A list of excluded contacts without `expectedPolicyId` |
| `409 AGENT_POLICY_VERSION_CHANGED` | Another version is in force than `expectedPolicyId` names; read again |
| `404 AGENT_POLICY_LANE_UNKNOWN` | No lane has that name (every name, today) |
| `409 AGENT_POLICY_NEVER` | The lane's action can never run without a person |
| `409 AGENT_POLICY_CONFIRM_MISMATCH` | `confirm` differs from the lane's figures now |
| `409 AGENT_POLICY_BATCH_OVERDUE` | A tier 2 lane while the review batch is missing or overdue |
| `409 AGENT_POLICY_EVIDENCE` | Switching a lane live without its evidence; the message says what is missing |
| `409 AGENT_POLICY_NOT_PAUSED` | Lifting something that is not paused |
| `409 AGENT_POLICY_NO_CHANGE` | The change is what is already saved |
| `503 AGENT_POLICY_UNAVAILABLE` | The policy, or the platform holds, cannot be read, so nothing runs automatically |

## Email intake (MAIL-03)

What the checks and modes mean is in [docs/MAIL_INTAKE.md](../MAIL_INTAKE.md).

| Route | Who | Body | What it does |
|---|---|---|---|
| `GET /api/agents/intake` | local admin, accountant | | `on`, `address` (`null` until the mailbox is set up), `mode`, `waiting` (`stopped`, `failed`: messages passed over for now) |
| `POST /api/agents/intake/code` | local admin | | Replace the address's code; the old address stops working. Answers the new view |
| `POST /api/agents/intake/retry` | local admin | | Have the messages that failed five times tried once more, on the next hourly run. Answers the new view and `retrying`, how many. A second call before that run gives 0. Written to the audit log |
| `PUT /api/agents/intake/mode` | local admin | `{"mode": "staff_only" \| "staff_and_known_suppliers"}` | Who may send documents. Accepting more senders needs a fresh authenticator code while `FRESH_CODE_REQUIRED` is on (`403 STEP_UP_REQUIRED` without one); narrowing never does. When the mode changes, the company's other active local admins get a notification in the app. Answers the new view |
| `GET /api/agents/intake/messages?limit=50` | local admin, accountant | | The company's latest messages (`limit` 1 to 200): sender, subject, outcome, reason, attachments and `proposalId`. `bodyText` is plain text, and only on a message still held |

A held message is released or rejected through its proposal, as any other (above). A message held as
`message_too_large` answers `409 INTAKE_MESSAGE_TOO_LARGE` to an approval; reject it. The other refusals are
`403 SUPER_ADMIN_NOT_ALLOWED`, `403 AGENT_POLICY_ROLE` and `422 INTAKE_MODE_UNKNOWN`.

## The platform ceilings (Super Admin)

| Route | Body | What |
|---|---|---|
| `GET /api/agents/policy/platform` | | `{"inForce", "pending", "versions"}`: each version with `id`, `version`, `amountCeiling`, `smallItemsCeiling`, `sampleFloorOneIn`, `effectiveFrom`, `savedAt`, `note`, `pending`, `inForce` |
| `PUT /api/agents/policy/platform` | `{"settings": {"amountCeiling", "smallItemsCeiling", "sampleFloorOneIn"}, "note": "..."}` | Save new ceilings |

A tightened figure applies at once. A loosened one (a higher ceiling, or fewer checks) applies 24 hours after it is
saved and is written to `audit_logs` at once, as `agent_policy.platform_raised`.

## The platform hold (Super Admin, RBAC-03)

A Super Admin holds automatic actions for one company or for every company, at once and with no deploy. A hold
counts as the company's stop switch from the next policy read. It changes no company setting, so lifting it gives
back exactly what the company had chosen. A Super Admin cannot lift a company's own stop switch or pause.

| Route | Body | What |
|---|---|---|
| `GET /api/agents/policy/platform/holds` | | `{"items": [...]}`, newest first, at most 200 |
| `POST /api/agents/policy/platform/holds` | `{"scope": "company", "tenantId": "<uuid>", "reason": "..."}` or `{"scope": "all", "reason": "..."}` | Place a hold |
| `POST /api/agents/policy/platform/holds/lift` | `{"holdId": "<uuid>", "reason": "..."}` | Lift it |

A **hold** has `id`, `scope` (`company` or `all`), `tenantId`, `companyName`, `reason`, `placedBy`, `placedAt`,
`inForce`, `liftedBy`, `liftedAt` and `liftReason`. Placing and lifting also answer `auditRows`: one
`agent_policy.paused` or `agent_policy.resumed` row (key `*`) is written to `audit_logs` for each held company, which
SEC-05's "stop switch used" alert reads. The `platform_holds` table is append-only.

| Status and code | When |
|---|---|
| `403 AGENT_POLICY_ROLE` | The caller is not a Super Admin |
| `422 AGENT_POLICY_INVALID` | A wrong scope, a company missing for `company` or named for `all`, a malformed id or body |
| `422 AGENT_POLICY_REASON_REQUIRED` | No reason |
| `404 PLATFORM_HOLD_COMPANY_UNKNOWN` | No company has that id |
| `409 PLATFORM_HOLD_IN_FORCE` | A hold on that scope is already in force |
| `404 PLATFORM_HOLD_UNKNOWN` | No hold has that id |
| `409 PLATFORM_HOLD_NOT_IN_FORCE` | The hold is already lifted |
| `503 AGENT_POLICY_UNAVAILABLE` | The holds cannot be read |

## The shadow report

**Lands with AG-12.** AG-12 (the shadow report and supplier levels) is not merged into `features` yet. Its routes
and fields are described here when it merges, from its code.
