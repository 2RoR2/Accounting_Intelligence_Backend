# DEP-01 · Upgrade Pillow and Starlette before the audit exceptions expire

The package ID is provisional: the plan has no package for this. It is follow-up 2 of
[SEC-02](SEC-02.md) ("The Pillow and Starlette upgrade"). The coordinator or Jonathan may rename it.

## Package text (brief from the coordinator, 18 December 2026)

- Goal: `.github/pip-audit-known.txt` carries Pillow and Starlette advisories that expire on 2027-01-01.
  After that date the dependency audit fails and blocks every branch and deploy. Upgrade Pillow (and
  Starlette/FastAPI) to fixed versions, regenerate the hashed lock files as `docs/CI_CD.md` documents, and
  remove the exceptions that no longer apply. Also check the file for any other exception that expires on
  2027-01-01.
- Touches: `requirements.txt`, `requirements.lock`, `requirements-dev.lock`, `.github/pip-audit-known.txt`,
  the docs that describe those exceptions (`docs/CI_CD.md`, `docs/security/debug/SEC-02.md`), and this spec.
  `main.py` was added while building: the upgrade broke one security refusal there (decision 6).
- Done when: the audit passes with no Pillow, Starlette or anyio line; the full suite on a local Postgres
  shows no new failing test name compared with `origin/features`; the image, PDF and OCR paths that use
  Pillow still pass; a `scripts/render_build.sh`-style install from the runtime lock works.
- Measure: the commands and outputs below, plus any memory change measured for the 512 MB Render instance.

## What changed

| Package | Before | After | Why |
|---|---|---|---|
| Pillow | 11.3.0 (`>=10,<12`) | 13.0.0 (`>=13,<14`) | 59 advisories; 12.3.0 clears only 18, 13.0.0 clears all |
| Starlette | 0.41.3 (`>=0.40,<0.42`) | 1.10.0 (`>=1.3.1,<2`) | 7 advisories, all fixed in 1.3.1 |
| FastAPI | 0.115.14 (`>=0.115,<0.116`) | 0.136.3 (`>=0.136.1,<0.137`) | 0.115 caps Starlette below 0.47 |
| anyio | 3.7.1 (`>=3.7,<4`) | 4.16.0 (`>=4.14.2,<5`) | 2 advisories; Starlette 1.x needs anyio 4 |
| annotated-doc | none | 0.0.7 | new dependency of FastAPI |
| sniffio | 1.3.1 | removed | anyio 4 no longer needs it |

No other package moved: both locks were regenerated with `--upgrade-package` for these four only. Every
Pillow, Starlette and anyio line is gone from `.github/pip-audit-known.txt`. The 4 cryptography lines
(expiring 2027-01-17) stay; that upgrade is a separate follow-up.

## Decisions made while building

1. **FastAPI 0.136.x, not the newest (0.167).** Any FastAPI from 0.133 accepts Starlette 1.x. From 0.137.0
   (14 June 2026), `app.include_router()` adds one `_IncludedRouter` object to `app.routes` instead of
   copying the routes there. With 0.167, `main.app.routes` held 1 entry instead of 321. The loop in `main.py`
   that gives every `/api/` route an OpenAPI tag would then see no routes, without any error, and so would
   any later code or test that walks `app.routes` (the SPK-05 audit scripts already do). 0.136.3 keeps
   today's behaviour: 321 routes, 321 `APIRoute`s, none untagged, and 270 OpenAPI paths, as on `features`.
   It also avoids the `opentelemetry-api` dependency that FastAPI 0.150+ adds. Moving to 0.137+ is a
   separate change that has to adapt that loop.
2. **The newest Starlette 1.x (1.10.0), not the oldest fixed one (1.3.1).** The range is `>=1.3.1,<2` and
   uv chose the newest release under the seven-day cooldown. The suite below ran on 1.10.0.
3. **anyio moved too.** Starlette 1.x needs anyio 4, which also clears the two anyio advisories that
   SEC-02 had set to expire on 17 January 2027.
4. **Cooldown date `--exclude-newer 2026-12-11`** (seven days before the work), as `docs/CI_CD.md` says.
   No fix needed a newer release.
5. **The SEC-02 spec is left as written.** It records the state when SEC-02 merged. `docs/CI_CD.md`, the
   header of `.github/pip-audit-known.txt` and the SEC-02 debugging note now describe the state after this
   upgrade.
6. **`main.py` changed so an oversized streamed body still gets its 413.** The full suite found one new
   failure: `tests/unit/security/test_fail_closed.py::test_a_streamed_body_over_the_cap_is_refused` answered
   `400 There was an error parsing the body` instead of `413 REQUEST_TOO_LARGE`. Starlette 1.x reads the
   body for a `BaseHTTPMiddleware` inside an anyio task group, so the 413 that `RequestGuard` raises from
   `receive()` arrives at FastAPI wrapped in an `ExceptionGroup`, which FastAPI turns into a plain 400. The
   request was still refused, but without its reason code, which breaks the rule that every refusal carries
   one. `RequestGuard` now remembers the 413 it raised and, if the app's answer has not started, sends that
   refusal in place of whatever the app answers. It works the same on the old versions, where the 413
   reached FastAPI unwrapped. A body with a `Content-Length` over the cap was never affected (it is refused
   before the app runs).

