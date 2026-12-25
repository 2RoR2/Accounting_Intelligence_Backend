# The synthetic world in a database (`seed-world`)

Everything here is SAMPLE data: invented companies, people, suppliers, bank accounts and documents (ADR 0005).
DATA-01 to DATA-04 build the world in `ai/synthetic/world/`. DATA-05 loads it into a database through the
application. The package text and the decisions behind it are in `docs/specs/DATA-05.md`.

## Sizes

| Size | Companies | Months of history | Upload month |
|---|---|---|---|
| `demo` | co1, co3, co10 | June 2026 | July 2026 |
| `uat` | co1 to co5, co10 | June to August 2026 | September 2026 |
| `full` | co1 to co10 | June to November 2026 | December 2026 |

co10 is the accounting firm. When it is in the size, its staff also hold an accountant login in each client
company.

## Commands

Run these from the repository root, with the venv (`AGENTS.md`):

```powershell
# the plan: what would be loaded, and whether this database may be used. Opens no database, writes no file
.venv\Scripts\python services\admin\manage.py seed-world --size demo

# load every company of the size into the local database
.venv\Scripts\python services\admin\manage.py seed-world --size demo --apply

# one company only
.venv\Scripts\python services\admin\manage.py seed-world --size uat --company co3 --apply

# return one company to its start: deletes its books, Inbox, bank imports and agent rows, keeps its users
.venv\Scripts\python services\admin\manage.py seed-world --size uat --company co3 --reset --apply
```

Other options:
- `--roster PATH` (or `WORLD_ROSTER_FILE`);
- `--out DIR` for the upload set (default `ai/synthetic/output/world/<size>`, which git ignores);
- `--seed N`;
- `--prompt-password`.

A load refuses a company that already has books. To load such a company again, use `--reset`.

## Which database

A database is **local** when all three of these hold:
- `APP_ENV=development`;
- every address libpq would use is this machine;
- `S3_BUCKET` is empty.

The command uses only a local database unless told otherwise. It refuses any other database unless both
`--allow-remote` and `--database <name>` are given, where the name is the database in `DATABASE_URL`, typed
out. It also refuses an address override: `host=` or `dbname=` in the URL, or `PGHOST`, `PGHOSTADDR`,
`PGSERVICE` or `PGDATABASE`.

**Loading a hosted database (staging, Render, Neon) is Jonathan's decision each time.** Never point the
command at the shared database to try it.

## Addresses and the roster

Every slot gets an address from `ai.synthetic.world.people.address_for`. That covers every sign-in slot
(`co3-admin-1`, `co3-acct-2`, `co3-firm-3`) and every supplier and customer slot (`co3-sup-012`,
`co3-cus-004`).

- **With a roster**, the slot becomes a plus-address on one of the team's inboxes: `alice+co3-admin-1@...`.
  When a person has logins in several companies, they all land in the same inbox.

  The roster is a JSON file kept **outside the repository**:

  ```json
  {"inboxes": ["alice@your-mail.example", "budi@your-mail.example"]}
  ```

  Pass it with `--roster PATH` or `WORLD_ROSTER_FILE`. The command refuses a roster path inside the
  repository. The one exception is the example, `docs/demo/world_roster.example.json`, which holds reserved
  domains only. Error messages never print an address.
- **Without a roster**, every slot is `<slot>@world.test`, a reserved test domain that never receives mail.

The history's documents are owned by one fixture user per company, `coN-uploader-1@world.test`. That user is
disabled and has no password. The documents are assigned in turn to the company's accountants, so each of them
has an Inbox.

Locally, each new login gets a generated password, printed once, or one you choose with `--prompt-password`.
On a remote database logins get no password.

The seed sends no email. It creates users directly, and the load counts and refuses every network request (see
below).

## What is loaded, and how

For each company, the command calls `main.app` through `TestClient`, signed in as the company's own logins:

1. **Set-up:**
   - accounting periods for the history and the upload month;
   - the chart of accounts, through the CSV import;
   - the bank account;
   - every supplier and customer, through `/api/erp/contacts`.
2. **History documents.** Every supplier bill and receipt of the history goes through these steps:
   - it is drawn in its DATA-03 style;
   - it is stored as an **already-read** document: printed values, no extraction job, no model call;
   - it is validated;
   - its accountant reviews it, an admin approves it, and it is turned into a record.

   Some findings may be settled by a person: an amount outside the supplier's usual range, or an unread tax
   status. The seed settles those with a note, as an accountant does on the review page. Any other finding
   stops the load.
