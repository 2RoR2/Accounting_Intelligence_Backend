# FIXES-18F1 · Backend faults the chain walk found

**Status: all six items built 25 December 2026. Items 1, 2, 3, 5 and 6 are merged (PRs 192 and 193); item 4 is built on
`origin/features` at `5eafbfc`.** No migration.

The package is the coordinator's brief for round 18, "fixes F", section F1. UAT-02 found these on a real local backend.

## 1. A bank row imported into a completed bank period

The database refuses such a row, and nothing turned that refusal into an answer, so the person saw a server error. The
refusal is now a 409 with the database's own sentence: "This bank account period is completed. Reopen it before adding
bank rows to it." Nothing of the import is kept, including rows before the refused one.

The same fault was in the statement file's preview, and in confirming, discarding or replacing a preview that was made
before the period was completed. All answer 409 now.

## 2. A pack that does not agree is not proof

UAT-02 built a pack for co1 whose difference was RM 18,000.00. It said Reviewed, and the close step could be signed on it
without a word. The coordinator agreed these rules on 25 December 2026:

- **A pack is Reviewed only when its difference is exactly 0.00.** Otherwise it says Review pending, with "the pack shows a
  difference of RM 18,000.00" or "the statement balance is not known". The amounts are compared as they are, not rounded.
- **The Close agent cannot complete the step on such a pack**, and nor can a person who approves its proposal: both need
  proof, and a pending pack is none.
- **A person may still sign, with a note.** A real difference can have a known reason. When the newest pack of a bank
  account for the period shows a difference, does not know the statement balance or cannot be read, signing without a note
  answers 409 `CLOSE_NOTE_REQUIRED`. A note of only spaces is none. The note and the reason go in the agent log.
- **The board says so first.** Each step has `noteRequired` and `noteReason`, for the sign dialog (package F2).
- The bank period's own rule for "completed" is unchanged. So is signing with no pack at all, which needs no note.

There is one way to sign a step, `POST /api/agents/close-board/{period}/steps/{step_key}/sign`, and no bulk one. The rule is
in `board.sign`, under it, so another route would keep it too.

**Stored packs.** No stored pack is edited; the table refuses it. The packs that change meaning are those already labelled
Reviewed whose Difference is not 0.00. They keep that label and their files, and a list of packs still shows it, but they
stop counting:

- The board works out what a pack built now would hold. That now says pending, so the stored one no longer matches.
- A step the agent ticked on one goes back to ready the next time the board is read, if its period is still open.
- The note rule reads the difference in the stored workbook, not the label.
- A step a person already signed stays signed. Reviewed packs with 0.00 match as before and still count.

**Where the 18,000.00 comes from.** co1 was seeded in a throwaway database, in both sizes, with the world's own statement
balances. The seed posts the opening as a plain journal, so the report counts it as a book entry missing from the statement:

| Seed | Month end | Difference | With only that entry marked as an opening |
|---|---|---|---|
| demo | 30 June 2026 | 18,000.00 | 0.00 |
| uat | 30 June 2026 | 18,000.00 | 0.00 |
| uat | 31 July 2026 | 18,000.00 | 0.00 |
| uat | 31 August 2026 | 18,000.00 | 0.00 |

Item 4 posts the opening through the opening-balances import, which marks it. A company seeded before item 4 still says Review
pending until it is seeded again.

## 3. The "never" ceiling comes first

`policy.decide` answered tier 3 when the policy could not be read, under a stop, and with a daily batch missing or overdue,
before it looked at the ceiling. Tier 3 is a proposal another admin can approve, so a change that is never allowed could be
approved in just those moments. The `never` answer now comes before all of them: every `config` action, and paying or
releasing a payment. The order of everything that ends in tier 3 is unchanged.

Rows already stored as tier 3 keep their tier. `set_mode` still refuses to widen the mailbox without a fresh code when
such a row is approved, and a test keeps that.

## 4. The seeded companies' books agree

