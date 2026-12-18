# SEC-02 · Dependencies and build integrity

Debugging note: [docs/security/debug/SEC-02.md](../security/debug/SEC-02.md). How to work with the lock day to
day: [docs/CI_CD.md](../CI_CD.md), "Dependencies and the lock file".

## Package text (agreed plan, section 9.1, approved 17 December 2026)

- Goal and tier: a poisoned or vulnerable package is caught before it is installed (12.2, 12.5). Moves no
  tier.
- Touches: `.github/workflows/ci-cd.yml`; `requirements.txt` and `requirements-dev.txt`; new
  `requirements.lock`; new `.github/dependabot.yml`; the install line of `scripts/render_build.sh`, which is
  what Render runs; the install line of the `Dockerfile` (before OPS-01, 9.8).
- Needs: nothing. OPS-01 follows it on the `Dockerfile`.
- Done when: the pipeline, the Render build script and the image all install from one lock file with
  hashes; the pipeline runs a dependency audit and a secret scan and fails on a finding; build actions are
  pinned by commit; the pipeline runs the whole test suite; the deploy step cannot run without a named
  approver; a new release of a dependency waits some days before it is taken, unless it fixes a known flaw,
  and the builder confirms which tool gives that delay; the three optional requirement files are locked the
  same way or listed as out of scope with the reason.
- Measure: a seeded vulnerable version fails the pipeline; a seeded fake key fails the scan.
- Risk note: running every test in the pipeline may expose tests that fail today. The lock must carry
  hashes for each platform the system is built on, including Arm if staging is an Arm host (6.1).

## What changed

| File | Change |
|---|---|
| `requirements.lock` (new) | One universal lock of `requirements-dev.txt` and everything it includes (runtime, RQ, test tools), 89 packages, each pinned with the SHA-256 of every file the version publishes. Made with `uv pip compile --universal --python-version 3.12 --generate-hashes --exclude-newer 2026-12-11` |
| `requirements-dev.txt` | Adds `pip-audit>=2.9,<3`; a comment says the lock is the install list. `requirements.txt` is unchanged |
| `.github/workflows/ci-cd.yml` | New jobs `Dependency audit` and `Secret scan`; `Test backend` installs the lock with hashes, checks the lock against the ranges and runs the whole suite; actions pinned by SHA; Postgres service pinned by digest; weekly scheduled run; deploy job in the `production` environment with a fail-closed approver check |
| `.github/pip-audit-known.txt` (new) | The 72 advisories already in production's versions, by ID |
| `.github/known-test-failures.txt` (new) | The tests that already fail on `features`, by ID, one reason each |
| `.github/dependabot.yml` (new) | Weekly updates for actions and pip, with `cooldown` |
| `scripts/render_build.sh` | The install line: `python -m pip install --require-hashes -r requirements.lock` |
| `Dockerfile` | The install lines: copies `requirements.lock` and installs it with `--require-hashes` |
| `docs/CI_CD.md`, `docs/security/debug/SEC-02.md`, this file | Docs |

The two `.github/*.txt` lists are not named in "Touches". The brief asked for an explicit known-failures list
("for example a deselect file with one reason per test"); the advisory list is the same idea for the audit.
Both sit beside the workflow that reads them.

## Decisions made while building

1. **One universal lock, made with uv.** `uv pip compile --universal` resolves once for all platforms,
   writes platform-only packages with a marker, and records the hash of every wheel and source file each
   pinned version publishes. So one file installs on Linux x86_64 (Render, the pipeline, the image), Linux
   Arm, and Windows or macOS laptops. pip-tools can only resolve for the machine it runs on. uv is free.
2. **Is Arm needed? Yes, covered.** Plan 6.1 names Oracle's free Arm server as a possible team staging host.
   The lock already carries the `manylinux ... aarch64` wheel hashes (for example 36 hashes for
   `onnxruntime`), so nothing more is needed. Not proved on an Arm machine: no install has run on one.
3. **The runtime installs the whole lock, test tools included.** pip cannot install part of a hashed lock:
   with `--require-hashes` every requirement must be an exact pin with hashes, so `-r requirements.txt` with
   the lock as a constraint file is refused (tried: "all requirements must have their versions pinned with
   =="). The other way out is a second lock, which the package rules out. About 30 tool packages (pytest,
   ruff, mypy, pip-audit and their dependencies) are therefore installed on Render and in the image. The app
   never imports them, so run-time memory does not change; build time and disk do. A follow-up can split
   the lock if build time matters.
