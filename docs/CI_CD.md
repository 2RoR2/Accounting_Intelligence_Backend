# CI/CD setup

The backend and frontend are separate repositories, so configure the settings below in each
repository independently. The backend pipeline is `.github/workflows/ci-cd.yml`; its supply-chain rules
come from SEC-02 ([specs/SEC-02.md](specs/SEC-02.md)).

## Jobs

| Job | Runs on | Fails when |
|---|---|---|
| `Dependency audit` | every push and pull request, and every Monday 01:17 UTC | `pip-audit` finds an advisory in `requirements.lock` or `requirements-dev.lock` that is not in `.github/pip-audit-known.txt`, or a line of that file has passed its `expires=` date (or has none, or one more than 30 days ahead) |
| `Secret scan` | every push and pull request | `gitleaks` finds a secret in the commits the event adds (values are redacted in the log) |
| `Build image and Render script` | every push and pull request | `docker build` fails, the image cannot `import main` or holds pytest, or `scripts/render_build.sh` fails in a clean `python:3.12-slim` container (pinned by digest) |
| `Lint, types and locks` | every push and pull request | the dev lock does not install with hashes, a lock does not meet a range in `requirements*.txt`, the two locks disagree on a shared package, or lint or type-check fails |
| `Test backend part` (1 to 4) | every push and pull request | any test of its part fails that is not in `.github/known-test-failures.txt`, or a listed known failure is no longer collected |
| `Test backend` | every push and pull request | a job in the two rows above did not pass (failed, cancelled or skipped), or the parts did not run every test exactly once |
| `Secret scan (full history)` | every Monday 01:17 UTC, and by hand | `gitleaks` finds a secret on any branch or tag that is not in `.github/gitleaks-history-baseline.txt` |
| `Recheck known test failures` | every Monday 01:17 UTC, and by hand | a test in `.github/known-test-failures.txt` now passes (delete its line) |
| `Trigger Render deployment` | pushes to `features` or `main`, after audit, secret scan, build and tests pass | see "Deployment" below |

GitHub runs the Monday schedule from the default branch (`main`) only, so the weekly jobs start once this
workflow reaches `main`. Until then, run them by hand: Actions, "Backend CI/CD", **Run workflow**.

The four `Test backend part` jobs run the whole suite as `AGENTS.md` defines it (`pytest tests --ignore=tests/acceptance --ignore=tests/live`) each against its own PostgreSQL service. `tests/acceptance` holds harness scripts for dedicated Docker targets, Redis, Docling and a browser (importing them installs a connection guard that breaks the other database tests), and `tests/live` holds opt-in runs against a live API; neither runs in the pipeline. Tests that
already failed on `features` when the gate was added are listed in `.github/known-test-failures.txt`, one
reason each, and deselected by exact node ID through the pipeline plugin `tests/ci_known_failures.py`
(loaded with `-p tests.ci_known_failures`; a local run does not load it). A test whose name only starts with a
listed ID still runs, and the run stops with `KNOWN_FAILURE_NOT_COLLECTED` if a listed ID is no longer
collected, so a renamed or deleted test leaves the list too. When you fix one, delete its line in the same
pull request; the weekly recheck fails until you do. Never add a line for a test your own change broke.

### Parts

Each part collects the whole suite and runs the test files that fall to it (`tests/ci_split.py`, loaded with
`-p tests.ci_split`). Files are shared out by the seconds in `tests/ci_durations.json`; a file it does not name is
weighed by its number of tests, so a new test file needs no list edited. When the parts drift apart, download the
`ci-durations` artifact of a passing run and commit it as `tests/ci_durations.json`.

## Required checks

Protect `main` and `features` with pull requests and require these status checks before merging:

- Backend repository: `Test backend`, `Dependency audit`, `Secret scan`, `Build image and Render script`
- Frontend repository: `Test frontend`

Also enable:

- at least one approving review;
- dismiss stale approvals when new commits are pushed;
- require branches to be up to date before merging;
- block force pushes and branch deletion.

The GitHub branch-protection setting must be applied in the repository settings (or through the
GitHub API); a workflow file cannot enable it by itself.

## Supply-chain rules in the workflow

