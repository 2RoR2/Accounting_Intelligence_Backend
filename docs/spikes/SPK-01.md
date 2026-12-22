# SPK-01 · An evidence pack for a bank reconciliation

- Plan: SPK-01 and EVD-01 in `docs/plan/agentic_ai_brainstorm.md` section 9.
- Code: [evaluation/spikes/spk01_evidence_pack/](../../evaluation/spikes/spk01_evidence_pack/README.md). Raw results:
  `results/summary.json` and `results/figure_checks.json`, with the KNT pack itself (`knt_2026-11_pack.pdf`,
  `knt_2026-11_pack.xlsx`) and pictures of both pages.
- Run: 22 December 2026, on `features` at `83958d6`. Python 3.13.7, PostgreSQL 18.0 on `127.0.0.1` (a scratch server
  on this laptop). The harness made a throwaway database, seeded the fictional KNT demo books and a synthetic
  500-line company, and dropped the database after the run. No model was called; nothing was posted or sent.

## Answer

Yes: a pack can be built from today's data, through the existing report, in well under a second.

| Measure | Result |
|---|---|
| 1. Every figure in the pack equals the report's, checked by code | **Met.** KNT 23 November 2026: 69 of 69 figures agree. 500-line company: 208 of 208. |
| 2. A teammate re-performs the reconciliation from the pack alone in 10 minutes or less and reaches the same difference | **Not done.** It needs a person. The steps are written (below and on the workbook's `Re-perform` sheet); nobody has done them yet. |
| 3. The pack is built in under 5 seconds for 500 bank lines | **Met.** Read and build together, 20 runs: median 0.60 s, slowest 1.19 s; 20 of 20 under 5 s. The build alone used a median of 0.23 s of CPU. |
| 4. A second run gives identical bytes | **Met.** For both companies the PDF and the workbook were byte for byte the same from a fresh connection and a fresh read. |

Three of the four are met; the pack is not proven usable until measure 2 is done.

The KNT page (`results/knt_2026-11_page.png`):

![The KNT evidence page for 23 November 2026](../../evaluation/spikes/spk01_evidence_pack/results/knt_2026-11_page.png)

## Method

**What the pack reads.** `report_pack.bank_reconciliation(db, tenant, as_of)`, the function behind the
reconciliation report, inside one `REPEATABLE READ, READ ONLY` transaction, plus three more reads in the same
transaction: the statement lines up to the cut-off, the links from lines to journals, and the bank-ledger entries.
The report gives totals and the two exception lists but not why each line did or did not clear, so `pack.py`
repeats the report's pairing (linked journal first, then same date and amount for lines the bank page marks
matched) and refuses to build if its exception lists differ from the report's. Every query filters by company.

