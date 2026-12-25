# DATA-05 · The `seed-world` command and roster

## The package (from `docs/plan/agentic_ai_brainstorm.md`, revision 3)

- Touches: new `services/admin/world_seed.py`; `services/admin/manage.py` (one new command); new
  `docs/demo/world_roster.example.json`; new `docs/WORLD_DATA.md`.
- Needs: DATA-02 and DATA-04; AG-03, so that a reset also clears agent rows. Applying it to a hosted database
  needs Jonathan's approval each time.
- Done when: `seed-world --size demo|uat|full` loads through the real application, the way
  `services/admin/company_seed.py` does; it is a dry run by default and refuses a remote database without an
  explicit flag; `--reset --company` returns one company to its start; sign-in slots and supplier and
  customer contact slots are mapped to plus-addresses from a private roster of team inboxes, through
  DATA-02's function; the real roster is read from a path or an environment variable outside the
  repository and is never committed, the example file holds reserved-domain addresses only, and with no
  roster the slots map to a reserved test domain; other uploaders are fixture users on a reserved domain;
  the seed sends no email; bulk history is stored as already-read records, with no model call; a small
  labelled upload set per company is written out as files.
- Measure: after loading, each company's trial balance equals its label; the count of model calls is zero;
  the load time for each size is reported.

Tests (outside the Touches list, added the way every package adds its tests): `tests/unit/admin/test_world_seed.py`
and `tests/integration/test_world_seed_postgres.py`.

## What it does

`manage.py seed-world --size demo|uat|full` builds DATA-02's world for the size and DATA-04's case book on top
of it. For each company it does the following:

