# RBAC-03 · Platform hold at run time

## Added for FE-11

22 December 2026. Super Admins can read `GET /api/agents/policy/platform/lanes` with the same access as the
holds list. One query returns active companies in name and ID order with their latest effective policies and
unlifted holds. Each response item contains only `tenantId`, `companyName`, `held` and `lanes`. Counts cover
registered lanes in off, shadow and live modes. Unset lanes count as off. Pauses, company stops and holds leave
counts unchanged. Company and global holds both set `held`. A failed database read returns 503.
The holds list also includes nullable `placedByName` and `liftedByName`. The PostgreSQL tests in
`tests/integration/test_platform_hold_postgres.py` cover both reads and the fixed query count.

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 9.2)

> **RBAC-03 · Platform hold at run time** (S, risk: medium; **new, decided 17 December**; core)
> - Goal and tier: the Super Admin can stop automatic actions for one company or for all, at once and with no
>   deploy (15.5, rule 4). It can only lower a tier.
> - Touches: one migration for `platform_holds`, with `database/PostgreSQL Database schema.sql` (after AG-03
>   and before MAIL-02, 9.8); one check in `services/agents/policy_store.py` where the policy is loaded (after
>   AG-05); new `services/routes/agents/platform_hold.py`; new
>   `tests/integration/test_platform_hold_postgres.py`.
> - Needs: AG-05 and AG-08. Alone on the schema file.
> - Done when: `platform_holds` is append-only and records who placed a hold, when, on one company or on all,
>   the reason, and who lifted it; only a Super Admin can place or lift one, each time with a reason; a hold
>   is a layer over the company's settings and changes none of them, so lifting it gives back exactly what
>   the company had chosen; while a hold is in force the held companies behave as paused, and from the next
>   tick no agent job is claimed and no action runs for them; if the table cannot be read, nothing runs;
>   placing and lifting are written to the agent log, where SEC-05's "the stop switch used" rule finds them;
>   a Super Admin's call to any company policy route is still refused; a Super Admin lifts only a platform
>   hold and cannot resume a company's own pause.
> - Measure: a seeded company with a live lane and 20 queued jobs. After the hold, 0 of 20 act; with the table
>   unreadable nothing acts; after lifting, every lane has the mode it had before.

