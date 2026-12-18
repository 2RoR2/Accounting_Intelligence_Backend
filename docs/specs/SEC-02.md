# SEC-02 · Dependencies and build integrity

Debugging note: [docs/security/debug/SEC-02.md](../security/debug/SEC-02.md). How to work with the locks day
to day: [docs/CI_CD.md](../CI_CD.md), "Dependencies and the lock file".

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

Review of pull request #112 (coordinator, 18 December 2026) added: `autoDeployTrigger` off in `render.yaml`;
exact matching of the known failures with a weekly recheck; expiry dates on the carried advisories; a
Docker build and a clean run of the Render script in the pipeline; a runtime lock split from a dev lock;
a Docling guard and a hashed install in `docker-compose.yml`; a weekly full-history secret scan with a
fingerprint baseline; the Dependabot lock step. Approved extra touches: `render.yaml`,
`docker-compose.yml`, a pytest hook for the known failures.

## What changed

| File | Change |
|---|---|
| `requirements.lock` (new) | The runtime lock: `requirements.txt` and everything it pulls in, 54 packages, each pinned with the SHA-256 of every file the version publishes. Made with `uv pip compile --universal --python-version 3.12 --generate-hashes --exclude-newer 2026-12-11` |
| `requirements-dev.lock` (new) | The dev lock: `requirements-dev.txt` (runtime, RQ, test and pipeline tools), 89 packages, compiled with `--constraint requirements.lock`, so the 54 shared packages have the same versions and hashes |
| `requirements-dev.txt` | Adds `pip-audit>=2.9,<3`; a comment says the locks are the install list. `requirements.txt` is unchanged |
| `.github/workflows/ci-cd.yml` | Jobs `Dependency audit` (both locks, advisory expiry), `Secret scan` (new commits), `Build image and Render script`, `Test backend` (dev lock, lock checks, whole suite with exact deselection), and, weekly or by hand, `Secret scan (full history)` and `Recheck known test failures`; actions pinned by SHA; images pinned by digest; deploy job in the `production` environment with a fail-closed approver check |
| `tests/ci_known_failures.py` (new) | Pipeline-only pytest plugin: deselects the known failures by exact node ID, stops when a listed ID is not collected, and in recheck mode runs only them and fails when one passes |
| `tests/unit/ci/test_known_failures_plugin.py` (new) | Eight tests of the plugin |
| `.github/known-test-failures.txt` (new) | The 117 tests that already fail on `features`, one exact node ID and one reason each (152 until PR #113 fixed SEC-01's 35) |
| `.github/pip-audit-known.txt` (new) | The 72 advisories already in production's versions, by ID, each with `expires=` |
| `.github/gitleaks-history-baseline.txt` (new) | 238 gitleaks fingerprints of the findings already in history; no values |
| `.github/dependabot.yml` (new) | Weekly updates for actions and pip into `features`, with `cooldown` |
| `scripts/render_build.sh` | Installs the runtime lock with `--require-hashes`; refuses the unhashed Docling install unless `ALLOW_UNHASHED_DOCLING=1` |
| `Dockerfile` | Copies `requirements.lock` and installs it with `--require-hashes` |
| `render.yaml` | `autoDeployTrigger: "off"` |
| `docker-compose.yml` | The `worker-cpu` service installs `requirements-dev.lock` with `--require-hashes` |
| `docs/CI_CD.md`, `docs/security/debug/SEC-02.md`, this file | Docs |

The three `.github/*.txt` lists and the plugin are not named in "Touches". The brief asked for an explicit
known-failures list; the review asked for the exact-match hook, the expiry dates and the baseline. Each sits
beside the workflow that reads it.

## Decisions made while building

1. **Universal locks, made with uv.** `uv pip compile --universal` resolves once for all platforms, writes
   platform-only packages with a marker, and records the hash of every wheel and source file each pinned
   version publishes. So each lock installs on Linux x86_64 (Render, the pipeline, the image), Linux Arm,
   and Windows or macOS laptops. pip-tools can only resolve for the machine it runs on. uv is free.
2. **Is Arm needed? Yes, covered.** Plan 6.1 names Oracle's free Arm server as a possible team staging host.
   The locks carry the `manylinux ... aarch64` wheel hashes (for example 36 hashes for `onnxruntime`), so
   nothing more is needed. Not proved on an Arm machine: no install has run on one.
3. **Two locks with one set of versions (changed in review).** pip cannot install part of a hashed lock:
   with `--require-hashes` every requirement must be an exact pin with hashes, so `-r requirements.txt`
   with a hashed constraint file is refused (tried: "all requirements must have their versions pinned with
   =="). The first version of this pull request therefore installed the one lock everywhere, test tools
   included. The review asked for the split where it is cheap, and it is: `requirements.lock` is compiled from
   `requirements.txt`, and `requirements-dev.lock` from `requirements-dev.txt` with `--constraint
   requirements.lock`. The dev lock came out byte-for-byte the same pins and hashes as the single lock before
   it, and the runtime lock is its subset. A pipeline step compares the two and fails (`LOCKS_DIFFER`) if a
   shared package ever differs, so the pipeline still tests exactly what Render runs. "One lock file" in the
   package text now means one resolution, written as two files. The plan names `requirements.lock`, so the
   runtime keeps that name.
4. **What leaving the tools out saves on the 512 MB instance.** Memory at run time: nothing. The 35 dev-only
   packages (pytest, ruff, mypy, pip-audit, rich, pygments, rq, redis, fakeredis, pypdf and their
   dependencies) are never imported by the app, so the process's memory is the same with or without them. They
   cost disk and build time: about 90 MB installed (measured on a laptop venv; the largest are mypy and the
   ruff binary). The clean `python:3.12-slim` run of `scripts/render_build.sh` in the pipeline now installs 53
   packages into 500 MB of site-packages, and `pip show pytest` finds nothing there or in the image.
5. **The cooldown is Dependabot's `cooldown`.** Set to 7 days (30 for a new major version of a Python
   package). GitHub's options reference says cooldown applies to version updates only, so security updates
   are proposed at once: that is the "unless it fixes a known flaw" exception. For a lock made by hand, uv's
   `--exclude-newer <date>` gives the same delay; these locks were made with the date seven days back
   (2026-12-11), which is why, for example, `python-dateutil` is 2.9.0.post0 and not the 4.0.0 released this
   week.
6. **Dependabot cannot update the locks.** Its pip and uv ecosystems read only files ending in `.txt` or
   `.in` (checked in dependabot-core's `uv/file_fetcher.rb`). So Dependabot moves a range and the lock check
   fails its pull request until someone regenerates both locks on that branch. docs/CI_CD.md, "Dependabot pull
   requests need the locks regenerated", gives the steps, for security updates too. `target-branch: features`
   is set, but GitHub applies it to version updates only: security update pull requests target `main` and are
   redone against `features`.
7. **The audit reads both locks, not the environment.** `pip-audit --requirement <lock> --require-hashes
   --disable-pip` audits every pinned line, Windows-only ones included. A scheduled run every Monday re-audits
   the pins, so a flaw published after the last push is reported within a week even if nobody pushes.
8. **Today's advisories are carried with an expiry date (changed in review).** The audit found 72 advisories
   (pip-audit counts 99 with duplicates) in four packages production installs today: Pillow 11.3.0 (59),
   Starlette 0.41.3 (7), cryptography 46.0.7 (4) and anyio 3.7.1 (2). Every fix is outside the current ranges.
   `.github/pip-audit-known.txt` lists them by ID, each with `expires=`: 1 January 2027 (14 days) for Pillow
   and Starlette, because the app decodes uploaded images with Pillow and parses every request with
   Starlette; 17 January 2027 (30 days) for cryptography and anyio. The audit fails on any other advisory, on
   a passed date (`ADVISORY_EXPIRED`), on a missing date and on a date more than 30 days ahead. From 2 January
   2027 every branch fails until the Pillow and Starlette upgrade lands or Jonathan decides again in a pull
   request. That is the point of the date.
9. **Two secret scans.** On every push and pull request, gitleaks scans only the commits the event adds:
   it gates new mistakes without an allow-list. Every Monday, and by hand, `Secret scan (full history)` scans
   every branch and tag on GitHub against `.github/gitleaks-history-baseline.txt`, the 238 findings already
   in history, so it fails only on a new one (for example a tag pushed alone, which the per-push scan does not
   see). The baseline was made with `--redact` over a fresh clone, and only the fingerprints
   (`commit:file:rule:line`) were kept: no value, author or email. 222 of the 238 are `dispatch_token` and
   `claim_token` fields of the app's own job queue in a committed diagnostics dump; 15 are hashes,
   documentation and test fixtures; one is the Kaggle key below. gitleaks is downloaded from its release and
   checked against the SHA-256 in the workflow: no licence key, no third-party action.
10. **"The whole suite" is the one AGENTS.md defines:** `pytest tests --ignore=tests/acceptance
    --ignore=tests/live`. The first pipeline run included `tests/acceptance`; importing it installs a
    process-wide guard (`tests/acceptance/support/phase4a_guard.py`) that refuses every database connection
    except its own Docker target, and 448 Postgres tests errored for that reason alone. `tests/acceptance` is a
    set of harness scripts for dedicated Docker targets, Redis, Docling and a browser; `tests/live` needs a live
    API and worker (`D1A_LIVE=1`). Neither can run in the pipeline as written.
11. **Known failures are deselected by exact ID (changed in review).** `pytest --deselect` matches by prefix,
    so a later `test_x_v2` would have been hidden by the line for `test_x`. The pipeline now loads a small
    plugin, `tests/ci_known_failures.py`, with `-p tests.ci_known_failures`. It deselects only items whose node
    ID equals a listed ID, and stops before any test runs (exit code 4, `KNOWN_FAILURE_NOT_COLLECTED`) if a
    listed ID is not collected or the matched count differs from the list. The five parameters of
    `test_document_preview_uses_file_signature`, one prefix line before, are now five lines; the file had 152, and has 117 since the SEC-01 lines went (below).
    The plugin is a separate module, not a hook in `tests/conftest.py`, so a local run is unchanged and the
    shared conftest, which other packages edit, is not touched.
12. **Something forces people back to the deselected tests (added in review).** `Recheck known test
    failures` runs every Monday and by hand. It runs only the listed tests (same plugin, `recheck` mode) and
    fails when one now passes, naming the line to delete. A test counts as passing only if none of its reports
    failed (setup, call, teardown or a subtest). A reason that starts with `flaky:` is reported but never fails
    the job. GitHub runs schedules from `main` only, so until this reaches `main` the job runs by hand.
13. **The approver gate is a GitHub Environment, and it fails closed.** The deploy job runs in the environment
    `production`. GitHub pauses a job in an environment with required reviewers until one of them approves. A
    job that names an environment which does not exist creates it with no rules, so the job also reads the
    environment through the API before calling the deploy hook and stops with `DEPLOY_APPROVER_MISSING` if it
    has no required reviewer. That check runs only when `RENDER_DEPLOY_HOOK_URL` is set, so today's behaviour
    (no hook, a message, no deploy) is unchanged. The deploy job now also waits for the new build job. The
    concurrency group now includes the event name, and a newer run cancels an older one only for pull
    requests and for pushes to branches that never deploy, so neither a manual or scheduled run nor a later
    push cancels a `features` or `main` push run that is waiting for approval.
14. **The gate covers the pipeline only; manual Render deploys are outside it (added in review).** The
    backend is deployed by hand in the Render dashboard today, and `RENDER_DEPLOY_HOOK_URL` is not set.
    `render.yaml` now sets `autoDeployTrigger: "off"` (the current Blueprint key, which replaces `autoDeploy:
    false`; checked in Render's Blueprint specification), so a push, a merge or a Blueprint sync never deploys
    by itself. **A Manual Deploy started in the Render dashboard does not pass through the GitHub gate at all:**
    it needs neither green checks nor an approval. The gate covers deploys only once Jonathan moves to the
    deploy hook (step 5 below). If the Render service was created in the dashboard rather than from the
    Blueprint, `render.yaml` is not read, and the same setting is made by hand (step 6 below).
15. **The image and the Render script are built in the pipeline (added in review).** `Build image and Render
    script` runs `docker build` (nothing is pushed), checks in the image that `pip check` passes, `import main`
    works and pytest is absent, then runs `scripts/render_build.sh` in a clean `python:3.12-slim` container
    pinned by digest, checks the runtime lock against `requirements.txt`, and checks that the Docling path is
    refused. One real Render build is still not done: it needs Jonathan's approval.
16. **Pins.** `actions/checkout` v7.0.1 and `actions/setup-python` v7.1.0, by full commit SHA with the tag in a
    comment; Dependabot keeps both current. `postgres:16-alpine` and `python:3.12-slim` (for the Render-script
    run) by their index digests. Checkouts set `persist-credentials: false`. The `Dockerfile` base image is
    left to OPS-01 (9.8), as the review asked.

## Optional requirement files

- `requirements-rq.txt`: locked, through `requirements-dev.lock`. The Compose RQ worker installs that lock.
- `requirements-docling.txt`: out of scope. The legacy Docling reader pulls in PyTorch, whose wheels differ per
  platform and accelerator and run to several GB; it is the default on no host and cannot run in Render's
  512 MB. `scripts/render_build.sh` refuses to install it (`UNHASHED_DOCLING_REFUSED`) unless
  `ALLOW_UNHASHED_DOCLING=1` is also set, so an unchecked install needs an explicit decision.
- `requirements-langgraph.txt`: out of scope. No host installs it and the default runner does not need it.

## Steps for the repository owner

A workflow file cannot create an environment's rules, and nothing here was set by the builder. Jonathan, in
the GitHub web interface:

1. Open the repository, then **Settings**, then **Environments**, then **New environment**. Name it exactly
   `production` and click **Configure environment**.
2. Tick **Required reviewers** and add yourself (and any other person who may approve a deploy). Leave
   **Prevent self-review** off: you merge to `features` yourself, so with it on nobody could approve your own
   merges.
3. Untick **Allow administrators to bypass configured protection rules**. As the owner you are an
   administrator; with it ticked, a deploy could skip the approval.
4. Under **Deployment branches and tags**, choose **Selected branches and tags** and add the rules `features`
   and `main`. Click **Save protection rules**.
5. Optional, to bring deploys under the gate: in Render, the service's **Settings**, copy the **Deploy Hook**
   URL, and add it in GitHub as an **environment secret** of `production` named `RENDER_DEPLOY_HOOK_URL` (not
   a repository secret: an environment secret reaches the job only after approval). Add
   `RENDER_HEALTHCHECK_URL` (the Render URL ending in `/api/health`) the same way. Until then, deploys stay
   manual in the Render dashboard and outside the gate.
6. In Render, the service's **Settings**, check that **Auto-Deploy** shows **Off**. If the service is managed
   by the Blueprint, the next sync sets it from `render.yaml`; if it was created in the dashboard, set it by
   hand.
7. Optional: under **Settings**, **Code security**, turn on **Dependabot alerts** and **Dependabot security
   updates**. Version updates need no switch, but GitHub reads `.github/dependabot.yml` from the default
   branch, `main`, so they start only once this file reaches `main`; their pull requests then go to `features`.
   Security update pull requests target `main`: redo them against `features` as docs/CI_CD.md says.
8. After this pull request merges, add `Dependency audit`, `Secret scan` and `Build image and Render script`
   to the required status checks of `features` and `main` (Settings, Branches), beside `Test backend`.
9. Revoke the Kaggle key (Found while building, 1): done on 18 December 2026.

To check the gate: the next push to `features` shows the deploy job as "Waiting" with a **Review deployments**
button. Today, with no hook set, approving it only prints that nothing was deployed.

## How it was checked

### Pipeline runs on this branch

| Run | What it showed |
|---|---|
| 50194806166 | First run, `pytest tests` including `tests/acceptance`: 448 errors, all `IsolationError: Unscoped PostgreSQL connection forbidden` (decision 10). Audit and secret scan passed |
| 50195444256 | The suite as AGENTS.md defines it, nothing deselected: 174 failed (145 tests, plus 29 failed subtests inside other tests), 3170 passed, 29 skipped, in 15 min 10 s. This is the baseline of `features`: the branch changes no application or test code. Audit and secret scan passed; the lock installed with `--require-hashes` and passed the lock check |
| 50198246576 | With the 147-line known list: 151 deselected, 3163 passed, 1 failed: `test_spot_check_is_stable_per_revision_and_about_one_in_twenty`, which passed in the run before. It is flaky by design (40 random draws at 1 in 20 must hit at least once; all miss in about 13% of runs), so it joined the list |
| 50200043162, 50200110313 | Head `f2e7ab5` before the review: all jobs green, 3163 passed, 29 skipped, 152 deselected |
| 50204480641 (manual run, head `b07b8ee`) | After the review fixes. `Recheck known test failures`: "152 of 152 listed IDs matched exactly", "152 listed, 151 still fail, 0 skipped, 1 now pass", the one being the flaky test, reported as informational; job green. `Build image and Render script`: image built, `import main: ok`, `pytest: not installed`; the Render script in a clean container passed its model preflight, installed 53 packages, refused Docling with `UNHASHED_DOCLING_REFUSED`. `Secret scan (full history)` failed with 228 findings: the first baseline had been made from a local clone that lacked most branches. The baseline was remade from a fresh clone (238 fingerprints, decision 9) |
| 50206731994, 50206735007, 50206752747 (manual) | Head `7eb68d8`: all jobs green; full-history scan "no leaks found" over 414 commits; recheck 151 of 152 still fail, the flaky one passed |
| (head of the pull request) | After merging `features` with PR #113 and deleting the 35 SEC-01 lines: see the pull request |

### Known test failures (117), by cause

All are in `.github/known-test-failures.txt` with one reason each. No package in the agreed plan repairs old
tests, so for most groups the owner is Jonathan to assign and the proposed next package is a new one,
**TEST-01 · Repair the known test failures**, which works through the list and deletes lines as tests pass.
The weekly recheck shows its progress.

| Tests | Cause | Owner | Next package |
|---|---|---|---|
| 0 (was 35) | `tests/unit/security/test_signin_hardening.py`: `setUp` ran `TRUNCATE` on `audit_logs`, which AG-01's append-only trigger refuses. Fixed by PR #113 (rebuilds the test schema per test); this branch merged `features` with it and deleted the 35 lines. Locally against a throwaway PostgreSQL 18: 45 passed | SEC-01 builder | Done |
| 30 | Read `DATABASE_URL`, which the pipeline leaves empty on purpose (`test_upload_kind_auto*`, `test_exports`, `test_api_hardening`, including the five file-signature parameters, `test_bank_preview_contract`); they should use `TEST_DATABASE_URL` or a stub | Jonathan to assign | TEST-01 |
| 30 | The route answers 503 ("Account service is unavailable") under the test's fixture (`test_field_corrections`, `test_mutation_guards`, `test_accounting_contract`, `test_review_timestamp` and others) | Jonathan to assign | TEST-01, with SEC-04 consulted (it owns the fail-closed paths in `main.py`) |
| 24 | Single assertions, each with its own message in the file | Jonathan to assign | TEST-01, to triage one by one |
| 11 | Legacy SQLite fixtures: a duplicate `created_at` column (6) and colliding `pending_jobs.id` (5) | Jonathan to assign | TEST-01 |
| 5 | `test_schema_remediation` names test methods in `test_processing_attempts` that no longer exist | Jonathan to assign | TEST-01 |
| 4 | Fixture schema older than the startup check (`DATABASE_SCHEMA_INCOMPATIBLE`) | Jonathan to assign | TEST-01 |
| 4 | `'NoneType' object has no attribute 'state'` under the test's fixture | Jonathan to assign | TEST-01 |
| 3 | Patch names `main.py` no longer has | SEC-04 builder (owns `main.py` now) | SEC-04 or TEST-01 |
| 2 | Need the optional Docling reader (out of scope) | Jonathan to assign | TEST-01: skip when Docling is not installed |
| 2 | Import `manage` without `services/admin` on the path | Jonathan to assign | TEST-01 |
| 1 | Reads a file that is not in the repository | Jonathan to assign | TEST-01 |
| 1 | Flaky by design (`flaky:`): an unseeded random sample | Jonathan to assign | TEST-01: seed the sample |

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

### Local checks (after the review)

- `tests/unit/ci/test_known_failures_plugin.py`: 8 passed. They show that a `_v2` test whose name starts with
  a listed ID still runs, that a missing ID and the old prefix form both stop the run with exit code 4, that
  the recheck fails on a passing listed test but not on one whose only failure is a subtest, and that a
  `flaky:` pass is informational.
- The plugin over a local collection of the whole suite: "152 of 152 listed IDs matched exactly"; after the
  SEC-01 lines went, "117 of 117 listed IDs matched exactly", 3235 of 3352 collected.
- `tests/unit/security/test_signin_hardening.py` after merging PR #113, against a throwaway PostgreSQL 18
  cluster on 127.0.0.1 (`TEST_DATABASE_URL` set): 45 passed; without a database: 10 passed, 35 skipped.
- The lock comparison step: "Locks agree: 54 runtime packages; the dev lock adds 35"; with one hash changed in
  a copy of the dev lock, `LOCKS_DIFFER` and exit code 1. The dev lock equals the single lock it replaced.
- The expiry check, with three seeded lines: `ADVISORY_EXPIRED`, `ADVISORY_EXPIRY_TOO_FAR` and
  `ADVISORY_EXPIRY_MISSING`, then removed. `pip-audit` on `requirements.lock` with the known list: "No known
  vulnerabilities found, 99 ignored".
- gitleaks 8.30.1 over a fresh clone (34 branches, 3 tags): 238 findings without the baseline, "no leaks
  found" with it. The new files (baseline, lists, locks, plugin) scanned as a directory: no leaks.
- ruff on `tests/ci_known_failures.py` and its test; mypy on the plugin: clean.

## Found while building (not fixed here)

1. **An apparent Kaggle API key is in the public repository's history.** `kaggle.json`, added in commit
   `344e487` (21 September 2026, "Add Qwen2-VL batch extraction pipeline and JSON dataset"), holds a username
   and a key. The commit is not on `features` but is reachable from the public tags `v1.0.1`,
   `v1.0-final-demo` and `archive/sprint1-2`; the coordinator reports the same key in `GROUP_14_FYP.ipynb` on
   `archive/sprint1-2`. The value was not printed or copied. **Jonathan expired the token on Kaggle on
   18 December 2026.** History is not rewritten: the archive tag stays as it is, and the `kaggle.json` finding
   stays in the baseline as a revoked key. gitleaks 8.30.1 does not flag the notebook copies
   (`GROUP_14_FYP.ipynb` and `ai/notebooks/GROUP_14_FYP.ipynb` on `archive/sprint1-2`), so they have no
   fingerprint to baseline. That is a limit of the scan: a key written inside notebook JSON can pass both
   secret scans.
2. **The Pillow and Starlette upgrade (named follow-up).** Proposed package: move Pillow from 11.3.0 and
   FastAPI with Starlette from 0.41.3 to a line that includes Starlette 1.3.1, then delete their lines from
   `.github/pip-audit-known.txt`. Pillow 12.x is not enough: by the fixed-in versions in that file, 12.3.0
   clears 18 of the 59 Pillow advisories and the other 41 need 13.0.0. Starlette needs 1.3.1 for all seven.
   Deadline: 1 January 2027, when their lines expire and the audit fails every branch. cryptography (to 50)
   and anyio (to 4.14.2) follow by 17 January 2027.
3. **The `Dockerfile` base image is pinned by tag only.** Left to OPS-01, as the review asked.
4. **222 job-queue tokens in a committed diagnostics dump** (`.diagnostics/extraction-audit.json`, commit
   `211103d` of 6 November 2026, branch `latest_update`). Checked without printing them: all 227 non-empty
   `dispatch_token` and `claim_token` values in that file are random UUID4s, which is what
   `services/queue/attempts.py` writes (`str(uuid4())`). They are lease IDs of the extraction queue, not
   credentials: a dispatch lease lasts 300 s (`DISPATCH_SECONDS`) and a claim 1800 s (`PROCESSING_SECONDS`),
   each is only ever compared with the `pending_jobs` row of the database that issued it (a local run), and no
   HTTP route accepts either (no match in `main.py` or `services/routes/`). So they are in the baseline by
   fingerprint, not allow-listed by path: a real secret added to `.diagnostics/` later still fails the scan.
   The file is not needed in the repository; deleting it from `latest_update` is a follow-up.

## Not tested

- No install on an Arm machine; Arm coverage rests on the hashes in the locks.
- **One real Render build still needs Jonathan's approval.** The pipeline now runs the same
  `scripts/render_build.sh` in a clean `python:3.12-slim` container, but not on Render's builder or its
  Python 3.12.11.
- The deploy job's approver check has not run: it needs `RENDER_DEPLOY_HOOK_URL`, which is not set. Its API
  call reads a public endpoint of a public repository.
- Whether the Render service is managed by the Blueprint, and so whether `autoDeployTrigger` takes effect
  without step 6, is not known to the builder.
- The scheduled (Monday) trigger itself: GitHub runs it from `main` only. Both weekly jobs were run by hand on
  this branch.
- Dependabot's first run happens only after this reaches `main`.
