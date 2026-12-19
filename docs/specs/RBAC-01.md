# RBAC-01 · The role matrix as files, and a test that walks every route

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`)

- Goal and tier: one place that says which role may call which route, and a test that fails when the code and that
  place disagree (15.5, rule 7). Moves no tier.
- Touches: new `security/role_matrix/__init__.py` and one small data file beside it for each route module, found by
  folder; new `tests/integration/test_role_matrix_postgres.py`. No route file.
- Needs: SEC-03, whose route walk it reuses.
- Done when: every registered route has a row in the matrix file of its own route module, with the roles it
  accepts and whether a Super Admin needs a support session; the test calls each route as each of the three roles
  and as nobody, and compares the answer with the file; a route with no row fails; a route whose roles changed
  while its file did not fails; agents are not a column, because an agent cannot sign in (AG-03) and its actions
  are decided by `decide` (AG-05); the two permission routes are marked "stored, not enforced".
- Measure: no route is left out; the run takes under a minute; a role set changed on purpose fails the test.
- Rule for every later package: RBAC-01 covers every route that exists when it merges. From then on, a package that
  adds or changes a route edits the matrix file of that route module in the same pull request.

## The files

`security/role_matrix/` holds one TOML file per route module, named after the module without `services.routes.`.
For example, `erp.documents.toml` holds the rows of `services/routes/erp/documents.py`. The first version has 38
files and 321 rows, one for each registered route method. A row:

```toml
"GET /api/documents" = { roles = ["accountant", "local_admin"], super_admin = "session" }
```

| Field | Values |
|---|---|
| key | `"<METHOD> <path>"`, exactly as the route is registered |
| `roles` | who gets past the route's role check: `nobody` (no sign-in), `accountant`, `local_admin` |
| `super_admin` | `no`; `session` (only inside a support session); `platform` (only outside one); `always` |
| `note` | optional text. `stored, not enforced` marks `GET /api/permissions` and `PATCH /api/users/{user_id}/permissions` |

`security/role_matrix/__init__.py` loads and checks the files:
- `load()` returns every row and refuses a broken file or a route with a row in two files;
- `file_name(module)` gives the file a module's rows belong in;
- `super_admin_value()` turns a Super Admin's two answers into the column.

Agents are not a column, for the reasons the package gives.

## The test

`tests/integration/test_role_matrix_postgres.py`.

**Without a database.** These run in CI and in the plain suite:
- every registered route has a row in its own module's file;
- no row sits in another module's file;
- no row is stale;
- exactly the two permission routes carry `stored, not enforced`;
- the format checks refuse broken files.

**With the disposable local database.** This is SEC-03's walk, reused through
`from tests.integration import test_company_isolation_postgres as sec03`: its company seed, its signed-in `Actor`,
and its path, query and body filling.
- **The callers.** Every registered route method is called once by each of five callers: nobody, the company's
  accountant, its local admin, and a Super Admin without and with a support session for that company. Each call
  carries the company's own ids. The five callers run in parallel threads.
- **Reading the answers.** Each answer is read as "the role check refused" or "it let the caller through":
  - Refusals are listed in `ROLE_REFUSALS`: a 401 to sign in, the role check's 403, and the support-session and
    company reason codes.
  - A 401 or 403 that is not about the caller is listed in `OTHER_REFUSALS`: a switch that is off, a wrong
    password on the sign-in route, an account that must use the reset flow.
  - Any other 401 or 403 fails the test until someone classifies it. So does a crash in nobody's call, since nobody
    cannot get past a sign-in check into a crash.
- **The comparison.** The five answers must equal the row.
- **Measure: a role set changed on purpose.** `test_a_role_set_changed_on_purpose_fails` makes
  `services/routes/collections/routes.py` let every signed-in caller through, and checks that every route of that
  module then disagrees with its file.

Three things keep the answers about roles, and the walk harmless:

1. **A 422 would hide the role check.** The role checks run inside the handlers, after FastAPI has validated the
   request. During the walk, a request that fails validation still reaches its handler, with empty values for
   what was missing (`fastapi.routing.solve_dependencies` is wrapped in the test). In a first probe without this,
   75 routes answered nobody with a 422, so they could not be read.
2. **Nothing is kept.** Every commit the app makes during the walk is a rollback (`psycopg.Connection.commit`
   is replaced in the test). No route changes the company, deletes a user or signs an actor out, and the callers
   can run in parallel.
3. **Some handlers check input before sign-in.** These are the report dates, the ERP document type, the report
   name and the bodies of the public sign-in routes. They get valid inputs (`PATH_VALUES`, `QUERY_BY_NAME`,
   `BODIES`), so their answers come from the role check rather than an input error.

The walk turns on three server switches that would otherwise answer before the role check: `AI_ASSIST`,
`ENABLE_SHARE_LINKS` and `ENABLE_MYINVOIS_PREP`. Every `*API_KEY`, `SMTP_*` and `BREVO_*` value is blanked first, so
no model provider can be built and no email can be sent. The walk sends nothing off the machine.

## How the first version of the files was made

The 321 rows were written from what the code answers on `origin/features` 8755f98. They were then reviewed by hand,
and the review changed the test:
- In the first probe, nobody was not refused on 95 routes. Most of these routes do check sign-in, but a 422, a
  switch that was off, or an input check answered first. Items 1 and 3 above and the three switches fixed them.
- Fifteen routes are open to nobody:
  - the sign-in, reset, activation and second-factor routes;
  - `POST /api/auth/logout`;
  - `POST /api/company-requests`;
  - `GET /api/health`;
  - `GET /api/public/erp-share/{token}`.

So the files record the code as it is. They are not a statement of what it should be. The items below are for
review; none is a change in this package.

## For review (behaviour the matrix now records; no route file changed)

1. **A Super Admin passes the role check without a support session on 30 company routes**
   (`super_admin = "always"`). Examples: `GET /api/customers`, `GET /api/suppliers`, `GET /api/chart-of-accounts`,
   `GET /api/cost-centres`, `GET /api/custom-fields`, `GET /api/document-tags`, `GET /api/settings`,
   `PUT /api/settings`, `GET /api/processing/workers`.
   - Many are the Super Admin's own profile, settings and notifications.
   - SEC-03's walk shows that none returns a company's rows to a Super Admin without a session.
   - The matrix makes the list visible. Closing it is a SEC or RBAC follow-up on the route files.
2. **`GET /api/tenants` lets an accountant and a local admin through.** The answer appears to be their own company
   only (SEC-03 finds no leak). It is worth a look when RBAC-02 defines people and duties.
3. **Three routes are accountant only:** `POST /api/documents/{document_id}/review`,
   `POST /api/documents/review/bulk-submit` and `POST /api/review/bulk-submit`. A local admin is refused when
   submitting for review. This looks deliberate (a separation of duties), and the files keep it.
4. **`POST /api/auth/refresh` has no role column.** It reads the refresh cookie, and the walk sends none, so every
   caller is refused. Its row says so in its note.
5. **`GET /api/auth/authorize` answers per page** (`main.WORKSPACE_PERMISSIONS`). It is walked with
   `company/dashboard`, so its row is the local admin's.

## Decisions made while building

1. **TOML, one inline table per route.** A row stays one line, a review diff shows one line per changed route, and
   Python 3.11+ reads TOML with no new dependency.
2. **The file name is the module's dotted name** (`erp.documents.toml`), not a shortened one. It cannot collide,
   and the error message names the file to edit.
3. **`super_admin` has four values, not a flag.** "Needs a support session" (`session`) differs from platform routes
   that refuse inside a session (`platform`) and from routes open either way (`always`).
4. **The rows record the code today.** Changing a role is outside Touches; the "For review" list carries the
   questions.
5. **An unknown 401 or 403, or a crash for nobody, fails the walk** rather than being guessed as a pass or a refusal.
6. **The walk changes nothing in the database it builds.** Commits become rollbacks, so writes can be called by
   every role in parallel without one caller's write changing another's answer.
7. **The test reaches into FastAPI's `solve_dependencies` and psycopg's `commit`.** This is test-only and undone by
   `monkeypatch`. A FastAPI upgrade that renames `solve_dependencies` shows as a failing walk, not as a silent pass.

## How it was checked

All runs were on Windows with Python 3.13, against a throwaway PostgreSQL 18 on `127.0.0.1`. Every company was
synthetic.

| Check | Command | Result |
|---|---|---|
| The test file, with the database | `pytest tests/integration/test_role_matrix_postgres.py` with `TEST_DATABASE_URL` set | 13 passed in 48.7 s; the walk is 321 route methods × 5 callers in 32 s, and setup takes 7.4 s |
| Lint | `ruff check security/role_matrix/__init__.py tests/integration/test_role_matrix_postgres.py` | clean |
| Types | `mypy -m security.role_matrix --ignore-missing-imports --follow-imports=silent` | clean |
| Full suite, no database, compared with `origin/features` 8755f98 | `pytest tests -q --ignore=tests/acceptance --ignore=tests/live`, both sides the same way | branch 124 failed, 3176 passed, 552 skipped; base 125 failed, 3164 passed, 550 skipped. No new failing name. The branch's 95 names all fail on base; base's one extra (`test_spot_check_is_stable_per_revision_and_about_one_in_twenty`, a random spot check) is not touched here |

## Not tested

- The Linux CI runner. All runs were on Windows.
- AG-04's routes. AG-04 had not merged into `features` when this branch was made (8755f98). When AG-04 merges, its
  new route module needs its own file here, and the CI test `test_every_registered_route_has_a_row_in_its_own_modules_file`
  fails until it has one.
- Roles that depend on data rather than on the caller, such as a page in `GET /api/auth/authorize` other than
  `company/dashboard`, or a route that refuses a role only for some records. The walk calls each route once per
  caller.

## Follow-ups (outside the Touches list)

1. AG-04, and every later package that adds or changes a route, adds or edits rows in the same pull request.
2. The 30 routes in "For review" item 1, if the answer is that a Super Admin should need a support session there.
3. Once AG-04's runner exists, a row field for routes an agent's actions reach, if AG-05's `decide` needs to read
   it. This package keeps agents out of the matrix, as the plan says.
