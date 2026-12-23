# MAIL-03 · Mailbox reader and schedule

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 9.2)

**MAIL-03 · Mailbox reader and schedule** (S, risk: medium; **new after approval**)
- Goal and tier: read the team's intake mailbox on a schedule (5.15, approach A). Moves no tier.
- Touches: new `services/intake/imap_source.py`; new `services/agents/jobs/mail_intake.py`; new
  `services/routes/agents/intake.py` (show a company's intake address and mode, replace its code, set the
  mode through MAIL-02's action, list recent messages); `render.yaml` (declare the `MAIL_INTAKE_*` keys,
  with their values kept in the dashboard); `docs/MAIL_INTAKE.md` (how to set up the mailbox); new
  `tests/unit/intake/test_imap_source.py`.
- Needs: MAIL-02, AG-08, and OPS-01 merged first because of `render.yaml`. Going live on a host needs a
  dedicated mailbox with an app password, which is Jonathan's or a teammate's action (10.3). The package is
  built and tested against a fake mailbox without it.
- Done when: the job connects over TLS with credentials from the environment, reads new messages without
  changing or deleting anything, and passes each to MAIL-02's checks; only the mail service's own result
  header counts for the sender checks, and a copy of that header written by a sender is ignored; the company
  is found from the plus-tag; a local admin can see the company's intake address and mode, replace its
  code, after which the old address stops working, and switch the mode; a message over the size cap is held
  unread; a failed connection is logged and tried again at the next tick, and never blocks document jobs;
  the secrets appear in no log.
- Measure: tests against a fake mailbox for new mail, a repeated message, a forged result header and a lost
  connection; one real connection from the host; the memory peak while reading a 10 MB message on the small
  profile.

How it works, and how to set the mailbox up, is in [docs/MAIL_INTAKE.md](../MAIL_INTAKE.md).

## Owner decisions

Each is a **recommended default, for the owner to confirm**.

1. **How soon must mail be read?** Hourly, when the queue supervisor is awake. On an idle system a message can wait
   for the supervisor's safety check, up to six hours. The scheduler is unchanged, so polling never wakes an idle
   database. *Recommended default, for the owner to confirm.*
2. **May the package keep the mailbox's state in the database?** Yes: two small tables hold the place in the mailbox
   and the messages passed over for now. *Recommended default, for the owner to confirm.*
3. **How is a held message over the size cap resolved?** From its headers alone. A person rejects it and asks for a
   smaller one; it cannot be released and is never downloaded. *Recommended default, for the owner to confirm.*

## Scope

Named in the package: `services/intake/imap_source.py`, `services/agents/jobs/mail_intake.py`,
`services/routes/agents/intake.py`, `render.yaml`, `docs/MAIL_INTAKE.md`, `tests/unit/intake/test_imap_source.py`.

Also needed (the first group was listed by the brief as missing, and the coordinator approved it):

| File | Why |
|---|---|
| `database/migrations/20261227_mail_checkpoint.sql`, `database/PostgreSQL Database schema.sql` | The two tables of decision 2 |
| `services/intake/filing.py` | Replace a company's code; hold an unread message; look the company up again under its lock, so a code replaced meanwhile counts |
| `services/agents/actions/intake.py` | Refuse to release a message that was never read |
| `services/intake/__init__.py` | Its text said that intake has no mail client |
| `security/role_matrix/agents.intake.toml` | Every route needs its row in the role matrix |
| `tests/unit/intake/test_intake_safety.py` | "No network in intake" now names the one file that may use it |
| `tests/unit/intake/fake_imap.py`, `tests/integration/test_mailbox_postgres.py` | The fake mail server and the database tests |
| `docs/AGENT_RUNTIME.md`, `docs/api/agents.md` | One row and one section |

## Decisions made while building

- **One mailbox, many company jobs.** The dispatcher queues a job per company. The first takes a claim on the mailbox
  and reads it for all; the claim lasts 15 minutes from the last message, so a dead worker blocks no one for longer.
- **Once only.** Filing a message and moving past it are one transaction, which first checks the claim. No transaction
  is open while the mailbox is read.
- **What counts as the service's own header** is decided by position, not by name (MAIL_INTAKE.md, "Which headers
  count"). Anything unclear is held.
- **SPF, DKIM and DMARC must all pass,** as the checks table of MAIL-02 says. Genuine mail that was forwarded on the
  way often fails SPF and is then held.
- **The delivered address wins.** When Gmail's line names the address it delivered to, the company comes from that one
  and not from the To header.
- **An API bound to one company** (`QUEUE_TENANT_ID`) does not read the mailbox: it would take other companies' mail.
- **`AGENT_POLICY_ROLE`** is the code for a wrong role, as on the neighbouring routes.
- **The log and the job's row hold codes and counts only.** No address, subject, server text or password.

## How it was checked

All on a laptop, with a fake mail server on `127.0.0.1` that the real `imaplib` talks to, synthetic mail, and a
throwaway PostgreSQL 16.

| "Done when" | Test |
|---|---|
| TLS, credentials from the environment, only reads | `test_it_connects_over_checked_tls_with_the_environments_credentials_and_only_reads`; `test_intake_safety.py` (no command that changes the mailbox) |
| Each message goes through MAIL-02's checks | `test_new_mail_of_every_company_is_filed_once_in_one_run`, `test_a_repeated_message_is_a_duplicate` |
| Only the service's own result header counts | `test_a_copy_written_by_the_sender_is_ignored`, `test_a_forged_result_header_is_held` |
| Company from the plus-tag | `test_the_code_comes_from_where_the_service_delivered`, `test_mail_for_no_company_is_counted_and_its_body_is_never_read` |
| Address, mode, new code | `test_a_local_admin_sees_the_address_and_replaces_its_code`, `test_a_code_replaced_while_a_message_waits_for_the_company_stops_it`, `test_a_local_admin_switches_the_mode` |
| Over the cap: held unread | `test_a_message_over_the_cap_is_held_unread_and_can_only_be_rejected` |
| A failed connection is logged, tried again, blocks no document job | `test_a_failed_job_is_queued_again_by_the_dispatcher`, `test_a_lost_connection_keeps_what_was_read_and_the_next_run_goes_on`, `test_documents_come_first` |
| No secret in a log | `test_a_failed_login_logs_the_code_and_no_secret`, `test_a_failure_is_a_code_with_none_of_the_servers_words` |

**Memory.** One poll of a 10,476,495-byte message (cap 10,485,760) with one attachment, with the API imported, in a
container limited to 512 MB, Python 3.12, with the fake server in another process of the same container: 105 MB before,
**195 MB at the peak**, 108 MB after. The container's peak with both processes was 267 MB. The hosting service itself
was not measured.

## Not tested

- **A real connection.** The package asks for one from the host. It needs the mailbox, which only the owner can create.
- **Gmail's real header order.** The rule follows Gmail's known layout and was tested on made-up headers in that layout.
  The first live message must confirm it (MAIL_INTAKE.md, "Setting it up", step 4).
- The memory peak on the hosting service, and beside a document being read there. The job checks for a running document
  before each message, so one can still start while a message is being handled.

## Follow-ups

- Ask for a fresh authenticator code before the mode is widened, once RBAC-05's step-up check is merged.
- A security alert when a company's intake mode changes (`services/alerts/rules.py`, SEC-05).
- While `AGENTS` is on and intake is not set up, the dispatcher still writes one short `mail.intake` job row per company
  and hour.
- A route to try a message again that failed 5 times.
