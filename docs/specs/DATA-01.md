# DATA-01 · World truth format and scorer

Package text from the agreed plan (section 9), then the decisions made while building it and how it was
checked.

## Package

**DATA-01 · World truth format and scorer** (S, risk: low; new in revision 3)

- Goal and tier: one label format for every generated document and bank line, and a script that scores agent
  proposals against it. Moves no tier. Replay evidence is computed from it (5.14).
- Touches: new `ai/schemas/world_truth.schema.json`, new `ai/evaluation/world_truth.py` (loader and
  validator), new `ai/evaluation/world_score.py`, new `tests/unit/ai/test_world_truth.py`.
- Needs: nothing. Parallel with everything.
- Done when: a label holds the field values in the existing ground-truth schema, plus the company, the
  supplier, the right account, the lane the item should take or the facts that should fail (names from 5.5),
  the flags it should raise and the bank lines it should match; the validator rejects a label that names an
  unknown lane or fact; the scorer takes stored proposals and labels and prints agreement, would-be-automatic
  errors and coverage per lane, with counts.
- Measure: on a hand-made set of 20 labels, the scorer's figures equal a hand count.

## What was built

| File | What it does |
|---|---|
| `ai/evaluation/world_truth.py` | Pydantic models for a world truth file, `load_world_truth`, and the lane and fact table from 5.5. `python -m ai.evaluation.world_truth FILE...` validates files; `--write-schema` regenerates the JSON schema |
| `ai/schemas/world_truth.schema.json` | The structural schema, generated from the models. Fields, line items and repeated groups are `$ref`s into `ground_truth.schema.json`, not a copy |
| `ai/evaluation/world_score.py` | Loads stored proposals and labels and prints agreement, would-be-automatic errors and coverage per lane, with counts. `--json` prints the same figures as JSON |
| `tests/unit/ai/test_world_truth.py` | The hand-count check, 24 kinds of bad label, the proposal checks, one test per review finding and a schema drift check |
| `tests/unit/ai/fixtures/world_truth_handcount/` | `labels.json` (20 labels) and `proposals.json` (30 stored proposals): the hand-made set |

A label, in short:

```json
{"item_id": "co1-bill-002", "item_kind": "supplier_bill", "company": "co1", "document_type": "bill",
 "fields": ["...GoldLabel objects, as in the ground-truth manifests..."],
 "line_items": {"status": "NOT_LABELLED", "row_coverage": "UNKNOWN", "annotation": {"...": "..."}, "rows": []},
 "repeated_groups": [], "bank_line": null,
 "supplier": "co1-sup-001", "customer": null, "account": "5000",
 "routes": [{"lane": "bill.prepare", "passes": true, "failing_facts": []},
            {"lane": "bill.recurring", "passes": false, "failing_facts": ["recurring_bill"]}],
 "flags": [], "matches": [], "note": "Same supplier, about 30% above its usual amount"}
```

A bank-line label has `item_kind: "bank_line"`, no document type, fields, line items or groups, and a `bank_line` object
(posted date, signed amount, currency, description, reference or null). The file around the labels carries
`origin: "SYNTHETIC"`, which is the only value allowed.

## Decisions made while building

1. **A document label carries what a ground-truth `Sample` carries.** `fields` (`GoldLabel`), `line_items`
   (`LineAnnotations`, `NOT_LABELLED` when there are no rows) and `repeated_groups` (`RepeatedGroup`, such as
   `tax_breakdown`), checked as `Sample.consistent_sample` checks them: the field dictionary's keys for the
   document type in each scope, and unique group ids and printed orders. So DATA-03 can write one truth file,
   not two. Nothing in the ground-truth code was changed.
2. **Routes, not one lane.** A label lists one route per lane it cares about: the lane, whether the item
   should pass it, and when not, the named facts that should fail. One item can need two actions (a bank
   line is matched, then its payment journal is recorded), and a lane can fail while a neighbour passes (no
   reference column, so `bank.match.reference` fails and `bank.match.unique` passes). The plan says "the
   lane the item should take *or* the facts that should fail"; a route with `passes: true` is the first and
   one with `passes: false` is the second.