## Behaviour changes to know

- **A JSON body sent with no `Content-Type` header is no longer read as JSON** (FastAPI's
  `strict_content_type`, on by default since 0.133). The request then fails validation (422). A browser
  `fetch` with a string or form body always sends a `Content-Type` (`text/plain` for a bare string, which
  failed before too), and the test client sends `application/json`. A client that omits the header, such
  as `curl -d` without `-H` or a `fetch` of an untyped `Blob`, is affected. The frontend was not checked.
- **Pillow 13** removed long-deprecated APIs. The code that uses Pillow (`services/extraction/lite/pages.py`,
  `services/extraction/ocr/rapidocr_runner.py`, `services/extraction/parsing/baseline_parser.py`,
  `services/extraction/workflow/execution.py`, `services/routes/erp/attachments.py`,
  `security/upload_guard.py`) is covered by the tests listed below, and they pass.
- **Oversized streamed bodies**: fixed in this change (decision 6); without the fix they would answer 400.
- The app already uses `lifespan` rather than `on_event`, which Starlette 1.0 removed.

## How it was checked

Python 3.13 on Windows, from the repository root, in a venv installed from the new dev lock. Throwaway
PostgreSQL 18 clusters on 127.0.0.1 (one per side, created for this run and deleted after); never Neon.

**Dependency audit** (the CI step from `.github/workflows/ci-cd.yml`, run locally):

```
Known advisories carried: 4; earliest expiry: expires=2027-01-17
requirements.lock:     No known vulnerabilities found, 7 ignored
requirements-dev.lock: No known vulnerabilities found, 7 ignored
```

The 4 carried lines are the cryptography ones.

**Locks agree** (the CI lock-consistency step): `Locks agree: 54 runtime packages; the dev lock adds 35.`

**Full suite**, same command and environment on both sides (the CI variables: `AUTH_SECRET` a dummy value,
`DATABASE_URL` empty, `APP_ENV=test`, `AI_EXTRACTION=off`, `TEST_DATABASE_URL` the local cluster):

```
.venv\Scripts\python -m pytest tests -q -p no:cacheprovider --ignore=tests/acceptance --ignore=tests/live --junitxml=...
origin/features + GOV-01 docs (baseline): 138 failed, 3352 passed, 31 skipped   (115 failing test IDs)
this branch, before the main.py fix:      139 failed, 3351 passed, 31 skipped   (116 failing test IDs)
```

Comparing the failing test IDs from the two JUnit reports: one new failure
(`test_fail_closed.py::test_a_streamed_body_over_the_cap_is_refused`, decision 6), none fixed. Every other
failure is the same on both sides. (More fail locally than on the Linux CI runner, whose list in
`.github/known-test-failures.txt` has 134 lines; the comparison is what counts.)

**After the fix**, the image, PDF, OCR and security tests (every test file that uses Pillow, pypdfium2 or
OCR, and all of `tests/unit/security/`; 36 files):

```
12 failed, 1044 passed, 11 skipped, 455 subtests passed
```

All 12 failures failed in the baseline too; no test that passed in the baseline fails, and
`test_a_streamed_body_over_the_cap_is_refused` passes again. The full suite was not rerun after the fix
(it takes 93 minutes here); the change is confined to `RequestGuard` in `main.py`, which every route test
in this subset goes through.

**Install from the runtime lock** as Render does: a fresh venv, then `bash scripts/render_build.sh`
(`pip install --require-hashes -r requirements.lock`): exit 0, 54 packages, `Extraction model preflight
passed`; installed fastapi 0.136.3, starlette 1.10.0, pillow 13.0.0, anyio 4.16.0.

**Lint and type-check**: `ruff check services/extraction/ai/text_llm.py tests/extraction/test_text_llm.py`:
All checks passed. `mypy services/extraction/ai/text_llm.py --ignore-missing-imports`: no issues. `ruff check
main.py` gives the same 37 findings as on `features` (none new).

**OpenAPI and routes**: 321 routes in `main.app.routes`, none without a tag; 270 OpenAPI paths, as on `features`.

**Memory** (Windows, not Render; peak working set; `import main` over repeated runs):

| | old locks | new locks |
|---|---|---|
| `import main` | 123.2–123.4 MB | 123.2–123.7 MB |
| `scripts/lite_benchmark.py --ai off` (35 public documents, lite reader and OCR) | 299.8 MB | 298.0 MB |

No meaningful change. The benchmark's per-field results were identical on both sides (only the timestamps
differ). Its accuracy on that set is near zero on both sides; that is a property of the set, not of this
change, and the tuning set (`ai/synthetic/output`) was not available locally.

## Not done here

- cryptography 46.0.7: four advisories carried until 2027-01-17; the fix needs 50.0.0, a major version.
- FastAPI 0.137 or later: needs the `app.routes` loop in `main.py` changed first (decision 1).
- Not tested: Python 3.12 on Linux (CI and Render use it; this was run on Windows with 3.13), the real
  frontend against the new FastAPI, and memory on Render itself.