4. **The cooldown is Dependabot's `cooldown`.** Set to 7 days (30 for a new major version of a Python
   package). GitHub's options reference says cooldown applies to version updates only, so security updates
   are proposed at once: that is the "unless it fixes a known flaw" exception. For a lock made by hand, uv's
   `--exclude-newer <date>` gives the same delay; this lock was made with the date seven days back
   (2026-12-11), which is why, for example, `python-dateutil` is 2.9.0.post0 and not the 4.0.0 released this
   week.
5. **Dependabot cannot update the lock itself.** Its pip and uv ecosystems read only files ending in `.txt`
   or `.in` (checked in dependabot-core's `uv/file_fetcher.rb`), and the plan fixes the name
   `requirements.lock`. So Dependabot proposes range changes, and the new pipeline step "Check the lock
   matches the requirement files" fails such a pull request until someone regenerates the lock on it. That
   step uses only pip: `pip check`, then `pip install --no-index --dry-run -r requirements-dev.txt`, which
   fails when a range is not met by what the lock installed.
6. **The audit reads the lock, not the environment.** `pip-audit --requirement requirements.lock
   --require-hashes --disable-pip` audits every pinned line, Windows-only ones included, and is not affected
   by the runner's own pip. A scheduled run every Monday re-audits the pins, so a flaw published after the
   last push is reported within a week even if nobody pushes.
7. **Today's advisories are listed, not fixed.** The audit found 72 advisories (pip-audit counts 99 with
   duplicates) in four packages production installs today: Pillow 11.3.0 (59), Starlette 0.41.3 (7),
   cryptography 46.0.7 (4) and anyio 3.7.1 (2). Every fix is outside the current ranges: Pillow 13, Starlette
   1.3 (which needs a newer FastAPI), cryptography 50, anyio 4. Upgrading them changes run-time behaviour, so
   it is a follow-up package, not this one. `.github/pip-audit-known.txt` lists them by ID, so any other
   advisory fails the pipeline. This is the most important follow-up of SEC-02: the app opens uploaded images
   and PDFs with Pillow, and several of these flaws are memory-safety bugs in image decoders.
8. **The secret scan covers the new commits only.** gitleaks over the whole history finds 238 matches (most
   in an old `.diagnostics` file) and 5 in the current tree, all false positives (hashes, test fixtures)
   except one: see "Found while building". Scanning only what a push or pull request adds keeps the gate on
   new mistakes without an allow-list. gitleaks is downloaded from its release and checked against the
   SHA-256 in the workflow: no licence key, no third-party action. `--verbose` prints each finding's rule,
   file, line and commit; `--redact` keeps the value out of the log.
9. **"The whole suite" is the one AGENTS.md defines:** `pytest tests --ignore=tests/acceptance
   --ignore=tests/live`. The first pipeline run included `tests/acceptance`; importing it installs a
   process-wide guard (`tests/acceptance/support/phase4a_guard.py`) that refuses every database connection
   except its own Docker target, and 448 Postgres tests errored for that reason alone. `tests/acceptance` is a
   set of harness scripts for dedicated Docker targets, Redis, Docling and a browser; `tests/live` needs a live
   API and worker (`D1A_LIVE=1`). Neither can run in the pipeline as written.
10. **Known test failures are deselected by ID.** `.github/known-test-failures.txt` holds one pytest node ID
    and one reason per line; the workflow turns each into `--deselect`. Any other failure fails the job.
    Deselecting, rather than marking them expected-to-fail, needs no change to `tests/conftest.py`, which is
    outside "Touches".
11. **The approver gate is a GitHub Environment, and it fails closed.** The deploy job now runs in the
    environment `production`. GitHub pauses a job in an environment with required reviewers until one of
    them approves. A job that names an environment which does not exist creates it with no rules, so the job
    also reads the environment through the API before calling the deploy hook and stops with
    `DEPLOY_APPROVER_MISSING` if it has no required reviewer. That check runs only when
    `RENDER_DEPLOY_HOOK_URL` is set, so today's behaviour (no hook, a message, no deploy) is unchanged. The
    repository is public and owned by a personal account, so environments with required reviewers are
    available on the free plan.
