# DATA-02 · Company profiles for the world

Package text from the agreed plan (section 9), then the decisions made while building it and how it was
checked.

## Package

**DATA-02 · Company profiles for the world** (M, risk: low; new in revision 3)

- Goal and tier: the ten companies of 5.14 as code. Moves no tier.
- Touches: new package `ai/synthetic/world/` (`profiles.py`, `books.py`, `people.py`);
  `ai/synthetic/sme_books.py` (register the new company codes in `books_for`).
- Needs: nothing. Parallel with DATA-01 and DATA-03.
- Done when: each company has a chart of accounts, suppliers, customers, role slots and a month-by-month
  story; the three sizes build from one seed and the same seed gives the same world; every name is invented,
  banks included. Changed on approval (4.9): every supplier, customer and sign-in contact carries a slot
  name, such as `co3-sup-012`, and no address; one function in `people.py` turns a slot into a plus-address
  from a roster of inboxes passed to it, or into an address on a reserved test domain when no roster is
  given; no real address appears in the repository.
- Measure: the `full` size contains no name from a block list of real companies and banks; each company's
  history balances.

## What was built

| File | What it does |
|---|---|
| `ai/synthetic/world/profiles.py` | The ten companies as data: kind, invented name, town, invented bank, statement layout, opening balances, payroll, the kinds of supplier and customer each has (amount band, printed tax, terms, how often, how the customer pays), six monthly headlines and the story features its row of 5.14 asks for. Also the invented banks, name pools, tax codes, the three sizes and `derive_seed` |
| `ai/synthetic/world/books.py` | `build_world(size, seed)` and `company_books(code, seed)`: contacts, documents, a balanced journal, bank-statement lines and a month-by-month story for each company. `python -m ai.synthetic.world.books --size full [--seed N] [--json FILE]` prints a summary and can write the whole world as JSON |
| `ai/synthetic/world/people.py` | `address_for(slot, roster=None, *, owner=None)`, `fixture_address`, `is_reserved`, and `logins_for`: two local admins and two or three accountants per company, plus the accounting firm's staff logins in its clients |
| `ai/synthetic/world/__init__.py` | The package's public names |
| `ai/synthetic/sme_books.py` | `world_books_for('co1')` to `world_books_for('co10')` return the world's books; `books_for` and `COMPANY_CODES` are unchanged |
| `tests/unit/ai/test_world_books.py` | Profiles, sizes, determinism, balance, the block list, no addresses, the fit with DATA-01, headlines against the books, `world_books_for` |
| `tests/unit/ai/test_world_people.py` | The slot-to-address function and the sign-in slots |
| `tests/unit/ai/fixtures/world_blocklist.txt` | 156 real banks operating in Malaysia, payment providers and well-known Malaysian companies |

The ten companies:

| Slot | Kind | Name (invented) | What it exercises (5.14) | How the books show it |
|---|---|---|---|---|
| co1 | Café | Teduhan Senja Kopitiam Sdn. Bhd. | Many small receipts; statement with no reference column; service tax | 138 cash receipts in six months; every bank line has `reference: None`; sales print service tax 6% |
| co2 | Retail shop | Kedai Runcit Bebaru Perupok Sdn. Bhd. | Sales tax; frequent supplier bills; cash deposits | 129 supplier bills, most printing sales tax 5% or 10%; takings banked the day after each counter summary |
| co3 | Construction contractor | Binaan Kedondong Gelam Sdn. Bhd. | Large progress bills; retention; partial payments | progress claims of RM 80,000 to 240,000; 10% retention held in account 1105; some customers pay half, then the rest |
| co4 | Professional services | Perunding Sepetir Merpauh PLT | Monthly retainers; overdue customers | seven retainers invoiced on the 1st; three stop paying from September, so their invoices are owed at the end |
| co5 | Clinic | Klinik Keluarga Tembusu Kasai Sdn. Bhd. | Regular monthly suppliers; special tax treatment | recurring medicine and service bills; medicines and patient fees print no SST, foreign patients' treatment prints 6% |
| co6 | Logistics | Angkutan Kelumpang Penarahan Sdn. Bhd. | Fuel and toll receipts; many-to-one payments | 162 fuel and toll receipts; shippers pay a month's trips in one transfer |
| co7 | E-commerce seller | Simpoh Kundang Online Sdn. Bhd. | Gateway payouts; bank charges; refunds as credit notes | weekly marketplace sales go through account 1115 and are paid out net of a 2.5% fee and of refunds, which are credit notes |
| co8 | Manufacturer | Kilang Keledang Bitis Sdn. Bhd. | Raw-material suppliers; a supplier whose bank details change | timber, hardware and lacquer bills; `co8-sup-001` prints a new bank account from September, announced on one bill |
| co9 | Trading company | Perdagangan Mempening Sesendok Sdn. Bhd. | Chinese and mixed-language documents | five suppliers print Chinese (`language: zh`), two mixed |
| co10 | Accounting firm | Akauntan Rumbia Kandis PLT | Its own books, plus staff with logins in clients | its three accountants each hold an accountant login in three of co1 to co9 |

