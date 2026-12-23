# OPS-02: OCR in a child process

**Status: built on `features` at f067946.**

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`)

- Goal: remove the OCR memory plateau, because agent jobs share the worker. Moves no tier.
- Touches: the OCR call site under `services/extraction/` only. Needs: nothing.
- Done when: memory returns to the idle level after each document on the small profile; extraction results on the
  hold-out set are unchanged.
- Measure: plateau memory before and after.

## What changed

The OCR libraries stay in memory once used, and Python cannot unload them. The web process now never loads them.
`services/extraction/lite/ocr_worker.py` runs RapidOCR in a child process:

- **One child for a document.** It starts at the first page that needs OCR, reads the document's other pages, and is
  ended and reaped with the document. A digital PDF starts none.
- **One child at a time.** A lock is held from before a child starts until it has been reaped. A second document waits.
  Its own time limit starts only when its turn comes.
- **The child cannot stay behind.** It is killed after a page over the time limit, after an error and at the end of the
  document. If the API process dies, the child sees its input close and leaves, even in the middle of a page. On a
  normal stop a running document finishes first, as today.
- **No files.** Pixels and results go through pipes.
- **No secrets.** The child gets a fixed list of variables: thread and memory limits, locale and what Python needs to
  start. The settings and model paths are checked by the parent and sent as RapidOCR parameters.
- **Same readings.** The engine parameters and the handling of its results are the same code as before.

Two new failure codes, `OCR_CHILD_FAILED` and `OCR_TIMEOUT`, are recorded like other infrastructure failures, so the
document can be retried. The log gets the error's class name and the exit code, never the message or OCR text.

`LITE_OCR_TIMEOUT_SECONDS` (default 300, 1 to 900) is the limit for one page, child start included. It is there to end a
hang. OCR had no limit before.

## Decisions

| Question | Answer |
|---|---|
| What counts as idle recovery? | Memory returns to within a measured tolerance (20 MB) of a warmed app without OCR weights and does not grow from document to document, with no higher overall combined peak. **Recommended default, for the owner to confirm** |
| Does the start-up warm-up stay? | `OCR_WARM_ON_START` stays, as a health check in a child that is then ended. It no longer makes the first upload faster. **Recommended default, for the owner to confirm** |

Found while building:

- **Windows hang.** Loading a DLL looks at standard input, and that hangs while a thread is waiting to read from it. The
  child moves its pipes off the standard handles first.
- **Freed memory was not given back.** After a scanned PDF the parent kept about 30 MB of freed heap, so it now returns
  it (`malloc_trim`, Linux only). The child returns blocks over 4 MB when they are freed, which lowered its peak on a
  three-page scan by about 11 MB. A limit of 128 KB saved about 15 MB more but cost about 0.7 s of processor time a
  page. The parent also closes a page as soon as it has been sent.
- **Out of memory.** The child asks Linux to be ended first when memory runs out.

## Results

All on Linux: a container limited to 512 MB with Render's OCR and memory settings, Python 3.12 and the locked
dependencies. Memory is the proportional set size (PSS) of the parent and the child, sampled while each document was
read, after the app was imported and one digital PDF was read. Three rounds of four documents on each side, 2
processors. Other test runs shared the laptop, so small differences mean nothing.

| Memory, MB | `features` | This change |
|---|---|---|
| Idle, before any OCR | 106 | 107 |
| After each document | 244 to 281 | 89 to 106 |
| Highest combined peak | 378 | 328 |
| Parent alone, highest | 378 | 240 (while decoding a 4000 px photo; otherwise about 131) |
| Child alone, highest | none | 172 for one page, 229 for three |

| Combined peak by document, MB | `features` | This change |
|---|---|---|
| Image, one page | 256 as the first document, then 325 to 333 | 268 to 277 |
| Scanned PDF, one page | 319 to 333 | 264 to 268 |
| Photo, 4000 px | 378 | 306 to 316 |
| Scanned PDF, three pages | 320 to 332 | 312 to 328 |

- **At half a processor**, as on the live service (final code, two rounds a side): idle 92 to 93 MB on both sides; after
  each document 90 to 106 MB against 219 to 244 MB; highest combined peak 319 to 331 MB against 340 to 341 MB.
- **A step of about 16 MB, once.** Idle was 90 to 107 MB from run to run. In some runs memory after a document rose once
  from about 90 to 106 MB, then stayed at 106 MB for every later document (12 documents a run, three rounds, at half, one
  and two processors). The cause was not found. This is why the tolerance above is 20 MB.
- **Two cases peak higher than `features`.** The first image after a start: 268 to 277 MB against 256 MB, and 239 MB
  against 225 to 231 MB at half a processor. A three-page scan at half a processor: 319 to 331 MB against 298 to 312 MB.
  Both stay under the highest peak on `features`, which is the photo.
- **With an evidence pack (EVD-01) being built at the same time**, a stand-in that repeatedly packed 20 marked pages:
  329 MB against 346 MB. This was measured with the 128 KB limit, so allow about 15 MB more.
- **Out of memory:** with 330 MB of ballast in the container, `features` lost the whole API process. Here only the child
  was ended, the document got `OCR_CHILD_FAILED`, and the next document was read.
- **Same readings:** the 60 synthetic hold-out documents gave identical results and identical OCR rows (2,499) on both
  sides, AI off. Timings and run IDs were left out of the comparison.

**The cost is time.** The engine starts again for every document that needs OCR. Once the engine on `features` was warm,
that added about 3 to 9 seconds a document at half a processor:

| Seconds at 0.5 processor, two rounds, noisy laptop | `features` | This change |
|---|---|---|
| Image, one page (first document, both sides cold) | 10 to 13 | 11 to 14 |
| Scanned PDF, one page | 7 to 8 | 12 to 15 |
| Photo | 10 | 13 to 15 |
| Scanned PDF, three pages | 22 to 23 | 30 to 32 |

## Checks

| Suite | `features` | This change |
|---|---|---|
| `tests/integration`, private PostgreSQL 16 | 1,309 passed, 60 failed, 7 errors | the same, with the same 67 names |
| Everything else except `tests/acceptance` and `tests/live`, no database | 3,921 passed, 80 failures | 3,937 passed, the same 80 failures |

Both ran in Linux containers, split into parts by file. The 16 extra passes are this package's tests. Nine of the 67
integration names are not in `.github/known-test-failures.txt`: all are in `test_backup_restore_postgres.py`, because the
copies used here had Windows line endings in `scripts/ops/backup_db.sh`. They fail the same way on both sides.

`tests/extraction/test_ocr_child.py` and `test_pdfium_thread_safety.py`: 18 passed on Windows (Python 3.13) and 18 on
Linux (Python 3.12). `ruff` passes on the three Python files, `mypy` on `ocr_worker.py`.

## Not tested

- The live service. The figures come from a container with Render's settings and limits, not from Render. In particular,
  Render may restart an instance that goes over its memory limit whichever process is the largest.
- Linux and Windows start child processes differently. The package's own tests pass on both. Memory, the hold-out
  comparison and the two large suites were run on Linux only.
- macOS, and Linux images without glibc (there the heap is not trimmed).
- Real documents. All input is synthetic.
- Several API processes on one host: the lock is per process. The live service runs one (`WEB_CONCURRENCY=1`).
- A graceful stop of the running API in the middle of a document. A killed API process was tested.

## Follow-ups (outside this package's files)

- `docs/DEVELOPER_GUIDE.md`: OCR is described as "in process", `OCR_WARM_ON_START` as loading the weights so the first
  upload is faster, and `LITE_OCR_TIMEOUT_SECONDS` is missing. `warm_ocr_on_start` in `main.py` has the same old wording.