12. **Pins.** `actions/checkout` v7.0.1 and `actions/setup-python` v7.1.0, by full commit SHA with the tag in
    a comment; Dependabot keeps both current. `postgres:16-alpine` by its index digest. Checkouts set
    `persist-credentials: false`. The `Dockerfile` base image (`python:3.12-slim`) is not pinned by digest:
    that line is OPS-01's (9.8). It is a follow-up there.

## Optional requirement files

- `requirements-rq.txt`: locked, through `requirements-dev.txt`.
- `requirements-docling.txt`: out of scope. The legacy Docling reader pulls in PyTorch, whose wheels differ per
  platform and accelerator and run to several GB; it is the default on no host and cannot run in Render's
  512 MB. `scripts/render_build.sh` still installs it, unhashed, only when `EXTRACTION_ENGINE=docling`.
- `requirements-langgraph.txt`: out of scope. No host installs it and the default runner does not need it.

## Steps for the repository owner

A workflow file cannot create an environment's rules. Jonathan, in the GitHub web interface:

1. Open the repository, then **Settings**, then **Environments**, then **New environment**. Name it exactly
   `production` and click **Configure environment**.
2. Tick **Required reviewers** and add yourself (and any other person who may approve a deploy). Click
   **Save protection rules**. Leave **Prevent self-review** off: you merge to `features` yourself, so with it
   on nobody could approve your own merges.
3. Under **Deployment branches and tags**, choose **Selected branches and tags** and add the rules `features`
   and `main`.
4. Optional, recommended: move `RENDER_DEPLOY_HOOK_URL` (if it is ever set) from the repository secrets to
   this environment's secrets. An environment secret is given to the job only after approval.
5. Optional: under **Settings**, **Code security**, turn on **Dependabot alerts** and **Dependabot security
   updates**. Version updates need no switch, but GitHub reads `.github/dependabot.yml` from the default
   branch, `main`, so they start only once this file reaches `main`; their pull requests then go to `features`
   (`target-branch`). Security update pull requests target `main`.
6. After this pull request merges, add `Dependency audit` and `Secret scan` to the required status checks of
   `features` and `main` (Settings, Branches), beside `Test backend`.

To check the gate: the next push to `features` shows the deploy job as "Waiting" with a **Review deployments**
button. Today, with no hook set, approving it only prints that the hook is not configured.

## How it was checked

### Pipeline runs on this branch

| Run | What it showed |
|---|---|
| 50194806166 | First run, `pytest tests` including `tests/acceptance`: 448 errors, all `IsolationError: Unscoped PostgreSQL connection forbidden` (decision 9). Audit and secret scan passed |
| 50195444256 | The suite as AGENTS.md defines it, nothing deselected: 174 failed (145 tests, plus 29 failed subtests inside other tests), 3170 passed, 29 skipped, in 15 min 10 s. This is the baseline of `features`: the branch changes no application or test code. Audit and secret scan passed; the lock installed with `--require-hashes` and passed the lock check |
| 50198246576 | With the 147-line known list: 151 deselected, 3163 passed, 1 failed: `test_spot_check_is_stable_per_revision_and_about_one_in_twenty`, which passed in the run before. It is flaky by design (40 random draws at 1 in 20 must hit at least once; all miss in about 13% of runs), so it joined the list as the 148th line |
| (head of the pull request) | All jobs green; see the pull request |

### Known test failures (148)

All are in `.github/known-test-failures.txt` with one reason each. By cause:

| Tests | Cause |
|---|---|
| 35 | `tests/unit/security/test_signin_hardening.py`: `setUp` runs `TRUNCATE` on `audit_logs`, which AG-01's append-only trigger refuses. SEC-01 and AG-01 merged in the same round, so none of SEC-01's tests passes on `features` today |
| 30 | The route answers 503 ("Account service is unavailable") under the test's fixture: `test_field_corrections`, `test_mutation_guards`, `test_accounting_contract`, `test_review_timestamp` and others |
| 26 | Read `DATABASE_URL`, which the pipeline leaves empty on purpose: `test_upload_kind_auto*`, `test_exports`, `test_api_hardening`, `test_bank_preview_contract` |
| 11 | Legacy SQLite fixtures: a duplicate `created_at` column (6) and colliding `pending_jobs.id` (5) |
| 5 | `test_schema_remediation` names test methods that no longer exist |
| 4 | Fixture schema older than the startup check (`DATABASE_SCHEMA_INCOMPATIBLE`), among them `test_security.py::AccountTests::test_csrf_and_password_policy` |
| 4 | `'NoneType' object has no attribute 'state'` under the test's fixture |
| 3 | Patch names `main.py` no longer has |
| 2 | Need the optional Docling reader (out of scope) |
| 2 | Import `manage` without `services/admin` on the path |
| 1 | Flaky by design (above) |
| 1 | Reads a file that is not in the repository |
| 24 | Single assertions, each with its own message in the file |

