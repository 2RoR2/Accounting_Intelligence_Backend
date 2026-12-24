# EVD-01: evidence packs, and the bank reconciliation pack

**Status: built on `features` at c1bfeaf (AG-42, AG-26, AG-25 and AG-16 merged). The template is not approved.** A
teammate has still to redo the sample reconciliation from the SPK-01 pack by hand, in 10 minutes or less, with a
difference of 0.00 (`docs/spikes/SPK-01.md`). Until then nobody should rely on a pack as a finished working paper.

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`)

- Done when: a pack is built for a company, a period and a task from one read-only snapshot; the page lists exceptions
  first, has the "not checked" box, says which evidence came from outside the company, names the agent and the
  reviewer, and prints the hash; the workbook has a summary, every line, the exceptions, the source of each figure
  (document, page and box) and tie-out sums left as live formulas; source pages are drawn with the stored boxes; no
  model is called; the same input gives the same bytes; the two files are stored and a rebuild makes a new row, never
  an overwrite; only the company's own users can fetch a pack; the hash is in the agent log.
- Measure: SPK-01's four numbers, as tests. A changed ledger gives a different hash. Company A cannot fetch company B's
  pack.

Other templates are EVD-02.

## What a person gets

`POST /api/agents/evidence-packs` with `{"template": "bank_reconciliation", "asOf": "2026-11-30"}` builds a pack now and
answers its version, review status and three hashes. Optional: `bankAccountRef`, `accountId`, and `actionId` (the bank
or close agent's action the pack is evidence for).

| Route (GET) | Answer |
|---|---|
| `/api/agents/evidence-packs` | The company's packs, newest first |
| `/api/agents/evidence-packs/{pack_id}` | One pack's details and hashes |
| `/api/agents/evidence-packs/{pack_id}/page` | The one-page PDF |
| `/api/agents/evidence-packs/{pack_id}/workbook` | The Excel working paper, with the marked source pages |
| `/api/agents/evidence-packs/{pack_id}/figures` | Its seven figures, and the entries behind one of them (added for FE-13, below) |

There is no screen for it yet; that is frontend work.

## Decisions by the owner

| Question | Answer |
|---|---|
| Who reviews an unsigned pack? | Nobody is invented. It says "Review pending" until a person has signed off the bank period. Building again then gives a new version with the name, and the old version stays |
| Where do the marked source pages go? | As pictures in the workbook. The PDF stays one page and there are two files |
| Which hashes? | The PDF prints the hashes of the input and of the workbook. The agent log keeps those two and the PDF's own (a file cannot print its own hash) |
| Where is it stored, and what starts it? | Both files in PostgreSQL, built only when a signed-in user of the company asks. With no agent action behind it, the request gets its own log entry in that person's name |

## Design

1. **Snapshot** (`collect` in `services/evidence/templates/bank_reconciliation.py`). One `REPEATABLE READ, READ ONLY`
   transaction reads the existing bank reconciliation report and everything behind it. The figures come from
   `report_pack.bank_reconciliation`, so a pack and the report cannot differ. That function has a new optional `trace`
   argument that lists every line and entry with how it cleared. The report's own output is the same without it.
2. **Check.** Every total is added up again from the rows. If one differs from the report, no pack is made (422
   `EVIDENCE_NOT_FAITHFUL`).
3. **Draw** (`services/evidence/marks.py`). Pages holding a stored box are drawn from the original file, after its
   SHA-256 is compared with the one recorded at upload. No database connection is held meanwhile. Up to 20 pages:
   documents behind an exception first, then pages with a low score. A page that is missing, changed or over the limit
   is listed with the reason.
4. **Write** (`services/evidence/workbook.py`, `services/evidence/page.py`). Same input, same bytes: no clock time, pack
   id or version is in either file. Imported text is stored as text, so `=1+1` in a bank description stays text.
5. **Store** (`persist_pack` in `services/evidence/pack.py`). The row, the version number and the log entries are one
   transaction under the agent log's lock. The table refuses changes and removals, and checks each file against its hash.

### Choices made while building

- **Reviewed** means: the period ends on the pack's date, is completed, was signed by an accountant or local admin, and
  the books still show the balance that was signed. If the books changed afterwards, a new pack says pending. Since
  FIXES-18F1 the pack's difference must also be exactly 0.00; otherwise it says pending, with the difference.
- **An agent is named only for its own work.** The action must be the company's own, live, carried out, not undone, and
  about a line, import or period in this reconciliation.
- **Document access is kept.** An accountant's pack leaves out documents they may not open, and says so. A workbook that
  shows such documents is refused to them (403 `EVIDENCE_DOCUMENT_NOT_ALLOWED`); the page shows no document and is not.
- **A Super Admin is refused**, with or without a support session, as on the other agent routes.
- **A score under 0.80 is marked as low.** The code had no threshold to reuse, so this number is a choice, not a finding.
- **"From outside"** covers the bank's file and supplier documents. A debit note is the company's own.
- **Limits:** 20,000 lines and entries together (422 `EVIDENCE_TOO_LARGE`), and 20 MB a workbook.

## Files outside the package's "Touches"

Agreed by the coordinator: `services/routes/reporting/report_pack.py` (the trace), `services/agents/ledger.py` and the
schema line (`pack_built`), `database/schema_compatibility.py`, `services/admin/knt_reset.py`,
`security/role_matrix/agents.evidence.toml`, and the isolation and integration tests. No other file changed.

## Results

Measured on a Windows laptop with a private PostgreSQL 18, on synthetic data, on 23 December 2026.

| SPK-01's number | Result |
|---|---|
| Every figure equals the report's | Met. The builder adds each total up again and refuses to build on a difference. Desktop Excel recalculated the live formulas and all ten rows agreed |
| A person redoes it in 10 minutes or less, difference 0.00 | **Not done.** It needs a person |
| 500 bank lines in under 5 seconds | Met. 0.41 s and 0.66 s in two test runs; 0.67 to 1.0 s over ten builds while another test run was using the laptop. This sample has no source pages to draw |
| A second build gives identical bytes | Met. Ten builds gave one pair of file hashes |

| Tests | `origin/features` (c1bfeaf) | This branch |
|---|---|---|
| The package's own | none | 98 passed |
| `tests/integration` | 60 failed, 1,282 passed | 60 failed, 8 errors, 1,308 passed |
| Full suite without a database | 124 failed, 4,004 passed | 125 failed, 4,067 passed |

Company isolation and the role matrix pass. The other failing names are the same on both sides. The differences are not
from this change:

- **8 errors in `tests/integration/test_backup_restore_postgres.py`.** They come from the folder. `pytest.ini` puts
  temporary files inside the checkout, and in a checkout with a 112-character path GPG's agent does not start. This
  branch passes all 10 tests from a short path, and unchanged `origin/features` gives the same 8 errors from a path of
  112 characters.
- **`test_spot_check_is_stable_per_revision_and_about_one_in_twenty`** draws random ids and fails by chance: 37 of 300
  runs on unchanged `origin/features`.

## Before deploying

Run the migration `database/migrations/20261224_evidence_packs.sql` before the new code starts: the startup check expects
the table. It adds one table and widens one CHECK rule, which reads the existing `agent_action_events` rows once under a
short lock.

Every build stores both files for good. The sample with 500 lines and no pictures takes about 0.13 MB, and up to 20
pictures can add several MB. On the free Neon plan that adds up if people rebuild often.

## Not tested

- The 10-minute re-performance by a person (above). Nothing here replaces it.
- The hosted environment: Neon, S3 originals, and memory on the small Render plan.
- Real scans. The source pages in the tests are plain generated pictures.
- LibreOffice, Google Sheets and phone viewers. The formulas were recalculated in desktop Excel only.
- Byte equality across library versions. The laptop has Pillow 11.3.0 and the lock file says 13.0.0. The same books give
  the same bytes on one installation; an upgrade of Pillow, pypdfium2 or openpyxl can change the workbook's hash. The
  input hash does not depend on them.

## Follow-up: the figures of a stored pack (for FE-13)

`GET /api/agents/evidence-packs/{pack_id}/figures?figure=&limit=&offset=` returns the seven summary figures and, for the
figure asked for, one page of the statement lines or book entries behind it (100 by default, 500 at most). It reads the
stored workbook, never the live books, so it cannot disagree with the pack. There is no migration and no change to how a
pack is built.

- **What makes up a figure.** `amount` is `start` (the period balance, for the statement balance only) plus its entries,
  or the sum of the figures in `sumOf`. Three figures are made of other figures and have no entries of their own (422
  `EVIDENCE_FIGURE_HAS_NO_ENTRIES`). `figure=statementLines` lists every line, because no figure covers the cleared ones.
- **Checked twice.** The file's SHA-256 must be the stored one (409 `EVIDENCE_PACK_CHANGED`), and every figure is added
  up again from the rows (422 `EVIDENCE_NOT_FAITHFUL`).
- **Access** is the workbook's: another company's pack is 404, and an accountant who may not open every document in it
  gets 403 `EVIDENCE_DOCUMENT_NOT_ALLOWED`.
- **Document ids.** The workbook holds a document's code, not its id. The code is looked up only among the pack's own
  `document_ids`. Without a match the id is null and a note says why.
- **Memory.** Rows are read one at a time, only the page asked for is kept, and pictures are not opened. One workbook is
  read at a time in each server process. The file now leaves the database as binary, which also helps the workbook download.

Measured on the laptop with 20,000 rows and 20 pictures (16.5 MB, close to the 20 MB limit), in a process that starts at
68 MB:

| | Peak memory, file sent as text | Peak memory, file sent as binary |
|---|---|---|
| Figures, three requests in a row | 201 MB | 152 MB |
| Workbook download | 167 MB | 118 MB |

Each request takes about 3.5 s on that pack and 0.17 s on the 500-line sample. The workbook is read again for every page
of entries. Not tested: the memory on Render itself, and many people asking at once.
