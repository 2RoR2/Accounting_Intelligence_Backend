# DEP-02: carry the unfixed Pillow ImageMath advisory

## Package

- Goal: the `Dependency audit` job passes again on every backend pull request. It started failing when Pillow
  advisory `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`) was published on 22 December 2026 at 00:26 UTC.
- The advisory affects Pillow 13.0.0 and earlier, and no fixed version exists. An upgrade cannot fix it yet.
- Touches: `.github/pip-audit-known.txt`, `docs/CI_CD.md`, `docs/specs/DEP-02.md`.
- Done when:
  - pip-audit reports nothing on either lock file once this one advisory is carried;
  - the pull request records why the advisory does not apply;
  - the docs say to remove the line once Pillow ships a fix.

## The advisory

pip-audit 2.10.1 reports it on both locks as `pillow 13.0.0  CVE-2026-137940` (alias
`GHSA-rr9w-vmjp-9cg9`), with no fix version. The flaw is a crash in `PIL.ImageMath`: integer divide or modulo of
`INT32_MIN` by `-1`. The expressions evaluated by `ImageMath.lambda_eval` and `ImageMath.unsafe_eval` reach it.

## Why it does not apply

Nothing in this repository uses `ImageMath`. On this branch (from `origin/features`, `02dec9f`):

```text
$ git grep -n -E "ImageMath|lambda_eval|unsafe_eval"
(no output; exit 1)
```

That grep covers every tracked file, `scripts/`, `evaluation/`, `ai/` and `tests/` included. No installed
package other than Pillow itself references `ImageMath` either: a grep of the local virtual environment's
`site-packages`, excluding `PIL/`, found nothing.

Our Pillow imports are `Image`, `ImageOps`, `ImageSequence`, `ImageFile`, `ImageDraw`, `ImageFilter`,
`ImageChops` and `ImageFont`. None of them evaluates an `ImageMath` expression, and no uploaded document can
supply one.

## Decisions

- **The ID is the one pip-audit prints**, `CVE-2026-137940`. It does not print the GHSA alias in the `ID` column,
  and `--ignore-vuln` matches the printed ID.
- **Expiry 2027-01-17.** This is the date the four cryptography lines carry, so every carried advisory is reviewed
  on one day. It is 26 days ahead, inside the 30-day limit (2027-01-21 on 22 December).
- **When Pillow ships a fix**, upgrade the locks past it (`docs/CI_CD.md`, the Dependabot steps) and delete the line.
  Do not move the date: if Pillow has still not released a fix by 2027-01-17, decide again in a pull request.

## How it was checked

pip-audit 2.10.1, the version in `requirements-dev.lock`, was installed in a throwaway virtual environment. It
was run exactly as the CI step runs it: `--require-hashes --disable-pip --desc off`, plus one `--ignore-vuln` for
each line of the file.

Before the change, on `origin/features`, each lock file failed on this one advisory only:

```text
Found 1 known vulnerability, ignored 7 in 1 package
Name   Version ID              Fix Versions Aliases
pillow 13.0.0  CVE-2026-137940              GHSA-rr9w-vmjp-9cg9
```

After the change, the CI step's own script, run locally, passes with exit 0:

```text
Known advisories carried: 5; earliest expiry: expires=2027-01-17
Auditing requirements.lock
No known vulnerabilities found, 8 ignored
Auditing requirements-dev.lock
No known vulnerabilities found, 8 ignored
```

## Not tested

- The application: no package or code changed, so no test suite was run beyond the doc-path tests.
