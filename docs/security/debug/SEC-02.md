# How to debug SEC-02 refusals (dependencies and build integrity)

SEC-02's refusals happen at build time, not in the API: a pipeline job, the Render build or a Docker build
stops. Each row says where the refusal shows, what it means and what to do. The pipeline is
`.github/workflows/ci-cd.yml`; the rules behind it are in [docs/CI_CD.md](../../CI_CD.md).

| Where it stops | What you see | What it means | What to do |
|---|---|---|---|
| Any install (pipeline, `scripts/render_build.sh`, `Dockerfile`) | `ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE` | A downloaded file differs from the hash in `requirements.lock`. Either the lock was edited by hand or the file on the index changed | Do not delete the hash. Regenerate the lock with the command in docs/CI_CD.md, "Changing a dependency", and look at what changed. A changed file for an existing version is a supply-chain warning: stop and tell the owner |
| Any install | `ERROR: In --require-hashes mode, all requirements must have their versions pinned with ==` or `Hashes are required in --require-hashes mode, but they are missing from some requirements` | A line without a pin or hash reached pip, usually a hand edit, or a dependency missing from the lock | Regenerate the lock; never hand-edit it |
| `Test backend`, step "Check the lock matches the requirement files" | `ERROR: Could not find a version that satisfies the requirement <name><range> (from versions: none)` | A range in `requirements*.txt` is not met by the locked version, for example after a Dependabot pull request | Regenerate the lock on that branch and commit it with the range |
| `Test backend`, same step | `<package> has requirement ..., but you have ...` from `pip check` | Two locked packages disagree | Regenerate the lock; if uv cannot resolve, the ranges conflict |
| `Dependency audit` | `Found N known vulnerabilities in M packages` and a table with the advisory ID, package and fixed version | A locked version has an advisory that is not in `.github/pip-audit-known.txt` | Upgrade the package (raise the range, regenerate the lock with `--upgrade-package <name>`). Do not add the ID to the known list without the owner's decision written in the pull request |
| `Secret scan` | `leaks found: N`, then for each finding the rule (`RuleID`), file, line and commit, with the value shown as `REDACTED` | A commit in this push or pull request contains something that looks like a key or token | If it is real: treat the key as exposed, rotate it at its provider first, then remove it from the branch. If it is a false positive (a hash, a test fixture): change the text so it no longer looks like a key, or add a `gitleaks:allow` comment on that line and say why in the pull request |
| `Secret scan`, install step | `sha256sum: WARNING: 1 computed checksum did NOT match` | The gitleaks download differs from the checksum in the workflow | Do not change the checksum to make it pass. Check the gitleaks release page; update version and checksum together, from the release's `checksums.txt` |
| `Test backend`, "Run the whole test suite" | `FAILED tests/...::<name>` in the short summary at the end | A test failed that is not in `.github/known-test-failures.txt` | Fix the code or the test. Add a line to the known list only for a test that also fails on `features`, with the reason |
| `Trigger Render deployment` | `DEPLOY_APPROVER_MISSING: the production environment has no required reviewers, so the deploy hook was not called.` | `RENDER_DEPLOY_HOOK_URL` is set but the `production` environment has no required reviewer | Set up the environment as in [docs/specs/SEC-02.md](../../specs/SEC-02.md), "Steps for the repository owner" |
| `Trigger Render deployment` | The job shows "Waiting" with a "Review deployments" button | Working as intended: the environment's reviewer must approve | A named reviewer approves in the Actions run |

All the checks in the pipeline run without secrets, so a run on a fork or a pull request shows the same
refusals as a run on `features`.
