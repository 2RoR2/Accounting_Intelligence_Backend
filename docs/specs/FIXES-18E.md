# FIXES-18E · A bank account that is "not known" is never "the same"

**Status: built, 25 December 2026, on `origin/features` at `c180a55`. No lane is on, and none was switched on. The fill-in
for earlier bills has not been run anywhere.** Planned in FIXES-17A2, section 10. Jonathan placed it in round 18 and
decided that a supplier who prints no bank account always goes to a person. The coordinator then added the reader's
misses to the package (section 6).

## 1. What was wrong

The check for a changed bank account had two answers: changed, or nothing to say. "Nothing to say" also covered a bill
whose account was not read and a supplier with no earlier account to compare with. On `features`, a test with each of
these bills went through the known-supplier lane: the agents submitted, approved and posted it.

UAT-01 saw the same on the loaded UAT companies: `co2-case-bill-03` and `co5-case-bill-01`, staged with new bank details,
were approved and posted with `accountChanged=false` and `checked=true`. There were two causes:

1. no earlier bill of the supplier had an account on file (the seed stored none);
2. **the account was not found on the bill itself.** The reader returned the digits, but Fraud Shield's search dropped
   them: it wants a bank's name within two rows of the account's label, and these layouts print "Account name" and the
   name in between. Section 6 measures it. Storing accounts alone would have left both bills
   "not known", not held.

## 2. What is stored

`payee_accounts` (migration `20261228_payee_accounts.sql`), append-only: company, document, the supplier's name as Fraud
Shield compares it, the account's one-way key and last four digits, and how it was read: `field`, `ocr`, `person` (a
person entered or checked the field) or `none`. The full number is in neither the table nor a log.

Every approval ends in `_decide_document_review`, so the row is written there, in the approval's own transaction: the
single decision, both bulk routes, `document.approve_under_policy` and `document.approve_and_post`. A dry run stores
nothing.

**Which row counts:** the newest of each document, while that document is approved and not set aside.

| What happens to a bill | What its row does |
|---|---|
| Its approval is withdrawn | It stops counting; the row stays as a record |
| It is corrected and approved again | A new row; the older one no longer counts |
| It is set aside | It stops counting |
| Its posting is reversed | It never makes a later bill "same". Its account is "changed" when another account stands on a good bill |

## 3. Three answers

- **Changed** keeps its finding, hold and call-back rule. It now also works when the earlier bills' OCR files are gone,
  because it compares with the stored keys. An earlier bill with no row still counts here if its account can be read.
  **An account that is only on a reversed bill is changed, and held, when a bill that stands has another one:** that is
  the next bill after a caught fraud.
- **Same** needs a stored row of a bill that was not reversed. An account that is only readable today gives "not known" until the fill-in has run.
- **Not known** is everything else: no account read, none on record, a first bill, an account that is only on reversed
  bills when no other account stands, or no supplier name read.

`GET /api/agents/payee/documents/{id}` (`payee_check.document_state`) gains `accountCheck` (`same`, `changed`, `not_known`) and
`notice`. **`checked` is now false whenever nothing was compared.** `held` follows the old rule: a changed account, or a
document the check could not include at all.

## 4. For a person: a line, not a block

The line is titled "Bank account not compared". It is in `notice` above and in a new `notes` list beside `flags` in
`GET /api/insights/fraud?documentId=`. It is not a flag on purpose: the review screen asks for a written reason before
approving past a flag, and `no_flags` would then stop `bill.prepare` for every such bill.

| When | Text |
|---|---|
| No account read | No bank account was read on this bill, so it could not be compared with this supplier's earlier bills. Look for it on the page before you approve. |
| None on record | This bill asks for payment to an account ending 4417. No bank account is on record from this supplier's approved bills, so there is nothing to compare it with. Check it before you approve. |
| Only on reversed bills | This bill asks for payment to an account ending 4417. This supplier's only earlier bills with that account were reversed. Find out why, and check the account before you approve. |
| Readable on an earlier bill, but not stored | This bill asks for payment to an account ending 4417. It is also printed on an earlier approved bill of this supplier, but it was not put on record when that bill was approved. Compare the two bills before you approve. |
| No supplier name read | The supplier's name was not read on this bill, so its bank account could not be compared with earlier bills. Check both before you approve. |

The coordinator approved the title, the three texts for no account read, none on record and no supplier name, and the
`notes` list. The two texts about earlier bills are new since the review, for the coordinator to confirm. **The frontend does not show the line yet**; it is planned in
FIXES F2.

## 5. For the agents

`bill.known_supplier` has a new fact, `payee_account_same`. It passes only on "same"; anything else, and any error, sends
the bill to a person. The other lanes:

| Lane | Needs the fact? |
|---|---|
| `bill.prepare` | No. It only submits; a person approves and reads the line. |
| `bank.payment`, `bank.match.*` | No. They record money that has already left the bank. They choose no payee. |
| `close.step_proven` | No. It touches no bill. |
| `bill.recurring` | Not built. **It must have the fact** when it is, because it posts. |

`ai/evaluation/world_truth.py` and its schema know the new fact name. No label changed.