- Every action is pinned to a full commit SHA, with its release tag in a comment.
- The PostgreSQL service image and the `python:3.12-slim` image of the Render-script check are pinned by
  digest. (The `Dockerfile`'s own base image is pinned by OPS-01.)
- `gitleaks` is downloaded from its GitHub release and checked against the SHA-256 in the workflow.
- Every Python package comes from `requirements.lock` or `requirements-dev.lock` with `--require-hashes`.
- Checkouts do not keep the token (`persist-credentials: false`).

## Dependencies and the lock file

| File | What it is |
|---|---|
| `requirements.txt` | Runtime version ranges. The input of the runtime lock |
| `requirements-rq.txt` | The legacy Redis/RQ queue, on top of `requirements.txt` |
| `requirements-dev.txt` | Test and pipeline tools, on top of the two above. The input of the dev lock |
| `requirements.lock` | The runtime lock: every package Render and the image install, at one exact version, with the SHA-256 of every file it publishes |
| `requirements-dev.lock` | The dev lock: the same pins and hashes as `requirements.lock`, plus RQ, the test tools and the pipeline tools |

The `.txt` files say which versions are acceptable; the locks say which version is installed. Render
(`scripts/render_build.sh`, the build command in `render.yaml`) and the `Dockerfile` run
`pip install --require-hashes -r requirements.lock`; the pipeline and the Compose RQ worker install
`requirements-dev.lock` the same way. pip then refuses any package, version or file that is not in the lock.

**Two locks, one set of versions.** pip cannot install part of a hashed lock (every line it reads must be
an exact pin with hashes), so keeping the test tools off the servers takes a second lock. The dev lock is
compiled with the runtime lock as a constraint, so every runtime package has the same version and hashes
in both, and the step "Check the locks match each other and the requirement files" fails if they ever
differ: the pipeline still tests exactly what Render runs. The 35 packages only in the dev lock (pytest,
ruff, mypy, pip-audit, rq, redis, fakeredis, pypdf and their dependencies) are never imported by the app,
so leaving them out changes nothing at run time on the 512 MB instance; it saves build time and disk.

**Platforms.** Both locks are universal: one resolution for every platform, platform-only packages carry a
marker (for example `colorama ; sys_platform == 'win32'`), and each holds the hash of every wheel each
pinned version publishes. The same files install on Linux x86_64 (Render, the pipeline, the image), Linux
Arm (the Oracle free Arm server, if team staging moves there; plan 6.1 and 13.6), and Windows or macOS
laptops. They target Python 3.12 and later.

**Changing a dependency.**

1. Change the range in `requirements.txt`, `requirements-rq.txt` or `requirements-dev.txt`.
2. Regenerate both locks with uv (free; `pip install uv` into any venv), runtime first:

   ```powershell
   uv pip compile requirements.txt --universal --python-version 3.12 --generate-hashes --exclude-newer <date 7 days ago> --output-file requirements.lock
   uv pip compile requirements-dev.txt --universal --python-version 3.12 --generate-hashes --exclude-newer <date 7 days ago> --constraint requirements.lock --output-file requirements-dev.lock
   ```

   `--exclude-newer` is the cooldown for a hand-made lock: no release newer than that date is taken. Use
   the date seven days before today (`YYYY-MM-DD`). Use a later date only to take a release that fixes a
   published advisory, and say so in the pull request. Without `--upgrade`, uv keeps every pin that still
   fits; `--upgrade-package <name>` moves one package (pass it to the first command; the second follows
   through the constraint), `--upgrade` refreshes all.
3. Commit the range and both locks together. The step "Check the locks match each other and the requirement
   files" fails if a range is not met by the locked version or if the two locks disagree.

**Updates and the cooldown.** `.github/dependabot.yml` asks Dependabot for weekly pull requests into
`features`, for the pinned actions and for the ranges in `requirements*.txt`. Each has a `cooldown` of 7
days (30 for a new major version of a Python package): a new release waits that long before Dependabot
proposes it. GitHub applies cooldown to version updates only; security updates, which fix a published
advisory, are proposed at once.

**Dependabot pull requests need the locks regenerated.** Dependabot reads only files ending in `.txt` or
`.in`, so it moves a range but never the locks, and its pull request fails the lock check. Before merging
one, version update or security update alike:

1. Check out the Dependabot branch (`gh pr checkout <number>`).
2. Run the two `uv pip compile` commands above with `--upgrade-package <the package it moved>`. For a
   security update, use today's date for `--exclude-newer` (the fix is the point; the cooldown does not
   apply) and say so in the pull request.
