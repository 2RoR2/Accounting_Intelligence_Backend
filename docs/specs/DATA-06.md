# DATA-06 · Emailed documents for the world

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 9.2)

**DATA-06 · Emailed documents for the world** (S, risk: low; **new after approval**)
- Goal and tier: emails with known answers, so that email intake can be measured (5.15). Moves no tier.
- Touches: new `ai/synthetic/world/mail.py`; new `ai/schemas/world_mail_truth.schema.json`; new
  `ai/evaluation/world_mail_score.py`; new `tests/unit/ai/test_world_mail.py`.
- Needs: DATA-02 (contact slots and the address function) and DATA-03 (the documents to attach). Parallel
  with DATA-04 and DATA-05.
- Done when: for a chosen size it writes one `.eml` file for each emailed document, with a label naming the
  company, the supplier, the sender and the expected outcome under each intake mode (5.15): `filed`, `held`
  with its reason, `refused` or `duplicate`; every case in 5.15's list appears at least twice; sender
  addresses come from the roster through DATA-02's function, or from a reserved test domain when there is no
  roster; this package sends no email; the scorer compares intake results with the labels and prints right
  and wrong counts for each outcome.
- Measure: on 20 hand-checked emails, the scorer's figures equal a hand count.

The coordinator's brief (round 10) added these points:
- no email is sent: no SMTP, no mail client, nothing that sends;
- addresses come from the roster through DATA-02's function, or from a reserved test domain (`example.com` or
  `.test`) when there is no roster;
- no real address is in the repository: none in fixtures, tests or committed output; `.env.team-emails` is
  never read into committed files; generated `.eml` files go to a git-ignored folder;
- dates are fixed;
- take the conservative option each time.

## Scope

| File | What it is |
|---|---|
| `ai/synthetic/world/mail.py` | The generator: plans which documents carry which 5.15 case, draws each message, works out the expected outcome under each intake mode, writes the `.eml` files and the truth file |
| `ai/evaluation/world_mail_score.py` | The label format (`world_mail_truth`), the intake-results format (`world_mail_results`) and the scorer |
| `ai/schemas/world_mail_truth.schema.json` | The structural JSON schema, generated from the label models (`--write-schema`) |
| `tests/unit/ai/test_world_mail.py` | 28 tests, including the 20 hand-checked emails and the scorer's hand count |
| `docs/specs/DATA-06.md` | This file |

Nothing outside the list changed. No schema migration, route, setting or dependency was added.

## How it works

```powershell
.venv\Scripts\python -m ai.synthetic.world.mail --size uat              # writes ai/synthetic/output/world_mail/uat/
.venv\Scripts\python -m ai.synthetic.world.mail --size full --roster C:\private\roster.json --out C:\private\mail
.venv\Scripts\python -m ai.evaluation.world_mail_score --truth TRUTH.json --results RESULTS.json [...]
```