The world from the default seed (`python -m ai.synthetic.world.books --size ...`):

| Size | Companies | Months | Contacts | Sign-in slots | Documents | Bank lines | Journal entries |
|---|---|---|---|---|---|---|---|
| demo | co1, co3, co10 | June 2026 | 67 | 16 | 81 | 33 | 121 |
| uat | co1 to co5, co10 | June to August | 136 | 31 | 460 | 348 | 858 |
| full | co1 to co10 | June to November | 217 | 53 | 1,605 | 1,255 | 2,985 |

The `full` world builds in about a third of a second.

## Decisions made while building

1. **Sizes are prefixes of one history.** Each company's six months come from one random stream seeded by
   `(seed, company)` (`derive_seed`, SHA-256, so it does not change between Python runs as `hash` would). A
   size keeps the first months of the companies it lists, so a company's June in `demo` is its June in `uat`
   and `full`, entry for entry. Every size starts in June 2026. `demo` is co1, co3 and co10 (a small, a large
   and the firm); `uat` is co1 to co5 and co10. co10 is in every size so the firm's staff logins exist in
   every size. The plan calls the counts a starting proposal; these are the ones settled.
2. **Contacts and sign-ins.** 217 supplier and customer contacts in `full` (5.14 suggests roughly 250) and
   53 sign-in slots (roughly 50). The contact count follows what each kind of business plausibly has; raising
   it is a change to `count` in a profile.
3. **Slot names.** Suppliers `coN-sup-NNN`, customers `coN-cus-NNN`, admins `coN-admin-N`, accountants
   `coN-acct-N`, the firm's staff in a client `coN-firm-K`. Every slot matches DATA-01's `SLOT_PATTERN`. A
   login carries `person`: its own slot, or for a firm login the staff member's `co10-acct-K`.
4. **The address function.** `address_for(slot, roster=None, *, owner=None)`:
   - no roster: `<slot>@world.test` (`.test` is reserved by RFC 6761);
   - a roster: a list of inboxes. They are trimmed, lower-cased, de-duplicated and sorted, so their order
     does not matter. The inbox is picked by rendezvous hashing: the one with the highest SHA-256 of
     `owner:inbox` (the owner is the slot when none is given). Adding or removing one inbox therefore moves
     only about 1 in N addresses, where `hash % N` would move almost all of them. The slot becomes the plus tag: `local+co3-sup-012@domain`. Passing `owner=login.person` puts all of a
     firm accountant's logins in one inbox, as 5.14's address table asks;
   - refused: a bad slot (checked with `fullmatch`, so a trailing newline is refused too), an empty roster (pass `None` for the reserved domain, so an empty file is noticed),
     an entry that is not a plain address (a leading, trailing or doubled dot before the `@`, or a domain
     label that starts or ends with `-`, is refused), an inbox that already has a plus tag, a string instead of a list, and a
     plus-address longer than the 64-character local part. Errors name the entry's position, never the address.
   Reading the roster from a file or an environment variable is DATA-05's work, so it is not here.
5. **"No address" means no email address.** No contact or login has an email field, and no string in the
   world contains `@`. Postal addresses are kept, because the documents DATA-03 renders print them; they are
   invented, on streets named `Jalan <tree> Contoh`, `Sampel`, `Teladan`, `Ujian` or `Rekaan` (Malay for
   example, sample, model, test and invented), in real towns. Registration, tax and SST numbers are invented
   with a `99` series. The registration number gives a contact's number two digits, so the build stops with
   an assertion if a company ever has 100 contacts of one role.