3. If the advisory is in `.github/pip-audit-known.txt`, delete its lines.
4. Commit both locks to the same branch and push. The pipeline then runs on the real versions.

Security update pull requests target the default branch, `main`, not `features` (`target-branch` in
`dependabot.yml` applies to version updates only). Do not merge one into `main` directly: open the same
change against `features` (cherry-pick the commits onto a branch from `features`) and close the Dependabot
pull request.

**Known advisories.** `.github/pip-audit-known.txt` lists, by ID, the advisories already present in the
versions production installed when the audit was added. Pillow, Starlette and anyio were upgraded past
theirs in DEP-01 (`docs/specs/DEP-01.md`) and cryptography past its own in `docs/specs/FIXES-17B1.md`. DEP-02 carries Pillow
13.0.0's `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`), which has no fixed release: it is in `ImageMath`,
which this code never uses (`docs/specs/DEP-02.md`). Remove that line once Pillow ships a fix and the
locks are upgraded past it. Every line has an
`expires=YYYY-MM-DD` date, 30 days at most. Once a date passes, the audit fails on every branch until the
package is upgraded or someone decides again, in a pull request, and writes a new date no more than 30 days
ahead. Do not add a line to make the audit pass.

**Optional requirement files, not locked.**

- `requirements-docling.txt`: the legacy Docling reader (`EXTRACTION_ENGINE=docling`). It pulls in
  PyTorch, whose wheels differ per platform and accelerator and run to several GB. It is the default on
  no host and cannot run in Render's 512 MB. `scripts/render_build.sh` refuses to install it
  (`UNHASHED_DOCLING_REFUSED`) unless `ALLOW_UNHASHED_DOCLING=1` is also set, because its install is not
  hash-checked.
- `requirements-langgraph.txt`: optional graph orchestration. No host installs it; the default runner
  does not need it.

If either is ever used on a server, add it to the lock input and regenerate. `requirements-rq.txt` is
locked, through the dev lock.

## Deployment

The deploy job runs only after the audit, the secret scan, the build and the tests pass on a push to
`main` or `features`. It runs in the GitHub Environment `production`. When that environment has required
reviewers, GitHub pauses the job until one of them approves it. Before calling the deploy hook, the job
reads the environment and refuses (`DEPLOY_APPROVER_MISSING`) if it has no required reviewer, so a
missing or auto-created environment cannot deploy unapproved. The steps to set up the environment are in
[specs/SEC-02.md](specs/SEC-02.md), "Steps for the repository owner".

Configure these secrets:

- Backend: `RENDER_HEALTHCHECK_URL`, set to the Render URL ending in `/api/health`.
- Frontend: `VERCEL_HEALTHCHECK_URL`, set to the public Vercel application URL.

The deploy hooks are `RENDER_DEPLOY_HOOK_URL` (backend) and `VERCEL_DEPLOY_HOOK_URL` (frontend). Set the
backend one as a secret of the `production` environment, not of the repository, so the job receives it
only after approval.

`render.yaml` sets `autoDeployTrigger: "off"` (Render's Blueprint key; it replaces `autoDeploy: false`), so
Render never deploys a push or a merge by itself, and a Blueprint sync turns auto-deploy back off if someone
switches it on in the dashboard. That holds only if the service is managed by a Blueprint. A service created
in the dashboard never reads `render.yaml`; there, the same setting is **Settings, Auto-Deploy: Off**, and
the owner checks it once (docs/specs/SEC-02.md, "Steps for the repository owner"). Render deploys are
manual today and `RENDER_DEPLOY_HOOK_URL` is not set, so the deploy job only prints that nothing was
deployed. **A deploy started by hand in the Render dashboard (Manual Deploy) does not pass through this
gate**: it needs neither green checks nor an approval in GitHub. Only the repository owner deploys, by
hand, until the hook is set.

When configured, the backend check expects `{"status":"ok"}` and the frontend check requires a
successful HTTP response. Each check polls for up to five minutes. Until the health-check secret
is configured, the deploy job emits a warning and skips verification; configure it before relying
on post-deploy health validation.
