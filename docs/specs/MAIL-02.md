# MAIL-02 · Email intake: checks and filing

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 9.2)

**MAIL-02 · Email intake: checks and filing** (M, risk: high; **new after approval**)
- Goal and tier: turn an email into documents in the right company's inbox, or hold it for a person (5.15).
  Moves no tier. The risk is high because email is untrusted input.
- Touches: new `services/intake/` (`message.py`, `checks.py`, `filing.py`, `folder_source.py`);
  `services/routes/documents/routes.py` (the body of `upload_document` moves into a function that takes an
  actor; no behaviour change); one new migration and the schema file (`inbound_messages`,
  `inbound_attachments`, `intake_addresses`, which also holds the company's intake mode, and `email` added to
  the values `documents.source_channel` allows); new `services/agents/actions/intake.py` (`intake.release`,
  `intake.reject`, `intake.set_mode`); new `scripts/mail/ingest_folder.py`; new `docs/MAIL_INTAKE.md`; new
  `tests/unit/intake/` and `tests/integration/test_mail_intake_postgres.py`.
- Needs: AG-03 (the Intake agent's identity), AG-04 (a held message is a stored proposal) and AG-06 (the
  order on the documents route file). Alone on the schema file.
- Done when: the checks in 5.15 are one pure function over a parsed message and the company's intake mode,
  with a test for each row of the table in each mode; the mode is `staff_only` for every company until a
  local admin of that company changes it, and each change is an action written to the agent log (decided,
  5.15); a trusted message's attachments are filed through the same function as an upload, with
  `source_channel` set to `email`, the sending user as owner when the sender is one of the company's users
  and the Intake agent otherwise, and the document type detected by reading; a held message files nothing
  and appears as a proposal that an accountant or local admin of that company can release or reject, logged
  under their name; the body is stored as shortened plain text and reaches no model; links are never
  followed; the folder reader processes a directory of `.eml` files, is a dry run by default, takes the
  sender-check result from the label beside each file and refuses to run on a production host; the upload
  route behaves exactly as before; with `AGENTS=off` or `MAIL_INTAKE=off` nothing is read.
- Measure: existing upload tests pass unchanged. On DATA-06's emails every outcome equals its label; until
  those exist, on hand-made messages covering each row of the checks table.

The coordinator's brief (round 11) added these points:
- risk is high because email is untrusted input; DATA-06's emails are the test bed;
- the checks are driven from DATA-06's labels, with right and wrong counts reported;
- the body reaches no model, links are never followed and no remote content is fetched; tests for HTML bodies,
  hidden instructions in the body and malicious attachment names (path traversal, double extensions);
- the folder reader sends nothing and connects to no mailbox: no IMAP or SMTP anywhere;
- the migration is additive and safe on the live database; widening the `source_channel` CHECK must not lock or
  rewrite the documents table for long, so it uses `lock_timeout`;
- take the conservative option each time; synthetic data only.

## Scope

| File | What it is |
|---|---|
| `services/intake/__init__.py` | The package, and `enabled()`: both `AGENTS` and `MAIL_INTAKE` on |
| `services/intake/message.py` | Parses one email into what the checks read: one From address, recipients, shortened plain-text body, attachments with cleaned names and their hashes |
| `services/intake/checks.py` | The checks of 5.15: one pure function `check(message, company, limits, intake_address)` |
| `services/intake/filing.py` | Reads a company's facts, records the message, files trusted attachments through the upload function, turns a held message into a proposal of the Intake agent, releases or rejects it, and a person's own intake actions (`act`, `set_mode`, `reject`) |
| `services/intake/folder_source.py` | A folder of `.eml` files and the label beside each one; the synthetic world's company facts for DATA-06's set |
| `services/agents/actions/intake.py` | `intake.release` (draft), `intake.reject` (status), `intake.set_mode` (config) |
| `services/routes/documents/routes.py` | The body of `upload_document` is now `receive_upload(actor, data, ...)`; the route calls it |
| `database/migrations/20261222_mail_intake.sql` and the schema file | The three tables and the widened CHECK |
| `scripts/mail/ingest_folder.py` | The folder reader |
| `docs/MAIL_INTAKE.md` | How intake works and how to run the reader |
| `tests/unit/intake/` (4 files, 155 tests) | The checks, the parser, DATA-06's measure, the switches and refusals |
| `tests/integration/test_mail_intake_postgres.py` (13 tests) | Filing, owners, held messages, cross-company refusal, the mode and the migration |
| `docs/specs/MAIL-02.md` | This file |