Rules from 15.5: rule 3, "The platform never decides for a company" (the Super Admin can halt, never switch a lane on or
change a company's settings), and rule 4, "Stopping is cheap and starting is earned".

## What was built

| File | What |
|---|---|
| `database/migrations/20261221_platform_holds.sql` | The table, two indexes, a guard function and three triggers. Additive and idempotent |
| `database/PostgreSQL Database schema.sql` | The same text appended at the end; `platform_holds` and `platform_holds_guard()` added to the reset lists at the top |
| `services/agents/policy_store.py` | `platform_holds_in_force(db, tenant_id)`, read by `stops()`; `view()` shows `stops.platformHold` |
| `services/routes/agents/platform_hold.py` | Three Super Admin routes and the place / lift / list functions |
| `security/role_matrix/agents.platform_hold.toml` | The role-matrix rows of the new route module (RBAC-01 rule) |
| `tests/integration/test_platform_hold_postgres.py` | 9 tests: every Done-when point and the Measure |

### The table

`platform_holds` holds one row per event. A `placed` row has the company (`tenant_id`, or NULL for every company), the
reason, the Super Admin (`actor_id`) and `created_at`. A `lifted` row names its hold (`hold_id`), repeats its company
and has its own reason, Super Admin and time. A hold is in force while its `placed` row has no `lifted` row.

- **Append-only.** UPDATE, DELETE and TRUNCATE are refused by AG-03's `agent_log_append_only()`, with the code
  `AGENT_LOG_APPEND_ONLY`.
- **Integrity in the database, not only in the code.**
  - A partial unique index allows one lift per hold.
  - A CHECK requires that a lift, and only a lift, names a hold.
  - A CHECK requires a reason of 1–2000 characters that is not blank.
  - The `platform_holds_guard()` trigger refuses a row whose actor is not a Super Admin (`PLATFORM_HOLD_ACTOR`), and
    a lift that names something other than a placed hold of the same scope (`PLATFORM_HOLD_LIFT`).
- **Foreign keys are `ON DELETE RESTRICT`**, as on `agent_actions` and `autonomy_policies.created_by`. A company with a
  company-scoped hold row, or a Super Admin who placed one, cannot be deleted; the record is kept.

### The check (`policy_store.stops`)

`stops()` is what `snapshot()` (and so `policy.decide`), the Bills playbook's `_stopped` and the policy screen all
read. It now also reads `platform_holds_in_force(db, tenant_id)`: the company's own holds and the hold on every
company, as long as they are not lifted.

- **A hold in force sets `stops.company` to true.** The company then behaves exactly as if its own stop switch were set:
  - `policy.decide` answers tier 3 with `stop:company`, so a hold can only lower a tier;
  - the Bills playbook (AG-10) skips the company;
  - the Bank playbook (AG-11) stores only tier 3.
- **The read is in a savepoint.** If the table cannot be read, `PolicyUnavailable` is raised and the caller's
  transaction is still usable. The effects:
  - `evaluate()` answers tier 3 with `stop:policy_unavailable` (its existing rule);
  - the Bills playbook's run fails (and is retried);
  - the policy screen answers 503 `AGENT_POLICY_UNAVAILABLE`.

  Nothing runs: fail closed.
- **`stops()` gains `platformHolds`** (a list of `{id, scope, placedAt}`). `view()` gains `stops.platformHold`
  (true or false), so the company's screen can tell a platform hold from its own stop switch. The Super Admin's name
  and reason are not shown to the company.

### The routes

| Route | Who | What |
|---|---|---|
| `GET /api/agents/policy/platform/holds` | Super Admin | Every hold, newest first (200), in force or lifted, with who, when and why |
| `POST /api/agents/policy/platform/holds` | Super Admin | `{"scope": "company", "tenantId": …, "reason": …}` or `{"scope": "all", "reason": …}` |
| `POST /api/agents/policy/platform/holds/lift` | Super Admin | `{"holdId": …, "reason": …}` |

- **Refusals**, each with a reason code and the request ID:
  - 403 `AGENT_POLICY_ROLE` for any other role (the code RBAC-01's walk already reads as a role refusal);
  - 422 `AGENT_POLICY_INVALID` or `AGENT_POLICY_REASON_REQUIRED` (blank reason, wrong scope, company missing or named
    with `all`);
  - 404 `PLATFORM_HOLD_COMPANY_UNKNOWN` / `PLATFORM_HOLD_UNKNOWN`;
  - 409 `PLATFORM_HOLD_IN_FORCE` (a second hold on the same scope) / `PLATFORM_HOLD_NOT_IN_FORCE` (lifted already).
- **One writer at a time.** Placing and lifting take one advisory lock.
- **Audit rows.** Each place and lift writes one `audit_logs` row per held company:
  - the action is `agent_policy.paused` or `agent_policy.resumed`, with `details.key = "*"`, which are the rows
    SEC-05's `stop_switch` rule reads;
  - the details also hold `platformHold`, `scope`, `reason` and `request_id`, so the alert's reference names the
    request;
  - a hold on every company writes a row for each active company.
- **A hold changes nothing else.** It writes `platform_holds` and those audit rows and nothing more. No row of
  `autonomy_policies`, `agent_lane_state` or `validation_rules` is touched.
- **Lifting gives back exactly what the company had chosen.** That includes its own stop switch, if it had set one.

## Decisions made while building

1. **The hold is read in `stops()`, not in `snapshot()` alone.** `stops()` is the one place that both `decide` and
   the playbooks' own "is this company stopped" checks read, so one check covers both. That matches "the held
   companies behave as paused".
2. **"No agent job is claimed": jobs are claimed and then skip, as with the company's own stop switch.**
   `dispatcher.claim()` (AG-08) has no stop check for a company's own pause either; each playbook checks `stops()`
   when it starts. A job claimed during a hold ends `succeeded` without acting: the Measure's 20 jobs show 0 acting.
   Filtering held companies in `claim()` would mean editing `services/agents/dispatcher.py`, which is outside this
   package's Touches. It is follow-up 1.
3. **No new action name for SEC-05.** A new `platform_hold.*` action would need a change to
   `services/alerts/rules.py` (outside Touches). The rows reuse `agent_policy.paused` / `.resumed` with key `*`, so
   SEC-05's "stop switch used" alert fires today. The alert names the Super Admin ("RBAC-03 Super Admin set the
   company's stop switch."), and the row's resource is `platform_holds:<id>`, so the two kinds of stop can be told
   apart. Wording of its own is follow-up 2.
4. **"Agent log" means `audit_logs`.** The hash-chained `agent_actions` log accepts only company roles and agents
   (`ledger.LOG_ROLES`), never a Super Admin. SEC-05 reads `audit_logs`, which AG-01 made append-only.
5. **One hold per scope at a time.** A second hold on the same company, or a second hold on every company, is
   refused 409. A company hold and the every-company hold can stand together: each is a layer, and lifting one
   leaves the other.
6. **The Super Admin may use the routes inside or outside a support session** (`super_admin = "always"`), the same
   as AG-05's platform-ceiling routes. No support session binds a company under `/api/agents`.
7. **The hold's id goes in the lift's body, not in the path.** SEC-03's company-isolation test requires every
   path parameter to have a source of company rows (`test_every_walked_path_parameter_has_a_source`). A hold is a
   platform row, not a company's, and that test file is outside Touches. A body field avoids both.
8. **The migration is dated 21 December**, the day it was written, after AG-03's `20261219_agent_schema.sql`. It
   needs that file's `agent_log_append_only()` function.
9. **A table that cannot be read means nothing runs.** This includes the window between deploying the code and
   running the migration. Render runs `migrate` as the pre-deploy command (`render.yaml`), so that window should not
   occur.

## Migration: number and safety

- **File:** `database/migrations/20261221_platform_holds.sql`.
- **Additive only.** It adds one table, two indexes, one function and three triggers on the new table. No existing
  table, column, row, constraint or function changes. The only lock on existing tables is the short foreign-key lock
  on `tenants` and `users` while the table is created (`lock_timeout` 5 s).
- **Safe twice.** Everything is `IF NOT EXISTS` / `CREATE OR REPLACE` / `DROP TRIGGER IF EXISTS`.
- **Checked on an upgrade.** A database was built from `origin/features`' schema file and migrations, with a company
  row in it. `apply_migrations` with this branch applied only `20261221_platform_holds.sql`; the file was then run
  once more by hand without error; the three triggers exist and the company row is untouched.
- **What it changes on the live database once deployed:** nothing, until a Super Admin places a hold. An empty table
  means no company is held.

## How it was checked

- **The package tests.** Local loopback PostgreSQL 16, disposable database:
  `.venv\Scripts\python -m pytest tests/integration/test_platform_hold_postgres.py -q -p no:cacheprovider -s`,
  9 passed. The Measure line it prints:

  ```
  RBAC-03 measure: held 0 of 20 acted; table unreadable 0 of 20 acted; after the lift 20 of 20 acted; lane modes before/after True
  ```

  The Measure runs 20 `agent_jobs` rows per phase through the dispatcher's own `run_one` (claim, run, finish). The
  job's handler asks `policy_store.evaluate` about company A's live tier 2 lane and "acts" when the answer is tier 1
  or tier 2, as a live playbook would before it executes. In each phase the reasons are:
  - **Held:** all 20 are `stop:company` and the jobs end `succeeded`.
  - **Table renamed away:** all 20 are `stop:policy_unavailable`.
  - **After the lift:** the lane's mode, owner and confirmed figures are identical, and 20 of 20 act.
- **The other tests, by Done-when point:**
  - append-only: UPDATE, DELETE and TRUNCATE are refused, and the guard's refusals are tested;
  - who, when, which scope, the reason and who lifted are recorded;
  - only a Super Admin places, lifts or lists: a local admin and an accountant get 403, and no sign-in gets 401;
  - a reason is required (an empty or blank reason is refused);
  - a hold changes none of the company's rows, and `view()` after the lift equals `view()` before;
  - a hold on every company holds both companies and writes one audit row each;
  - SEC-05's `collect()` raises "set" and "lifted" stop-switch alerts whose reference holds the response's request ID;
  - a Super Admin, with and without a support session, is refused 403 `SUPER_ADMIN_NOT_ALLOWED` on four company
    policy routes, and `policy_store.lift` refuses it;
  - after a platform hold is lifted, the company's own stop switch is still set until its local admin lifts it;
  - with the table unreadable, `stops()` and the Bills playbook raise, `evaluate` answers tier 3 and the policy screen
    answers 503.
- **Neighbouring suites against the same local database:**
  - RBAC-01's role-matrix walk (`test_role_matrix_postgres.py`) and SEC-03's company-isolation walk
    (`test_company_isolation_postgres.py`), which call the new routes;
  - AG-05 (`test_agent_policy_postgres.py`), AG-10 (`test_bills_shadow_postgres.py`), AG-11
    (`test_bank_shadow_postgres.py`), AG-08 (`test_agent_dispatcher_postgres.py`), AG-03 (`test_agent_schema_postgres.py`)
    and `test_schema_remediation.py`;
  - `tests/unit/security`, `tests/unit/agents` and `tests/unit/docs`.

  The same set ran on `origin/features` 32e144b and on this branch, each in its own scratch database
  (`accounting_test_rbac03_base` / `_branch`, dropped afterwards). Both have the same 12 failing names, all in
  `test_schema_remediation.py` and `tests/unit/security` (`test_integration_safety.py`, `test_security.py`). The branch
  has 9 more passes, which are this package's tests: base 657 passed, branch 666 passed.
- **The full suite without a database.** This branch against `origin/features` 32e144b, run the same way; the
  comparison is in the pull request.
- **Lint and types:** `ruff check` on the three Python files, and `mypy --explicit-package-bases
  --follow-imports=silent` on `platform_hold.py` and `policy_store.py`. Both clean.

## Outside the Touches list

- `security/role_matrix/agents.platform_hold.toml`: the RBAC-01 rule says a package that adds a route edits its
  module's matrix file in the same pull request, and the coordinator asked for the rows.
- `docs/specs/RBAC-03.md`: this file (AGENTS.md).
- `tests/integration/test_agent_schema_postgres.py`, one line. AG-03's upgrade test asserted that its migration is the
  only one `apply_migrations` applies after it (`applied == [MIGRATION.name]`). Any later migration breaks that, so the
  test now asserts that AG-03's migration is applied first and that every other one sorts after it. The rest of the
  test is unchanged.
- No registry edit was needed: `services/routes/agents/__init__.py` registers every module in its folder.

## What was not tested

- The hosted database (Neon) and Render: nothing was deployed and no shared database was touched.
- A worker that holds a job across the moment a hold is placed. A job already past its `stops()` check finishes its
  run. The next job, and the next run of the same job, sees the hold.
- `runner.execute_as_agent` on a tier 1 or 2 action decided before the hold. Nothing calls it automatically yet (no
  live lane ships), and it does not re-check stops (follow-up 3).
- The Super Admin console screen (FE-11, frontend repository).
- Many companies under a hold on every company: one audit row is written per active company, in the same
  transaction.

## Follow-ups (not in this diff)

1. **`dispatcher.claim()` could skip held and stopped companies**, so that a held company's job is not claimed at all
   (the literal "no agent job is claimed"). This would apply to the company's own stop switch too.
   `services/agents/dispatcher.py` is outside this package's Touches.
2. **SEC-05's alert could word a platform hold apart from the company's own stop switch.** It can read
   `details.platformHold` and write, for example, "The platform admin placed a hold on the company." (in
   `services/alerts/rules.py`).
3. **`runner.execute_as_agent` could re-check `stops()` at execution time**, so that an action decided before a hold
   does not run after it. This would matter once a live lane executes automatically.
4. **FE-11** shows the holds, places and lifts them on the Super Admin console. The company screen can show
   `stops.platformHold`.
