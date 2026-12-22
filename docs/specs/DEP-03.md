# DEP-03: upgrade pypdf past CVE-2026-150312

## Package

- Goal: the `Dependency audit` job passes again on every backend pull request. It fails on `CVE-2026-150312`: pypdf
  before 7.2.0 can use too much memory on a PDF with crafted CMap entries.
- Only `requirements-dev.lock` holds pypdf (6.21.4). `requirements.lock`, which Render and the image install, does not,
  so nothing that runs in production changes.
- Touches: `requirements-dev.txt`, `ai/requirements.txt`, `requirements-dev.lock`, `docs/specs/DEP-03.md`.
- Done when:
  - pip-audit reports nothing new on either lock file, with no line added to `.github/pip-audit-known.txt`;
  - pypdf is the only package that moves in the lock;
  - every test file that uses pypdf gives the same results on the old and the new version.

## Decisions

- **The range is `pypdf>=7.2.0,<8`** in both requirement files. 7.2.0 is the first fixed release.
- **The lock takes 7.4.0**, published on 14 December 2026. The lock was rebuilt on 23 December with the command in its
  header and `--exclude-newer 2026-12-16`, seven days before, as `docs/CI_CD.md` says. 7.4.1 and 7.4.2 (17 and 19
  December) are younger than that. They limit memory in the ASCII85 filter; no advisory names that yet.
- **Dependabot's 30 days for a new major version were not waited for.** That rule is for its version updates. This
  is a security fix, and 7.0.0 is 47 days old.
- **The runtime lock was not rebuilt**, because nothing in `requirements.txt` changed.

The lock's diff is pypdf's version, its two hashes and the date in the header.

## Breaking changes from 6.21.4 to 7.4.0

From pypdf's changelog, against each use in this repository:

| Change | Effect here |
|---|---|
| Python 3.9 dropped (7.0.0) | None: the pipeline uses 3.12 |
| `cryptography` below 43 not supported (7.0.0) | None: 46.0.7 is locked |
| Old deprecated names removed (7.0.0) | None is used |
| Stricter limits on image sizes, object streams, CMaps and outlines (7.0.0 to 7.4.0) | Every PDF in the repository still opens |
| `extract_text` puts text of one line together with a space where 6.21.4 broke the line | Seen on 5 of 18 PDFs, whitespace only. Only tests call `extract_text`, and they pass |
| Deprecated: `remove_images` with a boolean, positional `add_outline_item`, `parse_filename_page_ranges`, `encryption_key` of `write_to_stream`, `PRINT_SCALING` | None is used |

The code uses `PdfReader` (`strict`, `is_encrypted`, `pages`, `mediabox`, `extract_text`, `get_contents`, `metadata`),
`PdfWriter` (`add_blank_page`, `add_metadata`, `write`) and three classes of `pypdf.generic`. No code had to change.

## How it was checked

The audit step's own script, taken from `.github/workflows/ci-cd.yml` and run with pip-audit 2.10.1. Before, on the dev
lock of `origin/features` (`8feb9b2`):

```text
Found 1 known vulnerability, ignored 8 in 1 package
pypdf 6.21.4  CVE-2026-150312 7.2.0
```

After:

```text
Known advisories carried: 5; earliest expiry: expires=2027-01-17
Auditing requirements.lock
No known vulnerabilities found, 8 ignored
Auditing requirements-dev.lock
No known vulnerabilities found, 8 ignored
```

- **Lock check:** the pipeline's comparison says `Locks agree: 54 runtime packages; the dev lock adds 35.`
- **Tests:** the 25 test files that use pypdf, directly or through `ai/evaluation` and the evidence pack spike, on both
  versions with a local PostgreSQL. Each run: 604 pass, 8 fail, 3 skipped, with the same 8 names. None of the 8 is about pypdf.
  Five are in `.github/known-test-failures.txt`. Three are in `ai/evaluation/test_benchmark.py`, which the pipeline does
  not run, and need `scipy`, which is not installed.
- **Every PDF in the repository** (18, as committed), read in strict mode by both versions: all open, with the same page
  counts and sizes. The text is the same in 13. In the five `ai/assets/invoice` files it differs in whitespace only.

## Not tested

- The full suite, and an install of the whole new lock: the pipeline does both.
- A crafted PDF that triggers the advisory.

## Found on the way

`ai/SHA256SUMS.json` lists a hash for `ai/requirements.txt`, which this change makes out of date. The check that reads the
list (`ai/evaluation/demo_catalog.py`) already failed on `features`: three other entries are out of date and nine listed
files are not in the repository. The list was left as it is.