`test_totp_generation_and_secret_encryption`, named in the brief as failing on `features`, passes in the
pipeline. It fails on a laptop whose `.env` sets values the pipeline does not (AGENTS.md: "a `.env` in the
checkout changes about ten results").

### Seeded proofs (Measure)

Both were run on a throwaway branch, `claude/sec02-proof-throwaway`, holding this branch plus two commits marked
"never merge", in pipeline run 50198295032. The branch was then deleted from GitHub and locally; neither commit
is on this branch.

- **A seeded vulnerable version fails the pipeline.** `jinja2==2.10` added to `requirements-dev.txt` and the
  lock regenerated. Job `Dependency audit`: "Known advisories carried: 72", then "Found 12 known
  vulnerabilities, ignored 99 in 1 package", listing jinja2 2.10 with PYSEC-2019-217, PYSEC-2021-66 and
  PYSEC-2026-1471/1473/1474/1475; exit code 1.
- **A seeded fake key fails the scan.** A file with `service_api_key = "<40 random letters and digits>"`,
  made for the proof and never used anywhere. Job `Secret scan`: "Scanning commits in
  FETCH_HEAD..251c8e6...: 5", then `RuleID: generic-api-key`, `File: sec02_fake_key_proof.py`, `Line: 2`,
  `Secret: REDACTED`, "leaks found: 1"; exit code 1.

### Local checks

- `pip-audit --requirement requirements.lock --require-hashes --disable-pip` with the known list: "No known
  vulnerabilities found, 99 ignored"; without it, the 72 advisories of decision 7.
- gitleaks 8.30.1 over the whole history and the current tree (decision 8).
- `pip install --dry-run --require-hashes -r requirements.lock` on Windows with Python 3.13: 89 packages
  resolved and hash-checked, so the universal lock also serves laptops.
- Every line of the known list matches exactly one collected test (the file-signature line matches its five
  parameters): 151 deselected, as the pipeline then reported.
- No Python file changed, so lint and type-check are unchanged.

## Found while building (not fixed here)

1. **An apparent Kaggle API key is in the public repository's history.** `kaggle.json`, added in commit
   `344e487` (21 September 2026, "Add Qwen2-VL batch extraction pipeline and JSON dataset"), holds a username
   and a key. The commit is not on `features` but is reachable from the public tags `v1.0.1`,
   `v1.0-final-demo` and `archive/sprint1-2`. The value was not printed or copied. Action for the key's owner:
   revoke it on Kaggle (Account, API, "Expire API Token") and make a new one. Rewriting history is not
   needed once the key is dead.
2. **72 advisories in production's dependencies** (decision 7). Proposed follow-up package: upgrade Pillow to
   13, cryptography to 50, anyio to 4, and FastAPI with Starlette to a line that includes Starlette 1.3.1, then
   delete their lines from `.github/pip-audit-known.txt`.
3. **The `Dockerfile` base image is pinned by tag only** (decision 12). For OPS-01.
4. **The runtime installs the test tools** (decision 3). A split lock is a follow-up if build time or image
   size matters.

## Not tested

- No install on an Arm machine; Arm coverage rests on the hashes in the lock.
- Render's build was not run: Render deploys are manual and need Jonathan's approval. The command it runs,
  `pip install --require-hashes -r requirements.lock` on Python 3.12, is the one the pipeline runs on Linux.
- The Docker image was not built: Docker was not running on the build machine. Same install command.
- The deploy job's approver check has not run: it needs `RENDER_DEPLOY_HOOK_URL`, which is not set. Its API
  call reads a public endpoint of a public repository.
- Dependabot's first run happens only after merge.