The seed posted sales, receipts and supplier payments as plain journals. So a paid bill still counted as open, no sales
invoice was on the open list, and "Books balance" differed in every month. Now each entry goes through the route a company
uses:

| Entry | Before | Now |
|---|---|---|
| Opening balances | Journal | The opening-balances import |
| Sales invoice | Journal | Typed sales invoice |
| Retention a customer keeps (co3) | Part of the journal | Credit note on the invoice, `<invoice>-RET`, to account 1105 |
| Customer payment | Journal | Receipt that settles its invoices |
| Supplier payment | Journal | Payment voucher that settles its bills |
| Everything else | Journal | Journal, as before |

The world's data and totals are not changed. The rules on which database may be written are not changed either.

### Payments nobody recorded yet

If every payment were settled, no bank line would be left to match to a bill. So some payments stay out of the books, and
their bills stay owed. The rule is `held_back_payments` in `services/admin/world_seed.py`, not a list:

- the payment pays one whole bill,
- its bank line prints that bill's number,
- it is in the last month, which is still open.

In `uat` that is 14 payments: co1 0, co2 6, co3 0, co4 2, co5 4, co10 2. The loaded trial balance label leaves them out, as
it already did for the held-back bills.

In the closed months the seed also matches each receipt and payment line to its receipt or voucher. The last month's lines
stay open.

### What each company shows (`uat`)

Payables and receivables agree with the books at the end of June, July, August and September 2026 in all six companies. The
bank pack's difference is 0.00 for June, July and August in all six. co1 showed 18,000.00 before and co3 160,000.00.

In August the statement and the books still differ, because lines are open. The unrecorded payments and the lines the world
stages explain the whole gap:

| Company | Statement less books | Payments not recorded | Staged lines | Less recorded payments they stand for |
|---|---|---|---|---|
| co1 | -215.74 | 0.00 | -215.74 | 0.00 |
| co2 | -5,959.76 | -6,922.96 | -3,759.87 | -4,723.07 |
| co3 | 0.00 | 0.00 | -23,464.73 | -23,464.73 |
| co4 | 11,191.26 | -675.93 | 11,867.19 | 0.00 |
| co5 | -6,351.37 | -6,351.37 | 0.00 | 0.00 |
| co10 | -6,188.89 | -6,188.89 | 0.00 | 0.00 |

In July, co2 has one staged line of -1,077.12 that stands for a recorded payment of the same amount.

The 13-week forecast paid every old bill in week 1. Now the only overdue bills it pays there are the 14 above:

| Company | Week 1 | Of which not recorded yet | Rest |
|---|---|---|---|
| co1 | 307.00 | 0.00 | Bills due that week |
| co2 | 9,281.31 | 6,922.96 | Bills due that week |
| co3 | 38,336.52 | 0.00 | Bills due that week |
| co4 | 675.93 | 675.93 | - |
| co5 | 6,351.37 | 6,351.37 | - |
| co10 | 6,188.89 | 6,188.89 | - |

Collections is no longer empty.

### For testers

A customer deposit that is offered its receipt, not the invoice, because the receipt already settled the invoice:

| Company | Date | Amount (RM) | Receipt | Invoice |
|---|---|---|---|---|
| co1 | 3 Aug 2026 | 1,078.94 | RV-0132 | INV-2607-0012 |
| co2 | 1 Aug 2026 | 757.13 | RV-0145 | INV-2607-0017 |
| co3 | 1 Aug 2026 | 81,865.66 | RV-0066 | INV-2606-0005 |
| co4 | 6 Aug 2026 | 3,024.00 | RV-0075 | INV-2606-0005 |
| co5 | 8 Aug 2026 | 1,902.36 | RV-0088 | INV-2607-0009 |
| co10 | 11 Aug 2026 | 2,655.93 | RV-0085 | INV-2606-0010 |

A supplier payment line to match to its bill. co1 and co3 have none.

