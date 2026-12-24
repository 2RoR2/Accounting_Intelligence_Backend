# Email intake (MAIL-02, MAIL-03)

Email intake turns an email into documents in the right company's Inbox, or holds it for a person (plan 5.15).
The checks and filing are in [docs/specs/MAIL-02.md](specs/MAIL-02.md), the mailbox reader in
[docs/specs/MAIL-03.md](specs/MAIL-03.md). Email is untrusted input: anyone can send one and write any header.

## Switches

Intake reads nothing unless both are on: `AGENTS` (the agent runtime) and `MAIL_INTAKE`. Each takes `on`, `true` or
`1`; anything else, or unset, is off. With either one off, the folder reader stops before it opens a file, the
mailbox job connects to nothing, receiving a message is refused, and a held message cannot be released. The mailbox
job also needs `MAIL_INTAKE_ADDRESS` and `MAIL_INTAKE_PASSWORD`; until both are set it does nothing.

| Setting | Default | What it does |
|---|---|---|
| `MAIL_INTAKE` | off | Second switch, next to `AGENTS` |
| `MAIL_INTAKE_ADDRESS` | `intake@intake.world.test` | The intake mailbox `local@domain`; a company's address is `local+CODE@domain` |
| `MAIL_INTAKE_PASSWORD` | unset | The mailbox's app password. A secret: only in the environment, never in a file or a log |
| `MAIL_INTAKE_MESSAGE_BYTES` | 10 MB | A bigger message is not read. From the mailbox it is held (`message_too_large`); from a folder its attachments are refused (`too_large`) |
| `MAIL_INTAKE_DAILY_DOCUMENTS` | 20 | Documents filed per company per day (Asia/Kuala_Lumpur); a message that would pass it is held |
| `MAIL_INTAKE_ATTACHMENTS_PER_MESSAGE` | 10 | A message with more attachments than this is held |

A file over 20 MB (the upload limit) is refused. Mail comes from the mailbox (below) or, on a laptop, from a folder
of `.eml` files. `services/intake/imap_source.py` is the only file of intake that uses a network. Intake never sends
mail.

## Each company's address and mode