Nothing outside the list changed. No new dependency (the parser is the standard library's `email`).

## How it works

`docs/MAIL_INTAKE.md` has the full description, the table of checks and the commands. In short:

1. **Parse** (`message.parse`). The parser uses the standard library with `policy=default`. A message has one sender
   only when it has exactly one From header holding one address, and the display name is never read. The body is
   text/plain if there is one, otherwise HTML turned into text without scripts, styles or head, cleaned of control and
   direction characters and shortened to 2,000 characters. A forwarded message is one part and is not opened.
   Attachment names are cleaned (`safe_filename`). A message without a Message-ID gets one made from its bytes.
2. **Check** (`checks.check`). Rows 1 to 6, in DATA-06's order (address, sender genuine, sender allowed, message
   repeat, per attachment, caps). It is a pure function: no database, no clock, no network. `filing.company_facts`
   reads the facts it needs, limited to what this message could match.
3. **File** (`filing.receive`). A `filed` attachment goes through `receive_upload(owner, ..., source_channel='email',
   db=db)` with kind `auto`, in the same transaction as the message rows. The upload's own refusals become the
   attachment's outcome: 409 is `duplicate`, 413 `too_large`, 422 `not_a_document`. Processing is started after the
   commit.
4. **Hold**. Nothing is filed. The files that are documents are kept in `inbound_attachments.content`, and the Intake
   agent proposes `intake.release`. An accountant or local admin approves it through the existing agent-actions
   route, or rejects it (`filing.reject`). Either decision is logged under their name.

## Decisions made while building

Each time the conservative option was taken.

- **The sender check is a fact from outside the message.** It is `pass`, `fail` or `none`, from the receiving
  service or the label. The message's own `Authentication-Results` header is never read. A value other than those
  three is refused by the parser, and treated as `none` by the folder reader.
- **A message id counts as read only once it passed the sender checks** (`checks.was_read`). Otherwise a forged
  copy held for its sender would stop the genuine one as a "duplicate". The database's unique index on
  `(tenant_id, message_id)` matches this rule: it covers filed and refused messages and cap holds only.
- **Only staff can own a filed document.** The owner is the sending user only when the sender checks passed, the
  sender is the company's active accountant or local admin, and (for a release) they still are. Anyone else's file
  belongs to the Intake agent, so the people who review it are the company's usual reviewers.
- **The mode row is made on first use**, never by backfill, always with `staff_only`. An unknown mode in a row is
  read as `staff_only`.
- **The proposal holds counts only.** Its evidence and plan carry the hold reason, the number of attachments and a
  hash of the stored parts. No address, subject, body or file name goes into the agent log, which is
  append-only and hash-chained.
- **A person's own intake actions** (`intake.set_mode`, and `intake.reject` after a rejection) are written to the
  agent log as an action with the person as actor and an `executed` event, in one transaction. A refusal leaves
  nothing behind. An agent can neither propose nor run them: the runner refuses an agent's config proposal, and
  each action refuses an agent actor itself. `intake.release` is taken only through the proposal, so a person's
  approval is always recorded.
- **A rejection made through the generic reject route** only adds an event to the proposal. `filing.settle` records
  it on the message (and drops the held files) at the company's next email. `filing.reject` does both at once.
- **Release refuses while intake is off.** With `AGENTS` or `MAIL_INTAKE` off, a held message's files are not read
  either.
- **The day for the daily cap is the receive date in Asia/Kuala_Lumpur.**
- **An unknown address keeps nothing** but a hash of the Message-ID, the size, the sender-check result and the time.
- **`receive_upload` with a caller's transaction** writes in a savepoint and does not start processing. Without one
  (the route) it behaves exactly as before.

## The migration: `database/migrations/20261222_mail_intake.sql`

- It is additive: three new tables (`CREATE TABLE IF NOT EXISTS`), their indexes (`IF NOT EXISTS`), and one widened
  CHECK. No existing column, row or index changes.
