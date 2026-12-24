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
| Its posting is reversed | It can still show that an account *changed*, but it never makes a later bill "same" |

## 3. Three answers

- **Changed** keeps its finding, hold and call-back rule. It now also works when the earlier bills' OCR files are gone,
  because it compares with the stored keys. An earlier bill with no row still counts here if its account can be read.
- **Same** needs a stored row. An account that is only readable today gives "not known" until the fill-in has run.
- **Not known** is everything else: no account read, none on record, a first bill, or no supplier name read.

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
| No supplier name read | The supplier's name was not read on this bill, so its bank account could not be compared with earlier bills. Check both before you approve. |

The coordinator approved the wording and the `notes` list. **The frontend does not show the line yet**; it is planned in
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
name" and the name itself push it further up. Now, when an "Account name" row stands within three rows above the label,
the bank may stand up to two rows above *that* row. In such a block a scan may also put the number one row above its
label. `NOT_PAYEE` is unchanged, and one customer, contract, member, policy or meter row inside the block switches the
wider search off.

**The measure.** Without a model; the same OCR rows were given to the old and the new search.

| Documents | | Right | None found | Wrong |
|---|---|---|---|---|
| Hold-out: 40 bills of world companies co7 to co10 | `features` | 1 | **39** | 0 |
| | This change | 35 | **5** | 0 |
| All 22 bills of the UAT upload set | `features` | 0 | **22** | 0 |
| | This change | 22 | **0** | 0 |
| Generated hold-out set: 60 documents that label no payee account | both | - | 60 | **0 numbers taken** |


- The generated hold-out set shows wrong numbers only: none of its 42 invoices and bills labels a payee account, but all
  42 print an account label with the customer's own number. Its other 18 documents are receipts.
- The 40 bills are 10 spread over each company's year, of 215, drawn with their scan finish. Their rows were not looked
  at. The change was made from the two staged bills, `co5-bill-0024` and one bill of co6, so **the UAT row is not a
  hold-out number**.
- The digits are in the reader's rows on all 40, so the five misses are also lost by the search. Each costs a person's
  look. They were left alone, so that the number stays a hold-out number.
- These are synthetic layouts from one generator. This says nothing about real suppliers' bills.
- **A risk that stays:** a bill that prints the *customer's* account name and number right under a bank's name, with no
  word such as "customer" or "your account", looks the same as a payment block. Its number would be taken.

The commands:

    python scripts/payee_account_reading.py --generated ai/synthetic/output/holdout --read    # about 9 minutes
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
  lost OCR files, which row counts, another company, append-only, the migration twice, the fill-in.
- `tests/integration/test_payee_accounts_world_postgres.py`: the two staged bills. The printed number is given as a field;
  that the reader finds it on the two files of the upload set was checked by hand.
- `tests/integration/test_agent_bill_known_supplier_postgres.py`: an unread account, and a supplier with none stored,
  go to a person. Both were posted by the agents on `features`.
- `tests/unit/test_fraud_shield.py`: the account's name between the bank and the number, a number above its
  label, and the customer's own number refused in both layouts.

## 9. Left open

- **A supplier's name read differently** gives "not known": the bill goes to a person, who sees "none on record". It is
  not matched to the right supplier. If the misread name happens to be another known supplier, its account is compared
  with that supplier's and is "changed".
- **Frontend:** show `notes` (or `notice`) on the review screen (FIXES F2).
- **The five misses** of section 6.
- A person who approves a bill with a wrong account teaches it as "same". The hold covers a change; the line covers the
  first bill. Nothing here checks an account with the bank.
