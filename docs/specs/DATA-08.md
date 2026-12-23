# DATA-08 · A demo company with saved reads

**State: the commands are built and tested with a scripted stand-in for the model. The real capture has not been run,
so the committed bundle holds no captured readings.** The capture calls a hosted model and waits for Jonathan's yes.

## The package (from `docs/plan/agentic_ai_brainstorm.md`, section on DATA-08)

- Goal: a demo and a test can show a document as "fully verified", with its regions outlined on the page, and with no
  model call. Moves no tier.
- Touches: new `services/admin/demo_reads.py`; new `ai/synthetic/demo_reads/` (about twelve saved read records and
  their source files, all generated); `services/admin/manage.py` (two commands); `docs/WORLD_DATA.md`; new
  `tests/integration/test_demo_reads_postgres.py`.
- Needs: DATA-05 and AG-09.
- Done when: one command runs the real reader once on the chosen documents and saves each read record, with its page
  evidence and reader names; a person runs it once, and it is the only step that calls a model; a second command loads
  the saved records into one company of the world, marked as replay evidence, with no extraction job and no model call;
  after a reset and a load, the same documents show "fully verified" and the same regions; a database that is not on
  this machine is refused unless the two existing flags are given.
- Measure: three documents saved and loaded twice give the same result, and the load makes no model call.

Also added, outside the Touches list: this spec, `tests/unit/admin/test_demo_reads.py`, and
`tests/integration/demo_reads_script.py` (the scripted model both test files use).

## Where each condition stands

| Condition | State |
|---|---|
| A command reads each document once and saves the record, with evidence and reader names | Built. Tested with the real reader and a scripted model. **Not run with a real model** |
| A second command loads them, marked as replay, with no job and no model call | Met in tests |
| After a reset and a load: "fully verified" and the same regions | Met in tests, on eleven documents |
| A remote database needs the two existing flags | Met. It uses `world_seed.require_target` |
| About twelve saved read records in the repository | **Not met.** Twelve source documents, no readings, until the capture runs |

## Decisions

Recommended defaults, for the owner to confirm:

1. **The company and the story: `co1`, one more month.** Twelve generated documents from suppliers `co1` already pays,
   dated in its open period, July 2026. Each repeats a June document a month later, with a later number.
2. **A second load is refused.** The message gives the reset command. It does not replace or skip.

Made while building:

3. **Only documents that can pass without a person.** Two kinds are left out, and no rule was changed for them:
   - a bill that prints no tax. `TAX-STATUS` sends it to an accountant, correctly;
   - a receipt that prints the supplier's name over two rows. The reader's source check looks for the name on one row
     and does not find it, so the field stays unverified.

   This leaves one bill from each of five suppliers, and seven receipts from two stalls. `co1-sup-007` is also left
   out, because DATA-04's changed-bank-account case is about that supplier.
4. **A reading is saved only if it is right.** Every required field must be verified, with a region that lies on the
   page and a reader name, and must equal what the page prints. Otherwise nothing is saved for that document and the
   manifest says why. Nobody edits a reading into shape.
5. **A scripted reading can never pass as a real one.** Test readings are marked `scripted_test`. The load command
   refuses them, and a test checks that the committed bundle has none.
6. **The load is one transaction,** under DATA-05's company lock. It checks each document with AG-09's
   `fields_verified_result`; one failure undoes everything, stored files included.
7. **`raw_extractions.service_run_id` stays empty on a loaded reading,** because no reader ran. The capture's run id is
   in `raw_json.provenance`, and `raw_json.evidence` is `replay`, which `levels.document_is_replay` already
   recognises.
8. **The demo size only.** The uat and full sizes have other open months.

For tests that want the format: `demo_reads.read_bundle(folder)` returns the items, and `insert_read(db, owner, item,
bundle=...)` stores one inside the caller's transaction. AG-16's tests can use both once readings are captured.

## The capture, when it is approved

Twelve documents, so twelve requests, and more only on a retry. The reader sends masked text of synthetic documents,
never the picture. The person running it sets the provider and its key in their own environment, then runs
`save-demo-reads` to see the model it would use, and `save-demo-reads --apply`. The changed files are committed after
a look at `manifest.json`. Loading the result into the hosted database is a separate decision.

The model named in `render.yaml` is `openai/gpt-oss-120b` on Groq. The twelve prompts are 58,990 characters together,
measured by running the text and OCR steps locally with no model. That is roughly 15,000 to 20,000 tokens. At the
prices noted in the plan (USD 0.33 in and 0.71 out per million tokens), and with the 4,000-token answer cap used in
full every time, the run costs about USD 0.04 at most, before retries.

## Results

23 December 2026, on a Windows laptop with a private PostgreSQL 18, Python 3.13 and synthetic data.

| Check | Result |
|---|---|
| The measure: saved readings loaded twice, with a reset between | Same values, evidence boxes, facts and file hashes, on eleven documents (the plan asks for three). Zero requests during each load |
| `tests/integration/test_demo_reads_postgres.py` | 5 passed in 292 s. Loading and resetting `co1` takes nearly all of it |
| `tests/unit/admin`, the doc-path test, and the four other test files that use `manage.py` | 149 passed, 10 failed |
| The same 10, all in `tests/integration/test_schema_remediation.py`, on unchanged `origin/features` (f067946) | The same 10 fail |
| ruff on the new Python files; mypy on `demo_reads.py` | Clean. ruff's 4 findings in `manage.py` were there before |

**The full suite and the whole of `tests/integration` were not run locally,** because the laptop was short of memory. CI
runs them with PostgreSQL on the pull request.

## Not tested

- **The capture with a real model.** A model may answer differently from the script, so some of the twelve may end up
  without a reading. The manifest would say which and why.
- A load into a remote database, or with originals in object storage.
- The outlined regions on the screen. The tests compare the evidence boxes the API returns and check that each lies on
  its page. Nobody looked at them in the browser.
- The hosted environment, and memory use there. The load runs no OCR.

## Follow-ups, not in this change

- The reader cannot verify a supplier name printed over two rows (decision 3). Real receipts do this often, so
  `find_text` in `services/extraction/lite/structure.py` is worth a look.
