# FIXES-18E2 · A supplier bill that asks for payment into someone else's account

**Status: built, 25 December 2026, on FIXES-18E. No lane is on, and none was switched on. No migration.** The coordinator
asked for it after the review of FIXES-18E, whose section 9 listed the gap.

## 1. What was wrong

The usual fraud keeps the supplier's layout and changes both the account's number and its name. FIXES-18E used the wider
search only when the printed name was the supplier's, so on such a bill it found no account. The bill was not held, and the
person read that no account was read. No agent could post it.

## 2. What the name decides

| The name printed between the bank and the number | The number |
|---|---|
| The supplier's | The supplier's account, as in FIXES-18E |
| Our own company's, or close to it | Not the payee's. Not taken |
| Any other name | **Taken, and marked as "in another name"** |
| None, or the supplier's name is not known | As before: only with a bank within two rows of the label |

For an account in another name:

- **It is never "same".** Another account of the supplier on a good bill makes it "changed", with the hold and the
  call-back rule. If the number is the one on file, or nothing is on file, the answer is "not known". A supplier's name that
  is misread therefore costs a person's look and never causes a false hold.
- When a saved field holds the number, the page is still looked at for the name. That needs the OCR file on the server.
- The flag shows the name as evidence, "Account name on this document". It is not in the flag's message, because the
  assistant gives messages to a model.
- The name is text from the document. It is shown on one line of at most 60 characters, without control or direction
  marks, double quotes or angle brackets. The screens must still show it as text, never as HTML.

## 3. What a person reads

The first sentence of every "not known" line names the account:

> This bill asks for payment to an account ending 1196 in the name "Someone Else", which does not match this supplier's
> name.

"Does not match" and not "is not this supplier's", because the name may be the supplier's, misread. What follows:

| When | Text |
|---|---|
| The number is on file | The number is on record for this supplier, but the name is not theirs as printed. Check it before you approve. |
| The number is on file only from a bill that gave it in another name | It is on record only from a bill that gave the account in another name, so it does not count as checked. Check it before you approve. |
| Nothing on file, reversed bills, not stored | As in FIXES-18E |

The coordinator confirmed the first sentence, "in the name ..., which does not match this supplier's name".

## 4. What an approval stores

The approval stores the account as read. An account in another name gets a one-way key of its own kind. The check knows it
again, but it never matches the key that makes a later bill "same". So the table needs no new column and no migration.
Later bills with that account go to a person until a person approves one that gives no other name.

**The cost:** a supplier who really is paid through another name, such as a parent or a factoring company, always goes to a
person. The first such bill is also held for a call-back if the supplier has another account on file. The coordinator
accepted this.

## 5. How close to our own name is close enough

The two names are compared without spaces and without the company form, so that "Sdn Bhd" makes no two companies alike. The
printed name is ours when they are at least **0.8** alike (about one letter in five wrong) and it is not closer to the
supplier's name. A name of ours with fewer than five letters must be read exactly. The coordinator confirmed both limits.

Simulated with letters swapped as a scan swaps them ("m" for "rn", "o" for "0"), on the 10 own names of the world and 2,250
pairs of an own name with another company's name:

| Limit | 1 letter | 2 letters | 3 letters | 4 letters | Others taken for ours |
|---|---|---|---|---|---|
| 0.70 | 100% | 100% | 100% | 100% | 1 |
| **0.80** | 100% | 100% | 100% | 87% | **0** |
| 0.90 | 100% | 82% | 29% | 3% | 0 |

Neither mistake can answer "same". Our own name misread beyond the limit makes a utility bill's customer number "in another
name": a person's look, or a false hold if the supplier has another account on file. A stranger's name that is this close
to ours is not taken, and the person reads that no account was read. Unit tests misread one, two and three letters of three
own names in every combination.

**A supplier whose name is close to our own** (we are "Sampel Maju Utama", the supplier is "Sampel Maju Utara"):

| The bill prints | The number |
|---|---|
| The supplier's full name, exactly | The supplier's account, compared as usual. It can be "same" |
| Our name | Not taken |
| A misreading as near to our name as to the supplier's | Not taken: a person looks |
| A misreading nearer to the supplier's name | Taken and marked: never "same" |
| A short form that fits both ("ABC" for "ABC Trading" and "ABC Sdn Bhd") | Not taken: a person looks |

So only the supplier's name, read exactly, can lead to "same". Refusing that too would send every bill of such a supplier to
a person.

## 6. The measure

Without a model. The merged version and this one were given the same OCR rows, with the names from the labels.

| Documents | | Right | Right number, name not matched | None found | Wrong |
|---|---|---|---|---|---|
| Hold-out: 40 bills of co7 to co10 | FIXES-18E | 30 | - | 10 | 0 |
| | This change | 30 | 1 | 9 | **0** |
| 22 UAT upload bills (used for the design) | FIXES-18E | 18 | - | 4 | 0 |
| | This change | 18 | 3 | 1 | **0** |
| 60 generated documents that label no payee account | both | - | - | 60 | **0** |

"Name not matched" is the supplier's name read with errors. It goes to a person, now with the account shown.

Constructed rows, because no document has them. Three layouts were added to each of the 60 documents, 180 cases a line:

| The account's name | FIXES-18E | This change |
|---|---|---|
| Our own | not taken | not taken |
| Our own, misread ("Our Cornpany Sdn 8hd") | not taken | not taken |
| A stranger's | **not taken** | **taken and marked, 180 of 180** |

The name and the number were also changed together in the rows of the world and UAT bills. FIXES-18E found none of them. This
change takes and marks all 52 of the bills whose account it finds at all.

These are synthetic layouts from one generator, and say nothing about real suppliers' bills.

    python scripts/payee_account_reading.py --generated ai/synthetic/output/holdout --read
    python scripts/payee_account_reading.py --companies co7 co8 co9 co10 --per-company 10

## 7. Left open

- **The name is not stored,** only that it was another name. A later bill cannot be told "the same other name as last time".
- **When the OCR file is gone,** an account that a field holds is compared by its number alone.
- **A payment block with no name, or with a name label the search does not know** ("Beneficiary", "Pay to"), is judged by its
  number alone, as before.
- The frontend shows `notes` with FIXES F2.

## 8. How it was checked

On a disposable PostgreSQL 16 on this computer. The new tests failed before the change.

- Passed: payee accounts and the hold, the known-supplier lane, the world load and its staged bills, reversed-bill payment,
  receipt review, agent scenarios, fraud inbox, bill preparation, the agent attack set and the agent races.
- **One bill from upload to approval**, in `tests/integration/test_payee_accounts_world_postgres.py`: the staged bill
  `co5-case-bill-01` is drawn with the new account in the name "Someone Else" and uploaded through the route. The real reader
  reads the picture, with a stand-in for the text model that gives no account. The bill is "changed" and held, and shows the
  name. An accountant submits it, and the administrator's approval is refused with `PAYEE_ACCOUNT_HELD`. After a recorded
  call it can be approved, and the account is stored as one in another name. PR 190's code fails this test.
- Unit tests: 10 tests in `tests/unit/security` fail on this computer, with and without the change.
- Not tested: the full suite (left to CI). The measure used the names from the labels, so a supplier's name that the reader
  gets wrong is not in it.
