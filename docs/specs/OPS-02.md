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
| What counts as idle recovery? | Memory returns to within a measured tolerance (5 MB) of a warmed app without OCR weights, with no higher combined peak. **Recommended default, for the owner to confirm** |
| Does the start-up warm-up stay? | `OCR_WARM_ON_START` stays, as a health check in a child that is then ended. It no longer makes the first upload faster. **Recommended default, for the owner to confirm** |

Found while building:

- **Windows hang.** Loading a DLL looks at standard input, and that hangs while a thread is waiting to read from it. The
  child moves its pipes off the standard handles first.
- **Freed memory was not given back.** After a scanned PDF the parent kept about 30 MB of freed heap, so it now returns
  it (`malloc_trim`, Linux only). The child returns blocks over 128 KB when they are freed, which lowered its peak on a
  three-page scan by about 24 MB. The parent also closes a page as soon as it has been sent.
- **Out of memory.** The child asks Linux to be ended first when memory runs out.

## Results

@@RESULTS@@

## Not tested

- The live service. The figures come from a container with Render's settings and limits, not from Render. In particular,
  Render may restart an instance that goes over its memory limit whichever process is the largest.
- Linux and Windows start child processes differently. The package's own tests pass on both. Memory was measured on
  Linux only; the integration and unit suites ran on Windows here, and on Linux in the pull request's CI.
- macOS, and Linux images without glibc (there the heap is not trimmed).
- Real documents. All input is synthetic.
- Several API processes on one host: the lock is per process. The live service runs one (`WEB_CONCURRENCY=1`).
- A graceful stop of the running API in the middle of a document. A killed API process was tested.

## Follow-ups (outside this package's files)

- `docs/DEVELOPER_GUIDE.md`: OCR is described as "in process", `OCR_WARM_ON_START` as loading the weights so the first
  upload is faster, and `LITE_OCR_TIMEOUT_SECONDS` is missing. `warm_ocr_on_start` in `main.py` has the same old wording.
