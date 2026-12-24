# Round 17 fixes B2: backend

Items 3 to 13 of the package, one commit per item (4 and 5 share one). Dependencies are B1 (`docs/specs/FIXES-17B1.md`,
merged first); the frontend items are B3, in the frontend repository.

## Package

3. The KNT reset does not know the SEC-06 or incoming mail tables. Add them, and a test that fails for a new
   `tenant_id` table.
4. The workload report counts agents' audit rows as people's work. Count people only.
5. The workload job takes its snapshot before `share_stops`. Lock first.
6. `/api/agents/workload` reads everything on each request. Bound it without changing figures; measure.
7. The forecast uses four private helpers of the commentary. Make them public.
8. `docs/LOCALHOST.md` has the old wording for `OCR_WARM_ON_START`.
9. `ai/SHA256SUMS.json` is out of date. If something uses it, regenerate it with its own script.
10. The statement screen reads a scanned PDF twice.
11. The reader cannot confirm a supplier's name printed over two rows. Allow two neighbouring rows of one column
    only; no field may get worse.
12. While agents are on and mail intake is not set up, the schedule stores an empty job row per company per hour.
13. Debtor and creditor days divide by 12 months even when the books hold fewer.

## Decisions

3. The reset test sorts every `tenant_id` table into deleted, cascaded or kept, so a new table fails it until
   someone decides.
6. The report's figures are the same; the audit query now asks only for rows that can name an item.
7. `services/insights/inbox.py` is not touched: fixes A owns `bank_records_by_amount` there.
9. The list now covers only what the demo import reads: `demo_catalog.json`, `manifests/`, `annotations/` and
   `assets/`. `verify_bundle` compares the same set and still refuses a changed, missing or extra file inside it.
   Code under `ai/` is git's to protect. `ai/tools/refresh_checksums.py` writes the list from what git holds.
10. The text of a PDF is held in memory for ten minutes, for at most four files, keyed by its hash.
11. Two rows are joined only on one page, when the lower starts below the upper one's middle, the gap is at most
    0.8 of a row height and they overlap by half the narrower width. Used for party names only.

## Checked

Windows, Python 3.12, my own PostgreSQL 16 container.

| Item | Before | After |
|---|---|---|
| 3 | a probe listed the company tables the reset did not know | `test_knt_reset_postgres.py` passes |
| 4, 5 | both new tests failed (snapshot saved despite a stop; agents counted) | they pass |
| 6 | 200,000 unrelated audit rows: `build()` 5.00 s, peak 173.4 MB | 0.48 s, under 0.1 MB, same figures hash |
| 9 | `verify_bundle` on an LF copy: checksum mismatch | passes on git's copy (`tests/unit/test_demo_checksums.py`) |
| 10 | new test: OCR opened twice | once |
| 11 | new test: two-row name not confirmed | confirmed |
| 12, 13 | | intake, agent and assistant tests pass |

Item 7 is a rename, covered by the forecast and commentary tests.

Item 11 on the 60-document synthetic tuning set, each gold party name replayed as a model's answer: 101 of 102
confirmed before and after, and no other document's name confirmed before or after. The set prints no name over two
rows, so it shows no gain. `scripts/lite_benchmark.py --ai off` does not reach this code and was not run.

## Not tested

- The full suite (CI runs it).
- A real scanned statement in the running application (item 10 is tested at the parser).
- `python ai/tools/import_demo_dataset.py` end to end.
- Item 8 is wording only.

## Limits and follow-ups

- For UAT-02: the frontend's `layout.spec.ts` was updated (B3, item 14) but has not been run. It needs a backend and a
  document `INVOICE_100002` that no script here seeds.
- Scanned statements over about one dense page do not fit in 512 MB.
- One long scanned statement holds OCR for every company.
- A Windows checkout converts the line ends of the manifests and annotations, so `verify_bundle` run on the working
  tree there still reports a mismatch. An `eol=lf` line in `.gitattributes` would end that.
- Three tests in `ai/evaluation/test_benchmark.py` fail without `scipy` installed, on `features` too.