## 6. The search for the account, and how often it finds none

**The change.** The bank's name had to stand within two rows of the account's label. With one cell to a row, "Account
name" and the name itself push it further up. Now, when an "Account name" row stands within three rows above the label:

- **the name is the supplier's:** the bank may stand up to two rows above the "Account name" row, and a scan may put the
  number one row above its label. The name must be the supplier's full name as Fraud Shield compares names, wrapped or
  with its spaces lost, or the same without the company form at its end ("Trading", "Sdn Bhd"), which the synthetic
  bills cut off. No supplier name, or any other name, means the wider search is not used;
- **the name is our own company's:** the account is the customer's. It is never taken, however near a bank is named;
- **any other name:** the old rule, two rows, as on `features`.

An "Account name" row is no longer taken for the number's label itself. `NOT_PAYEE` is unchanged.

The first version of this pull request (`4208f19`) did not look at the name. It took a utility customer's own account
in three layouts the coordinator tried; `features` takes it in one of them. Such a number never changes, so the check
would have answered "same" and an agent could have posted the bill.

**The measure.** Without a model. The old and the new search were given the same OCR rows.

| Documents | | Right | None found | Wrong |
|---|---|---|---|---|
| Hold-out: 40 bills of world companies co7 to co10 | `features` | 1 | **39** | 0 |
| | This change | 30 | **10** | 0 |
| All 22 bills of the UAT upload set (used for the design) | `features` | 0 | **22** | 0 |
| | This change | 18 | **4** | 0 |
| Generated hold-out set: 60 documents that label no payee account | `features` | - | 60 | 0 taken |
| | This change | - | 60 | **0 taken** |
| The same 60, each with 3 constructed blocks for the customer's own account | `features` | - | 120 | 60 taken |
| | This change | - | 180 | **0 taken** |

- **The supplier's name came from the label.** In use the text model or a person gives it, and no bill is approved
  without it. A name that is read wrongly makes the account "not found", so the live share can be lower than this.
- The generated set shows wrong numbers only: none of its documents labels a payee account, and its 42 invoices and
  bills all print an account label with the customer's own number. None has the layout of the fault, so the three blocks
  were added to the rows that were read. They are constructed, not printed documents.
- The 40 bills are 10 spread over each company's year, of 215, drawn with their scan finish. The rows of the ones that
  were missed were not looked at, so that the number stays a hold-out number. Each miss costs a person's look.
- The 4 UAT misses are scans whose account name was read with errors, or in the wrong order.
- These are synthetic layouts from one generator. This says nothing about real suppliers' bills.

The commands (each takes some minutes):

    python scripts/payee_account_reading.py --generated ai/synthetic/output/holdout --read
    python scripts/payee_account_reading.py --companies co7 co8 co9 co10 --per-company 10

## 7. Earlier bills and the demo companies

**Fill-in.** `scripts/ops/fill_in_payee_accounts.py` is a dry run unless given `--apply`. It prints counts per company,
stores only what can still be read, and writes nothing the second time. A database that is not on this machine needs
`--allow-remote` and `--database <name>`. **Running it on the live database needs Jonathan's own yes.** Look at
`suppliersWithSeveralAccounts` in the dry run first: each of those accounts would answer "same" from then on.

**World seed.** For each earlier bill the load stores the account that the world's own label gives (`pay_to`), after the
approval. A document whose label has none stores none. Both staged bills are held after a load. The hosted companies get
this only when they are next reset.

**Reset.** `services/admin/knt_reset.py` clears the table with the company's other rows.

## 8. Tests

- `tests/integration/test_payee_accounts_postgres.py`: storing on every path and in one transaction, the three answers,
  lost OCR files, which row counts, the second bill after a caught fraud, another company, append-only, the migration twice, the fill-in.
- `tests/integration/test_payee_accounts_world_postgres.py`: the two staged bills. The printed number is given as a field;
  that the reader finds it on the two files of the upload set was checked by hand.
- `tests/integration/test_agent_bill_known_supplier_postgres.py`: an unread account, and a supplier with none stored,
  go to a person. Both were posted by the agents on `features`.
- `tests/unit/test_fraud_shield.py`: the supplier's name between the bank and the number, a number above its label, the
  three customer layouts of the review, our own name right under a bank, and which shortened names count.

## 9. Left open

- **A supplier's name read differently** gives "not known": the bill goes to a person, who sees "none on record". It is
  not matched to the right supplier. If the misread name happens to be another known supplier, its account is compared
  with that supplier's and is "changed".
- **Frontend:** show `notes` (or `notice`) on the review screen (FIXES F2).
- **The ten misses** of section 6.
- **A stranger's name as the account's name** (closed by FIXES-18E2), with the bank further than two rows away, gives "not found": a person sees
  "No bank account was read", and the bill is not held. It was not found on `features` either. With the bank within two
  rows the number is taken and held as "changed". A line that says "the account is in another name" would be better.
- A person who approves a bill with a wrong account teaches it as "same". The hold covers a change; the line covers the
  first bill. Nothing here checks an account with the bank.