- **The `source_channel` CHECK.** The migration sets `SET LOCAL lock_timeout = '5s'`, drops every CHECK on
  `documents.source_channel` whatever its name, and adds
  `documents_source_channel_check CHECK (source_channel IN ('upload', 'camera', 'email')) NOT VALID`.
  - Dropping and adding a NOT VALID CHECK takes a short ACCESS EXCLUSIVE lock and does not scan or rewrite the
    table: the new rule applies to new and changed rows only.
  - If the lock is not granted within 5 s, the migration fails and nothing changes (it is one transaction), so it
    never queues behind a long transaction and blocks the documents table.
  - Every existing row already holds `upload` or `camera`, so a later `ALTER TABLE documents VALIDATE CONSTRAINT
    documents_source_channel_check` would pass. That takes a SHARE UPDATE EXCLUSIVE lock, which does not block
    reads or writes. It is not run here (a follow-up for Jonathan).
- It runs twice safely, as `database/schema_compatibility.py` needs. The schema file holds the same text.

## How it was checked

All data is synthetic: DATA-06's world emails on reserved test domains and hand-made messages on `*.test`. Tests use
a throwaway PostgreSQL 16 in Docker on this machine (`127.0.0.1:5545`).

### Measure 1: DATA-06's emails, every outcome equals its label

DATA-06's `uat` set has 28 messages and 33 attachments in 6 companies. The folder reader's world dry run reads the
files, their sender-check labels and the world's own company facts (DATA-02's people, DATA-05's suppliers). The
expected outcomes are read only by the scorer:

```text
> $env:AGENTS="on"; $env:MAIL_INTAKE="on"; $env:APP_ENV="development"
> python scripts/mail/ingest_folder.py ai/synthetic/output/world_mail/uat --facts world
Dry run, mode staff_only, 28 file(s):
  ...
  duplicate 2, filed 9, held 14, refused 3
  attachments: 33 right, 0 wrong
  messages: 28 right, 0 wrong
Dry run, mode staff_and_known_suppliers, 28 file(s):
  ...
  duplicate 2, filed 15, held 8, refused 3
  attachments: 33 right, 0 wrong
  messages: 28 right, 0 wrong
```

| Mode | Attachments right / wrong | Messages right / wrong | Attachment outcomes |
|---|---|---|---|
| `staff_only` | 33 / 0 | 28 / 0 | filed 11, held 14, refused 4, duplicate 2, skipped 2 |
| `staff_and_known_suppliers` | 33 / 0 | 28 / 0 | filed 17, held 8, refused 4, duplicate 2, skipped 2 |

This was run on the set drawn with DATA-05's real renderer (`ai/synthetic/output/world_mail/uat`, git-ignored). The
same counts come from the fast stand-in set in `tests/unit/intake/test_intake_data06.py`. DATA-06's set has no
message that reaches a cap, so the two caps are covered by hand-made tests (rows 6 below, and the daily-cap test
against PostgreSQL).

### Measure 2: the existing upload tests pass unchanged

The upload tests were run unchanged on both sides, origin/features `69ee178` and this branch, each side on its own
fresh database (`APP_ENV=test`). The files were `test_upload_kind_auto_postgres`, `test_upload_kind_auto`,
`test_upload_workflow`, `test_mutation_guards`, `test_idempotency_postgres`, `test_choose_document_kind_postgres`,
`test_company_isolation_postgres`, `test_set_aside_postgres`, `test_audit_fixes_postgres`,
`test_g7_bug_sweep_postgres`, `test_planm_sales_postgres`, `test_company_packs_postgres` and
`tests/unit/security/test_api_hardening.py`.

Each side also had its own migrated loopback app database (`DATABASE_URL`, distinct from `TEST_DATABASE_URL`).

| Side | Passed | Failed | Failing test names |
|---|---|---|---|
| origin/features `69ee178` | 127 | 23 | 20 in `test_mutation_guards.py`, 3 in `test_upload_workflow.py` |
| this branch | 127 | 23 | the same 23 names |

The failing names are identical on both sides. Those two files run on a SQLite stand-in that fails on this machine
(`UNIQUE constraint failed: pending_jobs.id`, and a schema-compatibility check that expects PostgreSQL). Every upload
test against PostgreSQL passes on both sides, including all of `test_upload_kind_auto_postgres.py`. No test file was
changed.