6. **Invented names.** Supplier and customer names pair two uncommon Malaysian tree names with a trade.
   Chinese-language suppliers use words meaning sample, example, test, simulated, model and virtual (for
   example `模拟`, simulated). The five banks are invented: Bank Contoh Berhad, Bank Sampel Malaysia Berhad,
   Bank Teladan Berhad, Bank Rekaan Islam Berhad and Perbankan Ujian Berhad. People's names pair common given
   and family names; no real person is meant.
7. **How the block list is checked.** Every string in the `full` world (keys and values of its JSON form) is
   folded to lower-case words; a blocked name matches when its words appear in a row. So `Public Bank` matches
   `PUBLIC  BANK berhad` but `Maybank` does not match `Maybank2u`. A test adds a real name to the world's text
   and checks that it is caught. A second test does not depend on the seed: it checks every entry of every
   name pool (`NAME_WORDS`, `CHINESE_WORDS`, `STREET_WORDS`, people's names, `BANKS`) and every profile's
   names and trades, so no seed can draw a blocked name. Review found `Kulim` (Kulim (Malaysia) Berhad) in
   the pool and in co6's name; it and three other tree names that are also real names (Pulai, Tampoi,
   Bintangor) were replaced, and `Kulim` is now on the list.
8. **The books.** Each company has an opening entry (bank, petty cash, fixed assets, share capital, retained
   earnings; when the opening assets are less than the share capital, as in co7, the difference is an
   accumulated loss, posted as a debit to retained earnings, because a journal line never carries a negative
   amount), then documents and their settlements: a supplier bill debits its expense and the printed tax to
   1140 and credits payables, and is paid by its due date; a receipt is paid from petty cash; a sales invoice
   debits receivables and credits income and the printed tax to 2030; customers pay by habit (on time, late,
   overdue, in two parts, less retention, several invoices at once, at the counter or through a gateway).
   Salaries and a bank charge go out every month. Each printed tax is net times the printed rate, rounded to
   the sen, decided once here; the application only receives it (ADR 0004).
9. **Bank and petty cash never go below zero.** After each month is planned, it is walked in date order. If
   petty cash would go below zero, cash is drawn from the bank on the 1st; if the bank would go below
   RM 2,000, the director advances money on the 1st (account 2050); cash above four times the float at month
   end is banked. The advances are story events (in `full`: co2 in October and November, co7 in November,
   co9 in August).
10. **Documents follow the calendar.** Each month is planned first and then issued in date order, so
    document ids and printed invoice numbers rise with the date. A credit note is dated the day after the
    sale it refunds, or the last day of the month if that is sooner, so it never crosses into the next month.
11. **Registration in `sme_books`.** `world_books_for('co3')` returns the world's `CompanyBooks` (all six
    months, default seed). The package text says to register the codes in `books_for`; the first version did,
    but the world's books have another shape than the team packs', so a caller such as `team_upload` would
    have met an `AttributeError` for a `co*` code instead of the clear `KeyError` it gets for an unknown
    company. On review the world got its own accessor, and `books_for` is back to exactly what it was on
    `features`. The world codes are not in `COMPANY_CODES`, and the `seed-company` commands do not offer them.
    DATA-05's `seed-world` loads the world.
12. **What belongs to later packages.** Only the features in 5.14's "What it exercises" column are in the
    books, plus a recurring bill about 30% above its band in co1, co6 and co9 (`price_rise`). The edge-case
    table of 5.14 with its labels is DATA-04, document styles are DATA-03, and emails are DATA-06.
13. **Fit with DATA-01.** Ids are DATA-01 slots (`co3-bill-0012`, `co3-bank-0040`); `BankLine.label()` is the
    `bank_line` object of a world truth label; `Document.item_kind` is DATA-01's item kind (credit notes have
    none yet). A test loads a bank line and its bill as a `WorldTruth` file.