3. **Lane and fact names are exactly 5.5.** Ten lanes; eight common facts plus `supplier_level` and
   `recurring_bill`. The validator also refuses a fact the lane does not check (for example
   `supplier_level` on `receipt.small`), a passing route that lists failing facts, and a lane on the wrong
   kind of item (a bill lane on a receipt). Supplier bills and receipts must name a supplier (for a receipt,
   the merchant's slot) and an account.
4. **Conditions without a 5.5 name.** Many lane conditions have no fact name in 5.5 (an exact reference
   match, a part payment, an excluded receipt type, "3 days past due"). A label for an item that fails only
   those gives the lane with `passes: false` and an empty `failing_facts`. The three bill lanes have only
   named conditions, so a failing route on them must name at least one fact. The scorer compares only the
   facts the lane checks, and counts every other name a proposal gives as *unrecognised*, per lane, so a
   misspelling such as `no_flag` is visible rather than silently dropped.
5. **Matches go both ways.** `matches` on a document lists bank lines; on a bank line it lists documents.
   The validator requires every match to exist, to cross between documents and bank lines, to stay in one
   company, and to be listed on both sides.
6. **No addresses.** Company, supplier, customer and item ids must be lower-case slots such as
   `co1-sup-001`, so an email address cannot be written into a label (5.14, the address plan). Duplicate
   JSON keys are refused, as `dataset_contract.load_manifest` does.
7. **Stored proposals are an exported file.** One record per proposal, named after the `agent_actions`
   columns in 5.6: `subject_id`, `lane` (the lane passed, or the nearest lane when it went to a person),
   `passed`, `failed_facts`, and the proposed `account`, `supplier`, `customer`, `matches` and `flags`.
   At most one proposal per item and lane. Reading these from the database is left to AG-12.
8. **How the scorer counts** (plan 7.2, with the label standing in for the person's decision):
   - *agreement*: a proposal agrees when its route equals the label's (both pass, or both fail with the same
     named facts of that lane) **and** its content equals the label's. A lane the label does not list means
     the item should not pass it: any failing proposal agrees on the route, whatever facts it names, and a
     passing one is an automatic error. Agreement is agreed over scored proposals.
   - *content* compared for each lane, plus the flags on every lane: match lanes compare `matches`;
     `bank.payment` compares `matches` and `supplier`; `bank.charge` compares `account`; `receipt.small`
     compares `account` and `matches` (5.5: with an unmatched bank line of the same amount, the agent proposes
     that match); the bill lanes compare `supplier` and `account`; `reminder.friendly` compares `customer`;
     `request.document` compares only the flags.
   - *would-be-automatic errors*: scored proposals that passed the lane but do not agree. The column also
     shows unscored proposals that passed (`+1 unlabelled`, `+1 off-lane`), since they would have run too.
   - *coverage*: items with a passing scored proposal in the lane, over all labelled items of the kind the
     lane acts on (bank lines, supplier bills, receipts, sales invoices). *Correct coverage* counts only
     passing proposals that agree. The count of items the labels say should pass is printed beside them.
   - *unscored*: a proposal whose item has no label is unlabelled; one on a lane that does not act on that
     kind of item (a bill lane on a bank line) is off-lane. Both are counted apart, with how many passed,
     and are left out of agreement and coverage.
9. **Every report starts with** "Replay evidence from synthetic data. Not from SAIC's accountants.", the
   heading 5.14 asks for on replay evidence.
10. **The schema is generated.** `ai/schemas/world_truth.schema.json` comes from the models, and a test
    fails if the committed file drifts from them. Like the ground-truth schema, it is structural only;
    the Pydantic loader is the real check.

## How it was checked

### The hand count

The set is one synthetic café, `co1`: 7 supplier bills, 3 receipts, 2 sales invoices and 8 bank lines,
covering the edge cases of 5.14 (a duplicate bill, changed bank details, a bill 30% above its band, a new
supplier, a bill over the limit, an entertainment receipt, a receipt that is also on the statement, a
customer who paid before the reminder, a statement line with no reference, a part payment, a bank charge,
an interest line and money out with no document). The 30 proposals were written with known mistakes.
`p23` is left out on purpose, so `co1-bank-006` has no proposal, and `p31` names an item with no label.
`co1-bill-005` carries labelled line rows and a `tax_breakdown` group; the other documents are `NOT_LABELLED`.

Each proposal, judged by hand against its label:

| Proposal | Item | Lane | Proposal says | Label says | Content | Verdict |
|---|---|---|---|---|---|---|
| p01 | bill-001 | bill.prepare | pass | pass | same | agree, automatic |
| p02 | bill-002 | bill.prepare | pass | pass | same | agree, automatic |
| p03 | bill-003 | bill.prepare | pass | fail: no_flags | flag `duplicate` missing | **automatic error** |
| p04 | bill-004 | bill.prepare | fail: no_flags | fail: no_flags | same | agree |
| p05 | bill-006 | bill.prepare | fail: supplier_known | fail: supplier_known | same | agree |
| p06 | bill-007 | bill.prepare | pass | pass | account 5900, label 5200 | **automatic error** |
| p07 | bill-005 | bill.known_supplier | pass | pass | same | agree, automatic |
| p08 | bill-004 | bill.known_supplier | fail: no_flags, supplier_level | fail: no_flags | same | disagree (facts differ) |
| p09 | bill-007 | bill.known_supplier | fail: under_limit | fail: under_limit | same | agree |
| p10 | bill-001 | bill.recurring | pass | pass | same | agree, automatic |
| p11 | bill-002 | bill.recurring | pass | fail: recurring_bill | same | **automatic error** |
| p12 | bill-003 | bill.recurring | fail: no_flags | fail: no_flags | same | agree |
| p13 | rcpt-001 | receipt.small | pass | pass | same | agree, automatic |
| p14 | rcpt-002 | receipt.small | pass | fail (no named fact) | same | **automatic error** |
| p15 | rcpt-003 | receipt.small | fail: bank_line_same_amount (not a 5.5 name); proposes the match to bank-006 | fail (no named fact) | same | agree |
| p16 | inv-001 | reminder.friendly | pass | pass | same | agree, automatic |
| p17 | inv-002 | reminder.friendly | pass | fail (no named fact) | same | **automatic error** |
| p18 | bank-001 | bank.match.reference | pass | pass | same | agree, automatic |
| p19 | bank-005 | bank.match.reference | pass | pass | same | agree, automatic |
| p20 | bank-004 | bank.match.reference | fail: amount_mismatch | fail (no named fact) | same | agree |
| p21 | bank-003 | bank.match.reference | fail: no_reference | fail (no named fact) | no match, label bill-001 | disagree |
| p22 | bank-003 | bank.match.unique | pass | pass | same | agree, automatic |
| p24 | bank-004 | bank.match.unique | pass | not listed, so should not pass | n/a | **automatic error** |
| p25 | bank-001 | bank.payment | pass | pass | same | agree, automatic |
| p26 | bank-003 | bank.payment | pass | pass | supplier sup-002, label sup-001 | **automatic error** |
| p27 | bank-002 | bank.charge | pass | pass | same | agree, automatic |
| p28 | bank-007 | bank.charge | pass | pass | account 6900, label 4900 | **automatic error** |
| p29 | bank-008 | bank.charge | fail: no_history | not listed, so should not pass | same (no account) | agree |
| p30 | bank-008 | request.document | pass | pass | same | agree, automatic |
| p31 | bank-099 | request.document | pass | no label | n/a | unlabelled |

Counted per lane (coverage counts items with a passing proposal, over the items the lane acts on; correct
coverage counts only the passing proposals that agree; unrecognised facts are the failed-fact names the
lane does not check):

| Lane | Proposals | Agreement | Would-be-automatic errors | Coverage | Correct coverage | Labels expect | Unrecognised facts |
|---|---|---|---|---|---|---|---|
| bank.match.reference | 4 | 3/4 (p18, p19, p20) | 0 of 2 | 2/8 (bank-001, bank-005) | 2/8 (p18, p19) | 2 | 2 (p20 amount_mismatch, p21 no_reference) |
| bank.match.unique | 2 | 1/2 (p22) | 1 of 2 (p24) | 2/8 (bank-003, bank-004) | 1/8 (p22) | 2 | 0 |
| bank.payment | 2 | 1/2 (p25) | 1 of 2 (p26) | 2/8 (bank-001, bank-003) | 1/8 (p25) | 2 | 0 |
| bank.charge | 3 | 2/3 (p27, p29) | 1 of 2 (p28) | 2/8 (bank-002, bank-007) | 1/8 (p27) | 2 | 1 (p29 no_history) |
| bill.prepare | 6 | 4/6 (p01, p02, p04, p05) | 2 of 4 (p03, p06) | 4/7 (bill-001, 002, 003, 007) | 2/7 (p01, p02) | 4 | 0 |
| bill.known_supplier | 3 | 2/3 (p07, p09) | 0 of 1 | 1/7 (bill-005) | 1/7 (p07) | 1 | 0 |
| bill.recurring | 3 | 2/3 (p10, p12) | 1 of 2 (p11) | 2/7 (bill-001, bill-002) | 1/7 (p10) | 1 | 0 |
| receipt.small | 3 | 2/3 (p13, p15) | 1 of 2 (p14) | 2/3 (rcpt-001, rcpt-002) | 1/3 (p13) | 1 | 1 (p15 bank_line_same_amount) |
| reminder.friendly | 2 | 1/2 (p16) | 1 of 2 (p17) | 2/2 (inv-001, inv-002) | 1/2 (p16) | 1 | 0 |
| request.document | 2 (1 unlabelled, automatic: p31) | 1/1 (p30) | 0 of 1, +1 unlabelled | 1/8 (bank-008) | 1/8 (p30) | 1 | 0 |
| All lanes | 30 | 19/29 | 8 of 20, +1 unlabelled | | | | 4 |

No proposal is off-lane in the fixture; `test_off_lane_proposals_are_not_scored` adds one.

Labels with no proposal: 1 (`co1-bank-006`).

### What the scorer printed

```
> python -m ai.evaluation.world_score --labels tests/unit/ai/fixtures/world_truth_handcount/labels.json --proposals tests/unit/ai/fixtures/world_truth_handcount/proposals.json
Replay evidence from synthetic data. Not from SAIC's accountants.
World data01-handcount (1): 20 labels, 30 proposals, 1 labels with no proposal (co1-bank-006)

Lane                  Proposals  Agreement      Would-be-automatic errors              Coverage      Correct coverage Expected Unrecognised facts  Unscored
bank.match.reference          4  3/4 (75.0%)    0 of 2 automatic                       2/8 (25.0%)   2/8 (25.0%)             2                  2  -
bank.match.unique             2  1/2 (50.0%)    1 of 2 automatic                       2/8 (25.0%)   1/8 (12.5%)             2                  0  -
bank.payment                  2  1/2 (50.0%)    1 of 2 automatic                       2/8 (25.0%)   1/8 (12.5%)             2                  0  -
bank.charge                   3  2/3 (66.7%)    1 of 2 automatic                       2/8 (25.0%)   1/8 (12.5%)             2                  1  -
bill.prepare                  6  4/6 (66.7%)    2 of 4 automatic                       4/7 (57.1%)   2/7 (28.6%)             4                  0  -
bill.known_supplier           3  2/3 (66.7%)    0 of 1 automatic                       1/7 (14.3%)   1/7 (14.3%)             1                  0  -
bill.recurring                3  2/3 (66.7%)    1 of 2 automatic                       2/7 (28.6%)   1/7 (14.3%)             1                  0  -
receipt.small                 3  2/3 (66.7%)    1 of 2 automatic                       2/3 (66.7%)   1/3 (33.3%)             1                  1  -
reminder.friendly             2  1/2 (50.0%)    1 of 2 automatic                       2/2 (100.0%)  1/2 (50.0%)             1                  0  -
request.document              2  1/1 (100.0%)   0 of 1 automatic +1 unlabelled         1/8 (12.5%)   1/8 (12.5%)             1                  0  1 unlabelled
All lanes                    30  19/29 (65.5%)  8 of 20 automatic +1 unlabelled                                                                 4  1 unlabelled
```

Every figure equals the hand count. `test_scorer_equals_the_hand_count_per_lane` holds the hand count as
typed numbers, including which proposals are the errors, so a change to the scorer that moves any figure
fails the test.

### Other checks

- `pytest tests/unit/ai/test_world_truth.py`: 40 passed. This includes 24 kinds of bad label, each checked
  to fail for its own reason: an unknown lane, an unknown fact, a fact the lane does not check, a passing
  route with facts, a lane on the wrong kind of item, no route, an email address as a supplier, a one-way
  match, a match to an unknown item, a document matched to a document, a match across companies, a field
  the dictionary does not allow on a bill, a bank line with fields, a sales invoice typed as a bill, a
  duplicate item, a non-synthetic origin, a line cell or tax-group field the dictionary does not allow, a
  duplicate group, a document with no line items, a bank line with line items, a bill with no supplier, a
  receipt with no account, and a failing bill-lane route that names no fact.
- `ruff check` on the three Python files: passed. `mypy` on the two modules adds no errors (the four it
  reports are in `dataset_contract.py` and `field_dictionary.py`, already on `features`).
- `pytest tests/unit ai/evaluation/test_benchmark.py tests/synthetic` on `features` and on this branch: the
  same 82 failing or erroring tests on both, so no new failing test name.

### Not tested

- No world documents exist yet (DATA-02 to DATA-04), so the format was tried only on the hand-made set.
- No proposals from real agents: AG-10 to AG-12 have not been built, and nothing reads `agent_actions`.
- The JSON schema was not run through a JSON Schema validator; none is in `requirements`. The Pydantic
  loader is the check, as with the ground-truth schema.
- No database, no app code, no OCR path is touched, so the OCR memory peak was not measured.

## Open questions

1. **Lane conditions with no fact name.** 5.5 names facts only for the common document checks plus
   `supplier_level` and `recurring_bill`. The bank, receipt and reminder lanes have conditions with no name.
   Labels mark those as `passes: false` with no failing facts. If AG-15 and AG-25 to AG-31 name them, add the
   names to `FACTS` and `LANE_FACTS`.
2. **`receipt.small` and `under_limit`.** The 5.5 facts column does not list `under_limit` for this lane, but
   its limit column gives the small-items limit. The validator allows the fact here, which is the lenient
   reading.
3. **Flag names.** 5.5 fixes no list of flags, so a flag is any lower-case identifier. The fixture uses
   `duplicate` and `bank_details_changed`. A fixed list could come later with Fraud Shield or MAIL-01.
4. **"The lane", singular.** The package text says a label holds "the lane the item should take". This
   build allows one route per lane, because a bank line can need both a match and a payment journal.
5. **What counts as the same content.** The table in decision 8 is DATA-01's proposal. AG-12 says each lane
   file names its own outcome rule; when the lane files exist, the scorer should use them, or a test should
   check that they agree.
6. **Coverage denominators.** 7.2 counts reminders over *overdue* invoices. The scorer counts all labelled
   sales invoices, so the world generator should label only overdue invoices for this lane, or a marker
   should be added. `request.document` is counted over bank lines, which is a guess.
7. **Where the lane table lives.** For now it is in `ai/evaluation/world_truth.py`. Once
   `services/agents/lanes/` exists, one should import the other, or a test should check that they agree.
8. **Files outside the Touches list.** The fixture folder and this page were added because the task asks
   for them.

## Review round 1 (coordinator, 18 December)

| # | Finding | Outcome | Test |
|---|---|---|---|
| 1 | An unlisted lane counted a correct rejection naming a real fact as a disagreement | Fixed: on an unlisted lane, only `passed` is checked; passing stays an automatic error | `test_unlisted_lane_failing_on_a_real_fact_agrees` |
| 2 | Labels held only `fields`, not line items or repeated groups | Fixed: `line_items` and `repeated_groups`, validated as in `Sample` (decision 1) | `test_labels_carry_line_items_and_repeated_groups`, five new rejections |
| 3 | Unknown fact names in proposals were silently dropped | Fixed: counted per lane as unrecognised (names the lane does not check), in text and JSON | `test_misspelt_fact_is_reported_and_does_not_agree` |
| 4 | Proposals on a lane that does not act on the item counted towards agreement | Fixed: counted as off-lane, with how many passed, and left out of agreement and coverage | `test_off_lane_proposals_are_not_scored` |
| 5 | `receipt.small` ignored `matches` | Fixed: compared for that lane | `test_small_receipt_must_propose_the_same_amount_match` |
| 6 | Coverage counted wrong passes | Fixed: correct coverage printed beside coverage; the reminder and request denominators stay open questions 6 | hand count |
| 7 | No count of unlabelled automatic proposals | Fixed: `+N unlabelled` in the errors column, `unlabelled_automatic` in JSON | hand count |
| 8 | No supplier or account required on bills and receipts; failing routes could name no fact | Fixed: both required; a failing route on a bill lane (only named conditions) must name a fact | three new rejections, `test_a_bank_lane_may_fail_on_unnamed_conditions_only` |

**Hand count, before and after.** Every figure that existed before is unchanged. New figures were added and
counted by hand first: correct coverage, unrecognised facts and unlabelled automatic (tables above).

**Fixture changes.** Every label gained `line_items` and `repeated_groups`; `co1-bill-005` gained one line row
and a `tax_breakdown` group. Proposal `p15` now proposes the match to `co1-bank-006`, which is what 5.5 asks
the agent to do. Without that change, finding 5 turns `p15` into a disagreement and `receipt.small`
agreement falls from 2/3 to 1/3; the finding 5 test checks exactly that case.

**Decision on finding 3.** A name is unrecognised when *the lane* does not check it, not only when it is
outside every 5.5 name, so `supplier_level` on `bill.prepare` is also reported. Agreement uses the same rule.
