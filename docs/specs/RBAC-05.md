# RBAC-05 · Control over who holds power

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 15.9)

> **RBAC-05 · Control over who holds power** (M, risk: medium; **new, decided 17 December**; core)
> - Goal and tier: giving and removing power is itself controlled (15.5, rule 6). Moves no tier.
> - Touches: new `security/step_up.py`; `services/routes/agents/policy.py` (after AG-05);
>   `services/routes/admin/routes.py` (after AG-03); new `tests/integration/test_power_changes_postgres.py`.
>   No migration: a request for a new admin is a row in the audit log.
> - Needs: SEC-01, AG-03 and AG-05.
> - Done when: a local admin can ask for another local admin, and the Super Admin's existing route adds one
>   only when a recent request from an active local admin of that company exists, except for a company's
>   first admin; a local admin can disable another local admin of the same company at once, and the Super
>   Admin can do so on the company's request, each with a reason in the log; nobody can disable a company's
>   last active local admin; on the first decision after its owner is disabled, that owner's lane reads
>   "shadow" (AG-05's rule), and SEC-05's alert reaches the remaining admins; switching a lane live, raising
>   a limit and asking for a new admin are refused, with a reason code, without an authenticator code from
>   the last five minutes.
> - Measure: each rule has one test that passes and one that is refused with its reason code.
> - Limit: the fresh-code rule sits behind one setting that is off by default. A host switches it on once a
>   screen can ask for the code (15.11, open points). Three more changes should ask for a code: switching off
>   the bank-detail hold, widening the intake mode, and entering MyInvois credentials. Their route files
>   belong to other packages, so this package does not edit them.
> - Added on 17 December (decided, relayed; 4.11 and 15.11, open point 4): the request check covers both roles. The
>   Super Admin's route also adds an accountant to a company only on a recent request from an active local admin of
>   that company, since it is the same route.

The names, statuses and shapes of the fresh-code answers follow what the frontend already calls (FE-02).

## What was built

| File | What |
|---|---|
| `security/step_up.py` | The setting, the check of a code (`confirm`) and the refusal without a recent one (`require`) |
| `services/routes/admin/routes.py` | Five new routes, and the request check on the Super Admin's "add a person" route |
| `services/routes/agents/policy.py` | Passes the fresh-code check to the three changes that give power |
| `services/agents/policy_store.py` | Calls that check under the policy lock, after every other check and before the first write; records the lanes a disabled admin owned |
| `services/alerts/rules.py` | The rule `lane_owner_left` |
| `security/role_matrix/admin.routes.toml` | Five rows |

### Routes

| Route | Who | Answer |
|---|---|---|
| `POST /api/users/add-requests` `{email, role, reason}` | Local admin | 201 `{id, requestedAt, expiresAt, email, role}`. The role `local_admin` needs a fresh code |
| `POST /api/tenants/{tenant_id}/users` (existing) | Super Admin | As before, on an open request for that address and role |
| `POST /api/users/{user_id}/disable` `{reason}` | Local admin | 200, the account. At once; no code |
| `POST /api/users/{user_id}/disable-requests` `{reason}` | Local admin | 201 `{id, requestedAt, expiresAt, userId}`. May name their own account |
| `POST /api/tenants/{tenant_id}/users/{user_id}/disable` `{reason}` | Super Admin | 200, the account, on an open request for that person |
| `POST /api/auth/step-up` `{code}` | Local admin, Super Admin | 200 `{verifiedUntil}` |

### Refusals

Each has a reason code and the request ID, and each comes before the first write.

| Code | Status | When |
|---|---|---|
| `STEP_UP_REQUIRED` | 403 | The change needs a code from the last five minutes |
| `STEP_UP_CODE_INVALID` | 403 | The code is malformed, wrong or already used |
| `STEP_UP_NOT_ENROLLED` | 403 | The account has no authenticator |
| `AUTH_TOO_MANY_ATTEMPTS` | 429 | Ten wrong codes in 15 minutes, sign-in's included |
| `AUTH_SEED_KEY_UNAVAILABLE` | 503 | The stored seed cannot be read |
| `COMPANY_REQUEST_REQUIRED` | 409 | No open request of that company for exactly this |
| `REASON_REQUIRED`, `USER_REQUEST_INVALID` | 422 | No reason, or no valid address and role |
| `LAST_ACTIVE_ADMIN` | 409 | Nobody else could run the company |
| `ADMIN_SELF_DISABLE`, `ADMIN_ALREADY_DISABLED` | 409 | As named |
| `ADMIN_NOT_FOUND` | 404 | No such admin in this company; another company's admin answers the same |
| `ADMIN_NOT_ACTIVE` | 403 | The caller was disabled while their call waited |

## Decisions made while building

1. **A request is an audit row and its use is another.** `user.add_requested` and `user.disable_requested` name the
   exact thing asked for in `resource` (role and address, or the person's ID). `user.request_used` names the request.
   The log is append-only, so a request is never edited. The use is written in the transaction of the change, so a
   change that fails does not use it up.
2. **The request counts only while the local admin who made it is active.** A disabled admin's open requests die.
3. **The first admin.** The exception holds while the company has no active local admin, none who ever activated an
   account, and no invitation still open. Two first invitations at the same moment leave one. When a first
   invitation ran out and another person is invited instead, the old one is closed (`disabled`), since sending it again
   would add a second admin nobody asked for. Approving a company request still creates the first admin itself.
4. **Disabling waits for the company's stop and policy locks, then its row**, in the order of `LOCK_ORDER`. The caller is
   checked again and the other active admins are counted under them, so two admins who disable each other at the same
   moment leave one. It also waits for an agent's run in progress. The seat check is not used: it would refuse a full or
   suspended company.
5. **The lane itself is not rewritten.** AG-05 already reads a lane whose owner is not an active local admin as shadow.
   One row, `agent_policy.owner_left`, lists the person's live lanes, and the alert is raised from it once. A policy
   that cannot be read never keeps an admin in power: they are disabled and no row is written, as nothing runs then.
6. **The proof is a row in `auth_rate_limits`**, as SEC-01's used codes are, so there is no migration. Its key is a digest
   of the person and the session. A code that signed the person in is refused here as already used.
7. **A guess here is a guess at sign-in.** Wrong codes use SEC-01's counter for the account, are committed before the
   refusal is raised, and are written as `MFA_CODE_REJECTED via=step_up`, so SEC-05's failure alert counts them.
8. **A misspelt setting is on.** Only an empty value, `off`, `false`, `no` or `0` switches the rule off.
9. **409, not 403, for a missing company request.** The Super Admin's role is right; the company's request is missing.

## For the owner to confirm

These are the recommended defaults, for the owner to confirm. Each was built as written.

| Question | Recommended default, for the owner to confirm |
|---|---|
| How long is a request good, and what proves it? | One use, 24 hours, as an audit row bound to the company, the action, the role, and the address or person. Its use is recorded separately |
| What does "the last five minutes" mean? | One ordinary authenticator code, checked once; the proof is then good for that session for five minutes |
| Which limits ask for a code? | `amountLimit` and `smallItemsLimit`, when raised. **Also the two-person amount, when raised or cleared**: the frontend already asks on that route, and it is not one of a lane's confirmed figures. Not covered: daily caps and sample rates (changing one takes a live lane out of force until an admin confirms it again, which needs a code) and the platform ceilings (a raise already waits 24 hours and alerts) |
| The files the package text missed | Approved by the coordinator: the role matrix, the alert rules, the policy store and the invitation test. The role walk's list in `tests/integration/test_role_matrix_postgres.py` also gained one line |

## The setting

`FRESH_CODE_REQUIRED`, off by default. Switch it on for a host once its frontend has FE-02's prompt. It is not in
`.env.example` or the deployment files, which are outside this package.

## How it was checked

A disposable PostgreSQL 16 on this machine, with synthetic companies. Each file or group ran against its own database.

- `tests/integration/test_power_changes_postgres.py`: 64 passed. Before the code existed, 52 of them failed. It covers
  each rule passing and refused, two people acting at the same moment, one company against another, the five-minute
  edge across midnight, and that no code reaches the audit log, the stored keys or the server log.
- Four rules were broken on purpose in a scratch copy (the locks, the active requester, the five-minute edge, the
  session in the proof's key). The tests failed for each.
- The files that already existed and that this change reaches: the role walk, the company isolation walk, invitations,
  alert rules, the autonomy settings, stops and their races, posting and its caps, bank payments, the platform hold,
  the close board and the admin actions.
- Failures that `origin/features` (fd26eaf) has too, by name: nine in `tests/unit/security/` without a database, and
  `AccountTests::test_csrf_and_password_policy` with one.
- `ruff` is clean on the changed files, apart from what was there before: 12 findings in
  `services/routes/admin/routes.py` and the import order in `test_invitations.py`.

Existing tests changed: `tests/unit/security/test_invitations.py` asks before the Super Admin adds a person;
`tests/unit/security/test_alert_rules.py` knows the new rule; the role walk lists `STEP_UP_NOT_ENROLLED` as an answer
that is not about a role.

## Not tested

- The live site, the shared database and a browser. The frontend's prompt was compared by reading its code only.
- A real mail. The alert test uses the mailer's capture mode.
- The whole suite on this machine; the pull request's CI runs it.

## Follow-ups

- **Until FE-10, no screen sends a request.** The Super Admin's "add a person" screen answers 409 unless the company's
  admin asked through the API. A local admin still invites accountants alone, as before.
- The Super Admin has no list of open requests, and a 409 is the only sign that one is missing.
- A disabled admin cannot be enabled or invited again: the address stays registered.
- A company whose only admin is gone has no way to ask, by the rule above. It needs a decided recovery path.
- The alert goes out only where the agents' jobs run (`AGENTS` on), as every SEC-05 alert.
- The bank-detail hold, the intake mode and the MyInvois credentials do not ask for a code yet (package text).
