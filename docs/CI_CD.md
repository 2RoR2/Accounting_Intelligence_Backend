# CI/CD setup

The backend and frontend are separate repositories, so configure the settings below in each
repository independently. The backend pipeline is `.github/workflows/ci-cd.yml`; its supply-chain rules
come from SEC-02 ([specs/SEC-02.md](specs/SEC-02.md)).

## Jobs

| Job | Runs on | Fails when |
|---|---|---|
| `Dependency audit` | every push and pull request, and every Monday 01:17 UTC | `pip-audit` finds an advisory in `requirements.lock` that is not in `.github/pip-audit-known.txt` |
| `Secret scan` | every push and pull request | `gitleaks` finds a secret in the commits the event adds (values are redacted in the log) |
| `Test backend` | every push and pull request | the lock does not install with hashes, the lock does not meet a range in `requirements*.txt`, lint or type-check fails, or any test fails that is not in `.github/known-test-failures.txt` |
| `Trigger Render deployment` | pushes to `features` or `main`, after the three jobs above pass | see "Deployment" below |

`Test backend` runs the whole suite as `AGENTS.md` defines it (`pytest tests --ignore=tests/acceptance --ignore=tests/live`) against the PostgreSQL service in the job. `tests/acceptance` holds harness scripts for dedicated Docker targets, Redis, Docling and a browser (importing them installs a connection guard that breaks the other database tests), and `tests/live` holds opt-in runs against a live API; neither runs in the pipeline. Tests that
already failed on `features` when the gate was added are deselected by ID through
`.github/known-test-failures.txt`, one reason each. When you fix one, delete its line in the same pull
request. Never add a line for a test your own change broke.

## Required checks

Protect `main` and `features` with pull requests and require these status checks before merging:

- Backend repository: `Test backend`, `Dependency audit`, `Secret scan`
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
- The PostgreSQL service image is pinned by digest.
- `gitleaks` is downloaded from its GitHub release and checked against the SHA-256 in the workflow.
- Every Python package comes from `requirements.lock` with `--require-hashes`.
- Checkouts do not keep the token (`persist-credentials: false`).

## Dependencies and the lock file

| File | What it is |
|---|---|
| `requirements.txt` | Runtime version ranges |
| `requirements-rq.txt` | The legacy Redis/RQ queue, on top of `requirements.txt` |
| `requirements-dev.txt` | Test and pipeline tools, on top of the two above. The input of the lock |
| `requirements.lock` | Every package at one exact version, with the SHA-256 of every file it publishes |

The `.txt` files say which versions are acceptable; the lock says which version is installed. The
pipeline, Render (`scripts/render_build.sh`, the build command in `render.yaml`) and the `Dockerfile` all
run `pip install --require-hashes -r requirements.lock`. pip then refuses any package, version or file
that is not in the lock.

**One lock, so the runtime also gets the test tools.** pip cannot install part of a hashed lock: every
line it reads must be an exact pin with hashes. Avoiding the tools on servers would take a second lock.
One lock was chosen so that the pipeline tests exactly the versions Render runs. The tools (pytest, ruff,
mypy, pip-audit and their dependencies) are never imported by the app, so memory at run time does not
change; the cost is build time and disk.

**Platforms.** The lock is universal: one resolution for every platform, platform-only packages carry a
marker (for example `colorama ; sys_platform == 'win32'`), and it holds the hash of every wheel each
pinned version publishes. The same file installs on Linux x86_64 (Render, the pipeline, the image),
Linux Arm (the Oracle free Arm server, if team staging moves there; plan 6.1 and 13.6), and Windows or
macOS laptops. It targets Python 3.12 and later.

**Changing a dependency.**

1. Change the range in `requirements.txt`, `requirements-rq.txt` or `requirements-dev.txt`.
2. Regenerate the lock with uv (free; `pip install uv` into any venv):

   ```powershell
   uv pip compile requirements-dev.txt --universal --python-version 3.12 --generate-hashes --exclude-newer <date 7 days ago> --output-file requirements.lock
   ```

   `--exclude-newer` is the cooldown for a hand-made lock: no release newer than that date is taken. Use
   the date seven days before today (`YYYY-MM-DD`). Use a later date only to take a release that fixes a
   published advisory, and say so in the pull request. Without `--upgrade`, uv keeps every pin that still
   fits; `--upgrade-package <name>` moves one package, `--upgrade` refreshes all.
3. Commit the range and the lock together. The step "Check the lock matches the requirement files" fails
   if a range is not met by the locked version.

**Updates and the cooldown.** `.github/dependabot.yml` asks Dependabot for weekly pull requests into
`features`, for the pinned actions and for the ranges in `requirements*.txt`. Each has a `cooldown` of 7
days (30 for a new major version of a Python package): a new release waits that long before Dependabot
proposes it. GitHub applies cooldown to version updates only; security updates, which fix a published
advisory, are proposed at once. Dependabot does not read `requirements.lock` (its name does not end in
`.txt`), so a Dependabot pull request that moves a range fails the lock check until someone regenerates
the lock on that branch.

**Known advisories.** `.github/pip-audit-known.txt` lists, by ID, the advisories already present in the
versions production installed when the audit was added (Pillow, Starlette, cryptography, anyio). The fix is
an upgrade, which is a follow-up package. Do not add a line to make the audit pass.

**Optional requirement files, not locked.**

- `requirements-docling.txt`: the legacy Docling reader (`EXTRACTION_ENGINE=docling`). It pulls in
  PyTorch, whose wheels differ per platform and accelerator and run to several GB. It is the default on
  no host and cannot run in Render's 512 MB. `scripts/render_build.sh` still installs it, unhashed, only
  when `EXTRACTION_ENGINE=docling`.
- `requirements-langgraph.txt`: optional graph orchestration. No host installs it; the default runner
  does not need it.

If either is ever used on a server, add it to the lock input and regenerate. `requirements-rq.txt` is
locked, through the dev file.

## Deployment

The deploy job runs only after the audit, the secret scan and the tests pass on a push to `main` or
`features`. It runs in the GitHub Environment `production`. When that environment has required
reviewers, GitHub pauses the job until one of them approves it. Before calling the deploy hook, the job
reads the environment and refuses (`DEPLOY_APPROVER_MISSING`) if it has no required reviewer, so a
missing or auto-created environment cannot deploy unapproved. The steps to set up the environment are in
[specs/SEC-02.md](specs/SEC-02.md), "Steps for the repository owner".

Configure these secrets:

- Backend: `RENDER_HEALTHCHECK_URL`, set to the Render URL ending in `/api/health`.
- Frontend: `VERCEL_HEALTHCHECK_URL`, set to the public Vercel application URL.

The deploy-hook secrets are optional when Render or Vercel Git integration is enabled:

- `RENDER_DEPLOY_HOOK_URL`
- `VERCEL_DEPLOY_HOOK_URL`

Render deploys are manual today and `RENDER_DEPLOY_HOOK_URL` is not set, so the deploy job only prints
that the hook is not configured.

When configured, the backend check expects `{"status":"ok"}` and the frontend check requires a
successful HTTP response. Each check polls for up to five minutes. Until the health-check secret
is configured, the deploy job emits a warning and skips verification; configure it before relying
on post-deploy health validation.
