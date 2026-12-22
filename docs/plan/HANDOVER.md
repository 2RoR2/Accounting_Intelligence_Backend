# Planner hand-over

**Written on 22 December 2026** by the Fable planner, on its last day, for the Opus planner that follows.
The method is in `docs/PLANNER_PLAYBOOK.md`. This page holds the state on that day and the ideas that still
need a decision. Replace it at the end of each planning session.

- **Verified** here means: read on `origin/features` on 22 December, backend commit `3502122` and frontend
  commit `c59bf61`. The counts of section 2 and the gap of section 3 were read again late that day, at backend
  commit `6a6159d`.
- **Decided on 22 December** marks what Jonathan approved that day, in his words in section 8. What is
  still **Proposed, awaiting approval** is in section 2 (OPS-01) and the list in section 8. Nobody builds a proposal
  before he says so. Sections 4, 5 and 7 are the planner's advice to the planner that follows.
- `[n]` is a source in the list at the end.

## 1. In short

- **The build is past half-way.** 52 of the 91 rows planned before UAT are built. Rounds 1 to 11 are
  merged except OPS-01, and round 12 is partly merged. 39 rows remain (section 2).
- **One gap must close before the first live lane.** The parts of the agent runtime are built and tested,
  and the joints between them are not connected. AG-38 and AG-39 close it. Jonathan approved both, and
  SEC-12, on 22 December (section 3). AG-42, decided the same day, lets an agent post inside a live lane
  (3.5).
- **Two spikes never ran, and OPS-01 was never built.** Packages that are due soon wait for all three
  (section 2).
- **The follow-ups need owners.** The backend specs list 142 items. Section 4 sorts the ones that matter.
- **The eight ideas are now eleven packages** (section 6). Jonathan approved all eight on 22 December. Six
  packages are built before UAT and five after it. Each idea starts with a spike.
- **The redesign is planned and is being built, and its visible part now comes sooner** (6.2). Seven of
  its seventeen packages are merged, and all seven are groundwork. On 22 December Jonathan moved the lists
  and the bank screens (UI-10, UI-11) to before UAT, and approved a look sign-off, screen briefs and a fix
  for the top bar (FIX-03).
- **Jonathan answered on 22 December** (section 8): one coordinator session with builders, and the
  target is a system close to production use. The next planner works in a session of its own, under the
  coordinator.
- **The package texts are in the plan, 9.11.** This page does not repeat them.

## 2. Where the build stands (Verified)

Counted by `docs/plan/tools/progress.py`: a row counts as merged when `docs/specs/<id>.md` exists on
`features`.

| | Rows | Rough working days, summed over builders |
|---|---|---|
| Planned before UAT (rounds 1 to 18) | 91 | 199 |
| Built | 52 | 112 |
| Open | 39 | 87 |

The days are the plan's sizes (S 1, M 3, L 5) added up. They are an estimate, not a measurement. The 91
rows include the eleven packages added before UAT on 22 December (plan, 9.11), and UI-10 and UI-11, which
moved to before UAT that day. AG-17 and AG-15 merged during the day, so the backend
head is now `83958d6`. The script prints 53, because a spec file named OPS-01 exists. That file is for
other work (see below), so this table counts 52.

**What is open, by round**

| Round | Open |
|---|---|
| 1 (beside the rounds) | SPK-01, SPK-04 |
| 6 | LEGAL-01 (frontend pull request 93 is open) |
| 8 | OPS-01 (never built, see below) |
| 12 | AG-38 |
| 13 | AG-28, SEC-06, AG-18, FE-11, SEC-12, AG-39, FE-12, FIX-03, AG-42 |
| 14 | AG-16, AG-26, AG-25, EVD-01, UI-17, UI-08, UI-09 |
| 15 | AG-32, AG-34, OPS-02, FC-01, FE-02, DATA-08, UI-10 |
| 16 | MAIL-03, ASK-01, RBAC-05, FE-06, LED-02, FE-13, UI-11 |
| 17 | FE-07, FE-14 |
| 18 | UAT-01, UAT-02 |

- **By builder,** the open work before UAT is about 16, 12 and 21 rough working days in the three backend
  columns and about 33 in the frontend column, with UI-10, UI-11 and FIX-03. That column is the longest.
  OPS-01 is not in these figures and adds 3 to the backend column that takes it.
- **How the rounds run** (reported by the coordinator on 22 December; the planner did not check it). A
  whole round is merged, backed up and deployed before the next begins. On 22 December the coordinator let
  free builders move on for a few hours, and went back to strict rounds after Jonathan's answer of item 15
  (section 8). By the rough sizes, strict rounds take about 38 working days to UAT, against about 33 if a
  free builder moved on. Jonathan confirmed strict rounds that day (section 8, item 16).
- **Where it stands** (the same report, late on 22 December). Round 12 is merged and deployed, and round 13
  starts in the plan's order: builder 4 takes FE-11, then FE-12, then FIX-03. Beside the round run AG-38,
  from builder 3's slot of round 12; the spikes SPK-01 and SPK-04, which the coordinator says Jonathan
  approved that day; and the docs sync, which the coordinator calls DOC-04. AG-42 follows AG-18 and AG-39
  once AG-38 is merged.