14. **Headlines match the books.** Each month's headline states only what that month's books hold (a
    price rise, a director's advance, new bank details, customers who stop paying) or calendar context (a
    festival, or a quieter month that the seasonality makes quieter). A test checks that each of those four
    phrases appears in a headline exactly when the month's events record it. Review found headlines with no
    trace in the books (co7's payout day and bank charges, co9's "two suppliers", co4's early payer); all
    ten companies' headlines were rewritten.

## How it was checked

Pure Python; no database, no network. Windows, Python 3.13, from the repository root.

| Check | Command | Result |
|---|---|---|
| The package's tests | `pytest tests/unit/ai/test_world_books.py tests/unit/ai/test_world_people.py -q -p no:cacheprovider` | 58 passed |
| Its neighbours | `pytest tests/unit/ai tests/synthetic/test_sme_books.py -q -p no:cacheprovider` | 123 passed |
| Full suite, this branch | `pytest tests -q -p no:cacheprovider --ignore=tests/acceptance --ignore=tests/live`, no `TEST_DATABASE_URL`, no `.env` | 122 failed, 2827 passed, 482 skipped |
| Full suite, `origin/features` at 40a063d | the same command in a clean worktree | 121 failed, 2770 passed, 482 skipped |
| New failing test names | `comm` of the sorted `FAILED tests/...` names | one, `tests/unit/review/test_risk_order.py::test_spot_check_is_stable_per_revision_and_about_one_in_twenty`: it draws random `uuid4`s and fails about one run in eight (0.95^40); it passed three runs out of three alone, and this package touches nothing it uses. Otherwise none; the 58 extra passes are this package's tests |
| Lint | `ruff check ai/synthetic/world tests/unit/ai/test_world_books.py tests/unit/ai/test_world_people.py` | all checks passed |
| Lint, `sme_books.py` | `ruff check ai/synthetic/sme_books.py` | one I001 (import order), the same error as on `features` before this change |
| Types | `mypy ai/synthetic/world --ignore-missing-imports --explicit-package-bases` | no error in `ai/synthetic/world`; 4 in `ai/evaluation/dataset_contract.py` and `field_dictionary.py`, already there |

What the tests hold to (the Measure and Done-when lines):

- **Determinism:** two builds of each size from the same seed, with the cache emptied in between, give
  identical JSON; another seed gives another world. `demo` and `uat` are the first months of `full`.
- **Balance:** every entry, every company-month and every company's total has debits equal to credits; no
  posting carries a negative amount (co7's opening loss is a debit); the
  bank account's movement matches the sum of its statement lines; bank and petty cash never go below zero.
  In `full` (seed 20261218) co1's debits and credits are both RM 561,672.32; every company prints `balanced`.
- **Block list:** no blocked name in any string of `full`, banks included, nor in any name pool or profile
  whatever the seed; a planted real name is caught.
- **Addresses:** no `@` in the world; the package, its tests and this page hold no address outside the
  reserved domains; `address_for` gives `<slot>@world.test` without a roster and a plus-address with one,
  keeps a person's logins in one inbox, uses every inbox, moves only about 1 in 6 addresses when a sixth
  inbox joins five, and refuses bad slots (a trailing newline included) and malformed rosters without
  echoing them.
- **Story:** price rises, director's advances, new bank details and customers who stop paying appear in a
  month's headline exactly when that month's books record them.
- **Fit with DATA-01:** every slot matches `SLOT_PATTERN`; `BankLine.label()` and a bill load as a
  `WorldTruth`.

## Not tested

- Nothing is loaded into the application: that is DATA-05. The world's chart of accounts uses the same rows
  as the team packs, but no posting went through the real ledger.
- No document is rendered (DATA-03) and no statement is written in a bank layout (DATA-04).
- `address_for` was tried only with rosters on reserved test domains; no real inbox was used and no mail
  was sent.
- The block list holds 156 well-known names. A list cannot rule out a coincidence with a small real
  business; the name pools use uncommon tree names to make one unlikely.
- No app code or OCR path changed, so the OCR memory peak was not measured.

## Open questions

1. **The older team packs.** 5.14 says the world gives the four older demo companies invented banks as well.
   `sme_profiles.py` (TKK, EHB, CDA) still names real banks; changing it is outside this package's Touches
   list, so it is a follow-up for the planner.
2. **Cross-company books.** The firm (co10) invoices its own invented clients, not co1 to co9, and co1 to
   co9 have no bill from the firm. Linking them would make one company's sale another's bill; it is left out
   to keep the companies independent across sizes.
3. **Overdue invoices for the reminder lane.** DATA-01 counts reminder coverage over all labelled sales
   invoices (its open question 6). The books mark customers by habit; DATA-04 should label only overdue
   invoices for `reminder.friendly`.
4. **Postal addresses.** Kept and invented (decision 5). If "no address" was meant to include postal
   addresses, the field can be dropped from `Contact` without touching anything else.
5. **Tax treatment.** The printed rates follow the plan's figures (service tax 8% or 6%, sales tax 5% or
   10%) and a plausible choice per supplier. They are story choices, not tax advice.
6. **Files outside the Touches list.** The two test files, the block-list fixture and this page were added
   because the task asks for them.