3. **The books.** Each DATA-02 entry is recorded the way a company records it, so the books agree with the open
   documents (`docs/specs/FIXES-18F1.md`, section 4):
   - the opening balances go through the opening-balances import;
   - a sales invoice is a typed invoice. A retention the customer keeps (co3) moves to account 1105 through a
     credit note on the invoice;
   - a customer's payment is a receipt, and a supplier payment is a payment voucher. Each settles what it pays;
   - every other entry is a journal through `POST /api/ledger/journals` with its own lines. A bill or receipt
     journal carries the document's id.

   **Some supplier payments of the last month are not recorded**, so testers have bank lines to match: a payment
   of one whole bill whose bank line prints the bill's number. The bill stays owed. In `uat` these are co2 6,
   co4 2, co5 4 and co10 2; co1 and co3 have none.
4. **Bank statements.** DATA-04's statement for each history month goes through the bank import and is
   confirmed. The import is the file import with the layout's mapping, or JSON rows for the DR/CR layout. In the
   closed months, each receipt and payment line is matched to its receipt or voucher. The last month's lines are
   left open: matching them is the work the accountants and the bank lane do.
5. **Closing.** Every history month except the last is closed.
6. **The check.** The trial balance from `/api/ledger/trial-balance` is compared with the label, account by
   account. A difference fails the command.

During the load, two things are counted:
- every `urllib` request, which is the route of every model provider and mail API. It is always refused;
- every Python socket connection that leaves this machine. It is refused on a local database, and allowed on a
  remote one (object storage may need it).

The command prints both counts. On a local database both must be zero; on any database a request fails the
run.

## The upload set

The command writes the upload set to `--out` before the load. Nothing in it is loaded.

- `cases/` holds DATA-04's statements, `world_truth.json` (all labels), `cases.json` and `story.json`.
- `upload/<code>/` holds the documents for people to upload, one file per document:
  - each document is `<item>-SAMPLE.pdf` or `<item>-SAMPLE.jpg`;
  - `labels.json` says what each document should become;
  - `trial_balance_label.json` holds the label the load is checked against.

The documents for each company are of two kinds:
- DATA-04's staged cases for the company;
- up to three ordinary bills from the last history month that are still unpaid and touch no case.

The second kind are held back from the history so that every company has something ordinary to upload. The
ledger and its label leave them out, as they leave out the supplier payments nobody recorded.

## Measured

Each size was loaded into an empty local database on a laptop (Windows 11, PostgreSQL 16 in Docker). Details
are in `docs/specs/DATA-05.md`.

| Size | Companies | Inbox documents | Journals | Statement lines | Load time | Model calls |
|---|---|---|---|---|---|---|
| `demo` | 3 | 48 | 115 | 37 | 2 minutes | 0 |
| `uat` | 6 | 278 | 843 | 351 | 11 minutes | 0 |
| `full` | 10 | 944 | 2,963 | 1,259 | 27 minutes | 0 |

The `uat` journals are counted after FIXES-18F1; the other figures were measured before it. Every company's trial balance equalled its label. A reset of one demo company takes about 30 seconds.

## The demo company with saved reads

The history above is stored as already read, with no page evidence, so none of it can show as "fully verified".
`ai/synthetic/demo_reads/` holds twelve more documents for `co1`: five bills and seven receipts dated July 2026,
from suppliers it already pays. The reader reads them once, the readings are saved in the folder, and a second
command loads them without a model.

**The bundle holds no captured readings yet.** `manifest.json` says so (`"captured": 0`), and the load refuses it
until somebody has run the capture.

```powershell
# what the capture would read, and with which model. Calls no model
.venv\Scripts\python services\admin\manage.py save-demo-reads

# the capture. CALLS THE CONFIGURED MODEL, one request per document. A person runs it once
.venv\Scripts\python services\admin\manage.py save-demo-reads --apply

# what would be loaded, and whether this database may be used
.venv\Scripts\python services\admin\manage.py load-demo-reads

# load the saved readings into co1 of the demo size: no model call and no extraction job
.venv\Scripts\python services\admin\manage.py seed-world --size demo --company co1 --apply
.venv\Scripts\python services\admin\manage.py load-demo-reads --apply

# load them again: return co1 to its start first
.venv\Scripts\python services\admin\manage.py seed-world --size demo --company co1 --reset --apply
.venv\Scripts\python services\admin\manage.py load-demo-reads --apply
```

- **The capture** uses the app's own reader and settings (`AI_EXTRACTION`, `AI_PREFILL`, `AI_PROVIDERS` and the
  provider's key). It opens no database. It keeps a reading only if every required field is verified on the page and
  equals what the page prints; otherwise the manifest says why. Run it again to read only the documents still
  missing, or name one with `--only co1-demo-03`.
- **The load** puts every reading in as a new Inbox document marked as replay evidence, so it never counts towards an
  agent's track record. All documents go in together, and only if each one shows as fully verified. It refuses a
  company that already holds them, a closed July 2026, and a bundle whose file hashes do not match.
- **Which database** works as above: anything but a local one needs `--allow-remote` and `--database <name>`, and
  Jonathan's decision.
- `save-demo-reads --sources` draws the documents again. It refuses if that would discard captured readings.