| Company | Date | Amount (RM) | Bill |
|---|---|---|---|
| co2 | 2 Aug 2026 | 865.38 | GM-05545 |
| co2 | 9 Aug 2026 | 3,042.03 | LR-08876 |
| co2 | 11 Aug 2026 | 646.03 | MR-01127 |
| co2 | 14 Aug 2026 | 135.17 | PS-02464 |
| co2 | 22 Aug 2026 | 1,740.38 | RG-03711 |
| co2 | 22 Aug 2026 | 493.97 | RK-00115 |
| co4 | 15 Aug 2026 | 443.31 | MS-01212 |
| co4 | 18 Aug 2026 | 232.62 | SK-01088 |
| co5 | 6 Aug 2026 | 3,394.61 | KG-08050 |
| co5 | 11 Aug 2026 | 2,118.49 | LN-06717 |
| co5 | 14 Aug 2026 | 182.87 | SM-05667 |
| co5 | 19 Aug 2026 | 655.40 | TR-07776 |
| co10 | 9 Aug 2026 | 5,775.57 | PR-08060 |
| co10 | 15 Aug 2026 | 413.32 | LG-05190 |

### A product fault found on the way: a settled bill was still offered

A company that records a payment first and imports the statement later is normal use. The bank line, its suggestions and the
search offered the bill the payment had already settled, and the confirm then refused it. Now a bill with nothing open is not
offered, and its voucher is. A part-paid bill is still offered, and voiding the voucher offers the bill again. The rule is
`record_offered` in `services/bank/payable.py`, used by the four queries.

### The scenario evaluation keeps its own copy

The evaluation's confirm cases use 32 payment lines over the six companies, 19 of them in co2, co3 and co4. Most are in June
and July, which the seed now settles. So the evaluation loads its throwaway copy with `lines_open=True`: every month's exact
payments are held back and no line is matched. No case or answer is edited: 19 confirm cases before and 19 after for co2, co3
and co4, and 32 before and after for all six.

The replay passes 89 of 89 cases for co2, co3 and co4, and 61 of 62 for co1, co5 and co10. The one failure is
`co5-case-bill-02`: a person has to settle a finding on a bill the case calls ordinary. It fails the same way on `features`
without this change.

### Figures that moved

- Journals in `uat`: 848 before, 843 now (co1 201, co2 218, co3 120, co4 94, co5 109, co10 101). 14 payments are left out, and
  co3 has nine retention credit notes more.
- Bank lines of June and July are no longer all open. Per company, the number matched by the seed: co1 29, co2 42, co3 17,
  co4 22, co5 25, co10 28.

### Follow-ups, not built

- A deposit whose customer payment nobody recorded is not offered the typed sales invoice it pays.
- The forecast's history of how late customers pay counts from the day the company is seeded, because the settlements are
  made that day.

## 5. A test that sometimes failed

`test_a_new_source_is_one_new_file` writes a module and imports it at once. Python may have listed the folder just before.
The test now clears that list after each write.

## 6. A Super Admin's list of accounts without a support session

SEC-03 put `GET /api/users` behind a support session, which broke the Super Admin's Companies and Users screens. Jonathan
decided on 25 December 2026: "Yes, list only".

| Who asks | Answer |
|---|---|
| Super Admin, no session | `id`, `tenantId`, `name`, `email`, `role`, `status` for each account; `?tenant_id=` narrows it to one company |
| Super Admin, in a session | As before: the whole answer, for the session's company only |
| A company's own users | As before |

- The route reads only those six columns, so no other field can slip into the answer.
- Agent users stay out of it. Super Admin accounts are in it, with an empty `tenantId`, as they were before SEC-03.
- A session that is sent but is wrong, expired or another admin's is still refused, not treated as none.
- Only `GET /api/users` itself is open. Every path under it, every write and every other protected path keeps its rule.
- Reading the short list writes no audit row. Only a read inside a support session does, as before.
- An invalid `tenant_id` answers 422.