**The page** (one A4 page, the application's own PDF writer, `services/routes/erp/pdf.py`), in this order:

1. company, bank account, ledger account, the as-of date and where the statement balance came from;
2. the result: the difference, "Reconciles" or not, checks passed, and the line counts;
3. **exceptions first**: statement lines not in the books, then book entries not on the statement, up to 14 rows,
   then "and N more on the workbook's Exceptions sheet";
4. the reconciliation (statement balance, adjusted; book balance, adjusted; difference) and the report's checks;
5. a boxed **"Not checked by this pack"** list;
6. **"Evidence from outside the company"**: each bank statement file, with its row count and SHA-256; everything
   else is the company's own books;
7. sign-off: prepared by (here the spike script, "no model called"), reviewed by, date;
8. footer: the SHA-256 of the input snapshot and of the workbook.

**The workbook** has seven sheets. `Summary` puts each figure as a live formula next to the report's own figure,
with an `=B=C` "Agrees" cell and the report key. The formulas work only from the other sheets: the statement
balance is the period's closing balance plus `SUMIFS` of later lines; the book balance is `SUM` of the bank-ledger
entries; each exception total is a `SUMIFS` on the "In books" or "On statement" column; the counts are `COUNT` and
`COUNTIFS`. `Statement lines` has every line with how it cleared (the journal) and its source (import, row,
statement file SHA-256). `Book entries` has every entry on the bank ledger account with why it is or is not a
reconciling item. `Exceptions`, `Checks`, `Sources` (where each figure that is not a sum of lines comes from) and
`Re-perform` (the eight steps of measure 2) complete it.

**Same input, same bytes.** The PDF writer has no timestamps or ids. openpyxl writes the save time into the zip
entries and `docProps/core.xml`, so the builder rewrites both: fixed zip times and the as-of date. The input snapshot
is hashed as sorted JSON.

**Measure 1, by code** (`verify.py`). It trusts nothing from the builder: it opens the workbook from its bytes and
works out every formula with a small evaluator (`+ - = &`, `SUM`, `SUMIFS`, `COUNT`, `COUNTIFS`, cell and whole
column ranges); it reads the page back from the PDF content stream (each text run with its position); and it
compares the summary's ten figures (formula, report column and Agrees cell), every exception's date, amount and id
on both the sheet and the page, the checks, the line counts and the two hashes with the report.

**Measure 3, at scale** (`scale_seed.py`). KNT has only 17 statement lines by 23 November, so a second, clearly
synthetic company ("Spike Scale Trading Sdn. Bhd. (synthetic)") was seeded into the same throwaway database: one
confirmed December statement of 500 lines from a seeded random generator, 470 of them matched with a journal of the
same date and amount (posted through the existing `record_journal`), 30 not in the books, 12 unpresented cheques,
and an opening journal equal to the period's opening balance. The report reconciles it to 0.00 with 42 exceptions.

**Tests** (`test_pack.py`, no database): every figure agrees on a synthetic snapshot; the same snapshot gives the
same bytes two seconds later; a figure changed in the report is caught on both the workbook and the page; 55
exceptions still fit one page and point at the workbook; the evaluator reads date and text criteria. 5 passed.
`ruff check` passes on the folder.

## Results

| | KNT, 23 November 2026 | Synthetic, 31 December 2026 |
|---|---|---|
| Statement lines up to the cut-off | 17 | 500 |
| Entries on the bank ledger account | 15 | 483 |
| Exceptions (statement only + book only) | 3 + 0 | 30 + 12 |
| Statement balance / book balance | 25,538.76 / 25,368.76 | 383,726.06 / 274,566.14 |
| Difference (report and pack) | 0.00 | 0.00 |
| Figures compared, agreeing | 69, 69 | 208, 208 |
| Read and build, median / slowest of 20 | 0.16 s / 0.60 s | 0.60 s / 1.19 s |
| Build CPU, median / slowest | 0.03 s / 0.08 s | 0.23 s / 0.59 s |
| Second run identical (PDF, workbook) | yes, yes | yes, yes |
| Pages | 1 | 1 |

The run's hashes are in `results/summary.json`. They are hashes of that run's database: a fresh seed gives new
row ids, so a new hash.

**Timing on a busy laptop.** Two earlier runs of the same code on the same laptop, while other work was running,
were slower at the tail. A 5-run set had one run at 5.56 s (5.28 s of it in the build), over the limit; a 20-run set
had a slowest run of 4.59 s and 7 runs over 1.5 s. Its median was 0.60 s, as in the recorded run. The slow runs
were split between the read and the build, which points at the machine rather than the code; the recorded run
adds the build's CPU time to show it (a median of 0.23 s). The 5-second limit holds with a wide margin on an idle
machine and only just on a loaded one.

## Limits

- **Measure 2 is not done.** Nothing here shows that a person can re-perform the reconciliation from the pack.
- **No spreadsheet program opened the workbook.** Its formulas were worked out by the spike's own evaluator, not by
  Excel or LibreOffice. openpyxl stores no cached results, so a viewer that does not recalculate (some previewers)
  shows the formula cells empty.
- **One kind of statement balance tested.** Both runs used a reconciliation period that closes on the cut-off. The
  formula for a period that ends earlier (later lines added) and for a period-opening balance is written but no
  run exercised it with lines after the period. A balance typed into the report has no formula; the pack shows the
  report's figure.
- **The trace repeats the report's logic.** If the report's pairing rules change, `_trace` can drift. It refuses to
  build when it disagrees with the report, so a drift fails loudly rather than giving a wrong pack.
- **"Source of each figure" stops at the statement file.** Each line names its import, row and file hash. EVD-01
  asks for the document, page and box behind each figure; journals' source documents are not opened here.
- **Fonts.** The page uses the built-in Helvetica (Windows-1252 characters only); a name in another script would
  print as "?".
- **Two companies, one laptop.** Timings are from Windows, Python 3.13 and a local PostgreSQL 18, not the small
  hosting profile.

## What it decides for EVD-01's template

1. **Page and workbook: keep this layout.** The page order above (result, exceptions first, reconciliation, "not
   checked", outside evidence, sign-off, hashes) fits 14 exceptions and every section on one A4 page with room left.
   The workbook's seven sheets meet EVD-01's list: summary, every line, the exceptions, the source of each figure,
   and tie-outs as live formulas beside the report's figure with an "Agrees" cell.
2. **Have the report return its trace.** EVD-01 should extend `bank_reconciliation` to return, for each statement
   line, the journal that cleared it and how, rather than copy the pairing as this spike does. That is a change to a
   production file, so it belongs to EVD-01.
3. **Fix the bytes in one place.** Normalise the workbook's zip times and document dates to the as-of date; hash a
   canonical JSON of the snapshot. Both cost nothing.
4. **Check by reading back, as a test.** `verify.py`'s approach (evaluate the workbook's formulas from its bytes and
   read the page back) can become EVD-01's measure-1 test.
5. **Name the agent and reviewer from the registry.** The spike prints "SPK-01 spike script" as preparer; EVD-01
   takes the agent's name from AG-04's registry and puts the PDF's own hash in the agent log (AG-03), since a page
   cannot print its own hash.
6. **Open the workbook in Excel or LibreOffice once** before EVD-01 is done, or write cached values, so that a
   previewer shows numbers.

## Re-perform it (measure 2): steps for a teammate

Give the teammate `knt_2026-11_pack.pdf` and `knt_2026-11_pack.xlsx` only. They time themselves from opening the
files to writing down the difference, and follow the workbook's `Re-perform` sheet:

1. On the PDF, note the difference, the two adjusted balances and the exceptions listed first.
2. `Statement lines`: filter "In books" = No and add Amount. It must equal "Add statement lines not in the books".
3. `Book entries`: add the whole Amount column. It must equal "Balance per books".
4. `Book entries`: filter "On statement" = No and add Amount. It must equal "Add book entries not on the statement".
5. `Sources`: the period closing balance plus statement lines dated after the period's end must equal "Balance per
   bank statement".
6. With a calculator, work out both adjusted balances and subtract them. The result must be the same difference.
7. Pick three lines marked "Same date and amount" and confirm the journal named has the same date and amount.
8. Write down the start and end times, the difference reached, and anything not found in the pack.

Pass: 10 minutes or less, and a difference of 0.00. Record the result here, with a role rather than a name.