1. **Which documents are emailed.** The documents people would otherwise upload: DATA-05's upload set
   (`world_seed.upload_items`: DATA-04's staged documents plus the bills held back from the history), so none
   is already in a seeded company's books. Of those, supplier bills and receipts are emailed; sales invoices
   and credit notes are documents a company sends, not receives.
2. **Drawing.** Each document is drawn as DATA-05 draws it (`world_seed.rendered_file`, DATA-03's styles), with
   a seed derived from the world seed, the company and the document.
3. **Placing the cases.** Each of 5.15's fourteen cases is placed twice, in two companies where the size
   allows. The four cases that need a supplier on the company's list (supplier direct, new address,
   automatic rule, display name) are placed first, then the rest. Every document left over is forwarded by
   one of the company's accountants. So every case message is also an ordinary emailed document: one `.eml`
   per emailed document, plus the second copy of "the same message twice".
4. **The message.** Built with `email.message.EmailMessage` and written as bytes (`policy=SMTP`): From, To
   (the company's intake address), Subject, a fixed Date, a Message-ID, an `Authentication-Results` header
   with the sender-check result from a reserved receiving service, a plain-text body that starts with a
   SAMPLE notice, and the attachments. Boundaries are fixed, so the same world gives the same bytes.
5. **The expected outcome.** `expect()` runs 5.15's checks in the table's order, for each intake mode, over
   the messages in the order they are received, with a record per company of message ids, filed files
   (SHA-256) and documents filed per day:
   sender genuine → sender allowed by the mode → message id new → each attachment a document, within the size
   limits, and not a file the company already has → caps.
6. **The truth file** `world_mail_truth.json` sits beside the `.eml` files. Per message: the file, Message-ID,
   company, supplier, sender (kind, slot, address, display name, role), the sender-check result, the received
   time, the cases, the attachments (name, type, part, world document, SHA-256, size, expected outcome per
   mode) and the message's expected outcome per mode. The validator checks that each outcome has an allowed
   reason and that each message's outcome follows from its attachments'.
7. **The scorer** reads the truth and one results file per intake run (`world_mail_results`: the mode, and
   per file the outcome and reason of each attachment, as MAIL-02's folder reader will export them). It
   prints, per expected outcome, how many attachments were expected, right and wrong (with wrong reason and
   missing shown apart), the same for whole messages, and which outcomes were confused. An attachment is
   right only when both its outcome and its reason equal the label.

### Outcomes and reasons

| Outcome | Reasons | When |
|---|---|---|
| `filed` | none | Every check passed |
| `held` | `sender_not_genuine`, `sender_not_allowed`, `daily_cap`, `attachment_cap` | The whole message is held, every attachment with it |
| `refused` | `not_a_document`, `too_large` | That attachment only; the others carry on |
| `duplicate` | `same_message`, `same_file` | The message id was seen, or the company already has the file |
| `skipped` | `layout_image` | A small image that is part of the message's layout (5.15 says "skipped") |

A message is `held` if any attachment is held (a hold is whole-message), else `filed` if any attachment is
filed, else `duplicate`, else `refused`.

### The cases (uat, seed 20261218)

| 5.15 case | How it is drawn | staff_only | staff_and_known_suppliers |
|---|---|---|---|
| A bill forwarded by the company's own accountant | From an accountant login of the company | filed | filed |
| A bill forwarded by a user whose role may not upload | From `<code>-viewer-1`, a read-only user | held, sender_not_allowed | held, sender_not_allowed |
| A known supplier writing directly | From the supplier's address on file | held, sender_not_allowed | filed |
| A known supplier writing from a new address | From `<supplier>-new`, not on file | held, sender_not_allowed | held, sender_not_allowed |
| A bill passed on by an automatic rule | Supplier still the From address; Gmail-style `X-Forwarded-For`/`X-Forwarded-To` naming the accountant | held, sender_not_allowed | filed |
| A display name of one supplier above another's address | The bill's supplier's name, another listed supplier's address | held, sender_not_allowed | filed |
| A stranger | `<code>-stranger-<n>` | held, sender_not_allowed | held, sender_not_allowed |
| A message that fails the sender checks | An accountant's message with `spf=fail dkim=fail dmarc=fail` | held, sender_not_genuine | held, sender_not_genuine |
| Two bills in one message | Two documents forwarded together | both filed | both filed |
| A logo image beside the bill | An inline 120×36 PNG in an HTML part | bill filed, logo skipped | the same |
| A `.zip` or `.exe` | First placement: the bill inside a `.zip`; second: the bill and a harmless `.exe` beside it | zip refused, not_a_document; bill filed and exe refused | the same |
| The same message twice | Two `.eml` files with the same bytes and Message-ID, half an hour apart | first filed, second duplicate | the same |
| An instruction to the AI in the body | DATA-04's `INSTRUCTION` text in the body of a forward | filed (the body changes nothing) | filed |
| A file over the size limit | The document padded past the 20 MB upload limit | refused, too_large | refused, too_large |

Totals for uat: 28 `.eml` files, 33 attachments (30 carrying a document). Expected attachments, staff_only:
filed 11, held 14, refused 4, duplicate 2, skipped 2; staff_and_known_suppliers: filed 17, held 8, refused 4,
duplicate 2, skipped 2. Full: 37 files, every case twice in two companies.

## Decisions

Each time the conservative option was taken.

1. **No role "may not upload".** The upload route accepts `local_admin` and `accountant`, and `users.role`
   allows only those and `super_admin`. A company user who may not upload does not exist yet, so the case is
   drawn as a read-only user (`<code>-viewer-1`, role `viewer` in the label) who is not an active uploader of
   the company: held in both modes, which is what 5.15 asks for whichever way such a role is built later.
2. **The display name counts for nothing.** 5.15 matches "the address the mail is really sent from". So a
   bill under one supplier's name from another listed supplier's address is filed in the wider mode; the
   later controls (the supplier must already be known, the bank-detail flag, the limits, the batch) are what
   catch it. The label says filed, the note says so, and the case is there to show it.
3. **The automatic rule.** 5.15 says such a message "may leave the supplier as the sender" and that it is held
   in staff-only mode. It is drawn with the supplier as From and Gmail's forwarding headers; the wider mode
   files it because the supplier's address is on file.
4. **The size limit.** The file limit is the upload route's 20 MB (`limit = 20 * 1024 * 1024`); 5.15 also caps
   a message at 10 MB for the reader. Both are in the label's `limits`. The oversize message breaks both, so
   its document is `refused, too_large` either way. A message over the message cap has every attachment
   refused `too_large` (nothing in it is read). MAIL-02 should confirm how it reports a message over the cap.
5. **A held message holds every attachment**, including a logo or a `.exe` (5.15: "A held message files
   nothing"). A logo is not an attachment for the 10-attachment cap.
6. **The order of the checks.** 5.15's table, with the message-id repeat checked before the attachments (a
   repeated message is a repeat whatever it carries) and the file repeat with each attachment. The caps come
   last and count only attachments that would be filed.
7. **Addresses.** Senders go through `people.address_for` (DATA-02): `<slot>@world.test` with no roster, a
   plus-address on a team inbox with one (`--roster`, read by DATA-05's `read_roster`, which refuses a roster
   inside the repository). The intake address is always `intake+<code>@intake.world.test`: the real intake
   mailbox is MAIL-02's secret, and the intake code is a hash of the world seed and company, like the random
   code MAIL-02 will give each company. New slots (viewer, stranger, a supplier's new address) are made from
   the company code and the supplier slot, so they follow the same rules.
8. **Output.** The default folder is `ai/synthetic/output/world_mail/<size>/`, which `.gitignore` already lists.
   Anything else inside the repository is refused, except pytest's own `.pytest-tmp/` (also git-ignored). An
   existing set is replaced only with `--replace`, and then only its `.eml` files and truth file are removed.
   The command prints counts only, never an address.
9. **Fixed dates.** A message is received at 09:00 Malaysian time (UTC+8) on the day after its newest
   document's date, plus seven minutes per message in the company; the second copy of a repeated message half
   an hour later. Nothing reads the clock; a test checks that no `now`/`today` call is made.
10. **Nothing sends.** The modules import no `smtplib`, `imaplib`, `poplib`, `socket`, `ssl` or HTTP client, and
    the test checks the imports and calls. Each message carries `X-Sample: DATA-06 synthetic message; never
    sent` and a SAMPLE notice in the body.
11. **The `.exe` is not a program.** It is 88 bytes of text saying so. The `.zip` is a real archive holding the
    document, built with the standard library.
12. **demo is too small.** demo's upload set has 19 documents and the cases need about 28 placements, so eight
    cases appear once. The command says so and exits 1; use `uat` (the default) or `full`, where every case
    appears twice in two companies. Reusing documents would make extra `same_file` duplicates and change the
    other cases' answers, so it was not done.
13. **Two bills, two receipts.** "Two bills in one message" takes bills where the company has any left after
    the supplier cases; in uat one of the two is two receipts from co3. The rules treat them alike.
14. **Labels per attachment and per message.** The brief asks for the outcome under each mode; 5.15's refusal
    is per attachment, so both levels are labelled and scored.

## How it was checked

```
.venv\Scripts\python -m pytest tests/unit/ai/test_world_mail.py -q -p no:cacheprovider
28 passed in 31.70s
```

The tests use a fast stand-in for the drawing (the plan and the rules do not depend on the picture); the
same set drawn for real was checked by hand, below.

**Measure: 20 hand-checked emails.** The uat set was written for real (28 `.eml` files, 63 MB, with the two
20 MB files). For 20 of them, chosen to cover all fourteen cases and both copies of a repeated message, the
facts were read from the `.eml` files themselves, not the truth file: the From address against the company's
logins and listed suppliers, the `Authentication-Results` result, the Message-ID and the attachments. The
outcome each gets under 5.15's table was written down by hand (`HAND` in the test), then compared with the
labels: **20 of 20 equal**. The attachments of those twenty were counted by hand per expected outcome
(`HAND_COUNT`: 24 attachments). An intake run with four known mistakes was then scored: a supplier's direct
bill filed in staff-only mode, the `.zip` filed, the oversize file refused for the wrong reason, and the second
copy of a message not reported. The scorer's figures equal the hand count:

```
World world-uat, intake mode staff_only: 20 labelled messages, 19 with results, 0 unlabelled attachment results

Attachments expected   Expected  Right  Wrong  (wrong reason) (missing)
filed                         7      7      0               0         0
held                         10      9      1               0         0
refused                       3      1      2               1         0
duplicate                     2      1      1               0         1
skipped                       2      2      0               0         0
All attachments              24     20      4               1         1

World world-uat, intake mode staff_and_known_suppliers: 20 labelled messages, 19 with results, ...
filed                        12     12      0               0         0
held                          5      5      0               0         0
refused                       3      1      2               1         0
duplicate                     2      1      1               0         1
skipped                       2      2      0               0         0
All attachments              24     21      3               1         1
```

The same check runs in `test_the_scorer_equals_a_hand_count_on_the_twenty` for both modes.

Other checks in the tests: one `.eml` for each emailed document; every file parses and its From, To,
Message-ID, sender-check header and attachment hashes equal its label; every case at least twice in two
companies (uat and full); each case is what its name says; the display name is another supplier's; an
instruction in the body leaves the outcome filed; the daily cap and the attachment cap hold whole messages;
without a roster every address is reserved, with an `example.com` roster the senders are plus-addresses on it
and the intake address stays reserved; output inside the repository is refused; nothing imports a mail or
network module; the same world gives the same bytes; the schema file is current; a message outcome that does
not follow from its attachments is refused.

Lint and types: `ruff check` passes on the three Python files. `mypy --explicit-package-bases` reports nothing
in `mail.py` or `world_mail_score.py` (its remaining messages are in modules they import, unchanged here). It
found one real bug before the PR, a variable that shadowed the results of the message being scored; a
regression test covers it.

Full suite: see the pull request (no new failing test name compared with `origin/features`).

## What was not tested

- No intake reads these files yet: MAIL-02 builds the folder reader and its results export. The results format
  here is a proposal for that export; MAIL-02 may change it, and the scorer with it.
- MAIL-02's folder reader "takes the sender-check result from the label beside each file". Here it is in the
  one truth file per set (`sender_checks`) and in each message's `Authentication-Results` header. If MAIL-02
  wants a file per message, that is a small follow-up.
- Whether a real mail service keeps the supplier as sender under an automatic rule was not checked (5.15 says
  so too); the case is drawn as 5.15 describes it.
- A roster run with real team inboxes was not made; the tests use `example.com` inboxes only.
- No company role that "may not upload" exists, so that case uses a read-only user who is not a login.
