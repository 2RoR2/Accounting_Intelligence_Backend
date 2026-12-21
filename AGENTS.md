# AGENTS.md: AccordAI backend

Instructions for coding agents (Codex reads this file; Claude Code reads it through `CLAUDE.md`). It holds
what the code does not show. The map of the system is [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Commands

Windows PowerShell, from the repository root. CI and Render use Python 3.12 on Linux; 3.13 also works. If
`python --version` shows another version (2.7 on some team laptops), make the venv with `py -3.13 -m venv .venv`.

Set up once:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env    # then fill it in as docs/LOCALHOST.md section 2 says; never commit or print it
```

Local database (PostgreSQL 16 in Docker on `127.0.0.1:5433`; any PostgreSQL on your own machine also works):

```powershell
docker compose up -d db
.venv\Scripts\python services\admin\manage.py migrate
.venv\Scripts\python services\admin\manage.py seed-knt    # fictional KNT demo books; prints new demo logins once
docker compose exec db createdb -U postgres accounting_test    # once: the disposable database for tests
```

`migrate` loads `database/PostgreSQL Database schema.sql` into an empty database, then applies every file in
`database/migrations/` it has not applied before. `seed-knt` refuses to run unless
`APP_ENV=development`, `DATABASE_URL` points at `127.0.0.1` or `localhost`, and `S3_BUCKET` is empty. It also
needs `AUTH_SECRET`. Other demo companies and `reset-knt` are in [docs/COMPANY_PACKS.md](docs/COMPANY_PACKS.md).

Run the API (the health check is `http://127.0.0.1:8000/api/health`):

```powershell
.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Tests:

```powershell
# one file, and one test in it
.venv\Scripts\python -m pytest tests/unit/docs/test_doc_paths.py -q -p no:cacheprovider
.venv\Scripts\python -m pytest tests/unit/docs/test_doc_paths.py::test_a_missing_path_is_reported -q -p no:cacheprovider

# a PostgreSQL test file, against the disposable local database
$env:TEST_DATABASE_URL = "postgresql://postgres:<DB_PASSWORD>@127.0.0.1:5433/accounting_test"
.venv\Scripts\python -m pytest tests/integration/test_idempotency_postgres.py -q -p no:cacheprovider

# the full suite without a database (compare failing test names with origin/features). PowerShell cannot
# hold an empty variable, and database/connection.py then reads .env, so keep TEST_DATABASE_URL out of .env too
Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
.venv\Scripts\python -m pytest tests -q -p no:cacheprovider --ignore=tests/acceptance --ignore=tests/live

# what CI runs (.github/workflows/ci-cd.yml)
.venv\Scripts\python -m pytest tests/extraction/test_text_llm.py tests/extraction/test_extraction_lift.py -q -p no:cacheprovider
```

Lint and type-check (CI checks only the AI boundary; run ruff on every file you change):

```powershell
.venv\Scripts\python -m ruff check services/extraction/ai/text_llm.py tests/extraction/test_text_llm.py
.venv\Scripts\python -m mypy services/extraction/ai/text_llm.py --ignore-missing-imports
```

Reading accuracy, when a change touches extraction: `.venv\Scripts\python scripts\lite_benchmark.py --ai off`
(the tuning set; the logged numbers are in `docs/ACCURACY_LOG.md`).

## Rules the code does not show

Git and scope:
- Branch from `origin/features`. One branch and one pull request per package, into `features`.
- Never push to, merge into or rewrite `features` or `main`. Jonathan merges. No force pushes.
- The package's "Touches" list is the limit of what may change. Anything else you find goes in the pull
  request as a follow-up, not into the diff.
- Each pull request adds `docs/specs/<package id>.md`: the package text, the decisions made while building,
  and how it was checked.

Data and secrets:
- Tests and experiments use a PostgreSQL on your own machine only. `tests/conftest.py` stops the run (exit
  code 4) when `TEST_DATABASE_URL` is not a loopback address or is the same database as `DATABASE_URL`.
  Never connect to the shared Neon database; never deploy; never change Render, Neon or Vercel settings.
- Synthetic data only: the company packs, the documents in `ai/`, generated documents. No real client
  document (`docs/adr/0005-synthetic-data-only.md`).
- Never read, print or commit `.env` or any secret. `.claude/settings.json` denies AI sessions the Read tool
  on `.env` and every `.env.*` file, `.env.example` included; see the variable names with
  `git show HEAD:.env.example`. The deny rules are a safety net, not a guarantee: a shell command can still
  read a file. The real protection is that secrets live only in git-ignored `.env` files.

How the code works where it is easy to get wrong:
- Every query filters by company (`tenant_id`). The database has no row-level security, so a query that
  forgets the filter leaks another company's books. Take the company from `tenant_scope(user)` in `main.py`:
  a super admin has a company only inside a support session (`X-Support-Session` header).
- Every non-GET request needs the header `X-Requested-With: AccountingIntelligence` and an allowed `Origin`,
  or the middleware in `main.py` answers 403. Route tests send both (see the `HEADERS` constant in
  `tests/integration/test_idempotency_postgres.py`).
- Routes live in `services/routes/<area>/routes.py` and are added in `services/routes/registry.py`. A new
  route file that is not registered there is never served.
- A schema change is a new, idempotent file in `database/migrations/` (`<YYYYMMDD>_<name>.sql`) plus the same
  change in `database/PostgreSQL Database schema.sql`. A fresh database loads the schema file and then runs
  every migration again (`database/schema_compatibility.py`), so a migration must run safely twice.
- `tests/conftest.py` switches older tests to the Redis/RQ queue and the Docling reader. Mark a test
  `@pytest.mark.runtime_defaults` to test the shipped defaults (inline queue, lite reader).
- Over 100 tests already fail on `features` (101 in `docs/CI_CD.md`; the count moves with the machine). "The
  tests pass" means no new failing test name compared with `origin/features`, until the whole suite is the gate.
  Run both sides the same way: a `.env` in the checkout changes about ten results.
- Every security refusal returns a reason code and a request ID that matches the server log.
- Guard rails that never move: record the tax printed on a document, never compute or file tax; never start
  a payment; nothing is approved or posted automatically outside a lane switched on by a person
  (`docs/adr/0004-model-proposes-rules-decide-code-acts.md`).
- Accuracy claims use the hold-out set, never the tuning set.

## Definition of done

- The package's "Done when" and "Measure" are met, and the pull request shows the command and its output.
- New tests sit where the package says (`tests/unit/<area>/`, `tests/integration/test_*_postgres.py`) and
  pass against a local database.
- The full suite shows no new failing test name compared with `origin/features`.
- Lint and type-check pass on the files touched.
- Only files in the package's "Touches" list changed, and no secret or real address is in the diff.
- On the small hosting profile the OCR memory peak did not rise.
- The pull request says what was not tested.

## Where to read more

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): the one-page map of the system.
- [docs/SECURITY_ARCHITECTURE.md](docs/SECURITY_ARCHITECTURE.md): sign-in, roles, company isolation, refusals, logs, alerts and the supply chain.
- [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md): every place a model is called, what leaves the system, the switches, caps and evaluation sets.
- [docs/adr/](docs/adr/): one record per decision; copy `docs/adr/0000-template.md` for a new one.
- `docs/specs/`: one spec per package, added by that package's pull request.
- [docs/LOCALHOST.md](docs/LOCALHOST.md): full laptop setup, demo data and test accounts.
- [docs/PLANNER_PLAYBOOK.md](docs/PLANNER_PLAYBOOK.md): roles, the planning loop and the merge gates.
- [docs/CI_CD.md](docs/CI_CD.md): the pipeline and its known failures.
- [docs/DEPLOY_UAT.md](docs/DEPLOY_UAT.md): the hosted environment (Jonathan deploys).
- [docs/AI_SECURITY.md](docs/AI_SECURITY.md): the AI security controls and their tests.
- [docs/ACCURACY_LOG.md](docs/ACCURACY_LOG.md): reading accuracy, run by run.
- [docs/api/](docs/api/): notes for the newer API areas.
- [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md): settings, validation rules and older detail.
