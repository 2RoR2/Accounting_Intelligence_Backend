# Round 17 fixes B: smaller fixes and upkeep (backend: B1 and B2)

Branch from `features` 19d27a8. The brief asks for three pull requests (B1, B2, B3). The coordinator's GO asked for
one, so B1 and B2 are in this one, split by commit. B3 is frontend tests and CSS, in a pull request of the frontend
repository with its own spec.

## Package

B1, dependencies, before 17 January 2027:

1. `.github/pip-audit-known.txt` carries four cryptography advisories and one Pillow advisory that expire on
   2027-01-17. cryptography 46.0.7 needs 50.0.0: read the change notes, test every use, upgrade the pins and hash
   locks, remove the four lines.
2. Pillow had no fix. Look again; if there is still none, leave the line and date and say so.

B2, backend:

3. The KNT reset does not know the SEC-06 or incoming mail tables. Add them, and a test that fails for a new
   `tenant_id` table.
4. The workload report counts agents' audit rows as people's work. Count people only.
5. The workload job takes its snapshot before `share_stops`. Lock first.
6. `/api/agents/workload` reads everything on each request. Bound it without changing figures; measure.
7. The forecast uses four private helpers of the commentary. Make them public.
8. `docs/LOCALHOST.md` has the old wording for `OCR_WARM_ON_START`.
9. `ai/SHA256SUMS.json` is out of date. If something uses it, regenerate it with its own script; if nothing does,
   propose removal.
10. The statement screen reads a scanned PDF twice.
11. The reader cannot confirm a supplier's name printed over two rows. Allow two neighbouring rows of one column
    only; no field may get worse.
12. While agents are on and mail intake is not set up, the schedule stores an empty job row per company per hour.
13. Debtor and creditor days divide by 12 months even when the books hold fewer.

## Decisions

1. cryptography is pinned `>=50,<51` and locked at 50.0.2. 51.0.1 is newer, but 51.0.0 had Fernet regressions and
   no advisory asks for it. Only cryptography moved in both lock files. The application uses `Fernet` and
   `MultiFernet` (`security/authentication.py`); MyInvois and mail do not import cryptography.
   `scripts/load_test.py` uses `x509` and `ec`.
2. Pillow: 13.0.0 is still the newest release and CVE-2026-137940 has no fix. The line and its date are unchanged.
   **On 17 January 2027 the audit fails again unless someone renews the line or a fix is out.**
3. The reset test sorts every `tenant_id` table into deleted, cascaded or kept, so a new table fails it until
   someone decides.
6. The report's figures are the same; the audit query now asks only for rows that can name an item.
9. `verify_bundle` (the demo import) reads the list, and no script made it. `ai/tools/refresh_checksums.py` is new.
   It hashes what git holds, so the list matches an LF checkout. A Windows checkout with CRLF line ends still fails
   the check, as before. Any later change under `ai/` makes the list stale until the script is run again; no test
   enforces that.
10. The text of a PDF is held in memory for ten minutes, for at most four files, keyed by its hash.
11. Two rows are joined only on one page, when the lower starts below the upper one's middle, the gap is at most
    0.8 of a row height and they overlap by half the narrower width. Used for party names only.

## Checked

Windows, Python 3.12 venv from the new `requirements-dev.lock`, my own PostgreSQL 16 container.

| Item | Before | After |
|---|---|---|
| 1 | pip-audit on the old lock: four cryptography advisories and Pillow | Pillow only; a token written by 46.0.7 decrypts (`tests/unit/security/test_fernet_compatibility.py`) |
| 3 | a probe listed the company tables the reset did not know | `test_knt_reset_postgres.py` 2 passed; KNT books and agent schema tests 34 passed |
| 4, 5 | both new tests failed (snapshot saved despite a stop; agents counted) | agent workload tests 22 passed |
| 6 | 200,000 unrelated audit rows: `build()` 5.00 s, peak 173.4 MB | 0.48 s, under 0.1 MB, same figures hash |
| 9 | `verify_bundle` on an LF copy: checksum mismatch | passes, 35 samples |
| 10 | new test: OCR opened twice | once |
| 11 | new test: two-row name not confirmed | confirmed; 37 extraction tests passed |
| 12 | | intake, mailbox and agent tests 613 passed |
| 13 | | assistant tests 696 passed |

Item 7 is a rename, covered by the forecast and commentary tests.

Item 11 on the 60-document synthetic tuning set, each gold party name replayed as a model's answer: 101 of 102
confirmed before and after, and no other document's name confirmed before or after. The set prints no name over two
rows, so it shows no gain. `scripts/lite_benchmark.py --ai off` does not reach this code and was not run.

## Not tested

- The full suite (CI runs it).
- Installing the new lock files on Linux.
- A real scanned statement in the running application (item 10 is tested at the parser).
- Item 8 is wording only.

## Limits recorded, not built

- Scanned statements over about one dense page do not fit in 512 MB.
- One long scanned statement holds OCR for every company.