## 7. A header amount with too many decimals closed the review page

Saving the Total as `757.7165` on a ringgit document answered 200. From then on the document's extraction answered 503, so
the review page could not open it. The write checked only the shape of the number; the read also checks that the column can
hold it.

**Typing an amount.** Every header amount a person can correct now follows the read's own rule, `decimal_text`, through
`money_problem` in `accounting_contract.py`. Nothing is rounded. A refused value is a 422 that says what to do:

| Case | Message |
|---|---|
| Ringgit, more than two decimals | Use at most two decimals for RM. |
| A currency without decimals, such as JPY | Use a whole amount for JPY, without decimals. |
| A currency with three decimals, such as BHD | Use at most two decimals for BHD. (The column holds two.) |
| No currency on the document | Use at most two decimals. |
| 1,000,000,000,000 or more | This amount is too large to store. Check it against the document. |

Unit prices keep four decimals. Line amounts keep their own check and message.

**Changing the currency later.** If a saved header amount does not fit the new currency, the change is a 422 that names the
amount to correct first. For a wrong JPY, change the currency first and then type the decimals.

**A bad value already stored.** The extraction answers. The field has `value: null`, the stored text in `currentValue`, the
reason in the new key `needsCorrection`, `reviewSignal: "check"` and a `NEEDS_CORRECTION` warning. `needsCorrection` is null
for a good field. The same holds for a stored date or currency that cannot be read. Validation and approval stay strict: such
a document cannot be approved until a person corrects it.

**Every way to write these fields.** The PATCH route is the only one that changes a stored header value. AI Assist and the
suggested fixes are applied through it, and a suggestion the route would refuse is no longer made. No bulk route and no agent
writes one. Choosing a document type adds only empty fields. The reader stores a value only after the same column check.
Approval copies the fields and refuses a bad one.

Checked with `tests/integration/test_header_amount_decimals_postgres.py` (all four tests failed on `features`) and
`tests/extraction/test_header_money.py`.

Follow-ups, not built:

- `received_date` is a date but is saved without a check. A bad one no longer closes the page; it is marked.
- An amount the reader stores is checked for two decimals, not for its currency. A yen amount with decimals is marked, but
  does not stop approval.
- The currency change does not look at the line amounts.
- The review page (frontend) can show `needsCorrection`. Until then it shows the field as empty with the warning.

## How it was checked

Run on Windows against a throwaway local PostgreSQL 18. The test of the short answer failed on the old code with 403. It
compares each row with the database, whole, so an extra field fails it. The tests of items 1 and 3 also failed on the old
code: the import tests with the server error, the policy tests with tier 3. So did the tests of item 2: the agent ticked the
step on a pack with a difference, both a new one and one stored as Reviewed before. The company isolation, agent schema, role matrix,
admin action and power change suites pass. `tests/unit/security` has no new failure: nine are on CI's known list, and one needs an
`AUTH_SECRET` that this computer does not set and fails on `features` too.

Item 4 was proved on freshly seeded copies of co1 to co5 and co10 in the `uat` size
(`tests/integration/test_world_seed_books_postgres.py`). In co2, co4, co5 and co10 the test confirms one unrecorded payment
line for real, twice at once: one journal is posted, and the bill and the bank move once. In all six it matches one deposit
to its receipt: the books do not change, and a second attempt is refused. The changed-account bill `co5-case-bill-01` is still
held. The bank match, bank payment, forecast, demo read and seed suites pass.

## Not tested

- The full suite (CI runs it), PostgreSQL 16, and the screens, which are package F2.
- The frontend's chain walk. It expects co1's pack to be Reviewed and signs without a note. co1's packs now show 0.00, so it
  should pass on a company seeded again, but it was not run here.
- The seed in the `full` size. Only the rule was run on it, not the load.
- Books that change after a pack with 0.00: the pack stops being proof, but a person can sign without a note, as they can
  with no pack.