Without an app database (only `TEST_DATABASE_URL`), the two sides also match: 104 passed and the same 46 names
failed, the extra 23 because `DATABASE_URL` was not set.

### The checks table, one test per row in each mode (`tests/unit/intake/test_intake_checks.py`, 95 tests)

Every row runs in both modes:
- row 1: another code, no tag, another domain or mailbox, two companies, not a code;
- row 2: `fail` and `none` for staff, a supplier and a stranger;
- row 3: staff, supplier, stranger and no sender, with each mode's expected outcome; the display name ignored; an
  unknown mode read as the narrow one;
- row 4: archives, programs, `bill.pdf.exe`, a program named `.pdf`, no extension, spreadsheets and CSV, an empty
  file and a forwarded message are refused; PDF, PNG, JPEG and TIFF are filed; a refused part does not stop the
  others; layout images are skipped, a large inline image is read, and a small attached image is a document; a
  message over the cap, and a file over the upload limit, are refused;
- row 5: a seen Message-ID, a known file, the same file twice in one message, and the order against the sender
  check;
- row 6: 11 attachments, and the 20-a-day cap.

There are also tests for the order of the rows, for the purity of the function (no socket, no file) and for the
default mode.

### Untrusted input (`tests/unit/intake/test_intake_message.py`, 29 tests)

- **HTML bodies:** scripts, styles, tracking pixels and links leave no markup and no URL behind, and no network
  call is made (sockets and `urlopen` fail the test).
- **Hidden instructions** in the plain text, in a `display:none` HTML block, or in a stranger's mail claiming to be
  staff change no decision.
- **Control and direction characters** are removed. A forged `Authentication-Results` header is ignored. Two From
  addresses mean no sender. A display name that looks like a staff address is not the address.
