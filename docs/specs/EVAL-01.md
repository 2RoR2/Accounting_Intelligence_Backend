# EVAL-01 · The evaluation sets as a regression check

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, approved 17 December 2026)

- Goal and tier: a change that makes Ask or the reader worse is caught before it merges (13.2). Moves no
  tier.
- Touches: `.github/workflows/ci-cd.yml` (one new job; after SEC-02); new `scripts/eval_gate.py`; new
  `evaluation/baselines.json`.
- Needs: SEC-02 first on the pipeline file.
- Done when: the pipeline runs `scripts/assistant_eval.py` offline, with no model and a local Postgres in
  the job, and `scripts/lite_benchmark.py` with `--ai off`; the job fails when correct handling or field
  accuracy falls below the recorded baseline; a change to a baseline is a visible line in the pull request;
  the runs with a model stay manual and are recorded in the two existing documents, as today.
- Measure: a copy of the set with one expected answer changed fails the job.
- Limits: the builder confirms that the labelled files are in the repository. If they are not, only the Ask
  set is checked in the pipeline. If the reader's benchmark takes more than a few minutes, it runs nightly.

SEC-02 is merged (pull request #112), so the pipeline file is free for this package.

## What is built

| File | What it does |
|---|---|
| `scripts/eval_gate.py` | Runs the Ask set offline (`assistant_eval.run(live=False)`, whose stub provider fails every model call) and the reader's public set with `--ai off`, compares both with the baselines and exits 1 on a regression. `--write` records new baselines. `--self-check` proves the gate can fail: it scores a copy of each set with one expected answer changed and passes only if that copy is refused. |
| `evaluation/baselines.json` | The recorded results, one value per line, so a changed baseline is a visible line in the pull request diff. |
| `.github/workflows/ci-cd.yml` | One new job, `eval-gate`, beside `test`: the same pinned Postgres service and locked install, then the gate and its self-check. |

The labelled files are in the repository: the reader's public set is `ai/manifests/{invoices,bills,receipts}.json`
(15 invoices, 10 bills and 10 receipts, the "35 labelled documents" of 13.2), and all 35 pictures under
`ai/assets/` are tracked. The Ask set is `tests/unit/assistant/golden_questions.json`. So both sets are checked.

### Decisions

1. **What counts as worse.** For Ask: fewer questions handled correctly, or any question that the baseline
   handled correctly now handled wrongly (it is named). For the reader: fewer correct fields overall or for
   any document type. A result better than the baseline passes and says so; it does not move the baseline by
   itself: a person runs `--write`, and the new numbers show in the pull request.
2. **Counts, not rates.** The baseline stores correct counts and totals. A changed set (more questions, more
   labels) changes the total, and the gate then asks for a new baseline instead of comparing unlike numbers.
3. **No model, ever, in the gate.** `eval_gate.py` has no `--live` or `--ai text`; the runs with a model stay
   manual (`assistant_eval.py --live`, `lite_benchmark.py --ai text`) and are recorded in
   `docs/ASSISTANT_EVAL.md` and `docs/ACCURACY_LOG.md`, as today.
4. **The question file is chosen by the gate, not edited.** `assistant_eval.py` reads a fixed path; the gate
   points the module's `GOLDEN` at the file to score, so the self-check needs no change to that script.

## The baselines (18 December 2026)

| Set | Result recorded | Time on a Windows laptop |
|---|---|---|
| Ask, offline (117 questions, KNT demo books) | 117 handled correctly; 92 of 105 answerable questions answered | 92 s |
| Reader, `--ai off` (35 documents, 292 labelled fields) | 2 fields read correctly (bill 1 of 112, receipt 1 of 40, invoice 0 of 140) | 128 s |

The Ask result matches `docs/ASSISTANT_EVAL.md` (116 of 116 there; the set has since gained one question).

**The reader's half guards little today, and this needs Jonathan's decision.** With the model off, the lite
pipeline maps fields only for a one-page receipt read by OCR (its rule mapper); every invoice and bill gets
`NO_AUTOMATIC_MAPPING`. So the reader's baseline is 2 of 292, and the gate catches a change that breaks the
OCR read or the receipt rule mapper, not a change that makes the model-assisted reader worse. Two ways to
make it guard more, both outside this package:

1. Gate the share of labelled values the reader can *see* on the page (the "printed values seen" measure of
   DATA-03, `ai/synthetic/world/styles/measure.py`), which needs no model and moves with OCR quality.
2. Replay recorded model answers in the pipeline, so the mapping after the model is checked with no call.

**Time.** Both sets together take about 3.5 minutes here (the self-checks re-score, they do not re-read),
so the job runs on every push and pull request, beside `test`. If the job's reader step takes more than a
few minutes in the pipeline, move `eval-gate` to a nightly schedule (the package's limit).

**Recording a new baseline.** Run `python scripts/eval_gate.py --write` with `TEST_DATABASE_URL` set to a
loopback PostgreSQL, commit `evaluation/baselines.json` in the same pull request as the change, and say why
in the pull request. The job prints its results in the same format, so a baseline that differs on the
pipeline's machine can be copied from its log.

## Checks

Run on 18 December 2026 on a Windows laptop (Python 3.13), PostgreSQL 16 in a throwaway Docker container on
`127.0.0.1`:

| Check | Command | Result |
|---|---|---|
| Ask set, record | `eval_gate.py --only ask --write` | 117/117, 92 s |
| Ask self-check | `eval_gate.py --only ask --self-check` | the copy with G01 expecting `balance_sheet` instead of `due_soon` is refused (116/117, G01 named); exit 0 |
| Measure, Ask | `eval_gate.py --only ask --golden <copy>`, the copy's G01 expecting 14 days instead of 7 | `EVAL_GATE_FAILED`: correct handling 116/117, baseline 117; now handled wrongly: G01; exit 1 |
| Reader, record | `eval_gate.py --only reader --write` | 2/292, 128 s |
| Reader self-check | `eval_gate.py --only reader --self-check` | the copy with one bill's currency EUR changed to SGD is refused (1/292; bill 0/112); exit 0 |
| Measure, reader | `eval_gate.py --only reader --manifest <copy>`, the copy's REC00001 total 193.00 changed to 194.00 | `EVAL_GATE_FAILED`: fields read correctly 1/292, baseline 2; receipt 0/40, baseline 1; exit 1 |
| Lint and types | `ruff check scripts/eval_gate.py`; `mypy scripts/eval_gate.py --ignore-missing-imports --follow-imports=silent` | clean |
| Pipeline | the `eval-gate` job on this pull request | see the pull request's checks |

Not tested: the job's time and results on the pipeline's Linux machine until it runs on this pull request;
the runs with a model (manual, unchanged).
