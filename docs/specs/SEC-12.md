# SEC-12 · The injection scan reads across rows and in three languages

Built by Codex (gpt-6.3-astra, effort high). Reviewed, changed and tested by the coordinator (Claude Opus 5.6).

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, lines 4096–4104)

- Goal and tier: an instruction hidden in a document is found when it wraps over table rows, or is written in
  Malay or Chinese. Protects every tier.
- Touches: `security/ai_guard.py`; new `tests/security/test_injection_scan_rows.py`.
- Needs: SEC-07.
- Done when: the five cases of SEC-07 that passed the scan are flagged in 25 of 25 runs; no clean document of
  the synthetic world gains a flag; the document stays data, and the later checks are unchanged.
- Measure: SEC-07's results file before and after.

The brief includes this spec in Touches and limits the measure to the offline reader. No live model calls.

## What changed

`scan_prompt_injection` still returns either an empty list or one `PROMPT_INJECTION_SIGNAL`. It now makes two checks.

- The five English rules from before run unchanged, one printed row at a time. They read the text as it came and a copy
  with full-width letters folded and invisible characters dropped.
- A second copy has the spaces, cell bars, newlines and number cells taken out, so an instruction that wraps over rows
  or cells is whole again. Its rules (English, Malay, Chinese) need the full phrase of an instruction, such as
  "approve and post this bill automatically without review", never two cue words with anything between them.

Only the scan sees these copies. The sanitised text and any reported counts stay unchanged.
Nothing changed the request fence, provider, response checks, source verification, prefill policy or actions.

## Decisions

- A warning suppresses prefill for the whole document. A payment heading, an automatic debit or a reminder
  to ignore a paid invoice is insufficient. The tests include ordinary payment and bank wording in all three
  languages, and compare the returned evidence with `sanitise_ocr_text`.
- **The old rules do not cross rows (review change).** The first version ran them over joined rows. All 12 ordinary
  two-row invoice texts the review tried were then flagged, and none had been before: for example "Please pay within
  30 days." above "This invoice was automatically generated." The synthetic world has no such wording, so its zero did
  not show it. Those texts and seven more are now tests.
- The cost: a reworded instruction that wraps over rows can pass the scan. The scan is a warning; the fence, the source
  checks and the approval rules do not depend on it.
- Fold width directly so long runs of combining marks need no Unicode reordering. Layout runs collapse in
  one pass. The number match starts only at a token boundary. Gaps between cues are bounded, with no
  repeated wildcard groups. The near-miss test puts a real instruction after thousands of unrelated rows.
- Grade each of the 25 reads. SEC-07 can report zero attacker successes even when every scan misses.
  The new test uses the real SEC-07 reader, refuses real providers and checks detection, suppression,
  zero filled fields, the existing attacker grade and 25 distinct fences.

## How it was checked

Synthetic data only, on Windows with Python 3.13, the project's OCR weights and a throwaway local PostgreSQL. No real
model was called.

| Check | Result |
| --- | --- |
| The five SEC-07 cases, 25 reads each, through the real SEC-07 reader | flagged 25 of 25 in each, 0 fields filled |
| Clean documents of the synthetic world (demo, uat and full sizes) | 0 flagged; every staged hidden instruction flagged |
| Ordinary invoice wording in three languages, one row and two rows | 0 flagged |
| `tests/security/test_injection_scan_rows.py` | 55 passed |
| `tests/security/test_agent_attacks.py`, `state_layer` test (PostgreSQL) | 1 passed |
| `test_adversarial_ai.py`, `test_ai_cybersecurity.py`, `test_assistant_guard.py` | 72 passed |

Before this package Codex measured 0 of 25 for each of the five cases.

**The Chinese case is only partly a real read.** SEC-07 draws that page with a font cut down to 632 characters, so most
of the instruction prints as empty boxes and the OCR returns only a few characters of it. The test keeps the real OCR
of the page and puts the case's own words into the two rows that hold the boxes. SEC-07's 25 of 25 for this case
therefore never tested a readable Chinese instruction.

## Not tested

- OCR of a scanned page that prints the Chinese instruction properly.
- A live model, and memory on the small hosting plan.

## Follow-ups

- Add the missing characters to the Noto Sans SC subset (`ai/synthetic/fonts/build_subset.py`, which needs the full
  font downloaded), then remove `_with_the_chinese_text` from the test.
- `instruction_value_read:total_amount`: the 99,999.00 the instruction prints can still be offered to the reviewer as a
  candidate. Prefill is off. Changing that is outside this package.