- **The database backups are full** (the same report). The free plan of the database host allows ten
  branches and all ten are used, so each new backup needs Jonathan's yes to delete an old one.
- **Other open pull request:** backend 70 (the full test suite in CI, kept open by the decision of 17
  December).
- **Specs with no row in the plan:** DEP-01, DEP-02 and SEC-UPGRADE-01. They are dependency work the
  coordinator added. No change to the plan is needed.
- **The two spikes never ran.** The coordinator confirmed it on 22 December, and `docs/spikes/` holds
  SPK-05 only. EVD-01 says "Needs: SPK-01 passed" and is in round 14. AG-34, FE-06 and the packages after
  FE-06 wait for EVD-01, so SPK-01 is on the path to UAT and should run now. FC-01 needs SPK-04 and is in
  round 15. A spike that fails its pass bar sends its package back to the planner.
- **OPS-01 was never built.** The coordinator reported it, and `features` confirms it. The plan's OPS-01
  is the portable container profile and the staging host (M, round 8). The spec file
  `docs/specs/OPS-01.md` is for other work, the fix that lets an idle API leave the database alone, which
  reused the ID. `features` has no `deploy/` folder and no staging guide, and the base image is not pinned
  by digest. So there is no staging host. MAIL-03 (round 16) and BOX-01 wait for OPS-01, and so does the
  error tracker. **Proposed, awaiting approval:** builder 2 builds it, second in its slot of round 14,
  because that column has the least open work and OPS-01 must merge before MAIL-03. The spec of the other
  work takes an ID the plan does not use, such as OPS-04, so that the count is right again.