`intake_addresses` holds one row per company: a random 16-character code (the plus-tag) and the **intake mode**.
The row is made with the mode `staff_only` the first time the company is used. Only a local admin of that company
changes it (`intake.set_mode`, taken through `services.intake.filing.act`), and each change is an action in the agent
log under their name. Going to a mode that accepts more senders needs a fresh authenticator code while
`FRESH_CODE_REQUIRED` is on, and is refused on any path that does not check for one, such as an approved proposal. The
company's other active local admins are told in the app when the mode changes. A local admin can also replace the code; mail to the old address is then `not_processed`. The
routes are in [the agents API](api/agents.md#email-intake-mail-03).

| Mode | Who may send documents |
|---|---|
| `staff_only` (default) | The company's active accountants and local admins, by their sign-in email |
| `staff_and_known_suppliers` | Those, and a supplier email on the company's supplier list |

The sender is the From address alone. The display name is never read, and a message with no From address, or more
than one, has no sender.

## What happens to a message

The checks are one pure function (`services.intake.checks.check`), run in this order. The first rule that applies
decides the whole message, except in row 5, which decides each attachment.

| Row | Check | Outcome |
|---|---|---|
| 1 | No recipient carries one company's plus-tag | `not_processed` (`unknown_address`); nothing of the message is kept but a hash of its id |
| 2 | The receiving service did not pass SPF, DKIM and DMARC | `held` (`sender_not_genuine`) |
| 3 | The mode does not allow the sender | `held` (`sender_not_allowed`) |
| 4 | The company already read this Message-ID | `duplicate` (`same_message`) |
| 5 | Per attachment: message over the size cap → `refused` (`too_large`); a small inline image with a Content-ID → `skipped` (`layout_image`); not PDF, PNG, JPEG or TIFF by both extension and file signature → `refused` (`not_a_document`); over 20 MB → `refused` (`too_large`); the company already has this file → `duplicate` (`same_file`) | per attachment |
| 6 | More than 10 attachments, or the day's documents would pass 20 | `held` (`attachment_cap`, `daily_cap`) |

A mailbox message over the size cap is held after row 1 (`message_too_large`): only its headers were read. It cannot
be released, because there are no files to file. A person rejects it and asks for a smaller email or an upload.

The sender-check result comes from the receiving service (see "Which headers count"). For a folder, it comes from the
label beside the file. It **never** comes from an `Authentication-Results` header the sender wrote.

A `filed` attachment goes through the same function as an upload (`receive_upload` in
`services/routes/documents/routes.py`). Its `source_channel` is `email` and its type is `auto`, so reading decides
the type. Its owner is the sending user when that is one of the company's accountants or local admins; otherwise it
is the company's Intake agent. Processing starts after the message is committed.

### Held messages

A held message files nothing. The Intake agent proposes `intake.release`, and the proposal appears with the other
agent proposals (`/api/agents/actions`). The proposal holds only the hold reason and the number of attachments. No
address, subject, body or file name goes into the agent log. The files that are documents are kept in the database
until a person decides:

- **Release:** an accountant or local admin of that company approves the proposal
  (`POST /api/agents/actions/{id}/approve`). The release runs as that person and is logged under their name. The
  files are filed as uploads, and the kept copies are dropped.
- **Reject:** `services.intake.filing.reject(db, person, messageId, reason)` rejects the proposal and drops the files,
  both under the person's name. A rejection made through `POST /api/agents/actions/{id}/reject` is recorded on the
  message when the company's next email arrives.

Another company's people get "not found" for the proposal and for the message.

## The body

The body is stored as shortened plain text, at most 2,000 characters. Text/plain is preferred. HTML is turned into
text with its scripts, styles and head left out, and control and direction characters are removed. The body is shown
to people only. It goes to no model and into no log, and an instruction in it changes nothing. Links are never
followed, remote images are never loaded, and a forwarded message (`message/rfc822`) is not opened.

## Attachment names

A name is cleaned before it is stored or used. It is folded to NFKC and cut to its last path segment, so `../`,
`..\` and drive letters are lost. Control and direction characters are removed, the characters `<>:"|?*` become
`_`, and leading and trailing dots and spaces are trimmed. A long name keeps its extension. The **last** extension
decides the type, so `bill.pdf.exe` is refused, and a file whose bytes do not match its extension is refused too.

## The mailbox reader

### Setting it up

A person does this once, outside the repository:

1. Create a Gmail account used for nothing else. Turn on 2-Step Verification, then create an app password. Do not
   set a filter, a forward or an auto-reply on it.
2. In the host's dashboard set `MAIL_INTAKE_ADDRESS` (the account, without a plus-tag) and `MAIL_INTAKE_PASSWORD`.
3. Set `MAIL_INTAKE=on`. `AGENTS` must be on too.
4. Send one email with a small sample PDF from a staff member's address to the company's intake address
   (`GET /api/agents/intake`), and check that it is `filed` with `senderChecks` `pass`. **If it is held as
   `sender_not_genuine`, stop and compare its headers with the rule below:** the rule has not been tried on a live
   message yet. A wrong guess about the header order holds mail; it does not let forged mail in.

To stop, set `MAIL_INTAKE` to anything but on. If the password may have leaked, revoke it in the Google account.

### How it reads

- TLS to `imap.gmail.com`, port 993, with the certificate checked. The host is fixed in the code.
- The inbox is opened read-only and messages are fetched with `PEEK`: nothing is changed, marked as read or deleted.
- The job `mail.intake` is due once an hour. It runs when the queue supervisor next wakes, so on an idle system a
  message can wait up to six hours. Polling never wakes the database by itself.
- One mailbox serves every company. The first company's job of the hour reads it for all of them.
- Documents come first: the run ends when a document starts to be read, and goes on later.
- One run handles at most 200 messages or 10 minutes; the next goes on from there.

### Which headers count

Each mail server puts its lines on top of the message, so a sender cannot write above the line Gmail adds when it
accepts the message. The topmost `Received: ... by mx.google.com` line is therefore the boundary. The checks are
`pass` only when all of these hold; otherwise the message is held:

- the `Authentication-Results` header directly under that line (or under the `Received-SPF` line there) is from
  `mx.google.com` and says `pass` for SPF, DKIM and DMARC, with the From address's domain as `header.from`;
- the `ARC-Authentication-Results` copy above that line says the same;
- there is one ordinary `Return-Path` above that line.

Any other copy of these headers is the sender's own text and is ignored.

### When something goes wrong

| What | What happens |
|---|---|
| The mailbox cannot be reached or refuses the password | The job fails with `MAIL_INTAKE_CONNECT_FAILED`, `MAIL_INTAKE_LOGIN_FAILED` or `MAIL_INTAKE_READ_FAILED` and is tried again. The mail server's own words are not kept, because they can hold the address |
| The process stops in the middle | Filing a message and moving past it are one transaction, so the message is handled once |
| A company is stopped, its Intake agent is paused, or it is under a platform hold | Its message is passed over and read after the stop is lifted |
| One message fails | It is passed over and tried on later runs, 5 times in all. After that it is counted under `waiting.failed` and stays in the mailbox. A local admin has it tried once more with `POST /api/agents/intake/retry`; it is read on the next hourly run |
| The mail service renumbers its messages | The mailbox is read from the start; a delivery already recorded is recognised and passed |

## The folder reader

```powershell
# a dry run on DATA-06's labelled set: no database, scored on the labels (right and wrong counts)
$env:AGENTS = "on"; $env:MAIL_INTAKE = "on"; $env:APP_ENV = "development"
.venv\Scripts\python scripts\mail\ingest_folder.py ai\synthetic\output\world_mail\uat --facts world

# a dry run against the local database (read-only), then filing into it
.venv\Scripts\python scripts\mail\ingest_folder.py C:\path\to\mails
.venv\Scripts\python scripts\mail\ingest_folder.py C:\path\to\mails --apply
```

- A **dry run** is the default. `--apply` is needed to write, and it works only with a local database
  (`APP_ENV=development`, `DATABASE_URL` on this machine, `S3_BUCKET` empty), as the demo seeds require.
- It **refuses a production host**: `APP_ENV` production (or a misspelt value), or any Render host.
- It reads `*.eml` files inside the folder (links out of it are skipped) in the order they were received. A file
  over four times the message cap is not opened.
- Each file's sender-check result and receive time come from its label. That is `<file>.eml.json`
  (`{"sender_checks": "pass", "received_at": "2026-08-03T09:00:00+08:00"}`) or DATA-06's `world_mail_truth.json`.
  Only those two facts are read from a label. A file with no label has sender checks `none`, so it is held.
- `--results DIR` writes `world_mail_results` files for `ai/evaluation/world_mail_score.py`.

## Tables

| Table | One row per |
|---|---|
| `intake_addresses` | company: intake code and mode, who changed it last |
| `inbound_messages` | message received: sender, subject, shortened body, sender checks, outcome and reason, the release proposal and the decision |
| `mail_checkpoints` | mailbox (a hash of its address): the last message handled, who is reading now, the last error code |
| `mail_deferred` | message passed over for now: its number, its company and why |
| `inbound_attachments` | attachment: cleaned name, size, hash, outcome and reason, what the file check found, the document it became, and its bytes only while the message is held |

`documents.source_channel` also allows `email`. The migrations are
`database/migrations/20261222_mail_intake.sql` and `database/migrations/20261227_mail_checkpoint.sql`.