1. **Company and people.** It inserts a `tenants` row (the world's name and SSM number) and one `users` row
   per sign-in slot directly, as `company_seed.setup_company` does: no invitation, no sign-in code, no email.
   Each company has two admins and two or three accountants. When the accounting firm is in the size, its
   staff also get a slot in each client company. Each slot's address comes from
   `ai.synthetic.world.people.address_for(slot, roster, owner=person)`. One more user per company,
   `coN-uploader-1`, owns the history documents. It is a fixture on the reserved domain (`fixture_address`)
   and has no password.
2. **Set-up through the API.** It calls FastAPI's `TestClient` on `main.app`, signed in as the company's own
   logins, to create:
   - the accounting periods;
   - the chart of accounts, through the CSV import route;
   - the bank account;
   - every supplier and customer, through `/api/erp/contacts`, with the contact slot's roster address.
3. **History, already read.** Each supplier bill and receipt of the world's months goes through these steps:
   - it is rendered in its DATA-03 style;
   - it is stored as an already-read document with `company_seed.capture_document`: status `extracted`,
     printed values, validated, no extraction job and no model call;
   - its assigned accountant reviews it and an admin approves it, through the same routes as `company_seed`
     (a finding only a person may settle is settled first, decision 12);
   - it is turned into a record.
4. **The ledger.** Every DATA-02 entry, the opening balances included, is posted through
   `POST /api/ledger/journals` with the entry's own lines, except the bills held back for the upload set
   (decision 13).
   - A bill or receipt journal carries `sourceType='document'` and the document's id, so the app sees the
     record as posted. Every other journal is `manual`.
   - The period route closes every month except the last world month. That month and the upload month
     stay open.
5. **The bank.** DATA-04's statement for each world month is imported through `/api/bank/imports` and then
   confirmed. Most layouts use the file import with the layout's column mapping. The DR/CR layout uses the
   JSON rows import.
6. **The check.** The trial balance read back from `/api/ledger/trial-balance` must equal the label account by
   account: the closing balances of the entries the load posts (`CompanyBooks.balances()` without the
   held-back bills, written to `trial_balance_label.json`). If it does not, the command fails.

The command also writes the labelled upload set:
- `cases.write`: the statements, `world_truth.json`, `cases.json` and `story.json`;
- per company, `upload/<code>/`: DATA-04's staged documents and the held-back bills, rendered in their DATA-03
  style, and `labels.json` with those items' labels. DATA-04 prints no statement for the upload month, so
  there is none to write.

Nothing in the upload set is loaded.

## Decisions made while building

1. **Dry run by default, with no database at all.** Without `--apply` the command builds the world in
   memory and prints a plan for each company: the logins, contacts, documents, journals, statement lines
   and upload files it would write, and the result of the target check. It opens no connection and writes
   no file.
2. **A remote database needs two things.** A database is local when all three hold:
   - `APP_ENV=development`;
   - every address libpq would use is loopback (the same test as `company_seed.is_local`);
   - `S3_BUCKET` is empty.

   Any other database is refused unless `--allow-remote` is given **and** `--database NAME` names the
   database in `DATABASE_URL`. An address override is refused: `host=`, `hostaddr=`, `dbname=` or `service=` in the URL, or `PGHOST`, `PGHOSTADDR`, `PGSERVICE` or `PGDATABASE`.
   This is stricter than the package text asked (one flag), because a second, typed name is harder to give
   by accident. Applying the seed to a hosted database is still Jonathan's call each time. This package
   never did it.
3. **A second run refuses; it does not top up.** A company that already has periods or documents is
   refused, with a message that names `--reset`. The load posts with idempotency keys, but if a person has
   changed a company's history, topping it up would not return it to its label. Refusing is the
   conservative choice.
4. **Reset covers one company and keeps its people.** `--reset --company coN --apply` does three things:
   - it runs `knt_reset.wipe`, which since AG-03 also deletes the agent tables (`agent_runs`,
     `agent_actions`, `agent_action_events`, `agent_jobs`, `agent_review_batches`, `agent_lane_state`,
     `agent_supplier_levels`, `autonomy_policies`);
   - it deletes the company's stored files;
   - it loads the company again.

   Users stay, so the team's sign-ins survive a reset. A reset needs the same target check as a load.
5. **Sales stay in the ledger.** (Changed by FIXES-18F1, section 4: sales, receipts and supplier payments are
   now the product's own documents, and a retention is a credit note.) The company's own sales invoices and customer credit notes are posted as
   journals, not as typed ERP documents. A developer's retention (co3) puts part of an invoice on 1105, and
   a typed invoice cannot express that without printing a different total. Typed sales are a follow-up.
6. **The seed matches no bank lines.** (Changed by FIXES-18F1, section 4: in the closed months it matches receipt
   and payment lines to their documents. The last month is left open.) The statements are imported and confirmed, so the app makes its own
   proposals, but the seed decides no match. Matching is the work the bank lane and the accountants are
   measured on, and the DATA-04 labels hold the answers.
7. **Every journal is the world's own.** The seed does not post through the scanned-record route, because
   that route chooses its own lines (one expense account, its own tax account). Posting the world's own
   lines makes the trial balance equal the label by construction, so any difference is a defect in the
   load.
8. **Documents are spread over the accountants.** The company's accountant logins (firm staff included)
   take the history documents in turn, so every tester has an inbox. The uploader fixture owns them.
9. **Model calls are counted and blocked.** During the load the seed counts two things:
   - every `urllib` request, the path every model provider and the mail sender's HTTP providers use;
   - every Python socket connection. psycopg's libpq and the in-process `TestClient` open none.

   A request is always refused, so a model call or an email fails the run instead of happening. A
   connection off this machine is refused on a local database; on a remote one it is allowed and counted,
   because object storage may need it. The command prints both counts and fails if a request was made.
10. **Roster.** The roster is a JSON file, `{"inboxes": [...]}`, given by `--roster` or `WORLD_ROSTER_FILE`. A
    path inside the repository is refused unless it is the example file, which holds `example.com`
    addresses only. Errors never print an address.
11. **Passwords.** Locally, each new login gets a generated password, printed once, or one password chosen
    with `--prompt-password`. Remotely, logins get no password, as in `company_seed`. The uploader fixtures
    never get one.
12. **Findings a person may settle are settled, as history.** Some history documents trip a finding the
    review route refuses until a person settles it. The first was co1's fixed-price supplier, whose one
    varying bill exceeds the anomaly rule (EX-010) against only two earlier records. These documents were
    accepted at the time, so the assigned accountant settles the finding through
    `/api/documents/{id}/validation-review` with a note, as on the review page. That writes the reason to the
    audit log. Only `REVIEWABLE_RULES` (EX-010, TAX-STATUS) are settled this way. Any other blocking finding
    stops the load. The report counts the settled findings.
13. **Every company gets an upload set: bills held back from the history.** DATA-04 places its staged cases on
    some companies only (in `full`, none on co6 to co9). So each company also holds back up to three
    supplier bills from its last history month, chosen by these rules:
    - the bill is still unpaid;
    - no DATA-04 label or match names it;
    - no DATA-04 case is about its supplier;
    - at most one bill per supplier.

    Those bills are not loaded. Their journals are left out, and so is their payable. They are written to the
    upload set with a label saying they are ordinary bills to read and record. The label the trial balance is
    checked against is the ledger without them. Because they are unpaid, no statement line refers to them.

## How it was checked

Everything ran against a throwaway PostgreSQL 16 in Docker on `127.0.0.1:5544`, one fresh database per size,
on the laptop (Windows 11). The environment was `APP_ENV=development`, an empty `S3_BUCKET`, local document
storage, `AI_EXTRACTION=off` and `EMAIL_PROVIDER=capture`, with no `.env` in the checkout. Nothing touched Neon
or any hosted service.

**Each size, loaded into an empty database** (`manage.py migrate`, then
`manage.py seed-world --size <size> --apply`):

| Size | Companies | Inbox documents | Findings settled | Journals | Statement lines | Trial balance | Model calls | Load time |
|---|---|---|---|---|---|---|---|---|
| `demo` | 3 | 48 | 0 | 115 | 37 | equals the label, every company | 0 | 120.0 s |
| `uat` | 6 | 278 | 9 | 848 | 351 | equals the label, every company | 0 | 648.9 s |
| `full` | 10 | 944 | 32 | 2,963 | 1,259 | equals the label, every company | 0 | 1,639.9 s |

Each run ended with:

```
Model calls and other network requests during the load: 0; outside connections: 0.
```

Some other work shared the machine during the runs: a lint pass during `demo`, and the 1.5-minute Postgres
test during `uat`. `full` ran alone. The time goes on about 0.2 s per API call, mostly validation, so it
grows with the documents. The slowest companies were co1 (335 s) and co6 (292 s) in `full`.

**A second run is refused before anything is written** (`world_demo`, after the demo load):

```
seed-world --size demo --apply --out .../out-demo2
seed-world: co1 already has books in this database. Return it to its start with --reset --company co1 --apply. Nothing was done.
exit=2      (and .../out-demo2 does not exist)
```

**Reset of one company** (`world_demo`). One agent job and one paused lane were added to co3 first, then
`seed-world --size demo --company co3 --reset --apply` was run:

| co3 | agent_jobs | agent_lane_state | journals | documents | bank lines | users |
|---|---|---|---|---|---|---|
| before | 1 | 1 | 25 | 12 | 7 | 7 |
| after | 0 | 0 | 25 | 12 | 7 | 7, the same ids |

The reset printed `cleared co3: 12 Inbox documents, the books and the agent rows` and
`trial balance equals the label` (28.1 s). co1 and co10 were unchanged.

**Remote refusal**, with an `example.com` `DATABASE_URL` and `APP_ENV=production`. The command refuses
before it connects:
- no flags: exit 2, "This database is not on this machine. Loading the world into it needs Jonathan's
  approval, then both --allow-remote and --database <its name>. Nothing was done.";
- `--allow-remote` alone: exit 2, the same message;
- `--allow-remote --database other`: exit 2, "--database does not name the database in DATABASE_URL.";
- `--allow-remote --database accounting`: the dry run reports `Target: remote.` The command never ran
  `--apply` against it.

**Tests:**
- `tests/unit/admin/test_world_seed.py`: 38 passed. They cover the target rule, the roster, the plan, the
  dry run, the guard, the journal and document bodies, the held-back bills and the upload set.
- `tests/integration/test_world_seed_postgres.py`: 1 passed against the throwaway database. It loads co3
  with the example roster and checks the counts, the trial balance, the plus-addresses, the uploader fixture
  and the vendors. It then checks that a second run is refused and writes nothing, and that a reset clears
  agent rows and a tester's journal and keeps the same users.
- `ruff check` passes on `world_seed.py` and both test files. `mypy services/admin/world_seed.py
  --explicit-package-bases` passes.
- `manage.py` shows the same 4 ruff findings before and after this change (import order, `datetime.UTC`).
  They are untouched.

**Full suite**, run the same way on this branch and on a clean `origin/features` (8755f98), without `.env`,
`TEST_DATABASE_URL` or `DATABASE_URL`: `pytest tests -q -p no:cacheprovider --ignore=tests/acceptance
--ignore=tests/live`.
- Branch: 125 failed, 3,202 passed, 551 skipped. 96 distinct `FAILED` names.
- Base: 125 failed, 3,164 passed, 550 skipped. 96 distinct `FAILED` names.

One name differs each way:
- `tests/synthetic/test_sme_books.py::test_same_code_same_bytes[CDA]` failed on the branch with a
  `FileNotFoundError` under `.pytest-tmp`. The cause was the Postgres test running in the same checkout at
  the same time, which cleared that folder. It passes 3 of 3 runs alone. It touches nothing in this package.
- `tests/unit/review/test_risk_order.py::test_spot_check_is_stable_per_revision_and_about_one_in_twenty`
  failed on the base only.

So there is no new failing test name.

## Not tested

- Loading a hosted database. That is Jonathan's decision.
- Signing in to the app in a browser as a world login, and uploading the upload set through the web app.
- The OCR memory peak: the seed reads nothing, so no OCR ran.
- `--prompt-password` (interactive).

## Follow-ups

- Typed ERP sales invoices and credit notes for the world's sales (decision 5). Done by FIXES-18F1.
- Speed: `full` takes about 27 minutes, at about 0.2 s per API call. A bulk path would need its own
  package.
- DATA-04 prints no statement for the upload month, so the upload set has documents but no statement.