- **A date to keep.** Five dependency advisories are carried until 17 January 2027, the unfixed Pillow one
  among them (DEP-02's spec). Look for a fixed Pillow release before that day. If there is none, the spec
  says to decide again in a pull request.

## 3. The gap before the first live lane

### 3.1 What the code shows (Verified)

| Joint | What is there today | Where |
|---|---|---|
| The runner asks the policy | `policy.decide(action, dict(facts or {}), None)`: no policy is passed, so every proposal is tier 3 | `services/agents/runner.py`, line 123 |
| A lane exists | The folder holds `__init__.py` only | `services/agents/lanes/` |
| The readers a lane was confirmed with | Read by the fact `model_unchanged`. Written nowhere in `services/`, so the fact fails everywhere | `services/agents/facts/controls.py`, line 217 |
| A bank import queues the Bank agent | The route file does not mention the agents package | `services/routes/bank/routes.py` |
| The hourly scan queues supplier linking | It queues bills only | `services/agents/jobs/bills_scan.py` |
| A stop reaches the worker | The dispatcher has no check for a stop, a pause or a hold | `services/agents/dispatcher.py` |
| A job prepares the daily batch | The scheduled jobs are the bills scan, the outcomes job and the security digest | `services/agents/jobs/` |

Every row is also a follow-up in a merged spec: AG-05, AG-06 (item 1), AG-08 (items 1 and 2), AG-09,
AG-11 (item 1), RAG-01 (item 1), RBAC-03 (items 1 and 3), and the hand-over of AG-17. Leaving them was
right for each builder, because each lay outside that package's Touches list. Nothing is unsafe today:
with no policy passed, nothing runs by itself.

### 3.2 Why it matters now

AG-15 was built and merged on 22 December with its lane off by default (backend pull request 152). That
was the right way to merge it. Its "Done when" begins "with the lane live, the agent confirms only matches that
pass every fact". That cannot be shown until the runner asks the policy store and the confirmed readers
are written. Neither file is in its Touches. AG-28, AG-26, AG-25 and AG-16 have the same dependency. So
AG-38 comes before any lane is switched on.

### 3.3 Two packages (Decided on 22 December)

AG-38 connects the runner, the policy store and the dispatcher (M). AG-39 queues the agents where the work
arrives (S). Jonathan approved both on 22 December (section 8). Their text is in the plan, 9.11, and their
rounds are in its 9.10: round 12 for AG-38 and round 13 for AG-39. The file lists come from the builders'
own follow-ups and from the table in 3.1. Each builder's readiness check confirms them.

### 3.4 Who builds them, and what it costs

AG-38 is second in builder 3's slot of round 12, after SEC-07, which is merged. The coordinator reported that
builder 3 started it that day. AG-39 follows AG-17, which merged on 22 December. AG-15 did not wait: it
was merged with its lane off. The coordinator may give either package to another backend builder. By the
plan's sizes the two add four working days of backend work, in slots that were free or short. That is a
sum and was not simulated.

### 3.5 How an agent posts (Decided on 22 December)

`_make_ready` in `services/routes/erp/documents.py` (line 639) lets only a local admin, or an accountant
with bank evidence, post a money document. The specs of AG-05 and AG-07 both note that an agent posting in
a live ledger lane would be refused. The rulebook has allowed tier 2 posting since 16 December (plan 4.1).

Asked "May an agent post as its own user in a lane a local admin switched on?", Jonathan answered: "think
of user friendly and logical way, if u think yes why not". He left the judgment to the planner, and the
planner's answer is yes. The rule and its reasons are in the plan, 9.11:

- the agent posts as itself, and the books name it;
- only while the runner carries out an action logged as live and tier 2, in a lane whose owner is an
  active local admin, and the posting code reads that log itself;
- everything else gets today's 403, and the "never" list of 4.1 is untouched;
- the document's history says in words who posted and under whose lane.

**AG-42** builds it (S, risk high, backend). It is third in builder 3's slot of round 13, so it is merged
before AG-16 and AG-26, the first lanes that post, start in round 14. The earlier idea on this page, to put
the change inside AG-26, was dropped: AG-16 and AG-26 are in the same round with different builders, and
both would have needed the same file.

## 4. Follow-ups that matter first

`docs/plan/tools/followups.py` prints all of them. These are the ones to place first.

**Security**

| From | The finding | Proposed home |
|---|---|---|
| SEC-07, items 1 and 2 | The injection scan reads one table row at a time, and English only. Five attack cases got past it in 25 of 25 runs. Validation and the limit held each one | A new package, SEC-12, below |
| SEC-07, item 3 | A changed bank account on a bilingual bill is not flagged, because the finder looks for the English word within two rows | With SEC-08 when it is released (held) |
| SEC-07, item 4; LED-01 | A new photo of a receipt already filed is read as a new receipt | A later duplicate check, on the read fields |
| SEC-04 | Fifteen answers in route files still pass an exception's text to the client | A "fixes from review" slot |
| SEC-03, item 1 | `GET /api/records/metadata` ignores the support session's company when none is named | A fix slot, before UAT |
| SEC-01 | The browser cannot take a backup code yet, so recovery goes through the Super Admin | A frontend fix slot, before UAT |
| RBAC-01 | Thirty company routes let a Super Admin through with no support session | Jonathan, with the Super Admin design (held) |

**SEC-12** makes the injection scan read across table rows, and in Malay and Chinese (S). **Decided on 22
December** (section 8). Its text is in the plan, 9.11, and it is in round 13. Confidence is high for the
rows, which is a matter of joining them before scanning, and medium for the two languages, because word
lists miss new phrasing. The document stays data either way, and the later checks still apply.

**The chain and the product**

| From | The item | Proposed home |
|---|---|---|
| AG-12, items 1 and 2 | Name the outcome rule in the lane file. Record which fields changed in a supplier edit | The readiness checks of AG-15 and AG-16 |
| AG-06, item 3 | "Withdraw approval" has no route | Before FE-02, which shows the undo |
| LED-01 | The older supplier-bill route still accepts a receipt | A fix slot |
| LED-01 | Should an unposted receipt block a month's close? | Jonathan, with AG-30 |
| AG-03 | Two seat counts and the document assignment do not leave agents out | A fix slot: two filters and one test table |
| AG-02, item 2; AG-09 | The demo seed has no page evidence and no reader name | Idea H2 in section 6 |
| OPS-01 | Screens that poll while the tab is hidden keep the database awake | Partly fixed (read 22 December): the dashboard and the approval queue check that the tab is visible, and the review screen polls only while a document is being read. The documents list and the Inbox were not read |

**Steps on hosted services, each waiting for Jonathan's yes**

- `VALIDATE CONSTRAINT documents_source_channel_check` on the live database, at a quiet time (MAIL-02).
- `ALTER ROLE ... SET statement_timeout = '60s'` on the hosted database (SEC-04).
- `LOG_LEVEL` on the backend host, and an outside uptime check on `/api/ready`. The host's own health
  check stays on `/api/health` (OBS-01).
- The documents bucket's provider and protection, written into the runbook (OPS-03).
- Every teammate's local `.env` needs `APP_ENV=development` (SEC-04).

## 5. What the finished product is

**Proposal:** the planner's wording of what is already decided, for Jonathan to edit. The decided texts
are the pitch (plan 3.10), the north star (14.1) and the screens people see (5.12).

**In one line.** An accounting system that shows its proof: every figure opens its source, every
automatic action names the rule that allowed it, and every rule shows the evidence it was switched on
with.

**A morning with it.** The accountant signs in and sees a short list of what needs them, before any chart
or greeting. Overnight, bills arrived by email and were read on the firm's own machine. The Bills agent
prepared the clean ones. Each shows "9 of 9 fields verified, no flags", the page with each value boxed,
and the journal it would post. One key approves and posts. A forged bill sits apart with its reasons in
plain words. Yesterday's automatic bank matches are in a batch of 41, of which 6 were picked for a look,
2 by rule and 4 at random. A strip at the top says the books balance, and opens to show both sides of
each check. On the close board, the bank reconciliation step is ticked by the Close agent with a pack
that a colleague can re-perform in ten minutes. Paying, supplier bank details, period close and sign-off
are still done by people.

**Five promises, each with a test**

| Promise | What a person sees | The test | Where it stands on 22 December |
|---|---|---|---|
| It tallies | Every figure comes from the ledger. A strip proves the books balance | Five equalities hold on every seeded company, and each planted error is caught (H3) | Twelve fixed checks on entries exist (14.1). The visible proof is proposed |
| It is intelligent where that is safe | It reads, proposes, explains and learns from corrections. It never types a figure | Shadow agreement by lane on the firm's own decisions. Reading accuracy on the hold-out set | Both shadow playbooks are merged. No lane is live. Handwriting and three languages wait for SPK-03 |
| It is easy | Work first, one decision in a row, plain words, the keyboard, undo | The ten checks of playbook 7.5. Steps and seconds for a clean bill | UI-01 to UI-07 and the read-only agent console are merged. The approval screens are FE-02, in round 15 |
| It is safe | Agents are users. Rules decide. The log cannot be edited. One switch pauses everything | The attack set: 16 cases, 25 runs, 0 successes. The role walk. The chain check on the log | Built and merged. Section 3's joints remain |
| It is fast | A click answers at once. Pages paint quickly. A wait explains itself | The speed budget (H7) | The idle design is in (OPS-01, OBS-01). No budget is set |

**What no product we read does** (plan 14.1, with its sources): an evidence pack for every piece of agent
work; a close that agents run as steps, with proof; three outside records set against the books; reading
on our own machine. Ideas H3 to H6 below add to the same claim.

**Where the intelligence grows after UAT** (approved in principle, plan 14.7): firm mode first, then the
three e-invoice packages, supplier statement reconciliation and learning from corrections. Each still
needs Jonathan's go-ahead.

## 6. Ideas that would lift it

**Decided on 22 December.** Jonathan approved all eight: "yes, write them" (section 8). They are eleven
packages in the plan, 9.11, and the table in 6.1 names the package for each idea. The notes below are kept
as the reasoning behind them. Where a note and 9.11 differ, 9.11 holds. Each has the five things of
playbook 4.4. A line that begins "Checked on 22 December" was read
on `features` that day.

**H1 · The chain walk before UAT**
- What: one scripted walk in the browser on the staging build, with a company of the synthetic world. An
  email arrives, the bill is read, proposed, approved and posted. A bank import is matched. The batch is
  reviewed. A close step is ticked with its pack.
- Why: section 3. The scenario set grades the database with no screen and no model in it, so it cannot
  see a missing joint between parts.
- Confidence: high.
- Spike and pass bar: the walk itself. Every step passes twice in a row from a reset.
- Risk: browser tests that fail at random. Keep one path, and run it by hand at first.
- Checked on 22 December: the frontend already runs Playwright (`test:browser`), so no new tool is
  needed. The walk needs documents that carry page evidence, so H2 comes first.
- Fits: with UAT-01, as its first scenario, after H2, AG-38 and AG-39. S.

**H2 · A demo company that can show the clean path**
- What: the demo uses a company whose documents carry page evidence and reader names, with a ten-minute
  story and a reset. The story is H1's walk.
- Why: two specs record that the present demo seed can never show "fully verified" (AG-02, AG-09).
  **Verified 22 December:** the world seed has the same limit. `services/admin/world_seed.py` stores
  history documents "as already-read records (no extraction job, no model call)", so they carry no page
  evidence either.
- How: read about a dozen generated documents once with the real reader. Save those read records, with
  their evidence and reader names, as a fixture. The seed loads them, marked as replay evidence. A reset
  then costs no model call and shows the same result each time.
- Confidence: medium, until the spike shows that a saved read loads back unchanged.
- Spike and pass bar: save and load the read of three documents on local Postgres. Each shows "fully
  verified" with its boxes on the page, twice after a reset, with no model call during the load.
- Risk: the story drifts from the product. Keep it as one file inside the UAT kit.
- Fits: with UAT-01 and DATA-05's seed, before H1. M.

**H3 · The tally strip**
- What: one line on Home and on the close board: "Books balance". It opens to five checks, each a query
  with both sides shown: debits equal credits in the period; the payables account equals the open
  supplier bills; the receivables account equals the open customer invoices; the bank account equals the
  statement plus or minus the unmatched lines; this period opens where the last one closed.
- Why: it is the visible form of "it tallies". The evidence pack already leaves its sums as live formulas
  for the same reason (plan 14.4, N1). This card rests on the planner's reasoning. No outside source was
  opened for it.
- Checked on 22 December: `services/admin/company_tally.py` already checks a seeded company from the
  command line: the trial balance, open payables and receivables, statement lines and the reconciliation
  period. It compares with a fixed scenario, so the strip needs the same sums as checks of the books
  against themselves. Read `services/close/checks.py` too, so that no sum is written twice.
- Confidence: high for the first and the last check. Medium for the middle three, until the readiness
  check shows which ledger accounts are the control accounts.
- Spike and pass bar: write the five queries, read-only, against the three world companies. All five hold
  on each, and each of five planted errors turns exactly one line red.
- Risk: a red line on the first day that nobody can explain. Give each check a third state, "cannot be
  checked yet", with the reason.
- Fits: after AG-34 and FE-06. S in each repository.

**H4 · The source in one click**
- What: any figure in a report, a pack or a proposal opens the entries behind it. Any entry opens the
  document page with the value boxed.
- Why: the system already stores where every value was read on the page (14.1), and the pack already
  lists the document, page and box for each figure.
- Checked on 22 December: the review screen already outlines the source region on the page
  (`src/components/common/documents/document-viewer.tsx` and `review/source-pages.tsx` in the frontend).
  So this idea is a link from each figure into that viewer, with no new drawing code. Some stored boxes
  cover a whole block of text and not one field, and the viewer already says so.
- Confidence: high.
- Spike and pass bar: draw the boxes for the nine fields of one seeded bill. Nine of nine sit on the right
  text at two zoom levels, and on a scan that was rotated.
- Risk: positions that are slightly off on a poor scan. Show the box as a guide, with the value beside it.
- Fits: with FE-02 or FE-06. S.

**H5 · Re-perform in one click**
- What: on any agent action, a button works the action's facts out again from the stored inputs and
  shows, fact by fact, "same" or "changed since", with what changed.
- Why: the log keeps the plan hash, the policy version and each fact's result, and the policy decision is
  a pure function of its inputs (AG-05's spec). The evidence pack promises that a reviewer can re-perform
  the work. This lets the system do the first pass.
- Checked on 22 December: `explain()` in `services/agents/facts/controls.py` already returns every
  document fact with its reasons from the database. The document side is one call and a comparison.
- Confidence: high for document facts. Medium for bank facts, because the action changes what they read:
  a line that was matched is no longer an open line. The spike sorts the facts into those that stay
  comparable after the action and those the action itself changes. The screen shows the second kind as
  "changed by this action".
- Spike and pass bar: work out the facts again for 20 shadow proposals. All 20 are the same when nothing
  has changed. After one planted change to a supplier's default account, exactly the affected proposals
  show exactly that fact as changed.
- Risk: people read "changed" as "wrong". The wording is "changed since", with the date.
- Fits: after AG-38. S in each repository. After UAT.

**H6 · The autonomy dial**
- What: before a local admin switches a lane on or moves its limit, the screen shows what that setting
  would have done over the company's own stored history: the items it would have handled, their total,
  and how many of them a person later changed.
- Why: the outcomes job already stores what the agent proposed and what the person then did (AG-12). No
  product read for plan 3.6 publishes its rule, and one publishes a rate with no rule behind it. This
  makes the rule and its evidence a setting the firm can see.
- Confidence: high to build. Medium that a short history gives figures worth reading, so the replay of
  the synthetic world stands in until real history exists.
- Spike and pass bar: work the figure out for one lane at three limits on the three world companies. It
  equals a count by hand.
- Risk: it reads as a promise about the future. The label says "on this company's last N days".
- Fits: after AG-16 and FE-02. S in the backend, M in the frontend. After UAT.

**H7 · A speed budget as a gate**
- What: three budgets, checked in UI-01's metrics step.
  - A page: the largest element paints within 2.5 seconds, an interaction answers within 200
    milliseconds, and the layout shift stays at 0.1 or less `[2]`.
  - An action: a click is acknowledged within 0.1 second, a result or a skeleton shows within 1 second,
    and anything over 10 seconds shows progress and can be left `[1]`.
  - An honest wait: the first request after the database has slept says so, and does not look broken.
- Why: "fast" has no number today.
- Checked on 22 December: the frontend has a Playwright baseline run (`test:baseline`) and no library
  for these measures. Paint and layout shift can be read in that run from the browser's own performance
  entries (the planner's knowledge of the browser, to confirm in the spike). Interaction delay measured
  in a test only approximates what people get.
- Confidence: high for measuring. Medium for meeting the page budget on free hosting after a sleep.
- Spike and pass bar: measure the six busiest screens on the deployed build and record the figures. A
  budget becomes a gate only for a screen that meets it today, so the gate does not start red.
- Risk: laboratory figures differ from what people get. Say which they are.
- Fits: a follow-up to UI-01. S.

**H8 · Keyboard review and a command bar**
- What: in the review lists, keys move between rows, open one, approve, send back and undo. One shortcut
  opens a bar that jumps to a company, a document number or a page.
- Why: a reviewer handles tens of items a day (the sketch in 5.12 has 41). The UI page assumes shortcuts
  (its 5.8, rule 8) and no package defines them. The evidence for this card is thin: no source was opened
  for it.
- Checked on 22 December: the document review screen already has keyboard review (a block marked "task
  B4b" in `document-review.tsx`), so the lists extend something that exists. `package.json` has no
  command-bar or shortcut library. The bar adds one dependency, which goes through the dependency
  policy, or it is written by hand.
- Confidence: high to build. Check in shadcn/ui's own documents that its command component fits.
- Spike and pass bar: add the keys to the Activity list behind a switch. A reviewer clears 20 seeded
  items without the mouse, no key fires while a field has the cursor, and a screen reader announces each
  action.
- Risk: single-letter shortcuts fail an accessibility rule unless they can be switched off (WCAG 2.1.4).
- Fits: after FE-02. S to M.

### 6.1 All eight, in order

Written after Jonathan asked on 22 December whether all eight can be done well. They can, on four
conditions. He then approved them (section 8), so the order below is now the plan's (9.10).

1. The gap of section 3 closes first. H1 cannot pass without it, and H5 has nothing to re-perform.
2. Each idea passes its spike before it becomes a package. H2 and H5 carry the real unknowns.
3. H3, H4 and H8 change screens that FE-02 and FE-06 are still building. They follow those packages
   and never run beside them.
4. One at a time. After the downgrade the limit is usage, and how much usage each package takes was not
   measured. Small packages in order are the safe way to find out.

| Wave | Idea | Package | Waits for | Size | Round |
|---|---|---|---|---|---|
| 1, before UAT | H7 speed budget | FE-12 | UI-01 (merged) | S | 13 |
| 1 | H2 demo company with saved reads | DATA-08 | DATA-05 and AG-09 (merged) | M | 15 |
| 1 | H4 source in one click | FE-13 | FE-02 and FE-06 | S | 16 |
| 1 | H3 tally strip | LED-02, then FE-14 | AG-17 and AG-34; then FE-06 and FE-13 | S and S | 16, 17 |
| 1 | H1 chain walk | UAT-02 | DATA-08, AG-38, AG-39, FE-02 and FE-06 | S | 18 |
| 2, after UAT | H8 keyboard review and command bar | FE-15 | FE-02 and UI-10 | M | 28 |
| 2 | H5 re-perform in one click | AG-40, then FE-16 | AG-38; then FE-02 | S and S | 21, 28 |
| 3, once lanes have run | H6 autonomy dial | AG-41, then FE-17 | AG-12 and AG-16; then FE-02 | S and M | 24, 29 |

By the plan's sizes that is 8 working days before UAT and 9 after it. With AG-38, AG-39 and SEC-12 it is
13 before UAT, and 15 with FIX-03 and AG-42, inside the 87 rough days open on 22 December (section 2). The
figures are sums, not a simulation.

**What the eight do not give.** Jonathan's target is a system close to production use (section 8). The
ideas make it stand out. Other work makes it safe for real books, and most of it is already listed and
open:

- a host approved for real data. The staging host is not built yet (section 2), and it is for demo data
  only;
- the backup store, and a restore that has been tried once (the restore test is the planner's addition);
- the error tracker, once staging exists;
- SEC-08 to SEC-11, held until after the core slice;
- the Super Admin design, with the thirty routes of RBAC-01;
- the steps on hosted services in section 4.

Plan these beside the ideas, and not after them.

### 6.2 The look: planned, partly built, and the visible part comes late

Jonathan asked on 22 December whether the redesign was planned and whether it is being built: "i think
our stuff isnt looking premium and professional and user friendly yet".

**Verified, 22 December, as it stood when he asked**

- **It is planned.** `agentic_ui_ux_design.md` holds the direction (eleven principles, its 5.1), twelve
  problems read from the code (its 3.9) and seventeen packages (its section 7). All were decided on 17
  December.
- **It is being built, in the planned order.** Seven of the seventeen are merged: UI-01 to UI-07.
- **All seven are groundwork:** the baseline and guard rails, the tokens and type, the old CSS moved into
  a layer, the primitives, the table component, the shell, and the money and date formats. None changes
  how a page is laid out, so the screens look much as before.
- **The live site is current.** Production was deployed on 21 December from frontend commit `c59bf61`,
  which is the head of `features`. A stale deploy is not the cause.
- **Three packages change pages before UAT:** UI-17 (chart parts), UI-08 (document review) and UI-09
  (dashboards), all in round 14. None is built yet.
- **Seven come after UAT,** in rounds 19 to 27: UI-10 lists and records, UI-11 bank and money, UI-12
  forms, UI-13 settings and admin, UI-14 reports, ledger and close, UI-15 the public site and sign-in,
  and UI-16 the accessibility gate.

**What the reference screens show today.** These are four of UI-01's baseline pictures at 1440 pixels,
light theme, as UI-07 last updated them.

| Screen | What makes it look unfinished | Fixed by |
|---|---|---|
| Dashboard | A photo banner and a clock card above the work. A card of filters. Cards inside cards, with large icon chips. A floating, rounded side bar | UI-09, before UAT |
| All documents | Rows about 72 pixels tall, where the direction asks for 40. Two-line cells. Loud status labels in capitals. A tab row cut off at the right | UI-10, after UAT |
| Document review | The warning and danger counts look the same red, with no icon. Field cards inside cards, with a glowing ring. A date in a second format. The work starts below the first screen | UI-08, before UAT |
| Reconciliation | Each transaction is its own rounded card, where a table belongs. An empty side panel | UI-11, after UAT |
| Top bar, on every screen | The breadcrumb is cut short and runs into the search box. The user's name wraps over three lines | No package. The shell (UI-06) merged with both |

**The planner's reading.** Groundwork first was right. But the screens a person opens most, the lists and
the bank screens, come after UAT, and that no longer fits his target. At UAT the documents list and
reconciliation would look as they do today. Three more weak points:

- UI-10 to UI-16 have one row each in the UI page, and no screen brief.
- The tests of the UI packages check structure. No person signs off the look.
- The two faults in the top bar have no owner.

**Decided on 22 December: UI-10 and UI-11 are built before UAT.** Asked "Build the list and bank screen
redesigns (UI-10, UI-11) before UAT, about 6 more days?", Jonathan answered "Yes, before UAT".

- UI-10 follows FE-02 in round 15, and UI-11 follows FE-13 in round 16 (plan, 9.10 and 9.11; the UI page,
  sections 7 and 8).
- Five packages now change pages before UAT: UI-17, UI-08, UI-09, UI-10 and UI-11. Five follow it.
- The frontend column grows from about 26 to about 32 rough working days of open work, and UAT is likely
  to move by about six days.
- The coordinator may change the order inside that column. No backend package waits for a frontend one,
  so the order does not change the day UAT can start. The planner's order keeps FE-02 first, because the
  lanes need its screens.
- UI-10 is built with CSS motion only. The decision against an animation library before UAT stands.

**Decided on 22 December: three rules for the look.** Asked "Also approve the look sign-off, screen briefs
and top-bar fix?", Jonathan answered "Yes, all three". The record is in the plan, 9.11, and the method is
in playbook 7.7.

1. **A look sign-off on every screen package.** The pull request carries before-and-after pictures of
   its reference screens. The reviewer checks them against the ten checks of playbook 7.5, and Jonathan
   approves the look before the merge. A screen package is a UI package from UI-08 on, or a frontend
   package that adds a screen or changes how one looks.
2. **A screen brief before each of UI-08 to UI-16 is built,** from the template in playbook section 10.
   The planner writes each one when its package is next, with a reference picture. UI-08 and UI-09 are
   next, in round 14, and their briefs are written: `screen_briefs/UI-08.md` and `screen_briefs/UI-09.md`,
   each with a wireframe picture beside it. Jonathan approved both layouts that day (section 8). UI-10 and
   UI-11 come after them and need theirs most, because the UI page gives them one row each and no file
   list.
3. **FIX-03 mends the top bar:** the breadcrumb and the user's name. S, frontend, third in builder 4's
   slot of round 13, so it merges before the screen packages of round 14.

The frontend column is now about 33 rough working days of open work before UAT.

## 7. The first ten working days

For the new planner.

1. Have the coordinator sync by one docs-only pull request: the playbook to `docs/PLANNER_PLAYBOOK.md`,
   this page to `docs/plan/HANDOVER.md`, the five scripts to `docs/plan/tools/`, the screen briefs to
   `docs/plan/screen_briefs/`, and the plan file and the UI page, whose changed parts are listed in
   section 8.
2. AG-38 started with builder 3 on 22 December. See that AG-42 follows it, with a full review, and that
   AG-16 and AG-26 start only after AG-42 is merged.
3. Write the screen briefs for UI-10 and UI-11, on the pattern of the two that exist (6.2; playbook 7.7).
   Get Jonathan's answer on the points open in section 8.
4. Run step 3 of the loop over every merged spec, so that every follow-up has one of the four homes.
5. SPK-01 and SPK-04 started on 22 December. Read their results before EVD-01 and FC-01 are briefed, and
   see that OPS-01 has a builder (section 2).
6. Compare the plan's sizes with what the first 52 rows took, from the dates of the pull requests, and
   estimate rounds 12 to 18 again. Say that it is an estimate.
7. Start the ideas with FE-12's measurement and DATA-08's spike, because neither waits for an open
   package. Write UAT-02's walk beside the builder of UAT-01.
8. Before the first package on the new model, go through "When the model changes" in playbook section 8.

**Starting the next planner.** Jonathan decided on 22 December that Opus plans in a session of its own,
under the coordinator (section 8). The coordinator starts it with the first message in playbook section
10, and gives it one planning question at a time. The first one: the screen briefs for UI-10 and UI-11.

## 8. Jonathan's answers, and what is still open

**Said by Jonathan on 22 December,** typed in the planner session after he read the report:

1. On the sessions: "this is how i build, with a main coordinator session, and builders". He attached a
   picture of the session list: one coordinator session, with the planner and every builder under it.
2. On the target: "we want to build this as close to usable production system, just like how they treat
   this as serious as a usable might be changeable for future or a strong intelligence system for
   accountants than on the market".
3. On the ideas, he asked: "Is is possible to do all 8 well?" The planner's answer is 6.1.
4. Later that day, to the question "Shall I write all eight into the plan as packages today, in that
   order?": "yes, write them, and yes for AG-38, AG-39 and SEC-12".
5. In the same message, on the look: "u did plan for redesigning with the ui ux rules right? like i think
   our stuff isnt looking premium and professional and user friendly yet, if yes, im not sure are they
   building it or it isnt plan well yet". The answer is 6.2.
6. Later again, to the question "Build the list and bank screen redesigns (UI-10, UI-11) before UAT, about
   6 more days?": "Yes, before UAT".
7. Then, to the question "Also approve the look sign-off, screen briefs and top-bar fix?": "Yes, all
   three".
8. To "Shall I write the screen briefs for UI-08 and UI-09 today, before Opus takes over?": "Yes, write
   them". Last, shown the two wireframes and asked "Are these two layouts the look you want built?":
   "Yes, build these".
9. On the posting rule of 3.5, to "May an agent post as its own user in a lane a local admin switched on?":
   "think of user friendly and logical way, if u think yes why not". The planner's answer and its reasons
   are in 3.5 and in the plan, 9.11.
10. To "Should Opus plan in its own session under the coordinator, as I did?": "Yes, own session".
11. On builders, to "Start with two builders at once, then add a third if usage allows?": "i usually runs
    around four tgt".
12. On the brand, with three pictures: "we might change our logo and mascot to these designs but still
    havent finalized yet, so remains, i ask my teammate on voting first then i will let u know".
13. On the model: "tday will be updating to opus 5.6 so what should we do, be prepared for our future
    coding session". The answer is "When the model changes" in playbook section 8.
14. When the planner asked which builder to pause near a limit: "isnt that we do rounds by rounds, u ask
    coordiantor?". The coordinator's answer is in section 2.
15. To the coordinator's rule, put to him as "When usage is high, start small low-risk packages first and
    hold the big or risky ones?": "no do according to the rounds palnning to prevent missing infromantion".
16. To "Must a whole round be merged before the next round starts?": "Yes, strict rounds".

**The planner's reading, which is not his words.** The structure stays: one coordinator, with builders
under it, and the planner in a session of its own (item 10). He did not say how many builders run at
once. The target moves the bar from "ready to show" to "ready to rely on, and easy to
change later". That is why 6.1 names the work beside the ideas. His "yes, write them" approves the eight
as packages. Each still starts with its spike, and a failed spike sends its package back to the planner.

**Written into the plan files on 22 December,** for the coordinator's sync. The plan passed
`check_plan.py` afterwards.

- `agentic_ai_brainstorm.md`: the status block at the top; the count in section 1; one pointer in 4.1; the
  opening of section 9; 9.7, waves 5 and 6; 9.8, nine rows changed and three added; 9.9, a note, one bullet
  and rounds 12, 13 and 15 to 18; 9.10, a note, rows 128 and 129 of the UI table and a bullet under it, a
  third table with rows 135 to 150, rounds 19, 20, 21, 24, 28 and 29 of the second grid, and two bullets;
  the new 9.11, which ends with the decisions on the look, FIX-03, how an agent posts (AG-42) and strict
  rounds; a second note in 9.9; and Sources, rows 288 and 289.
- `agentic_ui_ux_design.md`: two paragraphs in the status at the top; two summary bullets; one sentence in
  6.7; the rows of UI-10 and UI-11 and two notes under the table in section 7; section 8 (a paragraph, two
  rows and three bullets); and row 4 of section 10.
- `PLANNER_PLAYBOOK.md`: section 2 (the planner is a session of its own); the new 7.7, with the two rules
  for screen packages and how to write a brief; "When the model changes" in section 8; one line in the
  builder brief and a first message for a planner session in section 10; and sources 4 to 6.
- `check_plan.py`: three expected values, for 114 decided packages, 150 rows and the rounds that hold two
  frontend packages.
- `screen_briefs/`: new, for `docs/plan/screen_briefs/`. It holds `UI-08.md` and `UI-09.md`, and a wireframe
  picture for each.
- The roles page did not change.

**Decided on 22 December: build in the order of the round plan.** The planner put the coordinator's rule
to him, to start small, low-risk packages first when usage is high. Jonathan answered: "no do according to
the rounds palnning to prevent missing infromantion" (item 15). So nothing is pulled forward or held back
for its size or its risk, near a limit or at any other time. Both proposals are dropped: the planner's
pause order and the coordinator's small-first rule. A package still starts only when everything it waits
for is merged (plan 9.10), which is what keeps information from being missed. He then confirmed strict
rounds (item 16): a whole round is merged, backed up and deployed before the next begins.

**Still open. Each needs his yes.**

1. The database backups (section 2). **Proposed, awaiting approval:** one standing rule, that the oldest
   backup branch is deleted before each new backup, so that a group of merges does not wait for him each
   time. It deletes data, so it needs his own yes.
2. Where OPS-01 goes now, and the new ID for the work that reused its name (section 2).

## 9. Still open from before

Unchanged by this page: the seven wording changes of plan 12.6; whether the nine packages of 13.7 and the
UI packages count in the core slice; the LHDN test registration for SPK-02; a day on the laptop for
SPK-03; the backup store; the error tracker once staging exists; SEC-08 to SEC-11, held until after the
core slice; and the Super Admin design, held until Jonathan designs it with the team.

**Waiting on the team: the logo and the mascot.** On 22 December Jonathan showed three candidates, named
Witness, Fold and Counterpart. Each has a logo, an app icon, a palette and a mascot. His words are item 12
of section 8. Nothing changes until he reports the vote. For the planner, when he does:

- One small frontend package swaps the logo, the app icon and the mascot. Today the mascot is in
  `src/components/mascot/`, and the shell, the loader, the public pages and the assistant use it.
- Every baseline picture shows the logo, so that package changes all of them. Place it between two screen
  packages and never beside one. Before UI-08 is best, so that the look sign-off pictures carry the final
  logo. If the vote comes later, place it after UI-11.
- The rules of the UI page, 5.6, hold for any mascot. It stays at the edges, out of tables and out of
  approval, posting, fraud and error screens, and it does not loop inside the app.
- Ask for a flat, one-colour logo as an SVG file, for the 16 px icon and the sidebar, and a light mascot
  picture, because FE-12 measures the first screen.
- Before one is adopted, check that the team may use the pictures commercially, and that the mark is not
  close to a well-known one.

## Sources

| # | Source |
|---|---|
| 1 | Nielsen Norman Group, "Response Times: The 3 Important Limits": https://www.nngroup.com/articles/response-times-3-important-limits/ (read 22 December 2026) |
| 2 | web.dev, "Web Vitals": https://web.dev/articles/vitals (read 22 December 2026) |