- **Malicious attachment names:** path traversal with `../`, `..\`, absolute paths and drive letters, double
  extensions, a right-to-left override, NUL, `..`, Windows-reserved characters, full-width letters, very long names
  and RFC 2231 encoded traversal.

### Switches, the folder reader and what intake never uses (`tests/unit/intake/test_intake_safety.py`, 27 tests)

- **Switches:** with `AGENTS` or `MAIL_INTAKE` off, the reader exits before reading any file, `receive` is refused
  before it touches the message or the database, and release is refused.
- **The reader** refuses a production host (`APP_ENV=production` or a misspelt value, or Render). It is a dry run
  unless `--apply` is given, and `--apply` with `--facts world` is refused. A database off this machine is refused
  before connecting. An unlabelled file is held. Only `.eml` files inside the folder are read, and a file far over
  the cap is not opened.
- **No mailbox, network or model:** no module of intake, the reader or the actions imports `imaplib`, `smtplib`,
  `poplib`, `socket`, `ssl`, `http.client`, `urllib.request`, `requests`, `httpx`, the model or assistant code, or
  the mail sender. The body is written only into `inbound_messages`, and the release plan reads no private field.

### Against PostgreSQL (`tests/integration/test_mail_intake_postgres.py`, 13 tests)

```text
> $env:TEST_DATABASE_URL = "postgresql://postgres:<throwaway>@127.0.0.1:5545/mail02_test"; $env:APP_ENV = "test"
> python -m pytest tests/integration/test_mail_intake_postgres.py -q -p no:cacheprovider
13 passed
```

- **The migration:** a fresh build from the schema file and every migration, then the MAIL-02 migration twice more,
  leaves one `source_channel` CHECK that allows `email`. Separately, an origin/features database upgraded with this
  branch's migrations (twice) applies `20261222_mail_intake.sql` once and leaves one NOT VALID CHECK.
- **The mode:** it is `staff_only` at first. An accountant and an agent are refused, and an agent cannot even propose
  the change. An unknown mode is refused. A local admin's two changes are two `intake.set_mode` actions with
  `executed` events under their name. The other company is unchanged.
- **Filing:** a staff email files two documents with `source_channel='email'`, owned by the sender, queued, with a
  `DOC_` code (type left to reading). No bytes are kept in the intake tables. In the wider mode, a supplier's email
  is owned by the Intake agent, and a failed sender check is still held.
- **Repeats and addresses:** the same Message-ID twice is a duplicate. An unknown address keeps no sender, subject,
  body or attachment. Company A's accountant writing to company B is a stranger to B. A copy held for its sender
  can arrive again.
- **Held messages:** nothing is filed, and the Intake agent's proposal holds no private text. An accountant's
  approval through `/api/agents/actions/{id}/approve` files the document (owned by the agent for a stranger's file),
  and the events are `approved` and `executed`, both under the accountant's name. A second approval is idempotent.
  A local admin's rejection files nothing, drops the files and logs `intake.reject` under their name, and a later
  approval is refused. A rejection through the generic route is settled at the next message. A daily-cap hold
  released by an admin is owned by the sending accountant.
- **Cross-company:** company B's admin gets 404 `AGENT_ACTION_NOT_FOUND`, with a request ID matching the header, on
  approve, reject and read. They also get `INTAKE_MESSAGE_NOT_FOUND` from `filing.reject`, and a refusal from
  `filing.act`. Nothing is logged for them, and an agent cannot approve.

### Lint and types

- `ruff check` passes on every new file. `services/routes/documents/routes.py` has the same 28 findings as on
  origin/features, none of them new.
- `mypy --explicit-package-bases --ignore-missing-imports` reports no error in the new files. `routes.py` keeps its
  three errors from before, at shifted lines.

### The full suite

Both sides were run the same way, one after the other, each on its own scratch database: `pytest tests -q -p no:cacheprovider --ignore=tests/acceptance --ignore=tests/live`, with `TEST_DATABASE_URL` on a fresh loopback database, no `DATABASE_URL` and no `.env`.

| Side | Passed | Failed | Errors | Distinct failing names |
|---|---|---|---|---|
| origin/features `69ee178` | 4137 | 142 | 0 | 113 |
| this branch `f2e5c53` | 4298 | 143 | 8 | 122 |

The branch shows 9 names that origin/features does not. None comes from this change:
- **8 errors in `test_backup_restore_postgres.py`** happen at setup: `gpg-agent` cannot start. The test's `GNUPGHOME` lies
  under the checkout, and this worktree's path makes the agent's socket path 146 characters long, past the Unix socket
  limit (about 108). The base checkout's path gives 106. Run again on this branch with a short `--basetemp`, the
  file gives 8 passed and 2 skipped, the same as origin/features.
- **`test_document_actions_postgres.py::test_approve_and_post_is_one_transaction`** failed to connect during the full
  run: `Address already in use (10048)`, Windows running out of local ports. Run again alone on this branch, the file
  passes (14 passed).

Every other failing name is the same on both sides. The 168 new MAIL-02 tests pass in the full run.

## What was not tested

- No real mailbox, receiving service or SPF/DKIM/DMARC check. There is none in this package. The sender-check result
  is an input, and the only source is a folder.
- No real email or client document (ADR 0005).
- The `--apply` path of the folder reader was not run end to end against a database. `filing.receive`, which it
  calls once per message, is covered by the PostgreSQL tests. The jobs it dispatches after each commit use the
  route's own call.
- The OCR memory peak on the small hosting profile was not measured. Intake reads no document itself, and the
  filed documents go through the usual reading.
- No screen: there is no route or page for the intake mode, the held list or rejection. See the follow-ups.
- The migration was not run against the live database, and nothing was deployed.

## Follow-ups (not in this diff)

- **Routes and screens.** A local admin's mode switch (`intake.set_mode`), a held-message list with sender, subject
  and body for the person deciding, and a reject button that calls `filing.reject`. A route file was not in Touches.
  Today release and rejection go through `/api/agents/actions`, and the mode through `filing.act`.
- **SEC-05** should alert on `intake.set_mode`. The plan already lists "the intake mode switched".
- **`VALIDATE CONSTRAINT documents_source_channel_check`** on the live database, at a quiet time (see above).
- **A receiving service** (a provider's inbound webhook) that supplies the sender-check result, as MAIL-03 or
  similar.
- **Held files kept in the database** (`inbound_attachments.content`) count against the database size: at most 10
  files of 20 MB each per held message. A retention rule (drop after N days undecided) would bound it.
- **A file written to storage before a later rollback** of the caller's transaction stays in storage, unreferenced.
  The route has the same window today between its storage write and its commit.
