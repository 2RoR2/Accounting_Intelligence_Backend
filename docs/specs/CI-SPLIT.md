# CI-SPLIT: the backend suite in parallel parts

## Package

Asked by the coordinator on 25 December 2026. The suite took 34 to 44 minutes and `Test backend` is stopped at 45, so
pull requests failed with no failing test. Split the job: 3 or 4 parallel jobs, each with its own PostgreSQL, 15
minutes or less each; no new package; every test exactly once, proven; the same ignores, environment and known
failures; one final job still named `Test backend`; the supply-chain rules kept; no limit raised.

## What was built

| File | What it does |
|---|---|
| `tests/ci_split.py` | Pytest plugin: each part collects the whole suite, then runs the test files that fall to it |
| `tests/ci_split_check.py` | Fails unless the parts ran every test exactly once (standard library only) |
| `tests/ci_durations.json` | Seconds per test file from a real run, to even out the parts |
| `tests/unit/ci/test_split_plugin.py` | Tests of both, and of the workflow's wiring |
| `.github/workflows/ci-cd.yml` | `Lint, types and locks` once; `Test backend part` 1 to 4; `Test backend` as the gate |
| `docs/CI_CD.md` | The job table and how to refresh the times |

## Decisions

- **Four parts.** Three would be about 13 minutes of tests each today, with little room to grow.
- **Whole files are moved, never single tests**, so a file's tests keep their order and fixtures.
- **Every part collects everything.** Imports are those of an unsplit run, and the known-failures checks
  (`KNOWN_FAILURE_NOT_COLLECTED`, the count) are still made against the whole suite.
- **The proof uses what ran**, not what was planned: each part records the tests it started, and the final job compares
  the four records.
- **`Test backend` uses `always()`**: a skipped required check counts as passed, so it must run and fail.
- **Two actions are new**, `actions/upload-artifact` and `actions/download-artifact`, pinned by SHA.
- The part jobs are stopped at 30 minutes, under the old 45.

## Times, from real runs

Same code as the last unsplit run (tree of `5eafbfc`), plus this package.

| | Before (one job) | First split run, no stored times |
|---|---|---|
| Wait for `Test backend` | 44.2 min (another run: 44.8) | 12.3 min (longest part) plus the gate, 0.1 |
| Parts | | 10.4, 10.6, 8.6, 12.3 min |
| Runner minutes for this work | 44.2 | 42.6 (four parts, lint and gate) |
| Tests | 6,216 (6,182 passed, 33 skipped, 1 xfailed) | 6,224: the same and 8 new ones |
| Subtests passed | 579 | 579 |

With the stored times the four parts are predicted at 9.4 minutes of tests each. The pull request gives the measured
times.

## How it was checked

- `pytest tests/unit/ci tests/unit/ops tests/unit/docs`: 111 passed. `ruff` and `mypy` on the new files: clean.
- The first pushed workflow was refused by GitHub (a repeated `steps` key). The workflow test now refuses one.
- No test failed in the split run, so none was found to depend on the order of files.

## Not tested

- A failing, cancelled or timed-out part on GitHub: the gate's condition is covered by the unit test only.
- "Re-run failed jobs" on a split run.
- The `Trigger Render deployment` job, which runs only on `features` and `main`.
- The full suite on a laptop; it was run only in the pipeline.

## Note

Order dependence that only appears in another grouping would show later, when the files are shared out differently.
The grouping changes only when `tests/ci_durations.json` or the set of test files changes.
