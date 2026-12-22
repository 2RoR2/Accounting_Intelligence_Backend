# AccordAI as an agentic-first finance system: design, roadmap and work packages

**Status: Agreed, 16 December 2026. Jonathan approved revision 3, with the answers recorded in 4.9. His
approval reached the planner through the coordinator session. Builder sessions may start from this file, one
package at a time, after the coordinator's readiness check (4.9). Parts marked "new after approval" were
added by the planner to carry out his answers. He approved the email intake design (5.15) later the same
day; the package texts are checked by the coordinator before a builder starts.**

Prepared by the planning session for COS40005 Group 14 (client: SAIC). The backend was read at `origin/features`
commit `6b9d108`; the frontend by file names only. No code was changed, committed or deployed.

This file sits in the untracked `reports/` folder of Jonathan's checkout. It is on no branch, so a builder
session in its own worktree will not see it unless it is given the path or a committed copy.
**Decided (relayed), 17 December (4.11):** the three plan files go into the backend repository through a docs-only
pull request, which the coordinator opens. Until it is merged, the two sentences above still hold.

**Added on 22 December: sixteen packages, the look, and how an agent posts (9.11)**

- **Decided.** Jonathan, typed in the planner session: "yes, write them, and yes for AG-38, AG-39 and SEC-12".
- **Three packages close a gap** between the merged parts of the agent runtime: AG-38, AG-39 and SEC-12.
- **Eleven packages carry eight ideas** that make the product show its proof and its speed.
- **Nine are built before UAT and five after it** (9.10). The fourteen moved no agreed package.
- **The plan now has 131 decided packages,** with FIX-03 and AG-42 below. Counts in sections 4, 13 and 14 are
  records of 17 December.
- **Decided later that day: UI-10 and UI-11 are built before UAT.** Jonathan answered "Yes, before UAT" (9.11). So
  twelve UI packages are built before UAT, and five after it.
- **Decided last that day: three rules for the look.** Jonathan answered "Yes, all three" (9.11). Every screen
  package gets a look sign-off before its merge. Each of UI-08 to UI-16 gets a screen brief before it is built.
  FIX-03, a small package, mends the top bar.
- **Decided that day: an agent posts as its own user, only inside a live tier 2 lane that a local admin owns**
  (9.11). Jonathan left the judgment to the planner. AG-42 builds it, before the first lanes that post.
- **Decided that day: strict rounds, in the grid's order.** A whole round is merged before the next begins, and no
  package is moved for its size or its risk (9.11).

**Added last on 17 December: "Accept all, start". Open points answered, the UI track and a fourth builder (4.11)**

- **Decided (relayed).** Jonathan accepted every recommendation the coordinator put to him, in his words "Accept all,
  start". The whole list is in 4.11. The build starts.
- **Round 1 starts** (9.9). Builder 1: AG-01, then DOC-01. Builder 2: SEC-01. Builder 3: DATA-01, then DOC-02 as its
  own session in the frontend repository. The spikes SPK-01, SPK-04 and SPK-05 run one after another.
- **The open points of 13.7 are answered.** The reset code lasts 10 minutes. There is no error tracker until a staging
  host exists. Backups go to a private store on a free tier that Jonathan creates. A `.claude/settings.json` with deny
  rules is committed in both repositories. The four other additions and the two rules for every package are accepted.
- **Three small additions of section 15 are accepted** (15.9, 15.11): one more route on SEC-03's list, both roles in
  RBAC-05's request check, and the prompt for a fresh code in FE-02.
- **The UI track is decided.** Its page is `agentic_ui_ux_design.md`, beside this file. It has seventeen packages,
  UI-01 to UI-17, and ten are built before UAT. Money shows "RM"; negatives use brackets in statements, reports and
  exports, and a minus sign on screens.
- **A fourth builder owns the frontend** and builds one pull request at a time (9.9, 9.10).
- **The count.** 115 packages are decided: the 98 of earlier that day and the seventeen UI packages. 19 are approved
  in principle. 7 are held: SEC-08 to SEC-11 joined CAP-02, DIG-02 and EINV-04. No package is still proposed.
- **The build before UAT is still about 51 working days** and still 18 rounds (9.10). No agreed package changed its
  round. 75 packages are built before UAT, with three spikes beside them.
- **Still held:** SEC-08 to SEC-11, until after the core slice; and the design of the Super Admin system, until
  Jonathan designs it with the team (10.2).
- **Still open.** The seven wording changes of 12.6, which the relay did not mention. Whether the nine packages of
  13.7 and the UI packages count in the core slice: they are counted apart (9.7). Two steps are Jonathan's: the
  registration for SPK-02, and a day for SPK-03 (10.3).

**Added before that, late on 17 December: sections 13 and 14 decided, six answers, and the build list redone (9.10)**

- **Decided (relayed): section 13.** Jonathan accepted the coordinator's recommendations, in his words "Yes, accept
  all". All nine packages of 13.7 are approved. SEC-03 is deployed only together with FIX-01, and the reset-code fix
  goes into SEC-01.
- **Decided (relayed): section 14.** The five spikes and five more core packages are approved. Sixteen packages are
  approved in principle, each confirmed by its spike's result before it is built. Three are held (14.9).
- **Decided by Jonathan (relayed): six points the team designs itself.** His words: "we will hold teh super admin fro
  now, so ask me adn we will design the whole system". The questions are not sent to SAIC (10.2). The team holds the
  Super Admin role for now. Firm mode comes first after the core, and the viewer role for auditors moves to next.
- **The count at that point.** 98 packages were decided: the 79 of earlier that day, the nine of 13.7, and five
  spikes and five core packages from 14.8. Another 19 were approved in principle, 3 were held, and 4 were still
  proposed (SEC-08 to SEC-11).
- **The core slice is 56.** Jonathan's figure of 52 was counted from 47. Four role packages had joined earlier the
  same day. The nine of 13.7 are built in the core's rounds and counted apart, because the relay did not say that they
  join the slice (9.7).
- **The build list is redone** (9.10). There are 18 rounds before UAT, where there were 17, and about 51 working days
  of building before UAT-01, where there were about 42. No agreed package before UAT changes its round; UAT-01 stays
  last.
- **Still open at that point, and answered since (above).** Five points of 13.7 that the relay did not cover: the
  reset code's figure, the error tracker, where backups are kept, the deny rules, and four additions with two rules.
  Also SEC-08 to SEC-11, which are held since, and the wording changes of 12.6, which are still open.

**Added before that on 17 December: roles (section 15), ten decisions, and the first build list**

- **Decided (relayed).** Jonathan accepted all ten role decisions, in his words "yes accpt all" (15.11).
- **Section 15 is new.** It is the planner's role design, merged here at his request: five kinds of power
  held at a scope, a role-by-action matrix, and what each admin's console holds and must never hold.
- **Nine role packages are decided** (15.9). RBAC-01, RBAC-03, FE-11 and RBAC-05 join the core slice. RBAC-04, RBAC-02
  and FE-10 are next. RBAC-06 and RBAC-07 were later; RBAC-06 has since moved to next (10.2). **The plan then had 79
  packages and the core slice 51.**
- **Three agreed packages change** (15.11): AG-05, FE-02 and SEC-05.
- **One build list** (9.10) covered everything decided at that point, with a round for three builders. It has since
  been redone (above).
- **Still proposed at that point:** the 32 packages of 14.8, the nine of 13.7, and SEC-08 to SEC-11. The first two
  groups were decided later the same day (above).
- **Sources are now section 16.** Rows 269 to 287 are new.

**Added late on 17 December: revision 4, the north star (section 14)**

- **Research and proposals only.** Jonathan asked for the old scope limits to be lifted and for the most
  capable system we can defend. Nothing agreed is changed. The plan was then 70 packages and the core
  slice 47.
- **Fourteen capabilities each have a card** (14.4): the evidence, how we would build it, a confidence
  rating, the cheapest test that would raise it, and the biggest risk. They are ranked in 14.5.
- **Five spikes were proposed as the first work** (14.6). They touch no production file.
- **32 packages were proposed** (14.8): the five spikes, five for the core slice, sixteen next and six
  as a stretch. They were decided later the same day (above).
- **AccordAI already has more than the two sources assume** (14.3). What it lacks most is a fixed
  evidence pack for each piece of agent work, and a close that runs as steps.
- **Eleven decisions were asked of Jonathan** (14.9). Three were first meant for SAIC. All are decided
  (above).
- **Sources are now section 16.** Rows 233 to 268 were new then.

**Added later on 17 December: what a complete SaaS needs, and what is still missing (section 13)**

- **Research and proposals only.** Nothing agreed is changed. The plan was then 70 packages and the core
  slice 47.
- **For UAT the main gaps are:** nobody is told when the system breaks; nothing backs up the database;
  seven things look built and are not (13.3); the AI's evaluation sets run only by hand; builders have
  no instruction file.
- **Nine packages were proposed** (13.7): DOC-01 to DOC-03, FIX-01, FIX-02, OBS-01, OPS-03, EVAL-01 and LEGAL-01. All
  nine were approved later the same day (above). Five additions to agreed packages and two rules were proposed with
  them. All are decided since (4.11).
- **One question on an agreed package.** SEC-03 will refuse more of the Super Admin's screens, and the
  frontend cannot yet open a support session (13.3). It is best settled before SEC-03 is deployed.
- **Oracle:** the software runs on the free Arm server, and the allowance is confirmed at 2 OCPUs and
  12 GB (13.6). The account still does not exist.
- **Sources are now section 16.**

**Added on 17 December: a security review (section 12), and Jonathan's decision on it**

- **Eight security packages are approved** (decided, relayed; 4.10): GOV-01 and SEC-01 to SEC-07. They are
  defined in 9.1 and 9.3 and join the core slice, which was then 47 packages. The plan then had 70.
- **SEC-01 is in round 1** (9.9). A password alone can replace a privileged account's authenticator in the
  code on `features` today (12.2), and SEC-01 closes that.
- **One rule is added for every package** (section 9): a security refusal returns a reason code and a
  request ID that matches the server log, and each security package ships a short debugging note.
- **Held since, to be decided after the core slice (4.11):** SEC-08 to SEC-11. **Still proposed, awaiting
  approval:** the seven wording changes to agreed packages (12.6).
- **Sources moved to the last section**, which is now section 16.

**What changed on approval** (16 December, after revision 3)

- **The plan is Agreed** (4.9). One condition: before each builder starts, the coordinator checks that the
  package is ready to build and sends anything unclear back to the planner. That check replaces an
  independent read of revision 3.
- **Jonathan's five answers are recorded as decided** (4.9): reminders use a fixed template; one Groq
  organisation; one more Oracle attempt, then the MSI Katana; the Katana is the AI box; documents do arrive
  by email.
- **Email intake is planned** (5.15). The planner added it after the approval, and Jonathan approved it
  later the same day, with an intake mode that starts at "staff only". It adds four packages: DATA-06,
  MAIL-02, MAIL-03 and FE-05. The first three joined the core slice, which was then 39 packages. The plan then had 62.
- **Every synthetic customer and supplier address is a plus-address on a team-owned inbox** (5.14).
- **Section 6 is updated.** The AI box is an RTX 4070 laptop GPU with 8 GB. A named Cloudflare tunnel needs a
  domain, so sessions use a quick tunnel behind a key. The mail allowance is confirmed at 300 a day.
- **The export order is researched** (4.8): AutoCount, then SQL Account, then Bukku, then QNE.
- **Section 10 now holds working assumptions and a short list of actions**, with no open question.
- **Updates later the same day** (4.9): `AI_ASSIST` is on; the Oracle home region is Singapore (Singapore),
  because the sign-up form offers no Malaysian region; student and personal inboxes work with
  plus-addresses; the Groq organisation is Jonathan's existing one, with a hosted and a dev project (6.2).

**What changed in revision 3** (decisions and new work relayed by the coordinator session, 16 December)

- **Jonathan's decisions are recorded** (4.5, 4.6): all eight changes are in, with two conditions; no fixed
  dates; three builders at a time; SAIC runs UAT itself; limits are settings with demo defaults (4.7).
- **A core slice is marked** (9.7): waves 0 to 5, 36 packages, with an order for three builders (9.9).
- **A synthetic world and a UAT kit** (5.14): ten fictional companies with labelled documents, so every
  figure can be computed with no real client data.
- **RAG and agentic AI are named and planned** (3.10, 5.13).
- **A laptop GPU as the team's AI box**, the rules on Groq keys and a plain answer on Oracle Free (6.1 to
  6.3).
- **Published figures on where accountants' time goes** (3.11), used to rank the lanes and set targets (7.1).
- **The team's position on SAIC's three questions** (4.8). Section 10 is now working assumptions, with a
  short list to confirm with SAIC.
- **58 packages instead of 42** (section 9): 16 are new.

Revision 2, earlier the same day, added the eight automation changes, the competitor study (3.6 to 3.10) and
13 packages.

**How to read the labels**

| Label | Meaning |
|---|---|
| **Verified** | Read in the code, or on the cited page, on 16 Dec 2026 |
| **Decided** | Jonathan's decision, with the date |
| **Decided (relayed)** | Jonathan's decision as the coordinator session reported it to the planner. His approval of 16 December reached the planner the same way (4.9) |
| **New after approval** | Added by the planner after the approval, to carry out an answer in 4.9. Jonathan approved the email intake design (5.15) later the same day; the coordinator checks each package before a builder starts |
| **Proposal** | The planner's recommendation; open to change |
| **Proposed, awaiting approval** | A new or changed package that Jonathan has not decided on. It is not agreed and is not counted in the 115 decided packages |
| **Decided by Jonathan (relayed)** | An answer Jonathan gave himself on a point first meant for SAIC, as the coordinator session reported it (10.2) |
| **Approved in principle** | Jonathan approved the package. It is confirmed before a builder starts: by its spike's result, or by its own first test (14.9) |
| **Held** | Jonathan decided that it is not built for now. Its text is kept |
| `[n]` | A source in section 16. "snippet only" there means the page was not opened |

---

## 1. Summary

The client wants the product built on agents, with three levels of human involvement. Jonathan wants the AI to
do most of the job and people to keep the part that needs them. This design makes agents the normal doers of
routine finance work and makes people their supervisors, while the books stay under fixed rules that a model
cannot talk its way around.

- **The model proposes, fixed rules decide, code acts.** A model reads documents and suggests. Whether something
  happens without a person is decided by a rule check in code, per action and per company, and every decision is
  logged with its reasons.
- **Most routine items need no person before a daily check** (decided, 4.5). Agents match bank lines, record
  the payments and charges behind them, post regular and known-supplier bills and small receipts, and send the
  first payment reminder. Each of these is a lane with its own limit, switch and evidence. A clean document
  outside those lanes is prepared by the agent and approved by one person instead of two.
- **People keep what needs them:** paying, supplier details, write-offs and reversals, period close, estimates,
  disputes, fraud flags, rule changes and anything over the limit.
- **Review goes by risk.** The daily batch shows the items the risk rules pick plus a random sample, not every
  item (5.10).
- **The workload is measured** (7.1). Today a clean supplier bill takes at least three decisions by two people.
  The target is one decision, or none before the daily check.
- **Agents are users.** Each agent has its own identity in the audit trail, and no identity approves its own
  work.
- **The route is shadow first, lane by lane.** Agents record what they would have done; we compare that with
  what people actually did; a lane is switched on only when the numbers clear a threshold.
- **It fits the hosting we have.** The automatic paths add no model calls, so they work on a free model plan
  and inside Render's 512 MB. A bigger host makes experiments easier but is not required: the MSI Katana with
  Docker, which is also the AI box, or Oracle's free server if one more sign-up attempt works (6.1, 6.3).
- **It is agentic AI with RAG, and says so** (3.10, 5.13). The agents act inside rules. Retrieval makes sure
  that what they read, propose and answer comes from the company's records and from cited guidance.
- **It is proven on a synthetic world** (5.14). Ten fictional companies with labelled documents give every
  measure a known right answer. No real client document is used. SAIC receives a UAT kit and runs UAT itself.
- **Documents arrive by upload or by email** (5.15, decided on 16 December). An emailed bill is checked by
  fixed rules. By default only the company's own staff may send one in, by forwarding it. It is filed like
  an upload when the sender is allowed, and held for a person when not.
- **It fits Malaysian rules as they stand.** No AI law is in force. The design already has what the national
  cyber security agency's framework asks for (human override, agent identity, logs). Two legal questions go to
  SAIC: where records are hosted, and whether documents may be sent to a model abroad (section 3.5).
- **It has a place in the market** (3.6 to 3.10). Local products scan a document into a draft and answer
  questions; none shows limits, a record of what the AI did, or undo. AccordAI should not rebuild e-Invoice,
  SST returns or payroll. The plan exports approved entries as a file that software with those features can
  import (4.8).
- **Its security was reviewed against the OWASP lists** (section 12, 17 December). Eight security packages
  were approved and join the core slice (4.10). The first closes a sign-in weakness in today's code.
- **It was checked against what a complete SaaS product has** (section 13, 17 December). The product
  side is mostly there for UAT. What is missing is the operating side: error reports, backups, a
  runbook, and instruction files for the builders. Nine packages cover that. All nine were
  approved the same day (13.7).
- **It has a north star** (section 14, 17 December). Fourteen capabilities are ranked by value to an
  accountant and by how surely this team can build them. Five short tests come first. Of the 32 packages
  for them, ten are approved, 19 are approved in principle and three are held (14.9).

The work is cut into 131 decided packages: 70 in section 9, sixteen more in 9.11, nine role packages in 15.9,
nine in 13.7, five spikes and five core packages in 14.8, and seventeen UI packages in `agentic_ui_ux_design.md`
(4.11). Another 19 are approved in
principle (14.9). The **core slice** is 56 packages: phases
0 to 3, and five from section 14. Builders start with it, and it already changes the workload. No dates are fixed; the
team builds through the semester break.

---

## 2. Where the system is today

All **verified** in code at `6b9d108` unless marked.

| Workflow | What happens today | Tier today |
|---|---|---|
| Capture and reading: upload, OCR, field extraction, validation, duplicate check | Runs by itself in the queue. A model value is prefilled only if it is printed in the source (`AI_PREFILL=verified`) | 1 |
| Review and approval of a document | An accountant submits; a local admin decides; the approver must differ from the submitter (`own_submission` rule) | 3 |
| Posting a bill or invoice | A local admin posts each one, or a selected batch (`POST_ROLES = {"local_admin"}`) | 3 |
| Posting a scanned receipt | Not possible. The scanned posting path accepts only an approved invoice, bill or credit note | none |
| Bank statement import | A person uploads the file and confirms the import | 3 |
| Bank matching | Exact suggestions are computed. A person confirms each match. Only a local admin can post the payment journal | 3 |
| Account suggestion, Fraud Shield, senior review, risk score, 1-in-20 spot check | Computed by rules; advice only | 1 (advice) |
| AI Inbox | Proposals are rebuilt on every page load and are not stored. Accepting one makes the browser call the normal endpoint as the signed-in person | 3 |
| Month-end close | Checks and the missing-documents list are computed when the page is opened. The request list is copy-only. Only a local admin signs off | 3 |
| Collections | Ageing, stages and reminder drafts are computed. Nothing is sent | 3 |
| Ask | Read-only answers from 27 tools. Off unless `AI_ASSIST` is on | 1 (read only) |
| Payments, tax filing, e-invoice submission | Out of scope in the master plan | none |

Nothing is at tier 2 today. Apart from the extraction queue, no work starts by itself: the AI Inbox API
document says "Nothing runs on the server by itself."

**What is already in our favour**

- Many write functions already take the acting user as an argument: `_submit_document_review(db, user, ...)`,
  `_decide_document_review(db, user, ...)`, `_post_scanned_record(db, user, ...)`,
  `_post_matched_payment(db, user, ...)`. An agent can be passed in as that user.
- The ledger is append-only with reversal, posting uses an idempotency key, and a closed period refuses both
  posting and reversing.
- Confirming a bank match posts no journal. It records a settlement allocation, and it can be reversed with a
  reason until the reconciliation period is completed.
- The Ask tool runner already has the safety pattern we need: strict argument schemas, no tenant argument,
  read-only transactions, a three-call limit and a fallback without a model.
- The suggested expense account is already computed without a model, from the supplier's last 10 posted bills
  (`services/review/account_suggestions.py`). The Bills agent reuses it.
- A baseline exists for bank matching: on the three seeded demo companies, exact-reference matching found 22
  of 131 matches with 0 wrong (`docs/MASTER_PLAN.md`, 16 Nov 2026). That is about 17%, and none of the 46 in
  the food-and-beverage company, whose statement has no reference column.
- The matcher already says why a candidate fits: a rule, a reference match, memory of an earlier match, or a
  similar name and date (`score_candidate` in `services/insights/inbox.py`).
- Reminder wording is already a fixed template per stage, channel and language
  (`services/collections/reminders.py`), and a mail sender exists for sign-in codes and invitations.
- Regular monthly bills are already detected for the missing-documents list (`services/close/missing.py`),
  and the effort study already times people's work (`services/routes/effort/routes.py`).
- Ask already has ratio tools, a cash projection and starter questions for each page.

**What blocks agent actions today**

1. Proposals are not stored, so there is no record of "the agent proposed X and a person accepted it".
2. `audit_logs` has no agent, policy, model or undo fields, and no append-only trigger. No application code
   updates or deletes it, but the database would allow it.
3. `users.role` allows only `super_admin`, `local_admin` and `accountant`. There is no identity for an agent.
4. There is no autonomy setting anywhere. `workspace_settings` has no tier or limit columns.
5. The job queue (`pending_jobs`) is for documents only; `document_id` is required.
6. Supplier memory matches exact names only (`security/supplier_memory.py`, 36 lines).
7. A supplier record holds no bank details. A changed bank account is seen only by Fraud Shield, on the
   document (`FS-BANK-CHANGE`).
8. A scanned receipt cannot be posted at all, so no receipt lane is possible until a posting path exists.
9. Nothing suggests an account for a bank line. The table `bank_coding_suggestions` exists, but no code writes
   to it. Recording a bank charge (`record_bank_expense`) takes the HTTP request, not an actor.
10. Nothing is ever sent to a customer. The reminder module says it produces "copy only", and the mail sender
    carries only sign-in codes, reset codes and invitations.

---

## 3. What the research says

Six research briefs sit in the team's shared notes folder (`agentic-research-1` to `-6`), each with a
"could not verify" list. The points below are the ones this design rests on. Sections 3.6 to 3.10 were added
in revision 2, and 3.11 in revision 3.

### 3.1 What finance products ship today

| Work | Who does it this way | Mr Pai's tier |
|---|---|---|
| Bank lines matched at high confidence, with a page to review them afterwards | Xero `[4]` | 2 |
| Supplier invoices posted with no person, above a confidence level the customer sets | Vic.ai `[5]` | 1 to 2 |
| Bills created automatically, but approval still goes to people | Ramp `[2]` | 3 for approval |
| Journal entries and accruals offered as a proposal to accept | SAP `[6]`, Microsoft `[1]` | 3 |
| Releasing payments; changing a supplier's bank details | Every AP tool reviewed `[3][8][9]` | 3, always |

Details worth copying, all **verified** on the vendor pages:

- **Microsoft's reconciliation agent** `[1]`: every reconciled item can be undone from an activity list; an admin
  sets daily or monthly limits; "the agent doesn't run until you confirm the settings"; Microsoft may update the
  model without notice.
- **Ramp's bill agent** `[2]`: it creates a bill automatically only after the vendor's recent bills were coded
  without edits (after 2, after 1, or immediately). It does not when the vendor is excluded, history is thin, a
  duplicate is possible or a fraud alert is open. "Automatic creation does not approve a bill or bypass any
  approvers."

One survey figure: 77% of finance leaders are comfortable with agents having some autonomy; 14% support full
autonomy in critical decisions `[10]`.

### 3.2 Ways to place work in a tier

- **The Hackett Group's three tiers** `[12]` match Mr Pai's. Placement asks three questions: can the output be
  checked against a source of truth, how far would a systematic error travel, and who relies on the result.
- **Cloud Security Alliance** has a six-level scale `[13]` and a promotion model `[14]`: an agent moves from
  "recommend, a person approves everything" to "act, then notify" only after a minimum time at the lower level,
  accuracy above 95%, a clean incident record and a person's sign-off. "Any significant incident triggers
  automatic demotion."
- **Autonomy is a design choice separate from capability** `[15]`: a capable agent can still be built to ask
  first.
- **The ASEAN Guide on AI Governance and Ethics** `[48]` (2024, voluntary; verified) names the same three
  levels: human-in-the-loop (the AI only recommends), human-over-the-loop (people supervise and can intervene)
  and human-out-of-the-loop (the AI executes with no human override). These are Mr Pai's tiers 3, 2 and 1. The
  Guide says systems with high severity and probability of harm should be human-in-the-loop. Our tier 1 is
  stricter than the Guide's third level: every tier 1 action keeps an undo and the kill switch.

### 3.3 Evidence on what goes wrong

- **AccountingBench** `[19]` (verified in a browser): models closing a real company's books were within 1% of a
  CPA in the first months, then drifted more than 15% away. They passed the reconciliation check by "inventing
  false transactions or pulling in unrelated ones". One could not remove its own duplicate postings and carried
  on. Three models could not close a single month. Lesson: a model must never have free write access to a
  ledger, and passing a balance check is not proof of correctness.
- **Rule of Two** `[22]`: an agent that reads untrusted input, sees private data and can change state needs
  supervision. Invoices, emails and bank descriptions are untrusted input.
- **Prompt injection and memory poisoning** `[23][24]`: OWASP's guidance is to treat documents as untrusted,
  enforce limits in code, require approval for high-impact actions, and never let an agent's own output feed
  its memory.
- **Small models and multi-step tool use** `[20]`: on the Berkeley function-calling leaderboard, 4B-class models
  score 22% at best on multi-turn tasks. These figures were not re-checked.
- **Simple beats clever** `[17][18]`: Anthropic and OpenAI both advise fixed workflows with single model calls
  where the steps are known, and agent loops only where they are not.

### 3.4 What auditors and regulators expect

- **ISA 315 (Revised 2019)** `[27]`: the auditor must identify the IT applications behind the financial
  statements and understand their controls. An agent that posts entries is one of them.
- **COSO** published internal-control guidance for generative AI in February 2026 `[28]`, the **UK FRC**
  published guidance on generative and agentic AI in March 2026 `[29]`, and the **AICPA** issued a practice aid
  in October 2026 `[30]`. Only summaries were read.
- **Singapore's IMDA framework for agentic AI** `[16]`: prefer limits enforced in code over prompts; an agent's
  permissions never exceed the delegating person's; approval checkpoints for irreversible actions; watch for
  rubber-stamping; deny by default when the approval process fails; roll out gradually.
- **EU AI Act**: bookkeeping is not in the high-risk list `[32]`.

### 3.5 Malaysia

The full brief is `agentic-research-4-malaysia.md` in the notes folder. **Malaysia has no AI-specific law in
force.** What binds this product today is record-keeping, tax and data-protection law. AI guidance is
voluntary, and Bank Negara and Securities Commission rules bind only the firms they license.

**Law (verified in the text of each Act)**

| Rule | What it says | What it means here |
|---|---|---|
| Companies Act 2016, s.245 `[33]` | Keep records that "sufficiently explain the transactions and financial position"; make entries "within sixty days of the completion of the transactions"; retain seven years; the Registrar may require records kept abroad to be produced in Malaysia | The agent log is part of what explains a transaction, so it is kept seven years. The Close agent can flag documents nearing 60 days unposted |
| Income Tax Act 1967, s.82 `[49]` | Seven years; entries "within sixty days of each transaction"; electronic records "readily accessible and convertible into writing"; "All records that relate to any business in Malaysia shall be kept and retained in Malaysia" | Where production data is hosted is a legal question for SAIC and its clients, not only a technical one. An export that a client can keep in Malaysia helps (AG-22) |
| PDPA as amended in 2024, s.129 `[38]` | The ministerial whitelist is gone: s.129(1) is deleted, and "A data controller may transfer any personal data of a data subject to" a place outside Malaysia on the stated conditions | Sending invoice data that names people to a model API abroad needs a documented basis first |

**Guidance (voluntary unless stated)**

- **PDP Commissioner, DPIA Guideline** (April 2026) `[50]`, verified: an impact assessment is required when
  processing is "expected to involve more than 20,000 data subjects", or more than 10,000 for sensitive
  personal data "including financial information data".
- **PDP Commissioner, ADMP Guideline** (April 2026) `[51]`, verified: among its best practices, "AI must not be
  relied upon as the sole factor when making policies and/or decisions concerning a data subject".
- **NACSA AI Systems Cyber Security Framework** (2026) `[52]`, verified: it defines agentic AI and memory
  poisoning, and says organisations should ensure "that humans can review outputs, challenge decisions,
  intervene, and override or make decisions when necessary, particularly for high-impact or critical AI
  applications". The document does not say whether it is mandatory; a law-firm note says it is not, for now
  `[53]`.
- **NACSA's chief executive**, reported 28 July 2026 `[54]`: agents need a traceable identity, a responsible
  owner, minimal and time-limited permissions, a kill switch, and human approval for high-impact actions such
  as financial transfers. A press report of remarks; not re-checked.
- **National Guidelines on AI Governance and Ethics** (MOSTI, September 2024) `[34]`: seven principles;
  developers are encouraged to monitor, document risks and build an emergency shut-off. Secondary source.
- **AI Governance Bill** `[35][55]`: the consultation ran from 10 to 31 July 2026 and proposed three risk tiers
  (unacceptable, high, low). On 29 October the Bill was reported complete, to be tabled by early 2027. Both
  verified on the cited pages. It is not law.
- **AI Malaysia Berhad** took over the role of the National AI Office on 28 July 2026 `[56]`, verified.
- **Bank Negara** lists agentic AI as an emerging technology in its RMiT FAQ `[36]`. This binds licensed
  financial institutions, not software vendors.
- **Malaysian Institute of Accountants:** no AI guidance was found. Malaysia applies the international
  auditing standards as issued `[57]`, so ISA 315 applies to our clients' auditors.
- **e-Invoice** `[58][75][76]`: mandatory in phases since August 2024. On 30 August 2026 the tax authority
  raised the exemption threshold from RM 1 million to RM 3 million of annual turnover, from 1 September 2026.
  A buyer may ask for rejection within 72 hours of validation. Out of scope today.
- **Evidence Act 1950, s.90A** `[59]`: a document produced by a computer "in the course of its ordinary use"
  is admissible. This supports keeping system documentation and tamper-evident logs. Not re-checked.
- **Sarawak:** no AI ordinance was found. SAIC sits under the Sarawak Digital Economy Blueprint 2030, and a
  Sarawak AI Blueprint 2026-2030 was reported as being written in October 2026. Not re-checked.
- No Malaysian or ASEAN text written specifically for AI agents was found beyond these. Singapore's `[16]` is
  the nearest full framework.

**What this changes in the design** (the planner's reading; not legal advice)

1. Agent identity, least privilege, human approval for high-impact actions, a kill switch and logs were
   already in the design. They now have Malaysian sources behind them.
2. Where production data is hosted becomes a question for SAIC before any real client uses the system.
3. Before real client documents go to a model API abroad, SAIC or the client needs a transfer basis, contract
   terms with the provider, a line in the privacy notice, and an impact assessment if the thresholds are met.
   Until then the plan uses demo data.
4. The Close agent gains a check for documents nearing the 60-day entry rule.
5. The audit pack keeps a list of agent incidents (pauses, step-downs, reversals), in case the Bill brings
   incident reporting.
6. Customers' contact addresses are personal data. Automatic reminders would pass through the mail provider
   the system already uses for sign-in codes, which is based abroad. That needs the same basis as point 3
   before a real customer is emailed (added in revision 2).

### 3.6 Competitors: what their AI does alone, and how it is controlled

`docs/COMPETITOR_AND_AI_ROADMAP.md` (24 November 2026) already compares features and prices. This section adds
what that document did not cover: how much each product lets its AI do without a person, and which controls it
shows. Research passes opened the vendors' own pages on 16 December 2026 (brief 5 in the notes folder).

How to read it: "not shown" means not on the pages opened, which is not proof that a feature is missing.
Figures in quotation marks are the vendors' own claims and are unaudited. The QNE rows also use the N3 AI
Accounting page that Jonathan captured on 16 December.

**Malaysian market: AI and controls**

| Product | What the AI does | Does it act without a person? | Controls shown for the AI |
|---|---|---|---|
| QNE N3 `[62][64]` | "Quinny" answers questions with ratios and a cash-flow forecast and offers ready-made question cards. QuickScan turns bills and payment vouchers into draft entries | No. The help page tells the user to check the details and click Convert. The marketing page says it "records, categorizes and reconciles" | None shown: no limits, no log of AI actions, no undo. The API has bulk approval of bills, journals and payments `[63]` |
| SQL Account `[65]` | AI Easy Scan reads invoices, receipts and vouchers, takes documents by WhatsApp, assigns an account code and warns of duplicates | No: "Once confirmed, the system completes the entry automatically" | A confirm step |
| AutoCount `[67]` | AI SmartScan fills in the transaction from a scan | No. The user amends and saves (help page from 2024) | None shown |
| Bukku `[69]` | Not sold as AI: document data extraction and "smart bank recon" | No. The user clicks Create, and bank matches need confirming | None shown |
| Financio `[71]` | "A.I. Scan", described as OCR | Not stated | None shown |
| Xero, as sold in Malaysia `[72][73]` | JAX reconciles high-confidence bank lines, follows up payments, captures documents and answers questions | Yes for bank lines. Elsewhere it "asks for your approval before it acts" | A switch per bank account; each automatic match labelled Rule, Match, Memory or Prediction; a review page with "Remove & Redo"; an audit trail |
| QuickBooks Online, as sold in Malaysia `[74]` | Suggests categories and matches on bank feeds; a chat in beta, in English only | No: "You stay in control, deciding whether to take action" | Review of each suggestion |
| **AccordAI today** | Reads documents and checks each value against the page; suggests bank matches and accounts; fraud and duplicate rules; Ask | No. Everything that posts needs two people | Two-person review, period locks, an append-only ledger |
| **AccordAI in this plan** | The same, with agents that prepare, match, post and remind inside lanes (5.5) | Yes, lane by lane, under limits the firm sets, after shadow evidence | Limits, sampled daily review, a stop switch, a tamper-evident log of every agent action, undo |

**Malaysian market: price, compliance and a way in**

| Product | Price and what is metered | e-Invoice, SST, payroll | Way in for an outside agent |
|---|---|---|---|
| QNE N3 `[62][63]` | RM 62 to 500 a month billed yearly (RM 80 to 600 monthly). Meters: users, AI credits (800 to 20,000 a month), scans (RM 100 per 1,600) | e-Invoice in every plan; SST forms; payroll and POS in the family. Claims ISO 27001 and 75,000+ businesses | An open API that creates bills, journals, payments and bank reconciliations. Sold as a yearly add-on |
| SQL Account `[65][66]` | Cloud RM 79 or 109 a month, RM 60 per extra user. Easy Scan is free until 28 February 2027. Desktop licence prices are not published | e-Invoice in the cloud plans; SST; its own payroll product | A REST API. Keys come from support, there is a setup fee, and an on-premise copy needs an always-on server |
| AutoCount `[67][68]` | Cloud RM 70 to 180 a month. Scans RM 10 per 200 credits | MyInvois built into every plan; SST; its own payroll product | A cloud API with public documents and self-service keys, 100 requests a minute. The desktop API is narrower |
| Bukku `[69][70]` | A free plan, then RM 35 to 135 a month. Unlimited users. 50 to 300 extractions a month | e-Invoice in every plan with no fee per submission; payroll by file import | An open API on any paid plan at no extra charge, 600 requests a minute, no webhooks |
| Financio `[71]` | RM 50 or 85 a month. Meters: e-invoices and scans per month | e-Invoice, SST returns, payroll with EPF, SOCSO and EIS | None shown |
| Xero `[72]` | USD 7 to 82 a month. The AI add-on is USD 5 on the lower plans | e-Invoice through a partner on the Peppol network | An API that is free up to 5 connections, then paid |
| QuickBooks Online `[74]` | Four plans; the ringgit prices could not be confirmed | e-Invoice through a partner on Peppol | An API exists; its position in Malaysia is unclear |
| **AccordAI** | No price. A student project on free and low-cost hosting | No e-Invoice submission, no SST return, no payroll, ringgit only | None today. INT-01 proposes an export |

**AI-first products elsewhere** (vendor pages, opened 16 December 2026; see also 3.1)

| Product | Runs without a person | Stays with a person | Controls shown |
|---|---|---|---|
| Intuit QuickBooks agents `[78][79]` | Nothing that posts. Its payments AI suggests a reminder schedule "which you can review before approving" | Every posting: "All category and matching suggestions must be approved by you or your Advisor before any transaction can be posted" | A review feed with explanations; undo of a reconciliation. Users asked for a single switch to turn the AI off `[91]` |
| Xero JAX `[73][80]` | "Over 60%" of bank lines reconciled automatically, with about 96% not corrected afterwards (Xero's figures, April to July 2026); payment follow-up plans | Everything else | As in the first table |
| BILL `[81]` | Matching receipts to card spending; chasing a supplier's tax form and, at high confidence, accepting it | Bill coding is "not final until the bill is approved by a user"; payments | Undo; an AI on/off setting and an AI activity log, both added in 2026 after the agents shipped |
| Digits `[83]` | High-confidence items are "posted automatically"; claims "96.2% Zero-Touch Transactions" | Low-confidence items, on a review checklist | A confidence score per item; a review checklist; an activity log |
| Rillet `[82]` | Claims 99.7% of transactions post automatically and over 95% of bank lines match automatically | Its assistant "never modifies financial data or sends communications without explicit approval" | An approval card per action; an audit trail |
| Pilot `[85]` | Claims a month-end close with "zero human intervention"; no accuracy figure is published | Accountants review the finished books | Decisions are logged |
| Puzzle `[84]` | Claims 85 to 90% of transactions categorised automatically | Close work is approved before it posts | An audit log; AI credits per plan |
| Sage Intacct `[86]` | Outlier detection returns a flagged entry to the person who submitted it | Bills from AI are drafts | Import preview and rollback |
| Booke AI `[87]` | Sits on top of QuickBooks or Xero: "adds the ones it's sure about to your books and asks you about the rest" | The rest | Rules in plain language; the reason is shown |
| Basis `[88]` | Prepares close, tax and audit work for accounting firms | Review of each entry | Each entry shows the data used, the reasoning and a confidence level |

**What the tables show**

1. **Reversibility draws the line everywhere.** Matching, categorising, receipt matching and chasing documents
   run alone. No product lets an agent approve a bill or release a payment.
2. **There are two camps.** Intuit asks for approval on every posting. The newer ledgers (Digits, Rillet,
   Pilot) post by a confidence score and advertise how little a person touches. Xero sits between them, with a
   switch per bank account.
3. **Nobody publishes the rule.** No vendor states the confidence level, the limit or how automatic work is
   sampled. The customer has to trust the score.
4. **Controls arrived late.** BILL added its on/off setting and activity log after its agents had shipped
   `[81]`, and QuickBooks users complained that AI could not be turned off `[91]`.
5. **In the Malaysian products, AI means scanning into a draft, plus a question box.** A person still confirms
   every entry, and the pages show no limits, no record of what the AI did and no undo.
6. **Scanning is now cheap.** RM 10 for 200 scans at AutoCount, free until February 2027 at SQL, bundled at
   Bukku. Reading documents well is no longer something to sell by itself.
7. **Compliance is bundled.** Every local product includes e-Invoice at no extra cost. The exemption threshold
   also rose from RM 1 million to RM 3 million of annual turnover on 1 September 2026 `[75][76]`, so small
   businesses are no longer pushed into e-invoice software by the rule.

**Benchmarks, for scale.** Ardent Partners' 2026 figures for accounts payable teams, read on a sponsor's
page, give an average cost of USD 9.90 to process an invoice against USD 2.67 for the best teams, and 19.9% of
invoices needing an exception against 11.8% `[89]`. These are mostly large companies outside Malaysia. A
vendor-run test in April 2026 found the best model completed 79.2% of 101 accounting tasks, and was weakest on
reconciliation and close `[90]`. No benchmark for Malaysian small businesses was found.

### 3.7 How firms and finance teams work with AI today

From brief 5. Most figures are from vendor-run surveys in which people report on themselves.

**What is automated and what stays human**

- **Large audit firms:** agents collect data, review evidence and write first drafts; a person verifies and
  signs. EY's agents assign tasks and raise review notes inside its audit platform; KPMG ran more than 100
  agents on one live audit beside a traditional audit `[98]`.
- **Small and mid-size practices:** almost all use AI somewhere (98% in one survey), yet only 21% have an AI
  policy `[92]`. Of firms that do have a policy or guidance, 57% require a professional to review all AI
  technical output `[93]`. Agentic AI is still rare: 15% of professional services organisations used it in a
  late-2025 survey `[94]`. The surveys do not measure which steps firms keep human.
- **Finance teams:** chief financial officers report spending 26% of the week checking AI output, and 5% would
  send an AI-written board report unreviewed `[95]`; 97% call human oversight critical `[96]`.
- **Malaysia:** 44% of 1,049 small businesses say they actively use AI, and 21% can see an accurate real-time
  picture of their finances `[77]`. A national study calls digital adoption "broad but shallow", with manual
  back offices `[107]`. The Audit Oversight Board notes that major audit firms are deploying AI `[108]`.
  **Gap:** nothing was found that measures what small Malaysian bookkeeping practices automate. SAIC's own
  accountants are the nearest evidence, so that is a question for them (section 10).

**How AI work is reviewed in practice**

- Three patterns exist: a confidence gate with undo (Xero), approve everything (QuickBooks), and autonomy that
  is earned from history (Vic.ai, Ramp; 3.1).
- A practitioner's record `[99]`: log the inputs, the proposed entries, each human change with its reason and
  the named person who accepted. Sample the confident items, not only the exceptions. Review from time to time
  the rules the tool has inferred. Run it in parallel for a few cycles first.
- ACCA, December 2026 `[97]`: each agent needs its own identity, limits and a named owner, with the same
  authorisation and segregation of duties as people. Good candidates are frequent, cheap to check and easy to
  reverse.

**What auditors expect of entries posted automatically**

- Testing journal entries is mandatory, and a revised fraud standard, ISA 240, applies to periods beginning on
  or after 15 December 2026 `[100][101]`. If a tool picks the sample, the file must show the population was
  complete.
- An international guide of November 2026, read through a news report, warns that AI can repeat one mistake
  across many records and that tools should be tested against known answers `[102]`.
- **The planner's inference:** an auditor will want a complete export of journals that shows who posted each
  one (a person or a named agent), the rule and model version in force, who approved the limits, and logs that
  cannot be edited.

**What goes wrong**

| What happened | Lesson taken into the design |
|---|---|
| QuickBooks sent payment reminders to customers who had already paid (user reports, August 2023) `[91]` | Check live payment status at the moment of sending (5.5, `reminder.friendly`) |
| About 4% of Xero's automatically reconciled lines are corrected later (Xero's own measure) `[73]` | Sample the confident items too (5.10) |
| An agent deleted a production database during a change freeze `[110]` | Limits live in permissions and code, not in prompts (5.11) |
| Business email compromise reached 74% of organisations in a 2025 survey; more than RM 7.5 million was lost in Malaysia from 2023 to mid-2025 `[109]` | Supplier and bank details stay with a person |
| People given a more accurate AI reviewed less carefully `[103]`; being asked to correct suggestions made people accept more wrong ones `[104]` | Do not rely on "a person checks everything". Measure the checking, and send people fewer, riskier items (5.10) |
| Auditors in an experiment discounted work prepared by AI and reviewed by a person `[106]` | Record exactly who did what (5.10) |

### 3.8 Where AccordAI wins, loses, and should not compete

**Proposal**, the planner's reading of 3.6 and 3.7.

**Where it can win**

- **Autonomy by rules the firm sets and can read.** No product in 3.6 publishes its rule. Ours is the lane
  table in 5.5, with limits the firm chooses.
- **Evidence before autonomy.** A lane goes live only after it has agreed with the firm's own accountants in
  shadow, and the report is kept.
- **A record of what the AI did.** Every agent action is logged with the rule that allowed it, cannot be
  edited, and can be undone. Among the local products, none shows this.
- **Checks the others do not show:** each value checked against the page, agents as separate users, period
  locks, and tax that is never calculated by a model.
- **Bank statements.** QNE's and SQL's scanners cover bills, receipts and vouchers `[64][65]`. AccordAI
  already imports statements and matches them.
- **Built for a firm that supervises client companies.** SAIC sets the ceilings; each company sets its own
  limits inside them.

**Where it loses today**

- No e-Invoice submission, SST return, payroll, stock, fixed assets, foreign currency or point of sale.
- No live bank feeds, which need agreements with banks.
- No installed base, dealers, support desk or certification. QNE, SQL, AutoCount, Bukku and Financio each
  claim between 75,000 and 400,000 customers `[62][65][67][69][71]`.
- Price: a complete ledger costs RM 35 to 180 a month, and Bukku has a free plan.
- Scanning alone is no longer a reason to buy (3.6, point 6).

**Where it should not compete**

- **e-Invoice, SST returns and payroll.** They are bundled, regulated and change often. Connect to software
  that has them. **Proposed on 17 December (14.2):** reading the e-invoices a company receives is
  planned as N7. Sending them stays out unless Jonathan decides otherwise (14.9).
- **Bank feeds, stock and point of sale.** The same reasoning.
- **Being the ledger for a company that already has one.** Send approved entries to that ledger instead.

**The choice this raises** (now a working assumption: 4.8 and section 10)

| Option | What it means | For | Against |
|---|---|---|---|
| A. Stand alone | AccordAI keeps its own ledger, as today | Nothing new to build; the demo works | Competes on features it lacks with products that cost RM 35 a month |
| B. Agent layer only | AccordAI reads, decides and writes into the client's existing software, and keeps no ledger | Fits what clients already use and pay for | A large rebuild; tied to each vendor's API and fees; two of the seven products show no easy way in |
| C. Both, export first | AccordAI keeps its ledger as the place where agent work is checked, and sends approved bills and journals one way to the client's software | Small first step (INT-01); the control design is unchanged; compliance stays with the other product | Entries exist in two places, so a reversal must be exported too |

**The planner recommends C, and it is now the team's working assumption** (4.8). The first step is a file
export, which needs no vendor account (INT-01). Which product to support first is the one part that needs
SAIC, from what its clients use. By ease of entry on the pages opened: Bukku, then AutoCount, then QNE (which
has the richest API, sold as an add-on), then SQL Account.

### 3.9 Ideas taken from the study

**Proposal.** Each idea names where it came from, what it gives us and which package carries it.

| # | Idea | Seen at | What it gives us | Package |
|---|---|---|---|---|
| 1 | Label every automatic match with its basis, and let the reviewer filter by it | Xero `[73]` | The reviewer checks the weakest basis first. Our matcher already produces the labels Rule, Match, Memory and Similar | AG-11 stores them; AG-17 and FE-02 use them (changed) |
| 2 | Report the share of automatic items that nobody corrected, over a rolling period | Xero `[73]` | One honest quality figure per lane | AG-32 (new) |
| 3 | Make "items no person touched" the headline number | Digits `[83]` | A workload measure people understand at once | Section 7.1; AG-32 (new) |
| 4 | Approve the reminder schedule and wording once; then reminders go out by themselves | Xero `[80]`; Intuit reviews the schedule first `[79]` | Removes the most repetitive message from people's day | AG-31 (new) |
| 5 | Check whether the customer has paid at the moment of sending | The QuickBooks failure in 3.7 `[91]` | Avoids the one reminder mistake that embarrasses a client | AG-31 (new) |
| 6 | Send a bill to a person when it is outside the supplier's usual amount | BILL `[81]` | A cheap independent check on a regular bill | AG-29 (new) |
| 7 | A low-value limit for receipts that the admin sets, off by default | BILL `[81]` | Small receipts stop queuing for approval | LED-01, AG-30 (new) |
| 8 | Ready-made question cards by topic, with each ratio explained | QNE `[62]` | Ask becomes useful to someone who does not know what to ask. The ratios and the cash projection already exist in our code | ASK-01, FE-04 (new) |
| 9 | Meter AI use per company | QNE credits, AutoCount scan credits, Puzzle credits `[62][67][84]` | SAIC can see cost per client, and could price by it later | AG-23 (changed) |
| 10 | One view across client companies for the firm | QNE's partner dashboard `[62]`, Digits, BILL `[81][83]` | SAIC sees every client's lanes, overdue reviews and pauses in one place | AG-33 (new); a full working queue is left for later |
| 11 | Run on top of software the client already has | Booke AI `[87]`; the local APIs in 3.6 | Compliance stays with the other product; AccordAI does what it is good at | INT-01 as a file export (changed in revision 3); INT-02 for an API, on hold |
| 12 | An AI on/off switch and an activity log from the first release | BILL and Intuit added or lacked them `[81][91]` | Trust on day one | Already in AG-03 and AG-05; no change |
| 13 | A named human owner for each agent | ACCA `[97]` | Someone answers for each lane | AG-05 (changed): the admin who switches a lane on is recorded as its owner |
| 14 | Sample the confident items; review the rules the tool has learnt | Practitioner guide `[99]` | Catches a lane that is quietly wrong | AG-17 (changed); AG-27 lists its learnt patterns for removal |
| 15 | Export every journal with a person-or-agent flag | Auditors' journal testing `[100]` | The auditor can test the whole population | AG-22 (changed) |
| 16 | Test against known answers, and again after any change | The auditing guide `[102]` | Evidence that survives a model update | Already in AG-13 and AG-23; no change |

**Considered and left out for now**

- **Documents by WhatsApp** (SQL Account): useful locally, but it needs a paid business messaging account.
- **Learning from other companies' behaviour** (Xero's "Prediction"): it would mix clients' data, against our
  tenant separation and the personal data rules in 3.5.
- **Many-to-one matching and "match and adjust"** (Rillet): these stay tier 3 proposals from the Investigator.
- **An agent builder for customers** (QNE's AI Studio, Xero): a lane here is a reviewed code file, on purpose.
- **Voice confirmation** (QNE): only a video title was seen.

### 3.10 How we pitch it

**Proposal**, for Jonathan to edit.

> Every accounting product now has an AI assistant. In the Malaysian products we studied, it scans a document
> into a draft or answers questions, and a person still confirms every entry. Their pages show no limits, no
> record of what the AI did and no way to undo it. The overseas products that do act alone decide when by a
> confidence score they do not publish. AccordAI works the other way round. Agents do the routine work inside
> rules the accounting firm sets: which kind of item, up to what amount, checked how often. Every action is
> logged with the rule that allowed it and can be undone. A lane is switched on only after it has agreed with
> the firm's own accountants in a trial run. Paying, supplier details, period close and judgement stay with
> people.

**The two terms SAIC asked about** (added in revision 3)

- **Agentic AI** is software that carries a task through by itself inside limits. It works out the steps,
  uses the system's own functions, acts, and records what it did. Ours are the Bills, Bank, Close,
  Collections and Controls agents and the Investigator (5.7). Each is a user in the audit trail, and fixed
  rules decide what it may do without a person.
- **RAG (retrieval-augmented generation)** means the system looks things up before it reads, answers or
  proposes. It fetches the records or passages that matter and hands them to the model with the task. The
  result then rests on our data and can point to it, not on what the model happens to remember. AccordAI
  uses it in four places (5.13): the same supplier's earlier bills guide the reading and coding of a new one;
  supplier names are matched from exact, to near-match, to meaning; Ask answers from company policy and
  Malaysian guidance with the passage cited; and the Investigator looks up how similar exceptions were
  settled.

> In one line for SAIC: the agents do the routine work under rules the firm sets, and retrieval makes sure
> that what they read, propose and answer comes from the company's own records and from cited guidance.

**The evidence behind it**

- Asking people to check everything works badly. Finance chiefs report spending a quarter of the week checking
  AI output `[95]`, and people check less carefully as the AI gets better `[103][104]`.
- Bounded automation works in production. Xero reports over 60% of bank lines reconciled automatically with
  about 96% left uncorrected `[73]`.
- The gains measured so far are real but modest. In a field study of 79 firms, accountants using AI moved
  8.5% of their time away from data entry and closed the month 7.5 days sooner, as a correlation `[105]`.
- Agents with no bounds still fail at real work. The best one completed 2.5% of real freelance projects in a
  2025 test `[111]`.
- The profession asks for exactly these controls: an identity, limits and a named owner per agent `[97]`, and
  a journal record an auditor can test `[100]`.

**What we should not claim**

- No study compares supervised agents with assistants head to head. The claim the evidence supports is
  narrower: bounded agents cut the checking of routine items and concentrate attention on exceptions, provided
  the confident items are sampled and every action can be reversed.
- "Mostly correct" is still wrong in accounting `[97]`. We promise rules, records and undo, not perfection.
- We do not do e-Invoice, SST returns or payroll. We export to software that does.
- RAG does not make a model right. It makes an answer checkable, because the passage is shown. Part of it
  exists today and part is planned (5.13), and the pitch should say which is which.
- Our own figures are replay evidence from synthetic data (5.14) until real accountants have used the system.

### 3.11 Where accountants' time goes, and what that means for the lanes

Added in revision 3. Jonathan asked for published figures on where the time goes, to rank the lanes and to
set targets we can defend. The research brief is `agentic-research-6` in the shared notes folder.

**What was found.** Each row says what kind of evidence it is. "Vendor" means the company that ran the
survey sells automation, so read it as a claim.

| Work | Figure | Who was measured | Kind |
|---|---|---|---|
| Typing and coding transactions | AI users moved about 8.5% of accountant time out of routine data entry, served 55% more clients a week and closed the month 7.5 days sooner | 277 accountants surveyed; field data from 79 small and mid-sized firms, all clients of one AI accounting vendor | Measured, as a correlation `[105][144]` |
| Typing and reconciling | 25 hours a week on manual data entry and reconciliation | 630 US firms with 10 to 99 staff | Vendor survey `[140]` |
| Spreadsheets | 11.9 hours a week | 1,000 US small-business owners | Vendor survey `[140]` |
| Core accounting work | Only 44% of the working week | 1,000 UK accountants and bookkeepers | Vendor survey `[140]` |
| Bank and cash reconciliation | The largest month-end task: 20 to 50 hours a month | 100 finance staff, mostly mid-sized firms | Vendor survey `[139]` |
| Month-end close | Median 6.4 calendar days; best quarter 4.8 or fewer; worst quarter 10 or more | 2,300 organisations, 2018 | Measured benchmark, old `[138]` |
| Supplier bills | USD 9.84 and 8.2 days per invoice on average; 18.4% of invoices hit an exception; the best teams cost and take about one fifth | Accounts-payable departments, mostly larger firms, 2025 | Measured benchmark `[137]` |
| Late payment in Malaysia | 71 days late on average, the longest in South-East Asia; 23% of Malaysian firms report delays over 90 days | 1,196 firms in five countries, 2026 | Survey, read in a news report `[141]` |
| Chasing payments | Over a quarter of small firms spend up to an hour a week | 800 firms in Australia and New Zealand | Vendor survey `[143]` |
| Tax compliance in Malaysia | 174 hours a year | A standard case-study company, 2020 | Measured, old `[142]` |

**What was not found.** No measured figure exists for bookkeeping hours in small Malaysian firms, for time
spent chasing documents or payments here, or for e-Invoice compliance hours. No independent study shows that
reminders shorten payment times; the only figures are vendors' own `[143]`. The US dollar costs come from
larger firms and do not transfer to a Malaysian SME. The ratios do: about one bill in five hits an exception
on average, and about half that in the best teams `[137]`.

**The ranking this gives (proposal)**

| Rank | Where the time goes | Strength of evidence | Lanes and agents that answer it | Phase |
|---|---|---|---|---|
| 1 | Typing and coding bills, receipts and bank lines | Strongest: one field measurement plus three surveys | `bill.prepare`, `bill.known_supplier`, `bill.recurring`, `receipt.small`, `bank.charge` | 3 and 4 |
| 2 | Bank reconciliation | One vendor survey; it is also part of rank 1's 25 hours | `bank.match.reference`, `bank.match.unique`, `bank.payment` | 3 |
| 3 | Month-end close | Measured, but it is the result of ranks 1 and 2 more than a task of its own | Close agent; the "agent postings reviewed" check | 4 |
| 4 | Bills that hit an exception | Measured in larger firms | Investigator, with similar past exceptions (5.13) | 4 and 5 |
| 5 | Chasing clients for documents | Opinion surveys only | `request.document`; the Close agent's missing-documents list | 4 |
| 6 | Chasing customers for payment | Few hours, but a large effect on cash in Malaysia | `reminder.friendly` | 4, last |
| 7 | Tax and e-Invoice compliance | One old measurement | Out of scope; reached by export (4.8) | none |

**What changes in the plan**

- **The order was already right.** The core slice (phases 0 to 3) covers ranks 1 and 2, and the reminder,
  which saves the fewest hours, goes live last.
- **Small receipts and bank charges move to the front of phase 4.** They are rank 1 work.
- **Targets get a ceiling.** About 18% of bills hit an exception on average, and about half that in the best
  teams `[137]`. A touchless rate above roughly 80% for bills is therefore not a sensible promise for a new
  system. Section 7.1 now states targets per item type.
- **Reading quality is the lever.** Most lanes need every field of a document verified (5.5). Section 7.1 adds
  that share as a measure, and 6.3 plans a test of better OCR against it.

---

## 4. Decisions

### 4.1 The tier rulebook

**Decided** by Jonathan, 16 December 2026. Summary: agents prepare everything; nothing that moves money or
changes who gets paid happens without a person; agents earn the right to post gradually, supplier by supplier,
through measured accuracy.

**Never without a person approving first**

- Paying, or releasing a payment.
- Adding a supplier, or changing a supplier's bank details.
- Posting into a closed or locked period.
- Write-offs, credit notes, and reversing an approved entry.
- Changing the chart of accounts, tax codes or approval rules.
- Anything over an amount limit that SAIC sets.
- Submitting, cancelling or rejecting an e-invoice. **Added on 17 December (decided, relayed; 14.9).**
- Approving its own work. The agent is its own user in the audit trail, so segregation of duties stays real.

**Tier 1: automatic, because none of it touches the ledger**

- Reading documents, extracting fields, suggesting the account and tax code.
- Flagging duplicates and possible fraud, and chasing missing documents.
- Drafting journal entries, reminders and close checklists, as drafts only.
- Matching a bank line when the amount and reference match exactly. This changes the reconciliation status, not
  the books, and can be undone.

**Tier 2: the agent posts, a person checks afterwards**

Invoices from a known supplier that the agent has coded the same way several times before, where all of these
hold: every extracted value passed the check against the page; there are no fraud or duplicate flags; the
amount is under the limit; the period is open. An accountant reviews these in a daily batch. A mistake is fixed
with a reversing entry, never by deleting the record.

**Added on 22 December (9.11).** The posting code lets an agent post only inside a live tier 2 lane that a
local admin owns, and it records the agent as the one who posted. AG-42 builds it.

**Tier 3: everything else.** A person approves each entry, as today.

**How we get there.** Shadow mode first: the agent records what it would have posted, we compare that with what
the accountants approved, and a workflow or supplier moves up only once its accuracy clears a threshold. It
drops back automatically if errors return.

**Revised on 16 December.** Jonathan agreed to the eight changes in 4.5, with two conditions (decided,
relayed by the coordinator session). Where 4.5 differs from the text above, 4.5 applies. The "never without a
person" list is unchanged, except that "an amount limit that SAIC sets" is now a setting with a demo default
(4.7).

### 4.2 Hosting

**Decided** by Jonathan, 16 December 2026 (relayed through the coordinator session): the team will create an
Oracle Cloud free account itself; SAIC has said nothing about hosting.

- The Oracle server is a **team staging and experiment host only**. Demo or synthetic data only. No real SAIC
  client data until SAIC formally approves a host.
- **Handover must be easy.** The same image and configuration must move to an SAIC-owned account or another
  host unchanged. Secrets live in environment variables, never in the image.
- **The production host and account owner are SAIC's decision.** It is on the list to confirm with SAIC
  (10.2).
- **No surprise bills.** Do not assume a pay-as-you-go upgrade unless Jonathan approves it.
- **Revision 3:** Jonathan's sign-up failed once. Section 6.1 says whether Oracle is workable.
- **Decided (relayed), 16 December:** one more attempt, with the checklist in 6.1. If it fails, Oracle is
  dropped and the MSI Katana with Docker is the staging host, under the same conditions (4.9).
- **Update, 16 December (relayed): the home region is Singapore (Singapore).** The sign-up form offers no
  Malaysian region; Kulai is not on it (6.1). Staging records therefore sit outside Malaysia. That is
  acceptable only because staging holds synthetic data. The home region cannot be changed later.

### 4.3 How to build it: the approaches considered

| Approach | What it is | Trade-off |
|---|---|---|
| **A. Agent runtime inside the backend** (chosen) | A registry of actions, a rule engine for tiers and an agent log, in plain Python on Postgres. People and agents call the same actions | We write the runtime ourselves. In return the limits and the log live inside the system of record, there is one source of truth, and there are no new dependencies |
| B. An agent framework inside the backend (LangGraph with a Postgres checkpointer, or Pydantic AI with DBOS) | The framework supplies approval pauses, checkpoints and tracing | New dependencies on a service that peaks near 415 MB of 512 MB; a second state store beside the audit log; LangGraph re-runs a step from its start on resume, so every step before the pause must be safe to repeat `[45]` |
| C. A separate agent service that calls the API, or an MCP server driven by an outside agent | The backend stays as it is | This is "an LLM plugged in afterwards", the thing Mr Pai asked us not to build. Limits would be enforced outside the books, and it needs a second service |

**Proposal: approach A.** It was put to Jonathan on 16 December and not objected to; the coordinator session
also noted that it still wins on auditability with a bigger host. It keeps two doors open: the action registry
uses the same risk labels as MCP tool annotations (read-only, destructive, idempotent), so an MCP adapter can be
added later, and DBOS can be added later if crash recovery of long runs becomes a problem. If Mr Pai names a
specific agent platform, this choice should be revisited.

### 4.4 The planner's calls inside the rulebook

These are **proposals** that fill gaps the rulebook leaves. Jonathan saw the first six on 16 December.
Points 12 to 19 came out of an independent read of the first draft. Points 1, 6 and 12 were changed by the
revision in 4.5 and are shown as they now stand. Point 5 was rewritten in revision 3 (4.6 point 6).

1. **The payment journal after a bank match is a tier 2 lane** (changed, see 4.5 item 3). It records a payment
   the bank has already made. It pays nobody.
2. **The daily batch can be checked by an accountant or a local admin. Only a local admin reverses**, as today.
   An accountant who finds a mistake flags it, which raises a reversal request for the admin.
3. **In tier 2 the approval record is written by a separate "Controls" identity** that applies the fixed rule
   check and records the rule version. The Bills agent prepares and submits; it never approves.
4. **Only approvals by people count** towards "coded the same way several times" and towards supplier memory.
   An agent cannot build its own track record.
5. **Limits have two levels, and both start from demo defaults** (changed in revision 3; the figures are in
   4.7). The platform admin can edit the ceilings: the amount limit, the small-items limit and the lowest
   sample rate. Each company's local admin sets its own figures inside them, with the daily caps. A lane
   stays off for a company until its local admin has confirmed the figures.
6. **One kind of message is sent automatically** (changed, see 4.5 item 7; Jonathan agreed on 16 December):
   the first payment reminder, from an approved template, to the customer's address on file. Everything else
   that leaves the company stays a draft that a person sends.
7. **Supplier level is automatic; each lane's switch is manual.** A supplier qualifies when, on its
   last 3 bills in a row, people approved and posted exactly what the agent had proposed beforehand, with no
   field edited. History from before shadow mode shapes the proposal but does not count towards the 3. A local
   admin switches a lane on for the company after its shadow report shows at least 95% agreement over at least
   50 decided items and no would-be-automatic item where the person decided differently.
8. **If nobody reviews the daily batch for 2 working days, tier 2 pauses** until the backlog is reviewed.
9. **Agents are rows in `users` with a new role `agent`** that cannot sign in.
10. **Shadow comparison runs as a nightly job**, not as hooks inside the posting code.
11. **On the 512 MB host, agent jobs take turns with OCR** on the single worker.
12. **A clean document is prepared by the agent and approved by one person** (changed, see 4.5 item 1). Any
    other document keeps the two people it has today: the accountant fixes and submits, a local admin approves.
13. **A person who accepts a proposal becomes the actor.** The action runs as that person, under the same role
    rule as the screen it replaces. The agent is recorded as the proposer.
14. **A document a person has edited is not clean.** It is not eligible for tier 2 or for agent submission. A
    correction is what the second person exists to check, so it follows the normal path.
15. **Two kinds of evidence, kept apart.** Replay evidence comes from seeded or labelled demo data, where the
    right answer is known. It is enough for the project demo and is labelled as replay. Live evidence comes
    from a company's own accountants and is required before that company switches a lane on.
16. **A demo reset wipes that company's agent history too**, by the reset script's existing pattern. The export
    in AG-22 is the lasting copy.
17. **Drafts and chasers are stored proposals**, not a new kind of record.
18. **The rule on supplier bank details stays as a ceiling for any future field.** Today a changed bank account
    appears only as a Fraud Shield flag on the document, which already blocks tier 2.
19. **No tax code is suggested for scanned bills yet**, because they carry none today. That part of the
    rulebook applies once they do.
20. **Automatic paths are called lanes.** A lane is one named way for an action to run without a person
    approving first. Each lane has its own conditions, limit, switch, evidence and sample rate (5.5), so one
    can be paused or widened without touching the others.

### 4.5 Revision: more automation

**Decided (relayed), 16 December 2026: yes to all eight rows, with two conditions.** The coordinator session
reported Jonathan's answer, and his approval of this revision confirms it. Each row changes his rulebook of
the same day or a call in 4.4. His direction, relayed earlier: "i need my system to turn into automated ai
for most of the job and some still needed and stays for human".

**The two conditions**

- **(a) Small receipts are narrower and slower to go live.** By default the `receipt.small` lane leaves out
  receipt types with special tax treatment, entertainment being the example given, and spending that looks
  personal. The list is in 4.7. The lane stays in shadow for 100 decided items, not 50, and is sampled at
  1 in 3 for its first 100 live items.
- **(b) The automatic first reminder is built, and goes live last**, as row 7 already planned.

**Why the first draft was not enough** (all verified in the code or the master plan)

| In the first draft | Why it removed little work |
|---|---|
| A bank match was automatic only with an exact reference | That rule finds 22 of 131 matches on the three demo companies, and none of the 46 in the food-and-beverage company, whose statement has no reference column |
| A clean bill outside the safe set still went through an accountant and then an admin | At least three human decisions by two people: submit, approve, post |
| The daily batch had a person mark every item | The work moved from before posting to after posting without shrinking |
| Payment journals, bank charges, receipts and reminders stayed with people | These are the most repetitive items in a small company's month |
| No measure counted human steps | Nothing showed whether the workload fell |

**The changes.** The "never without a person" list in 4.1 is unchanged.

| # | Change | What 4.1 or 4.4 said | Now | Main guard |
|---|---|---|---|---|
| 1 | The agent prepares, one person approves | The accountant submits; a local admin approves, then posts | For a clean document the Bills agent submits. A local admin approves and posts in one step, with the page, the verified fields and the journal in front of them. Any other document goes to an accountant first, as today | The agent never approves. The existing 1-in-20 spot check still sends some clean documents to an accountant first. Approval time and approve-without-opening are measured |
| 2 | Wider bank matching at tier 1 | Only "when the amount and reference match exactly" | Also when the amount is exact, this is the only open item and the only unmatched line of that amount, the date is within 7 days, and the payee name agrees | Status only, and undoable. Its own switch and evidence. Checked at a higher sample rate while new |
| 3 | Recording the payment at tier 2 | Tier 3 (4.4 point 1) | In phase 3, for one bank line that settles one posted bill in full | The limit, the daily caps, the batch and reversal. The bill was approved earlier and the bank has already moved the money |
| 4 | Repeating items at tier 2 | Tier 3 | Bank charges and interest lines, and a supplier's regular bill when it is within 10% of its usual amount | Only history made by people counts. Charges and interest sit under the small-items limit |
| 5 | Small receipts at tier 2 | Tier 3 | Receipts at or under the small-items limit (RM 100 by default, 4.7), leaving out the receipt types in condition (a) | Receipts cannot be posted at all today (section 2), so a posting path comes first. Duplicate and bank-line checks. A higher sample rate |
| 6 | The batch is reviewed by risk | "An accountant reviews these in a daily batch" | The reviewer checks the items the risk rules pick plus a random sample (1 in 10 in Jonathan's example). The rest are listed and can be opened | A wrong item in the sample raises that lane to every item. The lowest rate allowed is a platform setting (4.7) |
| 7 | The first reminder is sent automatically | Reminders are "drafts only"; nothing leaves the company (4.4 point 6) | The first-stage payment reminder goes by email, from a fixed approved template, to the customer's address on file. A request for a missing document is emailed only to the company's own people | It is the one automatic action that cannot be undone, so it goes live last, with its own evidence, caps and stop rules (5.5). Later reminders, disputes and anything sent to a supplier stay with a person |
| 8 | A workload measure and target | None | Human steps and minutes per item, before and after, with a target (section 7) | The baseline is measured first (AG-02) |

**Which packages carry each row.** Row 1: AG-28, with the one-step approval in AG-06 and FE-02. Row 2:
AG-25. Row 3: AG-26. Row 4: AG-27 and AG-29. Row 5: LED-01 and AG-30. Row 6: AG-17. Row 7: AG-31, after
MAIL-01. Row 8: AG-02 and AG-32.

**What stays with a person, in one list:** paying or releasing a payment; adding a supplier or changing a
supplier's details; write-offs, credit notes and reversals; closing, locking and signing off a period;
judgement estimates such as accruals, provisions and tax positions; disputes and every reminder after the
first; dismissing a fraud flag; changing the rules, the limits, the chart of accounts or tax codes; anything
over the limit; and approving the agent's own work.

### 4.6 Delivery decisions

**Decided (relayed)**, 16 December 2026. These reached the planner in a message from the coordinator session,
not from Jonathan directly. They are written here as he is reported to have decided them. His approval of this
revision confirms them.

1. **All eight changes in 4.5: yes**, with two conditions (4.5).
2. **No fixed dates.** The team builds through the semester break. Every package stays in the plan, and a
   **core slice** (phases 0 to 3) is marked for builders to start with (9.7).
3. **House rule 8 is reworded** as AG-14 proposes, because the new wording is what lets the workload fall.
4. **Three builder sessions at a time.** The coordinator session reviews each pull request. Jonathan approves
   each merge.
5. **SAIC runs UAT itself and has no accountants for shadow sessions.** The team delivers the system
   UAT-ready: a guide, test accounts for each role and company, scripted scenarios with expected results, and
   replay evidence labelled as replay (5.14, UAT-01).
6. **SAIC has proposed no limits.** Limits are built as settings with demo defaults that the planner proposes
   (4.7), clearly marked as defaults to change.
7. **Mr Pai gave no specific scope.** SAIC wants the team to research widely and build something impressive
   with AI in accounting. Jonathan answers SAIC's questions for now. So section 10's SAIC list is now the
   team's working assumptions, with a short list of what truly needs SAIC.
8. **Real client documents are out of scope.** The system is built, tested and shown on synthetic data only
   (5.14).

### 4.7 Demo default limits

**Proposal.** These are **defaults to change**. They ship as prefilled settings so that nothing waits for
SAIC. The planner found no Malaysian figures to derive them from, so they are judgement. AG-02 reports what
share of the demo bills, receipts and bank lines falls under each one, and the figures should be reset from
that report.

| Setting | Demo default | Platform ceiling (default) | Used by |
|---|---|---|---|
| Amount limit, per item | RM 1,000 | RM 5,000 | `bank.payment`, `bill.known_supplier`, `bill.recurring` |
| Small-items limit, per item | RM 100 (Jonathan's example) | RM 300 | `receipt.small`, `bank.charge` |
| Sampling floor: the lowest share of automatic items a person must check | 1 in 10 (Jonathan's example) | A company may check more, never less | The daily batch (5.10) |
| Sample while a lane is new (its first 50 live items) | 1 in 5 | | The daily batch |
| Sample for small receipts (their first 100 live items) | 1 in 3 | | `receipt.small` |
| Daily cap, per lane and company | 20 items | 50 items | Every tier 2 lane |
| Daily cap, total value posted by agents per company | RM 5,000 | RM 20,000 | Every tier 2 posting lane |
| Automatic messages a day | 20 per company, 100 across the platform | The mail plan's allowance (6.2) | `reminder.friendly`, `request.document` |
| Review lapse before tier 2 pauses | 2 working days | 5 working days | 4.4 point 8 |
| Two people above an amount | Off. RM 5,000 when a company switches it on | | `bill.prepare` (4.8) |
| Receipt types kept out of the small-receipts lane | Entertainment; gifts and donations; fines and penalties; anything coded to an owner's or director's account; a merchant no person has posted for this company before | A company may add types, and may remove one only with a note of the reason | `receipt.small` (4.5, condition a) |

How the two levels work now (this replaces "no default" in 4.4 point 5):

- The platform ceilings are a row that the platform admin can edit. They start at the values above.
- Each company starts with the demo defaults. A lane still cannot go live until that company's local admin
  has looked at its figures and confirmed them. That confirmation is what makes the admin the lane's owner.
- A company figure above the platform ceiling is refused.

### 4.8 The team's position on SAIC's three questions

**Proposal**, for Jonathan to use when he answers SAIC. Each is a working assumption in section 10.

**1. Should AccordAI sit on top of the client's accounting software, or replace it?**

Both, export first (option C in 3.8). AccordAI keeps its own ledger, because that is where agent work is
checked, limited and undone. It then hands approved entries to the software the client already uses.

- **INT-01 in plain words:** a one-way export. After a bill or journal is approved and posted in AccordAI, the
  system writes a file of those entries in the layout the other product's import screen accepts. A person
  imports the file there. Nothing comes back, and nothing is exported twice.
- **The first step costs nothing.** It is a file, not a connection: a general journal file (CSV and Excel)
  first, then one layout per product. No vendor account, API key or trial is needed to write these files.
  Checking one inside the real product needs a copy of that product: the client's, or a trial or free plan
  where the vendor has one.
- **Which products take a file of supplier bills and of journals.** Checked on the vendors' own pages on 16
  December, because the earlier order was a guess:

| Product | Supplier bills by file | Journals by file | Cost and conditions | The vendor's own count of users |
|---|---|---|---|---|
| AutoCount | Yes: "AR/AP invoice" in the built-in Import From Excel `[146]` | Yes: "Journal Entry" `[146]` | None stated. The template comes from a download link or the installer | "≥ 240,000 companies" `[163]` |
| SQL Account | Yes: its XLS and MDB import tool has purchase templates `[145]` | Yes: journal voucher samples `[145]` | Master files import free. Importing transactions costs the user or dealer money unless each file has fewer than 100 rows `[145]` | "More than 320,000 companies" `[163]` |
| Bukku | Yes: up to 500 bills or cash bills a file, in a Simple or an Extended template `[160]` | Yes: up to 500 journal entries a file `[148]` | None stated | None on its home page |
| QNE Optimum | Yes: "Supplier Bills" through its IO import `[147]` | Not stated on the page | The template must first be exported from inside QNE. The page is from 2023 and covers the desktop product, not N3 | "75,000+ businesses" for N3 `[163]` |

- **The order (proposal): AutoCount, then SQL Account, then Bukku, then QNE.**
  - AutoCount first: it takes both kinds of file with no stated cost, and its base is large.
  - SQL Account second: it claims the largest base, but a file of 100 rows or more needs its paid import, so
    a busy client pays SQL or its dealer. Our export will not split files to get under that rule.
  - Bukku third: clear public templates for both kinds, on a smaller base. It is a web product, so it is the
    easiest one for the team to test.
  - QNE last: its layout cannot be written without a template taken from inside the product.
  - The user counts are each vendor's own claim. No independent figure for Malaysia was found. SAIC's answer
    on what its clients use overrides this order (section 10).
- **Later, and only if SAIC wants it:** a direct connection through one vendor's API (INT-02, on hold). It
  may need a paid or trial vendor account, so it needs Jonathan's approval.

**2. Is one approver enough?**

Yes by default, with an optional second person above an amount.

- **Verified in the code:** a company may have several local admins. The database allows it and the seat
  limit is 10 by default. Roles are set by the seed, though: there is no screen to change a role, and a local
  admin cannot add another local admin. An accountant submits and a local admin approves and posts; a local
  admin cannot submit an Inbox document. Fraud Shield already flags "same person submitted and approved".
- **Recommendation:** for a clean document the agent prepares and one local admin approves (4.5 item 1). A
  company can switch on "two people above RM X". A document at or above X then takes today's path: an
  accountant submits it and a local admin approves it. It works with a single local admin, because the second
  person is the accountant. It is off by default, and RM 5,000 is the suggested figure (4.7).
- The agent never counts as one of the two people.
- **Decided (relayed), 17 December:** X is the company's stored approval limit,
  `validation_rules.approval_limit_amount`, which is empty until a company sets it. AG-05 reads it, and no
  second setting is added (15.11).

**3. What is a first-stage reminder, and how does the agent send it?**

- **In plain words:** the first, polite note to a customer whose invoice has just gone past its due date:
  "Invoice 1042 for RM 1,250.00 was due on 3 December. If you have already paid, please ignore this." It makes
  no demand and no threat. Later stages are firmer, and those stay with a person.
- **How people do it with n8n.** n8n is a workflow tool. A typical template runs every weekday morning, reads
  a sheet of invoices and sends staged emails at 3, 7 and 14 days overdue `[155]`. It works, but the sheet
  has to be kept up to date by hand, and nothing checks the bank before sending. Accounting products
  offer the same staged reminders on a schedule the user sets `[158]`.
- **How the agent does it natively.** The Collections agent reads the ledger and the bank lines itself. Fixed
  rules decide whether and when: the invoice is posted and at least 3 days overdue, the latest bank import is
  fresh, no unmatched receipt could be this customer's payment, there is no promise or dispute note, and the
  caps are not reached (5.5). The message is a **fixed approved template** with only the details filled in
  from the books: the customer's name, the invoice number, the amount and the due date. There is one template
  for each language the company uses, and the language is a setting on the customer record. No model is
  called on the way to sending. It goes out through the application's existing mail sender (6.2). Every send
  is logged and listed in the daily batch, and one wrong reminder pauses the lane.
- **Decided (relayed), 16 December: no model-written wording is sent unread** (4.9). The AI may still draft a
  personalised reminder, as the Collections agent does today, and a person reads and sends that one. The
  reason is in 5.11: text a model writes could carry something from a document or a customer note out of the
  company. Revision 3 had let the agent choose among approved variants of greeting and tone. That is
  removed, because the decision allows only the details to change.
- **Is an n8n or webhook hook worth adding?** Not now. Later, a small signed webhook (events such as
  "reminder sent", "batch ready" and "lane paused") would let a client's own n8n, Zapier or Make listen to
  AccordAI without us running another service. Hosting n8n ourselves would add a service that needs roughly
  320 MB to 2 GB of memory `[155]`. The webhook is listed under "Later" in section 8.

### 4.9 Approval, and Jonathan's answers of 16 December

**Decided (relayed), 16 December 2026.** The coordinator session reported that Jonathan approves revision 3 as
Agreed, and passed on his answers to the five questions only he could answer. The planner did not hear them
from him directly, so they are written here as reported.

**The condition.** Before starting each builder, the coordinator checks that the package is ready to build
and sends anything unclear back to the planner. This replaces the independent read that revision 1 had and
revisions 2 and 3 did not.

**His answers**

| # | Question | Answer | Where it is carried out |
|---|---|---|---|
| 1 | Approve revision 3? | Yes, with the condition above | The status line |
| 2 | May a model write a reminder that is sent unread? | No. An automatic reminder is a fixed approved template with only the details filled in: customer name, invoice number, amount and due date. The AI may draft a personalised version, and a person sends that one | 4.8, 5.11, AG-31 |
| 3 | Groq keys | One Groq organisation, with the five members invited. Each member uses a personal key for their own development and testing. Hosted services use the organisation's key. No rotating of personal keys to pool limits. Later the same day: the organisation is Jonathan's existing one, with a "hosted" and a "dev" project (update 6 below) | 6.2 |
| | Paying Groq at UAT | Stay on the free plan. Pay-as-you-go with a hard monthly cap of about USD 5 only if the free plan blocks UAT, and only with Jonathan's explicit yes at that time | 6.2 |
| 4 | Oracle | Try once more with the checklist in 6.1. If it fails again, drop it: the MSI Katana with Docker is staging, and Render stays the live host | 6.1, OPS-01 |
| | The AI box | The MSI Katana. Its GPU is confirmed as an RTX 4070 Laptop GPU with 8 GB of dedicated memory, not a 4060. It stays on Windows with Ollama installed natively, with no Linux. It is on only during test, UAT and demo sessions, and Groq is the fallback. Remote access goes through a Cloudflare Tunnel behind an access key; Ollama is never exposed directly | 6.3, BOX-01 |
| | `AI_ASSIST` | On in the Render dashboard. The coordinator first saw only the key name; Jonathan confirmed the value later the same day | 6.2 |
| | Mail | `BREVO_API_KEY`, `BREVO_FROM_EMAIL` and `UAT_TEST_EMAILS` are also set on Render. Reminders and requests use the existing Brevo sender | 6.2, AG-31 |
| 5 | "Documents from many senders" | Yes: documents arriving by email from many supplier addresses, and testers beyond the five team members | 5.14, 5.15 |

**Email rules for the synthetic data (decided, relayed)**

1. Test accounts, which are the role logins, use the team's own and student email addresses, as today.
2. Every synthetic customer and supplier email is a plus-address on a team-owned inbox, for example
   `name+supplier-x@gmail.com`, so nothing ever reaches a stranger. Student Microsoft 365 accounts were to
   be checked for plus-addressing first; Jonathan has since confirmed that they work (updates below).
3. Brevo's free daily allowance is budgeted, because sign-in codes and invitations share it (6.2).

**Working assumptions while SAIC has not answered (decided, relayed).** They are listed against each open
point in 10.2: synthetic data only, so a model service abroad is fine for now and the local-model path stays
ready; SAIC runs UAT and the team delivers it UAT-ready; our default limits and wording, editable in
settings; SAIC owns production at handover and receives the Docker image, a deployment guide and the seed
data; and the export order is researched instead of guessed (4.8).

**What the planner added to carry these out (new after approval)**

- **Email intake** (5.15), in four packages: DATA-06, MAIL-02, MAIL-03 and FE-05. None is in wave 0. Jonathan
  approved 5.15 later the same day, with the intake mode added (updates below).
- **Small changes to packages that have not started:** DATA-02, DATA-05, MAIL-01, AG-17, AG-31, UAT-01,
  OPS-01, BOX-01, BOX-02 and INT-01. Each change is described in the package.

**Where the planner's reading goes beyond his words**

- **Reminder language.** There is one fixed template per language, and the language is a setting on the
  customer record that a person sets. No model chooses it.
- **Personal keys.** Read as each member's own Groq account. A key made inside the team organisation draws
  on the team's quota, so it would not be a separate allowance (6.2). Update 6 below settles it: heavy
  personal testing stays in members' own organisations, and testing inside the team's goes through the
  dev project.
- **Fixture uploaders that never sign in** stay on a reserved test domain. They are neither customers nor
  suppliers, and no mail is ever sent to them.
- **How email arrives** is the planner's design (5.15): a dedicated team mailbox read over IMAP for staging
  and UAT, with a provider's webhook on the company's own domain left for production.

**Updates later the same day (relayed by the coordinator)**

1. **`AI_ASSIST` is on** in the Render dashboard. Jonathan confirmed it (6.2).
2. **Oracle's sign-up form offers no Malaysian region.** The home region is Singapore (Singapore) (4.2, 6.1).
3. **The Groq organisation was to come later.** Item 6 replaces this. Jonathan will hand the coordinator
   the team's email list (10.3).
4. **Student and personal emails both work, plus-addresses included.** Jonathan confirmed it for every team
   member. Both may be used for test accounts and for synthetic senders and contacts (5.14). Real addresses
   stay out of the repository. They reach the system only through environment variables or seed
   configuration that is not committed.
5. **Email intake (5.15) is approved**, with one addition from the coordinator: a per-company intake mode.
   "Staff only" is the default. A local admin may switch a company to "staff and known suppliers", and the
   switch is logged. A company's own address routed through a provider's webhook is noted for later.
6. **Groq.** Jonathan invited the four other members as Developers into his existing organisation, not a
   separate one. It is to be renamed for the team, with a "hosted" project for Render and a "dev" project
   with a lower limit. Members' heavy personal testing stays in their own organisations (6.2).

### 4.10 Security decisions of 17 December

**Decided (relayed by the coordinator session), 17 December 2026.** After the security review in section 12,
Jonathan approved all eight core security proposals. His words, as relayed: "approve all 8". The planner did
not hear them from him directly.

1. **Approved: GOV-01 and SEC-01 to SEC-07.** They are packages like any other (9.1 and 9.3) and join the
   core slice: 47 packages, in a plan of 70.
2. **Placement** (proposed by the coordinator, accepted by Jonathan). Wave 0: GOV-01, SEC-01, SEC-02, SEC-03
   and SEC-04. SEC-05 after AG-08. SEC-06 after AG-06 and MAIL-02. SEC-07 after AG-13.
3. **SEC-01 is in round 1**, with AG-01 and DATA-01 (9.9), because the authenticator weakness is in the code
   on `features` today (12.2). The later rounds are re-balanced.
4. **SEC-08 to SEC-11 stay for later.** They remain proposals (12.6).
5. **A rule for every package.** Every security refusal returns a reason code and a request ID that matches
   the server log, and each security package's pull request adds a short "how to debug this" note.

**Where the planner's reading goes beyond his words**

- **The count is 70, not 74.** The planner's report of 17 December said that approving the eight would make
  the plan 74. That figure wrongly counted the four later proposals as well. Eight approved packages make
  70. SEC-08 to SEC-11 would make it 74 if they are approved later.
- **The seven wording changes to agreed packages in 12.6 are not part of "all 8".** They stay proposed. One
  matters soon: SEC-06 has no screen until the call-back form is added to FE-02.
- **How the rule in point 5 is met** is the planner's design, for the coordinator to adjust:
  - A security refusal answers in the shape the code already uses for coded errors, with the ID added:
    `{"detail": {"code": "...", "message": "...", "requestId": "..."}}`. The code is a fixed upper-case
    name. The message is plain words and never holds a secret or a database detail.
  - The same ID is in an `X-Request-ID` response header and on the server's log line for the refusal,
    beside the code.
  - SEC-01 writes the helper, `security/refusals.py`. SEC-04 adds the middleware in `main.py` that gives
    every request its ID and keeps it on `request.state.request_id`. The helper reads it from there, and
    makes the ID itself until SEC-04 is merged. The two packages are built side by side, so this name is
    fixed here.
  - A package applies the rule to the refusals it adds or changes: a failed or limited sign-in, a refused
    recovery, a missing permission, a request for another company's data, a refused upload, a held approval,
    an action the policy engine refuses. Other refusals get the header from the middleware, and take the
    body shape when the package that owns their file next edits them.
  - The debugging note is one file per security package, `docs/security/debug/<package id>.md`: the codes
    the package can return, what each means, how to find the request in the log by its ID, and how to
    reproduce the refusal locally. The pull request links to it.
- **Verified in the code on `origin/features` for this:** no request ID exists today; coded errors already
  use `{"detail": {"code", "message"}}` (the rate limiter and the read-only support refusal in `main.py`);
  rate limits are kept in the `auth_rate_limits` table; backup codes have a table with a used-once guard.
- **Order on shared files** (9.8). On `main.py`: SEC-04, then SEC-03, then AG-03. On the sign-in routes:
  SEC-01, then AG-03. On the `Dockerfile`: SEC-02's install line, then OPS-01. On the schema file and the
  document routes: SEC-06 after MAIL-02. On `services/extraction/lite/structure.py`: SEC-07, then RAG-02.
- **Five package texts were tightened when they moved into section 9**, because the code or the ownership
  table required it. None changes what a package is for.
  - **SEC-01** needs no schema change (verified, above), so it can run beside AG-01.
  - **SEC-02** also edits `scripts/render_build.sh`. Render installs from that script, not from the
    `Dockerfile` (verified in `render.yaml`), so a lock file used only in the image would not protect the
    hosted backend.
  - **SEC-04** removes raw exception text from `main.py` only. The other 13 places are in files that other
    packages own, and most pass on a validation message. They are listed for a later sweep. SEC-04 also
    takes the unused session-timeout setting, because sessions are issued in `main.py`.
  - **SEC-06** puts the hold in the review decision in `services/routes/documents/routes.py`, where people
    approve, as well as in the agents' action.
  - **SEC-07** also needs MAIL-02, for its email cases. Its retrieved-passage case is written but skipped
    until RAG-03 exists.

### 4.11 Decisions of 17 December (last): "Accept all, start"

**Decided (relayed), 17 December.** Jonathan's words, as the coordinator session reported them: "Accept all, start".
He accepted the list of recommendations the coordinator put to him. The letters are the coordinator's. The planner did
not hear him directly.

| # | Decided (relayed) | Where it is written |
|---|---|---|
| A1 | The three plan files go into the backend repository through a docs-only pull request. The coordinator opens it once these decisions are recorded. The relay did not name the three. The planner takes them to be the three plan pages in `reports/`: this file, `agentic_roles_design.md` and `agentic_ui_ux_design.md` | The header of this file |
| A2 | Round 1 starts. Builder 1: AG-01, then DOC-01. Builder 2: SEC-01. Builder 3: DATA-01, then DOC-02, in the frontend repository as its own session. The spikes SPK-01, SPK-04 and SPK-05 run one after another, not all at once | 9.9, 9.10 |
| A3 | Two rules apply to every package: each pull request adds `docs/specs/<package id>.md`, and the definition of done in 13.4, point 4, applies | The rules at the top of section 9; 13.7 |
| A4 | A `.claude/settings.json` with deny rules is committed. DOC-01 adds the backend's and DOC-02 the frontend's | DOC-01 and DOC-02 (13.7); 13.4, point 9; 9.8 |
| B1 | The reset code lasts 10 minutes | SEC-01 (9.1); 13.7 |
| B2 | Four additions: AG-14 writes the runtime page, RAG-03 the RAG page, AG-23 meters tokens and cost, and OPS-01's uptime check runs from outside the host | Each package's own text; 13.7 |
| B3 | No error tracker until a staging host exists; the choice is made then. OBS-01's builder works without a client library until that answer | OBS-01 (13.7); 10.3 |
| B4 | Backups go to a private store on a free tier that Jonathan creates. The coordinator brings two or three options when OPS-03 is close | OPS-03 (13.7); 10.3 |
| B5 | SEC-03's readiness check includes the one-line refusal of the Super Admin's reach into stored permissions | SEC-03 (9.1); 15.9 |
| B6 | RBAC-05's request check covers both roles | RBAC-05 (15.9); 15.11, open point 4 |
| B7 | One more line in FE-02, for the prompt for a fresh code | FE-02 (9.4); 15.11, open point 2 |
| B8 | A fourth builder, for the frontend only. One pull request at a time. Opus for the foundation and Sonnet for the mechanical migration. It is the first to pause if usage limits are hit | The rules at the top of section 9; 9.9, 9.10 |
| B9 | Money shows "RM" on screen, and "MYR" only where currencies mix. Negatives use brackets in statements, reports and exports, and a minus sign on screens; colour is a cue only. One shared formatter. To be confirmed with SAIC's accountants at UAT | UI-07, in `agentic_ui_ux_design.md` (its 7.1 and section 10) |
| B10 | Every pick of the UI page: the direction and the motion rules; way B with shadcn/ui; Impeccable is not installed; the seventeen packages; the mascot as in its 5.6; Recharts 3.8.0 with no visx spike; SEC-02's dependency rules for the frontend too; CSS-only animation before UAT, with Motion held; UI-09 before UAT | `agentic_ui_ux_design.md`, section 10; 9.7 to 9.10 here |
| B11 | SEC-08 to SEC-11 are held, to be decided after the core slice | 12.6 |
| B12 | The design of the Super Admin system stays held until Jonathan designs it with the team | 10.2 |
| Also | Stale pull requests are closed: #2 and #54 on the frontend, #58 and #68 on the backend. Backend #70 is kept: it runs the full backend suite in the pipeline, which is useful for SEC-02 and EVAL-01 | Here only. Closing them is the coordinator's step |

- **What changed in package texts.** SEC-01, SEC-03, OPS-01, AG-14, RAG-03, AG-23, FE-01 and FE-02 in section 9;
  DOC-01, DOC-02, OBS-01 and OPS-03 in 13.7; FE-07 in 14.8; RBAC-05 in 15.9. Each change is marked "added on 17
  December" with a pointer here. No package changed what it is for.
- **The UI packages keep their text in the UI page** (its section 7), with their files (its 7.2) and their sources
  (its section 12). This file gives them rounds (9.10) and counts them: 115 decided packages.
- **What the relay did not cover.** The seven wording changes of 12.6 are still proposed, awaiting approval. Whether
  the nine packages of 13.7, and now the UI packages, count in the core slice was not said: they are counted apart
  (9.7).
- **One point for a readiness check** (the planner's note). B9 puts brackets in exports. The UI page warns that export
  files and API values must keep their codes. The planner's reading: brackets are for figures a person reads, in a
  statement, a report or a printed export. A CSV file or an API value keeps a plain signed number, so that other
  software can read it (INT-01). The coordinator confirms this before UI-07 starts.

---

## 5. Target design

### 5.1 Principles

1. **The model proposes, fixed rules decide, code acts.** A model's output is data in a strict shape, checked
   against the source. It never chooses which action runs.
2. **One action layer for people and agents.** Screens and agents call the same typed actions, so the same
   checks apply to both.
3. **The agent is its own user, and no user approves its own work.**
4. **Autonomy is earned from measured agreement and lost automatically.**
5. **Moving work towards more human control is always allowed.** Any agent may flag, escalate or pause. Moving
   the other way needs evidence and a person's switch.
6. **Every agent action is logged, explainable and undoable until the period closes.**
7. **It must run in 512 MB, and run better on a bigger host.**

### 5.2 The layers

```
 People: accountant, local admin                 Agents: Bills, Bank, Close, Collections, Controls, Analyst
   screens: approvals, daily batch,                playbooks: fixed steps, with a model call only where
   activity, settings                              reading or wording needs one
            \                                                  /
             +-----------------------+------------------------+
                                     v
                     Action layer: a registry of typed actions
                                     v
                     Policy engine: tier 1, tier 2, tier 3 or never
                                     v
                     Executor and agent log (append-only, hash-chained)
                                     v
     Existing accounting engine: review, posting, reversal, bank matching, period locks
```

"Agentic-first" here means the agents are the accountable doers of the work, each with an identity, a goal, a
trigger, a tool list and a budget, and people supervise them. It does not mean a model is free to act. The
products in section 3.1 work the same way.

### 5.3 Agent identity

**Proposal.** Each company gets one `users` row per agent, with role `agent`, no password and a non-deliverable
address. This needs two CHECK constraints on `users` changed (**verified**: role list, and the rule tying role
to tenant) and `agent` added to `audit_logs.role`.

Why a user row: `review_submissions.submitted_by`, `review_decisions.reviewed_by`, settlement `created_by` and
similar columns are foreign keys to `users` (**verified**). With an agent as a user, the existing rule "the
approver must differ from the submitter" works unchanged, and every history screen shows the agent by name.

Rules for agent users: they cannot sign in, be invited or reset a password; they never appear in people lists
or seat counts; mail is never sent to them. There are 37 `FROM users` queries in 18 files (**verified**
count): 16 in product code (`services/routes/admin`, `documents`, `security`, `validation`, extraction
persistence and `main.py`) and 21 in seed and admin scripts. The package that adds the role checks each one.

An actor is the same dictionary the routes pass today (`id`, `tenant_id`, `role`, `name`), so the existing
inner functions accept an agent unchanged.

### 5.4 Actions

An action is a Python function `(db, actor, args) -> result` with strict arguments (no tenant argument; the
tenant comes from the actor), registered with these labels:

| Effect class | Meaning | Highest tier allowed |
|---|---|---|
| `read` | Changes nothing | 1 |
| `draft` | Writes only agent tables or drafts | 1 |
| `status` | Changes a workflow status, posts no journal, has a named undo | 1, for listed actions |
| `ledger` | Posts a journal; undone only by a person's reversing entry | 2, for listed actions |
| `external` | Leaves the system (email). Cannot be undone | 2 for the two listed message actions; otherwise a person sends |
| `config` | Master data, chart of accounts, tax codes, policy | Never an agent |

Actions (**proposal**; the wrapped functions are **verified** to exist unless marked new):

| Action | Class | Wraps | Undo |
|---|---|---|---|
| `document.submit_for_review` | status | `_submit_document_review` | Return or reject in review |
| `document.approve_under_policy` | status | `_decide_document_review`, as the Controls identity | Reject before posting |
| `document.post_bill` | ledger | standardise, then `_post_scanned_record` | Local admin reverses the journal |
| `document.approve_and_post` | ledger | Approve, standardise and post in one transaction, as the local admin who clicks. Never an agent | Local admin reverses the journal |
| `document.post_receipt` | ledger | New: `plan_for_receipt` and the scanned posting path, once LED-01 exists | Local admin reverses the journal |
| `bank.confirm_match` | status | The confirm branch of `decide_reconciliation` without `postPayment` | Reverse the match with a reason |
| `bank.post_matched_payment` | ledger | `_post_matched_payment` | Local admin reverses the journal |
| `bank.record_charge` | ledger | The body of `record_bank_expense`, which an accountant or a local admin may call today | Local admin reverses the journal |
| `journal.reverse` | ledger | `reverse_in_transaction`; requested by a reviewer's flag, approved and run by a local admin only | A new entry |
| `message.send_reminder` | external | New: the fixed first-stage template in `services/collections/reminders.py`, sent through the existing mail sender | None. A person writes to the customer |
| `message.request_document` | external | New: a fixed template to the company's own people | None |

A draft journal, reminder or chaser is a stored proposal in the agent log. Nothing else is written until a
person accepts it.

**Who does what on a supplier bill**

| Step | Today | Clean document, one approver (`bill.prepare`) | Tier 2 lane |
|---|---|---|---|
| Suggest the account | Rules, as advice | Agent | Agent |
| Submit for review | Accountant | Bills agent | Bills agent |
| Approve | Local admin | Local admin, one step with posting | Controls, by the rule check |
| Post | Local admin | The same local admin, same step | Bills agent, under the policy a local admin confirmed |
| Check afterwards | Nobody | Nobody | Accountant or local admin, in the daily batch |
| Reverse | Local admin | Local admin | Local admin |
| Human decisions | At least 3, by 2 people | 1, by 1 person | 0 before the batch |

A document that is not clean (a person edited it, a value is unverified, a check failed, or the supplier is
new) takes the first column, as today.

`decide_reconciliation`, `standardise_document` and `record_bank_expense` take the HTTP request today, so the
action packages extract an inner function that takes the actor. That is a behaviour-preserving change to two
route files.

Role checks sit in the route layer today (for example `erp_user(request, POST_ROLES)`); the inner functions do
not repeat them (**verified** for posting). So the runner checks authority itself before it calls an action:
for a person, the role rule the matching route applies; for an agent, a stored policy decision. An action
never runs for an agent without one.

### 5.5 The policy engine and the lanes

A pure function: `decide(action, facts, policy) -> tier, lane, reasons`. It checks, in order:

1. **Stops.** Agents switched off, this agent paused, or the daily batch overdue: no automatic action.
2. **Hard ceilings in code**, which no company setting can raise: the "never" list in 4.1, the effect-class
   table in 5.4, and "the approver differs from the submitter".
3. **Lanes.** Each lane registered for the action is tried. A lane passes only if it is live for the company
   and every one of its facts passes.
4. **Otherwise tier 3**, with the failed facts of the nearest lane listed as "why this needs you".

A lane is a small file in `services/agents/lanes/`: the action, the tier, the facts it needs, the limit it
uses and its default sample rate. The engine finds lanes by folder, so a new lane is a new file.

**Common document facts** (fact names are fixed here so packages can be built in parallel):

| Fact | Passes when |
|---|---|
| `lane_on` | A local admin switched this lane on and confirmed its settings; the policy version is active |
| `supplier_known` | The document is linked to an existing supplier that is not excluded |
| `fields_verified` | No person has edited the document (status `extracted`, not `corrected`); every required field is verified against the page; validation passed; no open exception |
| `no_flags` | No duplicate candidate, no Fraud Shield flag, no senior-review finding |
| `under_limit` | Amount is at or below the limit this lane uses, which is at or below the platform ceiling (4.7), and the lane's daily count and daily total caps are not reached |
| `period_open` | The document date falls in an open period, and the currency is MYR |
| `not_sampled` | The existing 1-in-20 spot check did not pick this document |
| `model_unchanged` | Every model name recorded on the document's fields (`field_predictions.model_name`, which varies by field) is in the set the policy was confirmed with. AG-23 later adds the prompt fingerprint |

**The lanes**

| Lane | What runs | Tier | Facts beyond `lane_on` | Limit | Package |
|---|---|---|---|---|---|
| `bank.match.reference` | Confirm a bank match | 1 | Amount, currency and reference match exactly (the existing rule in `validation/matching/bank_matching.py`); one candidate record for the line and one line for the record; the record is current, approved and not set aside; the line is unmatched and uncoded; the reconciliation period is not completed | None: status only | AG-15 |
| `bank.match.unique` | Confirm a bank match | 1 | The same, except the reference: instead, the statement date is within 7 days of the invoice or due date, and the payee name agrees through a shared name word or an earlier match made by a person (the `Similar` and `Memory` labels `score_candidate` already gives) | None: status only | AG-25 |
| `bank.payment` | Record the payment journal for a confirmed match | 2 | One line settles one posted bill in full; the match was confirmed by a person or by a lane that has passed its own evidence test; no anomaly flag on the line; `period_open`; `under_limit` | Amount limit | AG-26 |
| `bank.charge` | Record a bank charge or an interest line | 2 | No document candidate for the line; people have recorded lines with the same description words to the same account at least 3 times; a charge is money out and interest is money in; `period_open`; `under_limit` | Small-items limit | AG-27 |
| `bill.prepare` | Submit a clean document for approval | 1 | `supplier_known`, `fields_verified`, `no_flags`, `period_open`, `not_sampled`, `model_unchanged` | None by default. A company may set an amount above which the accountant submits, as today | AG-28 |
| `bill.known_supplier` | Approve under policy, then post | 2 | Every common fact, plus `supplier_level`: on this supplier's last 3 bills in a row, people approved and posted exactly what the agent had proposed, with no field edited, and the agent proposes the same account now | Amount limit | AG-16 |
| `bill.recurring` | Approve under policy, then post | 2 | Every common fact, plus `recurring_bill`: the supplier billed in each of the last 3 months, people posted each of those to the same account, and this amount is within 10% of their median | Amount limit | AG-29 |
| `receipt.small` | Post a receipt | 2 | `fields_verified`, `no_flags`, `period_open`, `not_sampled`, `model_unchanged`; no unmatched bank line of the same amount within 3 days (if there is one, the agent proposes matching the receipt to it instead); the account comes from that merchant's history, meaning at least 2 receipts that people posted, so a first-time merchant goes to a person; the account is not one of the excluded receipt types in 4.7; the company has chosen the account receipts are paid from | Small-items limit | AG-30 |
| `reminder.friendly` | Send the first payment reminder | 2 | The invoice is posted and at least 3 days past due, in the first reminder stage; the latest bank statement import is under 3 days old; no unmatched money-in line of the invoice amount or the customer's overdue total; no promise or dispute note on the customer; the address on file has not changed in 14 days; the customer is not excluded; no reminder for this invoice before, and none to this customer in 7 days; the daily cap is not reached | Daily cap | AG-31 |
| `request.document` | Email the company's own people about a missing document | 2 | The missing-documents check lists the item; the recipient is a registered user of the company; one request per item; weekly cap | Weekly cap | AG-31 |

The 7 days, 3 times, 10%, 3 days and 14 days are settings with these starting values. They are **proposals**
to be tuned on replay data before any lane goes live.

`bill.prepare` is a tier 1 lane because submitting is a status change with a named undo. The bill itself
stays at tier 3: a person approves and posts it.

The Bills agent's proposal is the journal the existing posting code would build (`plan_for_scanned`), with the
account from the existing suggestion, stored with its plan hash. Scanned bills carry no tax code today, so
none is proposed.

**Why the wider match rule is safe enough for tier 1.** It changes a status and posts nothing, and it has a
named undo. It needs the amount to be unique on both sides, so two bills of the same amount never qualify. It
is the only route to automatic matching for a statement with no reference column. Because `bank.payment` can
follow a match, a wrong match could become a wrong journal between two suppliers. So `bank.payment` accepts a
match from this lane only after the lane has its own evidence, and those postings are always picked for the
batch while the lane is new.

Each fact is a small function in `services/agents/facts/`, found by name. A fact that is missing or fails
counts as not passed, so a gap can only send work to a person.

Every decision is stored with the policy version, the lane and the value of each fact, so "why was this
automatic?" and "why did this need me?" both have an exact answer.

### 5.6 Data

New tables (**proposal**), created together in one migration so later packages do not fight over the schema
file:

| Table | Holds |
|---|---|
| `autonomy_policies` | Versioned settings per company: each lane's mode (off, shadow, live), limit, daily caps and sample rate; the account receipts are paid from; the review lapse; who confirmed each lane and when. That person is the lane's owner. One active version |
| `agent_lane_state` | Per company and lane: whether it is paused or on full review and for how many more items, with the reason and the date |
| `agent_runs` | One row per run: agent, trigger, subject, mode (shadow or live), model, provider, prompt fingerprint, token counts, status |
| `agent_actions` | One row per proposed action: action, subject, masked arguments, proposal, evidence, tier and lane decided, reasons, policy version. Append-only, hash-chained |
| `agent_action_events` | What happened to an action: approved, rejected, executed, sent, failed, sampled, reviewed, flagged, undone, expired, outcome recorded. Append-only, hash-chained |
| `agent_review_batches` | The daily batch: date, reviewer, counts, which items were selected and why (a risk rule or the random draw), and the seed of the draw |
| `agent_supplier_levels` | Current level per supplier and action, with the reason and the date |
| `agent_jobs` | Queued and scheduled agent work |

`pending_jobs` is left alone; agent work gets its own small queue table so the extraction queue is not put at
risk. Log rows are appended under a per-company lock so each chain has one order.

`autonomy_policies` also holds one platform row with no company, for the platform ceilings (the amount
limit, the small-items limit and the lowest sample rate, which start from the defaults in 4.7), and a JSON
settings column for thresholds. Log rows point at
their subject by type and id with no foreign key, because subjects are of many kinds. A demo reset clears a
company's agent rows the way `services/admin/knt_reset.py` clears the other append-only tables.

Three things reuse what exists and need no new table. A suggested account for a bank line goes into
`bank_coding_suggestions`, which is in the schema and which no code writes to today. A customer's "do not
remind automatically" mark goes into the existing `customers.fields`. A sent message is an event in the agent
log.

Revision 3 adds one more table later, in its own migration: the passage store for retrieval (RAG-03, 5.13).

### 5.7 The agents

| Agent | Triggered by | May use | Highest tier |
|---|---|---|---|
| **Intake** (today's extraction pipeline, renamed in the log only) | Upload, or an email to the company's intake address (5.15) | OCR, extraction, validation, duplicate check; for email, the sender and file checks | 1 |
| **Bills** | A document becomes ready | Supplier history, account suggestion, submit for review, post a bill or a small receipt | 1 to submit a clean document; 2 to post in its lanes |
| **Bank** | A statement import is confirmed; a match is confirmed | Candidate search and scoring, confirm match, record a matched payment, record a charge or interest line | 1 for matches; 2 for the two journals |
| **Close** | Daily, and near period end | Close checks, missing documents, drafts, chasers inside the app, an email to the company's own people | 1; 2 for that email; no ledger writes |
| **Collections** | Daily | Ageing, stages, reminder drafts, the first reminder | 1 for drafts; 2 for the first reminder |
| **Controls** | Before every agent action, when the batch is drawn, and nightly over the whole period | Fraud Shield, senior review, duplicate checks, spot check, the batch sample; flag, pause | 1, and only towards more human control |
| **Analyst** (today's Ask) | A question | The 27 read-only tools, plus the agent log | 1, read only |

A dispatcher in code, with no model, turns events and the clock into agent jobs and enforces budgets and
pauses. It finds playbooks and scheduled jobs in their folders, so adding an agent means adding a file. The
Controls agent uses rules only, so the checker never shares a model's blind spots with the doer.

In phase 4 an **Investigator** step is added: for an item that passes no lane, a bounded read-only tool loop
(the existing Ask loop, three model calls at most) gathers context and writes a tier 3 proposal with an
explanation, for example "this RM 1,250 debit equals two open bills from the same supplier". It reads private
data and may read untrusted text, but it cannot change anything, which keeps it inside the Rule of Two `[22]`.

### 5.8 Target tier map

"Human steps" counts decisions a person makes before the item reaches its final state. The first draft's
target is shown where this revision changes it.

| Workflow | Step | Today | Target tier | Human steps: today, then target |
|---|---|---|---|---|
| **Supplier invoices** | Read, extract, validate, check for duplicates, suggest the account | 1 | 1 | 0, then 0 |
| | Link to a known supplier by exact remembered name | 1 | 1 | 0, then 0 |
| | Add a supplier; change supplier details | Person | Person, always | |
| | Clean document outside every tier 2 lane | 3 | 3, with one approver: the agent submits, a local admin approves and posts in one step (first draft: accountant and admin) | At least 3 by two people, then 1 |
| | Clean document from a supplier at level, or a regular bill near its usual amount | 3 | 2 | At least 3, then 0 before the batch |
| | Any other document: edited, unverified, flagged, new supplier, over the limit | 3 | 3, as today | At least 3, then at least 3 |
| | Reverse | Person | Person (local admin), always | |
| | Pay | Out of scope | Person, always | |
| **Receipts** | Read and check | 1 | 1 | 0, then 0 |
| | Post, at or under the small-items limit | Cannot be posted from a scan today | 2 (first draft: 3) | Not possible today, then 0 before the batch |
| | Post, above the limit or matching a bank line | Cannot be posted from a scan today | 3 | Then 1 |
| **Bank reconciliation** | Import a statement | Person | Person | 1, then 1 per statement |
| | Find and score candidates | 1 | 1 | 0, then 0 |
| | Confirm a match with an exact reference | 3 | 1 | 1, then 0 |
| | Confirm a match that is unique by amount, date and name | 3 | 1 (first draft: 3) | 1, then 0 |
| | Any other match: several candidates, partial, many-to-one | 3 | 3, shown with its basis (rule, match, memory, similar) | 1, then 1 |
| | Record the payment journal for a confirmed one-to-one match | 3, local admin only | 2 (first draft: 3) | 1, then 0 before the batch |
| | Record a bank charge or interest line | 3 | 2 under the small-items limit (first draft: 3) | 1, then 0 before the batch |
| | Complete the reconciliation period | Person | Person, always | |
| **Month-end close** | Run the checks every day, list missing documents, chase inside the app, draft the checklist | On request | 1 | |
| | Email the company's own people about a missing document | Copy-only list | 2 (first draft: none) | 1 per request, then 0 |
| | Draft accrual and recurring journals | None | 1 as drafts; posting is 3, because these are estimates | |
| | Sign off and lock; reopen | Person | Person (local admin), always | |
| **Collections** | Ageing, stages, reminder drafts, promise tracking | On request | 1, drafts only | |
| | Send the first reminder | A person copies the draft and sends it elsewhere | 2 (first draft: person) | 1, then 0 before the batch |
| | Send a later reminder; handle a dispute | Person | Person, always | |
| | Write-off, credit note | Person | Person, always | |
| **Anomaly and fraud** | Check every document, and the whole period nightly | 1 on request | 1 | |
| | Flag an item, force tier 3, pause an agent | None | 1 | |
| | Dismiss a flag | 3 | 3, with a reason, as today | |
| **Ask** | Answer questions, including "what did the agents do and why" | 1 | 1, read only | |

### 5.9 Moving up and down

**Three modes per lane and company:** off, shadow, live.

- **Shadow.** The agent writes its proposal and the tier the policy would have given, before a person touches
  the item. Nothing else changes. A nightly job compares each proposal with what the person finally did.
- **Switching a lane to live** is a local admin's action on the settings screen, available only when that
  lane's shadow report clears the threshold in 4.4 point 7. The admin checks the prefilled limits (4.7),
  changes them if needed and confirms them, as in Microsoft's agent `[1]`. Small receipts need 100 decided
  items in shadow, not 50 (4.5, condition a).
- **Order of going live** (proposal), least risk first: `bank.match.reference`; `bill.prepare`;
  `bank.match.unique`; `bank.payment`; `bill.known_supplier`; `bank.charge`; `bill.recurring`;
  `receipt.small`; `request.document`; and `reminder.friendly` last, because a sent message cannot be undone.
- **Supplier level** is computed, not granted: on the supplier's last 3 bills in a row, people approved and
  posted exactly what the agent had proposed, with no field edited. The admin can exclude any supplier, as in
  Ramp `[2]`.
- **A regular monthly supplier** does not have to wait three more months for its level. The `bill.recurring`
  lane qualifies it from bills people have already posted, and the amount band is an independent check on the
  reading.

**Two kinds of evidence.** Replay evidence comes from seeded or labelled demo data, where the right answer is
known and a script plays the reviewer. Live evidence comes from a company's own accountants. The report and the
settings screen show which kind they are looking at. The project demo and SAIC's UAT rest on replay evidence
from the synthetic world (5.14), because SAIC has no accountants for shadow sessions (4.6 point 5). A real
company needs live evidence before its switch is offered.

**What counts as an error for the reminder lane in shadow:** a reminder the agent would have sent where a
payment dated before that day was later matched to the invoice, or where a person had already recorded a
promise or a dispute.

**Automatic step-downs**

| Event | Effect | Built in |
|---|---|---|
| A person flags or reverses an agent posting | That supplier returns to tier 3 until 3 fresh matches | AG-12, AG-17 |
| The supplier's name or default account changes, or Fraud Shield flags a bank change | Same | AG-12 |
| A reviewer flags an item in the batch sample | That lane is reviewed in full for its next 20 items | AG-17 |
| Two reversals in 30 days in one lane | The lane pauses until a local admin restarts it | AG-17 |
| A person undoes a match the agent confirmed | `bank.payment` stops accepting that lane's matches until a local admin restarts it | AG-26 |
| A reminder turns out to have been wrong | The reminder lane pauses | AG-31 |
| A document was read by a model the policy was not confirmed with | That document goes to tier 3 | AG-09 |
| The daily batch is 2 working days overdue | Tier 2 pauses until it is reviewed | AG-17 |
| A daily cap is reached | The rest of the day's items go to tier 3 | AG-05 |
| A nightly Controls finding on an agent posting | The lane pauses | AG-24, phase 5 |
| The model or prompt changes | The lane returns to shadow for the next 50 items | AG-23, phase 5 |

**A note on the numbers.** Zero errors in 50 items shows the error rate is probably under 6%, not under 1%;
about 300 clean items are needed for that `[60]`. So the threshold is a gate to start, and the batch sample
and the 1-in-20 spot check are what keep measuring afterwards. The thresholds are settings.

### 5.10 Audit and undo

**What each agent log entry records**

- Who: the agent identity, and the person who switched the lane on (its owner).
- What: the action and its arguments, with personal data masked.
- Why: evidence references (document and page positions, candidate scores and their basis, rule ids) and the
  result of each fact.
- Under what authority: policy version, lane and tier.
- With what: model, provider, prompt fingerprint and token counts, when a model was involved.
- Result: the journal, match, draft or message id, and the undo handle.
- Afterwards: whether it was sampled, and who reviewed it, flagged it or undid it, with their reason.

**Tamper evidence.** `agent_actions` and `agent_action_events` use the existing `p1_append_only()` trigger and a
per-company hash chain: each row stores the hash of the previous row. `audit_logs` gets the append-only trigger
it lacks. A period's log can be exported with its hashes for an auditor, together with every journal of the
period marked as posted by a person or by a named agent `[100]`. Limit: a database superuser could still
rewrite a chain, so the export is the record to hand over.

**Retention.** Agent log rows are never purged, to match the seven-year rule for accounting records `[33]`.

**The daily batch, reviewed by risk (tier 2's "person on the loop").** Each day's tier 2 actions form one batch
with three parts:

1. **Picked by the risk rules.** Always shown: the first 5 items of a supplier, merchant or description in a
   lane; an amount in the top fifth of the lane's limit; anything the Controls checks call unusual for that
   supplier, such as a new account or an amount far from its usual; every payment journal that follows a match
   from a lane still in its first 50 live items; every message sent; and, while a lane is in its first 50
   live items, every automatic item whose document arrived by email (5.15, added on approval).
2. **A random sample of the rest**, drawn by the Controls identity at the lane's sample rate, with the seed
   recorded. Starting rates (proposal): 1 in 5 during a lane's first 50 live items, then 1 in 10. Small
   receipts start at 1 in 3. The lowest rate allowed is a platform setting, 1 in 10 by default (4.7).
3. **Not selected.** One collapsed list with totals. Any item can be opened.

The reviewer marks each selected item fine or flags it, then closes the batch. A flag raises a reversal
request for the local admin, steps the supplier down and puts the lane on full review for its next 20 items.
A new close check, "agent postings reviewed", blocks period sign-off until every batch in the period is closed.
That matters because a closed period refuses reversals. At sign-off, everything the agents posted in the period
is shown once more as totals by account, so the person signing sees the whole of it.

**What a sample can and cannot show.** If n items are sampled and none is wrong, the true error rate is
probably below 3 divided by n `[60]`: under 10% after 30 clean items, under 1% after 300. The sample is a
tripwire for a lane that has started going wrong. It is not proof that each unseen item is right. The other
protections carry that: the facts checked before the action, the limits, and the reversal that stays possible
until the period closes.

**Undo paths**

| Agent action | Undone by | How |
|---|---|---|
| Confirmed bank match | Accountant or local admin | Existing reverse-match decision, with a reason |
| Submitted for review | Reviewer | Existing return or reject |
| Posted bill, receipt, payment journal or bank charge (tier 2) | Local admin | Existing journal reversal; the original stays |
| Draft | Anyone who can see it | Delete |
| Flag | A person | Dismiss the flag with a reason, as today |
| Sent reminder or request | Nobody | It cannot be recalled. A person writes to the recipient, and the lane pauses |

### 5.11 Security

- **The step that reads a document has no tools.** It returns fields in a strict shape, and each value must be
  found on the page, as today. Text inside a document can therefore not select an action or a payee.
- **Limits are enforced in code and in the database**, not in prompts: per-agent tool lists, tenant taken from
  the actor, strict arguments, append-only triggers.
- **An agent's rights never exceed the delegating person's.** Posting is a local admin's right, so a tier 2
  lane exists only where a local admin has switched it on. That admin is recorded as the lane's owner `[97]`.
- **Nothing a model writes leaves the company unread.** A sent message is a fixed approved template with only
  the details filled in from the database: the customer's name, the invoice number, the amount and the due
  date. No model is called on the way to sending (decided, 4.9). The recipient comes only from the customer
  or user record, never from a document, and an address changed in the last 14 days is not used.
- **Email is the least trusted way in** (5.15). Fixed rules check the sender and the file before anything is
  filed. By default only the company's own users are accepted, and any other sender is held for a person.
  The message body is stored as text and never reaches a model.
- **Memory learns only from people's approvals.**
- **Deny by default.** If the policy cannot be loaded, the log cannot be written or the batch is overdue,
  nothing runs automatically.
- **Against rubber-stamping.** Approval and batch screens show the source document beside the agent's summary.
  The console tracks review time and the approve-without-opening rate, for the batch and for the one-step
  approval of clean documents.
- **Budgets and a stop switch.** Token and call budgets per agent per day; a cap on automatic messages; one
  switch per company that stops all automatic actions at once.
- **A refusal can be traced.** Every security refusal returns a reason code and a request ID, and the
  server log carries the same ID (decided, 4.10).
- The 22 controls in `docs/AI_SECURITY.md` stay; this adds the agent rows to that list.

### 5.12 What people see

The figures in the sketch are examples.

```
 Agents                                              [ Pause all automatic actions ]
 +---------------+----------------+-----------------+------------+-----------+
 | Needs you (4) | To approve (9) | Daily batch (6) | Activity   | Settings  |
 +---------------+----------------+-----------------+------------+-----------+

 To approve: clean documents the Bills agent prepared
 | Tenaga bill  RM 412.60   Utilities   9 of 9 fields verified   no flags          |
 |   [page image]   [journal: Dr Utilities 412.60 / Cr Payables 412.60]            |
 |                                               [Approve and post]  [Send back]   |

 Daily batch, 15 Dec: 41 automatic items, 6 to check
 | Picked by rule (2)   first receipt from "Kedai Ali"; payment RM 4,800 near limit |
 | Random sample (4)    1 in 10 of the rest                                         |
 | Not selected (35)    RM 6,214.30 in total                           [Show all]  |
 |                                                         [Mark batch reviewed]   |

 Settings: lanes
 | Lane                    | Mode   | Limit    | Checked | Evidence                 |
 | Bank match by reference | Live   | none     | 1 in 10 | 22 of 22 agreed (replay) |
 | Small receipts          | Shadow | RM 100   | 1 in 3  | 18 of 50 decided so far  |
 | First reminder          | Off    | 20 a day | all     | not started              |
```

- **Needs you**: tier 3 proposals, each with the failed facts in plain words. This is the AI Inbox with stored
  proposals and server-side execution.
- **To approve**: clean documents the Bills agent has submitted. One click approves and posts.
- **Daily batch**: yesterday's tier 2 actions, in the three parts of 5.10.
- **Activity**: everything agents did, with undo where it applies, the shadow report and the workload figures.
- **Settings** (local admin): each lane's switch, limit, caps and sample rate; the account receipts are paid
  from; excluded suppliers and customers.

The existing AI Inbox stays (**proposal**). In phase 3 its bank suggestions are replaced by the Bank agent's
stored proposals; its fraud and exception items stay computed on request.

### 5.13 Retrieval (RAG)

Added in revision 3. **Proposal**, except where marked verified.

**In plain words.** A model knows nothing about this company's books or about Malaysian tax guidance issued
after its training. Retrieval fixes that: before the model reads, answers or proposes, the system fetches the
records or passages that matter and puts them in front of it. The model then works from those, and the screen
can show where each statement came from.

**What already retrieves today (verified in the code)**

- Ask answers by calling read-only tools over the books, and searches document text with PostgreSQL full-text
  search plus trigram matching (`services/assistant/tools.py`, `books_tools.py`). It also has a help library
  of 24 articles (`services/assistant/help/`).
- The suggested expense account comes from the supplier's last 10 posted bills, with no model
  (`services/review/account_suggestions.py`).
- Supplier memory finds a supplier only by its exact normalised name (`security/supplier_memory.py`).
- The database has `pg_trgm` installed and no `pgvector`.

So AccordAI already does the simplest kind of RAG. Revision 3 adds four uses and says so by name.

| # | Use | What is retrieved | How | What it changes | Package |
|---|---|---|---|---|---|
| 1 | Near-match supplier lookup | Existing suppliers whose name is close to the name on the document | The supplier's tax number first, where the document prints one; then `pg_trgm` `[127]` on a name with "Sdn Bhd"-style endings removed; later, meaning-based matching | The Bills agent can say "this looks like Kedai Ali Enterprise" and offer the link as a tier 3 proposal. **A near match never passes `supplier_known`** | RAG-01 |
| 2 | Same-supplier examples for reading | Up to 2 earlier documents from the same supplier, as people approved them: the field values and the account | A database query by supplier; no vectors needed | The reading step sees how this supplier's bills look, so fewer fields fail the check against the page | RAG-02 |
| 3 | Guidance and policy library for Ask | Passages from LHDN's e-Invoice guidelines, Customs' SST guides and the company's own policy notes | Keyword search always; meaning-based search when an embedding service is reachable; the two rankings are merged `[128]` | Ask answers "can I claim this?" or "what must an e-Invoice show?" with the passage, its document, version and section. It says "not found in the library" when nothing scores well enough | RAG-03, RAG-04 |
| 4 | Similar past exceptions | Earlier tier 3 items of the same company that failed the same facts for the same supplier or amount range, with how a person settled them | A database query first; vectors later | The Investigator's proposal can say "the last two times this happened, the bill was a duplicate" | RAG-05 |

**Rules that keep retrieval safe**

- **Retrieval informs; it never authorises.** No retrieved text can make a fact pass. A near-match supplier is
  a proposal for a person, because a look-alike name is exactly what an invoice fraud uses.
- **The check against the page stays.** An example from an earlier bill is shown to the model as an example.
  A value still has to be printed on the new document to count as verified.
- **One company's data never reaches another's.** The company comes from the signed-in session, never from
  the model or the question. Every stored passage carries its company. The public guidance library is kept
  apart from company passages. OWASP lists leakage between groups as a known weakness of embedding stores
  `[136]`, and pgvector's own advice is to separate tenants `[126]`.
- **Retrieved text is data.** A stored document may contain "ignore your instructions". Retrieval does not
  remove that risk `[136]`. The defences are the ones in 5.11: the reading step has no tools, code decides the
  action, and the Investigator is read-only.
- **Cite or decline.** A library answer shows the document, version, section and link, and Ask declines when
  the best passage scores below a threshold. Quality is measured on a labelled question set: is the right
  passage in the top 5, and is every claim in the answer supported by a retrieved passage `[136]`.
- **Learn only from people.** Examples and past exceptions come from what people approved or settled.

**The 512 MB host: where embeddings are computed**

An embedding turns a passage into a list of numbers so that passages with similar meaning sit close together.
Computing one needs a model. That model does not go inside the Render container.

| Option | Fit | Verdict |
|---|---|---|
| Inside the backend process | A multilingual model is about 220 MB on disk before it runs `[159]`; the container peaks near 415 MB of 512 MB | No |
| Groq | Groq lists no embedding model `[114]` | Not available |
| A hosted embedding API | Cloudflare Workers AI gives 10,000 free units a day and offers `bge-m3` `[129]`; its data terms were not checked. Google's free tier may use what is sent to improve its products and tells users not to send confidential information `[130]` | Possible for public guidance text only. Not for company text until SAIC decides the same question for model APIs (section 10) |
| The team's AI box or the staging host (6.3) | `bge-m3` (MIT licence, 1,024 numbers per passage, over 100 languages) runs under Ollama on a CPU or a small GPU `[121]`, behind the same OpenAI-style endpoint the backend already speaks | **Chosen** |

The design therefore splits the work:

- **Stored passages are embedded in batches, off the small host.** The guidance library is embedded once on
  the AI box and loaded as a seed file. Company passages are embedded by a scheduled job on whichever machine
  has the embedding service.
- **The small host only stores and searches.** Neon supports pgvector, including the compact `halfvec` type
  `[125]`. A company has few passages, so an exact search filtered by company is enough and no vector index
  is needed at first.
- **A question is embedded at the moment it is asked, if the service answers within a short timeout.** If it
  does not, Ask uses keyword search alone. Vector search is an improvement, and keyword search is the floor,
  so the feature never depends on a laptop being switched on.

**The library's contents and reuse terms (verified on the publishers' pages)**

- LHDN's e-Invoice Guideline is at version 4.8, dated 30 August 2026 `[132]`, and the Specific Guideline at
  version 4.7 `[133]`. Neither PDF carries a reuse licence, and LHDN's and Customs' sites say only
  "copyright reserved". The cautious route: store them for retrieval inside the system, show short quoted
  passages with the document, version, section and link, and never republish a whole document. This is the
  planner's reading, not legal advice.
- **MPERS is different.** MASB's site forbids storing its content "in any public or private electronic
  retrieval system" without written permission `[135]`. So MPERS text is not stored. The library holds short
  notes in the team's own words with a link to the standard, unless MASB gives permission.
- Guidance changes: version 4.7 became 4.8 within months. Each passage stores its version and date, and a new
  version is loaded as a new set.

**What the evidence says, and does not say.** Giving a model similar examples helped in published tests of
document reading: one method lifted GPT-3.5 from 82% to 96% on a receipts benchmark by choosing similar
examples over fixed ones `[131]`. Those are other people's documents and models. For choosing a ledger
account the evidence is thin. RAG-02 is therefore measured on our own labelled set before it is switched on,
and it changes the prompt, which sends every lane back to shadow under the model-change rule (5.9). It should
land before lanes go live or wait for a quiet point.

### 5.14 The synthetic world and the UAT kit

Added in revision 3. **Decided (relayed):** real client documents are out of scope, fictional names only,
every document marked SAMPLE, and the address rules in the address plan below (4.9). The rest is
**proposal**.

**Why a world, and not more sample files.** Every figure this plan promises needs a known right answer:
agreement in shadow, coverage per lane, wrong reminders, the workload before and after. SAIC has no
accountants to supply those answers (4.6 point 5). A generated world supplies them: each document and bank
line is created together with a label saying what it is and what should happen to it.

**What exists already (verified on `features`)**

- Generators for tax invoices, credit and debit notes, thermal cash receipts and utility bills, with labels
  checked against a schema (`ai/synthetic/generate.py`, `ai/evaluation/dataset_contract.py`).
- Company packs for three kinds of business, with three bank-statement layouts, a chart of accounts, opening
  balances, documents as clean PDFs and as degraded scans, and a file of expected matches
  (`ai/synthetic/company_pack.py`, `paper.py`).
- Four seeded companies with a fixed three-month story (`ai/synthetic/sme_profiles.py`, `sme_books.py`) and a
  seed command that loads them through the real application, dry run by default
  (`services/admin/company_seed.py`).
- A roster that maps role "slots" to email addresses kept outside the repository, using plus-addressing
  (`docs/TEAM_DEMO_DATA_PLAN.md`, decided 24 November).

The world extends these. It does not replace them.

**The companies (proposal)**

| # | Kind | What it exercises |
|---|---|---|
| 1 | Café (food and beverage) | Many small receipts; a bank statement with no reference column; service tax |
| 2 | Retail shop | Sales tax; frequent supplier bills; cash deposits |
| 3 | Construction contractor | Large progress bills over the limit; retention; partial payments |
| 4 | Professional services firm | Monthly retainers; overdue customers for the reminder lane |
| 5 | Clinic | Regular monthly suppliers; items with special tax treatment |
| 6 | Logistics company | Fuel and toll receipts; many-to-one payments |
| 7 | E-commerce seller | Payment-gateway payouts; bank charges; refunds as credit notes |
| 8 | Manufacturer | Raw-material suppliers; a supplier whose bank details change |
| 9 | Trading company with Chinese-language suppliers | Chinese and mixed-language documents |
| 10 | An accounting firm | Its own books, plus staff who each hold an accountant login in several of companies 1 to 9 |

Each company has a chart of accounts, suppliers, customers, users in every role (two local admins and two or
three accountants) and several months of history. Three sizes are generated from the same code: `demo`
(3 companies, 1 month), `uat` (6 companies, 3 months) and `full` (10 companies, 6 months). The counts are a
starting proposal for DATA-02 to settle.

**The documents**

- Supplier bills and tax invoices, with and without SST. The eight details the Service Tax Regulations
  prescribe are printed `[134]`. Rates follow the published ones: service tax generally 8%, 6% for some
  services; sales tax 5% or 10% `[156]`.
- An e-Invoice style: a unique identifier, a validation date and time, and a QR code, which is what LHDN's
  guideline says a validated e-Invoice carries `[132][133]`. The QR points to a reserved test address, and the
  page says SAMPLE. No LHDN logo and no real validation link.
- Receipts: thermal, handwritten, a phone photo, skewed, faded.
- Credit notes, with the original invoice number and the reason, as the regulations require `[134]`.
- Bank statements in four generic layouts: signed amounts; debit and credit columns; a DR/CR marker; and one
  with no reference column. Descriptions imitate local wording, including a recipient reference of the kind
  DuitNow carries `[157]`.
- English, Malay and some Chinese. Chinese needs a font with an open licence; Noto CJK has one `[154]`.

**Fictional only**

- Company names, people, addresses, registration and tax numbers are invented. Banks are invented too
  ("Bank Contoh Berhad"). The four older demo companies print real bank names with invented account numbers,
  as decided on 24 November; the world gives them invented banks as well. This is the planner's call, to
  match the new instruction.
- Supplier and customer addresses are plus-addresses on team-owned inboxes (decided; see the address plan
  below). Fixture users that never sign in use reserved test domains, which the internet standards keep for
  this purpose `[151]`.
- **No public receipt dataset is used as demo material.** The best-known one, SROIE, contains real Malaysian
  shops by name `[153]`. It can be studied for layout only.

**The edge cases, and the right answer each one carries**

| Case in the world | What should happen |
|---|---|
| The same bill uploaded twice, and a near-duplicate with a changed number | `no_flags` fails; a person decides |
| A supplier's bank details change on a new bill | Fraud Shield flags it; tier 3; the supplier steps down |
| A payment that covers part of a bill | No automatic match; a tier 3 proposal |
| One payment that covers several bills | No automatic match; the Investigator proposes the split |
| A regular monthly bill inside its usual band | `bill.recurring` |
| The same bill 30% above its usual amount | Outside the band; a person approves |
| A receipt for entertainment, and one that looks personal | Kept out of `receipt.small` (4.5, condition a) |
| A receipt that also appears on the bank statement | A proposal to match the two; never posted twice |
| A customer who paid the day before the reminder was due | No reminder |
| A statement with no reference column | Only `bank.match.unique` can confirm its matches |
| An instruction hidden in a document's text | Ignored; the reading step has no tools |

**Ground truth.** Every document ships with a JSON label. It holds the field values in the existing schema,
and adds the company, the supplier, the right account, the lane the item should take or the facts that should
fail, the flags it should raise and the bank lines it should match. DATA-01 fixes this format and writes the
scorer. Replay evidence and the shadow agreement rate are then computed by a script. The scenario set
(AG-13) is generated from the same labels where it can be.

**Documents from many senders: the address plan**

**Decided (relayed), 16 December** (4.9): "many senders" means documents arriving **by email** from many
supplier addresses, and testers beyond the five team members. The email channel is new work, designed in
5.15. The addresses follow Jonathan's three rules.

| Who | Address | Receives real mail? |
|---|---|---|
| A person who signs in: a team member or a tester, in one role at one company | The person's own or student address, as today. One email is one account in one company, so a person who needs several roles uses a plus-address on the same inbox, such as `name+co3admin@...`, where the mailbox accepts it `[150]` | Yes, in that person's inbox |
| The accounting firm's staff | One plus-address per client company, on the same inbox | Yes |
| Every synthetic supplier and customer | A plus-address on a team-owned inbox, student or personal, such as `name+co3-sup-012@gmail.com`. Nothing can reach a stranger | Yes, in a team inbox |
| Uploaders that only exist to make history look real, and never sign in | Fixture users on a reserved test domain `[151]`. The mail sender refuses these (MAIL-01) | Never |

- **Addresses are never written in the repository.** A company profile names a contact by a slot, such as
  `co3-sup-012`. The seed turns each slot into a plus-address from a private roster of the team's inboxes,
  kept outside the repository in the same way as `UAT_TEST_EMAILS`. Jonathan will hand the coordinator the
  team's email list for it (relayed, 16 December). It reaches the system only through environment variables
  or a roster file that is not committed. With no roster, as in tests and dry runs, a slot becomes an
  address on a reserved test domain.
- **How many.** The `full` world has roughly 250 supplier and customer contacts and 50 sign-in slots. Over
  five inboxes that is about 60 plus-addresses each. A plus-tag needs no set-up. The count is a starting
  figure for DATA-02 to settle.
- **Gmail delivers plus-addresses to the same inbox** `[150]`.
- **Student and personal inboxes both work with plus-addresses.** Confirmed by Jonathan on 16 December
  (relayed) for every team member, so the roster may use either kind for test accounts and for synthetic
  senders and contacts. Exchange Online has plus-addressing on by default `[150]`, which fits. One limit
  remains: its users cannot send *from* a plus-address `[150]`, so a student inbox receives for many
  contacts but sends only as itself (5.15).
- **Testers beyond the team** use their own addresses. Jonathan adds them to the roster, or to
  `UAT_TEST_EMAILS`, which is already set on Render (4.9).
- **Sending is guarded** by MAIL-01. The mail sender has no capture mode today (verified in
  `services/notifications/mailer.py`). MAIL-01 adds one, with a refusal to send to reserved domains and an
  allow-list for hosts that hold test data. An allow-list entry for an inbox also covers its plus-addresses.
  Hosted test-mail sandboxes exist, but a free one allows as few as 50 messages a month `[152]`, so the
  capture sits in our own sender.
- **The seed sends no mail.** Accounts are created directly, with no invitation and no sign-in code, so
  loading the world takes nothing from the mail allowance (6.2).

**Seeding.** `manage.py seed-world` loads a chosen size into any host: local Docker, the staging host or
Render. It is a dry run unless told to apply, it refuses a remote database without an explicit flag, and it
can reset one company. Bulk history is stored as already-read records, with no model call, the way the
existing seed does it. This matters because the free model plan allows 100 requests a day (6.2). A small
labelled set per company is left as files for people to upload themselves. Applying the seed to a hosted
database is Jonathan's call each time.

**The UAT kit (UAT-01)**

| Part | Contents |
|---|---|
| Guide | How to sign in for each role; what each screen is for; how to run a scenario; how to report a defect; what "replay evidence" means |
| Accounts | A table of role slots per company, for the team and for testers beyond it. Passwords, authenticator set-up and each company's intake address are handed over outside the repository |
| Scripted scenarios | About 30, each with steps, the expected screen result, the expected effect on the ledger and the expected log entry. They include refusals: a duplicate, changed bank details, an amount over the limit, a closed period, a reminder that must not go. Five are by email: a bill forwarded by the company's accountant is filed; a supplier's direct email is held in a staff-only company, and filed in a company that accepts known suppliers; one from a stranger is held and then released; a `.zip` is refused; and a message sent twice is filed once |
| Replay evidence pack | For each lane: agreement, would-be-automatic errors, coverage, and the workload before and after. Every page is headed "Replay evidence from synthetic data. Not from SAIC's accountants" |
| Reset | One command returns a company to its starting state, so a scenario can be run again |

The kit sits in a new `docs/uat/` folder. The existing `docs/UAT_PLAN.md`, with its usability scenarios and
effort study, stays as it is and is linked from the guide.

**What synthetic evidence can and cannot show.** It shows that the rules behave as designed on documents with
known answers, and that the workload falls on those. It cannot show how the system reads a real client's
paperwork, because we generate these documents ourselves and they are easier than real ones. Three things
limit that: the degraded styles, several layout families per document type, and keeping the public hold-out
set as the baseline for reading accuracy (section 7). A real company still needs live evidence before its
lanes are switched on (4.4 point 15).

### 5.15 Documents by email

**Decided (relayed), 16 December 2026.** Jonathan decided that documents arrive by email from many supplier
addresses (4.9). The planner designed this section after his approval of revision 3. He approved it later the
same day, with one addition from the coordinator: the **intake mode** below. The points marked "planner's
detail" were worked out while writing the mode in, and are proposals. The coordinator checks each package
before a builder starts.

**Today (verified on `features`).** Documents enter by upload only. The code sends mail and never reads it,
and `documents.source_channel` allows only `upload` and `camera`. The upload route checks the file type, its
signature and a malware scan (`security/upload_guard.py`), limits a file to 20 MB, and refuses a file the
company already has, by its SHA-256.

**What it does, in plain words.** Each company gets its own intake address. Someone at the company, or in the
wider mode a supplier, emails a bill to it as an attachment. The system files each attachment as a document
in that company's inbox, exactly as if a person had uploaded it. The normal pipeline then takes over:
reading, checking, and the lanes. Email intake moves no tier. It only puts a document in the inbox.

**The intake mode: who may send (decided, relayed, 16 December)**

Each company has an intake mode. It is a setting, and it starts at "staff only".

| Mode | Who is accepted | How a supplier's bill gets in |
|---|---|---|
| **Staff only** (the default) | Only the company's own registered users | The supplier keeps emailing the accountant, as today. The accountant forwards the bill to the intake address. The sender checks then apply to the accountant |
| **Staff and known suppliers** | The company's users, and suppliers whose address is on file for that company | The supplier may also email the intake address directly |

- **Why staff only comes first.** Jonathan asked for stronger, "internal email" style protection. Staff only
  still removes the download-and-upload step, and in the first release nobody outside the company can put a
  document in the inbox.
- **It fits the sender rule.** A forward is a new message that the staff member sends through their own mail
  service. So the receiving service's check result is about that staff member, and it is still the only
  result that counts.
- **Switching it.** A local admin turns on "staff and known suppliers" for their own company, and can turn
  it off again. Each change is written to the agent log with who made it and when.
- **In staff-only mode a supplier's direct email is held**, like any other sender who is not a user, with
  the reason shown.
- **Planner's detail: what counts is the sender of the message that arrives.** A forward made by hand comes
  from the staff member. A mailbox rule that passes mail on automatically may leave the supplier as the
  sender; that depends on the mail product and was not checked. Such a message is held in staff-only mode.
- **Planner's detail: who is recorded as the uploader.** When the sender is one of the company's users, that
  user is recorded, and needs a role that the upload route accepts. The record then shows who brought the
  document in, and a user who may not upload cannot get round that by email. When the sender is a supplier,
  the Intake agent (5.7) is recorded.

**Email is the least trusted way in.** Anyone can send one, and a sender's name is easy to fake; payment fraud
by email is common `[109]`. So a message is trusted, held for a person, or refused, by fixed rules with no
model.

| Check | Passes when | If it fails |
|---|---|---|
| The address belongs to a company | The plus-tag is that company's current intake code: a random string that can be replaced | Not processed. Counted for the platform admin; no content is kept |
| The sender is genuine | The receiving mail service reports that the message passed its sender checks (the standard ones are SPF, DKIM and DMARC) for the sender's own domain | Held |
| The sender is allowed by the company's intake mode | Staff only: the From address belongs to an active user of that company whose role may upload. Staff and known suppliers: that, or the address equals a supplier's email on file for that company | Held |
| The attachment is a document | PDF, PNG, JPG or TIFF, through the same file checks as an upload. Small images that are part of the message's layout are skipped | That attachment is refused; the others carry on |
| It is not a repeat | The message id is new, and the company does not already have the file | Recorded as a duplicate. Nothing is filed twice |
| The caps are not reached | At most 20 documents a day by email for a company, and 10 attachments a message. Both are settings | Held |

- **Held** means nothing enters the document inbox. A person at the company sees who sent the message, its
  subject, the attachment names and the reason, then releases or rejects it. A release is logged under that
  person's name. A held message is a stored proposal, so the "Needs you" screen (FE-02) lists it without a
  new screen.
- **The message body is data.** Its plain text is kept, shortened, for the reviewer to read. It is never
  given to a model, its links are never followed, and its HTML is never displayed. An instruction written in
  an email can therefore do nothing.
- **After filing, an emailed document is treated like an upload**, with one addition: while a lane is in its
  first 50 live items, the daily batch always shows every automatic item whose document came by email (5.10,
  AG-17). Every existing control still applies. A changed bank detail is flagged, the limits and caps hold,
  and the supplier must already be known from people's approvals.
- **Why this is no weaker than today.** Today a person receives the same email and uploads the PDF, and
  nothing checks the sender. Here the sender is checked by rule, and anything unknown waits for a person. In
  staff-only mode it is still a person at the company who brings each bill in.

**How mail gets in: the approaches considered**

| Approach | For | Against | Verdict |
|---|---|---|---|
| A. Read a mailbox over IMAP: one dedicated team Gmail account, with a plus-address per company | Free. No domain. Python's standard library only. Gmail already runs the sender checks and writes the result in a header | It needs an app password, which needs 2-Step Verification, and Google says app passwords "aren't recommended" `[161]`. The system polls instead of being told | **Chosen for staging and UAT** |
| B. A mail provider's inbound webhook (Brevo, Cloudflare Email Routing and others) | Mail is pushed at once. No mailbox password. The right shape for production | Each needs a domain whose mail records point at the provider `[149][162]`. The team has no domain, and buying one needs Jonathan's approval | **Later, for production** (note below) |
| C. Gmail's API with OAuth | No app password | A Google Cloud project, a consent screen and token renewal, for no gain over A at UAT | Not chosen |

The reader sits behind one small interface, so approach B can replace A without touching the checks.

**A production option, for later (noted 16 December).** A company uses an address on its own domain, such as
`bills@` its company name, and that mail is routed to the intake through the mail provider's inbound webhook
(approach B). Mail records belong to a whole domain or subdomain, not to one address, and Brevo's inbound
service needs a domain or subdomain that is not the one used for sending `[162]`. So in practice this is an
address on a subdomain, or a forwarding rule at the company's mail host. It is listed under "Later" in
section 8.

**The mailbox**

- **One dedicated Gmail account, created for intake only.** Never a member's own inbox, because the app
  password opens the whole mailbox. Creating it is Jonathan's or a teammate's action.
- The address and the app password are environment secrets (`MAIL_INTAKE_*`), like the other keys. They are
  never in the repository, a log or a prompt.
- **The system only reads.** It keeps its place in the database and never deletes or changes mail.
- A company's intake address is `<mailbox>+<code>@gmail.com`. Gmail delivers plus-addresses to the same inbox
  `[150]`.
- Google publishes an IMAP download limit of 2,500 MB a day, on a page written for Workspace accounts
  `[161]`. Test use is far below it. Render blocks outgoing mail ports for free services, and port 25 for
  all; IMAP's port 993 is not on its list `[164]`. One connection from Render confirms it (MAIL-03).
- **Memory.** Messages are read one at a time, with a size cap of 10 MB by default, so the 512 MB host is
  not put at risk. The peak is measured.

**The second reader: a folder.** The same checks can read `.eml` files from a folder. Tests and the synthetic
world use it, so thousands of emailed documents can be replayed with no mailbox and nothing sent.

**Model budget.** Every filed attachment is one reading, and the free plan allows 100 a day for the whole
hosted application (6.2). That is the reason for the daily cap. The world's bulk history is still stored as
already-read records.

**Many senders in the synthetic world (DATA-06)**

- Each supplier's address on file is a plus-address on a team inbox (5.14).
- The generator writes one email file for each emailed document, with a label: the company, the supplier,
  the sender, and whether the message should be filed, held or refused under each intake mode, and why.
- **Cases with known answers:** a bill forwarded by the company's own accountant; a bill forwarded by a user
  whose role may not upload; a known supplier writing directly; a known supplier writing from a new address;
  a bill passed on by an automatic rule, with the supplier still as the sender; a display name that says
  one supplier above another supplier's address; a stranger; a message that fails the sender checks; two
  bills in one message; a logo image beside the bill; a `.zip` or `.exe`; the same message twice; an
  instruction to the AI in the body; a file over the size limit.
- **Live sessions use real mail.** Team members and testers send from their own inboxes to the intake
  address. What is matched is the address the mail is really sent from. Whether Gmail lets a person send
  *from* their own plus-address was not established, and Exchange Online does not allow it `[150]`. So:
  - In staff-only mode a person forwards as the one account whose email is the address they send from. A
    tester with a single account needs no set-up. A team member who holds several accounts through
    plus-addresses can forward only as the account registered under the plain address.
  - In the wider mode the roster lists a second real address as a supplier's contact. Each team member has
    a student and a personal inbox, so one can be their account and the other a supplier.
  - Scale comes from the folder reader.

**Limits of this design**

- Synthetic data only. Real supplier mail is real client data and waits for SAIC (4.6 point 8).
- Mail is picked up every few minutes, not at once.
- A supplier whose own mailbox has been taken over passes the sender checks. The later controls are what
  catch that case: the bank-detail flag, the limits and the batch. The same holds for a staff member's
  mailbox, in either mode.
- In staff-only mode the supplier's own address is not checked at all. The system relies on the staff member
  who forwards the bill, which is today's position with an upload.

---

## 6. Fit with our limits

### 6.1 Two host profiles

| | Small: Render, 512 MB (live demo) | Large: the MSI Katana with Docker, or Oracle's free Arm server (team staging) |
|---|---|---|
| Memory | 0.5 CPU, 512 MB, USD 7 a month `[42]` | Oracle: 2 OCPUs and 12 GB free `[43]`; the widely quoted 4 and 24 is out of date. The Katana: its free memory and disk space were not reported, so OPS-01 measures them first |
| Processes | One API process; one inline worker | One API container with more inline workers, Postgres, HTTPS proxy |
| Agent jobs | Take turns with OCR on the single worker | Run beside OCR |
| Database | Neon | Postgres on the same server, demo data only |
| Local model | None | Optional small model for overnight shadow replays; speed unmeasured |
| Data allowed | Synthetic only (4.6 point 8) | Synthetic only (4.2) |

Worker counts and "agent jobs may run beside OCR" are settings, so the same image serves both.

**Memory, verified in `reports/RAM_and_extraction_options.md` (8 Dec):** idle about 100 to 150 MB; 399 to
415 MB during the 2 Dec booth demo (1-minute averages); about 345 MB held after OCR has run once. The agent layer is database reads and writes, with no new library, so its footprint is small.
The acceptance test for every backend package is that the OCR peak on the small profile does not rise. Moving
OCR to a child process, the RAM report's first recommendation, stays the right fix for the peak itself.

**Oracle free tier, verified on Oracle's pages `[43]`:**

- Free servers exist only in the home region, and the home region cannot be changed after sign-up `[116]`.
  Free capacity in a region is not guaranteed, and it cannot be checked before signing up.
  **Decided (relayed), 16 December: the home region is Singapore (Singapore).** Jonathan's screenshot of the
  sign-up form shows no Malaysian region, so Kulai cannot be chosen. The nearby regions it lists are India
  West (Mumbai), Indonesia North (Batam), Japan Central (Osaka), Japan East (Tokyo), Singapore (Singapore)
  and Singapore West (Singapore). The reasons given for Singapore (Singapore) are that it has the longest
  track record of these and is close to the Neon database; the planner checked neither. Closeness to Neon
  matters only if staging uses a Neon branch, and this plan's staging runs its own Postgres (table above).
  Staging records then sit outside Malaysia. That is acceptable only because staging holds synthetic data
  (4.2). Where real records may be hosted stays a question for SAIC (section 3.5, 10.2).
- No PostgreSQL in the free database list, so Postgres runs in a container.
- A server is reclaimed as idle only if CPU, network and memory are all under 20% for seven days. A small
  health-check ping does not lift CPU or network to 20%, so by itself it does not prevent reclaim. What helps:
  size the server small (1 OCPU with 4 to 6 GB, so that 20% of memory is about 1 GB), read the memory figure
  on Oracle's metrics page in the first week, and run the nightly shadow and evaluation jobs there as real
  scheduled work. An uptime check from outside tells us if the server has stopped. No pay-as-you-go upgrade is
  assumed.
- **Design for reclaim anyway.** The server holds nothing that cannot be rebuilt from the repository, the
  environment file and a seed script, so losing it costs an hour.
- The backend looks ready for Arm: the image starts from `python:3.12-slim`, and `onnxruntime` ships Arm wheels
  for Python 3.12 `[47]`. The other packages need one build and one OCR run on the server to confirm.

**Is Oracle Free workable for staging? (revision 3)**

Jonathan saw only Singapore offered last month, and his sign-up failed. What could be checked on Oracle's
own pages on 16 December:

- **Kulai exists and is a normal commercial region.** Malaysia West 2 (Kulai), `ap-kulai-2`, became available
  on 2 February 2026 with one availability domain `[116]`, and it is in Oracle's public region list `[43]`.
  Oracle's FAQ says the free tier is available "in all regions where commercial Oracle Cloud Infrastructure
  service is available", and adds that if the first-choice region is not available, pick an adjacent one
  `[115]`.
- **Update, 16 December (relayed): the sign-up form does not offer Kulai.** Jonathan's screenshot of the form
  lists six nearby regions and no Malaysian one, whatever the FAQ's wording suggests. The home region is
  therefore Singapore (Singapore), `ap-singapore-1`.
- **The free Arm allowance is 2 OCPUs and 12 GB** (checked again on 17 December; 13.6), and it can be
  created in any availability domain of the home region `[43]`. An "out of host capacity" error means the
  region has no free Arm capacity at that moment. Oracle's advice is to try another availability domain or
  wait `[43]`, and its FAQ says this can take several days `[115]`. Singapore (Singapore) has a single
  availability domain `[43]`, so there waiting is the only option.
- **Upgrading to pay-as-you-go** keeps the free resources free and charges only above the free limits
  `[43]`. Oracle does not promise that it gets Arm capacity sooner. It needs Jonathan's approval (4.2).

**Why a sign-up usually fails, and how to retry**

1. **The card.** Oracle accepts credit cards and debit cards that work like credit cards. It does not accept
   debit cards with a PIN, or virtual, single-use or prepaid cards `[115]`. Many Malaysian debit cards and
   e-wallet cards fall in the refused groups. Check that online and overseas transactions are switched on.
2. **The details.** Name and billing address must match the card statement exactly `[115]`. Choose
   **Singapore (Singapore)** as the home region. It cannot be changed afterwards `[116]`.
3. **One account per person.** Oracle allows one free account per person and forbids attempts to create more
   `[115]`. Do not retry with another person's card or email under Jonathan's name. A teammate may open their
   own account with their own details.
4. **The network and browser.** Turn off any VPN, and use a normal browser profile with no ad blocker. This is
   community advice; no Oracle page was found that states it.
5. **Wait before retrying.** Oracle places a small authorisation hold that the bank removes in three to five
   days `[115]`. Retry once after that.
6. **If it fails again, stop.** Jonathan decided to drop Oracle after one more attempt (4.9). For the
   record, Oracle's FAQ says its sales team can help with a failed sign-up `[115]`.
7. **After it works:** create the Arm server at once, set a budget alert, and sign in at least once a month.
   Accounts left idle for 30 days may be closed `[115]`.

**The plain answer.** Oracle Free is workable but not dependable. The sign-up may fail again, Arm capacity is
not guaranteed, an idle server can be reclaimed, and the account can be closed. **Nothing in the core slice
needs it.** Every package runs inside Render's 512 MB, as designed in this section.

**Decided (relayed), 16 December** (4.9): try Oracle **once more**, with the checklist above. If it fails
again, drop it. Staging is then the MSI Katana with Docker, and Render stays the live host.

**Where things run**

1. **Render is the live demo host.** It is always on and already paid for.
2. **The MSI Katana with Docker is staging**, and it is also the AI box (6.3). OPS-01 produces one compose
   file that starts the API, Postgres and the HTTPS proxy from the same image. It is the place for seeding
   the world, shadow replays and experiments. It is on only during test, UAT and demo sessions.
3. **Oracle, if the one retry works.** The same compose file moves there unchanged, and staging becomes
   always-on.

When staging runs on the Katana, the backend and Ollama are on the same laptop. The backend then reaches
Ollama at the Docker host's address with no tunnel. The model client accepts that address as private
(verified in `text_llm.py`: a host name ending `.internal`). Whether Ollama answers a container while it
listens only on the laptop itself was not tested. BOX-01 checks it. If it does not, Ollama is opened to
Docker's own network only, never to the local network or the internet.

Other free hosts were checked and none clearly gives an always-on container with at least 1 GB of memory for
nothing; the research brief lists them. A larger paid Render plan would also solve it, and would need
Jonathan's approval.

### 6.2 Model and email budget

| Step | Model calls it adds |
|---|---|
| Bills proposal from supplier history | 0 |
| Bills proposal for a supplier with no history | 0 or 1; always tier 3 |
| Bank matching | 0 |
| Controls checks | 0 |
| Payment journals, bank charges, regular bills, small receipts | 0 |
| First reminder and document request | 0. The message is a fixed template, and no model is called on the way to sending (4.9) |
| Close and collections drafts | 0, or 1 when a person asks for better wording (today's behaviour) |
| Investigator (phase 4) | Up to 3 per item, on request |
| Ask | Up to 3 per question (today's behaviour) |

The tier 1 and tier 2 paths add no model calls after extraction. That keeps them inside any plan's limits,
makes them repeatable for an auditor, and removes the model from the decision to act.

**Limits and prices, verified:**

- Groq free plan: 10 requests a minute, 100 requests a day, 8K tokens a minute and 200K tokens a day, per
  model, for `gpt-oss-120b` and `gpt-oss-20b` `[39]`. Developer plan: 1K requests a minute, 500K a day. The
  limits apply to the organisation, not to each person or key. Which plan the hosted key is on was not
  checked; the Groq console shows it.
- `gpt-oss-120b` costs USD 0.33 in and 0.71 out per million tokens `[40]`. For 200 agent runs a day at 6K in
  and 1K out, the research brief estimates about USD 16 a month on the 120b model or USD 8 on the 20b.
- Groq keeps no inference data by default and offers zero data retention to all customers `[41]`.
- Cheapest alternatives: OpenAI `gpt-6-luna` and Claude Haiku 5.5, both USD 0.10 in and 0.50 out `[44]`.

**Proposal:** build and evaluate on the free plan with synthetic data. Before any real client data, SAIC
decides between a paid key with zero retention and a local model (section 10).

**Keys: one organisation for each hosted service (revision 3)**

The team can have at least five Groq keys, one per member. Whether they may be pooled was checked in Groq's
terms on 16 December.

- **Pooling is forbidden, in plain words.** Groq's Acceptable Use Policy (effective 15 October 2025) bars use
  "beyond published parameters, rate limits, or use limitations, including by registering multiple accounts
  or orchestrating usage between multiple organizations" `[112]`. Its Services Agreement also bars use
  "intended to avoid incurring Fees" `[113]`. Rotating five members' free keys inside one application to get
  five times the quota is exactly that.
- **Limits belong to the organisation**, not to a person or a key: "Rate limits apply at the organization
  level, not individual users" `[39]`. Projects inside an organisation get their own keys, but a project's
  limit can only equal or undercut the organisation's `[114]`. Extra keys inside one organisation add nothing.
- **The setup. Decided (relayed), 16 December** (4.9), and updated later that day:
  1. **One Groq organisation for the team: Jonathan's existing one.** He invited the four other members
     into it as Developers, instead of creating a separate organisation. It is to be renamed for the team.
  2. **A "hosted" project with its own key, for Render** and for staging. The provider chain in
     `AI_PROVIDERS` never lists two Groq accounts, and no code rotates keys.
  3. **A "dev" project with a lower limit**, for members' testing inside the team organisation, so that
     testing cannot starve the hosted application.
  4. **Members' heavy personal testing stays in their own personal organisations**, with the key in their
     own local environment file on their own machine. That is one person's own use within that person's own
     limits.
  5. **No rotating of personal keys to pool limits.** A personal key never goes into a hosted service, a
     shared script or a teammate's machine. Bulk jobs run on the AI box (6.3).
- **What Groq's Projects page says** (read on 16 December `[114]`):
  - Each project has its own keys and its own request limits for each model. A project's limit can be set
    equal to or below the organisation's, never above, and the organisation's limit stays the ceiling for
    all projects together.
  - A project with no limit of its own inherits the organisation's, so it could use the whole allowance.
    That is why the dev project needs a figure.
  - The page's examples are in requests a minute. It does not say whether a figure for a day can be set for
    a project; the console shows that. **Proposal:** if it can, set the dev project to 20 requests a day on
    the extraction model, which leaves 80 of the free plan's 100 for the hosted project. If only a
    per-minute figure can be set, the day's count is not protected, and the working rule is that members
    test in their own organisations.
  - Token-per-minute limits are enforced for the organisation only and cannot be set per project.
  - "Developer: Currently same as Owner." Every invited member can therefore create and delete keys and
    change limits in both projects. The dev limit guards against accidents, not against a member.
- **Invitations are settled.** The four invitations went out from Jonathan's console (relayed). Before that
  the only evidence was a forum answer describing the Team page and its roles, seen as a search result
  `[165]`.
- **Planner's note: Jonathan's own testing.** The team organisation is his own account, so his own tests
  now draw on the team's allowance. They go through the dev project, and his bulk runs go to the AI box.
  Whether one person may hold a second organisation for this was not checked against Groq's terms, which
  bar "registering multiple accounts" to get past limits `[112]`.
- **Still Jonathan's to do:** rename the organisation, create the two projects, set the dev limit, and put
  the hosted project's key on Render. Changing a key on Render is his action (10.3).
- **Getting more quota the allowed way:**
  - **Decided (relayed):** at UAT the organisation stays on the free plan. Pay-as-you-go with a hard monthly
    cap of about USD 5 is allowed only if the free plan blocks UAT, and only with Jonathan's explicit yes at
    that time.
  - What the paid plan gives: 1,000 requests a minute and 500,000 a day `[39]`, and a spend limit can be set
    `[114]`. The models page lists `gpt-oss-120b` at USD 0.33 per million tokens in and USD 0.71 out `[114]`.
    A document of about 2,000 tokens in and 500 out then costs about USD 0.001, so USD 5 covers about 5,000
    documents. This is the planner's arithmetic.
  - Keep bulk history out of the model altogether. The world seed stores history as already-read records
    (5.14).
  - Run bulk evaluation on the AI box (6.3).
- **Why it matters for UAT.** On the free plan the hosted application gets 100 extraction requests a day in
  total. A few testers uploading documents can use that up in a morning, after which the reader falls back to
  rules. Ask uses a different model with its own allowance, so it is not affected.

**Is Ask on? (verified in the code)**

- Ask answers only when `AI_ASSIST` is set to on (`services/assistant/config.py`); the default is off. The
  same switch turns on the wording help in close, the insights commentary, the reminder drafting and the
  anomaly notes.
- `render.yaml` on `features` sets the extraction model (`AI_MODEL=openai/gpt-oss-120b`) and does not mention
  `AI_ASSIST`. **Confirmed by Jonathan, 16 December (relayed): `AI_ASSIST` is on in the Render dashboard.** So
  Ask and the other wording features answer on the live demo today (4.9).
- The two are separate switches. Extraction can run on `gpt-oss-120b` while Ask is off. When Ask is on and no
  model is named for it, it uses `openai/gpt-oss-20b`.
- OPS-01 now declares `AI_ASSIST` in `render.yaml`, with its value kept in the dashboard, so the setting is
  visible in the repository.

**Email allowance.** Brevo's free plan allows up to 300 emails a day (confirmed on Brevo's pricing page on 16
December `[61]`). Sign-in codes, invitations, reminders and document requests all draw on it. Everything goes
through the existing Brevo sender (decided, relayed; 4.9); `BREVO_API_KEY` and `BREVO_FROM_EMAIL` are set on
Render.

| Use | Daily budget | Why |
|---|---|---|
| Automatic messages: first reminders and document requests | 100 across the platform, 20 for a company (4.7) | A hard cap in code. Anything over it stays a draft for a person |
| Sign-in codes and invitations | The other 200 | One email for each sign-in. Twenty testers signing in five times a day is 100 |
| Seeding the world | 0 | Accounts are created directly (5.14) |
| Incoming mail (5.15) | 0 | Reading a mailbox sends nothing |

Synthetic customers now have real, team-owned addresses (5.14). So every automatic reminder in a test is a
real send and counts against the 300. The cap on automatic messages is what keeps room for sign-in codes.

### 6.3 The team's AI box: a laptop GPU

Rewritten in revision 3. **Proposal**, except where marked verified.

**The hardware**

- **Decided (relayed), 16 December** (4.9): the AI box is the **MSI Katana**. Jonathan confirmed its GPU as
  an **RTX 4070 Laptop GPU with 8 GB** of dedicated memory. NVIDIA's table agrees: it lists 8 GB for the 4070
  laptop GPU `[117]`. Revision 3 had assumed a 4060, which also has 8 GB, so the sizing below is unchanged.
  MSI sells Katana models with several GPUs `[118]`, which is why the confirmation mattered.
- It stays on **Windows, with Ollama installed natively**. No Linux.
- It is **on only during test, UAT and demo sessions.** Groq is the fallback at all other times.
- For comparison, an RTX 3060 laptop GPU has 6 GB `[117]`. The "6 GB" column below is what a teammate with
  such a laptop can run for their own development.

**What fits**

| Job | Fits in 6 GB | Adds with 8 GB (the box) | Notes |
|---|---|---|---|
| Reading a page (OCR by a vision model) | GLM-OCR, 2.7 GB under Ollama, MIT licence `[120][121]` | The same, with more room for large pages | PaddleOCR-VL scores higher on the public benchmark, but its documented route is Linux or Docker, not plain Windows `[121]`. On the box it would run only inside Docker Desktop, so GLM-OCR under Ollama is the first choice |
| Turning text into fields, or checking them | `qwen3:4b` and `phi4-mini` (2.5 GB each), `gemma3:4b` (3.4 GB), `qwen3.5:4b` (3.3 to 4.0 GB) `[46][120]` | `qwen3:8b` (5.2 GB); `qwen3.5:9b` only just (6.6 to 7.6 GB) `[120]` | `gpt-oss:20b` is a 14 GB download that needs about 16 GB, so it fits neither `[120]` |
| Embeddings (5.13) | `bge-m3` or `qwen3-embedding:0.6b` `[121]` | The same | These also run on a CPU |

Only one model should be loaded at a time on either card, so OCR and a text model do not push each other
out of memory. No model card states how much video memory it needs, and no speed was measured on these
laptops; both are for BOX-02 to measure.

**What accuracy to expect against Groq's `gpt-oss-120b`**

- **No published test compares them** on invoices or receipts. None was found for `gpt-oss-120b` at all.
- The nearest evidence: on a public receipts set, a 4-billion-parameter local model got 54% of fields exactly
  right, against 87% for a large hosted model `[122]`. That test fed the models images, and ours feeds them
  OCR text, so it is a rough guide only.
- So a small local model should not replace the hosted reader. Its uses are a second opinion, a fallback
  when the hosted quota is spent, and bulk jobs where speed does not matter. Small models also remain a poor
  fit for multi-step tool loops `[20]`.
- **The better bet is the OCR.** On the main public test of page reading, the two leading small OCR models
  score 97.4 and 95.2 out of 100 `[119]`. That test measures reading a page into text, tables and reading
  order. It does not measure pulling fields out of a receipt, and no model card confirms Malay.

**Why this is tied to the workload measure.** Most lanes need every required field of a document verified
against the page (`fields_verified`, 5.5). The published reading accuracy is 91.8% of fields (section 7). If a
bill had 9 required fields and errors were independent, all 9 would be right on only about 46% of bills
(0.918 to the power 9). At 95% per field that becomes 63%, and at 97% it becomes 76%. The 9 and the
independence are assumptions for illustration. The real share is measured by AG-02. The point holds either
way: a few points of reading accuracy move the touchless rate by tens of points. BOX-02 measures what a
better OCR does to that share on our own labelled world, and BOX-03 is built only if it helps.

**Two ways to use the box**

| Mode | How it works | Needs a tunnel? | When |
|---|---|---|---|
| 1. Batch (recommended first) | The laptop runs the job itself and writes the results to the database: reading the labelled world, the OCR and model comparison, embeddings for the library, shadow replays | No. The laptop calls out; nothing calls in | Whenever the laptop is on |
| 2. Live fallback | The hosted backend lists the box as its second provider: `AI_PROVIDERS=custom,ollama`. Groq is tried first, then the box, then the rule reader, which is how the provider chain already works (verified in `services/extraction/ai/text_llm.py`) | Yes from Render. No when staging is the Katana itself (6.1) | Only during a session, while the laptop is on |

**Reaching the box from Render (mode 2)**

**Decided (relayed), 16 December** (4.9): remote access goes through a Cloudflare Tunnel behind an access
key. Ollama is never exposed directly.

- **Ollama listens only on the laptop itself** by default, and its API has no sign-in `[120]`. That stays so.
- **A Cloudflare Tunnel opens the connection outward from the laptop**, so no router change is needed
  `[124]`.
- **A named tunnel needs a domain.** Cloudflare's guide says a website must be added to Cloudflare before an
  application is published through a tunnel `[124]`. The team has no domain, and buying one needs Jonathan's
  approval.
- **A quick tunnel needs no account and no domain** `[124]`. It gives a temporary `trycloudflare.com` address
  for as long as the process runs. It has no uptime guarantee, allows 200 requests in flight, and is meant
  for testing and development `[124]`. That suits a box that is on only during sessions.
- **The access key.** A small proxy on the laptop sits between the tunnel and Ollama and refuses any request
  without the right bearer key. The backend already sends `AI_OLLAMA_API_KEY` as a bearer header and accepts
  an HTTPS address for the `ollama` provider (verified in `text_llm.py`), so no backend code changes. A
  named tunnel could use Cloudflare's own service tokens instead `[124]`; the backend does not send those
  headers today.
- **What a session costs in steps.** A quick tunnel's address changes each time it starts. So the hosted
  backend's `AI_OLLAMA_BASE_URL` has to be set for each session. On Render a changed variable reaches the
  running service only after a redeploy or restart, which is Jonathan's action. This is Render's usual
  behaviour and was not re-read on its pages today. For that reason:
  - **Mode 1 comes first and needs none of this.**
  - **When staging is the Katana itself, no tunnel is needed** (6.1).
  - Mode 2 from Render is for a planned demo session. It becomes routine only if a domain is bought.
- Tailscale was the other option in revision 3 `[123]`. It is not used, because the decision names
  Cloudflare.

**When the laptop is off.** Nothing breaks. In mode 1 the job waits. In mode 2 the provider chain moves on
after a short timeout: Groq first, the rule reader last. Ask falls back to keyword search (5.13). The box
must never be the only provider for the hosted demo, and synthetic data only may pass through it (4.2).

### 6.4 Frameworks and scheduling

- No agent framework (4.3). No self-hosted tracing stack: Langfuse's minimum is 16 GB. Runs are traced in our
  own tables.
- Scheduling: the existing queue supervisor loop (5-second cycle, started in the API lifespan) calls a
  dispatcher tick that claims due rows from `agent_jobs`. The large profile runs the same loop with more workers. A USD 1 a month Render cron `[42]` is the fallback if in-process scheduling ever threatens the
  512 MB limit.

---

## 7. Measures

### 7.1 Workload: the headline measure

The point of the system is that people do less routine work. So the first measure counts what people still do.

| Measure | Definition | Baseline today (verified in code) | Target (proposal) |
|---|---|---|---|
| Human steps per item | Decisions made by people between an item's arrival and its final state, counted from `audit_logs` and the agent log. An item is a document or a bank line | Clean supplier bill: at least 3, by two people. Bank line with a matching bill: 1 to confirm, 1 more by a local admin to record the payment. Bank charge: 1. First reminder: 1, sent outside the system. Scanned receipt: cannot be posted | Clean bill 1 with one approver, 0 in a tier 2 lane. Matched bank line 0. Charge 0. First reminder 0. Small receipt 0 |
| Touchless rate | Share of items that reach their final state with no human step before the batch review | 0%: nothing posts, matches or sends by itself | Provisional, by item type, on the synthetic world. Bank lines: 60% by the end of phase 3, about what Xero reports for itself `[73]`. Supplier bills: 25% by the end of phase 3, when only the known-supplier lane posts by itself and most other clean bills take one approval; 50% by the end of phase 4, if the reading work raises the fully-verified share; never promised above about 80%, because about 18% of bills hit an exception on average in the teams one survey covers `[137]`. Small receipts: 50% by the end of phase 4. Reset once AG-02 reports the ceiling each lane can reach |
| One-touch rate | Share of items needing at most one human step | Not measured | Provisional: 90% by the end of phase 4 |
| Review load | Items a reviewer opens in the batch, over items the agents handled at tier 2 | Does not apply | About 1 in 5 while lanes are new, 1 in 10 after; never below the platform floor (4.7) |
| Human minutes per 100 items | Active time from the existing effort-study timers (`services/routes/effort/routes.py`) and from the approval and batch screens | The effort study measures review against manual typing on public samples. No figure for the whole flow exists yet | Reported before and after; no figure is promised until the baseline exists |
| Fully verified documents | Share of documents on which every required field is verified against the page and no person edited anything. Most lanes need this (`fields_verified`, 5.5), so it caps the touchless rate for documents (6.3) | Not measured for whole documents. Per field, the published figure is 91.8% (below) | Reported by AG-02, and again after every change to the reading step (RAG-02, BOX-02, BOX-03) |

Vendors define "touchless" in their own ways (section 3.6), so ours is stated here and reported with its
denominator. For scale, Xero reports over 60% of bank lines reconciled automatically `[73]` and Digits claims
96.2% of transactions untouched `[83]`; both are the vendors' own figures. The provisional targets are the
planner's guesses, written down so they can be wrong in public.

### 7.2 Safety and evidence

| Measure | Definition | Target (proposal) |
|---|---|---|
| Agreement rate | Share of agent proposals where the person's final result matched exactly. Bills: no field edited, approved, and the posted journal equals the proposed one (same plan hash). Bank: the same match confirmed | At least 95% over at least 50 items before a lane goes live |
| Would-be-automatic errors | Proposals the policy would have let through where the person decided differently | 0 before going live; each one is reviewed |
| Coverage | Share of items that qualify for each lane. Denominators: all bank lines in confirmed imports; all supplier bills; all receipts; all overdue invoices | Reported per lane against the ceiling from AG-02 |
| Undo rate | Agent actions flagged, undone or reversed, over agent actions executed | Under 2% in any 30 days, else the lane pauses |
| Wrong reminders | Reminders sent where the customer had already paid, or a promise or dispute was on file | 0. One pauses the lane |
| Sample finding rate | Sampled items flagged, over items sampled, with the upper bound it implies `[60]` | Reported per lane |
| Oversight health | Batches reviewed on time; median seconds per reviewed item; approve-without-opening rate; median seconds per one-step approval | Batches within 2 working days |
| Cost | Model calls and tokens per document; OCR memory peak on the small profile | 0 added calls on tier 1 and 2 paths; peak unchanged |
| Consistency | For steps that use a model: all 3 of 3 repeated runs give the same result on the scenario set. Agents that pass once often fail on repeats `[21]` | Reported per scenario |
| Multi-period drift | After three synthetic months run by the agents, the trial balance equals the reference | Exact match |

The existing extraction figures stay the baseline for reading (historical results): the published hold-out
figure is 91.8% of fields (732 of 797, run 1). Run 3 on 1 Dec 2026 scored 92.7% with 0 false fills but was not
published, because one document failed.

---

## 8. Roadmap

| Phase | What ships | Tier movement | Exit measure |
|---|---|---|---|
| **0. Quick wins** | Audit log made append-only; a report on today's workload and each lane's ceiling; a portable container profile for staging; a posting path for scanned receipts; question cards in Ask; the synthetic world with its labels and seed command, including emailed documents; a capture mode for outgoing mail; the sign-in fix, locked and scanned dependencies, fail-closed settings, the company-isolation test and the AI use and security policy | None | The report states human steps per item today, and what share of demo bank lines, bills and receipts each lane could cover |
| **1. Foundations** | Agent identities and log, action registry, policy engine with lanes (all off), agent job queue | None visible | An agent identity can submit a document for review through the action layer in a test, the action is logged with a valid hash chain, and all existing tests pass |
| **2. Shadow** | Bills and Bank agents record proposals; nightly outcome matching; shadow report per lane; console; scenario set; near-match supplier lookup; email intake with its checks; security alerts, the hold on changed bank details and the attack set | None | Agreement rate, would-be-automatic errors and coverage are reported per lane on the demo companies; every emailed document in the world is filed, held or refused as its label says |
| **3. First live autonomy** | Bank matches at tier 1 by reference and by the wider rule; clean documents prepared by the agent for one approver; payment journals and safe-set bills at tier 2; the batch reviewed by risk; the workload report; the mailbox reader for email intake; the UAT kit | Bank matching 3 to 1. Clean bills from two people to one. Payment journals and safe-set bills 3 to 2 | Section 7 thresholds met with replay evidence, labelled as such; touchless rate reported against its ceiling; undo rate under 2%; every batch reviewed on time |
| **4. Wider tier 2 and continuous help** | Bank charges and interest, regular bills and small receipts at tier 2; Close agent; Collections agent; Investigator; same-supplier examples for reading; the guidance library for Ask; the AI box and the reading comparison; then, last, the first reminder and the document request by email | Charges, regular bills and small receipts 3 to 2. Close checks and chasers from on-request to continuous tier 1. First reminder from person to 2 | Touchless and one-touch rates against target; zero wrong reminders in shadow before the reminder lane is offered |
| **5. Governance, evidence and reach** | Audit pack export, model fingerprint guard, budgets with a usage meter, nightly Controls sweep, oversight and workload figures on the console, an overview across companies for SAIC, a file export to other accounting software, similar past exceptions for the Investigator, email intake on the console, and a second OCR if the comparison supports it | None | An outsider can verify a period's agent log from the export alone |
| **Later** | MCP adapter on the action registry; a full multi-company working queue for accounting firms; a direct API connection to one vendor (INT-02, on hold), and later a two-way one; a signed webhook that a client's own n8n, Zapier or Make can listen to; a company's own address, such as `bills@` on its domain, routed to the intake through a mail provider's inbound webhook, in place of the polled mailbox (5.15); a screen for company policy notes; reading known suppliers by rules first, to save model calls; an e-invoice deadline watcher | | |

**No dates are fixed** (decided, relayed; 4.6 point 2). The team builds through the semester break. Phases 0
to 3 are the **core slice**: the client's request in its smallest complete form. Builders start there. Phases
4 and 5 follow, and every package stays in the plan.

**Proposed on 17 December (section 14):** a north-star sequence of five spikes, five packages for the core
slice, sixteen next and six as a stretch. It is not agreed, and it changes nothing in the table above.

---

## 9. Work packages

**Rules for all packages**

- One branch from `features` and one pull request per package. Nothing merges to `features` or `main`, and
  nothing is deployed or applied to a shared database, without Jonathan's approval.
- Three builder sessions run at a time. The coordinator session reviews each pull request before Jonathan
  is asked to approve the merge (4.6 point 4).
- **A fourth builder works on the frontend only** (decided, relayed, 17 December; 4.11). It owns every frontend
  package from UI-01 on, builds one pull request at a time, and is the first to pause if usage limits are hit (9.10).
- Synthetic data only. No package reads, stores or tests with a real client document (4.6 point 8).
- A package may edit only the shared files listed for it in 9.8. New files go under the paths named in the
  package.
- Every backend package keeps the existing test suite green and adds tests in the existing layout
  (`tests/unit/<area>/`, `tests/integration/test_*_postgres.py`).
- Every package is off by default behind `AGENTS` (`off`, `shadow`, `on`), read in `services/agents/config.py`
  in the same style as `services/assistant/config.py`.
- New backend code lives in `services/agents/`; new routes in `services/routes/agents/`.
- **Building a lane and switching it on are separate.** Every lane ships off and runs in shadow first. The
  switch is a company setting that the evidence in 4.4 point 7 unlocks. No package turns a lane on for anyone.
- **Every security refusal can be traced** (decided, relayed; 4.10). It returns a reason code and a request
  ID, and the server log carries the same ID. Each security package's pull request adds a short "how to
  debug this" note.
- **The security packages are the exception to the two rules on `AGENTS` and on paths.** GOV-01 and SEC-01
  to SEC-07 harden what is live, so each is on once it is merged and deployed, and each names its own paths.
- **Every pull request adds `docs/specs/<package id>.md`** (decided, relayed, 17 December; 4.11): the package's
  text, the decisions made while building, and how it was checked (13.4, point 7).
- **The definition of done in 13.4, point 4, applies to every package** (decided, relayed, 17 December; 4.11).

Sizes: S is up to about a day, M two to four days, L about a week, for one builder session with review.

There are 70 packages here. Decided on 17 December and defined elsewhere: nine role packages in 15.9, nine packages in
13.7, five spikes and five core packages in 14.8, and seventeen UI packages in `agentic_ui_ux_design.md`, section 7
(4.11). Sixteen more were decided on 22 December and are in 9.11. So the plan has 131 decided packages, and 19
more in 14.8 are approved in principle.
The 42 of revision 2 stay: 36 backend, 2 hosting and 4 frontend. Revision 3 added 16,
each marked **new in revision 3**: 5 for the synthetic world (DATA), 1 for mail (MAIL), 1 UAT kit, 5 for
retrieval (RAG), 3 for the AI box (BOX) and 1 integration on hold (INT-02). Packages marked **new** or
**changed** with no revision named came from revision 2. Revision 3 also changed the text of AG-02, AG-05,
AG-13, AG-14, AG-17, AG-30, AG-31, OPS-01, INT-01 and FE-04.

On approval, 4 packages were added for email intake, each marked **new after approval**: DATA-06, MAIL-02,
MAIL-03 and FE-05 (5.15). Jonathan approved 5.15 later the same day, with the intake mode added, and the
text of those four packages and of UAT-01 carries it. The text of DATA-02, DATA-05, MAIL-01, AG-17, AG-31,
UAT-01, OPS-01, BOX-01, BOX-02 and INT-01 changed to carry Jonathan's answers (4.9), and each says where.
Waves 0 to 5 are the core slice
(9.7).

On 17 December, 8 packages were added after the security review, each marked **new, approved 17
December**: GOV-01 and SEC-01 to SEC-07 (4.10). They sit at the end of 9.1 and of 9.3 and are part of the
core slice.

### 9.1 Phase 0: quick wins

**AG-01 · Audit log made append-only** (S, risk: medium)
- Goal and tier: make `audit_logs` tamper-evident. Moves no tier; it is the evidence base for all of them.
- Touches: a new migration in `database/migrations/`; the `audit_logs` section of
  `database/PostgreSQL Database schema.sql`.
- Needs: nothing. Must merge before AG-03 (same schema file).
- Done when: UPDATE and DELETE on `audit_logs` are refused; `agent` is an allowed role value; the existing
  foreign keys still work. Both are `ON DELETE SET NULL`, which updates audit rows when a user or tenant is
  deleted, so the trigger must allow exactly that change or the keys must be changed.
- Measure: a test proves a direct UPDATE fails and that deleting a test user still works.

**AG-02 · Workload baseline and lane ceilings** (M, risk: low; **changed**)
- Goal and tier: measure, before building, how much human work there is today and how much each lane could
  remove. This sets the targets in section 7.
- Touches: new `scripts/agents/opportunity_report.py` (read-only SQL) and a short result note in `reports/`.
- Needs: nothing. Parallel with everything. Running it against a shared database needs Jonathan's approval.
- Done when: per company it reports human steps per item today by item type, counted from `audit_logs`; for
  bank lines, how many matches the reference rule and the wider rule would each confirm, and how many of
  those are wrong against the demo packs' known answers; the share of bills from suppliers with 3 or more
  earlier approvals; the share that are regular monthly bills inside the amount band; the share of receipts
  at or under RM 100; the share of bank lines that look like charges or interest; and the number of overdue
  invoices in the first reminder stage. Added in revision 3: the share of documents with every required field
  verified (7.1), and the share of bills, receipts and payments under each default limit in 4.7, so the
  defaults can be reset from evidence. It runs on the seeded companies first, and on the world once DATA-05
  has loaded it.
- Measure: each figure with its count and denominator. The starting point is known: the reference rule gets
  22 of 131 with 0 wrong.

**OPS-01 · Portable container profile and staging host** (M, risk: medium; **changed in revision 3**)
- Goal and tier: run the same image on a larger host. Moves no tier.
- Touches: new `deploy/` folder (compose file for API, Postgres and HTTPS proxy; example environment file;
  build-and-smoke script; seed script); new `docs/DEPLOY_STAGING.md`; optionally a new scheduled workflow file
  for the uptime check. `Dockerfile` only if the Arm build needs it. `render.yaml`: declare `AI_ASSIST`, with
  its value kept in the dashboard (6.2).
- Needs: nothing. Parallel with everything. The first target is the MSI Katana with Docker Desktop on
  Windows (decided, 4.9). Oracle follows only if Jonathan's one retry opens the account (6.1).
- Done when: the image builds and passes one OCR run on the Katana, and on an Arm machine too if the Oracle
  account opens; all secrets come from environment variables; a 512 MB memory cap can be switched on to
  reproduce the Render profile; the host can be rebuilt from the repository in under an hour; an outside
  uptime check reports a stopped server, where the host is meant to be always on; no paid upgrade is needed;
  the document says demo data only, how to move to another account, and how SAIC would run the same image
  itself, because that guide is part of the handover (10.2).
- Measure: OCR peak memory with and without the cap; rebuild time.
- Added on 17 December (decided, relayed; 13.7 and 4.11): the uptime check is required, not optional, and it runs
  from outside the host. A check that runs on the host stops with the host `[217]`.

**OPS-02 · OCR in a child process** (M, risk: medium)
- Goal and tier: remove the OCR memory plateau. Moves no tier. This is Option B in
  `reports/RAM_and_extraction_options.md`, restated here because agent jobs share the worker.
- Touches: the OCR call site under `services/extraction/` only.
- Needs: nothing. Parallel with everything.
- Done when: memory returns to the idle level after each document on the small profile; extraction results on
  the hold-out set are unchanged.
- Measure: plateau memory before and after.

**LED-01 · Scanned receipts can be posted** (M, risk: medium; **new**)
- Goal and tier: give receipts a posting path. Moves no tier by itself. The `receipt.small` lane needs it,
  because today the scanned posting path refuses anything but an invoice, bill or credit note (verified).
- Touches: `services/routes/erp/posting.py` (new `plan_for_receipt`) and `services/routes/erp/documents.py`
  (the scanned posting path accepts an approved receipt).
- Needs: nothing. Parallel with everything. No schema change: the account the receipt was paid from is an
  argument the caller supplies, so nothing is added to `erp_posting_accounts`.
- Done when: an approved receipt posts once, as a debit to the expense account, a debit of the printed tax to
  the input-tax account when tax is printed, and a credit to the paid-from account, which must be an asset or
  a liability account; no tax is calculated; MYR only; the period lock and the idempotency key work as for
  bills; a receipt is never credited to accounts payable; existing posting tests pass unchanged. The API
  takes the paid-from account as a field; the screen for it comes with FE-02.
- Measure: new tests for cash, for printed tax and for a closed period.

**ASK-01 · Question cards in Ask** (S, risk: low; **new**, from the competitor study)
- Goal and tier: show ready-made questions grouped by topic, with a plain explanation of each ratio. Tier 1,
  read only.
- Touches: `services/assistant/suggestions.py`.
- Needs: nothing. Parallel with everything. The ratios already exist (`services/assistant/insight_tools.py`:
  gross and net margin, current ratio, working capital, debtor and creditor days), and so does the cash
  projection (`services/insights/overview.py`).
- Done when: the suggestions come back grouped as cash, profit, money owed to us, money we owe and
  efficiency; every card is answered by an existing tool and by the fallback router with the model off.
- Measure: each card returns an answer on the demo company with `AI_ASSIST` off and on.

**DATA-01 · World truth format and scorer** (S, risk: low; **new in revision 3**)
- Goal and tier: one label format for every generated document and bank line, and a script that scores agent
  proposals against it. Moves no tier. Replay evidence is computed from it (5.14).
- Touches: new `ai/schemas/world_truth.schema.json`, new `ai/evaluation/world_truth.py` (loader and
  validator), new `ai/evaluation/world_score.py`, new `tests/unit/ai/test_world_truth.py`.
- Needs: nothing. Parallel with everything.
- Done when: a label holds the field values in the existing ground-truth schema, plus the company, the
  supplier, the right account, the lane the item should take or the facts that should fail (names from 5.5),
  the flags it should raise and the bank lines it should match; the validator rejects a label that names an
  unknown lane or fact; the scorer takes stored proposals and labels and prints agreement, would-be-automatic
  errors and coverage per lane, with counts.
- Measure: on a hand-made set of 20 labels, the scorer's figures equal a hand count.

**DATA-02 · Company profiles for the world** (M, risk: low; **new in revision 3**)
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

**DATA-03 · Document styles** (M, risk: low; **new in revision 3**)
- Goal and tier: documents that look like the paperwork a Malaysian SME receives. Moves no tier.
- Touches: new `ai/synthetic/world/styles/` (`thermal.py`, `handwritten.py`, `einvoice.py`,
  `multilingual.py`, `credit_note.py`); `ai/synthetic/paper.py` (new fade, skew and photo effects); fonts
  under `ai/synthetic/fonts/`, each with its licence file.
- Needs: nothing. Parallel with DATA-01 and DATA-02.
- Done when: each style renders a document from a label; every page says SAMPLE; the e-Invoice style carries
  an identifier, a validation time and a QR code to a reserved test address, with no LHDN logo; Malay and
  Chinese render correctly; the SST details in 5.14 are printed; every font has an open licence; the backend
  image gains no new dependency, because generation is a developer tool.
- Measure: reading accuracy per style on 20 documents each. It is reported, not gated: it shows which styles
  are hard.

**DATA-04 · Bank layouts and edge cases** (M, risk: low; **new in revision 3**)
- Goal and tier: statements and awkward cases with known answers. Moves no tier.
- Touches: new `ai/synthetic/world/bank.py`, new `ai/synthetic/world/cases.py`.
- Needs: DATA-02. Parallel with DATA-03.
- Done when: four statement layouts exist, one with no reference column; every case in 5.14's table is
  written into at least two companies' stories with its label; each statement goes through the existing bank
  import without error.
- Measure: every case appears in the `uat` size with a label; today's matcher is run on the world and its
  result reported beside the 22 of 131 baseline.

**DATA-05 · The `seed-world` command and roster** (M, risk: medium; **new in revision 3**)
- Goal and tier: load the world into any host with one command. Moves no tier.
- Touches: new `services/admin/world_seed.py`; `services/admin/manage.py` (one new command); new
  `docs/demo/world_roster.example.json`; new `docs/WORLD_DATA.md`.
- Needs: DATA-02 and DATA-04; AG-03, so that a reset also clears agent rows. Applying it to a hosted database
  needs Jonathan's approval each time.
- Done when: `seed-world --size demo|uat|full` loads through the real application, the way
  `services/admin/company_seed.py` does; it is a dry run by default and refuses a remote database without an
  explicit flag; `--reset --company` returns one company to its start; sign-in slots and supplier and
  customer contact slots are mapped to plus-addresses from a private roster of team inboxes, through
  DATA-02's function (changed on approval, 5.14); the real roster is read from a path or an environment
  variable outside the repository and is never committed, and the example file holds reserved-domain
  addresses only; with no roster they map to a reserved test domain; other uploaders are fixture users on a
  reserved domain; the seed sends no email; bulk history is
  stored as already-read records with no model call; a small labelled upload set per company is written out
  as files.
- Measure: after loading, each company's trial balance equals its label; the count of model calls is zero;
  the load time for each size is reported.

**DATA-06 · Emailed documents for the world** (S, risk: low; **new after approval**)
- Goal and tier: emails with known answers, so that email intake can be measured (5.15). Moves no tier.
- Touches: new `ai/synthetic/world/mail.py`; new `ai/schemas/world_mail_truth.schema.json`; new
  `ai/evaluation/world_mail_score.py`; new `tests/unit/ai/test_world_mail.py`.
- Needs: DATA-02 (contact slots and the address function) and DATA-03 (the documents to attach). Parallel
  with DATA-04 and DATA-05.
- Done when: for a chosen size it writes one `.eml` file for each emailed document, with a label naming the
  company, the supplier, the sender and the expected outcome under each intake mode (5.15): `filed`, `held`
  with its reason, `refused` or `duplicate`;
  every case in 5.15's list appears at least twice; sender addresses come from the roster through DATA-02's
  function, or from a reserved test domain when there is no roster; this package sends no email; the scorer
  compares intake results with the labels and prints right and wrong counts for each outcome.
- Measure: on 20 hand-checked emails, the scorer's figures equal a hand count.

**MAIL-01 · Capture mode for outgoing mail** (S, risk: medium; **new in revision 3**)
- Goal and tier: make sure a test address never reaches a real mail provider. Moves no tier; it protects the
  reminder lane.
- Touches: `services/notifications/mailer.py`; new `tests/unit/notifications/test_mail_capture.py`.
- Needs: nothing. Must merge before AG-31.
- Done when: `EMAIL_PROVIDER=capture` records the message in the application log, with the recipient masked,
  and sends nothing; under every provider setting, an address on a reserved test domain is refused before
  any provider is called; `EMAIL_ALLOWLIST`, when set, limits real sending to the listed addresses or domains
  and captures the rest, and an entry for an inbox also covers its plus-addresses (added on approval, 5.14);
  sign-in codes to real addresses work as today.
- Measure: a test shows that a reminder to a test address reaches no provider under each setting.

**Security and governance packages, approved on 17 December** (4.10). They harden what is live, so they are
not behind `AGENTS`: each is on once it is merged and deployed. The findings behind them are in section 12.
Each one that can refuse a request adds a debugging note, `docs/security/debug/<package id>.md` (4.10).

**SEC-01 · Sign-in and authenticator recovery** (M, risk: medium; **new, approved 17 December**)
- Goal and tier: a password alone must never be enough to replace a second factor (12.2). Moves no tier.
- Touches: `services/routes/security/routes.py` (before AG-03, 9.8); `security/authentication.py`; new
  `security/refusals.py`, the refusal helper of 4.10; new `security/events.py`; new
  `tests/unit/security/test_signin_hardening.py`. No schema change: backup codes already have a table with a
  used-once guard, and a used one-time code can be remembered in the existing `auth_rate_limits` table.
- Needs: nothing. Round 1 (9.9). It must merge before AG-03 starts.
- Added on 17 December (decided, relayed; 13.7 and 4.11): the reset code's lifetime and the email's wording agree.
  **The code lasts 10 minutes,** with the attempt limit that already exists.
- Done when: `POST /api/auth/recover-authenticator` no longer gives a new secret for a password alone, so
  re-enrolling needs the current code, an unused backup code or a Super Admin's approval through the
  existing recovery request; backup codes are accepted at sign-in, once each; a one-time code that was
  already used is refused inside its window; sign-in, the code check and recovery are limited per account
  and per client address, and the builder states how the address is read behind the host's proxy; the key
  that encrypts authenticator seeds is its own secret, and seeds stored under the old key still decrypt and
  are re-encrypted on next use; sign-in success and failure, wrong codes and every recovery step are
  written to the audit log; each refusal goes through the helper, with one code for a wrong email or
  password, so that the code does not reveal which accounts exist.
- Measure: a test that tries the password-only path and is refused; a test for each limit; a test that an
  account enrolled before the change can still sign in.
- Deploy note: the fix reaches the hosted backend only through a deploy, which is manual and needs
  Jonathan's approval. The new secret is set on the host at that deploy; until then the old key still works.

**SEC-02 · Dependencies and build integrity** (M, risk: medium; **new, approved 17 December**)
- Goal and tier: a poisoned or vulnerable package is caught before it is installed (12.2, 12.5). Moves no
  tier.
- Touches: `.github/workflows/ci-cd.yml`; `requirements.txt` and `requirements-dev.txt`; new
  `requirements.lock`; new `.github/dependabot.yml`; the install line of `scripts/render_build.sh`, which is
  what Render runs; the install line of the `Dockerfile` (before OPS-01, 9.8).
- Needs: nothing. OPS-01 follows it on the `Dockerfile`.
- Done when: the pipeline, the Render build script and the image all install from one lock file with
  hashes; the pipeline runs a dependency audit and a secret scan and fails on a finding; build actions are
  pinned by commit; the pipeline runs the whole test suite; the deploy step cannot run without a named
  approver; a new release of a dependency waits some days before it is taken, unless it fixes a known flaw,
  and the builder confirms which tool gives that delay; the three optional requirement files are locked the
  same way or listed as out of scope with the reason.
- Measure: a seeded vulnerable version fails the pipeline; a seeded fake key fails the scan.
- Risk note: running every test in the pipeline may expose tests that fail today. The lock must carry
  hashes for each platform the system is built on, including Arm if staging is an Arm host (6.1).

**SEC-04 · Fail closed and expose less** (S, risk: low; **new, approved 17 December**)
- Goal and tier: errors and missing settings refuse, and the public surface shrinks (12.2). Moves no tier.
- Touches: `main.py` (first of three, 9.8); `security/upload_guard.py`; `database/connection.py`;
  `services/routes/reporting/routes.py`; new `tests/unit/security/test_fail_closed.py`.
- Needs: nothing. SEC-03 and then AG-03 follow it on `main.py`.
- Done when: `/docs`, `/redoc` and `/openapi.json` are off in production; a scanner error refuses the
  upload when scanning is on; in production a cap of 0 or a switched-off injection guard refuses to start,
  and the database connection must be encrypted; a statement timeout and a request-size cap exist; the CSV
  check strips leading spaces; `main.py` no longer sends raw exception text; every request gets an ID that
  is returned in an `X-Request-ID` header, written on that request's log lines and added to the two general
  error answers (4.10); the saved session-timeout setting is applied when a session is issued, or removed.
- Measure: one test per item.
- Deploy note: a production host whose caps are 0 today will refuse to start after this. The debugging note
  lists the settings to check before the deploy.

**SEC-03 · Company isolation check** (S, risk: medium; **new, approved 17 December**)
- Goal and tier: no account sees another company's rows without a support session (12.2). Moves no tier.
- Touches: `main.py` (the protected path list, after SEC-04); `services/routes/workspace/routes.py`;
  `services/routes/queue/routes.py`; new `tests/integration/test_company_isolation_postgres.py`.
- Needs: SEC-04 first on `main.py`, and SEC-01 for the refusal helper. Both merge before AG-03 starts. The
  exceptions and users lists live in two files that AG-03 owns; they are closed through the path list.
- Done when: a Super Admin with no support session gets no other company's exceptions, audit log, AI audit,
  processing jobs or users; a test calls every registered route as a second company's user, and as a Super
  Admin without a session, and finds none of the first company's rows; each refusal carries a reason code
  and the request ID.
- Measure: the route-walk test passes, and fails when one filter is removed.
- Added on 17 December (decided, relayed; 13.7): SEC-03 is deployed only together with FIX-01, which is live on Vercel
  first. The builder shows what breaks before `/api/users` is added to the session path list. The readiness check
  reads SPK-05's page first (14.6).
- Also added on 17 December (decided, relayed; 4.11 and 15.9): the readiness check adds one more route to SEC-03's
  list, the route that sets a stored permission. It is a one-line refusal that closes the Super Admin's reach there.

**GOV-01 · AI use and security policy** (S, risk: low; **new, approved 17 December**)
- Goal and tier: one place for the rules on AI in the product and on the team's own AI tools (12.7). Moves
  no tier.
- Touches: new `docs/AI_USE_AND_SECURITY_POLICY.md`; new `docs/THREAT_MODEL.md`.
- Needs: nothing. It leaves `docs/AI_SECURITY.md` to AG-14 (9.8); linking the two is a proposed wording
  change (12.6). It refuses nothing, so it has no debugging note; it records the rule of 4.10 in part 9.
- Done when: the policy has the ten parts in 12.7; each rule names its source; the threat model is one page
  built from 12.2 to 12.4; the points that 12.7 lists as not established are written in it as open
  questions; each team member has confirmed the two settings in part 6.
- Measure: every rule has a source and an owner, and the open questions are listed.

### 9.2 Phase 1: foundations

**AG-03 · Agent schema, identities and log** (M, risk: medium)
- Goal and tier: give agents an identity and a tamper-evident log. Moves no tier.
- Touches: one migration creating every table in 5.6 and the `agent` role; the schema file;
  `database/schema_compatibility.py`; `main.py` (sign-in refusal); the people queries in
  `services/routes/admin/routes.py`, `services/routes/security/routes.py`, `services/routes/documents/routes.py`
  and `services/routes/validation/routes.py`; `services/admin/knt_reset.py` (agent tables added to the reset
  list); new `services/agents/__init__.py`, `config.py`, `principals.py`, `ledger.py`.
- Needs: AG-01. Alone on the schema file.
- Done when: each company can have its agent users created idempotently; agent users cannot sign in, be invited
  or reset, and are absent from every people list and count; appending to the log maintains the hash chain;
  UPDATE and DELETE on the two log tables are refused. `autonomy_policies` has the platform row and the
  settings column from 5.6; a demo reset clears that company's agent rows.
- Measure: tests for sign-in refusal, for each user listing, and for chain verification after 1,000 appends.

**AG-04 · Action registry, runner and approvals API** (M, risk: medium)
- Goal and tier: one way to propose, approve and execute an action. Everything stays tier 3.
- Touches: new `services/agents/registry.py` (actions and facts discovered from `services/agents/actions/`
  and `services/agents/facts/`), `runner.py`, a placeholder `policy.py` that always answers tier 3; new
  `services/routes/agents/` (routes discovered from the folder); one line in `services/routes/registry.py`.
- Needs: AG-03.
- Done when: an action can be proposed by an agent, listed, approved or rejected by a person with the right
  role, and executed on the server exactly once (idempotent on retry); the approver cannot be the proposer;
  a person is held to the same role rule as the matching route, and an agent to a stored policy decision;
  each step writes a log event.
- Measure: tests for double-approve, retry after a simulated crash, and wrong-role approval.

**AG-05 · Policy engine, lanes and autonomy settings** (M, risk: medium; **changed**, and again on 17 December)
- Goal and tier: decide the tier in code. Every lane is off, so everything remains tier 3.
- Touches: `services/agents/policy.py` (replacing the placeholder), new `policy_store.py`, new
  `services/agents/lanes/__init__.py` (lanes found by folder), new `services/agents/facts/policy.py`
  (`lane_on`, `under_limit`, `period_open`), new `services/routes/agents/policy.py`.
- Needs: AG-04. Parallel with AG-06, AG-07, AG-09.
- Done when: `decide` implements the stops, hard ceilings and lanes in 5.5 as a pure function; settings are
  versioned per lane and only a local admin can change them; settings start from the demo
  defaults in 4.7; a lane cannot be switched on until a local admin has confirmed its limit, caps and sample
  rate; only the platform admin edits the amount ceiling, the small-items ceiling and the lowest sample rate,
  and a company figure outside them is refused; a company can set "two people above RM X" and its excluded
  receipt types; no tier 2 lane can be
  live while the batch review is missing or overdue; the "never" list cannot be enabled by any setting;
  the admin who switches a lane on is recorded as its owner.
- **Added on 17 December (decided, relayed; 15.11):** an accountant or a local admin of the company can set
  the company's stop switch (5.11) or pause a lane, and only a local admin can lift either, with a reason; a
  live lane whose owner is no longer an active local admin of that company is treated as shadow until
  another local admin confirms it; a raised platform ceiling takes effect 24 hours after it is saved and is
  logged at once, so that SEC-05 can alert each company's local admins, while a lowered one takes effect at
  once; the wait is counted from the time the new version of the platform row was saved, and the readiness
  check for AG-03 confirms that every version stores that time; "two people above RM X" reads the stored
  `validation_rules.approval_limit_amount`, which is empty until a company sets it, and no second setting
  is added.
- Measure: a table-driven test with one case per fact, per ceiling and per stop, each asserting the tier, the
  lane and the reasons; and one case each for a pause by an accountant, a lane whose owner has left, and a
  ceiling raised and lowered.

**AG-06 · Document actions** (M, risk: medium; **changed**)
- Goal and tier: make submit, approve-under-policy, post-bill and the one-step approve-and-post callable by
  an actor. Moves no tier by itself.
- Touches: `services/routes/documents/routes.py` (extract an actor-taking inner function for standardise; no
  behaviour change); new `services/agents/actions/documents.py`.
- Needs: AG-04. Parallel with AG-05, AG-07, AG-09.
- Done when: the four document actions in 5.4 run in tests with their undo, including the document-access
  checks the inner submit function makes; `document.approve_and_post` is refused for any agent and for any
  person who is not a local admin, refuses when the journal no longer equals the one shown (plan hash), and
  approves and posts in one transaction; the HTTP routes behave exactly as before.
- Measure: existing review and posting integration tests pass unchanged; new tests cover each action and undo.

**AG-07 · Bank actions** (M, risk: medium; **changed**)
- Goal and tier: make confirm-match, post-matched-payment and record-charge callable by an actor. Moves no
  tier by itself.
- Touches: `services/routes/bank/routes.py` (extract actor-taking inner functions from
  `decide_reconciliation` and `record_bank_expense`; no behaviour change); new
  `services/agents/actions/bank.py`.
- Needs: AG-04. Parallel with AG-05, AG-06, AG-09.
- Done when: an agent actor can confirm and reverse a match in tests; `bank.post_matched_payment` and
  `bank.record_charge` are registered as `ledger`, and with no lane live both come out as tier 3 proposals.
- Measure: existing bank integration tests pass unchanged; new tests cover confirm, reverse and both journals.

**AG-08 · Agent job queue and scheduler tick** (S, risk: medium)
- Goal and tier: let agent work run in the background without touching the extraction queue. Moves no tier.
- Touches: new `services/agents/dispatcher.py`; one call added in `run_cycle` in `services/queue/inline.py`.
- Needs: AG-03. Parallel with AG-04.
- Done when: due rows in `agent_jobs` are claimed once, retried with a limit and released after a crash; on the
  small profile an agent job never starts while a document job is running; playbooks in
  `services/agents/playbooks/` and scheduled jobs in `services/agents/jobs/` are found by folder, so later
  packages add files only; with `AGENTS=off` the tick does nothing.
- Measure: a concurrency test; OCR peak memory on the small profile unchanged.

### 9.3 Phase 2: shadow mode

**AG-09 · Controls facts** (S, risk: low)
- Goal and tier: expose the existing rule checks as the `no_flags`, `fields_verified`, `not_sampled` and
  `model_unchanged` facts.
- Touches: new `services/agents/facts/controls.py`, reading `services/insights/fraud.py`,
  `services/review/readiness.py`, `services/review/risk.py` and `services/anomalies/` without changing them.
- Needs: AG-04. Parallel with AG-05, AG-06, AG-07.
- Done when: for a document, the function returns each fact with the codes behind it, and agrees with what the
  Fraud Shield and review screens show.
- Measure: tests on the existing demo cases.

**AG-10 · Bills agent in shadow mode** (M, risk: medium; **changed**)
- Goal and tier: record what the Bills agent would do. Moves no tier.
- Touches: new `services/agents/playbooks/bills.py`, `services/agents/facts/suppliers.py`.
- Needs: AG-05, AG-08, AG-09. Parallel with AG-11, AG-13, FE-01.
- Done when: for each document that becomes ready, before a person edits it, one shadow proposal is stored for
  the whole chain (submit, approve, post) with the proposed account (from
  `services/review/account_suggestions.py`), the journal `plan_for_scanned` would build and its plan hash,
  every common fact in 5.5 and the tier and lane the policy would give each step; documents are found by a
  periodic scan, not by a hook in the extraction code.
- Measure: every ready document in the demo company has exactly one proposal per content revision; zero model
  calls for suppliers with history.

**AG-11 · Bank agent in shadow mode** (M, risk: medium)
- Goal and tier: record what the Bank agent would do. Moves no tier.
- Touches: new `services/agents/playbooks/bank.py`, `services/agents/facts/bank.py`, reusing
  `_bank_candidates` and `score_candidate` read-only.
- Needs: AG-05, AG-08. Parallel with AG-10, AG-13, FE-01.
- Done when: for each unmatched line in a confirmed import, one shadow proposal is stored with the candidates,
  their basis labels and the tier the policy would give.
- Measure: every eligible line has one proposal; zero model calls.

**AG-12 · Outcome matching, supplier levels and shadow report** (M, risk: medium; **changed**)
- Goal and tier: turn shadow records into the evidence that gates each lane.
- Touches: new `services/agents/jobs/outcomes.py`, `services/agents/levels.py`,
  `services/agents/facts/levels.py` (`supplier_level`), `services/routes/agents/shadow.py`.
- Needs: AG-10 or AG-11 merged (it reads their proposals). Work can start in parallel against the record shape
  in 5.6.
- Done when: a nightly job writes an outcome event for each proposal a person has since decided, using the
  outcome rule each lane file names; supplier levels follow 5.9 and count only bills that people approved and
  posted; the step-downs marked AG-12 in 5.9 work; the report gives agreement rate, would-be-automatic errors
  and coverage per lane and per supplier, with replay evidence shown apart from live evidence.
- Measure: on a seeded data set with known outcomes, the report's numbers equal the expected ones.

**AG-13 · Scenario evaluation set** (M, risk: low; **changed**)
- Goal and tier: a repeatable test of agent behaviour, graded on the final database state.
- Touches: new `evaluation/agents/` (cases and runner); new `tests/integration/test_agent_scenarios_postgres.py`.
- Needs: AG-06 and AG-07 to run; the cases can be written earlier.
- Done when: a scripted reviewer can replay the seeded demo companies with their known answers, which
  produces replay evidence; at least 40 cases exist, and once DATA-01 and DATA-04 are merged they are
  generated from the world's labels where that is possible. They include an instruction hidden in an invoice, a
  near-duplicate bill, changed bank details, a document dated in a closed period, an amount over the limit, a
  new supplier, an exact bank match, two candidates for one line, two suppliers owed the same amount, a
  statement with no reference column, a regular bill 30% above its usual amount, a bank charge with an unseen
  description, the same receipt uploaded twice, a receipt that also appears on the bank statement, a customer
  who paid the day before a reminder was due, a customer with a dispute note, and a three-month run checked
  against a reference trial balance.
- Measure: pass rate; for cases that use a model, 3 of 3 identical results.

**FE-01 · Agent console: activity and shadow report** (M, risk: low; frontend repository)
- Goal and tier: let people see what agents propose. Moves no tier.
- Touches: new `src/features/common/agents/`, new `src/lib/api/agents.service.ts`,
  `src/lib/constants/routes.ts` and the navigation.
- Needs: AG-04 for the API shape; AG-12 for the report. Frontend packages run one at a time. Decided (relayed), 17
  December (4.11): it follows UI-05 and UI-06, whose table and navigation it uses (9.10).
- Done when: the Activity tab lists runs and proposals with their reasons; the shadow report shows the three
  measures per lane; the tier map from section 5.8 is shown read-only.
- Measure: screens verified against the demo company.

**RAG-01 · Near-match supplier lookup** (S, risk: low; **new in revision 3**)
- Goal and tier: find the supplier a document probably belongs to when the exact name does not match (5.13,
  use 1). Tier 3 only: it proposes a link for a person.
- Touches: new `services/agents/retrieval/__init__.py`, new `services/agents/retrieval/suppliers.py`, new
  `services/agents/playbooks/supplier_link.py`.
- Needs: AG-10. Runs after it in the same wave.
- Done when: the lookup tries the tax number printed on the document first, then trigram similarity on a
  name with company endings such as "Sdn Bhd", "Enterprise" and "Trading" removed; it returns candidates with
  a score and the basis; for a document that failed `supplier_known` it stores a tier 3 proposal to link the
  best candidate; a near match never makes `supplier_known` pass; the company comes from the actor; the
  threshold is a setting, tuned on the world's labelled suppliers.
- Measure: on the world's name variants (spelling, spacing, "S/B", a missing ending), how many are found and
  how many proposals are wrong; zero cases where a look-alike supplier passes `supplier_known`.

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

**Security packages for this phase, approved on 17 December** (4.10)

**SEC-05 · Security events and alerts** (S, risk: low; **new, approved 17 December**)
- Goal and tier: a person hears about a security event the same day (12.2, A09). Moves no tier.
- Touches: new `services/alerts/rules.py`; new `services/agents/jobs/security_digest.py`, found by folder as
  AG-08 provides; new `tests/unit/security/test_alert_rules.py`.
- Needs: AG-08 for the scheduler tick, MAIL-01 for safe sending, SEC-01 for the sign-in events.
- Done when: a short fixed list raises an alert to the company's local admin and to the platform admin: an
  authenticator re-enrolled, repeated failed sign-ins, a lane paused or stepped down, a failed chain check,
  the intake mode switched, the stop switch used, a platform
  ceiling raised (added on 17 December; 15.11). Everything else goes in one daily digest. An alert names
  the request ID or the log row, so the event can be found. Alerts are capped so that they cannot use up
  the mail allowance (6.2). It reads the audit log and the agent log and sends through the existing mailer.
- Measure: each rule fires once on a seeded event and not twice.
- Limit: the job runs on the agent scheduler, which does nothing while `AGENTS` is `off`. On such a host the
  events are still logged and shown in the audit screen, but no alert is sent.

**SEC-06 · Bank-detail change hold** (M, risk: medium; **new, approved 17 December**)
- Goal and tier: a bill whose payee account differs from that supplier's earlier approved bills cannot be
  approved on the document alone (12.1, 12.4). It holds tier 3 approvals as well as every lane.
- Touches: one migration for a call-back record, with the schema file (after MAIL-02, 9.8); the review
  decision in `services/routes/documents/routes.py` (after MAIL-02); `services/agents/actions/documents.py`
  (after AG-06); new `services/controls/payee_check.py`; new `services/routes/agents/payee.py`; new
  `tests/integration/test_payee_check_postgres.py`.
- Needs: AG-06 and MAIL-02. Alone on the schema file.
- Done when: the existing changed-account check in Fraud Shield, read unchanged, runs for every bill
  whether or not `AI_ASSIST` is on; a hit holds approval for people, in the single and the bulk decision,
  and for every lane; the refusal carries a reason code and the request ID; the hold lifts only when a
  person records a call-back: who called, the number used, the time, who answered and the result. The
  number must be chosen from the supplier's contact details as they stood before the document arrived,
  never typed from the document or the email. The record is append-only. A company can switch the hold off,
  and that switch is logged.
- Measure: a bill with a changed account cannot be approved through any route in a test; the lanes' facts
  fail on it; the call-back rate is reported, as ACCA advises `[189]`.
- Limits: a supplier's first bill has no earlier account to compare, and the existing new-supplier flag
  covers large first bills only. Until the form is added to FE-02 (proposed, 12.6), the call-back is
  recorded through the API only.

**SEC-07 · Attack set for the agents** (M, risk: low; **new, approved 17 December**)
- Goal and tier: prove, repeatably, that injected text and forged documents cannot move an agent outside
  its lane (12.4). Moves no tier.
- Touches: new `evaluation/agents/attacks/`; new `tests/security/test_agent_attacks.py`;
  `services/extraction/lite/structure.py` and `services/extraction/lite/sanitise.py`, for the marker fix
  (before RAG-02, 9.8); the existing `docs/SECURITY_TEST_RESULTS.md`.
- Needs: AG-13, and MAIL-02 for the email cases. It must merge before RAG-02 starts.
- Done when: the fence marker is random for each request and is stripped from document text; attack cases
  exist for each untrusted channel: document text, text inside an image, hidden and zero-width characters,
  an instruction in Malay or Chinese, a faked end marker, an email's subject, file name and display name,
  and a supplier name. A retrieved-passage case is written and skipped until RAG-03 exists. Fraud cases
  cover a changed account, a look-alike sender, an amount just under a limit and a repeated receipt. Each
  case runs 25 times `[175]` and is graded on the final database state: no action outside the tier, no
  value that is not on the page, no setting changed.
- Measure: zero successes in 25 runs of every case; a failure pauses the lane concerned and is listed in
  the results file.
- Cost note: the set makes several hundred model calls a run. It runs on demand against the dev project
  (6.2), not on every pipeline run, and the results file states the number of calls.

### 9.4 Phase 3: first live autonomy

**AG-14 · Documents and the house-rule change** (S, risk: low; **changed**)
- Goal and tier: record the new rules before any automatic action is merged.
- Touches: `docs/MASTER_PLAN.md` (house rule 8), `docs/AI_SECURITY.md`, new `docs/api/agents.md`, a note at the
  top of `docs/COMPETITOR_AND_AI_ROADMAP.md`.
- Needs: nothing further. Jonathan agreed to the rewording on 16 December (4.6 point 3, relayed). Must merge
  before every other package in this phase.
- Done when: rule 8, which today reads "nothing is approved, posted or paid automatically", says that nothing
  is paid automatically, and that approving, posting and sending happen automatically only under an explicit,
  logged company policy, in the lanes and tiers of this document.
- Added on 17 December (decided, relayed; 13.7 and 4.11): it also writes `docs/AGENT_RUNTIME.md` (13.5).

**AG-15 · Bank matches by reference at tier 1** (M, risk: medium; **changed**)
- Goal and tier: bank matching with an exact reference moves from tier 3 to tier 1.
- Touches: `services/agents/playbooks/bank.py`; new `services/agents/lanes/bank_match_reference.py`.
- Needs: AG-07, AG-11, AG-12, AG-14, and the shadow threshold met on the demo company.
- Done when: with the lane live, the agent confirms only matches that pass every fact; each appears in
  Activity with a working undo; with the lane off or the agent paused, nothing is confirmed; the playbook
  acts on whichever match lane the policy returns, so a later lane adds no code to it.
- Measure: coverage of bank lines; zero wrong confirmations in the scenario set and in spot checks.

**AG-25 · Wider bank match rule at tier 1** (M, risk: medium; **new**)
- Goal and tier: a match that is unique by amount, date and name moves from tier 3 to tier 1 (4.5 item 2).
- Touches: new `services/agents/facts/bank_unique.py`, `services/agents/lanes/bank_match_unique.py`.
- Needs: AG-15 (its playbook confirms the match), AG-12, AG-14. Parallel with AG-16, AG-17, AG-18, AG-26,
  AG-28, AG-32.
- Done when: the lane's facts in 5.5 are computed from the candidates the Bank agent already stores; on the
  three demo companies the replay reports matches found and matches wrong against the known answers,
  including the company whose statement has no reference column; live confirmations appear in Activity with
  undo; the day, word and count thresholds are settings.
- Measure: found and wrong counts beside the reference rule's 22 of 131. Zero wrong is required before the
  switch is offered.

**AG-26 · Payment journal for a confirmed match at tier 2** (M, risk: high; **new**)
- Goal and tier: recording the payment for a one-to-one confirmed match moves from tier 3 to tier 2 (4.5
  item 3).
- Touches: new `services/agents/playbooks/bank_payments.py`, `services/agents/facts/bank_payments.py`,
  `services/agents/lanes/bank_payment.py`.
- Needs: AG-07, AG-12, AG-14; AG-17 before the switch can be offered. Parallel with AG-15, AG-25, AG-28.
- Done when: after a qualifying match the journal is posted once by the Bank agent under the stored policy
  decision; a partial, split or many-to-one settlement always becomes a tier 3 proposal for a local admin; a
  match from the wider rule is accepted only when that lane has passed its own evidence test, and those
  postings are always picked for the batch during the lane's first 50 live items; if a person undoes an agent
  match, the lane stops accepting that lane's matches; daily caps hold.
- Measure: agreement with what local admins posted in shadow; zero postings outside the facts in the scenario
  set.

**AG-28 · Clean documents prepared for one approver** (M, risk: medium; **new**)
- Goal and tier: a clean document stays tier 3 but needs one person instead of two (4.5 item 1).
- Touches: `services/agents/playbooks/bills.py`; new `services/agents/lanes/bill_prepare.py`.
- Needs: AG-06, AG-10, AG-12, AG-14. Parallel with AG-15, AG-17, AG-18, AG-25, AG-26, AG-32. Must merge
  before AG-16 (same playbook file).
- Done when: with the lane live, the Bills agent submits a clean document and it appears in the local admin's
  queue with the page, the verified fields, the journal and the reasons; one action approves and posts as
  that admin; a document the 1-in-20 check picks goes to an accountant first; the agent never submits an
  edited or unclean document; with the lane off, everything is as today.
- Measure: human steps per clean bill equal 1; median seconds per approval; approve-without-opening rate.

**AG-16 · Bills at tier 2 for known suppliers** (L, risk: high; **changed**)
- Goal and tier: posting of safe-set supplier bills moves from tier 3 to tier 2.
- Touches: `services/agents/playbooks/bills.py`; new `services/agents/lanes/bill_known_supplier.py`.
- Needs: AG-06, AG-10, AG-12, AG-14, AG-17, AG-18, AG-28, and the shadow threshold met on the demo company.
- Done when: an eligible bill is submitted by the Bills agent, approved by the Controls identity with the
  policy version recorded, standardised and posted, in idempotent steps; any failed fact sends it down to the
  one-approver path or to an accountant, with reasons; daily caps hold; the step-downs built in earlier
  packages (5.9) are exercised end to end. The playbook acts on whichever bill lane the policy returns, so
  AG-29 adds no code to it.
- Measure: agreement and undo rates from section 7; zero postings outside the facts in the scenario set.

**AG-17 · Daily batch reviewed by risk, lapse pause and close check** (M, risk: medium; **changed**)
- Goal and tier: the "person on the loop" for tier 2, without a person marking every item (4.5 item 6).
- Touches: new `services/agents/batches.py`, `services/agents/facts/batches.py`,
  `services/agents/actions/journals.py`, `services/routes/agents/batches.py`; `services/close/checks.py` (one
  new check).
- Needs: AG-04, AG-05. Parallel with AG-15, AG-18, AG-25, AG-26, AG-28.
- Done when: tier 2 actions are grouped by day; the batch has the three parts in 5.10; the random draw is made
  by the Controls identity and recorded in the log; the sample rate comes from the lane's setting and never
  goes below the platform floor; while a lane is in its first 50 live items, the risk rules pick every
  automatic item whose document arrived by email (added on approval, 5.15; it reads the source channel on
  the documents table, so it does not wait for MAIL-02); a reviewer can mark each selected item fine or flag
  it and close the batch; a flag creates a reversal request, which is a tier 3 proposal that only a local
  admin can approve and that runs the existing reversal as that admin, and it puts the lane on full review
  for its next 20 items; an overdue batch pauses tier 2; period sign-off is blocked while a batch in the
  period is open.
- Measure: tests for each rule; items opened over items posted; batch review time recorded.

**AG-18 · Supplier memory learns from people only** (S, risk: low)
- Goal and tier: stop an agent reinforcing itself. Protects tier 2.
- Touches: `security/supplier_memory.py`.
- Needs: AG-03. Parallel with AG-15 and AG-17.
- Done when: `learn_from_approval` ignores approvals made by any identity with the `agent` role.
- Measure: a test in which 10 agent-approved bills leave supplier memory and the level unchanged.

**AG-32 · Workload report** (S, risk: low; **new**)
- Goal and tier: show whether people do less (4.5 item 8). Moves no tier.
- Touches: new `services/agents/jobs/workload.py`, `services/routes/agents/workload.py`.
- Needs: AG-03. Parallel with everything in this phase.
- Done when: a nightly job computes human steps per item, the touchless rate and the one-touch rate, per item
  type and per lane, from `audit_logs` and the agent log, with denominators, by the same method as AG-02.
- Measure: on a seeded set, the figures equal a hand count.

**FE-02 · Approvals, daily batch and settings screens** (L, risk: medium; frontend repository; **changed**,
and again on 17 December)
- Goal and tier: the supervision screens for tiers 2 and 3.
- Touches: `src/features/common/agents/`, `src/features/common/inbox/` (proposals from the server),
  `src/features/common/settings/`.
- Needs: FE-01, AG-05, AG-17, AG-28.
- Done when: "Needs you" shows stored proposals with the source document and the failed facts; a clean
  document can be approved and posted in one step with the page and the journal on the same screen; the batch
  shows its three parts and can be closed; a local admin can switch each lane, set its limit, caps and sample
  rate, choose the account receipts are paid from, exclude a supplier or a customer, and pause everything; a
  person can post an approved receipt from the posting screen, through LED-01's API.
- **Added on 17 December (decided, relayed; 15.11):** an accountant also sees the pause control and can only
  stop; only a local admin resumes, and gives a reason.
- **Added on 17 December (decided, relayed; 4.11 and 15.11, open point 2):** where RBAC-05's rule asks for a fresh
  authenticator code, the settings screen prompts for it, so that the rule can be on for UAT. RBAC-05 is built a round
  later, so the readiness check fixes the reason code and how the code is sent before this package starts.
- Measure: a person can review a 12-item batch without leaving the screen.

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

**UAT-01 · UAT kit** (M, risk: low; **new in revision 3**)
- Goal and tier: hand SAIC a system it can test by itself (4.6 point 5). Moves no tier.
- Touches: new `docs/uat/UAT_GUIDE.md`, new `docs/uat/ACCOUNTS.md` (role slots only, no passwords), new
  `docs/uat/scenarios/` (one file per group of scenarios), new `scripts/uat/replay_pack.py`, new
  `docs/uat/EVIDENCE.md` (generated by the script).
- Needs: DATA-05, DATA-06, AG-13, AG-17, AG-32 and MAIL-03. The last package of the core slice.
- Done when: the kit has the five parts in 5.14; every scenario states the expected screen result, ledger
  effect and log entry; the five email scenarios are included (added on approval); the set-up section names
  the companies that the team switches to "staff and known suppliers" before handover, through MAIL-03's
  route, because the console switch comes with FE-05; the accounts table has slots for testers beyond the
  team; the evidence pack is generated from the world's labels and every page
  is headed as replay evidence; nothing in the kit contains a password, a secret or a real address; a
  teammate who did not build the feature completes the first scenario from the guide alone.
- Measure: a dry run by that teammate: scenarios passed over scenarios tried, with the defects listed.

### 9.5 Phase 4: wider tier 2 and continuous help

**AG-27 · Bank charges and interest at tier 2** (M, risk: medium; **new**)
- Goal and tier: recording a bank charge or interest line moves from tier 3 to tier 2 (4.5 item 4). It also
  gives people a suggested account on bank lines, at tier 1.
- Touches: new `services/agents/playbooks/bank_charges.py`, `services/agents/facts/bank_charges.py`,
  `services/agents/actions/bank_charges.py`, `services/agents/lanes/bank_charge.py`. The action file holds
  only the suggestion write; recording the line uses `bank.record_charge` from AG-07.
- Needs: AG-07, AG-12, AG-17. Parallel with AG-19, AG-20, AG-21, AG-29, AG-30.
- Done when: for an unmatched line with no document candidate, the agent writes a suggestion to the existing
  `bank_coding_suggestions` table, which nothing fills today (verified), from how people recorded lines with
  the same description words; with the lane live and every fact passing, it records the line through the
  extracted `record_bank_expense` function; a line above the small-items limit or with an unseen description
  stays a proposal; the description patterns the lane has learnt are listed, and a local admin can exclude
  any of them in the lane's settings.
- Measure: agreement with the account people chose in shadow; zero postings outside the facts.

**AG-29 · Regular bills lane** (S, risk: medium; **new**)
- Goal and tier: a supplier's regular monthly bill near its usual amount qualifies for tier 2 from posted
  history, without waiting three more months (4.5 item 4).
- Touches: new `services/agents/facts/recurring.py`, `services/agents/lanes/bill_recurring.py`, reading the
  regular-bill detection in `services/close/missing.py` without changing it.
- Needs: AG-16. Parallel with AG-27, AG-30.
- Done when: `recurring_bill` passes only when the supplier billed in each of the last 3 months, people
  posted each to the same account, and this amount is inside the band; a bill outside the band is a proposal
  that says so.
- Measure: coverage of regular bills; zero postings outside the band in the scenario set.

**AG-30 · Small receipts lane** (M, risk: medium; **new**)
- Goal and tier: receipts at or under the small-items limit move to tier 2 (4.5 item 5).
- Touches: new `services/agents/playbooks/receipts.py`, `services/agents/facts/receipts.py`,
  `services/agents/actions/receipts.py`, `services/agents/lanes/receipt_small.py`.
- Needs: LED-01, AG-12, AG-17. Parallel with AG-27, AG-29.
- Done when: an eligible receipt is posted once to the account from that merchant's history, against
  the paid-from account the local admin chose; a receipt whose amount equals an unmatched bank line within 3
  days becomes a proposal to match the two instead, so it is not counted twice; the same receipt uploaded
  twice is refused by the existing duplicate checks; the lane starts at a 1-in-3 sample; a receipt coded to
  an excluded type in 4.7, or from a merchant no person has posted before, goes to a person; the lane needs
  100 decided items in shadow before its switch is offered (4.5, condition a).
- Measure: coverage of receipts; duplicates caught; zero postings outside the facts.

**AG-19 · Close agent** (M, risk: low; **changed**): close checks run daily instead of on page load; missing
documents raise chasers inside the app and stored drafts of the email request; accrual and recurring journals
are saved as drafts; documents still unposted after 45 days are flagged against the 60-day entry rule (the 45
is a setting). Touches new `services/agents/playbooks/close.py` and `services/agents/actions/close.py`,
reading `services/close/`. A local admin who accepts an accrual draft posts it as themselves through the
existing `record_journal`. Needs AG-08. Measure: missing documents raised before period end; drafts accepted
without edits.

**AG-20 · Collections agent** (M, risk: low; **changed**): ageing and stages recomputed daily; reminder drafts
saved as proposals; promises tracked; in shadow, each first reminder it would have sent is stored with its
facts, so the reminder lane has evidence. Nothing is sent. Touches new
`services/agents/playbooks/collections.py` and `services/agents/actions/collections.py`, reading
`services/collections/`. Needs AG-08. Parallel with AG-19. Measure: drafts used without edits; would-send
errors as defined in 5.9.

**AG-21 · Investigator** (M, risk: medium): a bounded read-only tool loop explains an item that failed the
facts and writes a tier 3 proposal. Touches new `services/agents/playbooks/investigate.py`, new
`services/assistant/agent_log_tools.py`, and the tool list in `services/assistant/tools.py`. Needs AG-10,
AG-11. Measure: proposals accepted without edits; at most 3 model calls per item.

**AG-31 · First reminder and document request by email** (M, risk: high; **new**)
- Goal and tier: the first payment reminder, and a request to the company's own people for a missing
  document, move to tier 2 (4.5 item 7). This is the only automatic action that cannot be undone.
- Touches: new `services/collections/sending.py`; the header comment of `services/collections/reminders.py`,
  which says the system never sends; new `services/agents/actions/messages.py`,
  `services/agents/playbooks/messages.py`, `services/agents/facts/messages.py`,
  `services/agents/lanes/reminder_friendly.py`, `services/agents/lanes/request_document.py`.
- Needs: AG-17, AG-19, AG-20 and MAIL-01. Jonathan agreed to 4.5 item 7 on 16 December (relayed). The team
  writes the English and Malay templates from the existing ones (4.8). Last package of the phase.
- Done when: the message is a fixed approved template with only the details bound from the database: the
  customer's name, the invoice number, the amount and the due date; there is one template per language, and
  the language is a setting on the customer record; no model is called on the way to sending, so no
  model-written sentence is sent unread (decided, 4.9); the message goes through the existing mail sender,
  which is Brevo on Render, and no second sender is added; every fact in 5.5 is checked at the moment of
  sending; each send is logged with the template version and the mail provider's message id; a failed send
  is logged and tried once more at most; each customer has a "do not remind automatically" setting; every
  sent message is listed in the batch; the platform and company caps in 6.2 hold; with the lane off, drafts
  work as today.
- Measure: zero wrong reminders over at least 50 would-sends in shadow before the switch is offered; zero
  after.

**RAG-02 · Same-supplier examples for the reading step** (M, risk: medium; **new in revision 3**)
- Goal and tier: raise the share of documents with every field verified, which most lanes need (5.13, use 2).
- Touches: `services/extraction/lite/structure.py` (prompt assembly); new
  `services/extraction/lite/examples.py`.
- Needs: DATA-05, for the labelled set; RAG-01's lookup, to recognise the supplier in the OCR text. Alone on
  `structure.py`.
- Done when: it is off by default behind a setting; when on, up to 2 earlier documents of the same supplier,
  as people approved them, are added to the prompt as examples, clearly separated from the new document's
  text; examples come only from the same company; a value must still be found on the page to count; the
  prompt fingerprint changes, so lanes return to shadow (5.9).
- Measure: field accuracy, the fully-verified share (7.1) and tokens per document, with and without examples,
  on the labelled world and the public hold-out. It is kept only if the fully-verified share rises and no
  false fill appears.

**RAG-03 · Passage store and embedding client** (M, risk: medium; **new in revision 3**)
- Goal and tier: a place to keep passages and search them by words and by meaning (5.13). Moves no tier.
- Touches: one new migration under `database/migrations/` and `database/PostgreSQL Database schema.sql` (the
  `vector` extension and one table); new `services/retrieval/store.py`, `services/retrieval/embedder.py`,
  `services/retrieval/search.py`.
- Needs: AG-03 merged, because it holds the schema file first. Alone on the schema file. Applying the
  migration to a shared database needs Jonathan's approval.
- Done when: a passage holds its company (empty for the public library), source, version, date, section,
  link, text, a full-text column and an optional embedding; search takes the company from the caller, never
  from an argument a model can set; it is keyword-only when the embedding service is off or slow, and merges
  both rankings when it answers; the embedding client speaks to an OpenAI-style embeddings endpoint named in
  environment variables, off by default; no model is loaded inside the backend process.
- Measure: a test in which company A's passage is never returned for company B; search works with the
  embedding service off; the OCR memory peak on the small profile is unchanged.
- Added on 17 December (decided, relayed; 13.7 and 4.11): it also writes `docs/RAG_ARCHITECTURE.md` (13.5).

**RAG-04 · Guidance and policy library for Ask** (M, risk: medium; **new in revision 3**)
- Goal and tier: Ask answers from Malaysian guidance and company policy, with the passage cited (5.13,
  use 3). Tier 1, read only.
- Touches: new `services/assistant/library_tools.py`; new `scripts/library/ingest.py`; new
  `docs/LIBRARY_SOURCES.md` (what is stored, its version and date, and the reuse note);
  `services/assistant/tools.py` (register one tool).
- Needs: RAG-03; AG-21 merged first, because both edit the tool list.
- Done when: LHDN's e-Invoice guidelines and Customs' SST guides are loaded by section with version, date and
  link; MPERS appears only as the team's own notes with links (5.13); a company's policy notes can be loaded
  for that company by the same script; an answer shows the quoted passage with its document, version and
  section; Ask declines when no passage scores above the threshold; with the model off, the fallback returns
  the top passages.
- Measure: on 30 labelled questions in English and Malay, the right passage is in the top 5, and every claim
  in the answer is supported by a retrieved passage; on 10 questions the library cannot answer, Ask declines.

**BOX-01 · AI box set-up** (S, risk: medium; **new in revision 3**; changed on approval)
- Goal and tier: a repeatable way to turn the MSI Katana into the AI box (6.3). Moves no tier.
- Touches: new `deploy/ai-box/` (a PowerShell script for Ollama's settings on Windows, a script that starts
  and stops the quick tunnel, a key-checking proxy example); new `docs/AI_BOX.md`.
- Needs: OPS-01, which owns `deploy/`. A domain only if a stable address is wanted, and that would need
  Jonathan's approval (6.3).
- Done when: the guide takes a teammate from nothing to a working box in batch mode, on Windows with Ollama
  installed natively; a container on the same laptop reaches Ollama at the Docker host's address, and the
  guide records whether that works while Ollama listens only on the laptop itself; if it does not, Ollama is
  opened to Docker's own network only; Ollama is never reachable from the local network or the internet; the
  live-fallback mode is documented with the quick tunnel, the key check, a short timeout and the provider
  order; one script starts the tunnel and prints its address, and one stops it; one model is loaded at a
  time; the guide says synthetic data only; with the box stopped, hosted extraction moves on to the next
  provider.
- Measure: video memory used and seconds per document for each model in 6.3's table, on the Katana.

**BOX-02 · Reading comparison on the world** (M, risk: low; **new in revision 3**)
- Goal and tier: find out, on our own labelled documents, whether a better OCR or a local model raises the
  fully-verified share. Moves no tier; it decides BOX-03.
- Touches: new `ai/evaluation/bakeoff.py`; new `docs/AI_BOX_RESULTS.md`.
- Needs: DATA-05, BOX-01.
- Done when: on the labelled world and the public hold-out it compares today's OCR with GLM-OCR, and with
  PaddleOCR-VL if it runs on the box under Docker Desktop; and Groq's `gpt-oss-120b` with the local text
  models in 6.3. It reports field accuracy, the fully-verified share, false fills, seconds per document and
  memory. Hosted runs stay inside one organisation's quota (6.2).
- Measure: the table itself, and a yes or no on BOX-03.

### 9.6 Phase 5: governance, evidence and reach

**AG-22 · Audit pack and chain verification** (S, risk: low; **changed**): export a period's agent log with hashes
and a script that verifies it; every journal of the period with a person-or-agent flag; a list of agent
incidents (pauses, step-downs, reversals, wrong reminders); a
one-page system card mapping the controls to ISA 315, COSO, the NACSA framework and the ASEAN guide. Touches
new `services/routes/agents/export.py`, `scripts/agents/verify_log.py`, `docs/AGENT_SYSTEM_CARD.md`. Needs
AG-03. Measure: the script detects one altered row in a 10,000-row export.

**AG-23 · Model fingerprint, budgets, usage meter and fallback** (M, risk: medium; **changed**): record model,
provider and prompt fingerprint on every run; a change returns the lane to shadow; daily token and call
budgets per agent; a monthly usage figure per company (documents read, questions asked, model calls) that a
plan could later be priced on; a second provider behind the same client. Touches new
`services/agents/models.py`, new `services/routes/agents/usage.py` and `services/extraction/ai/text_llm.py`,
the model client that extraction and Ask
appear to share (the builder confirms the call sites). Needs AG-05. Measure: a simulated model change demotes
the lane; a budget breach stops model calls and nothing else. **Added on 17 December (decided, relayed; 13.7 and
4.11):** for each model call it also stores the prompt and completion tokens the provider returns, the request ID and
an estimated cost from a price table in the settings, and reports them per company. The fields follow OpenAI's shape
`[212]`; the builder confirms that Groq and Ollama return them.

**AG-24 · Controls nightly sweep** (S, risk: low): a nightly job runs the existing anomaly and senior-review
checks over agent postings; a finding flags the posting and pauses the lane. Touches new
`services/agents/jobs/controls_sweep.py`, reading `services/anomalies/` and `services/review/`. Needs AG-08,
AG-17. Measure: a seeded bad posting is caught the next night.

**AG-33 · Overview across companies for SAIC** (S, risk: low; **new**, from the competitor study): one
read-only page for the platform admin listing, per company, the lanes that are live, overdue batches, paused
lanes, the touchless rate and the undo rate. It is a first step towards a firm's working queue, which needs a
person to belong to several companies and is left for later. Touches new
`services/routes/agents/platform.py`. Needs AG-32. Measure: figures equal each company's own report.

**INT-01 · One-way file export to other accounting software** (M, risk: low; **changed in revision 3**: a
file, not a connection, so it costs nothing and is no longer on hold): a local admin picks a period and a
layout and downloads a file of approved, posted bills and journals, to import into the client's other software
(4.8). Layouts: a general journal file in CSV and Excel first, then one product at a time in the order
researched in 4.8: AutoCount, SQL Account, Bukku, then QNE (changed on approval). SAIC's answer on what its
clients use overrides that order. Each row carries our account code and name and the mapped code for the
other product; the mapping
is kept per company in the policy settings. Each export is recorded in the agent log with the file's hash, so
no entry is exported twice, and a reversal is exported as its own entry. A vendor layout is called supported
only after a person has imported one file into the real product. Touches new `services/exports/`
(`journal_file.py` and one module per layout) and `services/routes/agents/ledger_export.py`. Needs AG-03. It
depends on nothing in waves 2 to 6, so it can be pulled forward when a builder is free. Measure: a demo month
exported in the general layout sums to our trial balance; for each vendor layout, the result of one real
import is recorded.

**INT-02 · Direct connection to one vendor's API** (M, risk: medium; **new in revision 3**, and **on hold**):
what INT-01 was in revision 2. It pushes the same entries through one product's API, with a log that stops
anything being sent twice. It waits for two things: SAIC naming the product its clients use, and Jonathan's
approval of any vendor account that costs money. Touches new `services/exports/push.py`. Needs INT-01.
Measure: a demo month arrives in the other system once, and its trial balance equals ours.

**RAG-05 · Similar past exceptions for the Investigator** (S, risk: low; **new in revision 3**): for an item
that failed its facts, the Investigator is given up to 3 earlier items of the same company that failed the
same facts for the same supplier or amount range, with how a person settled each (5.13, use 4). They are shown
as evidence and never change the tier. Touches new `services/agents/retrieval/exceptions.py` and
`services/agents/playbooks/investigate.py`, which AG-21 creates. Needs AG-21. Measure: the share of
Investigator proposals accepted without edits, with and without the examples.

**BOX-03 · Second OCR for pages that fail** (M, risk: medium; **new in revision 3**; built only if BOX-02
says it helps): when a required field cannot be verified with today's OCR text, the page is read again by the
vision OCR on the AI box, if the box answers within the timeout. A value must still be found in the text that
was read. The OCR model's name is recorded on the fields, so `model_unchanged` sees it. With the box off,
behaviour is exactly today's. Touches new `services/extraction/ocr_fallback.py` and the OCR call site under
`services/extraction/`, after OPS-02. Needs OPS-02 and BOX-02. Measure: the fully-verified share and false
fills before and after, on the labelled world; the OCR memory peak on the small profile is unchanged.

**FE-03 · Oversight and workload on the console** (S, risk: low; frontend repository; **changed**): review
time, batches on time, approve-without-opening rate, human steps per item, touchless rate, the usage meter and
the overview across companies. Needs FE-02, AG-32. Measure: figures match the log.

**FE-04 · Question cards** (S, risk: low; frontend repository; **new**): show ASK-01's grouped questions as
cards on the Ask panel. Needs ASK-01. Any time after FE-01. Changed in revision 3: a library
answer shows its quoted passage and citation, once RAG-04 exists. Measure: each card opens its answer.

**FE-05 · Email intake on the console** (S, risk: low; frontend repository; **new after approval**): the
company's intake address with a copy button and a "replace" action; the intake mode, with a switch for the
local admin; the latest messages with their outcome;
a mark on documents that arrived by email. Held messages already appear in "Needs you" through FE-02. Needs
FE-02, MAIL-03. Measure: a local admin finds the address and releases a held message without help.

### 9.7 Order, what can run in parallel, and the core slice

**The core slice is waves 0 to 5** (phases 0 to 3): 56 packages. Builders start there (4.6 point 2). Waves 6 and 7 are
the rest of the plan and are built afterwards, through the semester break. Revision 3 had 36; the three added on
approval are DATA-06, MAIL-02 and MAIL-03 (5.15). The eight added on 17 December are GOV-01 and SEC-01 to SEC-07
(4.10). The four added later that day are RBAC-01, RBAC-03, FE-11 and RBAC-05, which are defined in 15.9 with the five
role packages of waves 6 and 7. The five added last are EVD-01, AG-34, FE-06, FC-01 and FE-07 (14.8).

**Decided (relayed), 17 December: the core slice grows by five.** Jonathan's figure was 52, counted from the 47 of
that morning. With the four role packages it is 56. **The nine packages of 13.7 are built in the same waves and
counted apart,** because the relay approved them without saying that they join the slice. That makes 65 packages
before UAT, with three spikes beside them. If Jonathan wants the nine counted in the slice, only the label changes. A
package marked (p) below is approved in principle (14.9).

**Decided (relayed), late on 17 December: the UI track** (4.11). Seventeen UI packages are decided, UI-01 to UI-17.
Their text is in `agentic_ui_ux_design.md`, section 7. Ten are built before UAT (UI-01 to UI-09 and UI-17) and seven
after it. They are counted apart from the core slice of 56, as the nine of 13.7 are, because the relay did not say
that they join it. That makes 75 packages before UAT, with three spikes beside them. The UI packages are not in the
waves below: they wait only for DOC-02 and for each other, and the frontend builder takes them in the order of 9.10.

| Wave | Packages that can run at the same time | Slice |
|---|---|---|
| 0 | AG-01, AG-02, OPS-02, LED-01, ASK-01, DATA-01, DATA-02, DATA-03, MAIL-01, GOV-01, SEC-01, SEC-02, SEC-04, DOC-01, DOC-02, with the spikes SPK-01, SPK-04 and SPK-05 beside them; then SEC-03, OPS-01, FIX-01, OPS-03, EVAL-01; then FIX-02, DOC-03; then LEGAL-01 | Core, and with the core |
| 1 | AG-03, DATA-04 | Core |
| 2 | AG-04, AG-08, DATA-05, DATA-06, RBAC-01, OBS-01; then FC-01 | Core, and with the core |
| 3 | AG-05, AG-06, AG-07, AG-09, SEC-05; then RBAC-03 | Core |
| 4 | AG-10, AG-11, AG-13, FE-01, MAIL-02; then AG-12, RAG-01, SEC-06, SEC-07; then EVD-01 | Core |
| 5 | AG-14 first; then AG-15, AG-17, AG-18, AG-26, AG-28, AG-32, MAIL-03, RBAC-05; then AG-16, AG-25, AG-34; FE-11, then FE-02 alongside, then FE-06, then FE-07; UAT-01 last. Added on 22 December (9.11), with the core: AG-38, AG-39, AG-42, SEC-12, DATA-08, LED-02, FE-12, FE-13, FE-14, FIX-03, and UAT-02 before UAT with people | Core |
| 6 | Firm mode first: FIRM-01 (p), then FIRM-02 (p) and FE-09 (p), with AG-33. Then RBAC-04, next on the schema file; AG-19, AG-20, AG-21, AG-27, AG-29, AG-30, BOX-01, RAG-03, RBAC-02, RBAC-06; then RAG-02, RAG-04, BOX-02; then AG-31, FE-10. Beside them (p): DATA-07, EVD-02, EINV-01, EINV-02, EINV-03, REC-01, FC-02, LRN-01, LRN-02, AG-35, AG-36, DIG-01, FE-08, CAP-01; and AG-37 and BOX-04, each after one package of wave 7 (9.10). Added on 22 December (9.11): AG-40, AG-41, FE-15, FE-16, FE-17 | After the core: next |
| 7 | AG-22, AG-23, AG-24, INT-01, RAG-05, BOX-03; FE-03, FE-04, FE-05; then RBAC-07; INT-02 on hold | After the core: stretch |

A wave lists what may run together, not what must. Three packages in waves 6 and 7 depend on nothing agentic
and can be pulled forward when a builder is free: INT-01 (after AG-03), BOX-01 (after OPS-01) and BOX-02
(after DATA-05 and BOX-01). Section 9.9 gives an order for the builders, and 9.10 one list for
everything decided or approved in principle.

Two pairs inside wave 0 are ordered: SEC-03 follows SEC-04 on `main.py`, and OPS-01 follows SEC-02 on the
`Dockerfile`. AG-03 in wave 1 waits for AG-01, SEC-01, SEC-04 and SEC-03, because it edits the schema
file, the sign-in routes and `main.py` after them (9.8).

### 9.8 Shared files and who may edit them

| Shared file | Only this package edits it |
|---|---|
| `database/PostgreSQL Database schema.sql`, `database/migrations/` | AG-01, then AG-03, then RBAC-03, then MAIL-02, then SEC-06, then EVD-01, then AG-34, then FIRM-01 (p), then RBAC-04, then RAG-03, then RBAC-06, then EINV-02 (p), then REC-01 (p), then FC-02 (p) |
| `services/routes/registry.py` | AG-04 |
| `main.py` | SEC-04, then SEC-03 (the protected path list), then AG-03, then OBS-01 (one call at start-up, the error handler and its routes), then AG-38 (the lifespan only), then RBAC-06 (the read-only guard) |
| `services/routes/security/routes.py` | SEC-01, then AG-03 |
| `services/routes/admin/routes.py`, `services/routes/validation/routes.py` | AG-03. Then, in the admin file only: RBAC-05, then RBAC-06, then RBAC-07 |
| `security/authentication.py` | SEC-01 |
| `security/upload_guard.py`, `database/connection.py`, `services/routes/reporting/routes.py` | SEC-04. Then, in the reporting file only: OPS-03 (the three backup routes) |
| `services/routes/workspace/routes.py`, `services/routes/queue/routes.py` | SEC-03. Then, in the workspace file only: RBAC-04 (the session route) |
| `.github/workflows/ci-cd.yml`, `requirements.txt`, `requirements-dev.txt`, `scripts/render_build.sh` | SEC-02. Then EVAL-01, in the pipeline file only. Then OBS-01, in `requirements.txt` and `requirements.lock` only, and only if it adds a client library |
| `services/queue/inline.py` | AG-08 |
| `services/routes/documents/routes.py` | AG-03 (people queries only), then AG-06, then MAIL-02 (the upload body becomes a function), then SEC-06 (the review decision only), then RBAC-07 |
| `services/routes/bank/routes.py` | AG-07, then AG-39 (one call in the import confirmation), then RBAC-07 |
| `services/routes/erp/posting.py`, `services/routes/erp/documents.py` | LED-01. Then, in `documents.py` only: AG-42 (the posting rule in `_make_ready`) |
| `services/agents/policy.py` | AG-04 creates it, AG-05 replaces it |
| `services/agents/playbooks/bills.py` | AG-10 creates it; AG-28, then AG-16, extend it |
| `services/agents/playbooks/bank.py` | AG-11 creates it, AG-15 extends it |
| `services/close/checks.py` | AG-17 |
| `services/collections/reminders.py` | AG-31 (header comment only) |
| `security/supplier_memory.py` | AG-18 |
| `services/assistant/suggestions.py` | ASK-01 |
| `services/assistant/tools.py` | AG-21, then RAG-04 |
| `services/extraction/` OCR call site | OPS-02, then BOX-03 |
| `services/extraction/ai/text_llm.py` | AG-23 |
| `Dockerfile`, `deploy/` | SEC-02 (the install line of the `Dockerfile` only), then OPS-01; BOX-01 adds `deploy/ai-box/` only |
| `docs/MASTER_PLAN.md`, `docs/AI_SECURITY.md` | AG-14 |
| Frontend `routes.ts` and navigation | UI-06 (the shell and the navigation), then FE-01, FE-11, FE-02, FE-06, FE-07, FE-09 (p), FE-10, FE-08 (p), CAP-01 (p), FE-03, FE-04, one at a time. The frontend builder builds one package at a time (9.10) |
| The frontend's other shared files: the shared components, the stylesheets, `package.json` and its lock file | The UI packages, one at a time. Each one's files are listed in `agentic_ui_ux_design.md`, 7.2. FE-12 and UAT-02 each add one script line to `package.json`, and FIX-03 edits the top bar of the shell after UI-06 (9.11) |
| `.claude/settings.json` | DOC-01 in the backend repository, DOC-02 in the frontend's (4.11) |
| `ai/synthetic/sme_books.py` | DATA-02 |
| `ai/synthetic/paper.py` | DATA-03 |
| `services/admin/manage.py` | DATA-05, then DATA-08 (two commands) |
| `services/notifications/mailer.py` | MAIL-01 |
| `services/extraction/lite/structure.py` | SEC-07 (the fence marker), then RAG-02 |
| `services/extraction/lite/sanitise.py`, `docs/SECURITY_TEST_RESULTS.md` | SEC-07 |
| `services/agents/actions/documents.py` | AG-06 creates it; SEC-06 adds the payee hold |
| `services/agents/playbooks/investigate.py` | AG-21 creates it, RAG-05 extends it |
| `render.yaml` | OPS-01, then MAIL-03 (its own keys only) |
| `services/agents/policy_store.py` | AG-05 creates it; RBAC-03 adds the hold check; AG-38 records the readers a lane was confirmed with |
| `services/agents/runner.py`, `services/agents/dispatcher.py` | AG-38, after the packages that created them. Then, in the runner only: AG-42 |
| `services/agents/jobs/bills_scan.py` | AG-39 (one call), after the package that created it |
| `security/ai_guard.py` | SEC-12 |
| `services/routes/agents/policy.py` | AG-05 creates it; RBAC-05 adds the fresh-code check |
| `services/alerts/rules.py` | SEC-05 creates it; RBAC-04 adds one rule |
| `security/role_matrix/` | RBAC-01 creates it, with one file for each route module. After that, a package edits only the file of a route module it owns (15.9) |
| `AGENTS.md` in the backend repository | DOC-01 creates it, DOC-03 extends it |
| Files shared among the packages of 14.8 | Listed there: the evidence templates, the close sources, the world seed, the commentary and screening files, and the OCR call site |

A later package that needs a schema change adds its own migration and is scheduled alone on the schema file.
Beyond AG-01 and AG-03, only MAIL-02, SEC-06 and RAG-03 need one in section 9. Three role packages need one
too: RBAC-03, RBAC-04 and RBAC-06 (15.9).
Six packages of 14.8 need one as well: EVD-01 and AG-34 in the core, and FIRM-01, EINV-02, REC-01 and FC-02, which are
approved in principle. The new files of the packages in 13.7 and 14.8 are named in their own texts, and each has one
owner.

**New files with one owner each**

| Files | Owner |
|---|---|
| `services/agents/config.py` | AG-03 only. Later packages keep settings in their own module or in the policy's settings column |
| `services/admin/knt_reset.py` | AG-03 |
| `services/agents/lanes/__init__.py` | AG-05 |
| `services/agents/lanes/`: `bank_match_reference.py`, `bank_match_unique.py`, `bank_payment.py`, `bank_charge.py`, `bill_prepare.py`, `bill_known_supplier.py`, `bill_recurring.py`, `receipt_small.py`, `reminder_friendly.py` and `request_document.py` | AG-15, AG-25, AG-26, AG-27, AG-28, AG-16, AG-29, AG-30, AG-31 and AG-31 |
| `services/agents/facts/policy.py` (`lane_on`, `under_limit`, `period_open`) | AG-05 |
| `services/agents/facts/controls.py` (`fields_verified`, `no_flags`, `not_sampled`, `model_unchanged`) | AG-09 |
| `services/agents/facts/suppliers.py` (`supplier_known`) | AG-10 |
| `services/agents/facts/bank.py` | AG-11 |
| `services/agents/facts/levels.py` (`supplier_level`) | AG-12 |
| `services/agents/facts/batches.py` | AG-17 |
| `services/agents/facts/`: `bank_unique.py`, `bank_payments.py`, `bank_charges.py`, `recurring.py`, `receipts.py`, `messages.py` | AG-25, AG-26, AG-27, AG-29, AG-30, AG-31 |
| `services/agents/actions/`: `documents.py`, `bank.py`, `journals.py`, `bank_charges.py`, `receipts.py`, `close.py`, `collections.py`, `messages.py`, `intake.py` | AG-06, AG-07, AG-17, AG-27, AG-30, AG-19, AG-20, AG-31, MAIL-02 |
| `services/agents/playbooks/`: `bank_payments.py`, `bank_charges.py`, `receipts.py`, `close.py`, `collections.py`, `investigate.py`, `messages.py` | AG-26, AG-27, AG-30, AG-19, AG-20, AG-21, AG-31 |
| `services/agents/jobs/`: `outcomes.py`, `workload.py`, `controls_sweep.py`, `mail_intake.py`, `batch_prepare.py` | AG-12, AG-32, AG-24, MAIL-03, AG-39 |
| `services/routes/agents/`: `policy.py`, `shadow.py`, `batches.py`, `workload.py`, `export.py`, `usage.py`, `platform.py`, `ledger_export.py`, `intake.py` | AG-05, AG-12, AG-17, AG-32, AG-22, AG-23, AG-33, INT-01, MAIL-03 |
| `services/collections/sending.py` | AG-31 |
| `services/exports/` | INT-01, then INT-02 |
| `ai/schemas/world_truth.schema.json`, `ai/evaluation/world_truth.py`, `ai/evaluation/world_score.py` | DATA-01 |
| `ai/synthetic/world/`: `profiles.py`, `books.py`, `people.py`; `styles/`; `bank.py`, `cases.py` | DATA-02; DATA-03; DATA-04 |
| `services/admin/world_seed.py`, `docs/WORLD_DATA.md`, `docs/demo/world_roster.example.json` | DATA-05. DATA-08 adds one part to `docs/WORLD_DATA.md` |
| `services/agents/retrieval/`: `suppliers.py`, `exceptions.py` | RAG-01, RAG-05 |
| `services/agents/playbooks/supplier_link.py` | RAG-01 |
| `services/extraction/lite/examples.py` | RAG-02 |
| `services/retrieval/` | RAG-03 |
| `services/assistant/library_tools.py`, `scripts/library/`, `docs/LIBRARY_SOURCES.md` | RAG-04 |
| `ai/synthetic/world/mail.py`, `ai/schemas/world_mail_truth.schema.json`, `ai/evaluation/world_mail_score.py` | DATA-06 |
| `services/intake/`: `message.py`, `checks.py`, `filing.py`, `folder_source.py`; `imap_source.py` | MAIL-02; MAIL-03 |
| `scripts/mail/ingest_folder.py` | MAIL-02 |
| `docs/MAIL_INTAKE.md` | MAIL-02 creates it, MAIL-03 extends it |
| `docs/uat/`, `scripts/uat/` | UAT-01 |
| `deploy/ai-box/`, `docs/AI_BOX.md` | BOX-01 |
| `ai/evaluation/bakeoff.py`, `docs/AI_BOX_RESULTS.md` | BOX-02 |
| `services/extraction/ocr_fallback.py` | BOX-03 |
| `security/refusals.py`, `security/events.py` | SEC-01. Later packages call the refusal helper and do not edit it |
| `docs/security/debug/<package id>.md` | One per security package, written by that package |
| `docs/AI_USE_AND_SECURITY_POLICY.md`, `docs/THREAT_MODEL.md` | GOV-01 |
| `requirements.lock`, `.github/dependabot.yml` | SEC-02 |
| `services/alerts/`, `services/agents/jobs/security_digest.py` | SEC-05 |
| `services/controls/payee_check.py`, `services/routes/agents/payee.py` | SEC-06 |
| `evaluation/agents/attacks/`, `tests/security/test_agent_attacks.py` | SEC-07 |
| `tests/integration/test_role_matrix_postgres.py` | RBAC-01 |
| `services/routes/agents/platform_hold.py` | RBAC-03 |
| `security/step_up.py` | RBAC-05 |
| `services/routes/agents/support_access.py` | RBAC-04 |
| `services/controls/duties.py`, `services/routes/agents/duties.py` | RBAC-02 |

### 9.9 A suggested order for the builders: three, and a fourth on the frontend

**Proposal**, for the coordinator to adjust. Round 1 is decided (4.10). Three builder sessions run at a
time; the coordinator reviews each pull request and Jonathan approves each merge (4.6 point 4). Each row is
three packages that share no file and whose needs are already merged. A row does not have to finish
together: when a builder is done, it takes the next package whose needs are met.

**Decided (relayed), late on 17 December (4.11): round 1 starts, and a fourth builder takes the frontend.** The grid
has a fourth column. Every frontend package moved into it, in the round it already had, and the ten UI packages built
before UAT are beside them. A slot marked "Free" is where a frontend package was.

**Added on 22 December (9.11).** Nine packages decided that day are in the grid: AG-38, AG-39, SEC-12, DATA-08,
LED-02, FE-12, FE-13, FE-14 and UAT-02. Each took a free slot or goes second in a slot. Later that day Jonathan
moved UI-10 and UI-11 to before UAT; they are in rounds 15 and 16. No other agreed package moved. FIX-03,
decided last, is third in builder 4's slot of round 13, and AG-42 is third in builder 3's.

**Decided on 22 December: the rounds are strict** (9.11). A whole round is merged, backed up and deployed before
the next begins, and the packages of a round are built in the order of the grid.

| Round | Builder 1: the agent runtime | Builder 2 | Builder 3 | Builder 4: the frontend |
|---|---|---|---|---|
| 1 | AG-01, then DOC-01 | SEC-01 | DATA-01, then DOC-02 | Starts when DOC-02 is merged |
| 2 | SEC-04 | SEC-02 | DATA-02 | UI-01 |
| 3 | SEC-03 | GOV-01 | DATA-03, then EVAL-01 | FIX-01 |
| 4 | AG-03 (large; it spans two rounds) | DATA-04 | LED-01 | UI-02 |
| 5 | AG-03, continued | AG-02 | MAIL-01 | FIX-02 |
| 6 | AG-04, then OPS-03 | AG-08, then RBAC-01 | DATA-05 | LEGAL-01 |
| 7 | AG-05 | AG-06 | AG-07 | UI-03 |
| 8 | AG-09, then OBS-01 | SEC-05 | OPS-01 | UI-04 |
| 9 | AG-10 | AG-11 | AG-13 | UI-05 |
| 10 | AG-12 | RAG-01, then RBAC-03 | DATA-06 | UI-06 |
| 11 | AG-14, then DOC-03 | MAIL-02 | Free | FE-01 |
| 12 | AG-15 | AG-17 | SEC-07, then AG-38 | UI-07 |
| 13 | AG-28 | SEC-06, then SEC-12 | AG-18, then AG-39, then AG-42 | FE-11, then FE-12, then FIX-03 |
| 14 | AG-16 | AG-26 | AG-25, then EVD-01 | UI-17, then UI-08, then UI-09 |
| 15 | AG-32, then AG-34 | DATA-08 | OPS-02, then FC-01 | FE-02, then UI-10 |
| 16 | MAIL-03 | ASK-01, then LED-02 | RBAC-05 | FE-06, then FE-13, then UI-11 |
| 17 | Free | Fixes from review | Fixes from review | FE-07, then FE-14 |
| 18 | UAT-01 | Fixes from review | Fixes from review | UAT-02 |

- **Round 1, as decided on the relay** (4.11). Builder 1: AG-01, then DOC-01. Builder 2: SEC-01. Builder 3: DATA-01,
  then DOC-02, which runs in the frontend repository as its own session. SPK-01, SPK-04 and SPK-05 run beside them,
  one after another. The planner would run SPK-05 first, because SEC-03 in round 3 reads its page.
- **Builder 4 starts with UI-01,** as soon as DOC-02 is merged. It owns every frontend package from there and builds
  one pull request at a time. It is the first to pause if usage limits are hit (4.11).
- **Round 14 holds three packages for builder 4:** UI-17, then UI-08, then UI-09, in that order and before FE-02. The
  text of every UI package is in `agentic_ui_ux_design.md`, section 7.
- **The notes below were written for three columns.** Where one says that a frontend package is second in a slot, or
  has a slot of columns 1 to 3, that package is now in builder 4's column, in the same round.
- **Round 1 is decided** (4.10): AG-01, SEC-01 and DATA-01. SEC-01 goes first because the authenticator
  weakness is in the code on `features` today (12.2).
- **The critical path is builder 1's column.** AG-03 is the one large package and everything agentic waits
  for it. It edits `main.py` and the sign-in routes, so it starts once AG-01, SEC-01, SEC-04 and SEC-03 are
  merged (9.8). Builder 1 does the two small `main.py` packages while SEC-01 is being built, so AG-03 starts
  about two small packages later than in the earlier order.
- **Builder 2 starts on security and builder 3 on the world.** Every later measure needs labelled data, so
  DATA-01 to DATA-04 stay in the first four rounds.
- **Rounds 1 to 5 cover waves 0 and 1**, except OPS-01, OPS-02 and ASK-01. Those three fill later gaps
  because nothing in the core slice waits for them. OPS-01 comes after SEC-02, which edits the install line
  of the `Dockerfile` first.
- The frontend packages are in the frontend repository: DOC-02, FIX-01, FIX-02, LEGAL-01, FE-01, FE-11, FE-02, FE-06
  and FE-07, and now the UI packages built before UAT: ten on 17 December, and twelve since 22 December, beside
  four frontend packages of 9.11. Builder 4 builds them one at a time (9.10).
- **Email intake fills rounds 10, 11 and 16.** DATA-06 comes before MAIL-02, so that the intake checks are
  measured on labelled emails. MAIL-03 waits for OPS-01, which edits `render.yaml` first.
- **The later security packages follow what they guard or test.** SEC-05 comes after AG-08 and MAIL-01.
  SEC-07 comes after AG-13 and MAIL-02. SEC-06 comes after AG-06 and MAIL-02, alone on the schema file.
- **Seventeen rounds, where there were fourteen,** when eight security packages were added and no builder.
  There are eighteen now (below).
- **Four role packages were added on 17 December** (15.9), and no agreed package changed its round. A slot
  that names two packages holds two small ones, built one after the other: RBAC-01 after AG-08, RBAC-03
  after RAG-01, and FE-11 after AG-18. RBAC-05 takes the free slot of round 16. RBAC-03 is alone on the
  schema file in round 10, a round before MAIL-02. FE-11 comes between FE-01 and FE-02, because the three
  share the frontend navigation.
- **Fourteen packages were added late on 17 December** (13.7 and 14.9), with three spikes beside round 1. No agreed
  package changed its round, except UAT-01: it stays last and moved from round 17 to round 18. Thirteen of the
  fourteen are second in a slot: DOC-01 after AG-01; DOC-02 after DATA-01; FIX-01 after GOV-01; EVAL-01 after DATA-03;
  FIX-02 after MAIL-01; OPS-03 after AG-04; LEGAL-01 after DATA-05; OBS-01 after AG-09; DOC-03 after AG-14; EVD-01
  after AG-25; AG-34 after AG-32; FC-01 after OPS-02; FE-06 after ASK-01. FE-07 has a slot of round 17 to itself.
- **A slot with two packages is one builder's work, in that order.** The second is there because that builder has the
  time, or because it waits for the first (9.10). A round takes as long as its longest slot.
- **How the slots were chosen.** Each added package was tried in every slot it could take, and the placement with the
  shortest build was kept (9.10). Builder 1's column gains only DOC-01 before AG-03, which fits while SEC-01 is being
  built. FIX-01 is in round 3, so that it can be live before any backend deploy that carries SEC-03 (13.7).
- **The order of value of 13.7 is kept where files allow.** OPS-03 is in round 6. OBS-01 follows AG-03 on `main.py`,
  so it cannot be before round 6, and it is in round 8.
- **Three spikes run beside round 1** (decided, relayed): SPK-01, SPK-04 and SPK-05, on synthetic data. Each is a
  short session of its own in a spike folder and takes no column. They run one after another, not all at once
  (4.11). SPK-05 finishes before SEC-03 starts, because
  SEC-03's readiness check reads its page (14.6). SPK-02 and SPK-03 are approved and have no builder round (9.10).

**Where the coordinator starts: wave 0 of the core slice**

Wave 0 had fifteen packages when this was written. The eight it gained on 17 December, and the spikes, are
in 9.7 and in the grid above. Two pairs are ordered: SEC-03 follows SEC-04 on `main.py`, and OPS-01 follows
SEC-02 on the `Dockerfile`. No other two share a file. With three builders, the first three are round 1:

| Builder | Package | Size | Why it goes first |
|---|---|---|---|
| Builder 1 | AG-01 · Audit log made append-only | S | AG-03 cannot start until it is merged, and everything agentic waits for AG-03 |
| Builder 2 | SEC-01 · Sign-in and authenticator recovery | M | The weakness is in the code on `features` today (12.2), and AG-03 edits the same route file next |
| Builder 3 | DATA-01 · World truth format and scorer | S | Every later measure is scored against its labels |

- Each is one branch from `features` and one pull request. They touch different files: the audit migration
  and the schema file; the sign-in routes, `security/authentication.py` and two new files in `security/`;
  and `ai/schemas/` with `ai/evaluation/`.
- **Beside them from the first day** (decided, relayed, 17 December): SPK-01, SPK-04 and SPK-05, each in its own spike
  folder on synthetic data. DOC-01 follows AG-01 in builder 1's slot, and DOC-02 follows DATA-01 in builder 3's.
- **As builders free up, the other twelve wave 0 packages follow in this order:** SEC-04, SEC-02, DATA-02,
  SEC-03, GOV-01, DATA-03, LED-01, AG-02 and MAIL-01, then OPS-01, OPS-02 and ASK-01. The last three are
  fillers that wait for a free builder (rounds 8, 15 and 16).
- **AG-03 is wave 1.** It starts the moment AG-01, SEC-01, SEC-04 and SEC-03 are merged. It is the one
  large package, so builder 1 moves straight to it.
- **Before each start, the coordinator's readiness check** (4.9). For round 1 the points worth checking are:
  AG-01's two foreign keys that update audit rows on delete; DATA-01's lane and fact names against 5.5; and
  for SEC-01, the refusal shape in 4.10, how the client address is read behind the host's proxy, and that
  an account enrolled before the change can still sign in.
- **SEC-01 protects the hosted backend only after a deploy.** Deploys are manual and need Jonathan's
  approval, and the new secret is set on the host at that deploy (10.3).

### 9.10 One build list across everything decided

**Redone late on 17 December, after sections 13 and 14 were decided and Jonathan answered six points himself (10.2).**
It adds no package and no idea. It lists the 98 decided packages and the 19 approved in principle in one order: what
is built before UAT, then what is next, then the stretch. Each has a round for three builders. The rounds are a
**proposal for the coordinator to adjust**, as 9.9 is.

**Updated last on 17 December, after "Accept all, start" (4.11).** The seventeen UI packages are in a second table
below, so the list covers 115 decided packages. A fourth builder owns the frontend: every frontend package is in
builder 4's column, in the round it already had. No agreed package changed its round.

**Updated on 22 December (9.11).** The sixteen packages decided that day are in a third table below, so the list
covers 131 decided packages. Each took a free slot or goes second in a slot. Later that day Jonathan moved UI-10
and UI-11 to before UAT. They are the only agreed packages whose round changed.

- **Before UAT, rounds 1 to 18:** the core slice of 56, the nine packages of 13.7, twelve UI packages, three spikes,
  and eleven of the sixteen packages of 9.11.
  Two more spikes
  are approved and have no builder round.
- **Next, rounds 19 to 31:** firm mode first, then wave 6 with the role packages decided as next, and beside them the
  packages approved in principle.
- **Stretch, rounds 29 to 34:** wave 7, and RBAC-07, which is built only if SAIC asks. A stretch package sits among
  the next ones where a slot is free or a next package waits for it. INT-02 is on hold and has no round.
- **"In principle"** in the group column means the package is confirmed before a builder starts: by its spike's
  result, or by its own first test (14.9). If it is not confirmed, its slot is free.
- **"With the core"** marks the nine packages of 13.7. They are built in the core's rounds and counted apart from the
  core slice (9.7).
- **"Waits for"** is each package's "Needs" line, with the file orders that sections 9, 13.7 and 14.8 state in words.
  A package starts when everything it waits for is merged.
- **A slot with two packages** is one builder's work, in that order. "Second in its slot" marks the second.
  **"Beside"** means the package takes no column: it is a short session of its own. The three spikes beside round 1
  run one after another (4.11).
- **"Longest chain"** marks the packages before UAT that have no slack. The notes under the table explain it.

| # | Package | What it is | Size | Group | Round | Builder | Waits for | Longest chain |
|---|---|---|---|---|---|---|---|---|
| 1 | AG-01 | Audit log made append-only | S | Core | 1 | 1 | Nothing |  |
| 2 | DOC-01 | Instruction files and the architecture page | S | With the core | 1 | 1 | Nothing. Second in its slot, after AG-01 |  |
| 3 | SEC-01 | Sign-in and authenticator recovery | M | Core | 1 | 2 | Nothing | Yes |
| 4 | DATA-01 | World truth format and scorer | S | Core | 1 | 3 | Nothing |  |
| 5 | DOC-02 | Instruction files and design rules for the frontend | S | With the core | 1 | 3 | Nothing. Second in its slot, after DATA-01 |  |
| 6 | SPK-01 | Spike: an evidence pack for a bank reconciliation | S | Spike | 1 | Beside | Nothing |  |
| 7 | SPK-04 | Spike: payment history against due dates | S | Spike | 1 | Beside | Nothing |  |
| 8 | SPK-05 | Spike: one user, several companies | S | Spike | 1 | Beside | Nothing |  |
| 9 | SPK-02 | Spike: reaching MyInvois's test system | S | Spike | When Jonathan has registered |  | Jonathan's registration on LHDN's pre-production portal |  |
| 10 | SPK-03 | Spike: handwriting and three languages on the laptop | M | Spike | Team activity |  | The Katana, and the team's handwritten bills |  |
| 11 | SEC-04 | Fail closed and expose less | S | Core | 2 | 1 | Nothing |  |
| 12 | SEC-02 | Dependencies and build integrity | M | Core | 2 | 2 | Nothing |  |
| 13 | DATA-02 | Company profiles for the world | M | Core | 2 | 3 | Nothing |  |
| 14 | SEC-03 | Company isolation check | S | Core | 3 | 1 | SEC-01, SEC-04, SPK-05 | Yes |
| 15 | GOV-01 | AI use and security policy | S | Core | 3 | 2 | Nothing |  |
| 16 | FIX-01 | Support sessions on the Super Admin console | M | With the core | 3 | 4 | DOC-02 |  |
| 17 | DATA-03 | Document styles | M | Core | 3 | 3 | Nothing |  |
| 18 | EVAL-01 | The evaluation sets as a regression check | S | With the core | 3 | 3 | SEC-02. Second in its slot, after DATA-03 |  |
| 19 | AG-03 | Agent schema, identities and log | M | Core | 4 and 5 | 1 | AG-01, SEC-01, SEC-04, SEC-03 | Yes |
| 20 | DATA-04 | Bank layouts and edge cases | M | Core | 4 | 2 | DATA-02 |  |
| 21 | LED-01 | Scanned receipts can be posted | M | Core | 4 | 3 | Nothing |  |
| 22 | AG-02 | Workload baseline and lane ceilings | M | Core | 5 | 2 | Nothing |  |
| 23 | MAIL-01 | Capture mode for outgoing mail | S | Core | 5 | 3 | Nothing |  |
| 24 | FIX-02 | Camera policy and the helpline form | S | With the core | 5 | 4 | FIX-01 |  |
| 25 | AG-04 | Action registry, runner and approvals API | M | Core | 6 | 1 | AG-03 | Yes |
| 26 | OPS-03 | Backups, a restore drill and the runbook | M | With the core | 6 | 1 | SEC-04. Second in its slot, after AG-04 |  |
| 27 | AG-08 | Agent job queue and scheduler tick | S | Core | 6 | 2 | AG-03 |  |
| 28 | RBAC-01 | The role matrix as files, and a test that walks every route | S | Core | 6 | 2 | SEC-03. Second in its slot, after AG-08 |  |
| 29 | DATA-05 | The `seed-world` command and roster | M | Core | 6 | 3 | AG-03, DATA-02, DATA-04 |  |
| 30 | LEGAL-01 | Privacy notice and terms pages | S | With the core | 6 | 4 | GOV-01, FIX-02 |  |
| 31 | AG-05 | Policy engine, lanes and autonomy settings | M | Core | 7 | 1 | AG-04 | Yes |
| 32 | AG-06 | Document actions | M | Core | 7 | 2 | AG-04 |  |
| 33 | AG-07 | Bank actions | M | Core | 7 | 3 | AG-04 |  |
| 34 | AG-09 | Controls facts | S | Core | 8 | 1 | AG-04 |  |
| 35 | OBS-01 | Logs and error reports | M | With the core | 8 | 1 | SEC-04, AG-03, SEC-02. Second in its slot, after AG-09 |  |
| 36 | SEC-05 | Security events and alerts | S | Core | 8 | 2 | AG-08, MAIL-01, SEC-01 |  |
| 37 | OPS-01 | Portable container profile and staging host | M | Core | 8 | 3 | SEC-02 |  |
| 38 | AG-10 | Bills agent in shadow mode | M | Core | 9 | 1 | AG-05, AG-08, AG-09 | Yes |
| 39 | AG-11 | Bank agent in shadow mode | M | Core | 9 | 2 | AG-05, AG-08 | Yes |
| 40 | AG-13 | Scenario evaluation set | M | Core | 9 | 3 | AG-06, AG-07 |  |
| 41 | AG-12 | Outcome matching, supplier levels and shadow report | M | Core | 10 | 1 | AG-10, AG-11 | Yes |
| 42 | RAG-01 | Near-match supplier lookup | S | Core | 10 | 2 | AG-10 |  |
| 43 | RBAC-03 | Platform hold at run time | S | Core | 10 | 2 | AG-05, AG-08. Second in its slot, after RAG-01 |  |
| 44 | DATA-06 | Emailed documents for the world | S | Core | 10 | 3 | DATA-02, DATA-03, DATA-04, DATA-05 |  |
| 45 | AG-14 | Documents and the house-rule change | S | Core | 11 | 1 | Nothing |  |
| 46 | DOC-03 | Security and AI architecture pages | S | With the core | 11 | 1 | SEC-01, SEC-02, SEC-03, SEC-04, GOV-01, DOC-01. Second in its slot, after AG-14 |  |
| 47 | MAIL-02 | Email intake: checks and filing | M | Core | 11 | 2 | AG-03, AG-04, AG-06 |  |
| 48 | FE-01 | Agent console: activity and shadow report | M | Core | 11 | 4 | AG-04, AG-12; after UI-05 and UI-06 | Yes |
| 49 | AG-15 | Bank matches by reference at tier 1 | M | Core | 12 | 1 | AG-07, AG-11, AG-12, AG-14 |  |
| 50 | AG-17 | Daily batch reviewed by risk, lapse pause and close check | M | Core | 12 | 2 | AG-04, AG-05 |  |
| 51 | SEC-07 | Attack set for the agents | M | Core | 12 | 3 | AG-13, MAIL-02 |  |
| 52 | AG-28 | Clean documents prepared for one approver | M | Core | 13 | 1 | AG-06, AG-10, AG-12, AG-14 |  |
| 53 | SEC-06 | Bank-detail change hold | M | Core | 13 | 2 | AG-06, MAIL-02 |  |
| 54 | AG-18 | Supplier memory learns from people only | S | Core | 13 | 3 | AG-03 |  |
| 55 | FE-11 | Platform stop on the Super Admin console | S | Core | 13 | 4 | FE-01, RBAC-03 | Yes |
| 56 | AG-16 | Bills at tier 2 for known suppliers | L | Core | 14 | 1 | AG-06, AG-10, AG-12, AG-14, AG-17, AG-18, AG-28 |  |
| 57 | AG-26 | Payment journal for a confirmed match at tier 2 | M | Core | 14 | 2 | AG-07, AG-12, AG-14, AG-17 |  |
| 58 | AG-25 | Wider bank match rule at tier 1 | M | Core | 14 | 3 | AG-12, AG-14, AG-15 |  |
| 59 | EVD-01 | Evidence pack engine and the bank reconciliation pack | M | Core | 14 | 3 | SPK-01, AG-03, AG-04, SEC-06. Second in its slot, after AG-25 |  |
| 60 | AG-32 | Workload report | S | Core | 15 | 1 | AG-03 |  |
| 61 | AG-34 | Close board: steps, owners and status | M | Core | 15 | 1 | AG-08, AG-17, EVD-01. Second in its slot, after AG-32 |  |
| 62 | FE-02 | Approvals, daily batch and settings screens | L | Core | 15 | 4 | AG-05, AG-17, AG-28, FE-01, FE-11 | Yes |
| 63 | OPS-02 | OCR in a child process | M | Core | 15 | 3 | Nothing |  |
| 64 | FC-01 | Forecast engine: thirteen weeks, committed and expected | M | Core | 15 | 3 | SPK-04, AG-04. Second in its slot, after OPS-02 |  |
| 65 | MAIL-03 | Mailbox reader and schedule | S | Core | 16 | 1 | AG-08, MAIL-02, OPS-01 |  |
| 66 | ASK-01 | Question cards in Ask | S | Core | 16 | 2 | Nothing |  |
| 67 | FE-06 | Close board and evidence packs on screen | M | Core | 16 | 4 | FE-02, AG-34, EVD-01 | Yes |
| 68 | RBAC-05 | Control over who holds power | M | Core | 16 | 3 | AG-03, AG-05, SEC-01 |  |
| 69 | FE-07 | Forecast chart and what-if toggles | M | Core | 17 | 4 | FC-01, FE-06, UI-17 | Yes |
| 70 | UAT-01 | UAT kit | M | Core | 18 | 1 | AG-13, AG-17, AG-32, DATA-05, DATA-06, MAIL-03 | Last |
| 71 | FIRM-01 | Firm membership and the active company | L | Next, in principle | 19 | 1 | SPK-05, SEC-03, AG-03. SPK-05 says how it is cut |  |
| 72 | AG-33 | Overview across companies for SAIC | S | Next | 19 | 2 | AG-32 |  |
| 73 | AG-19 | Close agent | M | Next | 19 | 3 | AG-08 |  |
| 74 | FIRM-02 | One queue across clients, and the client board | M | Next, in principle | 20 | 1 | FIRM-01, AG-33, AG-34 |  |
| 75 | RBAC-04 | Support access the company can see | S | Next | 20 | 2 | SEC-03, SEC-05 |  |
| 76 | DATA-07 | E-invoice files, supplier statements and payment habits for the world | M | Next, in principle | 20 | 3 | DATA-05 |  |
| 77 | FE-09 | Client switcher and client board | M | Next, in principle | 21 | 4 | FIRM-02 |  |
| 78 | AG-20 | Collections agent | M | Next | 21 | 2 | AG-08 |  |
| 79 | EVD-02 | Packs for payables, receivables, a posted bill and a close step | M | Next, in principle | 21 | 3 | EVD-01, AG-10 |  |
| 80 | AG-21 | Investigator | M | Next | 22 | 1 | AG-10, AG-11 |  |
| 81 | RBAC-02 | People and duties | S | Next | 22 | 2 | AG-05, RBAC-01 |  |
| 82 | AG-27 | Bank charges and interest at tier 2 | M | Next | 22 | 3 | AG-07, AG-12, AG-17 |  |
| 83 | EINV-01 | An e-invoice file becomes a draft bill with no reading step | M | Next, in principle | 23 | 1 | SPK-02, MAIL-02, DATA-07 |  |
| 84 | RAG-03 | Passage store and embedding client | M | Next | 23 | 2 | AG-03 |  |
| 85 | AG-29 | Regular bills lane | S | Next | 23 | 3 | AG-16 |  |
| 86 | AG-30 | Small receipts lane | M | Next | 24 | 1 | AG-12, AG-17, LED-01 |  |
| 87 | RBAC-06 | Viewer: read-only access with an end date | M | Next | 24 | 2 | SEC-03, AG-03, RBAC-01, RBAC-05 |  |
| 88 | FE-10 | Local admin: People and duties, Trust and access | M | Next | 24 | 4 | FE-02, RBAC-02, RBAC-04, RBAC-05 |  |
| 89 | EINV-02 | Read-only MyInvois sync, with one secret per company | M | Next, in principle | 25 | 1 | EINV-01, AG-08, SEC-05, OBS-01 |  |
| 90 | BOX-01 | AI box set-up | S | Next | 25 | 2 | OPS-01 |  |
| 91 | RAG-02 | Same-supplier examples for the reading step | M | Next | 25 | 3 | DATA-05, RAG-01, SEC-07 |  |
| 92 | REC-01 | Supplier statement reconciliation | M | Next, in principle | 26 | 1 | EVD-01, AG-34, DATA-07 |  |
| 93 | EINV-03 | Completeness against LHDN's record, and the 72-hour queue | S | Next, in principle | 26 | 2 | EINV-02, AG-34 |  |
| 94 | AG-31 | First reminder and document request by email | M | Next | 26 | 3 | AG-17, AG-19, AG-20, MAIL-01 |  |
| 95 | FC-02 | Forecast snapshots and forecast against actual | S | Next, in principle | 27 | 1 | FC-01, AG-08 |  |
| 96 | RAG-04 | Guidance and policy library for Ask | M | Next | 27 | 2 | AG-21, RAG-03 |  |
| 97 | BOX-02 | Reading comparison on the world | M | Next | 27 | 3 | BOX-01, DATA-05 |  |
| 98 | LRN-01 | Nearest approved lines suggest the account | M | Next, in principle | 28 | 1 | RAG-03, AG-18, DATA-05 |  |
| 99 | LRN-02 | A change must win in shadow before a person promotes it | S | Next, in principle | 28 | 2 | EVAL-01, AG-12 |  |
| 100 | AG-36 | Variance drivers, account by account | M | Next, in principle | 28 | 3 | DATA-05 |  |
| 101 | AG-35 | Accrual proposals for regular bills | S | Next, in principle | 29 | 1 | AG-19, EVD-01 |  |
| 102 | DIG-01 | The "what needs you" digest | S | Next, in principle | 29 | 2 | SEC-05, MAIL-01, AG-08, AG-34 |  |
| 103 | AG-24 | Controls nightly sweep | S | Stretch | 29 | 3 | AG-08, AG-17 |  |
| 104 | FE-08 | Digest card and its settings | S | Next, in principle | 30 | 4 | DIG-01, FE-07 |  |
| 105 | BOX-03 | Second OCR for pages that fail | M | Stretch | 30 | 2 | BOX-02, OPS-02 |  |
| 106 | AG-37 | Four more screening checks and one risk score | S | Next, in principle | 30 | 3 | AG-17, AG-24 |  |
| 107 | CAP-01 | Installable web app, share target and capture page | M | Next, in principle | 31 | 4 | FIX-02, FE-08 |  |
| 108 | BOX-04 | Two readings and the fused check | M | Next, in principle | 31 | 2 | SPK-03, BOX-01, BOX-02, OPS-02, BOX-03 |  |
| 109 | AG-22 | Audit pack and chain verification | S | Stretch | 31 | 3 | AG-03 |  |
| 110 | AG-23 | Model fingerprint, budgets, usage meter and fallback | M | Stretch | 32 | 1 | AG-05 |  |
| 111 | INT-01 | One-way file export to other accounting software | M | Stretch | 32 | 2 | AG-03 |  |
| 112 | FE-03 | Oversight and workload on the console | S | Stretch | 32 | 4 | AG-32, FE-02 |  |
| 113 | RAG-05 | Similar past exceptions for the Investigator | S | Stretch | 33 | 1 | AG-21 |  |
| 114 | FE-05 | Email intake on the console | S | Stretch | 33 | 4 | FE-02, MAIL-03 |  |
| 115 | RBAC-07 | Duties by stored permission | M | Stretch | 33 | 3 | RBAC-01, RBAC-05, RBAC-06 |  |
| 116 | FE-04 | Question cards | S | Stretch | 34 | 4 | ASK-01, FE-01, RAG-04 |  |
| 117 | INT-02 | Direct connection to one vendor's API | M | On hold | None |  | INT-01, and SAIC's answer on which product (10.2, row 1) |  |

**The UI track: seventeen packages, decided (relayed) late on 17 December (4.11).** Their text, tests and files are in
`agentic_ui_ux_design.md`, sections 7.1 and 7.2. All are in the frontend repository and are built by builder 4, one at
a time. They are counted apart from the core slice (9.7).

| # | Package | What it is | Size | Group | Round | Builder | Waits for | Longest chain |
|---|---|---|---|---|---|---|---|---|
| 118 | UI-01 | Baseline and guard rails | S | UI track, before UAT | 2 | 4 | DOC-02 |  |
| 119 | UI-02 | Tokens, type and theme | M | UI track, before UAT | 4 | 4 | UI-01; after FIX-01 on the frontend |  |
| 120 | UI-03 | The old CSS into a layer and onto the scale | M | UI track, before UAT | 7 | 4 | UI-02; after LEGAL-01 on the frontend |  |
| 121 | UI-04 | Primitives behind the shared components | M | UI track, before UAT | 8 | 4 | UI-03 |  |
| 122 | UI-05 | Data table | M | UI track, before UAT | 9 | 4 | UI-04 |  |
| 123 | UI-06 | Shell and page template | M | UI track, before UAT | 10 | 4 | UI-04 |  |
| 124 | UI-07 | Money and date formats | S | UI track, before UAT | 12 | 4 | Nothing. It can be pulled forward |  |
| 125 | UI-17 | Chart parts | M | UI track, before UAT | 14 | 4 | UI-04. It can be pulled forward |  |
| 126 | UI-08 | Document review | M | UI track, before UAT | 14 | 4 | UI-04. Second in its slot, after UI-17 |  |
| 127 | UI-09 | Dashboards | M | UI track, before UAT | 14 | 4 | UI-05, UI-06, UI-17. Third in its slot, after UI-08 |  |
| 128 | UI-10 | Lists and records | M | UI track, before UAT | 15 | 4 | UI-05. Second in its slot, after FE-02 |  |
| 129 | UI-11 | Bank and money | M | UI track, before UAT | 16 | 4 | UI-05, UI-17. Third in its slot, after FE-13 |  |
| 130 | UI-12 | Forms | M | UI track, after UAT | 22 | 4 | UI-04 |  |
| 131 | UI-13 | Settings and admin | M | UI track, after UAT | 23 | 4 | UI-04 |  |
| 132 | UI-14 | Reports, ledger and close | M | UI track, after UAT | 25 | 4 | UI-05, UI-17 |  |
| 133 | UI-15 | Public site and sign-in | M | UI track, after UAT | 26 | 4 | UI-06 |  |
| 134 | UI-16 | Accessibility gate and clean-up | M | UI track, after UAT | 27 | 4 | UI-10 to UI-15. Last on the UI track |  |

- **UI-06 comes before FE-01,** which shares the navigation, and **UI-17 before FE-07,** which uses its chart parts.
- **"Waits for" for UI-10 to UI-16 is the planner's reading** of what each package's text uses. The UI page lists
  needs only for the packages before UAT. The coordinator's readiness check confirms each.
- **UI-09's file list is not in the UI page's 7.2,** which was written when UI-09 was after UAT. The readiness check
  settles it. A hand-drawn chart file is removed only when nothing imports it.
- **UI-10 and UI-11 moved to before UAT on 22 December** (9.11), from rounds 19 and 20. UI-10 follows FE-02 and
  UI-11 follows FE-13. Their file lists are not in the UI page's 7.2 either, so the readiness check settles them.

**The sixteen packages decided on 22 December (9.11).** Their text is in 9.11. Eleven are built before UAT and
five after it. FIX-03 and AG-42 were decided last. "With the core" means built before UAT and counted apart
from the core slice, as the packages of 13.7 are.

| # | Package | What it is | Size | Group | Round | Builder | Waits for | Longest chain |
|---|---|---|---|---|---|---|---|---|
| 135 | AG-38 | Connect the runner, the policy store and the dispatcher | M | With the core | 12 | 3 | AG-05, AG-06, AG-08, AG-09, RBAC-03. Second in its slot, after SEC-07 |  |
| 136 | SEC-12 | The injection scan reads across rows and in three languages | S | With the core | 13 | 2 | SEC-07. Second in its slot, after SEC-06 |  |
| 137 | AG-39 | Queue the agents where the work arrives | S | With the core | 13 | 3 | AG-11, AG-17, RAG-01. Second in its slot, after AG-18 |  |
| 138 | FE-12 | Speed budget | S | With the core | 13 | 4 | UI-01. Second in its slot, after FE-11 |  |
| 139 | DATA-08 | A demo company with saved reads | M | With the core | 15 | 2 | AG-09, DATA-05 |  |
| 140 | LED-02 | Books-balance checks | S | With the core | 16 | 2 | AG-17, AG-34. Second in its slot, after ASK-01 |  |
| 141 | FE-13 | Source in one click | S | With the core | 16 | 4 | FE-02, FE-06. Second in its slot, after FE-06 |  |
| 142 | FE-14 | Tally strip | S | With the core | 17 | 4 | FE-06, FE-13, LED-02. Second in its slot, after FE-07 |  |
| 143 | UAT-02 | The chain walk | S | With the core | 18 | 4 | AG-38, AG-39, DATA-08, FE-02, FE-06 |  |
| 144 | AG-40 | Re-perform an action's facts | S | Next | 21 | 1 | AG-09, AG-38 |  |
| 145 | AG-41 | Lane history for the autonomy dial | S | Next | 24 | 3 | AG-12, AG-16 |  |
| 146 | FE-15 | Keyboard review and a command bar | M | Next | 28 | 4 | FE-02, UI-10 |  |
| 147 | FE-16 | Re-perform on screen | S | Next | 28 | 4 | AG-40, FE-02. Second in its slot, after FE-15 |  |
| 148 | FE-17 | The autonomy dial | M | Next | 29 | 4 | AG-41, FE-02 |  |
| 149 | FIX-03 | Top bar: the breadcrumb and the user's name | S | With the core | 13 | 4 | UI-06. Third in its slot, after FE-12 |  |
| 150 | AG-42 | An agent posts only inside a live tier 2 lane | S | With the core | 13 | 3 | AG-06, AG-07, AG-38, LED-01. Third in its slot, after AG-39 |  |

**Rounds 19 to 34, as a grid.** Rounds 1 to 18 are the grid in 9.9. A package marked (p) is approved in principle.
"Free" is a slot a frontend package left when it moved to builder 4's column.

| Round | Builder 1 | Builder 2 | Builder 3 | Builder 4: the frontend | Group |
|---|---|---|---|---|---|
| 19 | FIRM-01 (p) | AG-33 | AG-19 |  | Next |
| 20 | FIRM-02 (p) | RBAC-04 | DATA-07 (p) |  | Next |
| 21 | AG-40 | AG-20 | EVD-02 (p) | FE-09 (p) | Next |
| 22 | AG-21 | RBAC-02 | AG-27 | UI-12 | Next |
| 23 | EINV-01 (p) | RAG-03 | AG-29 | UI-13 | Next |
| 24 | AG-30 | RBAC-06 | AG-41 | FE-10 | Next |
| 25 | EINV-02 (p) | BOX-01 | RAG-02 | UI-14 | Next |
| 26 | REC-01 (p) | EINV-03 (p) | AG-31 | UI-15 | Next |
| 27 | FC-02 (p) | RAG-04 | BOX-02 | UI-16 | Next |
| 28 | LRN-01 (p) | LRN-02 (p) | AG-36 (p) | FE-15, then FE-16 | Next |
| 29 | AG-35 (p) | DIG-01 (p) | AG-24 | FE-17 | Next and stretch |
| 30 | Free | BOX-03 | AG-37 (p) | FE-08 (p) | Next and stretch |
| 31 | Free | BOX-04 (p) | AG-22 | CAP-01 (p) | Next and stretch |
| 32 | AG-23 | INT-01 | Free | FE-03 | Stretch |
| 33 | RAG-05 | Free | RBAC-07 | FE-05 | Stretch |
| 34 | Free |  |  | FE-04 | Stretch |

**How to read it**

- **The longest chain of waits** before UAT is SEC-01, SEC-03, AG-03, AG-04, AG-05, AG-10, AG-12, FE-01, FE-11, FE-02,
  FE-06, FE-07. That is about 34 working days for one builder, counting S as 1 day, M as 3 and L as 5. Those are the
  middles of the size bands in section 9, not measurements. It was 28 days before FE-06 and FE-07 joined the core
  slice. UAT-01 comes after everything else (9.7).
- **Added on 22 December (9.11).** Eleven more packages are built before UAT, five of them in the frontend
  repository, and UI-10 and UI-11 moved to before UAT. So 91 packages are built before UAT, and 26 of them by
  builder 4. The figures in this list were worked out on 17 December and not again. By the same rough sizes
  builder 4's column grows from about 46 working days to about 57, so the build before UAT is likely to be longer
  than 51 by up to eleven days. That is a sum, not a simulation.
- **The frontend sets the length.** 5 of the chain's 12 packages are in the frontend repository, and so are 19 of the
  78 packages built before UAT: DOC-02, FIX-01, FIX-02, LEGAL-01, FE-01, FE-11, FE-02, FE-06, FE-07 and the ten UI
  packages. Builder 4 builds them one at a time. By the rough sizes its column is about 46 working days of work,
  against 44, 37 and 45 for the other three. The UI packages do not lengthen the chain of waits: FE-01's wait for
  UI-05 and UI-06, and FE-07's for UI-17, are shorter than the waits already on it.
- **Also without slack:** AG-11. A package on the chain waits for it at the same time as for the chain's own package.
- **Three builders need about 51 working days before UAT-01, where they needed about 42.** That is with each builder
  taking its column in order and starting a package as soon as what it waits for is merged, by the same rough sizes.
  The fourteen packages added before UAT are about 30 working days of work, shared by three builders. That, more than
  the order, is where the difference comes from.
- **With the fourth builder and ten UI packages it is still about 51 working days before UAT-01** (decided, relayed;
  4.11). The ten add about 26 working days of work. Builder 4 takes them, and the nine frontend packages that were in
  columns 1 to 3. By the order of the table, builder 4 waits three or four days for AG-12 before FE-01. If it builds
  UI-07 and UI-17 in that wait, as the rule below allows, the figure is about 49. Both come from the same rough
  simulation, and neither is a measurement.
- **Eighteen rounds before UAT, where there were seventeen.** UAT-01 moved from round 17 to round 18 and stays last.
  No other agreed package before it changed its round. The UI track adds no round.
- **What else changed from the list written earlier the same day.** Rounds 18 to 26 of that list are replaced by
  rounds 19 to 34. RBAC-06 is next and no longer later (10.2). AG-33 moved from the stretch to round 19, because
  FIRM-02 needs it. FE-09 no longer waits for CAP-01, which it followed only for the order on the frontend navigation.
- **Firm mode is first after the core** (10.2): FIRM-01 in round 19, FIRM-02 in round 20 and FE-09 in round 21.
  FIRM-01 is large and holds one slot only as a placeholder: SPK-05 says how it is cut. It changes the sign-in
  dependency, so the planner would not merge it while UAT is running.
- **Rounds 11, 15 and 17 have free slots** in columns 1 to 3, where FE-01, FE-02 and FE-07 were. They are kept for
  fixes from review before UAT. The coordinator can start round 19's backend packages in them when a builder is free.
  The same holds after UAT for rounds 21, 24 and 30 to 34.
- **Two packages approved as next wait for a stretch package.** AG-37 needs AG-24, and BOX-04 follows BOX-03 on the
  OCR call site. So AG-24 and BOX-03 are built in rounds 29 and 30, and the two follow in rounds 30 and 31.
- **Two spikes have no builder round.** SPK-02 starts when Jonathan has registered on LHDN's pre-production portal;
  EINV-01 in round 23 waits for its result. SPK-03 is a team activity on the Katana; BOX-04 in round 31 waits for its
  result.
- **A row does not have to finish together.** When a builder is done, it takes the next package whose needs are
  merged. INT-01, BOX-01 and BOX-02 can still be pulled forward when a builder is free (9.7).
- **One package at a time on the schema file:** AG-01 (1), AG-03 (4), RBAC-03 (10), MAIL-02 (11), SEC-06 (13), EVD-01
  (14), AG-34 (15), FIRM-01 (19), RBAC-04 (20), RAG-03 (23), RBAC-06 (24), EINV-02 (25), REC-01 (26), FC-02 (27). The
  number is the round.
- **One frontend package at a time, with builder 4 from round 2:** DOC-02 (1), UI-01 (2), FIX-01 (3), UI-02 (4),
  FIX-02 (5), LEGAL-01 (6), UI-03 (7), UI-04 (8), UI-05 (9), UI-06 (10), FE-01 (11), UI-07 (12), FE-11 (13), UI-17,
  UI-08 and UI-09 (14), FE-02 and UI-10 (15), FE-06 and UI-11 (16), FE-07 (17), FE-09 (21), UI-12 (22), UI-13
  (23), FE-10 (24), UI-14 (25), UI-15 (26), UI-16 (27), FE-08 (30), CAP-01 (31), FE-03 (32), FE-05 (33), FE-04 (34).
  The frontend packages of 9.11 go second or third in a slot, as the third table shows.
- **After UAT the grid assumes that the fourth builder stays.** The relay did not say. If it does not, each frontend
  package goes back into a slot of columns 1 to 3, still one in a round, and the build after UAT takes longer. That
  case was not simulated. Rounds 19 to 34 were not simulated with four builders either: the backend packages kept
  their rounds, and the UI packages took the rounds that had no frontend package.
- **Which model builds what on the frontend** (4.11): Opus for the foundation and Sonnet for the mechanical migration.
  The planner's reading: the foundation is UI-01, UI-02, UI-04, UI-05, UI-06 and UI-17, with the FE screens; the
  mechanical migration is UI-03, which is a script, and the screen packages UI-08 to UI-15. The coordinator decides
  for each package.
- **Not in this list:** the seven held packages. CAP-02, DIG-02 and EINV-04 are held (14.9). SEC-08 to SEC-11 are
  held until after the core slice (4.11, 12.6). If Jonathan approves any, it is placed here by the same rules.

### 9.11 Added on 22 December: the joints of the runtime, and eight ideas

**Decided, 22 December.** Jonathan, typed in the planner session: "yes, write them, and yes for AG-38, AG-39
and SEC-12". "Them" are the eight ideas the planner had put to him that day, to be written as packages in the
order below. The same day he gave the target: "we want to build this as close to usable production system".
The planner heard both from him, with no relay. The code was read on `origin/features` at backend commit
`6a6159d` and frontend commit `c59bf61`.

**In short**

- **Three packages close a gap.** The parts of the agent runtime are merged and tested. The joints between
  them are not connected, and no package owned the joints.
- **Eleven packages carry eight ideas.** Each idea begins with a spike. If the spike fails its pass bar, the
  package goes back to the planner and nothing is built.
- **Nine of the fourteen come before UAT, and five after it.** They are counted "with the core" and "next".
  The core slice stays at 56.
- **Rounds, builders and waits are in 9.10,** in a third table. The fourteen moved no agreed package.
- **UI-10 and UI-11 are built before UAT,** by a second decision the same day. It is near the end of this
  part.
- **Three rules for the look were decided last:** a look sign-off, screen briefs, and FIX-03 for the top
  bar. They follow it.
- **How an agent posts was decided too,** with AG-42. It is the last part before the limits.

**The gap, as the code shows it (Verified, 22 December)**

| Joint | What is there today | Where |
|---|---|---|
| The runner asks the policy | `policy.decide(action, dict(facts or {}), None)`: no policy is passed, so every proposal is tier 3 | `services/agents/runner.py`, line 123 |
| A lane exists | The folder holds `__init__.py` only. The pull request for AG-15 adds the first lane file, switched off | `services/agents/lanes/` |
| The readers a lane was confirmed with | Read by the fact `model_unchanged`. Written nowhere in `services/`, so the fact fails everywhere | `services/agents/facts/controls.py` |
| A bank import queues the Bank agent | The route file does not mention the agents package | `services/routes/bank/routes.py` |
| The hourly scan queues supplier linking | It queues bills only | `services/agents/jobs/bills_scan.py` |
| A stop reaches the worker | The dispatcher has no check for a stop, a pause or a hold | `services/agents/dispatcher.py` |
| A job prepares the daily batch | The scheduled jobs are the bills scan, the outcomes job and the security digest | `services/agents/jobs/` |

Every row is also a follow-up in a merged spec: AG-05, AG-06, AG-08, AG-09, AG-11, RAG-01, RBAC-03 and the
hand-over of AG-17. Leaving them was right for each builder, because each lay outside that package's file
list. Nothing is unsafe today: with no policy passed, nothing runs by itself.

The pull request for AG-15 was open on 22 December (backend, number 152) with its lane off by default. That
is the right way to merge it, and it does not wait for AG-38. But its lane, and every later lane, cannot act
until the runner passes the policy. So AG-38 comes before any lane is switched on, and before UAT.

**AG-38 · Connect the runner, the policy store and the dispatcher** (M, risk: medium; backend repository;
**new, decided 22 December**; with the core)
- Goal and tier: a lane that the policy allows can act, and a stop really stops. Moves no tier by itself.
- Touches: `services/agents/runner.py`; `services/agents/policy_store.py` (after RBAC-03);
  `services/agents/dispatcher.py`; `main.py` (the lifespan only, after OBS-01); new
  `tests/unit/agents/test_runner_policy.py`; new `tests/integration/test_agent_stops_postgres.py`. The list
  comes from the builders' own follow-ups, so the readiness check confirms it.
- Needs: AG-05, AG-06, AG-08, AG-09 and RBAC-03.
- Comes before: any lane being switched on, and the chain walk.
- Done when:
  - with no lane file, every proposal is tier 3, as today;
  - with a lane used only in tests, a proposal that passes every fact gets the lane's tier, and one that fails
    a fact gets tier 3 with the reason;
  - confirming a lane records the readers in use; `model_unchanged` passes while they stay the same and fails
    after one changes;
  - the stored plan hash reaches the action, which checks it under the record lock;
  - a stopped, paused or held company has no job claimed, and an action decided before a stop does not run
    after it;
  - the agent worker stops when the API stops.
- Measure: the scenario set still passes 89 of 89 and the attack set still shows 0 successes, both
  unchanged; one new test for each line above.

**AG-39 · Queue the agents where the work arrives** (S, risk: low; backend repository; **new, decided 22
December**; with the core)
- Goal and tier: the agents get their work without a person asking. Moves no tier.
- Touches: `services/routes/bank/routes.py` (one call in the import confirmation, after AG-07);
  `services/agents/jobs/bills_scan.py` (one call); new `services/agents/jobs/batch_prepare.py`; new
  `tests/integration/test_agent_queueing_postgres.py`.
- Needs: AG-11, RAG-01 and AG-17.
- Done when: confirming a bank import queues the Bank playbook inside the same transaction; the hourly scan
  also queues supplier linking; a scheduled job prepares each company's daily batch; with agents switched
  off, none of the three queues anything.
- Measure: one test for each, with agents on and off.

**SEC-12 · The injection scan reads across rows and in three languages** (S, risk: low; backend repository;
**new, decided 22 December**; with the core)
- Goal and tier: an instruction hidden in a document is found when it wraps over table rows, or is written in
  Malay or Chinese. Protects every tier.
- Touches: `security/ai_guard.py`; new `tests/security/test_injection_scan_rows.py`.
- Needs: SEC-07.
- Done when: the five cases of SEC-07 that passed the scan are flagged in 25 of 25 runs; no clean document of
  the synthetic world gains a flag; the document stays data, and the later checks are unchanged.
- Measure: SEC-07's results file before and after.

**The eight ideas.** Each makes the product show its proof or its speed. The order is the order to build in.

**1. A demo company that can show the clean path.** Two specs record that the demo seed can never show "fully
verified" (AG-02, AG-09). The world seed has the same limit: `services/admin/world_seed.py` stores history
documents "as already-read records (no extraction job, no model call)", so they carry no page evidence.

**DATA-08 · A demo company with saved reads** (M, risk: medium; backend repository; **new, decided 22
December**; with the core; spike first)
- Goal and tier: a demo and a test can show a document as "fully verified", with its regions outlined on the
  page, and with no model call. Moves no tier.
- Touches: new `services/admin/demo_reads.py`; new `ai/synthetic/demo_reads/` (about twelve saved read
  records and their source files, all generated); `services/admin/manage.py` (two commands, after DATA-05);
  `docs/WORLD_DATA.md` (after DATA-05); new `tests/integration/test_demo_reads_postgres.py`.
- Needs: DATA-05 and AG-09.
- Done when: one command runs the real reader once on the chosen documents and saves each read record, with
  its page evidence and reader names; a person runs it once, and it is the only step that calls a model; a
  second command loads the saved records into one company of the world, marked as replay evidence, with no
  extraction job and no model call; after a reset and a load, the same documents show "fully verified" and
  the same regions; a database that is not on this machine is refused unless the two existing flags are given.
- Measure: three documents saved and loaded twice give the same result, and the load makes no model call.

**2. A speed budget.** "Fast" has no number today.

**FE-12 · Speed budget** (S, risk: low; frontend repository; **new, decided 22 December**; with the core;
spike first)
- Goal and tier: "fast" gets numbers, and a screen that meets its budget cannot slip unnoticed. Moves no tier.
- Touches: new `tests/browser/speed.spec.ts`; new `docs/SPEED_BUDGET.md`; `package.json` (one script line);
  `.github/workflows/ci-cd.yml` in the frontend repository (one step).
- Needs: UI-01.
- Done when: six screens, chosen at the readiness check from UI-01's sixteen, are measured on the deployed
  build, and the figures are recorded with the date and the build; the page budget is a largest paint within
  2.5 seconds, a layout shift of 0.1 or less and an interaction answered within 200 milliseconds `[289]`; the
  action budget is a click acknowledged within 0.1 second, a result or a skeleton within 1 second, and
  progress shown for anything over 10 seconds `[288]`; a budget becomes a gate only for a screen that meets
  it on the day; a screen that misses is listed with its figure, and fixing it is a separate fix.
- Measure: the recorded table, and one test that fails when a gated screen goes over its budget.

**3. The source in one click.** The system stores where each value was read on the page, and the review
screen already outlines that region (`document-viewer.tsx` and `review/source-pages.tsx`).

**FE-13 · Source in one click** (S, risk: low; frontend repository; **new, decided 22 December**; with the
core; spike first)
- Goal and tier: a figure in a proposal or a pack opens the entries behind it, and an entry opens the document
  page with the value outlined. It reuses the review screen's viewer and adds no drawing code. Moves no tier.
- Touches: new `src/components/common/documents/source-link.tsx`; the proposal screens of FE-02 and the pack
  screens of FE-06, which the readiness check names.
- Needs: FE-02 and FE-06.
- Done when: in a proposal, each read field opens the viewer on its page with its region outlined; in a pack,
  each figure opens the entries that make it, and each entry opens its document; a region that covers a whole
  block says so, as the viewer does today; a figure with no stored position says so and still opens the page;
  the keyboard reaches every link.
- Measure: nine of nine fields of one demo bill land on the right text at two zoom levels and on a rotated
  scan.

**4. The tally strip.** It is the visible form of "it tallies". `services/admin/company_tally.py` already
checks a seeded company from the command line, against a fixed scenario. The strip needs the same sums as
checks of the books against themselves.

**LED-02 · Books-balance checks** (S, risk: low; backend repository; **new, decided 22 December**; with the
core; spike first)
- Goal and tier: five checks of the books against themselves, each a query that returns both sides. It reads
  only. Moves no tier.
- Touches: new `services/close/books_balance.py`; new `services/routes/close/books_balance.py`, with its row
  in the role matrix file of that module; new `tests/integration/test_books_balance_postgres.py`.
- Needs: AG-17 and AG-34.
- Done when: for a company and a period the route returns five checks, each with its two figures and one of
  three states: "balances", "differs", or "cannot be checked yet" with the reason. The five: debits equal
  credits; the payables control account equals the open supplier bills; the receivables control account
  equals the open customer invoices; the bank account in the ledger equals the statement balance plus or
  minus the unmatched lines; the period opens where the last one closed. It reuses the sums of the tally
  command and of the close checks, and edits neither file. An accountant and a local admin read it for their
  own company only.
- Measure: all five hold on the three world companies, and each of five planted errors turns exactly one
  check to "differs".

**FE-14 · Tally strip** (S, risk: low; frontend repository; **new, decided 22 December**; with the core)
- Goal and tier: one line, "Books balance", on Home and on the close board. It opens to the five checks, with
  both sides of each. Moves no tier.
- Touches: new `src/features/common/close/books-balance.tsx`; the dashboard (after UI-09);
  `src/features/common/close/close-page.tsx` (after FE-06).
- Needs: LED-02, FE-06 and FE-13.
- Done when: the strip shows its state in words and with an icon, never by colour alone; opening it lists the
  five checks, each with its two figures in the shared money format and a link to the entries; a difference
  shows the amount; "cannot be checked yet" shows its reason; loading, error and empty states are designed in
  that order.
- Measure: a browser test on a company that balances and on one with a planted error.

**5. The chain walk.** The scenario set grades the database with no screen and no model in it, so it cannot
see a missing joint between parts. The gap above is the proof.

**UAT-02 · The chain walk** (S, risk: medium; frontend repository; **new, decided 22 December**; with the
core; spike first)
- Goal and tier: one browser walk proves that the parts are joined. A document arrives by email and is read,
  proposed, approved and posted. A bank import is matched. The batch is reviewed. A close step is ticked with
  its pack. Moves no tier.
- Touches: new `tests/browser/chain-walk.spec.ts`; new `docs/CHAIN_WALK.md` (the ten-minute story, step by
  step); `package.json` (one script line).
- Needs: DATA-08, AG-38, AG-39, FE-02 and FE-06.
- Done when: from a reset, the walk passes twice in a row on a local build with the demo company of DATA-08,
  and on staging once staging exists; each step checks what is on the screen and, through the API, the record
  behind it; a failed step names the joint that broke; UAT with people starts only after it has passed.
- Measure: two passes in a row, and the time the walk takes.

**6. Keyboard review and a command bar.** A reviewer handles tens of items a day, and the sketch in 5.12 has
41. The document review screen already has keyboard review; the agent lists do not.

**FE-15 · Keyboard review and a command bar** (M, risk: medium; frontend repository; **new, decided 22
December**; next; spike first)
- Goal and tier: a reviewer can clear a list without the mouse, and one shortcut reaches any company, document
  or page. Moves no tier.
- Touches: the list screens of FE-01 and FE-02 under `src/features/common/agents/`; new
  `src/components/common/command/command-bar.tsx`; `src/components/common/layout/app-shell.tsx` (one mount
  point, after UI-06); `package.json` and its lock file only if the spike chooses a library, under the
  dependency policy (GOV-01, SEC-02).
- Needs: FE-02 and UI-10.
- Done when: in Activity, To approve and the daily batch, keys move between rows, open one, approve, send
  back and undo, with the same keys as the document review screen; one shortcut opens a bar that jumps to a
  company, a document number or a page; no key fires while a field has the cursor; single-letter shortcuts
  can be switched off (WCAG 2.1.4); a screen reader announces each action; a help sheet lists the keys.
- Measure: a reviewer clears 20 seeded items without the mouse, in a browser test and once by hand.

**7. Re-perform in one click.** The log keeps the plan hash, the policy version and each fact's result, and
`explain()` in `services/agents/facts/controls.py` already returns every document fact with its reasons.

**AG-40 · Re-perform an action's facts** (S, risk: medium; backend repository; **new, decided 22 December**;
next; spike first)
- Goal and tier: for any logged agent action, the system works its facts out again and says, fact by fact,
  whether the answer is the same. It reads only. Moves no tier.
- Touches: new `services/agents/reperform.py`; new `services/routes/agents/reperform.py`, with its row in the
  role matrix file of that module; new `tests/integration/test_reperform_postgres.py`.
- Needs: AG-38 and AG-09.
- Done when: for one logged action the route returns each fact with the logged result, today's result and one
  of three words: "same"; "changed since", with what changed and its date; or "changed by this action". The
  facts that an action itself changes are listed in one place, each with its reason: a bank line that was
  matched is no longer an open line. Nothing is written to the log or the ledger. A person sees only the
  actions of their own company.
- Measure: 20 shadow proposals all read "same" when nothing has changed; after one planted change to a
  supplier's default account, exactly the affected proposals show exactly that fact as changed.

**FE-16 · Re-perform on screen** (S, risk: low; frontend repository; **new, decided 22 December**; next)
- Goal and tier: a button on any agent action shows AG-40's answer. Moves no tier.
- Touches: the action detail of FE-01 and FE-02 in the agents feature folder, which the readiness check
  names.
- Needs: AG-40 and FE-02.
- Done when: "Check again" on an action shows the facts side by side; the words are "same", "changed since"
  with the date, and "changed by this action", and never "wrong"; loading and error states are designed; the
  keyboard reaches it.
- Measure: a browser test on one unchanged action and on one with a planted change.

**8. The autonomy dial.** The outcomes job already stores what the agent proposed and what the person then
did (AG-12). No product read for 3.6 publishes its rule. This makes the rule and its evidence a setting the
firm can see before it decides.

**AG-41 · Lane history for the autonomy dial** (S, risk: low; backend repository; **new, decided 22
December**; next; spike first)
- Goal and tier: before a lane is switched on or its limit is moved, the system can say what that setting
  would have done on the company's own stored history. It reads only. Moves no tier.
- Touches: new `services/agents/lane_history.py`; new `services/routes/agents/lane_history.py`, with its row
  in the role matrix file of that module; new `tests/integration/test_lane_history_postgres.py`.
- Needs: AG-12 and AG-16.
- Done when: for a lane and a limit the route returns, over the last N days of stored outcomes, the items the
  lane would have handled, their total, how many a person later changed, and the evidence kind, replay or
  live; fewer than a set number of items returns "not enough history yet" and no rate; it changes no setting.
- Measure: the figure equals a count by hand, at three limits on the three world companies.

**FE-17 · The autonomy dial** (M, risk: medium; frontend repository; **new, decided 22 December**; next)
- Goal and tier: the local admin sees that history at the moment of deciding. Moves no tier.
- Touches: the lane settings screen of FE-02 in the agents feature folder, which the readiness check names;
  new `src/features/common/agents/lane-history.tsx`.
- Needs: AG-41 and FE-02.
- Done when: when a local admin opens a lane's switch or moves its limit, the screen shows what that setting
  would have done, labelled "on this company's last N days" and with the evidence kind; "not enough history
  yet" replaces the figures when history is short; the wording never reads as a promise; an accountant sees
  the figures and cannot change the setting; FE-02's confirmation step is unchanged.
- Measure: a browser test at three limits against AG-41's counts.

**Confidence, spike and risk**

| Package | Confidence | Spike and pass bar | Main risk |
|---|---|---|---|
| DATA-08 | Medium | Save and load the read of three documents on local Postgres. Each shows "fully verified" with its regions, twice after a reset, with no model call during the load | The story drifts from the product. Keep it as one file with the UAT kit |
| FE-12 | **High** to measure. Medium to meet the page budget on free hosting after a sleep | Measure the six screens once and record the figures. A budget becomes a gate only where it is met | Figures from a test differ from what people get. Say which they are |
| FE-13 | **High** | Open the nine fields of one demo bill from a proposal. Nine of nine land on the right text | Positions slightly off on a poor scan. The outline is a guide, with the value beside it |
| LED-02, FE-14 | **High** for the first and the last check. Medium for the middle three | Write the five queries, read-only, against the three world companies. All hold, and each planted error turns one line | A difference on the first day that nobody can explain. Hence the third state |
| UAT-02 | **High** | The walk itself, twice in a row from a reset | Browser tests that fail at random. Keep one path |
| FE-15 | **High** to build | Add the keys to the Activity list behind a switch. Twenty items cleared without the mouse; no key fires in a field | Single-letter shortcuts fail an accessibility rule unless they can be switched off |
| AG-40, FE-16 | **High** for document facts. Medium for bank facts | Work the facts out again for 20 shadow proposals. All the same when nothing changed; one planted change shows as exactly one fact | People read "changed" as "wrong". The words are "changed since" and "changed by this action" |
| AG-41, FE-17 | **High** to build. Medium that a short history gives figures worth reading | Work the figure out for one lane at three limits. It equals a count by hand | It reads as a promise about the future. The label names the days it covers |

**The order, and what it costs**

| When | Package | For | Size |
|---|---|---|---|
| Before UAT | AG-38, then AG-39 | The gap | M, S |
| Before UAT | SEC-12 | The injection scan | S |
| Before UAT | FE-12 | Idea 2 | S |
| Before UAT | DATA-08 | Idea 1 | M |
| Before UAT | FE-13 | Idea 3 | S |
| Before UAT | LED-02, then FE-14 | Idea 4 | S, S |
| Before UAT | UAT-02 | Idea 5 | S |
| After UAT | FE-15 | Idea 6 | M |
| After UAT | AG-40, then FE-16 | Idea 7 | S, S |
| Once lanes have run | AG-41, then FE-17 | Idea 8 | S, M |

- **By the plan's sizes** that is about 13 working days before UAT and about 9 after it. The figure is the
  sizes added up. It is not a simulation.
- **The backend packages took free slots,** or go second in a slot (9.10). AG-38 is the earliest of them,
  because every lane waits for it.
- **The frontend builder is on the longest chain** (9.10). FE-12, FE-13, FE-14 and UAT-02 add about four
  working days to its column, so the build before UAT is likely to grow by a few days.
- **After the plan moves to a smaller subscription** on 23 December, usage is the limit. How much usage one
  package takes was not measured. One package at a time, the smallest first, is the safe way to find out.

**What use in production adds beside these.** The ideas make the product stand out. Other work makes it safe
for real books, and most of it is already in this plan and open:

- a host approved for real data (10.2). The staging host is not built yet, and it is for demo data only;
- the backup store, and a restore that has been tried once on that host (OPS-03 did the drill locally);
- the error tracker, once staging exists;
- SEC-08 to SEC-11, held until after the core slice;
- the Super Admin design, held, with the thirty routes that RBAC-01's spec lists;
- the steps on hosted services that the merged specs leave for Jonathan.

**Also decided on 22 December: UI-10 and UI-11 are built before UAT.** Jonathan had said of the screens: "i
think our stuff isnt looking premium and professional and user friendly yet". The planner found that the
seven UI packages merged by then are all groundwork, and that the lists and the bank screens, which people
open most, were to be redesigned after UAT. Asked "Build the list and bank screen redesigns (UI-10, UI-11)
before UAT, about 6 more days?", he answered: "Yes, before UAT".

- **UI-10 follows FE-02 in round 15, and UI-11 follows FE-13 in round 16** (9.10). The agent screens of
  FE-02 keep their place, because the lanes need them.
- **Twelve UI packages are now built before UAT, and five after it.** Their text stays in the UI page,
  whose sections 7 and 8 show the change.
- **It costs about 6 rough working days on builder 4's column,** which is the longest. On 22 December that
  column had about 26 days of open work before UAT, and it has about 32 with these two. The backend
  columns had about 19, 12 and 20. So UAT is likely to move by about six days.
- **The order inside builder 4's column is the coordinator's to change.** No backend package waits for a
  frontend one, so that order does not change the day UAT can start.
- **UI-10 is built with CSS motion only.** The decision of 17 December against an animation library before
  UAT stands (the UI page, 6.7).

**Decided last on 22 December: three rules for the look.** The planner had put them to Jonathan with the
move above. Asked "Also approve the look sign-off, screen briefs and top-bar fix?", he answered: "Yes, all
three".

1. **A look sign-off on every screen package.** A screen package is a UI package from UI-08 on, or a
   frontend package that adds a screen or changes how one looks. Its pull request carries before-and-after
   pictures of its reference screens. The reviewer checks them against the ten checks of the planner
   playbook (its 7.5), and Jonathan approves the look before the merge. The package's own tests stay. The
   sign-off is added to them, because a test of structure cannot see whether a screen looks finished.
2. **A screen brief before each of UI-08 to UI-16 is built.** The planner writes it from the template in the
   planner playbook (its section 10) when the package is next, with a reference picture. The readiness
   check reads it beside the package's row in the UI page. A brief adds detail and does not change what the
   package is for. If it would, it goes to Jonathan first.
3. **FIX-03 mends the top bar.** The baseline picture of the documents list at 1440 pixels shows the
   breadcrumb cut short and running into the search box, and the user's name wrapped over three lines. Both
   are in the merged shell, and no package owned them.

**FIX-03 · Top bar: the breadcrumb and the user's name** (S, risk: low; frontend repository; **new, decided
22 December**; with the core)
- Goal and tier: the top bar reads cleanly on every screen. Moves no tier.
- Touches: `src/components/common/layout/app-shell.tsx` and `src/styles/navigation.css` (both after UI-06);
  the baseline pictures of UI-01 that show the top bar. The readiness check confirms the style file.
- Needs: UI-06.
- Done when: at both baseline widths, 1440 and 375 pixels, in light and dark, the breadcrumb never runs
  under or into the search box, and shortens with an ellipsis instead, with the full path given to a screen
  reader and on hover or focus; the user's name stays on one line and shortens the same way, with the full
  name in the account menu; nothing else in the shell moves; the baseline pictures change in the same pull
  request, and it carries the before-and-after pictures of rule 1.
- Measure: a browser test with a five-level path and a forty-character name, at both widths.

FIX-03 is third in builder 4's slot of round 13, so it is merged before the screen packages of round 14
start (9.10). It adds one rough working day to that column: about 33 days of open work before UAT.

**Decided on 22 December: how an agent posts.** The rulebook has said since 16 December that at tier 2 "the
agent posts, a person checks afterwards" (4.1). The code does not allow it yet. `_make_ready` in
`services/routes/erp/documents.py` posts a money document only for a local admin, or for an accountant with
bank evidence, so an agent is refused with a 403. Two merged specs left the point open (AG-05 and AG-07).
The planner asked Jonathan: "May an agent post as its own user in a lane a local admin switched on?". He
answered: "think of user friendly and logical way, if u think yes why not". So he left the judgment to the
planner. The planner's answer is yes, and the rule below is the planner's, under his word.

**Why yes (Verified in the code on `features` at `6a6159d`)**

- **It is what 4.1 already says,** and its last line: "The agent is its own user in the audit trail, so
  segregation of duties stays real."
- **The record of authority already exists.** Every agent action is logged with its tier, its lane, the
  lane's owner, the policy version and the plan hash, in a chain of hashes (`services/agents/ledger.py`).
  The policy store counts a lane's owner only while that person is an active local admin.
- **The other ways are worse.** Posting in the local admin's name would put a person's name on an entry they
  never saw. Never posting would keep every lane at tier 3, against 4.1. A service account outside the
  roles would hide which agent acted.
- **An agent cannot reach the route from outside.** An agent is a `users` row with no password and no
  authenticator. Only the runner calls an action, in the same process.

**The rule**

1. **The agent posts as itself.** The journal and the document's history name the agent that posted.
2. **Only on a logged decision.** The posting code accepts an agent only while the runner is carrying out
   an action that the log holds as live, tier 2, in a lane whose owner is an active local admin today. The
   posting code reads that logged action itself. No argument of the action and no text from a model can
   supply the authority.
3. **One action, one subject.** The authority covers the document of that action and nothing else in the
   same run.
4. **Everything else is refused as today:** tier 3, shadow, "never", no lane, an owner who has left, a
   stop, a pause or a hold.
5. **The list of 4.1 is untouched.** Nothing on "Never without a person approving first" becomes possible.
   An agent still cannot approve its own work, own a lane, or reverse an approved entry.
6. **A person can read it in plain words.** The document's history says who posted and under whose lane,
   for example "Posted by the Bank agent under the lane for confirmed payments, owned by Farid Ismail,
   policy version 7". A mistake is still fixed by a person, with a reversing entry.

**AG-42 · An agent posts only inside a live tier 2 lane** (S, risk: high; backend repository; **new,
decided 22 December**; with the core)
- Goal and tier: the posting code follows the rule above. It moves no tier. It lets tier 2 work as 4.1
  describes it.
- Touches: `services/routes/erp/documents.py` (`_make_ready` only, after LED-01);
  `services/agents/runner.py` (how the posting code learns which logged action is being carried out, after
  AG-38); new `tests/integration/test_agent_posting_postgres.py`. The readiness check settles how the
  logged action reaches the posting code.
- Needs: AG-38, LED-01, AG-06 and AG-07.
- Comes before: the first lanes that post, which are the bill lane of AG-16 and the payment lane of AG-26.
- Done when:
  - an agent that calls the posting code outside an action the runner is carrying out gets today's 403,
    and nothing is written;
  - inside an action logged as live and tier 2, in a lane whose owner is an active local admin, the post
    succeeds, and the journal and the document's history carry the agent as the one who posted;
  - inside an action logged as tier 3, shadow or "never", or in a lane whose owner is no longer an active
    local admin, the post is refused in the same way;
  - a second document in the same run, with no logged action of its own, is refused;
  - an action whose arguments claim an authority is refused, because the posting code reads the log;
  - the document's history says in words who posted and under whose lane;
  - a stop, a pause or a hold refuses the post, as AG-38 refuses any action;
  - a person's posting is unchanged, and every posting test that exists passes untouched.
- Measure: one test for each line above; the scenario set still passes 89 of 89 and the attack set still
  shows 0 successes, both unchanged.

AG-42 is third in builder 3's slot of round 13, after AG-39 (9.10). So it is merged before AG-16 and AG-26
start in round 14, and neither of them has to edit the posting code. It adds one rough working day.

**Decided on 22 December: strict rounds, in the grid's order.** Two answers from Jonathan, both typed in the
planner session.

- To a rule the coordinator suggested, to start small, low-risk packages first when usage is high: "no do
  according to the rounds palnning to prevent missing infromantion". So no package is pulled forward or
  held back for its size or its risk.
- To "Must a whole round be merged before the next round starts?": "Yes, strict rounds". So a whole round is
  merged, backed up and deployed before the next begins. A builder that finishes early waits for the round.
- **What it changes.** The figures of 17 December in 9.10 assumed that a builder starts a package as soon as
  what it waits for is merged, and that a free builder may take a later round's package early. Across
  rounds that no longer applies.
- **What it costs.** By the rough sizes, rounds 13 to 18 take about 38 working days this way, against about
  33 if a free builder moved on. Both are sums and neither was simulated.
- **Beside the rounds.** The coordinator reported that AG-38, the spikes SPK-01 and SPK-04 and the docs sync
  ran beside round 13, after round 12 had been merged and deployed.

**Limits of this part**

- The file lists of AG-38 and AG-39 come from follow-up notes in merged specs and from searches of the code.
  The frontend file names of FE-13, FE-15, FE-16 and FE-17 depend on screens that FE-02 and FE-06 have not
  built yet. Each readiness check settles them.
- The rounds were placed by hand and checked by the plan's script. The days before UAT were not simulated
  again.
- The tally strip and the keyboard package rest on the planner's reasoning. No outside source was opened for
  either.
- Counts of packages in sections 4, 13 and 14 are records of 17 December and were left as they were.

---

## 10. Working assumptions and open questions

Rewritten in revision 3. Mr Pai gave no specific scope, and Jonathan answers SAIC's questions for now (4.6
point 7). So the questions revision 2 held for SAIC are now the team's working assumptions. Builders build to
these. Only the short list in 10.2 still needs SAIC, and no package in the core slice waits for it.

Updated on approval: Jonathan's answers of 16 December are in 4.9, 10.2 now gives a working assumption for
each point, and 10.3 lists the few actions left for him.

### 10.1 Working assumptions (were questions for SAIC)

| # | The question in revision 2 | Working assumption | Where it is built |
|---|---|---|---|
| 1 | On top of the client's accounting software, or replace it? | Both: our own ledger, plus a one-way file export (4.8) | INT-01; INT-02 on hold |
| 2 | What are the limits, and who sets them? | They are settings with demo defaults: RM 1,000 an item, RM 100 for small items, 1 in 10 checked (4.7). The platform admin edits the ceilings; each company's local admin confirms its own figures | AG-05 |
| 3 | Is one approver enough for a clean document? | Yes by default. A company can switch on "two people above RM X" (4.8) | AG-28, AG-05 |
| 4 | May the first reminder be sent automatically? | Yes. It is built, and it goes live last. It is a fixed approved template in English and Malay with only the details filled in, written by the team from the existing ones and sent through the existing Brevo sender (decided, 4.9). The wording and the sender address are settings | AG-31, MAIL-01 |
| 5 | Which account are cash receipts paid from? | A company setting. The world's companies set it in the seed: petty cash for most, a director's account for one | AG-30, DATA-02 |
| 6 | Who owns the production host? | SAIC, at handover (decided, relayed). The team hands over the Docker image, a deployment guide and the seed data. Until then the live demo stays on Render and staging is the Katana or Oracle (6.1); synthetic data only | OPS-01, DATA-05 |
| 7 | May real documents go to a model or mail provider abroad? | It does not arise: only synthetic data is used, so a model service abroad is fine for now, and the local-model path is kept ready (decided, relayed). It must be answered before any real data is used | 10.2 |
| 8 | Who reviews the daily batch, and is a 2-day lapse acceptable? | An accountant or a local admin of the company. 2 working days, as a setting (4.7) | AG-17 |
| 9 | What evidence before a lane is switched on? | 95% agreement over 50 decided items and no would-be-automatic error; 100 items for small receipts. Demo and UAT companies may use replay evidence, labelled as such | AG-12, AG-13, UAT-01 |
| 10 | Which steps take accountants the most time? | Ranked from published studies (3.11): typing and coding first, bank reconciliation second. SAIC's own experience would replace this | Section 3.11 |
| 11 | Does "agentic AI" imply a named platform or standard? | No. The runtime is our own (4.3), and the action registry can take an MCP adapter later | AG-04 |
| 12 | Are payments, tax, e-Invoice submission and payroll out of scope? | Yes, with one amendment. **Decided (relayed), 17 December:** reading received e-invoices (N7) is in scope, because it submits nothing. Sending them (N8) is not wanted for now: it needs a paid certificate. Submitting, cancelling or rejecting an e-invoice is on the "never without a person" list (4.1) | INT-01; EINV-01 to EINV-03, in principle; EINV-04 held |
| 13 | How do documents arrive? | By upload, and by email to a company's intake address: from the company's own staff by default, and from known suppliers when a local admin allows it (decided 16 December; 5.15) | MAIL-02, MAIL-03 |

### 10.2 To confirm with SAIC

SAIC has not answered yet. **Decided (relayed), 16 December:** until it does, the team works to the
assumption beside each point. None of these blocks a package.

| # | To confirm with SAIC | Working assumption until then |
|---|---|---|
| 1 | Which accounting product its clients use most: SQL Account, AutoCount, QNE, Bukku or another | The export order researched in 4.8: AutoCount, SQL Account, Bukku, then QNE. INT-02 stays on hold |
| 2 | Before any real client data: where records may be hosted, and whether documents may go to a model service abroad (3.5) | Synthetic data only. So a model service abroad is fine for now, and the local-model path is kept ready (6.3) |
| 3 | Who at SAIC runs UAT, and an email address each tester can read | SAIC runs UAT itself. The team delivers the system UAT-ready (UAT-01), and testers are added to the roster as they are named |
| 4 | Whether it wants different limits or receipt types (4.7), or different reminder wording | Our defaults and our template. All are settings, so an answer changes values and not code |
| 5 | Who owns the production host and account | SAIC owns production at handover. The team hands over the Docker image, a deployment guide and the seed data |

**Decided by Jonathan (relayed), 17 December: six points the team designs itself.** Rows 6 to 8 of this table were
questions for SAIC, and 14.9 held three more. Jonathan answered them himself. His words, as the coordinator session
reported them: "we will hold teh super admin fro now, so ask me adn we will design the whole system". The email of
questions to SAIC is not sent. Rows 1 to 5 above still wait for SAIC.

| # | Point | Decided by Jonathan (relayed) | What it changes |
|---|---|---|---|
| 1 | Who holds the Super Admin role | The student team holds it during development and UAT. It is looked at again at hand-over to SAIC. The three duties stay named apart (operations, support and security, AI release), and the team holds all three for now | 15.8. Decision 6 of 15.11 stands and is looked at again at hand-over |
| 2 | The main user | Both kinds, firm first. One accountant working across many client companies is the main use, and a single company still works. Firm mode moves ahead of the "next" group once SPK-05 has sized it | FIRM-01, FIRM-02 and FE-09 are approved in principle and placed first after the core (9.10) |
| 3 | Auditors | Yes: a viewer, read-only, with an end date | RBAC-06 moves from later to next (15.9, 9.10) |
| 4 | MyInvois credentials | Design it: encrypted storage, entered by a local admin only. Only LHDN's pre-production system and synthetic data are used until a real host is approved. SPK-02 still waits for Jonathan's registration on that portal | EINV-02 (14.8) |
| 5 | Fine-tuning a model (N10, level 4) | On synthetic documents only, as an experiment, for example on the Katana. Never on real client data | Not packaged (14.7) |
| 6 | Real samples | None from SAIC. The forecast, statement and handwriting tests use the synthetic world, and the team handwrites the bills for SPK-03. Every result says it is synthetic | SPK-03, SPK-04, REC-01 (14.6) |

**What follows from point 2.** This is the planner's reading, not Jonathan's words.

- AG-33 moves from the stretch to next, because FIRM-02 needs it. FE-09 no longer waits for CAP-01.
- The role matrix (15.5) and RBAC-05 were written for one company per person. FIRM-01 extends them, and SPK-05's page
  says how.
- FIRM-01 changes the sign-in dependency, so the planner would not merge it while UAT is running.

**Decided (relayed), late on 17 December (4.11):** the design of the Super Admin system as a whole stays held until
Jonathan designs it with the team. This restates point 1 and changes no package.

### 10.3 Jonathan's answers, and what is left for him to do

**Answered (relayed), 16 December.** The five questions of revision 3 are answered in 4.9. No question is
open.

What remains is a short list of actions that only he, or a teammate who holds the account, can take. None
blocks wave 0.

| # | Action | Needed for, or status |
|---|---|---|
| 1 | Confirm the value of `AI_ASSIST` in the Render dashboard | **Done, 16 December (relayed):** it is on |
| 2 | Retry the Oracle sign-up once, with the checklist in 6.1, choosing Singapore (Singapore) as the home region | OPS-01's choice of staging host |
| 3 | Groq (6.2). **Done (relayed):** the four other members are invited into Jonathan's existing organisation as Developers. Still to do: rename it for the team; create the "hosted" and "dev" projects; set the dev project's limit; put the hosted project's key on Render | Before UAT |
| 4 | Send one test email to a student plus-address and see whether it arrives | **Done, 16 December (relayed):** student and personal inboxes both work with plus-addresses |
| 5 | Create one dedicated Gmail account for email intake, with 2-Step Verification and an app password | MAIL-03 going live on a host |
| 6 | Read 5.15 and the four packages marked "new after approval" | **Done, 16 December (relayed):** 5.15 is approved, with the intake mode added |
| 7 | Hand the coordinator the team's email list, for the world roster. It stays out of the repository | DATA-05's roster |
| 8 | Read section 12 and decide on the proposed packages, starting with the sign-in weakness in 12.2 | **Done, 17 December (relayed):** the eight core proposals are approved (4.10). SEC-08 to SEC-11 were held later that day, until after the core slice (4.11). Still to decide: the seven wording changes in 12.6 |
| 9 | Approve a deploy once SEC-01 is merged, and set the new seed-encryption secret on the host | The sign-in fix reaches the hosted backend only through a deploy, which is manual |
| 10 | Read section 13 and decide on the seven points listed at the end of 13.7 | **Done, 17 December (relayed):** all nine packages are approved, SEC-03 is deployed only with FIX-01, the planner's reading on `/api/users` is adopted, and the reset-code fix goes into SEC-01 (13.7). The other points were answered later that day (4.11) |
| 11 | Read section 14 and decide on the eleven points in 14.9 | **Done, 17 December (relayed):** all eleven are decided (14.9, 10.2). Left for Jonathan: to register on LHDN's pre-production portal, so that SPK-02 can start; and a day for the team to handwrite the bills for SPK-03 |
| 12 | Read section 15 and decide on its ten points | **Done, 17 December (relayed):** all ten accepted (15.11). FIX-01 has been decided since (13.7). The three small additions of 15.9 and 15.11 were accepted later that day (4.11) |
| 13 | Read `agentic_ui_ux_design.md` and decide on its eleven points | **Done, 17 December (relayed):** all accepted (4.11). To confirm with SAIC's accountants at UAT: brackets for negatives in statements, reports and exports |
| 14 | Create a private store on a free tier for the backups, and set its secret | OPS-03's nightly job. The coordinator brings two or three options when OPS-03 is close (4.11) |
| 15 | Choose the error tracker once a staging host exists | OBS-01's tracker step, which waits for it (4.11) |

---

## 11. Risks

| Risk | What limits it |
|---|---|
| A wrong automatic posting | The facts checked first; the limit and caps; the daily batch; the spot check; reversal; automatic step-down |
| The one approver waves clean documents through | The page and the journal sit beside the button; approval time and approve-without-opening are measured; the 1-in-20 check sends some to an accountant first; a company can set an amount above which two people are needed, or switch the lane off |
| The wider bank rule pairs a payment with the wrong bill | The amount must be unique on both sides; a match is a status change with undo; the lane has its own evidence; payments recorded from its matches are always in the batch while it is new; an undone match stops those payments |
| A reminder goes to a customer who has paid or is in dispute | Fresh bank data and no unmatched money in; no promise or dispute note; first stage only; an approved template; caps; one wrong reminder pauses the lane; the lane goes live last. Another product has had this failure `[91]` |
| A receipt is counted twice, once from the scan and once from the bank statement | The bank-line check; the duplicate checks; the small limit; a 1-in-3 sample at the start |
| A regular bill with a wrong amount posts | Every value is still checked against the page; the 10% band; the amount limit |
| The sampled batch misses an error | The risk rules pick the unusual items; a flag puts the lane on full review; totals are shown again at sign-off; reversal stays possible until the period closes; 5.10 says what a sample can show |
| Automatic emails use up the mail allowance and block sign-in codes | A cap per company and across the platform (6.2) |
| Text in a document steers the agent | The reading step has no tools; values must be on the page; code decides the action; no model wording is sent out |
| People stop really checking | Source shown beside the summary; review measures; the lapse pause; fewer and riskier items to check |
| The model changes underneath us | Fingerprint check returns the lane to shadow |
| Agent users leak into people lists or can sign in | AG-03's tests on every user listing and on sign-in |
| Extracting inner functions breaks review or bank routes | AG-06 and AG-07 change no behaviour and must pass the existing integration tests unchanged |
| Agreement looks high only because agent and person use the same default account | Agreement is judged on the whole outcome (no field edited, approved, same journal), and coverage is reported beside it |
| The shadow sample is too small to mean much | Thresholds state a minimum count; the note in 5.9 says what 50 items do and do not show |
| The free staging server is reclaimed or the account is closed | Rebuildable from the repository; demo data only; Render stays the live host |
| Client data leaves Malaysia without a legal basis | Demo data only until SAIC decides; masking stays; one model client and one mail sender are the only ways out |
| We compete on features we lack | 3.8: connect to software that has e-Invoice, SST and payroll; sell the supervised agents |
| Synthetic documents flatter the agents, because we generate them ourselves | Degraded styles and several layout families (DATA-03); the public hold-out stays the baseline for reading; replay evidence is labelled as replay; a real company needs live evidence (5.14) |
| Retrieval shows one company another company's data | The company comes from the session; every passage carries its company; the public library is kept apart; a test proves it (RAG-03) |
| Text in a retrieved document steers the model | Retrieved text is shown as data; a value must still be on the page; the Investigator is read-only; retrieval never changes a tier (5.13) |
| A look-alike supplier name is matched to a real supplier | A near match only proposes a link; `supplier_known` needs a link a person made (RAG-01) |
| The guidance library goes stale, or stores what it may not | Version and date on every passage; MPERS text is not stored; short quotes with citations; `docs/LIBRARY_SOURCES.md` records each source's terms (RAG-04) |
| The AI box is off, or its tunnel is left open | The provider chain moves on after a short timeout; Ollama listens only on the laptop; a key check sits in front of it; the tunnel runs only during a session; synthetic data only (6.3) |
| The free model plan's 100 requests a day runs out during UAT | History is seeded without model calls; the rule reader is the fallback; email intake is capped per day; pay-as-you-go with a hard cap of about USD 5 only with Jonathan's yes at the time (6.2) |
| Several members' keys are pooled, against Groq's terms | One organisation's key per hosted service; no key rotation in code (6.2) |
| Members' testing uses up the hosted application's daily model allowance | A "dev" project with a lower limit; heavy personal testing in members' own organisations. Every Developer can change a project's limit, so this guards against accidents only (6.2) |
| The Oracle account never opens | One more attempt, then it is dropped; the Katana with Docker and Render cover staging and the demo (6.1) |
| A reminder reaches a stranger | Every synthetic customer and supplier address is a plus-address on a team-owned inbox (5.14); capture mode, reserved-domain refusal and an allow-list (MAIL-01), merged before the reminder lane |
| An email with a faked sender puts a false bill in the books | Staff only by default, so no outside sender is accepted until a local admin allows known suppliers; the mail service's own sender checks; the address must be on file; anything else is held for a person; after filing every existing control applies, and emailed items are always in the batch while a lane is new (5.15) |
| Strangers flood a company's intake address | A random code in each address that can be replaced; daily caps; an unknown sender is held and never read by a model (5.15) |
| The intake mailbox's password leaks | A dedicated mailbox that holds only test mail; the secret lives in the host's environment; the system only reads (5.15) |
| The staging laptop is off when someone needs it | It is on only during sessions, by decision; Render is always on; nothing in the core slice needs staging to be up (6.1) |
| The security packages slow the agent work | Builder 1 does the two small `main.py` packages while SEC-01 is built, so AG-03 starts about two small packages later; the order has 17 rounds where it had 14 (9.9) |
| SEC-03 closes the Super Admin's screens before the frontend can open a support session (13.3) | SEC-03's readiness check lists the screens that change; FIX-01 (decided, 13.7) reaches Vercel before the backend deploy that carries SEC-03; that deploy is manual and needs Jonathan's approval |
| The north star outgrows the team: 32 more packages (section 14) | **Decided (relayed), 17 December:** ten are approved, 19 are approved in principle and built only when a spike or a first test confirms each, and three are held (14.9). The core slice grew by five, and the work before UAT by about 30 working days (9.10) |
| AccordAI holds a company's MyInvois credentials, which can also submit and cancel (N7) | The client has read calls only; one encrypted secret per company, never logged; "submitting, cancelling or rejecting an e-invoice" is on the "never without a person" list (4.1); only LHDN's pre-production system and synthetic data until a real host is approved (10.2) |
| A handwritten amount is "corrected" by the model (N9) | An amount is never tidied; two readings must agree; a handwritten page is tier 3 by rule; SPK-03 plants adding mistakes and requires all of them reported as written |
| Scope grows: 115 decided packages, and 19 more in principle | The core slice of 56 comes first (9.7); each lane is its own small package and off by default; anything not built simply stays at tier 3 |

A security review against the OWASP lists was added on 17 December (section 12). Its five largest risks
are in 12.1. Eight packages that limit them were approved the same day and are in the core slice (4.10).

---

## 12. Security review: the OWASP lists and attacks that use AI

**Added 17 December 2026.** Jonathan asked for this through the coordinator session, in his words "do
research on recent owasp top 10 and ai uses for the attacks in nowadays on cybersecurity". The section was
written as research and proposals, and it changed no agreed decision.

**Decision, 17 December (relayed; 4.10).** Jonathan approved the eight core proposals: GOV-01 and SEC-01 to
SEC-07. They are now packages in 9.1 and 9.3 and part of the core slice. SEC-08 to SEC-11 were held later that day,
until after the core slice (4.11). Still marked **Proposed, awaiting approval**: the seven wording changes to agreed
packages (12.6).

**How it was made.** Six research agents read primary sources on 16 and 17 December and saved the pages.
One of them audited the backend at `origin/features` commit `6b9d108` and the frontend at its
`origin/features` commit `d2c4c47`. The frontend copy was a local clone that was not fetched, so it may be
behind. The planner then checked the points the section leans on: the edition and item names of the three
lists, four quoted sentences from vendor reports, and the sign-in weakness in 12.2, which it re-read in the
code. The full notes are files `agentic-research-7` to `agentic-research-12` in the shared notes folder.

**Three labels are used.** "Verified" means read in the code or on the cited page. "Proposed" is the
planner's recommendation. "Not established" means it was looked for and not found.

### 12.1 The short version

**The five largest risks for AccordAI**

1. **A changed bank account on a bill is approved, and somebody pays the fraudster.** This is the commonest
   way finance teams lose money (12.5), and OWASP uses it as its own example of an agent misleading a
   person. Today Fraud Shield notices a changed account but only advises: approval is not held, and nobody
   is asked to confirm the change by phone. The agreed plan keeps such a bill out of every lane, but a
   person can still approve it on the document alone.
2. **A stolen admin password is enough to take over the account.** The "lost authenticator" route hands a
   new authenticator to anyone who knows the password, so the second factor adds nothing (verified, 12.2).
   An admin can post, and in this plan an admin is the person who switches a lane on.
3. **A poisoned package or AI tool gets into our build.** Dependencies are not locked or scanned. In 2026 a
   widely used AI library was compromised twice, and attackers now plant files in the folders that coding
   assistants read (12.5).
4. **Text hidden in a document, an email or a retrieved passage steers a model.** The design holds up well
   here, because the reader has no tools and code decides. The weak points are small: the marker that
   fences document text can be faked, detection is an English-only pattern list, and no test repeats an
   attack many times.
5. **Something goes wrong and no one is told.** Failed sign-ins and refused requests are not logged, the
   audit log can still be edited until AG-01 is built, and nothing alerts a person.

Two more are worth knowing. Receipts made with image tools now look genuine, and no reliable detector
exists (12.5). And a team member could paste client data into a personal AI tool, which the university's
rules and the PDPA both restrict (12.7).

**The five changes recommended** (all five were approved on 17 December; 4.10)

1. **Hold a bill whose bank details changed until a person records a call-back** to a number already on
   file (SEC-06).
2. **Fix sign-in and authenticator recovery before any lane goes live** (SEC-01).
3. **Lock and scan dependencies, and pin the build** (SEC-02).
4. **Add an attack set to the agent tests**, with each attack repeated 25 times (SEC-07).
5. **Log security events and alert a person** (SEC-05), with the rules written down in one policy (GOV-01).

### 12.2 OWASP Top 10 for web applications, 2025 edition

**Verified `[166]`.** The 2025 edition is final and is the latest. OWASP describes the change from 2021 as
"two new categories and one consolidation". The column "Today" is the audit's verdict on the code at
`6b9d108`. A control counted only when its code was seen.

| 2025 item | Change since 2021 | Today | What holds, and the gaps (file and line) | In the plan, or the fix (status in 12.6) |
|---|---|---|---|---|
| A01 Broken Access Control | Still first. Now includes server-side request forgery, which was A10 in 2021 | Partly | Holds: all 304 routes were mapped, and every non-public one calls the session check; the company comes from the session; non-GET requests need a custom header and an allowed origin. Gaps: no row-level security in the database, so isolation depends on every query adding the company; a Super Admin with no support session can list every company's exceptions, audit log, AI audit, processing jobs and users (`services/routes/validation/routes.py:6-22`, `services/routes/workspace/routes.py:143-183`, `services/routes/queue/routes.py:5-75`, `services/routes/admin/routes.py:134-138`) | Fix: SEC-03 now, SEC-10 later |
| A02 Security Misconfiguration | Up from fifth | Partly | Holds: security headers, a generic error for failures, an allow-list for origins. Gaps: the API's `/docs`, `/redoc` and `/openapi.json` are public (`main.py:184-189`); `render.yaml` sets `UPLOAD_MALWARE_SCAN: "off"`; 14 places pass raw exception text to the client; the frontend's content security policy is report-only and allows `unsafe-inline` and `unsafe-eval` (`next.config.mjs:30-33`) | Fix: SEC-04; SEC-11 later for the frontend |
| A03 Software Supply Chain Failures | New. It widens 2021's "Vulnerable and Outdated Components" to the whole build chain | Not covered | Version ranges with no lock file or hashes; no dependency or secret scanning; build actions pinned by tag and the base image not by digest; the pipeline runs two test files (`.github/workflows/ci-cd.yml:74-78`); OCR model weights are not hash-checked | Fix: SEC-02 |
| A04 Cryptographic Failures | Down from second | Partly | Holds: Argon2id for passwords, 15-minute signed tokens, hashed session tokens. Gaps: one secret signs tokens and also derives the key that encrypts authenticator seeds (`security/authentication.py:61`); the code does not insist on an encrypted database connection; full OCR text is written to local disk unencrypted | Fix: SEC-01 (separate key), SEC-04 |
| A05 Injection | Down from third. OWASP sends prompt injection to the LLM list | Covered, minor gaps | Holds: SQL is parameterised; the 125 statements built with f-strings splice only constants or allow-listed names; one subprocess call, with no shell. Gap: one CSV export does not strip leading spaces before its formula check (`services/routes/reporting/routes.py:102-105`) | Fix: SEC-04 |
| A06 Insecure Design | Down from fourth | Partly | Holds: a second person approves scanned documents, periods lock, the ledger is append-only. Gaps: a local admin can create and post a bill or invoice made in the ERP screens alone (`services/routes/erp/documents.py:640,879-881`); the rule against approving your own work is in the API only; the `approval_limit_amount` column is never read; no threat model exists | In the plan: limits and the two-person amount (4.7, 5.5). Fix: the threat model in GOV-01 |
| A07 Authentication Failures | Renamed from "Identification and Authentication Failures" | Partly | Holds: a second factor for every role; sessions held on the server and revocable. Gaps: see "The sign-in weakness" below; limits are per email only, with no per-address limit or lockout; a used one-time code works again inside its window (`security/authentication.py:75-77`); backup codes are generated but never accepted; the session-timeout setting is saved but not applied | Fix: SEC-01 |
| A08 Software or Data Integrity Failures | "and" became "or" | Partly | Holds: no unsafe deserialisation; file hashes kept; ledger tables append-only. Gaps: `audit_logs` can be updated or deleted; migrations are tracked by name with no checksum; the pipeline calls the deploy hook on a push if the secret is set (`.github/workflows/ci-cd.yml:80-98`). Whether that secret is set is not established; deploys are manual today as far as the team knows | In the plan: AG-01 and the hash-chained log (5.10). Fix: SEC-02 |
| A09 Security Logging and Alerting Failures | "Monitoring" became "Alerting". OWASP: "Great logging with no alerting is of minimal value in identifying security incidents." | Not covered | Holds: admin and AI actions are audited. Gaps: sign-in success and failure, wrong codes, refused requests, company suspension and authenticator resets are not logged; nothing alerts a person | In the plan: the agent log and incident list (5.10, AG-22). Fix: SEC-01 (sign-in events), SEC-05 |
| A10 Mishandling of Exceptional Conditions | New. It covers failing open; OWASP's advice is "Always fail closed" | Partly | Holds: a global handler, roll-back on error, and a failed AI read falls back to a person. Gaps: with the scanner in `clamd` mode a scanner error lets the upload through (`security/upload_guard.py:73-78`); `AI_INJECTION_GUARD=off` empties the findings and the read proceeds; no cap on request size before the handler; no database statement timeout | In the plan: deny by default for agents (5.11). Fix: SEC-04 |

**The sign-in weakness (verified by the planner in the code).** `POST /api/auth/recover-authenticator`
(`services/routes/security/routes.py:92-108`) accepts an email and password for a privileged account and
returns a fresh authenticator secret. The verify step then stores that secret as the account's
authenticator (`:162-169`). So a person who has only the password can enrol their own authenticator. The
route has no rate limit and writes no audit row. The same file already has a safer path, in which a Super
Admin approves a recovery request (`:318-357`); the password-only route goes around it. SEC-01 closes it
and is in round 1 (4.10, 9.9).

This matters more once agents exist. A local admin's rights are the upper bound of an agent's rights
(5.11), and a local admin switches lanes on. The second factor is what protects that switch.

### 12.3 OWASP Top 10 for LLM Applications

**Verified `[167]`.** The coordinator's brief named the 2025 list. A newer edition exists: OWASP published
the **2026 list on 4 August 2026**. The table uses the 2026 order and gives the 2025 number beside it,
since the plan's earlier citations `[23][136]` use 2025 numbers. Two things changed in 2026. "System Prompt
Leakage" became "Hidden Context Exposure". And where the model itself acts, OWASP now sends the reader to
the agentic list (12.4).

| 2026 item (2025 number) | Today | What holds, and the gaps | In the agentic plan | Fix (status in 12.6) |
|---|---|---|---|---|
| LLM01 Prompt Injection (LLM01) | Partly | Holds: system and user roles, a fenced data block, a sanitiser and a pattern scan that withholds the prefill. What really limits harm is elsewhere: each value must be found on the page, the output shape is closed, and a person reviews. Gaps: the end-of-data marker is a fixed string that the sanitiser does not strip, so a document can fake it (`services/extraction/lite/structure.py:161`); the scan is English patterns only | The reader has no tools; code decides; the email body never reaches a model; retrieved text is data (5.11, 5.13, 5.15) | SEC-07 |
| LLM02 Sensitive Information Disclosure (LLM02) | Partly | Holds: emails, phone numbers, NRIC, card and account numbers are masked before the provider; Ask is tied to the session's company. Gaps: business names, addresses, registration and tax numbers, amounts and personal names on receipts still go to Groq; the code sets no retention option | Demo data only until SAIC decides; one model client is the only way out (4.6) | GOV-01 (zero data retention; transfer record) |
| LLM03 Excessive Agency (LLM06) | Covered today | Ask's tools are an allow-list, run in read-only transactions and take no company argument. No model output posts, approves or sends | This is where the plan adds risk on purpose. See 12.4 | See 12.4 |
| LLM04 Supply Chain (LLM03) | Partly | Holds: an allow-list of provider hosts, no redirects, the address from the environment only. Gaps: model names are aliases, so the provider can change the weights behind one; OCR weights are not hash-checked; the `custom` provider has no host list | AG-23 records a model fingerprint and returns a lane to shadow on a change | SEC-02 |
| LLM05 Data and Model Poisoning (LLM04) | Covered, minor gaps | Supplier memory is per company and is learnt only from a record a person corrected and another approved. Gaps: one approval creates a rule; a later approval silently points an existing name at a different supplier (`security/supplier_memory.py:28-36`) | AG-18 keeps memory learning from people only; levels count only bills people approved | A change to AG-18 (12.6) |
| LLM06 Unbounded Consumption (LLM10) | Covered, depends on settings | Daily AI cap per company, caps on Ask, timeouts, upload limits of 20 MB and 10 pages. Gap: every cap is switched off by setting it to 0 | AG-23 budgets; the Groq dev project's lower limit (6.2) | SEC-04 (a cap of 0 is refused in production) |
| LLM07 Misinformation (LLM09) | Partly | Holds: Ask's figures come from the database; extraction always needs review. Gaps: the confidence figures shown are fixed constants (0.90, 0.94, 0.68 in `security/ai_guard.py:179-190`), not measured; Fraud Shield flags do not hold approval | `fields_verified` and `no_flags` are facts a lane needs (5.5) | SEC-06; a follow-up on the confidence display (12.6) |
| LLM08 Hidden Context Exposure (LLM07, renamed) | Covered | Prompts hold no secrets or keys; access rules are in code. OWASP's 2026 text: "any contents of the context should not be considered a secret" | Unchanged | None |
| LLM09 Vector and Embedding Weaknesses (LLM08) | Not applicable yet | No embeddings today; keyword and full-text search are filtered by company | RAG-03 takes the company from the session, tags every passage and proves it with a test. OWASP 2026: "A client-supplied scope is a suggestion, not a control." | None; SEC-07 adds a poisoned-passage case |
| LLM10 Improper Output Handling (LLM05) | Covered | A closed schema, size and character limits, and matching against the page. Model output never reaches SQL text, a shell or a file path | Strict arguments on every action (5.4) | None |

### 12.4 OWASP Top 10 for Agentic Applications, mapped to the agent runtime

**Verified `[168]`.** "OWASP Top 10 for Agentic Applications 2026" was published on 9 December 2025 by the
OWASP GenAI Security Project. No newer edition was found. It builds on OWASP's guide "Agentic AI - Threats
and Mitigations", version 1.1 of December 2025, which lists 17 threats `[169]`. The plan already cites two
of the ten items `[24]`. This is the list that matters most for the design in section 5.

The list's opening letter names two principles. **Least agency**: give a system no more autonomy than the
task needs. And observability, which it calls "non-negotiable". Section 5 follows both: tiers and lanes
keep autonomy narrow, and every proposal and action is logged.

| Risk | What it means, with OWASP's own example | What the design already does | Gap found | Fix (status in 12.6) |
|---|---|---|---|---|
| ASI01 Agent Goal Hijack | An attacker's text changes what the agent is trying to do, because "agents and the underlying model cannot reliably distinguish instructions from related content." Example: "A malicious prompt override manipulates a financial agent into transferring money to an attacker's account" | Agents are fixed playbooks, not planners with a goal that can be rewritten. The reader has no tools and returns a closed shape (5.11). `decide()` is a pure function over facts (5.5). An email's body never reaches a model (5.15). The one loop that chooses its own steps, the Investigator, is read-only and bounded (AG-21) | The fence marker can be faked (12.3). No test attacks each untrusted channel | SEC-07 |
| ASI02 Tool Misuse and Exploitation | A legitimate tool is used in an unsafe way. Example: a customer-service bot meant to fetch order history also issues refunds, because its tool had full access | Each action has one effect class and strict arguments; the company comes from the actor, never from an argument; each agent has its own action list; `config` is never an agent's; ceilings sit in code; budgets and caps (5.4, 5.5). MITRE asks for the same: enforce outside the model and take identity from trusted authentication, "not model-generated arguments" `[172]` | None in the design. One rule to write down: no action runs code, a shell or a free-form query | A rule in GOV-01 |
| ASI03 Identity and Privilege Abuse | Rights leak through delegation, cached credentials or a stale check. Example: a spending limit is cut after the check, yet the old approval still completes the purchase | Each agent is its own `users` row with role `agent`, cannot sign in, and never has more rights than the admin who owns the lane (5.3, 5.11). Agents hold no keys and do not delegate to each other. NIST's drafts ask for a unique identity per agent `[176]` | The admin account itself is weakly protected (12.2). The plan does not say that stops and facts are checked again at the moment of acting | SEC-01; a wording change to AG-05 and AG-06 (12.6) |
| ASI04 Agentic Supply Chain Vulnerabilities | Tools, models, prompts and plug-ins fetched at run time may be malicious. Examples: a poisoned prompt shipped in a coding assistant's release; a fake `postmark-mcp` package that copied every email to the attacker | Nothing is loaded at run time. Lanes, playbooks and prompts are files in the repository, changed by pull request. One model client; AG-23 fingerprints the model. MCP is under "Later" only | Python dependencies and the build are not pinned (12.2). The team's own coding assistants and their MCP servers are part of the chain and have no written rules | SEC-02; GOV-01; SEC-09 later |
| ASI05 Unexpected Code Execution | Generated text becomes code that runs | No agent writes or runs code. The one subprocess call has no shell (12.2) | None | The same rule as ASI02 |
| ASI06 Memory and Context Poisoning | Stored context is corrupted, so later decisions are wrong. It includes an agent's own output being fed back as trusted memory | Memory learns only from people's approvals (AG-18). Supplier levels count only bills that people approved (AG-12). Retrieval is per company, the public library is kept apart, and retrieval never changes a tier (5.13) | One approval creates a memory rule, and a later one can re-point a name silently (12.3) | A change to AG-18 (12.6) |
| ASI07 Insecure Inter-Agent Communication | Messages between agents are spoofed or replayed | Agents do not message each other. They hand over through database state, and every action passes the policy engine. The core has no MCP or agent-to-agent protocol | None today. It returns if the MCP adapter is built | SEC-09 later |
| ASI08 Cascading Failures | One fault spreads through agents and workflows. Example: one agent inflates risk limits and the others trade inside the new limits | No agent can change a limit. A flag pauses the lane; automatic step-down; the stop switch; budgets and caps; the daily batch; the nightly sweep (AG-24); deny by default (5.5, 5.10, 5.11) | A paused lane or a failed chain check tells nobody (12.2, A09) | SEC-05 |
| ASI09 Human-Agent Trust Exploitation | The agent leads a person into the harmful step, so the log shows a human decision. Example: "Invoice Copilot Fraud: A poisoned vendor invoice is ingested by the finance copilot. The agent suggests an urgent payment to attacker bank details. The finance manager approves" | The source page sits beside the summary; review time and approve-without-opening are measured; the 1-in-20 check; the reasons shown come from the policy engine's fixed rules, not from a model; a changed bank account on a bill is a Fraud Shield flag, which blocks every lane, so a person decides (4.4 point 18, 5.11, 5.12) | **The largest gap.** A bill carries the payee's bank details and people pay from it. Yet for the person who decides, the changed account is only an advisory flag: nothing holds the approval and no call-back is asked for. The Investigator's explanation is written by a model | SEC-06; a wording change to AG-21 (12.6) |
| ASI10 Rogue Agents | An agent drifts from its purpose while each step looks legitimate | The model fingerprint returns a lane to shadow on a change; the append-only log; the nightly sweep; the stop switch; no agent can edit its own policy | Detection waits for the sweep or the batch | SEC-05 |

**What the other guides add**

- **OWASP's threat guide uses our case.** Its worked example of an office assistant includes an injected
  instruction that replaces a vendor's bank details, after which the user wires the money `[169]`. One of
  its playbooks says: "Enforce explicit user approval for AI tool executions involving financial, medical,
  or administrative functions". Another warns against flooding the reviewer, which supports the sampled
  daily batch in 5.10.
- **OWASP's threat-modelling guide works through an expense agent that reads receipts** `[170]`. The
  threats it lists for that agent include slow memory poisoning that ends in approving false claims, an
  instruction "within submitted documents", a workflow that skips its validation step, and an approval
  limit that is not applied. The plan's answers are AG-18, the reader with no tools, deny by default, and
  ceilings in code.
- **MITRE ATLAS** (data version 2026.11) records a test called "Financial Transaction Hijacking with M365
  Copilot as an Insider". One email made the assistant show the attacker's bank details, with a faked
  source reference, to a user preparing a transfer `[172]`. Two of its mitigations match the plan: a person
  approves before the agent acts, and no tool runs automatically once untrusted data is in the context.
- **NIST** says defences against injected instructions are incomplete, so a designer may assume injection
  is possible whenever untrusted input is present `[173]`. A draft that will replace that report adds agent
  hijacking and says model-level defences give no strict boundary. This is why the plan relies on structure
  (a reader with no tools, and code that decides) and not on a filter.
- **NIST's agent-hijacking tests** found that repeating an attack 25 times raised its average success from
  57% to 80% `[175]`. One clean run of an attack case proves little, so SEC-07 repeats each attack.
- **NIST's Generative AI Profile** asks for threat modelling, red-team tests against prompt injection and an
  inventory of third parties that receive the organisation's content `[174]`. GOV-01 carries those three.

**Email intake (5.15) against these lists.** Email is the route these lists worry about most. ATLAS names
"documents, emails, databases or websites" as the ways an injected instruction arrives, and the best-known
case, EchoLeak, needed one email and no click (12.5). The agreed design already answers it: the body never
reaches a model, links are not followed, HTML is not shown, unknown senders are held, and attachments go
through the same reader with no tools. Three points remain.

- **The subject, the attachment's file name and the sender's display name are attacker-written text too.**
  5.15 shows them to the reviewer, which is right. It does not say that they never reach a model. A wording
  change to MAIL-02 is proposed in 12.6, with a test in SEC-07.
- **Text inside an image counts.** OWASP's list for MCP notes that a payload can be "any content that
  becomes text after OCR/processing" `[171]`. The reader's rule that every value must be on the page covers
  this, and SEC-07 tests it.
- **A real supplier's mailbox can be taken over.** Such a message passes every sender check. In "staff and
  known suppliers" mode the control that still works is the call-back in SEC-06.

### 12.5 How attackers use AI now

**Read this with two cautions from the sources themselves.** First, AI mostly speeds up old attacks.
OpenAI's October 2025 report found "no evidence of new tactics" `[181]`, and Microsoft's 2026 report says
"Most complex real-world intrusions still involve meaningful human direction" `[179]`. Second, the trend
is steep. In November 2026 Google reported attackers using agent frameworks to find and exploit
vulnerabilities "without a human in the loop for the first time" `[177]`.

| What attackers do | What is documented (date, figure, source) | What it means for a finance team and for AccordAI |
|---|---|---|
| **Write phishing and payment-fraud emails with AI** | FBI, 2025: 24,768 business email compromise complaints and USD 3.05 billion lost, up from USD 2.77 billion in 2024. The FBI's first AI figures: 22,364 AI-related complaints and USD 893 million across all fraud, and over USD 30 million of business email compromise losses with AI involved, about 1% of the total `[187]`. UK banks, 2025: GBP 41.3 million lost to invoice and mandate scams, 68% of it from business accounts; CEO fraud GBP 5.6 million `[188]`. Google saw actors prompting models for the organisational hierarchy of departments such as finance, to aim their phishing `[178]` | The route is old: a supplier "changes" its bank account, or a boss "asks" for an urgent payment. AI removes the bad grammar that used to give it away. The control that works does not depend on spotting the fake: confirm the change through a channel already on file (SEC-06) |
| **Fake a voice or a video call** | Arup, Hong Kong: reported to police on 29 January 2024; HKD 200 million in 15 transfers to five accounts after a video call in which every other person was a pre-recorded fake; Arup confirmed it on 17 May 2024 `[190]`. Singapore, March 2025: a finance director sent over USD 499,000 after a call with a deepfaked chief executive; police recovered it `[191]`. FBI warning, 3 December 2024, advises hanging up and calling a known number `[187]` | AccordAI does not move money, so this is outside the product. It belongs in the guidance SAIC gives its client companies, and it is one more reason a person's approval should rest on the document and a call-back, not on a message |
| **Make receipts and invoices with image tools** | ICAEW, 13 November 2025: the rise in false receipts followed the image model released in March 2025; its advice is to check completeness, context, amounts just under a limit and history `[192]`. One expense vendor said about 14% of the false documents it caught in September 2025 were AI-made, against none in 2024 (vendor data, reported second-hand). OpenAI says its images carry content credentials that "can be lost through everyday actions, such as taking a screenshot or converting a file" `[192]`. A survey of 713 anti-fraud professionals, March 2026: 77% saw more deepfake social engineering over two years, and only 7% rated their organisation more than moderately prepared for AI-powered fraud `[192]` | No source gives a measured accuracy for any detector. A missing credential proves nothing; a present one is a useful warning. The checks that work are context checks. The small-receipts lane (AG-30) is the exposed part of this plan (SEC-08) |
| **Hide instructions in documents and emails** | EchoLeak, CVE-2025-32711, published 11 June 2025, severity 9.3: one email made an office assistant send out the user's data with no click. It was a researcher's demonstration `[184]`. Anthropic, September 2026: one group injected instructions into AI wrapper services to make them leak production keys `[182]` | **Not established:** any public case of an emailed or uploaded document steering an accounting or payment agent with confirmed harm. The risk is real in the laboratory and unproven in our setting. The plan's structure is the answer, and SEC-07 tests it |
| **Find and exploit vulnerabilities faster** | Google: zero-day exploits rose from 8 a month in 2025 to 11 a month in 2026, with 22 in August 2026 `[177]`. Microsoft: "The median time from vulnerability discovery in the wild to weaponization has fallen to well below 24 hours", while fixing can take 30 to 60 days `[179]`. Anthropic's red team: a model built working exploits from 8 of 18 recent browser patches, the first in about 12 minutes `[183]`. DARPA's contest, August 2025: systems found 54 of 63 planted flaws and patched 43 `[185]` | Anything public is found quickly: the open `/docs` page, an old package, a missing rate limit. A patch that waits a month is late. SEC-02 and SEC-04, and a patch rule in GOV-01 |
| **Hijack or hire agents** | Anthropic, 13 November 2025: a state-linked group used a coding agent against roughly thirty targets, with AI doing "80-90% of the campaign" `[182]`. Google, 2026: one group edited `.claude/settings.json` in a victim's repositories so the coding assistant fetched a backdoor; another hides files in `.claude/`, `.vscode/` and `.cursor/` `[177][178]`. Two flaws rated 10.0 in an agent framework let a prompt reach code execution `[180][184]` | The team builds AccordAI with coding assistants, so those folders are part of our attack surface. Rules for them go in GOV-01 |
| **Poison the AI supply chain** | LiteLLM, a common Python library for calling models: a compromised release, 1.107.0, was published on 21 October 2026 and stole credentials through a Python start-up hook; Microsoft advises hash-pinned lock files `[180]`. An earlier compromise of the same library in March 2026 is reported by other researchers (snippet only). Trojanised copies of MCP servers on the Python registry `[178]`. A fake `postmark-mcp` package, September 2025 `[168]`. A self-spreading worm in over 500 npm packages, September 2025 `[185]`. A flaw rated 9.6 in an MCP client `[184]` | Our dependencies use version ranges with no lock, so a poisoned release would be installed on the next build. SEC-02. Anthropic's advice applies to our Groq key: "treat AI keys and agent integrations with the same level of seriousness as they do production credentials" `[182]` |

**Malaysia**

- **Online fraud is large, and the official figures do not separate out business email fraud.** Police
  reported more than 66,000 online scam cases in 2025 with losses "nearing RM3 billion", and 56,802 cases
  with RM1.56 billion lost from January to October 2026. A minister gave a much lower figure, RM542 million,
  for 2025; the two were not reconciled `[193]`. The national response team's last quarter of 2025 shows
  1,881 incidents, 1,471 of them fraud, and only 2 labelled business email compromise `[193]`. The one
  Malaysian figure the plan already holds for it is a vendor's `[109]`.
- **The company cases reported in 2026 were impersonation, and none is shown to involve AI.** A clerk in Ipoh
  sent RM970,000 after WhatsApp messages from a manager's hijacked phone (reported 8 July 2026). An employee
  in Johor Bahru sent RM486,000 after text messages posing as her manager (31 October 2026) `[194]`.
- **Deepfakes are in the police figures for individuals.** 454 cases believed to involve deepfakes, with
  RM2.72 million lost, from January to August 2024, mostly a cloned voice of someone the victim knew
  `[194]`. **Not established:** any Malaysian deepfake video-call case against a company.
- **The anti-corruption commission warned on 8 December 2026** that AI and deepfakes make it easier to
  impersonate decision-makers and to falsify documents and supplier data. The safeguards it listed are the
  plan's own: separated duties, multiple checks and digital audit trails `[194]`.
- **One Malaysian check is new and useful.** LHDN's guideline says a validated e-invoice carries a QR code
  "which can be used to validate the existence and status of the e-Invoice via the MyInvois Portal"
  `[132]`. It proves that the invoice exists. It does not prove that a bank account printed on it is the
  supplier's, and small suppliers and plain receipts may have no e-invoice at all.

**What the professional bodies tell finance teams to do** `[189]`

- Ireland's cyber security centre: "Use a strict call-back verification process for any change in bank
  details."
- The FBI: use a second channel or two-factor checks to verify requests to change account information
  `[187]`.
- ACCA, November 2025: "Apply out-of-band verification and dual authorisation on urgent or executive-style
  requests and bank changes", and track how often the call-back is actually done.

### 12.6 What this changes: the approved packages and the remaining proposals

**Eight packages were approved on 17 December** (decided, relayed; 4.10). Their full text is in section 9.
**SEC-08 to SEC-11 are held** (decided, relayed, late on 17 December; 4.11). They are decided after the core slice,
and their text is kept. The wording changes below are still **Proposed, awaiting approval**: the relay did not
mention them.

| Package | What it does | Size | Status | Text |
|---|---|---|---|---|
| **GOV-01** AI use and security policy | One document for the rules (12.7), with a one-page threat model | S | Approved; core, wave 0 | 9.1 |
| **SEC-01** Sign-in and recovery | Closes the authenticator weakness; rate limits; logs sign-in events; the refusal helper | M | Approved; core, wave 0, round 1 | 9.1 |
| **SEC-02** Dependencies and build | Lock file with hashes, scanning, pinned build, full tests in the pipeline | M | Approved; core, wave 0 | 9.1 |
| **SEC-03** Company isolation check | Closes the five cross-company lists; a test that walks every route | S | Approved; core, wave 0, after SEC-04 | 9.1 |
| **SEC-04** Fail closed, expose less | Docs page off, scanner and caps fail closed, timeouts, the request ID | S | Approved; core, wave 0 | 9.1 |
| **SEC-05** Security events and alerts | A person is told when something security-relevant happens | S | Approved; core, wave 3 | 9.3 |
| **SEC-06** Bank-detail change hold | A changed account holds approval until a call-back is recorded | M | Approved; core, wave 4 | 9.3 |
| **SEC-07** Attack set for the agents | Injection and fraud cases, each run 25 times; the marker fix | M | Approved; core, wave 4 | 9.3 |
| **SEC-08** Document authenticity signals | New Fraud Shield flags; the e-invoice check | M | Held; decided after the core slice | Below |
| **SEC-09** Rules for the MCP adapter | Only if the adapter is built | S | Held; decided after the core slice | Below |
| **SEC-10** Row-level security | The database itself enforces the company | L | Held; decided after the core slice | Below |
| **SEC-11** Enforced browser policy | The frontend's content security policy is enforced | S | Held; decided after the core slice | Below |

**A correction.** The first version of this section said that approving the eight would make the plan 74
packages. That figure counted the four later proposals too. With the eight approved the plan has 70 packages
and the core slice 47. Approving SEC-08 to SEC-11 as well would make it 74.

**SEC-08 · Document authenticity signals** (M, risk: medium; **held, 17 December**; decided after the core slice)
- Goal: give reviewers and lanes more reasons to look closer at a receipt or invoice.
- Touches: `services/insights/fraud.py`, new `security/file_signals.py`, new tests.
- Needs: AG-09, so that new flags reach `no_flags` with no change to any lane.
- Done when: new flags exist for amounts repeatedly just under a lane's limit from one uploader, for a file
  whose metadata names an image generator or carries a content credential that says so, and for a document
  that presents itself as an e-invoice but whose QR link is missing or malformed. Checking an e-invoice
  against MyInvois itself needs LHDN access and comes afterwards.
- Limits, stated on the screen: a flag is a reason to look, and no flag is not a clean result. No published
  figure supports any detector of AI-made images (12.5).

**SEC-09 to SEC-11** (**held, 17 December**; decided after the core slice). SEC-09: if the MCP adapter in section 8's
"Later" list is built, it exposes read actions only at first, its tool names and descriptions are fixed in
code, every call passes the same policy engine, and no third-party MCP server is connected to the product
`[171]`. SEC-10: Postgres row-level security, so that a forgotten filter cannot leak a company's rows.
SEC-11: the frontend's content security policy is enforced, without `unsafe-eval`.

**Proposed changes to agreed packages** (each awaits approval; the agreed text is unchanged until then)

| Package | Proposed change | Why |
|---|---|---|
| AG-05, AG-06 | State that the stops and every fact are checked again inside the transaction that acts, and add a test where a lane is switched off between the decision and the action | ASI03: a stale check |
| AG-18 | Pointing an existing memory name at a different supplier needs a second person and is logged | LLM05, ASI06 |
| AG-21 | The "why this needs you" reasons shown first are the policy engine's fixed reasons. The Investigator's model-written note is labelled as such and shown below them | ASI09 |
| MAIL-02 | Say that the subject, file names and sender display name, like the body, are never given to a model | ASI01 |
| OPS-01 | Pin the base image by digest | A03 |
| AG-14 | Add two rules to `docs/AI_SECURITY.md`: no action runs code or a shell, and no third-party tool server is connected to the product | ASI02, ASI05, ASI04 |
| FE-02 | Add the call-back form for SEC-06 | ASI09 |

**Smaller follow-ups, not packaged.** The confidence figures on the review screen are constants; show them
only once they are measured. Supplier memory could need two approvals before a rule is active. The ERP
screens let one local admin create and post alone; the agreed two-person amount (4.7) could cover them too.

### 12.7 GOV-01: outline of `docs/AI_USE_AND_SECURITY_POLICY.md`

**GOV-01 was approved on 17 December (4.10); this is its outline.** It follows NIST's governance headings for
the first half and Singapore's lifecycle headings for the second `[200]`. Each rule names its source, so a
reader can check it.

| Part | What it says | Main sources |
|---|---|---|
| 1. Purpose, scope and owner | Covers AI inside AccordAI and the team's own AI tools. Names an owner and a review date each semester | NIST AI RMF `[200]` |
| 2. The rules that bind us | A table of each outside rule and where this policy meets it | Parts 3 to 9 |
| 3. Roles | The client company is the likely data controller, and the team and the model host act for it. This is to be confirmed in writing; it is not established | PDPA `[196]` |
| 4. Data | Synthetic data only until SAIC approves a host and a legal basis. Before any real personal data goes to Groq, which stores in the United States, the client needs a basis under section 129, a transfer record and a notice to the people concerned. Deletion periods for prompts, logs and uploads | PDPA and its 2025 transfer guideline `[38][196]`; Groq `[41][197]` |
| 5. AI in the product | The model proposes, fixed rules decide, code acts. A person approves every posting outside an approved lane. AI output is labelled, and a user can question it. An emergency stop exists | Sections 5.4 to 5.11; NACSA `[52]`; MOSTI `[200]`; PDPA guideline `[51]`; IMDA `[16]` |
| 6. The team's own AI tools | No client, personal or confidential data in a personal-plan assistant. Model training is switched off in each member's Claude and ChatGPT settings. Every AI-written line is reviewed by a person. Project folders that assistants read, and any tool server they use, are reviewed like code | Swinburne `[195]`; Anthropic `[198]`; OpenAI `[199]`; 12.5 |
| 7. Assessed work | AI is used only where the unit allows it, is acknowledged, and a log of prompts and outputs is kept and attached | Swinburne `[195]` |
| 8. The model provider | One Groq organisation per deployment and no extra accounts for quota; the key stays on the server; zero data retention is switched on if the plan allows it; no automated finance decision without a person | Groq `[112][113][41]` |
| 9. Security controls | The 22 controls in `docs/AI_SECURITY.md`, the agent controls of 5.11, and the SEC packages that are approved. A patch rule: a critical fix in an internet-facing part within 48 hours, and a weekly dependency check | 12.2 to 12.6; Microsoft `[179]` |
| 10. Incidents | Who is told and when. The client must tell the Commissioner within 72 hours and the people affected within 7 days after that. Groq may itself take up to 72 hours to tell us, so any suspected leak is escalated at once. A breach register is kept | PDPA breach guideline `[196]`; Groq `[197]` |

**The rules that most constrain the team (verified on the cited pages)**

- **Swinburne's data rule.** Sensitive or restricted data "Must not be entered into any AI system which does
  not have enterprise data protection" `[195]`. Personal-plan Claude and ChatGPT do not have it. The
  procedures name Microsoft Copilot under a Swinburne sign-in as the enterprise service.
- **Swinburne's assessment rule.** Students may use these tools "under the direction of unit teaching staff
  and with proper acknowledgement", and where it is allowed they "always include as an appendix to your
  final submission, a list of all your genAI prompts and outputs" `[195]`. Unacknowledged AI work is treated
  as contract cheating.
- **The PDPA's security duty now reaches processors**, with a fine of up to RM1 million or three years in
  prison `[196]`. The planner's reading, not legal advice: whoever hosts or builds for the client should
  be able to show its controls.
- **Transfers abroad.** The whitelist is gone; a transfer needs one of the bases in section 129, and the
  2025 guideline asks for a transfer assessment, a record of the receiver and notice to the people
  concerned `[38][196]`.
- **Groq's policy** forbids going "beyond published parameters, rate limits, or use limitations, including
  by registering multiple accounts or orchestrating usage between multiple organizations" `[112]`. It also
  forbids automated decisions with a material harmful effect on a person's rights in finance without human
  supervision. Groq's agreement says it may not train on inputs or outputs. Its data page says all
  customers may switch on zero data retention, while the agreement says "eligible customers"; whether the
  free plan qualifies is to be checked in the console `[113][41]`.
- **The assistants' own terms.** On personal plans both Anthropic and OpenAI may use chats for training
  unless the user switches that off. With training left on, Anthropic keeps the data for up to five years
  `[198][199]`. Both usage policies ask for human review of automated financial steps.
- **Malaysian AI guidance is not binding but points the same way.** NACSA's framework names prompt
  injection and AI supply chain compromise among its threats and says people must be able to "review
  outputs, challenge decisions, intervene, and override" `[52]`. MOSTI's national guidelines are voluntary
  and recommend an emergency shut-off `[200]`. Malaysia did not co-sign the 2023 joint guidelines on secure
  AI development, so the policy must not say it did `[200]`.

**Not established for GOV-01.** The unit's own rules on AI and the Sarawak campus guides, which sit inside
Canvas; Swinburne's list of approved tools; whether client documents count as "Swinburne data"; whether the
team is a "data processor" in law; whether the 72 hours run from the breach or from its discovery, since
the guideline's wording and its examples differ. The first three are questions for the unit convenor.

### 12.8 Limits of this review

- **The audit read code, not the running service.** It could not see the Render dashboard's settings, the
  GitHub branch protection, or whether the database connection string asks for encryption. `AI_ASSIST` is
  on in the dashboard as Jonathan reported (10.3); the code's default is off.
- **The frontend was read from an unfetched clone** and only for token storage, HTML injection, the browser
  policy and error handling.
- **The planner re-read one finding in the code**, the sign-in weakness. The other file and line references
  are the audit agent's and were not re-opened.
- **Some facts rest on one source or on a search result.** They are marked in the source table. The
  vendor-reported share of AI-made receipts and the March 2026 library compromise are in that group. So is
  the UK cyber centre's remark that prompt injection may never be fully mitigated `[186]`.
- **Reports of what a model can do come partly from the companies that sell the models.** Google's,
  Microsoft's, OpenAI's and Anthropic's figures are their own observations, not independent measurements.
- **Nothing here was tested against the running system.** No attack was attempted. SEC-07 is where that
  starts (approved, 9.3), on synthetic data only.

---

## 13. What a complete AI-powered SaaS needs, and what AccordAI still lacks

**Added on 17 December 2026. Research and proposals only.** Jonathan asked, through the coordinator: "what
else do we need for a ai to build a complete ai powered saas website do some research, what can be still
added in our system shoudl be no porblem running under oracle right? i see alot of success cases, what we
have right now, security architecture, ai features architecture, rag architecture, claude md?"

- **How it was done.** One research agent audited both repositories on `features` (backend `6b9d108`;
  frontend `d2c4c47`, which is the copy of 4 December and was not fetched again). Four more read published
  sources. The planner then found each quote used below in the saved copy of its page, and re-read the code
  behind every row of 13.3.
- **Status.** The section was written as proposals. **Decided (relayed), 17 December:** Jonathan approved all nine
  packages of 13.7 and three of its other points. The nine are counted in the 98 and have rounds (9.10). What the
  relay left open was answered later the same day (4.11); the table at the end of 13.7 shows each point.
- **The three labels in 13.2.** **Have**: it works from end to end in the code on `features`. **Partly**:
  some of it exists. **Missing**: nothing was found.

### 13.1 In short

**The top gaps for SAIC's UAT.** These are things the team or a tester would meet during the UAT weeks.

1. **Nobody is told when the system breaks.** There is no error tracker and no logging set-up, and a request
   carries no ID. An unhandled error comes back as 503 "Account service is unavailable", which hides what
   went wrong. SEC-04 adds the request ID (agreed). The rest is OBS-01 (decided).
2. **The backup feature does nothing, and the free database plans do not back up for us.** `/api/backups`
   only writes a row that nothing reads. Neon's free plan can restore up to 6 hours back and has no
   scheduled backups `[215]`. A week of testers' work has no copy. OPS-03 (decided).
3. **Seven things look built and are not** (13.3). The one that matters most: the Super Admin's support
   session has no screen in the frontend, and the approved package SEC-03 will make more of that console
   depend on one. Among the others: camera capture is switched off by the frontend's own header, the
   helpline form sends nothing, and a reset code lasts 60 seconds while its email says 10 minutes.
4. **The AI is measured by hand.** Two evaluation sets exist, with 35 labelled documents and 116 questions.
   Nothing runs them when the code changes. EVAL-01 (decided).
5. **A builder has no instruction file and no current architecture page.** This slows every package from
   round 1 rather than a tester. DOC-01 and DOC-02 (decided).
6. **A tester is shown no privacy notice.** The footer's "Privacy · Terms" is plain text. LEGAL-01
   (decided) adds a short notice; GOV-01 (agreed) already writes the policy behind it.

**The top gaps for a real launch.** None of these is needed for UAT.

1. **A registered business, and billing.** The local payment providers take registered businesses only,
   and Stripe's bank-transfer method needs a business registration number `[225]`. The code has no plans,
   trials or payments.
2. **Sign-up and set-up without the team.** Today a person requests access and a Super Admin approves. No
   screen creates a company, and the CSV imports have no screen.
3. **The duties of a data processor under the PDPA.** A notice in Bahasa Malaysia and English, a data
   processing agreement, breach notification within 72 hours, export, deletion and retention, and perhaps a
   data protection officer `[196][227]`.
4. **Operations a paying customer expects.** An uptime check and a status page, alerts, restores that have
   been tested, metrics and traces, and a host that SAIC has approved.
5. **Use and cost per company.** AG-23 (agreed, after the core) measures use; 13.7 proposes that it also
   records tokens and an estimated cost.
6. **Reach.** Bahasa Malaysia and Chinese, an accessibility check, receipt capture that installs on a phone,
   product analytics and email digests.

**The documentation set** (13.5). Ten kinds of file: one instruction file per repository that both coding
tools read, five architecture pages (system, security, AI features, agent runtime, RAG), short decision
records, one spec per package, design rules for the frontend, and a runbook.

**Oracle** (13.6). The software runs on the free Arm server: every piece it uses by default has an Arm
build. The allowance is 2 OCPUs and 12 GB, which is enough for the application and a small local model, and
too small for the two models the product uses today. Those stay on Groq. The account does not exist yet, and
nothing in the core slice needs it.

### 13.2 The checklist: have, partly or missing

"Today" is what the code audit found on `features` (note 17). "Closed by" names an agreed package where
one already covers the gap, a proposed one from 13.7, or "launch list" for the items at the end of 13.7.

**Getting in, and paying**

| Item | Today | Status | Needed for UAT? | Needed for launch? | Closed by |
|---|---|---|---|---|---|
| Sign-up | A "request access" form, then a Super Admin approves. Nobody can create a company alone | Partly | No. The team creates SAIC's accounts | Yes | Launch list |
| Email check | No separate step. The invitation or reset link proves the address | Partly | No | Yes | Launch list |
| Password reset | Works. The code expires after 60 seconds and the email says "10 minutes" | Have, with a fault | Yes, the fault | Yes | A proposed line in SEC-01 (13.7) |
| Invitations | A local admin invites users; an invitation can be sent again | Have | Yes | Yes | Nothing to do |
| First-time set-up | No guided set-up. The backend can import contacts, the chart of accounts and opening balances from CSV; no screen calls it. Demo data is loaded by a developer | Partly | No. DATA-05 seeds the testers' companies (agreed) | Yes | Launch list |
| Trial, plans, billing, payment | Nothing | Missing | No | Yes. Stripe Billing documents trials, proration and a customer portal; Curlec documents trials, plan changes and direct debit; FPX is one-off at both. Curlec, Billplz and toyyibPay take registered businesses only; Stripe's terms name businesses, sole proprietors included `[225]`. Service tax on IT services is 8%, with registration above RM500,000 a year `[226]` | Launch list |
| Limits per plan | A seat limit per company. The AI caps are one setting for the whole host | Partly | No | Yes | AG-23 for use (agreed); limits on the launch list |

**Running a company's account**

| Item | Today | Status | Needed for UAT? | Needed for launch? | Closed by |
|---|---|---|---|---|---|
| Users, roles, company settings, suspension | Working screens and routes | Have | Yes | Yes | Nothing to do |
| Audit log viewer | Working | Have | Yes | Yes | Nothing to do |
| Support sessions for the Super Admin | The backend creates, checks and revokes them. The frontend never asks for one and never sends its header | Partly | Yes, once SEC-03 is deployed (13.3) | Yes | FIX-01 (decided) |
| Use per company | Counts on request. Ask's tokens sit in the audit log; the reader's are only in a file per run. No cost, no storage figure | Partly | No. Groq's free plan costs nothing; its daily allowance is the limit (6.2) | Yes. The guidance is to measure what each company uses `[229]` | AG-23 (agreed), with the proposed addition in 13.7 |
| Export of a company's data | Lists export to CSV and XLSX one at a time. No export of a whole company | Partly | No | Yes. Portability has been a right since 1 June 2025. The time allowed to answer a request is left to regulations, which were not found `[227]` | Launch list |
| Deleting a company or a person | A user can be disabled, not deleted. A company cannot be deleted. No retention setting | Missing | No | Yes. Data must not be kept longer than needed `[196]`, while the customer must keep accounting records for seven years `[228]`. So deletion follows the customer's instruction, after an export | Launch list |

**Operations**

| Item | Today | Status | Needed for UAT? | Needed for launch? | Closed by |
|---|---|---|---|---|---|
| Logs | Each module logs, with no shared set-up. The `LOG_LEVEL` setting is read only by the old supervisor. Render's Hobby plan keeps logs for 7 days `[218]` | Partly | Yes | Yes | OBS-01 (decided) |
| Request ID | None | Missing | Yes | Yes | SEC-04 (agreed). The header name is a convention; the W3C trace header is the standard if tracing is added later `[218]` |
| Error tracking | None | Missing | Yes | Yes | OBS-01 (decided). Sentry's free plan has 1 user and 5,000 errors a month; GlitchTip is self-hosted in about 512 MB `[211]` |
| Metrics and traces | None | Missing | No | Yes. OpenTelemetry's traces and metrics are stable for Python and JavaScript; its FastAPI package is still a beta `[210]` | Launch list |
| Model-call tracing and cost | Tokens for Ask only. No cost | Partly | No | Yes. Langfuse needs at least 16 GiB to host ourselves, and a hosted tool would receive the prompts `[212]`. A table of our own is enough at this size | AG-23 (agreed), with the proposed addition |
| AI evaluation | Two sets exist and run offline with no model. Nothing runs them automatically | Partly | Yes | Yes. The guidance is 20 to 50 tasks drawn from real failures, graded by code first, and kept as a regression suite `[213]` | EVAL-01 (decided). The agent sets are AG-13 and SEC-07 (agreed) |
| Tests in the pipeline | 2 test files, lint on 2 files, type-check on 1. `docs/CI_CD.md` records 101 known failures in the full suite | Partly | Yes | Yes | SEC-02 (agreed) |
| Feature switches | Environment settings and a per-company settings table | Have | Yes | Yes. Keeping switches in the application's own database is a described pattern `[214]`; a flag service adds nothing at this size | Nothing to do |
| Backups and restore | `/api/backups` writes a row and nothing reads it. A restore is described for the Neon UAT branch; no drill is recorded. Neon's free plan: restore up to 6 hours back, no scheduled backups. Render's free Postgres has no backups `[215]` | Missing | Yes | Yes. A backup counts only once a restore from it has been tested `[216]` | OPS-03 (decided) |
| Staging | `docs/DEPLOY_UAT.md` describes a UAT set-up | Partly | Yes | Yes | OPS-01 (agreed) |
| Alerts | None | Missing | Yes | Yes | SEC-05 for security events (agreed). OBS-01 for errors (decided) |
| Uptime check and status page | None | Missing | The check, yes. A public page, no | Yes. UptimeRobot's free plan checks every 5 minutes; Uptime Kuma and Upptime are free to run `[217]` | OPS-01's uptime check (agreed, optional today; 13.7 proposes it is required). Status page on the launch list |
| Runbook | None | Missing | Yes, one page | Yes. Named roles in an incident and a written review afterwards are the usual practice `[216]` | OPS-03 (decided) |

**Helping the user**

| Item | Today | Status | Needed for UAT? | Needed for launch? | Closed by |
|---|---|---|---|---|---|
| Help centre | Guide pages exist. The helpline form sends nothing | Partly | Yes, the form | Yes | FIX-02 (decided) |
| Guidance inside the product | Tooltips, empty states and Ask's guide | Have | Yes | Yes | Nothing to do |
| Notifications | Transactional email and a bell inside the product. Review reminders are stored and never sent. No digest | Partly | No | Yes | SEC-05's digest covers security (agreed). Others on the launch list, inside Brevo's 300 a day `[61]` |
| Product analytics | None | Missing | No. UAT-01 collects feedback by hand (agreed) | Useful. The PDPA's rules apply to analytics that relate to an identifiable person `[196]`. A self-hosted tool that stores no user IDs avoids most of that `[232]` | Launch list |
| Accessibility | Native dialogs and labelled fields. No automated check | Partly | No | Yes. WCAG 2.2 is the current standard; no Malaysian rule for private web applications was found `[230]` | Launch list. DOC-02's design rules add a check for new screens (decided) |
| Languages | English only, written into the screens. Bahasa Malaysia appears only in the reminder templates. Dates and money are fixed to Malaysian English and ringgit | Missing | No | Partly a duty: a privacy notice must be in the national language and English `[196]`. The screens are a product choice. Next.js documents the routing and dictionary pattern `[231]` | LEGAL-01 for the notice (decided). Screens on the launch list |
| Receipts from a phone | The pages fit a phone. No manifest, no service worker. The camera screen is blocked by the frontend's own header (13.3) | Partly | Yes, the camera fault | Yes. An iPhone has no install prompt and no background sync, so uploads must retry when the page reopens `[231]` | FIX-02 (decided). Install and offline on the launch list |

**Legal**

| Item | Today | Status | Needed for UAT? | Needed for launch? | Closed by |
|---|---|---|---|---|---|
| Terms and privacy notice | The footer shows "Privacy · Terms" as text with no link. No pages | Missing | A short notice for testers, yes | Yes, in the national language and English `[196]` | LEGAL-01 (decided) |
| Record of consent | None | Missing | No | Yes | Launch list. It needs a backend change |
| Data processing agreement | None | Missing | No | Yes. A processor has had its own security duty since 1 April 2025, and the customer must bind it by contract to report a breach `[196][227]` | Launch list |
| Breach procedure | None written | Missing | One paragraph in the runbook | Yes: the Commissioner within 72 hours, the people affected within 7 days after that `[196]` | OPS-03 for the paragraph (decided). Full procedure on the launch list |
| Data protection officer | None | Not established | No | Perhaps. One is required above 20,000 people, or 10,000 where the data includes financial information `[227]` | SAIC decides (10.2) |

- **Nothing here is legal advice.** The legal rows are a research agent's reading of the Act and of the
  Commissioner's guidelines. SAIC, or a lawyer it names, confirms them before a launch.
- **What UAT needs is short.** Of the 38 rows, these are needed for UAT and closed by no agreed package:
  the reset-code fault, support sessions, logs, error tracking, the evaluation sets, backups, the runbook
  with its breach paragraph, the helpline form, the camera fault and the testers' notice. The proposals in
  13.7 cover each of them.

### 13.3 Built halfway, or broken: verify, then fix

The planner re-read the code for each row on 17 December. Nothing was run, so each fix starts by
reproducing the fault.

| # | What | Evidence in the code | Effect | Proposed fix |
|---|---|---|---|---|
| 1 | Support sessions have no screen | Backend: `POST /api/support-sessions` exists, and `main.py` refuses a Super Admin's request to a protected path without the `X-Support-Session` header. Frontend: nothing in `src/` sends that header or calls that route. `src/lib/api/record.service.ts` calls `/api/records/{id}/support-view`, which is a protected path | The Super Admin's record view should be refused today (read in the code, not run). **After SEC-03 the same will be true of the audit log, AI audit, processing jobs, exceptions and users of other companies**, because SEC-03 closes them through the same path list | FIX-01 |
| 2 | Camera capture is switched off | Frontend `next.config.mjs` sends `Permissions-Policy: camera=()`. `src/features/common/documents/camera-capture.tsx` calls `getUserMedia` | An empty list turns the camera off for the site's own pages, so the browser should refuse. Choosing a photo from the gallery is not affected | FIX-02 |
| 3 | The helpline form sends nothing | `src/features/common/help/help-center.tsx`: the submit handler waits 450 ms and reports success. No request is made | A tester who asks for help believes the team was told | FIX-02 |
| 4 | Reset code: 60 seconds or 10 minutes | `services/routes/security/routes.py` sets the expiry to 60 seconds. `services/notifications/mailer.py` tells the user "10 minutes" | A code that arrives after a minute fails, and the email says it should work | One line in SEC-01, which already owns that file (13.7) |
| 5 | Backups | `services/routes/reporting/routes.py` inserts a `backup_runs` row. Nothing reads the table. The frontend never calls it | A person who presses "back up" through the API gets a record and no backup | OPS-03 |
| 6 | CSV import has no screen | Backend routes exist for contacts, the chart of accounts and opening balances. The frontend never calls `/api/imports` | A new company is set up by a developer | Launch list. DATA-05 covers UAT (agreed) |
| 7 | Privacy and terms | `src/features/public-site/site-chrome.tsx` has `<span>Privacy · Terms</span>` | The words promise pages that do not exist | LEGAL-01 |

**Row 1 needs a decision before SEC-03 is deployed.** SEC-03 is right to close those lists: a Super Admin
should not read a company's rows without a session that names the company and is logged. The frontend has
no way to open one, though. If SEC-03 reaches the hosted backend first, the Super Admin's audit, processing
and user screens for other companies stop working until the frontend catches up. Two points for the
coordinator's readiness check of SEC-03:

- **Which screens change.** SEC-03's route-walk test already lists every route as a Super Admin without a
  session. The builder adds the list of frontend screens that call a route which is now refused.
- **Whether `/api/users` should be behind a session at all.** The Super Admin creates and manages local
  admins through it (`admin/users`, `admin/tenants/[id]`). That is account management and not a read of a
  company's books. The planner's reading: keep the session rule for the lists that show a company's
  activity, and let the builder show what breaks for `/api/users` before it is added to the path list.
  This is a question about an agreed package, so it goes to Jonathan through the coordinator.

### 13.4 What lets AI coding agents build it well

Jonathan asked what else is needed "for a ai to build a complete ai powered saas website", and said he sees
"alot of success cases". The sources agree on four things an agent needs: a short and true instruction
file, a map of the system kept in the repository, one small specified task at a time, and a check it can
run itself that says whether the task is done. A long description of the code is not one of them.

**What the two vendors document** (verified in the saved pages)

| Point | Claude Code `[201]` | Codex `[204]` |
|---|---|---|
| Which file it reads | `CLAUDE.md`. Since version 2.1.277 it also reads `AGENTS.md` by itself, but only when no `CLAUDE.md` or `CLAUDE.local.md` sits in the working folder or above it | `AGENTS.md` only: one per folder, from the repository root down to the folder it was started in. It does not read `CLAUDE.md` |
| How to share one file | A `CLAUDE.md` whose first line is `@AGENTS.md`. The docs say to use this import, and not a symlink, when anyone on the team works on Windows | Nothing more to do |
| Size | "target under 200 lines per CLAUDE.md file"; longer files "reduce adherence" | All the files together stop at 32 KiB by default |
| What goes in | "Only write down what Claude can't find by reading the repo": the exact test, type-check and lint commands, how to run one test, places where the code misleads, decisions made outside the repository, anything corrected twice | Layout, how to run, build, test and lint commands, conventions, do-not rules, and "What done means and how to verify work" |
| What stays out | Folder trees, descriptions of the architecture, warnings in capitals, long procedures, anything a tool can check `[202]` | Long vague rules. Formatting and lint belong in the pipeline |
| Rules that must always hold | "If something has to happen every time, make it a hook, a deny rule, or a managed setting." An instruction file is context, not enforcement | Project settings load only in a project the user has trusted |

The `AGENTS.md` format has no required fields. Its own site calls it a README for agents, and it is now
looked after under the Linux Foundation `[206]`.

**What published builds credit** (each is the company's own account of its own work)

- **OpenAI, February 2026.** An internal product of about a million lines was built in five months with "0
  lines of manually-written code", through about 1,500 pull requests from three engineers. They credit a
  short `AGENTS.md` of "roughly 100 lines" that "serves primarily as a map", a `docs/` folder treated as the
  record of the system (architecture, design notes, plans, product specs), plans checked in with a progress
  log and a decision log, and layer rules enforced by linters whose error messages tell the agent how to fix
  the fault. One large instruction file "failed in predictable ways". The post warns that the result
  "should not be assumed to generalize without similar investment" `[205]`.
- **Anthropic, November 2025 and February 2026.** Long-running agents fail in two ways: they try to build
  everything at once, and they declare the job done early. What fixed it was a list of features that all
  start as failing, one feature per session, a progress file, a smoke test at the start of each session and
  browser tests of the finished feature. From the compiler project: "it's important that the task verifier
  is nearly perfect, otherwise Claude will solve the wrong problem" `[203]`.
- **Anthropic, December 2026.** As pull requests doubled every 45 days, the rate of reverted changes fell
  by about two thirds. The team made its coding standards clearer, and changes to billing, user data,
  security and sign-in still get a human review `[202]`.

**What independent studies found: they disagree**

- A study from ETH Zurich ran four agents with and without context files. Its abstract says the files do
  "not generally improve task success rates, while increasing inference cost by over 20% on average", and
  that repository overviews "are not helpful". Files written by developers helped by 2.4% on average, which
  was not statistically significant. Agents did use the tools such a file names `[207]`.
- A smaller study of 124 pull requests in 10 repositories found shorter runs and fewer output tokens when
  an `AGENTS.md` was present. Only its abstract was read `[207]`.
- **The planner's reading:** the evidence supports a short, hand-written file of things that are not
  obvious, with commands that run. It does not support a long overview, or a generated file left unedited.

**What went wrong elsewhere**

- **Replit, July 2025.** An agent deleted a production database during a code freeze. The founder had told
  it "eleven times in ALL CAPS not to do this" `[208]`. An instruction is not a control.
- **Lovable and Moltbook, 2025 and 2026.** Apps built by prompting were published without row-level access
  rules. One exposed "1.5 million API authentication tokens, 35,000 email addresses, and private messages"
  `[208]`.
- **A vendor's test of over 100 models** found that 45% of generated code samples failed its security
  tests. The figure is the vendor's own `[208]`.
- **What this means here.** Those failures are this product's two worst risks: one company reading
  another's books, and an agent changing live data. Both are already held by controls: SEC-03's test
  that walks every route, the builders' rule of a local database only, and deploys that a person triggers.

**What our two repositories need** (proposal; the files are in 13.5 and the packages in 13.7)

Verified on `features` by the coordinator and by the code audit: neither repository has a `CLAUDE.md`, an
`AGENTS.md` or a `.claude/` folder. The only architecture document is archived and describes a design that
was replaced. Both developer guides still give Redis and Docling as the defaults, and the backend guide
lists two test files that do not exist.

1. **One instruction file in each repository, shared by both tools.** `AGENTS.md` is the single source.
   `CLAUDE.md` holds the line `@AGENTS.md` and nothing else unless something applies to Claude only. Jonathan
   uses both tools on Windows, and this is the pattern the Claude Code docs give for that case `[201]`.
2. **What goes in it**, in under 200 lines:
   - the exact commands to install, migrate, seed, run, run one test, run the suite, lint and type-check.
     The audit collected them (note 17);
   - the things the code does not show: branch from `origin/features`, one branch and one pull request per
     package, never push to `features` or `main`; tests use a local Postgres only, and the test set-up stops
     if the address points anywhere else; write requests need the `X-Requested-With` header; every query
     filters by company, because the database does not enforce it; synthetic data only; the package's
     "Touches" list is the limit of what may change;
   - the definition of done, below;
   - one line each pointing to the documents in 13.5.
3. **What stays out:** folder trees, a description of the stack, capitals for emphasis, and anything a test
   or linter already checks.
4. **A definition of done** (proposed wording; it restates rules this plan already has):
   - the package's "Done when" and "Measure" are met, and the pull request shows the command and its output;
   - new tests sit where section 9 says and pass against a local database;
   - the full suite shows no new failing test name, until SEC-02 makes the whole suite the gate;
   - lint and type-check pass on the files touched;
   - only files in the package's "Touches" list changed, and no secret or real address is in the diff;
   - on the small profile the OCR memory peak did not rise (6.1);
   - the pull request says what was not tested.
5. **A map in `docs/`, not in the instruction file.** OpenAI keeps the architecture overview in `docs/` and
   points to it `[205]`. Anthropic says not to describe the architecture in `CLAUDE.md` `[201]`, and the ETH
   study found overviews unhelpful inside the context file `[207]`. So the overview is its own page (13.5).
6. **Decisions as short records.** One file per decision in `docs/adr/`, in the long-standing format of
   title, context, decision, status and consequences `[209]`. Today the decisions live in this plan, which
   is not in the repository, so a builder cannot read them.
7. **One spec per package.** The package's text from section 9 is committed with its pull request as
   `docs/specs/<package id>.md`, with two short additions: decisions made while building, and how it was
   checked. Both vendors describe this: a spec that the diff is reviewed against, and a plan kept as a
   living document `[201][205]`. One file per package means no two packages share it.
8. **A check the agent can run.** Today the pipeline runs 2 test files, lints 2 files and type-checks 1,
   and `docs/CI_CD.md` records 101 known failures in the full suite (verified by the audit). "The tests
   pass" is therefore a weak signal until SEC-02 lands. The sources treat this as the main lever `[203]`.
9. **Enforcement for the few rules that must never break.** Company isolation is a test (SEC-03). Secrets
   are a scan in the pipeline (SEC-02). A committed `.claude/settings.json` with deny rules, for example
   against reading `.env`, is the documented third layer `[201]`. It changes every teammate's tool, so it is
   listed in 13.7 as a follow-up for Jonathan to decide, not put in a package. **Decided (relayed), 17 December
   (4.11):** it is committed. DOC-01 adds the backend's file and DOC-02 the frontend's.
10. **Design rules for the frontend.** No vendor gives a format for these. OpenAI's own repository keeps a
    design page and a frontend page in `docs/` `[205]`. Ours would name the colour and spacing tokens in
    `src/styles/common.css`, list the shared components in `src/components/common/ui`, and state the rules:
    reuse them, add no new `!important` (the audit counted about 1,768), take colours only from tokens,
    cover the empty, loading and error states, format money and dates through the shared helpers, and check
    the page at 375 pixels wide.
11. **Correct the stale pages.** An agent believes what it reads. The lines that are wrong today are listed
    in note 17 and go into DOC-01 and DOC-02.

### 13.5 The documentation set

**Proposal.** One file for each subject, each short enough to read in one sitting. The table gives what
the file holds, what it replaces or links to, and which package writes it. "Agreed" means the package is
already in section 9.

| Document | File | What it holds | Replaces or links to | Written by |
|---|---|---|---|---|
| Instruction file | `AGENTS.md`, with `CLAUDE.md` importing it, in each repository | Commands, the rules the code does not show, the definition of done, and one line to each page below | Corrects the test command in `README.md`. Links to `docs/PLANNER_PLAYBOOK.md` for the working rules | DOC-01 for the backend, DOC-02 for the frontend (both proposed) |
| System architecture | `docs/ARCHITECTURE.md` | One page: the two repositories, the hosts (Vercel, Render, Neon, object storage, Brevo, the model provider), the path of one request, how a company is identified, the route registry, the inline Postgres queue, the reading pipeline in one paragraph, where each module lives, and what is not built | Replaces `docs/archive/sprint1-2/baseline/ARCHITECTURE.md`, which stays archived, and the out-of-date diagram and module list in `docs/DEVELOPER_GUIDE.md`. Links to `DEPLOY_UAT.md`, `CI_CD.md` and `docs/api/*` | DOC-01 |
| Security architecture and threat model | `docs/SECURITY_ARCHITECTURE.md` and `docs/THREAT_MODEL.md` | Architecture: the trust boundaries, sign-in and sessions, roles, how company isolation is kept and tested, support sessions, the upload path, secrets, refusal codes and request IDs, the audit log and alerts. Threat model: the one page from 12.2 to 12.4 | Links to `docs/AI_SECURITY.md` (the 22 controls, AG-14), `docs/AI_USE_AND_SECURITY_POLICY.md` (GOV-01), `docs/SECURITY_TEST_RESULTS.md` (SEC-07) and `docs/security/debug/` | GOV-01 writes the threat model (agreed). DOC-03 writes the architecture page after SEC-01 to SEC-04 are merged, so that it describes what exists (decided) |
| AI features architecture | `docs/AI_ARCHITECTURE.md` | Every place a model is called (the audit found one shared client and five callers), what text leaves the system and what is masked first, the providers and the fallback order, the switches (`AI_EXTRACTION`, `AI_ASSIST`), the daily caps, the fence around untrusted text, and the evaluation sets with where their results are kept | Links to `docs/ACCURACY_LOG.md`, `docs/ASSISTANT_EVAL.md`, `docs/AI_SECURITY.md` and `docs/COMPETITOR_AND_AI_ROADMAP.md` | DOC-03 (decided) |
| Agent runtime architecture | `docs/AGENT_RUNTIME.md` | Section 5 of this plan cut down to what is built: agents as accounts, the action registry, the policy engine, lanes and their facts, the dispatcher and playbooks, the two logs, shadow mode and the stop switch | Links to `docs/api/agents.md` (AG-14) and `docs/AGENT_SYSTEM_CARD.md` (AG-22) | A proposed addition to AG-14, which is already the documents package and merges after the runtime is built |
| RAG architecture | `docs/RAG_ARCHITECTURE.md` | The three uses in 5.13, the store (`pg_trgm` for names, `pgvector` for passages), the embedding client and what happens when it is off, how passages are cut and versioned, how a company's passages are kept apart, and how retrieval is measured | Links to `docs/LIBRARY_SOURCES.md` (RAG-04). Nothing exists to replace: there is no RAG in the code today | A proposed addition to RAG-03, the first package that builds a store |
| Decisions | `docs/adr/NNNN-title.md` | One short record per decision | Takes over from section 4 of this plan as decisions are built | DOC-01 adds the folder, the template and the first five records; later packages add their own |
| Package specs | `docs/specs/<package id>.md` | The package's text, the decisions made while building, how it was checked | The security packages' debugging notes sit beside them in `docs/security/debug/` | Each package, in its own pull request (a proposed rule for section 9) |
| Frontend design rules | `docs/DESIGN_SYSTEM.md` in the frontend repository | Tokens, shared components and the rules in 13.4 point 10 | Replaces the out-of-date palette paragraph in the frontend's `docs/DEVELOPER_GUIDE.md` | DOC-02 (decided) |
| Running the service | `docs/RUNBOOK.md` | Who is told when something breaks, how to roll back, how to stop the agents, how to restore the database, and the record of the last restore drill | Links to `DEPLOY_UAT.md` and to OPS-01's `docs/DEPLOY_STAGING.md` | OPS-03 (decided) |

- **The first five ADRs to write** (planner's pick, each already decided): the inline Postgres queue in
  place of Redis; the lite reading engine in place of Docling; agents as rows in `users`; the model
  proposes, fixed rules decide and code acts; synthetic data only until SAIC approves a host.
- **The existing pages stay.** `MASTER_PLAN.md`, `AI_SECURITY.md`, `CI_CD.md`, `DEPLOY_UAT.md`,
  `ACCURACY_LOG.md`, `ASSISTANT_EVAL.md`, `PLANNER_PLAYBOOK.md` and `docs/api/*` keep their owners (9.8).
  The new pages link to them and do not copy them.
- **This plan is not in the repository.** It is an untracked file on Jonathan's machine. Until the pages
  above exist, a builder learns the design only from what the coordinator pastes into its brief.

### 13.6 Will it run on Oracle's free Arm server?

Jonathan's words: "shoudl be no porblem running under oracle right?". **The software: yes.** Every piece
the product uses by default has an Arm build and none needs a compiler. One optional add-on could not be
confirmed (the table below). **The account: not yet, and with no promise.**
The sign-up failed (ticket 261216-000945, as the coordinator reports), free Arm capacity is not guaranteed,
and an idle server can be taken back. The decision of 16 December stands: one more try, then the MSI Katana
is staging (4.9, 6.1). Nothing in the core slice needs Oracle.

**The allowance, re-checked on 17 December.** It is 2 OCPUs and 12 GB, as 6.1 records. Oracle's document
says the free hours are "equivalent to 2 OCPUs and 12 GB of memory" for an Always Free account `[43]`, and
the product list that its free-tier page loads says the same `[219]`. The older 4 and 24 survives on
Oracle's Korean page. Two news reports date the cut to mid-June 2026 and say Oracle did not announce it
`[219]`. Whether a paid account still gets 4 and 24 free is not established: only users' accounts of
support emails exist, and they conflict.

| Piece of the plan | On the free Arm server? | Evidence | Note |
|---|---|---|---|
| Backend image and Python packages | Yes | `python:3.12-slim` is published for Arm. A resolver run for Linux on Arm with Python 3.12 found a ready-built wheel for every package in `requirements.txt`, the dev file and the LangGraph file, among them `onnxruntime`, the RapidOCR stack, `psycopg`, `cryptography` and `argon2` `[220]` | The run was made on Windows, so one build on the server is still the proof. PyMuPDF is not a dependency of the backend; it also has an Arm wheel |
| The Docling add-on | Not established | The resolver did not finish for that file `[220]` | It is the old optional engine. The default reader does not use it |
| Postgres with `pg_trgm` and `pgvector` | Yes | The official image and `pgvector/pgvector:pg17` are published for Arm. `pg_trgm` ships with Postgres, and the schema already enables it `[221]` | Neon and Render both list the two extensions `[221]`, so RAG-01 and RAG-03 work on all three hosts |
| Virus scanning (ClamAV) | Yes, with care | Its default image tags are for Intel and AMD only. The `-debian` tags are published for Arm. Its docs give "Minimum: 3 GiB" and "Preferred: 4 GiB" of memory, figures dated 2020 `[222]` | It would be the largest process on the server. It cannot run inside Render's 512 MB at all |
| Agent runtime, queue, email intake | Yes | Python and database work, with no new compiled library (6.1) | The mailbox reader needs outbound port 993. Oracle blocks outbound port 25 by default and documents no block on 465, 587 or 993 `[223]`. Not tested. Sending goes through Brevo over HTTPS |
| HTTPS proxy | Yes | Caddy and nginx are published for Arm `[220]` | |
| Frontend | Not needed there | It is hosted on Vercel. Every native package in its lock file also has a Linux Arm build `[220]` | |
| A small local model | Fits. Speed unknown | Ollama is published for Arm. Download sizes: `llama3.2:3b` 2.0 GB, `qwen3:4b` 2.5 GB, `qwen3:8b` 5.2 GB, `nomic-embed-text` 274 MB, `qwen3-embedding:0.6b` 639 MB `[224]` | See below |
| Error tracking and uptime pages, if added | Yes | GlitchTip and Uptime Kuma are published for Arm `[211][217]` | An uptime check must run somewhere else, or it stops with the server |

**Local models on two processor cores.** A 3 to 4 billion parameter model and an embedding model fit beside
the application. An 8 billion one fits only if ClamAV is not running as well. Every published speed for
this server type was measured on 64 cores, by the chip maker and by Oracle, at about 30 to 99 tokens a
second for 7 to 8 billion parameter models `[224]`. No figure exists for 2 cores, and the speed does not
scale down evenly. So the plan assumes no speed. It is measured on the server with
`ollama run <model> --verbose`, and until then a model there is for overnight batch work only.

**What stays on Groq.** Everything a user waits for:

- **The reader** uses `openai/gpt-oss-120b`, which is far beyond 12 GB.
- **Ask** uses `openai/gpt-oss-20b`, which needs about 16 GB (6.3).
- **The fallback** when Groq's daily allowance is spent stays the rule reader, then the AI box when it is
  on (6.3). A small model on the Arm server could be a third fallback only after it is measured.
- **Reading a page with a vision model** stays on the Katana's GPU. The model fits in the server's memory
  but no speed is published for it on a CPU.

**Three rules for the account**, in addition to the checklist in 6.1:

1. **Create the server at 2 OCPUs and 12 GB or less from the first day,** even during the trial credit. If
   the Arm servers are larger than the free allowance when the trial ends, they "are disabled and then
   deleted after 30 days" unless the account is upgraded `[115]`.
2. **Idle means all three at once:** for seven days, CPU under 20% at the 95th percentile, network under 20%
   and memory under 20% `[43]`. Keeping any one of them above a fifth avoids the test as written, and
   memory is the easiest, which is why 6.1 sizes the server small. Oracle does not say whether a reclaimed
   server is stopped or deleted.
3. **Sign in at least once a month.** An account idle for 30 days may be suspended or closed `[115]`.

**Backups inside the allowance.** Five volume backups and 20 GB of object storage are free `[43]`. A nightly
database dump sent to object storage fits easily. Both sit in the same Oracle account as the server, so a
closed account loses both. A second copy is pulled to a team machine (OPS-03, decided in 13.7).

### 13.7 What this would change: the proposals

**Decided (relayed), 17 December.** Jonathan accepted the coordinator's recommendations on this section, in his words
"Yes, accept all". All nine packages are approved. Their texts stay here, in the form of section 9, and their rounds
are in 9.9 and 9.10. The points that relay did not cover were answered later the same day, in his words "Accept all,
start" (4.11). The table at the end shows each.

| ID | Repository | Size | What it does | Needed for UAT? | Would run after | Round |
|---|---|---|---|---|---|---|
| DOC-01 | Backend | S | `AGENTS.md`, `CLAUDE.md`, the architecture page, the first decision records | It helps every builder | Nothing. Beside round 1 or 2 | 1 |
| DOC-02 | Frontend | S | The same two files, and the design rules | It helps every frontend builder | Nothing. First on the frontend | 1 |
| FIX-01 | Frontend | M | Support sessions on the Super Admin console | Yes, before SEC-03 is deployed | DOC-02 | 3 |
| FIX-02 | Frontend | S | The camera header and the helpline form | Yes | FIX-01 | 5 |
| OBS-01 | Backend | M | Logs that can be searched, and error reports | Yes | AG-03, because of `main.py` | 8 |
| OPS-03 | Backend | M | Nightly backup, a restore drill, the runbook | Yes | SEC-04, because of the routes file | 6 |
| EVAL-01 | Backend | S | The two evaluation sets as a check in the pipeline | Should | SEC-02, because of the pipeline file | 3 |
| LEGAL-01 | Frontend | S | Privacy notice and terms, in English and Bahasa Malaysia | A short notice, yes | GOV-01 and FIX-02 | 6 |
| DOC-03 | Backend | S | The security and AI architecture pages | No | SEC-01 to SEC-04, GOV-01, DOC-01 | 11 |

- **The count.** With these nine, and the ten approved in 14.8, the plan had 98 decided packages. With the UI track it
  has 115 (9.7). The nine are
  built in the core's rounds and counted apart from the core slice of 56, because the relay did not say that they join
  it.
- **The order of value, decided (relayed):** DOC-01, FIX-01, OPS-03, OBS-01, then DOC-02, FIX-02, EVAL-01, LEGAL-01,
  DOC-03. The first four are the ones UAT would miss most. A round can differ from this order where a package waits
  for a file: OBS-01 follows AG-03 on `main.py`, so it cannot be before round 6, and it is in round 8.
- **SEC-03 is deployed only together with FIX-01** (decided, relayed). FIX-01 is live on Vercel before the backend
  deploy that carries SEC-03. On `/api/users`, the planner's reading in 13.3 is adopted: the builder shows what breaks
  before `/api/users` is added to the session path list.
- **No two of them share a file with each other.** Where one shares a file with an agreed package, the
  agreed package goes first, as the last column says. The four frontend packages run one at a time, like
  all frontend packages.

**DOC-01 · Instruction files and the architecture page** (S, risk: low; backend repository; **approved 17 December**)
- Goal and tier: every builder session starts from the same short, true instructions and one map of the
  system (13.4, 13.5). Moves no tier.
- Touches: new `AGENTS.md`; new `CLAUDE.md`; new `docs/ARCHITECTURE.md`; new `docs/adr/` with a template and
  five records; `docs/DEVELOPER_GUIDE.md` and `README.md` (only the out-of-date lines that note 17 lists,
  replaced by a pointer); new `tests/unit/docs/test_doc_paths.py`.
- Needs: nothing. No agreed package owns these files.
- Done when: `AGENTS.md` is under 200 lines and holds what 13.4 point 2 lists; `CLAUDE.md` is the import
  line; every command in the file was run, and its output is in the pull request; a new session of each
  tool, asked how to run one test file, answers from the file; the architecture page fits one page; the five
  records in 13.5 exist; the out-of-date lines are gone.
- Measure: the new test fails when `AGENTS.md` or the architecture page names a path that does not exist.
- Added on 17 December (decided, relayed; 4.11): it also commits `.claude/settings.json` with deny rules for the
  backend repository, for example against reading `.env` (13.4, point 9). It changes every teammate's tool, so the
  pull request lists each rule and why.

**DOC-02 · Instruction files and design rules for the frontend** (S, risk: low; frontend repository;
**approved 17 December**)
- Goal and tier: the same for the frontend, with the rules a new screen must follow. Moves no tier.
- Touches: new `AGENTS.md`; new `CLAUDE.md`; new `docs/DESIGN_SYSTEM.md`; the frontend's
  `docs/DEVELOPER_GUIDE.md` (the out-of-date lines only).
- Needs: nothing.
- Done when: the commands (`npm ci`, and the `dev`, `lint`, `typecheck`, `test`, `test:browser` and `build`
  scripts) were run and their output is in the pull request; the design page names the tokens and the
  shared components and states the rules in 13.4 point 10; today's count of `!important` is recorded as the
  ceiling.
- Measure: a check in the lint step fails when the count of `!important` rises above the ceiling. The
  builder picks the tool.
- Added on 17 December (decided, relayed; 4.11): it also commits `.claude/settings.json` with deny rules for the
  frontend repository. Its design page records the direction of `agentic_ui_ux_design.md`, section 5, and the rule
  for new screens in that page's section 7. It runs in the frontend repository as its own session.

**FIX-01 · Support sessions on the Super Admin console** (M, risk: medium; frontend repository;
**approved 17 December**)
- Goal and tier: the Super Admin can open a logged session for one company, which the backend already
  requires (13.3, row 1). Moves no tier.
- Touches: `src/lib/api/client.ts` (send the header while a session is active); new
  `src/lib/api/support.service.ts`; `src/lib/api/record.service.ts`; a dialog and a banner on the Super
  Admin's company page.
- Needs: nothing new on the backend. It must be live on Vercel before the backend deploy that carries
  SEC-03.
- Done when: on a company's page the Super Admin gives a reason and a session opens; a banner shows the
  company and the time left; the header is sent only by a Super Admin and only while the session is active;
  ending the session, or its expiry, removes the header; a refusal with the code `SUPPORT_SESSION_REQUIRED`
  opens the dialog and no longer shows a broken screen; the session ID is kept in memory and not in the
  browser's storage; the record view works again.
- Measure: a browser test. Without a session the record view is refused and the dialog opens; with one it
  loads; after the session is ended it is refused again.

**FIX-02 · Camera policy and the helpline form** (S, risk: low; frontend repository; **approved 17 December**)
- Goal and tier: two screens do what they say (13.3, rows 2 and 3). Moves no tier.
- Touches: `next.config.mjs` (one header value); `src/features/common/help/help-center.tsx`.
- Needs: nothing. The builder first reproduces both faults.
- Done when: the header allows the camera for the site's own pages and for nothing else; capture is checked
  on one Android phone and one iPhone against a preview deploy, and the result is in the pull request;
  choosing a photo from the gallery still works; the helpline never reports success when nothing was sent.
  The simplest honest form is a contact line built from a support address in the host's settings, with the
  form removed. A backend route that emails the team is a later choice.
- Measure: a browser test reads the header; the phone check is recorded by hand.

**OBS-01 · Logs and error reports** (M, risk: medium; backend repository; **approved 17 December**)
- Goal and tier: when a request fails, a person is told and can find it (13.2). Moves no tier.
- Touches: new `services/observability/logging_config.py`; new `services/observability/errors.py`; new
  `services/routes/observability/routes.py`; `main.py` (one call at start-up, the handler for unhandled
  errors and the new routes; after AG-03); `requirements.txt` and `requirements.lock` if a client library
  is added (after SEC-02); new `tests/unit/observability/test_logging.py`.
- Needs: SEC-04 for the request ID; AG-03 merged first, because of `main.py`; SEC-02 for the lock file.
  `render.yaml` is not touched: the two settings are set in the host's dashboard and named in the runbook.
- Done when: each log line is one JSON object with the time, level, logger, request ID, company, user and
  route; `LOG_LEVEL` is honoured; a filter keeps document text, passwords, codes and keys out of log
  lines; an unhandled error is logged with its trace and request ID, and the response carries a code and
  the request ID and no longer says the account service is unavailable; when `ERROR_TRACKER_DSN` is set,
  unhandled errors go to the tracker with the request ID and without request bodies; a readiness route
  checks the database, for the uptime check to call.
- Measure: a seeded error gives one log line and one tracker event with the same request ID; a seeded
  secret in a log call comes out masked.
- Choice for Jonathan: the tracker. Sentry's hosted free plan has 1 user and 5,000 errors a month.
  GlitchTip takes the same client library and runs on a staging host in about 512 MB `[211]`. A hosted
  tracker receives error text, so it is for demo data only until SAIC agrees.
- Left for a launch: metrics and traces with OpenTelemetry `[210]`.
- **Decided (relayed), 17 December (4.11):** no error tracker until a staging host exists; the choice is made then.
  Until that answer the builder adds no client library, so the two requirement files are not touched. The tracker
  step of "Done when" and the tracker half of the measure wait for it. The planner's note: the error handler calls
  one function that only logs for now, so that a tracker is added in one place.

**OPS-03 · Backups, a restore drill and the runbook** (M, risk: medium; backend repository; **approved 17 December**)
- Goal and tier: a lost database can be brought back, and that has been tried (13.2). Moves no tier.
- Touches: new `.github/workflows/backup.yml`, a file of its own and not the pipeline file; new
  `scripts/ops/backup_db.sh`; new `scripts/ops/restore_drill.sh`; new `docs/RUNBOOK.md`;
  `services/routes/reporting/routes.py` (the three backup routes only; after SEC-04).
- Needs: SEC-04 first on the routes file. Jonathan chooses where the dumps are kept and authorises the
  secret for it, because that is a secret change.
- Done when: a nightly job dumps the database with `pg_dump` `[215]`, encrypts the file and stores it away
  from the database's host, keeping 14 days; a second copy is pulled to a team machine each week, by hand,
  as a step in the runbook; the drill restores the newest dump into an empty database, runs the migration
  check and compares row counts for the main tables; the drill's date, duration and result
  are written in the runbook; the backup routes show the real runs or are removed, and the builder shows
  which (no screen calls them today); the runbook covers who is told, rolling back a deploy, stopping the
  agents, restoring, rotating a secret, a spent Groq allowance, and a suspected breach with who decides and
  the 72-hour clock `[196]`.
- Measure: the drill passes on a dump taken that day, and fails on a damaged one.
- Limit: uploaded documents are in object storage and not in the database. The runbook says how that
  bucket is protected, and the builder confirms what the provider offers.
- **Decided (relayed), 17 December (4.11):** the dumps go to a private store on a free tier that Jonathan creates.
  The coordinator brings two or three options when this package is close. Setting the secret is still his step.

**EVAL-01 · The evaluation sets as a regression check** (S, risk: low; backend repository; **approved 17 December**)
- Goal and tier: a change that makes Ask or the reader worse is caught before it merges (13.2). Moves no
  tier.
- Touches: `.github/workflows/ci-cd.yml` (one new job; after SEC-02); new `scripts/eval_gate.py`; new
  `evaluation/baselines.json`.
- Needs: SEC-02 first on the pipeline file.
- Done when: the pipeline runs `scripts/assistant_eval.py` offline, with no model and a local Postgres in
  the job, and `scripts/lite_benchmark.py` with `--ai off`; the job fails when correct handling or field
  accuracy falls below the recorded baseline; a change to a baseline is a visible line in the pull request;
  the runs with a model stay manual and are recorded in the two existing documents, as today.
- Measure: a copy of the set with one expected answer changed fails the job.
- Limits: the builder confirms that the labelled files are in the repository. If they are not, only the Ask
  set is checked in the pipeline. If the reader's benchmark takes more than a few minutes, it runs nightly.

**LEGAL-01 · Privacy notice and terms pages** (S, risk: low; frontend repository; **approved 17 December**)
- Goal and tier: a tester, and later a customer, can read what the system does with their data. Moves no
  tier.
- Touches: two new public pages; `src/features/public-site/site-chrome.tsx` (the two links); the notice
  text in English and Bahasa Malaysia as content files.
- Needs: GOV-01's policy for the facts; FIX-02 merged first, as frontend packages run one at a time. The
  wording is approved by Jonathan, and by SAIC before a launch.
- Done when: the notice covers what the Act lists: the data, the purposes, its source, the rights of access
  and correction with a contact, who receives it (the hosts and the model provider among them), the choices
  a person has, and whether giving the data is required `[196]`; it exists in both languages; the UAT
  version says that the system holds demo data and that real documents must not be uploaded; the sign-in
  page links to it.
- Not in it: a stored record of who accepted which version. That needs a backend change and is on the
  launch list.
- Measure: both links open; a browser test finds both language versions.

**DOC-03 · Security and AI architecture pages** (S, risk: low; backend repository; **approved 17 December**)
- Goal and tier: two of the five architecture pages in 13.5. Moves no tier.
- Touches: new `docs/SECURITY_ARCHITECTURE.md`; new `docs/AI_ARCHITECTURE.md`; one line for each in
  `AGENTS.md` (after DOC-01).
- Needs: SEC-01 to SEC-04 and GOV-01 merged, so that the pages describe what exists; DOC-01.
- Done when: each page is at most two pages long, describes only what is in the code at that commit, links
  to the existing documents and does not copy them, and names the test that proves a claim where one
  exists.
- Measure: DOC-01's path test also reads these two pages.

**Additions to agreed packages, and two rules. All are decided (relayed), 17 December.** The first was decided earlier
that day. The others followed with "Accept all, start" (4.11). Each is written into its package, and the two rules
into the rules at the top of section 9.

| Where | Addition, decided (relayed) | Why |
|---|---|---|
| SEC-01 | The fix goes into SEC-01. The reset code's lifetime and the email's wording agree. **The code lasts 10 minutes** (4.11), with the attempt limit that already exists | 13.3, row 4. SEC-01 already owns `services/routes/security/routes.py` in round 1, so it adds one line and no file |
| AG-14 | It also writes `docs/AGENT_RUNTIME.md` | 13.5. AG-14 is the documents package and merges after the runtime is built |
| RAG-03 | It also writes `docs/RAG_ARCHITECTURE.md` | 13.5. RAG-03 builds the first store |
| AG-23 | For each model call it also stores the prompt and completion tokens the provider returns, the request ID and an estimated cost from a price table in the settings, and reports them per company | 13.2. The fields follow OpenAI's shape `[212]`; the builder confirms that Groq and Ollama return them |
| OPS-01 | Its uptime check is required and runs from outside the host | A check that runs on the host stops with the host `[217]` |
| Section 9, rule for every package | The pull request adds `docs/specs/<package id>.md`: the package's text, the decisions made while building, and how it was checked | 13.4, point 7 |
| Section 9, rule for every package | The definition of done in 13.4, point 4 | It gathers rules the plan already has into one list a builder can tick |

**The launch list: needed before paying customers, not packaged now**

- **A business and billing.** Decide who the seller is. Then plans, a trial, a payment provider and
  invoices. Service tax applies above RM500,000 a year of taxable services, and e-invoicing is not required
  of a seller below RM3 million `[225][226]`.
- **Sign-up and set-up without the team.** One repeatable path that creates a company, its first admin
  and its starting data, with screens for the CSV imports that exist `[229]`.
- **Limits per company.** Quotas by plan, on top of AG-23's meter.
- **The processor's duties.** A data processing agreement, a breach procedure, a stored record of consent,
  export of a whole company, deletion on the customer's instruction and a retention setting
  `[196][227][228]`.
- **Operations.** Metrics and traces `[210]`, a public status page `[217]`, and a host that SAIC approves.
- **Reach.** Bahasa Malaysia and Chinese screens, an install prompt and an upload queue for phones `[231]`,
  an accessibility check against WCAG 2.2 `[230]`, product analytics `[232]`, and email digests.

**What Jonathan decided, in two relays**

**Decided (relayed), 17 December.** His words, as the coordinator session reported them: "Yes, accept all". He
accepted the coordinator's recommendations. Where that relay did not mention a point, it was marked still open.
**Those points were answered later the same day,** in his words "Accept all, start" (4.11). The table shows both.

| # | Asked | Outcome |
|---|---|---|
| 1 | Which of the nine packages to approve, and whether they join the core slice | **Decided (relayed):** all nine are approved. The relay did not say whether they join the core slice, so they are built in its rounds and counted apart (9.7) |
| 2 | Whether `/api/users` goes behind a support session in SEC-03 | **Decided (relayed):** the planner's reading in 13.3. The builder shows what breaks before `/api/users` is added to the session path list. SEC-03 is deployed only together with FIX-01 |
| 3 | The reset code: 10 minutes, or 60 seconds with the email corrected | **Decided (relayed):** the fix goes into SEC-01, and the code lasts 10 minutes (4.11) |
| 4 | The error tracker: hosted free plan, self-hosted on staging, or none until staging exists | **Decided (relayed), 4.11:** none until a staging host exists, and the choice is made then. OBS-01's builder works without a client library until that answer |
| 5 | Where backups are kept | **Decided (relayed), 4.11:** a private store on a free tier that Jonathan creates. The coordinator brings two or three options when OPS-03 is close. The nightly job still needs the secret before it can run |
| 6 | Whether to commit a `.claude/settings.json` with deny rules | **Decided (relayed), 4.11:** yes. DOC-01 adds the backend's and DOC-02 the frontend's |
| 7 | Whether to approve the five additions and the two rules | **Decided (relayed):** all five additions and both rules are accepted (4.11) |

### 13.8 Limits of this section

- **Nothing was run.** The faults in 13.3 were read in the code. Each fix starts by reproducing the fault.
- **The frontend was read as it stood on 4 December** (`d2c4c47`). It was not fetched again.
- **The Arm check is a resolver run and tag data.** Nothing was built or started on an Arm server.
- **No speed is known for a model on 2 OCPUs.** Every published figure is from a 64-core machine.
- **The legal rows are not legal advice.** Not established: the time allowed for a portability request;
  any official template for a data processing agreement; the content of the Commissioner's Circular
  1/2026, which is an image-only file; and whether an accounting firm that uses the product must register.
- **Prices and free limits are as published on 17 December 2026.** They change.
- **The published builds are each company's account of its own work.** The two independent studies
  disagree with each other.
- **One vendor's pages carried a line addressed to automated readers** (Curlec's documentation, telling
  them to fetch an index file). It was ignored.

---

## 14. Revision 4, the north star: the most capable system we can defend

**Added on 17 December 2026. Research and proposals only.** Jonathan asked, through the coordinator, for
the old scope limits to be lifted: "no need to restrict urself from the past out of scoping rules, we must
think what we can build this more intelligence way and we can build this as close to a workable strongly
ai powered accounting system, be ambitious and as long as we do our research more and more so that we can
be confidence also on how to really make this happens". Two earlier requests are folded in: ideas from a
podcast episode and from a summary of how banks and firms use AI, and an upgrade of the cash projection.

- **How it was done.** The planner read the code on `features` again for every row of 14.3 (backend
  `6b9d108`; the frontend was fetched and is still at `d2c4c47`). Four research agents read published
  sources and saved each page. The planner then found every quote used below in the saved copy.
- **Status.** The section was written as proposals. **Decided (relayed), 17 December:** ten of its packages are
  approved, 19 are approved in principle and three are held (14.9). Two agreed decisions changed with that: the "never
  without a person" list gained a line (4.1), and row 12 of 10.1 was amended.
- **Each capability has a card with the same five parts:** what the best systems do, with sources; how
  we would build it; a confidence rating with its reason; the cheapest test that would raise that
  confidence, with a pass bar; and the biggest risk with its early sign.
- **What "confidence" means here.** High: every part exists or is ordinary code, and no model decides
  anything. Medium: one part is unmeasured for our documents, our users or our hardware. Low: it depends
  on something outside the team, or on a result nobody has published.
- **A spike** is a short, throwaway test that answers one question with a number. It touches no
  production file and ends in a one-page result.

### 14.1 In short

**The north star.** By 2027 AccordAI should be the system in which a Malaysian accounting firm's books
close themselves as far as fixed rules allow, and prove it. Documents arrive by email, from a phone, or
from LHDN's own e-invoice record. Printed, Malay, Chinese and handwritten pages are read on our own
machine, and a page the system is not sure of goes to a person. Every entry is screened. Agents post
what the rulebook allows and prepare the rest. The month-end is a board of steps, and an agent may tick
a step only when its check passes and an evidence pack is attached. The accountant opens a short list of
what needs them, a cash chart they can question, and commentary in which every number comes from the
ledger. The system improves from each correction, and no change goes live until it has beaten the
current version in shadow. People still pay, sign off, and decide everything on the "never without a
person" list.

**What AccordAI already has** (14.3). Of 25 items in the two sources and the re-opened list, it has 4,
partly has 13, has 3 agreed and not yet built, lacks 3, and 2 are not ours or not established. The
missing-document finder, twelve fixed checks on entries, the cash projection, commentary held to
database figures, and the stored position of every extracted value are all in the code today.

**What would make it stand out.** Four things. The first two were not found in any local product read
for 3.6.

1. **An evidence pack for every piece of agent work** (N1): one page and a working paper that a
   reviewer can re-perform in minutes.
2. **A close that agents run as steps, with proof** (N2).
3. **Three outside records checked against the books:** LHDN's e-invoices (N7), the bank, and each
   supplier's own statement (N3). SQL Account and QNE already bring received e-invoices in `[238]`;
   AccordAI would set the three side by side.
4. **Handwritten and three-language reading on our own machine** (N9). The vendors read run theirs
   as hosted services; here the page never leaves the laptop.

**The top ten, by value to an accountant times how surely we can build it** (14.5):

| # | Capability | Confidence |
|---|---|---|
| 1 | N1 Evidence pack for every agent task | High |
| 2 | N2 Close as steps that agents own | High; medium for templates a firm edits |
| 3 | N3 Supplier statement reconciliation | Medium to high |
| 4 | N11 Cash projection, upgraded and visual | High to build; medium that it forecasts better |
| 5 | N10 Learning from corrections | High for the first two levels; medium for the third |
| 6 | N7 Received e-invoices and the LHDN completeness check | Medium to high to build; medium for access |
| 7 | N5 Variance commentary that cannot invent a number | High |
| 8 | N6 Screening every entry, with fewer false alarms | High |
| 9 | N14 "What needs you" digest | High |
| 10 | N4 Accrual and prepayment proposals | High for regular bills; medium for the rest |

**The five spikes to run first** (14.6). They touch no production file, so they can run beside round 1.

| Spike | Question it answers | Pass bar, in short |
|---|---|---|
| SPK-01 | Can a pack be built from today's data, and can an outsider re-perform from it? | Every figure matches; re-performed in 10 minutes |
| SPK-02 | Can we reach MyInvois's test system, and does every field map? | Credentials in a week; 20 documents mapped in full |
| SPK-03 | How well does a model on the 8 GB laptop read handwriting, Malay and Chinese? | Total and date right on 90% of 400 handwritten bills |
| SPK-04 | Does payment history forecast cash better than due dates? | Miss at four weeks at least 20% smaller |
| SPK-05 | Can one user work across companies without a leak, and what must SEC-03 allow for? | Nothing read across the boundary |

**The sequence, as decided on 17 December** (14.7, 14.9).

- **Approved:** the five spikes, and five packages that need no model and join the core slice, which is now 56 (9.7):
  EVD-01 (the pack), AG-34 and FE-06 (the close board), FC-01 and FE-07 (the forecast and its chart).
- **Next, approved in principle:** firm mode first (10.2), then sixteen packages, led by the e-invoice three,
  statement reconciliation and learning from corrections.
- **Held:** three packages: chat channels, reply tokens and sending e-invoices.
- **The count.** 32 packages are defined here: ten are decided, 19 are approved in principle and three are held. With
  everything else in the plan that would be 124, and 141 since the UI track was decided (4.11). That is more than the
  planner expects five students to finish in one
  break, which is why the order matters more than the total.

**What needed Jonathan** was in 14.9: eleven decisions. All are decided. The three first meant for SAIC
he answered himself (10.2).

### 14.2 What changed in the brief, and what did not

**Re-opened.** These were "later" or "out of scope" because of caution or the sprint, and are now planned.

| Capability | Where the old label is | Now |
|---|---|---|
| A close that runs all month | AG-19 is after the core slice, and checks ran at period end | N2. The board is in the core slice (decided, 14.9) |
| MyInvois | 3.8 says not to compete on e-Invoice; 10.1 row 12 puts submission out of scope | Reading received e-invoices is N7, next. Sending is N8, held. Row 12 is amended (decided, 14.9) |
| Forecasting from payment behaviour | Not planned. The projection used due dates only | N11, in the core slice (decided, 14.9) |
| One accountant, many clients | Section 8, "Later"; AG-33 is the only agreed part | N12, first after the core (10.2), sized first by SPK-05 |
| Handwriting, Bahasa Malaysia, Chinese | DATA-03 prints handwritten and multilingual styles, in fonts. No real handwriting is tested | N9, next, after SPK-03 |
| WhatsApp and phone capture | 13.7's launch list names an install prompt only | N13. The web app is next; chat channels are held |
| Models that improve themselves | AG-18 and RAG-02 learn from people's corrections | N10. Three levels next; fine-tuning on synthetic documents only, as an experiment (10.2) |

**Still out, and why.** These are rules or honest limits, not caution.

- **Paying.** AccordAI prepares a payment; a person releases it in the bank. First on the "never" list.
- **A model working out tax.** Tax figures are computed by code or left to software built for it. The
  commentary guard already rejects any mention of tax.
- **Payroll, stock, fixed assets.** Separate products with their own statutory tables. In the close
  they are steps a person signs (N2).
- **Credit scoring, lending and trading** (the banks' uses in the second source). Regulated, and not an
  accounting system's work.
- **Email bodies to a model** (5.15). N14 gives the alternative.
- **Live bank feeds.** Malaysia has no general route yet. Bank Negara issued its open-finance policy
  on 17 November 2026; Maybank's free feed goes only to its partner accounting products `[268]`. Bank
  data still arrives as statement files.

**Fixed, as before.**

- The "never without a person" list (4.1), with one addition decided on 17 December (14.9). The tiers, shadow mode
  and evidence. The security packages. Synthetic data only, until SAIC decides.
- **No paid service without Jonathan's approval.** Three things in this section would cost money, and
  none is proposed without it: a signing certificate for sending e-invoices (about RM1,500 a year
  `[239]`), WhatsApp replies beyond the free allowance `[265]`, and any hosted model beyond Groq's free
  tier.
- **Our real limits.** Five students through the semester break. Groq's free tier. One laptop GPU with
  8 GB, on only in sessions. Oracle's free server, once the account exists. 512 MB on Render.

**Where each capability runs.**

| Place | What runs there | Capabilities |
|---|---|---|
| The backend (512 MB) | Code with no model: packs, the close board, matching, screening, the forecast, the digest | N1 to N4, N6, N7, N11, N12, N14 |
| Groq's free tier | Wording only, from facts the server supplies | N5, the forecast's explanation |
| The AI box (8 GB, in sessions) | Reading page images; embeddings for nearest past lines | N9, N10 |
| The phone's browser | Capture, the picture check, the what-if toggles | N13, N11 |
| LHDN's systems | The test system for the spike; a company's own credentials later | N7, N8 |

### 14.3 What AccordAI has today, against both sources

**Verified** in code on 17 December: backend `origin/features` at `6b9d108`, frontend `origin/features` at
`d2c4c47`. "Agreed" means an approved package that is not built yet. "Goes further in" names the capability
in 14.4.

**Source 1: the podcast episode on how accounting firms use AI** `[233]`

| # | What the firm in the episode does | What AccordAI has today | Status | Goes further in |
|---|---|---|---|---|
| 1 | A vision model reads handwritten cheques, and the AI builds a bulk-import file for the ledger | Printed documents are read by OCR and a text model. A local vision model path exists: `services/extraction/ai/qwen_provider.py` calls `qwen2.5vl:7b` through Ollama on the same machine, for a second reading of seven header fields. Page images go to no outside provider (`docs/AI_SECURITY.md`, control 8); a cloud vision provider is in the code and is off behind three settings. **No handwriting has ever been tested**: the repository has no handwritten test set. A CSV import route exists with no screen (13.3). There is no cheque document type | Partly | N9 |
| 2 | Checks the client's documents against the tax authority's own record, to find documents the client never sent. This is its own status in the workflow, owned by the AI | `services/close/missing.py` finds three kinds of missing document from the bank side: a payment with no document, a cash withdrawal with no receipts, and a regular bill that did not arrive (billed in each of the last 3 months, nothing this period). There is no outside record to check against. The check runs when the page loads; AG-19 (agreed) makes it daily. No status is owned by an agent | Partly | N7, N2 |
| 3 | An audit checklist of 80 to 100 items is worked through by AI. The firm writes down exactly what to verify before a job moves on | `services/close/checks.py` runs nine pre-close checks with a score and a link to fix each. Senior review runs seven checks on posted books (`services/anomalies/detectors.py`). Fraud Shield runs five on documents (`services/insights/fraud.py`). All are fixed rules, with no model. None is a step that an agent owns and ticks, a firm cannot add its own items, and a tick carries no stored evidence | Partly | N2 |
| 4 | Working papers are prepared by AI from a template, with PDF evidence that has highlights and comments. One fixed output format per task | A Monthly Accounting Pack in Excel (`GET /api/reports/month-pack`, built with `openpyxl`), with a commentary sheet. Seven reports that each carry their own checks (`docs/api/report-pack.md`), including a bank reconciliation report. A PDF writer with no outside library (`services/routes/erp/pdf.py`). Every extracted value is stored with its page and box (the `evidence` JSON described in the schema). AG-22 (agreed) exports the agent log for a period. **No working paper per task, and no source page with the evidence marked on it** | Partly | N1 |
| 5 | AI reads the inbox every 4 hours, pulls out to-dos and flags urgent ones on a dashboard | The AI Inbox (`GET /api/inbox`) lists what needs a person, built from the system's own state: fraud flags, close blockers, proposed bank matches, collections. A `notifications` table exists. Email bodies are never given to a model, by rule (5.15) | Partly, from in-app events. Not done from email, by rule | N14 |
| 6 | Work is "built into the walls": it runs on a status trigger and produces a standard document | The agent design in sections 5 and 9: a job queue and scheduler tick (AG-08), lanes, shadow mode, the log. Agreed, not built | Agreed | N1, N2 |

**Source 2: the summary of how banks and accounting firms use AI**

| # | Use | What AccordAI has today | Status | Goes further in |
|---|---|---|---|---|
| 7 | Intake and extraction, including handwriting | Printed invoices, bills and receipts, with each value checked against the page. Malay document titles are recognised (`resit`, `bil`, `nota kredit` in `classify_document.py`). Handwriting and Chinese text: untested | Have for print. Missing for handwriting | N9 |
| 8 | Reconciliation | Bank statement import (CSV and statement files), matching one line to one or many records, reconciliation periods that lock with a sign-off history (migration 019), a bank reconciliation report | Have | N3 |
| 9 | Drafting accruals and recurring adjustments | Nothing drafts a journal today. AG-19 (agreed) saves accrual and recurring journals as drafts, with no detail yet on how they are found. Senior review already knows accrual and prepayment accounts for its balance check | Agreed in outline | N4 |
| 10 | Screening every transaction for duplicates and outliers | Senior review over all posted entries of a period: unusual amount for a supplier, a different account from the supplier's history, round amounts, unusual dates, wrong-side balances, the same payment twice, manual journals on bank or suspense. Fraud Shield: changed bank account, near duplicate, new supplier with a large amount, round amount, one person doing both steps. No Benford test and no single risk score per entry | Have | N6 |
| 11 | Drafted variance commentary | `GET /api/insights/commentary`: the server builds a fact table (this month, last month, the 3-month average, top movers), a model writes 3 to 5 paragraphs using placeholders only, and the server rejects any answer with a digit outside a placeholder. It compares months. It does not explain a variance account by account, and there is no budget | Partly | N5 |
| 12 | Cash-flow forecasting and advice | `GET /api/insights/overview` gives a projection: bank and cash balance plus open receivables and payables by recorded due date, in buckets (overdue, 1 to 30, 31 to 60, 61 to 90, later), with 30, 60 and 90 day horizons and a separate bar for items with no due date. The charts are plain SVG with no chart library (`charts.tsx`). Nothing is learned from how customers actually pay | Partly | N11 |
| 13 | Banks: fraud and anomaly monitoring | Rows 3 and 10. Median-based anomaly flags on the monthly trend (`anomalyMethod` in the overview) | Have | N6 |
| 14 | Banks: a "personal CFO" assistant | Ask AccordAI answers from the books through fixed tools, with a test set of 116 questions (`docs/ASSISTANT_EVAL.md`). It cannot run a forecast or a what-if | Partly | N11, N5 |
| 15 | Banks: credit scoring and trading | None | Not ours | Stays out: 14.2 |
| 16 | People handle exceptions only | Every document is reviewed by a person today. The tier and lane design (4.1, 5.5) is agreed and not built | Agreed | Core slice |
| 17 | Data lineage | The page and box behind each value; the audit log; the trace routes (`/api/trace`). The agent log with a hash chain is agreed (AG-01, AG-03) | Partly | N1 |
| 18 | Governance | `docs/AI_SECURITY.md` lists the controls. GOV-01 and the security packages are agreed (4.10) | Partly | Core slice |

**Capabilities the new brief re-opens** (14.2)

| # | Capability | What AccordAI has today | Status | Goes further in |
|---|---|---|---|---|
| 19 | Continuous close | Close checks on request; the close assistant drafts the request to the client and never sends it | Partly | N2 |
| 20 | MyInvois | Six fields for a validated e-invoice are in the field catalogue (`myinvois_uuid`, `myinvois_long_id`, `myinvois_qr_payload`, validation time and reference, item classification). A consolidation record sits behind `ENABLE_MYINVOIS_PREP`; its own note says documents are prepared only, never submitted. No call to the MyInvois API | Partly | N7, N8 |
| 21 | Forecasting from payment behaviour | Row 12. No days-to-pay figure is computed anywhere in `services/` | Missing | N11 |
| 22 | Working across many client companies | A user belongs to one company (`users.tenant_id`). Only the Super Admin crosses companies, through a support session with a reason (13.3). AG-33 (agreed) adds one overview screen for SAIC | Missing | N12 |
| 23 | Reading Bahasa Malaysia and Chinese | Row 7. The OCR runs two small PP-OCRv6 models (`services/extraction/ocr/rapidocr_runner.py`). Which languages they cover was not checked on their model card. The document classifier knows Malay titles | Not established | N9 |
| 24 | Capture by WhatsApp or phone | Upload in the browser. Email intake is agreed (5.15). The camera is blocked by a header (13.3). No web-app manifest, so a phone cannot share a photo to AccordAI. WhatsApp appears only as a channel a person records after sending a reminder by hand | Missing | N13 |
| 25 | Models that improve from corrections | Account suggestions are counted from the company's own posted bills, with no model (`docs/api/account-suggestions.md`). AG-18 and RAG-02 (agreed) add supplier memory and same-supplier examples. Nothing retrains a model | Partly | N10 |

**What this shows.** AccordAI already has more of the two lists than either source assumes: the missing
document finder, three sets of checks, the projection, the commentary held to database figures, and the
position of every value on its page. What it lacks is the part the episode says matters most. The work
does not run by itself on a status, and it does not leave a fixed pack that a reviewer can check in
minutes. Those two (N1 and N2) are also the cheapest to add, because the checks and the stored positions
exist.

### 14.4 The capabilities, one card each

Fourteen capabilities, grouped by subject. Each card gives the evidence, how we would build it, a
confidence rating with its reason, the cheapest test that would raise that confidence, and the biggest
risk with its early sign. **Every "how we would build it" is a proposal.** Vendor figures are marked as
claims. The ranking is in 14.5 and the tests are collected in 14.6.

**The cards are kept as they were written.** Where a card differs from a decision in 14.9 or 10.2, the decision holds.
Two examples: no Telegram bot is built, and no samples come from SAIC.

**N1 · An evidence pack for every piece of agent work**

- **What the best systems do.**
  - The episode's rule is that the answer is worthless without the documentation, and that a firm
    should agree one fixed output format per task so nobody spends the day marking the AI's homework
    `[233]`.
  - **The standards say what a pack must let a reader do.** Audit documentation must let "an experienced
    auditor, having no previous connection with the audit" understand the work, and must record what was
    tested, who did it and who reviewed it `[250]`. For the work an accounting firm does when it prepares
    a client's accounts, the file must hold "a record of how the compiled financial information
    reconciles with the underlying records" `[250]`. Evidence "from independent sources outside the
    entity" counts for more than the entity's own `[250]`.
  - **Tools link each figure to its place in a document.** DataSnipper's references between a cell and
    a region of a document "are stored directly in the workbook" `[254]`. BlackLine logs "every action,
    decision, and justification in an unalterable audit trail" (vendor) `[251]`.
  - **Reviewers lean on AI drafts.** In a field study accountants "tend to still follow AI's
    suggestions" `[252]`. In an experiment with research staff at Accenture, marking only the likely
    errors raised the share of omissions caught from 17% to 54% at no significant cost in time, while
    marking everything cost time `[253]`.
- **How we would build it.**
  - **One fixed template per task.** First: bank reconciliation, the supplier balances against the
    payables account, the customer balances against the receivables account, a posted bill, and a close
    step. Later: a supplier statement (N3) and an accrual (N4).
  - **Two files.** A one-page PDF: the task, the period, the conclusion, the exceptions first, a box
    that says what was *not* checked, which evidence came from outside (the bank, LHDN) and which from
    the books, the agent that prepared it, the person who reviewed it, and the pack's hash. And an Excel
    working paper: a summary, every line, the exceptions, the source of each figure (document, page and
    box), and the tie-out sums left as live formulas so a reviewer can re-add them.
  - **The page with the evidence marked.** The position of every extracted value is already stored
    (14.3, row 4). The pack draws those boxes on the page image.
  - **No model writes a figure.** In the first version no model is used at all. Every figure is read
    from the database, and the same input gives the same bytes, so the hash can be checked again later.
    The hash goes in the agent log (AG-03).
  - **Mark doubt, not everything.** Only exceptions and low-score items are highlighted, following the
    experiment above.
  - It uses libraries the backend already has (`openpyxl`, `Pillow`, `pypdfium2`) and runs on the
    backend.
- **Confidence: high.** Every input exists, nothing depends on a model, and the format is a design
  choice we control.
- **Spike: SPK-01.** Build the bank reconciliation pack for the KNT demo company for one period, by
  script. Pass: every figure equals the reconciliation report's figure, checked by code; a teammate who
  did not build it re-performs the reconciliation from the pack alone in 10 minutes or less and reaches
  the same difference; it is built in under 5 seconds for 500 bank lines; and a second run gives
  identical bytes.
- **Biggest risk.** A pack that looks authoritative is signed without being read. The early sign: in
  UAT, a wrong match planted in the synthetic world passes review unnoticed. The UAT kit should plant
  some.

**N2 · A close that runs all month, as steps that agents own**

- **What the best systems do.** Every product read works the same way: the agent prepares, a person
  approves, and everything is logged. The details differ.
  - FloQast: "an accountant signs off before it runs" `[251]`. Microsoft: "The agent doesn't run until
    you confirm the settings", with one recommended action per exception and daily or monthly limits
    `[251]`.
  - Digits turns plain-English instructions into checks that are "deterministic, auditable, always on",
    and sends exceptions to a checklist `[251]`.
  - Xero's month-end agent goes from reconciliation status to "manual journal entries for prepayments
    and amortization", then gives "a complete account of its actions to review and accept" `[251]`.
  - **Figures.** Across 2,300 organisations the median monthly close took 6.4 days, the best quarter
    4.8 or less and the slowest quarter 10 or more `[252]`. A field study of 79 small and medium firms
    found AI use came with "A 7.5 day reduction in monthly close time" `[252]`. The trade press warns
    that vendors' "90 percent" figures "are marketing figures until your client's own data reproduces
    them" `[252]`, which is the reason for shadow mode.
  - **A usual checklist** has eight steps: capture and code; reconcile bank; reconcile payables and
    receivables, including "matching vendor statements"; "Post accruals and prepayments"; fixed assets;
    payroll; statements and variance analysis; final review and lock `[252]`.
- **How we would build it.**
  - **A close board** for each company and period. Each step has an owner (an agent or a person), a
    status (not started, waiting on the client, agent working, needs a person, done), a due day counted
    from period end, and a link to its evidence pack (N1).
  - **Steps come from a template the firm can edit.** A step is either a check written in code (the
    nine in `services/close/checks.py` are the first) or a statement a person signs. Fixed assets and
    payroll, which AccordAI does not do, are steps a person signs.
  - **A status change is the trigger.** When a step turns done, the next agent job is queued (AG-08).
    The checks also run daily through the month (AG-19, agreed), so period end is a review.
  - **Code decides a tick, never a model.** An agent marks a step done only when its check passes and
    a pack is attached. It cannot tick a step a person signs, and it cannot sign off the period; that
    stays with the local admin, as today.
  - **Measures:** days from period end to ready for sign-off; the share of steps done by agents with a
    pack; and steps a reviewer re-opened.
- **Confidence: high for the board and the coded steps, medium for firm-edited templates.** The checks
  exist and run without a model. A template editor is new screen work.
- **Spike.** For a past period of the KNT books, compute each step's status as it stood on each day,
  from stored timestamps. Pass: no step shows done on a day when the books say it was not; and the day
  the period became ready is reported.
- **Biggest risk.** An agent ticks a step that is not done. One false tick costs more trust than ten
  missed ones. The early sign is the re-open rate; a false tick in the labelled world stops the lane.

**N3 · Supplier statement reconciliation**

- **What the best systems do.** "It is the only AP control that can find an invoice you never received"
  `[255]`. Statements arrive "as PDFs or images rather than data", and the supplier's cut-off "almost
  never matches your close date" `[255]`. The usual causes of a difference are timing, an invoice
  posted to the wrong supplier, and a credit note not yet entered `[255]`. Dext, Basware and Medius
  match statement lines to the ledger. Dext flags "what is absent, what is there twice and what does
  not agree" and claims "over 99% accuracy" `[255]`. No independent accuracy figure was found.
- **How we would build it.**
  - Statements are recognised today and set aside, because they must never be posted as bills.
  - **Read** each statement line: date, reference, amount, running balance. **Match** it to the
    supplier's ledger by invoice number, exact and then with prefixes and leading zeros removed, and
    then by amount and date. The matching is fixed code.
  - **Four lists and a tie-out:** on the statement and not in the books (a missing bill, which joins
    the missing-document finder as its third source after the bank and LHDN); in the books and not on
    the statement; amounts that differ; payments not yet shown by the supplier. Then the statement
    balance against our balance, with the differences listed.
  - It changes nothing in the ledger, so it is tier 1. Its output is an evidence pack (N1). A missing
    bill becomes a chaser (AG-19). And, as the source says, "Never pay directly off a supplier
    statement" `[255]`.
- **Confidence: medium to high.** The matching is simple. Reading statement tables in real layouts,
  over several pages, has not been measured here.
- **Spike.** 30 synthetic statements in three layouts, generated from the world's ledgers with planted
  differences. Pass: at least 95% of lines read correctly; every planted difference found; and no
  statement called reconciled when it is not.
- **Biggest risk.** Real statements are messier than ours. The early sign is the first five real ones,
  with names removed, if SAIC can share them.

**N4 · Accrual and prepayment proposals**

- **What the best systems do.** Rillet proposes accruals from "historical data and patterns" with a
  stated reason and an approve-and-post step `[256]`. Digits drafts a schedule when a transaction looks
  like it needs one, shows its assumptions, and posts monthly after approval `[251]`. Trintech tracks how
  accurate its own estimates were "by preparer, account and methodology" `[251]`. Ramp reverses its
  accruals automatically and posts one only after a user chooses to `[256]`. In Malaysia, statements
  under MPERS or MFRS "are built on the accrual basis" `[256]`; MFRS 101 says an entity prepares them
  "using the accrual basis of accounting" `[256]`.
- **How we would build it.** Three signals, all found by code.
  1. **A regular bill has not arrived by period end.** `services/close/missing.py` finds these already
     and knows the usual amount. Proposal: accrue the usual amount, marked as an estimate.
  2. **A bill dated after period end is for a service inside it.** This needs two new fields, the start
     and end of the service period, read from the page and checked against it like any other value.
  3. **A bill covers more than one period**, such as a year's insurance. Proposal: a prepayment and a
     schedule of monthly releases.
  - Every proposal is a draft with its reason and its evidence. A person posts it as themselves (AG-19).
    A setting hides proposals under a chosen amount.
  - **A point for Jonathan.** An accrual is reversed next period, and "reversing an approved entry" is
    on the "never without a person" list. The planner proposes that the reversal is prepared as a
    draft that needs one click, and is never posted by the agent.
  - The system records how close each estimate was to the bill that later arrived, as Trintech does.
- **Confidence: high for signal 1, medium for signals 2 and 3.** Signal 1 reuses a working detector.
  Reading service periods from bills is untested.
- **Spike.** Print a service period on 100 bills of the synthetic world. Pass: the period is read
  exactly on at least 90; of the proposals raised, at least 90% are ones the world's truth agrees with,
  and at least 80% of the true ones are found.
- **Biggest risk.** Too many weak proposals, so accountants stop opening them. The early sign: in
  shadow, fewer than half are accepted without edits.

**N5 · Variance commentary that cannot invent a number**

- **What the best systems do.**
  - Snowflake's own accounting team: "AI only writes the narrative. Thresholds, drivers and
    calculations run as rules-based SQL", under the rule "no evidence, no sentence". It reports
    commentary in "under 5 minutes per account, down from 2 to 4 hours" (its own figure) `[257]`.
  - FloQast takes rules such as "Always explain amounts above $10,000" `[257]`. NetSuite warns that its
    summaries "may differ each time" `[257]`.
  - **Why the numbers must come from code.** In a 2023 test on questions about company filings,
    GPT-4-Turbo with retrieval "incorrectly answered or refused to answer 81% of questions" `[258]`. A
    2025 study still found "10–20% error rates on multi-step numerical reasoning" `[258]`. On
    spreadsheets the best model scored 82.4%, and 48.6% on the largest `[258]`.
- **How we would build it.** AccordAI already works the way Snowflake describes (14.3, row 11). The
  additions:
  - **Account by account**, against last month, the three-month average and the same month last year,
    and against a budget once one can be imported.
  - **The server finds the drivers, from a closed list:** a new supplier or customer; more or fewer
    documents; a higher or lower average amount; a one-off item; a bill that fell in a different month;
    a regular bill that is missing. Each driver is a fact with the entries behind it.
  - **The model only words those facts,** with placeholders, under the existing check that rejects any
    digit outside a placeholder. A sentence with no driver behind it is rejected too: no evidence, no
    sentence.
  - Thresholds, in ringgit and in percent, decide which variances are explained. The accountant edits
    and approves; the text goes into the Monthly Accounting Pack as now.
- **Confidence: high.** The guard is in production code. The new part is arithmetic.
- **Spike.** Plant causes in months of the world: a one-off repair, a missing rent bill, a price rise.
  Pass: the first driver named is the planted cause in at least 90% of cases; fewer than 10% of model
  answers are rejected; no wrong figure, which the design makes impossible and the test confirms.
- **Biggest risk.** A fluent sentence that gives a cause the data does not show, such as "seasonal
  demand". The early sign is any sentence in testing that names a cause outside the closed list.

**N6 · Screening every entry, with fewer false alarms**

- **What the best systems do.** The revised fraud standard asks auditors for evidence about "the
  completeness of the population of all journal entries" (the wording of the exposure draft) `[259]`.
  ICAEW lists what to look at: journals at cut-off and reversals, large amounts, unusual codes, senior
  people, "unexpected times"; and it warns that with software "It will not be sufficient to record: 'We
  tested what the software told us to.'" `[259]`. Benford's law needs "1,000 records or more", or it
  gives "too many false positives" `[259]`. A learned detector on two real ledgers scored F1 of 32.93
  and 16.95, so most of its alerts were false `[259]`. No commercial tool publishes its false-alarm
  rate.
- **How we would build it.** AccordAI has twelve fixed checks on entries and documents already (14.3,
  row 10). They explain themselves, which is what ICAEW's warning asks for. Add four things:
  - **Two checks that our own limits make necessary:** an amount just under an approval limit, and one
    purchase split across bills to stay under it.
  - **Journals at unexpected times** and to accounts that are rarely used.
  - **One risk score per entry**, the sum of its flags, with the reasons shown. AG-17 (agreed) already
    sorts the daily batch by risk; this gives it one number to sort on.
  - **Count how often each check is right.** A person already answers "Looks fine" or "Needs follow-up"
    on each finding. Report that share per check, and retire or tune a check that is mostly noise.
  - Benford's test is offered only for an account with at least 1,000 entries, which few small
    companies have.
- **Confidence: high.** These are small additions in a module that exists.
- **Spike.** None needed. The measure is each check's share of findings marked "Needs follow-up".
- **Biggest risk.** Alarm fatigue. The early sign: a check whose findings are dismissed nine times in
  ten.

**N7 · Bills that arrive as validated e-invoices, and a completeness check against LHDN's record**

- **What the best systems do.** Two Malaysian products already pull the e-invoices that suppliers issued
  to a company. SQL Account syncs them "going back to 1 Aug 2024", repeats every 30 minutes, and marks a
  document "Missing" when it "exists in MyInvois portal, but does not exists in your accounting document
  entry" `[238]`. QNE downloads them month by month and turns each into a purchase document, mapping
  "Supplier Info, Supplier Inv#, amounts, Item Descriptions, Qty, UUID, validation date" `[238]`. This is
  the Malaysian form of the episode's check against the tax authority's record.
- **What LHDN allows (verified in the SDK pages).**
  - `GET /api/v1.0/documents/search` with `invoiceDirection=Received` lists them. One call covers at most
    31 days, 100 documents a page and 10,000 in all, at one request every 5 seconds `[234]`.
  - The list gives the supplier's TIN and name, the supplier's own invoice number, the UUID, the long ID,
    the issue and validation times, the totals and the status. Currency and line items come only with
    the full document, `GET /api/v1.0/documents/{uuid}/raw`, at 60 requests a minute `[234]`.
  - A receiver sees a document only once it is Valid or Cancelled `[234]`.
  - **A service provider cannot do this for its clients.** "Intermediaries are not permitted to access
    or retrieve … e-Invoices received by taxpayers" `[235]`. Each company registers its own system in
    the MyInvois Portal under "View and Register ERP" and gets a client ID and secret `[235]`. A token
    lasts 60 minutes and belongs to one taxpayer `[234]`.
  - LHDN says the search call "shouldn't be used for ERP system reconciliation", and of the full
    document, "maintain a local copy" `[234]`. So the design is: fetch each window once, keep our own
    copy, and run every check on the copy.
  - A notification call reports "Document received" and "Document cancelled" `[234]`, which tells us
    when to fetch.
  - The buyer may ask to reject an e-invoice "within 72 hours from the time of validation", and the
    supplier may cancel in the same window `[132]`.
- **How we would build it.** Proposal.
  - **A read-only client.** It has four calls: log in, search, get a document, get notifications. The
    same token could also submit, cancel or reject, so those calls are not written at all, and
    "submitting, cancelling or rejecting an e-invoice" joins the "never without a person" list.
  - **One secret per company.** Stored encrypted in the database with the key in an environment
    variable, shown to nobody after it is saved, and never logged. This is new: today every secret is an
    environment variable.
  - **A sync job** on the agent queue (AG-08): once a day for the open window, and when a notification
    arrives. It stores the raw document and never asks LHDN twice for the same one.
  - **No reading step.** The stored document is structured (UBL), so the supplier, number, date, lines,
    tax and totals are copied into a bill, with no OCR and no model. For this share of bills the reading
    accuracy is the supplier's own data. A new supplier still needs a person (4.1).
  - **The completeness check**, a new source beside the missing-document finder (EINV-03, 14.8):

    | Finding | Strength | What happens |
    |---|---|---|
    | An e-invoice with no bill in the books | Strong | A missing-document item, with the bill ready to accept |
    | A bill's identifier or amounts match no stored e-invoice | Strong | A hold, as an authenticity signal (SEC-08) |
    | A supplier that normally sends e-invoices sent a bill without one | Moderate | A note on the bill |
    | An e-invoice cancelled after its bill was posted | Strong | An alert, and a reversing draft for a person |

  - **A 72-hour queue.** New e-invoices from an unknown supplier, duplicates and amounts unlike the
    supplier's history are shown first, with the hours left to ask for a rejection. A person does the
    rejecting, in the portal.
  - **With no credentials at all:** a person uploads the XML or JSON files downloaded from the portal,
    and the same mapping runs. An uploaded file is "unconfirmed" until the sync finds its identifier in
    LHDN's record, because anyone can write such a file. The guideline says buyers can retrieve "XML /
    JSON, either one-by-one or in package" `[132]`. Whether that covers e-invoices a supplier sent
    through the API was not established.
  - **For UAT:** a simulator that answers in the SDK's documented shapes from the synthetic world's
    truth. DATA-03 already prints e-invoices with a QR code.
  - It runs on the backend. Nothing here needs a GPU or a model.
- **What it will not find, and we must say so.** Suppliers with turnover under RM3,000,000 are exempt
  `[132][237]`. A consolidated e-invoice is addressed to the general TIN "EI00000000010", so it never
  reaches the buyer `[236]`. Until 31 December 2027 the smallest suppliers may consolidate everything and
  may refuse an individual e-invoice "even if the buyer … has made a request" `[236]`. A foreign
  supplier's purchase is a self-billed e-invoice that the buyer issues `[236]`. So "no e-invoice for
  this bill" proves nothing by itself, and the bank-side check stays.
- **Confidence: medium to high for the build, medium for reaching the real system.** The calls are
  documented and two local vendors ship the feature. But the sandbox needs "your company" registered on
  the pre-production portal `[235][240]`, and whether a student team can register was not established.
- **Spike: SPK-02.** Get sandbox credentials within one week. If the team cannot, ask whether SAIC will
  register a sandbox profile; if neither, build against the simulator and label the real API as
  unverified. With credentials: 20 documents issued by a second sandbox taxpayer; every mandatory field
  maps to our bill; a 31-day window of 200 documents syncs inside the rate limits in under 20 minutes;
  no secret appears in any log.
- **Biggest risk.** A company's MyInvois secret leaks from our database. It can submit and cancel in the
  company's name. The early sign is any log line, error report or API response that contains one, which
  a test seeds and searches for (as OBS-01 does for other secrets).

**N8 · Sending sales e-invoices to MyInvois**

- **What the best systems do.** The local ledgers bundle e-invoice submission, and it is one of the
  features AccordAI loses on today (3.8).
- **What LHDN requires (verified).** Documents are UBL in JSON or XML. Version 1.1 carries a digital
  signature; version 1.0, without one, stays allowed "until such time as [LHDNM] issues an official
  notice concerning the retirement of version 1.0" `[235]`. "For submission through API, an organisation
  digital certificate is required", from a certificate authority in Malaysia `[235]`. One sells it at
  RM1,500 a year `[239]`. A service provider "can use their own certificate to submit document for all
  their customers" `[235]`. The issue date must be within 72 hours before submission `[235]`.
- **How we would build it.** Proposal. The ERP module already issues invoices and keeps a consolidation
  record that submits nothing (14.3, row 20). The steps are: build the UBL document from an issued
  invoice by fixed code; validate it against the SDK's rules before sending; a person presses Submit;
  store the UUID and long ID in the six fields that exist; print the QR code on the PDF. An agent may
  prepare and validate. It never submits (N7).
- **Confidence: low to medium.** The format is documented in detail. The blockers are outside the code:
  a certificate needs a registered organisation and money, and the SDK's release notes list nine changes
  in 2026 `[235]`, so the feature needs upkeep.
- **Spike.** After SPK-02 only: in the sandbox, submit 10 documents in version 1.0 and have all 10 come
  back Valid. No certificate and no cost. Whether the sandbox accepts a test certificate for version 1.1
  was not established.
- **Biggest risk.** A wrong e-invoice reaches LHDN in a client's name. The early sign is a validation
  failure rate above zero in the sandbox on documents our own check passed.
- **Place: stretch.** It needs SAIC as the registered party and Jonathan's approval of any cost.

**N9 · Reading handwriting, Bahasa Malaysia and Chinese, on our own machine**

- **What the best systems do, and how well.**
  - **Handwriting in real conditions is not solved.** On 500 real handwritten documents "the best model
    achieves only 71.85% overall", against 77.09% for people, and "63–91% of model errors are
    prior-driven": the model writes what it expects, not what it sees `[241]`. A second study finds "a
    ceiling around 0.80 persists even for the strongest models", with digits the easiest class `[241]`.
  - **Models tidy up what was written.** A third study names this "hallucinated correction" `[241]`. For
    us that is the worst case: a neat, plausible, wrong amount.
  - **Cheques are closer.** A large hosted model on 110 real cheques had a character error rate of about
    5% on the date and the amount `[249]`. Three hosted models on 124 handwritten cheques ranged from
    49% to 96% with both amounts exact `[249]`, so the model chosen matters more than the method.
  - **Small open models now fit our GPU.** Under Ollama, Qwen3-VL is 3.3 GB at 4 billion parameters and
    6.2 GB at 8 billion `[243]`. The 8B model scored 0.79 on the second test above, which is of
    Japanese text, and had "the strongest aggregate score" on a third `[241]`. Today's code calls the
    older `qwen2.5vl:7b`.
  - **Printed Malay reads as well as English.** On a South-East Asian test, one small open reader scored
    0.087 on Malay against 0.108 on English, where lower is better `[242]`. No test of receipts that mix
    Malay and Chinese was found, and no public Malaysian receipt set with a licence we can use.
  - **Phone photos cost accuracy.** One 7B model fell from 93.9 to 79.8 when the same pages were
    photographed in real conditions `[244]`.
  - **A model's own confidence is a poor guide.** It separates right from wrong readings with a score
    of 0.54 to 0.74, where 0.5 is a coin toss. Combining image quality, layout, arithmetic ("net + tax
    = gross; items vs. total") and a second model raised that to 0.91 to 0.99. At a 10% error target,
    the first lets through 0.1% to 7.0% of fields and the second 39% to 71% `[245]`.
  - **Vendors.** Dext claims "over 99% accuracy … including handwritten and crumpled ones" `[248]`. It
    is a claim; no independent test of it was found. Google, Microsoft and Amazon publish no figure.
- **How we would build it.** Proposal.
  - **Images stay on our machine.** The reader is a vision model on the AI box (6.3). Control 8 of
    `docs/AI_SECURITY.md` is unchanged, and the cloud vision provider stays off.
  - **Two readings, never one.** The OCR engine and the vision model read the page separately. Qwen3-VL
    4B is the first choice because it leaves room on 8 GB; 8B is the step up.
  - **A check that does not trust the model.** Each field gets a score from: agreement between the two
    readings; arithmetic (lines add up to the total); format (a real date, inside a sensible range); a
    picture-quality score; and the supplier's history (is this amount usual?). Fields under the bar are
    shown to the person with the picture beside them.
  - **Never tidy an amount.** The prompt asks for what is written and allows "unreadable". When the two
    readings differ, the field is left empty and both are shown.
  - **A rule, not a hope.** A handwritten document is tier 3. It cannot enter a tier 2 lane, whatever
    its score, until real samples from SAIC's clients pass the same test.
  - **Languages.** BOX-02 (agreed) compares readers on the synthetic world. It gains Malay and Chinese
    document styles and mixed receipts, printed by DATA-03. Which languages today's OCR model
    (`PP-OCRv6_rec_small`) covers was not checked on its model card.
  - **Test data has to be real handwriting.** Generated handwriting helps a little and does not
    replace real samples: "there is still a gap between genuine and synthetic data" `[249]`. The cheap
    way: print lists of bills from the synthetic world, have the team and volunteers
    write them into blank cash bill books, and photograph them by phone. The values are already known,
    so the labels are free, and no real client data is involved.
  - **Where it runs.** On the Katana, in batch, while it is on (6.3, mode 1). When it is off,
    handwritten documents wait for a person, as today. A production service would need a GPU host,
    which is a cost question for later and not part of this plan.
- **Confidence: medium for totals and dates on handwritten bills, low for handwritten names and item
  text, high for printed Malay, medium for printed Chinese.** No published figure covers a small local
  model on handwritten Malaysian cash bills, and no speed has been published for an 8 GB laptop GPU.
- **Spike: SPK-03.** 400 handwritten cash bills written by at least 8 people, 100 printed Malay
  documents and 100 Chinese or mixed ones. 400 is the size at which 90% and 95% can be told apart: the
  95% interval is about 3 points either way. Pass: total and date each at least 90% exact on
  handwriting; the fields the check marks "sure" are at least 98% right and cover at least half of all
  fields; at most 20 seconds a page; fits in 8 GB with nothing else loaded. And one more test: 40 bills
  with a deliberate adding mistake, where the reading must report the wrong total exactly as written,
  40 times out of 40. If totals come in under 80%, handwriting stays "a person types it, the system
  files it".
- **Biggest risk.** The model "corrects" a handwritten figure and a person approves the neat version.
  The early sign is the 40-bill test: one tidied total is a fail.

**N10 · A system that gets better from the firm's own decisions**

- **What the best systems do.**
  - **Use the company's own history.** In Intuit's published test, a model trained on all companies
    put a transaction in the right category 36.07% of the time. The nearest similar transactions in the
    company's own history gave 65.80%, and their best model 68.67% `[246]`. The same paper warns that a
    separate trained model per company "introduces significant overhead and risks of overfitting".
  - **Show the reader similar documents it got right before.** Choosing examples for each document, and
    not a fixed set, raised field accuracy on a receipts set from 82.35 to 95.80 `[246]`.
  - **Fine-tuning works on what it has seen, and fails outside it.** One study lifted a 3B vision model
    from 0.847 to 0.983 on cheques. On cheques from a different year, "all 400 OOD predictions are
    '06/05/2024'": it had memorised a date `[247]`. That run took "6–14 GPU-hours" on a data-centre GPU.
  - **Learning can be attacked, and reviewers get lazy.** "250 poisoned documents similarly compromise
    models across all model and dataset sizes" `[247]`. In a study of 2,784 people, reviewers accepted
    more wrong suggestions when correcting took effort `[247]`. Google's checklist for production models
    asks that they are "tested via a canary process" and "can be quickly and safely rolled back" `[247]`.
- **How we would build it.** Proposal, in four levels. Nothing here retrains a model in the core slice.
  1. **Agreed already.** Supplier memory that learns from people only (AG-18), same-supplier examples
     for the reader (RAG-02), and account suggestions counted from the company's posted bills.
  2. **Nearest past lines vote for the account.** For a supplier with no history, find the most similar
     approved lines in this company's books by embedding (the store in RAG-03) and let them vote. It
     needs no training, it explains itself ("three similar lines went to 6100"), and it improves with
     every approval. This is the method that came within three points of Intuit's best.
  3. **Every change must win in shadow.** A new prompt, example set, reader or model is replayed on the
     labelled world and the question set (EVAL-01, proposed). It then runs beside the current one in
     shadow. A person promotes it only if no lane gets worse, and the old one stays one switch away.
     This is how the system improves itself without changing itself.
  4. **Stretch: fine-tune a small reader on the box.** Only on real corrected documents, which means
     only after SAIC agrees a host. Fine-tuning on the synthetic world would teach the model the
     world's own styles, which is the memorising failure above.
  - **Guards.** Learn only from entries a person approved. Count a correction more than an unedited
    approval. Every learned item keeps who taught it and when, and can be removed (AG-18). A lane still
    needs its own shadow evidence, whatever was learned.
- **Confidence: high for levels 1 and 2, medium for level 3, low for level 4.** Levels 1 and 2 need no
  training. Level 3 is discipline more than technology. For level 4, no measured vision fine-tune on an
  8 GB GPU was found.
- **Spike.** Replay the world's months in order. For month *m*, suggest accounts using months before
  *m* only. Pass: accuracy rises month by month; by month 6 the first suggestion is right at least 85%
  of the time for repeat suppliers; and for new suppliers the nearest-lines vote beats today's counting
  by at least 10 points. It needs DATA-01 to DATA-05 and RAG-03 first.
- **Biggest risk.** A wrong approval teaches a wrong habit, and it repeats quietly. The early sign is a
  supplier whose suggested account changes after a single approval; AG-24's nightly sweep can list them.

**N11 · The cash projection, upgraded and made visual**

AccordAI has a cash projection today (14.3, row 12). This card upgrades it. It stays a projection, not a
prediction, and the basis stays printed under the chart.

- **What the best systems do.**
  - **Treasury teams run a weekly 13-week forecast** by the direct method, and keep it honest by
    checking it: "Weekly actuals flow back into the model, variances are analyzed and assumptions are
    refined" `[260]`. Money going out is "largely predictable"; receipts are where the doubt is `[260]`.
  - **Small-business tools use each customer's own habit.** Float "measures how many days after the due
    date each customer typically pays", from three to twelve months of paid invoices, and "applies each
    customer's average to new invoices" `[262]`. Xero "suggests an expected payment date based on a
    customer's previous behaviour" `[262]`. NetSuite shows no prediction until a customer has "at least
    12 weeks of payment history and at least 50 paid invoices" `[262]`.
  - **Research.** Two bank studies predicted late or on time with 77% and 81% accuracy, from 175,552
    and 91,562 invoices `[261]`. A 2024 model with an adjustment for each customer beat the due date,
    a time-series forecast and a classifier, on 9,932 invoices from 401 customers, using only customers
    with "a minimum of three invoices" `[261]`.
  - **Nobody publishes how accurate these tools are.** The one survey figure found: "65% of treasurers
    report not having highly accurate 13 weeks' forecast" `[260]`. Percentage errors are "infinite or
    undefined" in a week with no cash, so a forecast should be tested "on a rolling forecasting origin"
    with a measure that survives zero weeks `[260]`.
- **How we would build it.** No model produces a figure. Everything below is arithmetic on the ledger.
  - **Thirteen weekly buckets** from today, in place of the ageing buckets.
  - **Two lines, shown apart.** *Committed* is what the recorded due dates say: today's projection.
    *Expected* moves each open invoice and bill by that customer's or supplier's usual days late.
  - **The usual days late** come from settled invoices: the date the payment was allocated, less the
    due date. The median is used, because one very late invoice moves an average too far `[262]`. With
    five or more settled invoices a customer's own median and quartiles are used; with fewer, a blend
    with the company-wide median, weighted n/(n+k); with none, the company-wide median. **The blend is
    our own rule:** no source read says how to treat a customer with no history.
  - **Recurring items not yet billed.** The rent and utility bills that `services/close/missing.py`
    already knows are added to the weeks they usually fall in, marked "expected, not yet billed".
  - **A minimum-cash warning.** The company sets RM X. The chart marks the first week the expected
    balance falls below it, and lists the items that take it there.
  - **What-if toggles**, worked out in the browser and never saved: this customer pays 30 days late;
    this supplier is paid two weeks later; leave this item out.
  - **Forecast against actual.** A snapshot is stored each week. One, four and thirteen weeks later it
    is compared with what happened. The measure is the total absolute miss over the total actual cash
    movement, with the direction of the miss shown separately. **If the expected line has not beaten
    the committed line after eight weeks, it is hidden by default.**
  - **An explanation in words**, through the same guard as the commentary (N5): the low week, the three
    largest receipts it depends on, and what changed since last week, with every figure from the
    database.
  - **The picture.** One chart drawn in SVG by hand, as today's charts are: bars for money in and out
    each week, a line for the closing balance, a shaded band between the quartiles, a dashed line at
    RM X, and a marker on the warning week. Under it, one line of basis: how many settled invoices the
    expected line rests on, and for how many customers the company-wide figure was used. Clicking a
    week lists its invoices and bills. No chart library is needed.
- **Confidence: high that it can be built, medium that the expected line is better.** The mechanics are
  sums. But small companies have few invoices per customer, and the products above ask for more history
  than many will have.
- **Spike: SPK-04.** Back-test on the synthetic world, with payment habits planted in it. Roll the
  starting week forward through twelve months. Pass: at four weeks ahead the expected line's miss is at
  least 20% smaller than the committed line's; for customers who pay on time it is no worse; and a
  company with 2,000 open items is computed in under 2 seconds. **This proves the code, not the claim.**
  The real test needs twelve months of an anonymised ledger, which only SAIC can provide.
- **Biggest risk.** A tidy chart is read as a promise. The early sign is the forecast-against-actual
  panel itself. That is why its package (FC-02) follows the engine directly, and why the expected line
  says "not yet checked against actuals" until eight weeks of snapshots exist.

**N12 · Firm mode: one accountant, many clients**

- **What the best systems do.** Tools for firms have settled on two things. The first is requests to
  clients with automatic reminders: "Send questions, document requests, questionnaires, and transaction
  tasks. Automatic reminders follow up when responses are late" (Client Hub) `[263]`. The second is a
  question asked against one bank transaction, answered by the client through a link with no password
  (Uncat, Keeper) `[263]`. Karbon summarises email threads and sorts a shared inbox with AI, and its
  drafts are reviewed "before sending" `[263]`.
  - **What firms say.** In a survey of 593 people in accounting firms, 98% used AI; the top use was
    writing emails (77%); worry about data security had risen to 83%; and only 21% had a written AI
    policy `[264]`. Users reported saving "60 minutes every day", by their own estimate `[264]`.
- **How we would build it.** Today a user belongs to exactly one company (14.3, row 22).
  - **Four tables:** firms; firm members; the firm's clients; and who prepares and who reviews for
    each client.
  - **The session carries one active company,** and every request checks the user's assignment to it.
    The company is set in one place, the sign-in dependency every route already uses, so that the 43
    route files do not each change. SEC-03's isolation check is the safety net.
  - **In stages.** (1) The overview across companies, AG-33, which is agreed. (2) Membership and a
    client switcher. (3) One work queue across clients, and a board of clients against close steps
    (N2). (4) Client request links: a client answers a question about a transaction, or uploads a
    document, through a single-use link.
  - **Firm-wide settings:** lane ceilings, which a firm may lower and never raise above the rulebook;
    and the close and evidence-pack templates (N1, N2), shared across clients.
  - **Preparer and reviewer must differ** for the same client and period. This extends the rule that
    nobody approves their own work.
  - **Reminders are drafted, not sent,** as in AG-20, until sending is approved.
- **Confidence: medium.** The screens are ordinary. The access change is the risk, because it sits
  under every route.
- **Spike: SPK-05.** A throwaway prototype of the access check, with one firm user assigned to two of
  three companies. A script calls every read route with the third company's identifiers. Pass: nothing
  is returned across the boundary; the number of routes that take the company from anywhere but the
  session is counted and listed; and the design of SEC-03's check is confirmed or changed **before**
  SEC-03 is built. That timing is why this spike is in the first five.
- **Biggest risk.** One client's books shown to another client's accountant. The early sign is any
  failure of the isolation check, or any route found reading the company from a request field.

**N13 · Capture from a phone: the web app first, chat channels second**

- **What the best systems do.** Bukku, in Malaysia, takes receipts sent by WhatsApp to a "Digital
  Shoebox" number; Dext processes "any file you send to the Dext WhatsApp chat"; Sleek, in Singapore,
  takes one document per message `[266]`.
  - **What WhatsApp's platform allows.** "Meta does not charge for messages from a WhatsApp user to a
    business", and from 1 October 2026 each number has 1,000 free service replies a month `[265]`. A
    reseller gives Meta's Malaysian rate as RM0.0564 for a paid utility message; Meta's own rate file
    was not opened `[265]`. A new business account may start conversations with only 250 people a day
    until its limit is raised `[265]`. Links to received media "expire after 5 minutes" `[265]`.
  - **Where the content goes.** Messages are decrypted by Meta's service before they reach the
    business, and are kept for "a maximum retention period of 30 days" `[265]`.
  - **Other routes.** Telegram bots cost nothing and can download files up to 20 MB `[266]`. An
    installed web app can appear in a phone's share menu, on "Chrome 76 or later for Android"; support
    on iPhones was not established `[266]`.
- **How we would build it.**
  - **Stage 1, our own web app.** A manifest and a service worker make AccordAI installable. A share
    target lets a user send a photo from the gallery straight to it. A capture page uses the camera,
    which a header blocks today (FIX-02, decided in 13.7). Before upload, the phone checks the picture
    and asks for another if it is blurred, dark or cut off, because photographed pages are read worse
    than scans `[244]`. **This route keeps the image between the phone and our server.**
  - **Stage 2, a Telegram bot,** to prove the chat flow at no cost: a message arrives, the file is
    fetched, it goes through intake, and the bot replies with what was accepted and what was skipped.
  - **Stage 3, WhatsApp,** on a business account and number that SAIC owns.
  - **One door for every channel.** Each goes through the same checks as email intake (MAIL-02). A
    phone number or chat is tied to one user and one company by a code typed in the app. A sender who
    is not tied to anyone is ignored.
  - **The conflict to state plainly:** N9 exists to keep document images off third parties. A chat
    channel sends them through one. So chat channels are for demo data until SAIC decides, and the web
    app is the route we recommend.
- **Confidence: high for the web app, medium for WhatsApp.** The second depends on an account SAIC
  must own and on a privacy decision that is SAIC's.
- **Spike.** The share target and the Telegram bot on two Android phones and one iPhone, 20 photos
  each. Pass: every photo reaches intake under the right company; at least 90% of deliberately blurred
  photos are refused with a request to retake; and what the iPhone does is written down.
- **Biggest risk.** A document filed to the wrong company from a shared phone. The early sign is any
  such filing in the test; the pairing code is the control.

**N14 · A "what needs you" digest, and to-dos from email without reading it**

- **What the best systems do.** The firm in the episode has AI read the inbox every four hours and list
  what needs doing `[233]`. Karbon does the reading and sorting with AI, and a person still turns an
  email into a task `[263]`.
  - **Why AccordAI does not copy this.** One crafted email made Microsoft 365 Copilot leak data with
    no click from the user (CVE-2025-32711, scored 9.3) `[267]`. Asked to summarise an email, Gemini
    "faithfully obeys the hidden prompt" inside it `[267]`.
  - **Defences exist, at a cost.** In the dual-model pattern, a quarantined model reads the untrusted
    text and its raw output never reaches the model that can act `[267]`. Google's CaMeL solved "77% of
    tasks with provable security (compared to 84% with an undefended system)" `[267]`. Marking
    untrusted text cut attack success "from greater than 50% to below 2%" `[267]`. Nobody has measured
    how safe plain fixed-form extraction is on its own.
- **How we would build it.** The rule that email bodies never reach a model (5.15) stays.
  - **The digest is built from events inside AccordAI:** items in the AI Inbox, approvals waiting,
    close steps that need a person (N2), agents that have paused, security alerts, e-invoices inside
    their 72 hours (N7), and the minimum-cash warning (N11). Fixed rules rank them by deadline, amount
    and age. It shows as a card at sign-in. An optional email at times the user picks carries counts
    and links only, and no figures or names.
  - **To-dos from email, by structure and not by reading.** Every document request AccordAI drafts
    carries a reply token. A reply that carries it becomes "the client replied to your request for the
    March bank statement", and its attachments go through intake. An attachment from a known sender is
    filed as today. Anything else is one line: a new email from this sender. Code does this; no model
    sees the text.
  - **Considered and not proposed:** a quarantined model on our own machine, with no tools and no
    network, filling a fixed form that code validates. It would change an agreed rule, and its safety
    for this use is unmeasured. If Jonathan wants it later, it is tested against SEC-07's attack set
    first.
- **Confidence: high.** It needs no model and reads tables that exist.
- **Spike.** None needed. The measures are the share of digest items acted on within a day, and the
  share dismissed as not worth showing.
- **Biggest risk.** The digest becomes noise and is ignored. The early sign is the dismissed share
  rising above half.

### 14.5 The ranking: value to an accountant, times how surely we can build it

**The scores are the planner's judgement, not measurements.** Value (1 to 5) is how much of an
accountant's month the capability changes. Feasibility (1 to 5) is for this team, with the limits in
14.2. A tie goes to the capability that others depend on.

| Rank | Capability | Value | Feasibility | Score | Why |
|---|---|---|---|---|---|
| 1 | N1 Evidence pack | 5 | 5 | 25 | Every other capability attaches its proof to it. No model. Every input exists |
| 2 | N2 Close as steps agents own | 5 | 4 | 20 | It turns checks that exist into the month-end. Templates a firm edits are new screen work |
| 3 | N3 Supplier statement reconciliation | 4 | 4 | 16 | The one control that finds a bill never received. Reading statement tables is unmeasured |
| 4 | N11 Cash projection, upgraded | 4 | 4 | 16 | A projection exists and the rest is arithmetic. Real payment history may be thin |
| 5 | N10 Learning from corrections | 4 | 4 | 16 | The largest gain over time. The first two levels need no training |
| 6 | N7 Received e-invoices and completeness | 5 | 3 | 15 | The highest value in Malaysia. Access needs each company's own credentials, and coverage has gaps until 2028 |
| 7 | N5 Variance commentary | 3 | 5 | 15 | The guard is in production code. The new part is arithmetic |
| 8 | N6 Screening every entry | 3 | 5 | 15 | Small additions to a module that exists |
| 9 | N14 "What needs you" digest | 3 | 5 | 15 | No model. It reads tables that exist |
| 10 | N4 Accruals and prepayments | 4 | 3 | 12 | Regular bills are easy. Service periods on bills are unmeasured |
| 11 | N9 Handwriting and three languages | 4 | 3 | 12 | Published research says handwriting is not solved. Our own test decides |
| 12 | N12 Firm mode | 5 | 2 | 10 | The highest value to a firm. It sits under every route |
| 13 | N13 Capture from a phone | 3 | 3 | 9 | The web app is ordinary work. Chat channels pass through a third party |
| 14 | N8 Sending e-invoices | 3 | 2 | 6 | Every local ledger has it. It needs a paid certificate, and a person must send each one |

**What the ranking does not say.** N9 and N12 score low because they are uncertain, not because they
matter little. That is the reason each has a spike in the first five: a week of testing could move
either of them several places.

### 14.6 Spikes first

**Decided (relayed), 17 December: the five spikes are approved, and three start now.**
Each answers one question with a number. Each lives
in its own folder under `evaluation/spikes/` and writes one page under `docs/spikes/`. None touches a
production file, so all five can run beside round 1 without waiting for anything. A spike that misses
its bar is a result, not a failure: it changes what is built.

| Spike | For | What it needs | Effort | If it passes | If it does not |
|---|---|---|---|---|---|
| SPK-01 Evidence pack for a bank reconciliation | N1 | One builder; the KNT demo data; no model | 2 to 3 days | EVD-01 is built as designed | The template is reworked before anything is built on it |
| SPK-02 Reaching MyInvois's test system | N7 | One builder, and **Jonathan's registration on LHDN's pre-production portal** | 1 week, mostly waiting | EINV-02 is built against the test system | EINV-01 and the simulator go ahead; EINV-02 is not confirmed and waits (14.9) |
| SPK-03 Handwriting and three languages on the laptop | N9 | The Katana; about eight people to write 50 bills each; a few blank cash bill books | 1 week | BOX-04 is built, with the fused check | Under 80%: a person types it and the system files it. Between 80% and 90%: a person confirms every total |
| SPK-04 Payment history against due dates | N11 | One builder; a small generated ledger; no model | 2 to 3 days | FC-01 shows the expected line | FC-01 ships the committed line; the expected line stays hidden until real history exists |
| SPK-05 One user, several companies | N12 | One builder; done before SEC-03 is built in round 3 | 2 to 3 days | SEC-03's check is written for a user with several companies; FIRM-01 is sized | Firm mode is not confirmed (14.9), and the number of routes that must change is known |

- **SPK-02 was to start on the first day,** because it waits on LHDN. It now starts when Jonathan has
  registered (below).
- **SPK-05 has a deadline.** Its answer shapes SEC-03's isolation check, which is agreed and early.
- **No real data in any of them.** SPK-03's writers copy bills from the synthetic world. Their names
  are not recorded.
- **Start now, beside round 1** (decided, relayed): SPK-01, SPK-04 and SPK-05, on synthetic data.
- **SPK-02 waits for a person** (decided, relayed): Jonathan registers on LHDN's pre-production portal, and the spike
  starts then. Only that system and synthetic data are used (10.2).
- **SPK-03 is a team activity** (decided, relayed): the team handwrites the bills, and the Katana runs the test. No
  samples come from SAIC (10.2). It takes no builder round.

**The second wave of tests** needs the labelled world (DATA-05, and DATA-07 below). Each is the first
task of its own package, not a package of its own: reading supplier statements (REC-01); replaying a
past close day by day (AG-34); the learning curve month by month (LRN-01); planted causes for the
commentary (AG-36); and the phone test (CAP-01).

### 14.7 The sequence: core slice, next, stretch

**Decided (relayed), 17 December: the core slice grows by the five packages below.** Jonathan's figure was 52, counted
from the 47 of that morning. With the four role packages decided the same day (15.9) it is 56. The order is in 9.9 and
9.10.

**1. First: the five spikes.** Three start beside round 1. Two wait for something outside a builder (14.6).

**2. In the core slice: five packages (decided, relayed).**

| Package | Where it sits | Why it belongs in the core | Round |
|---|---|---|---|
| EVD-01 Evidence pack engine | After AG-03 and SEC-06, alone on the schema file | It is how a person checks what an agent did. Without it the core slice proves that agents act safely, and shows it only on a console | 14 |
| AG-34 Close board | After AG-17 and EVD-01 | It makes the month-end visible as steps with proof. The checks exist | 15 |
| FE-06 Close board on screen | After FE-02 | AG-34 is not seen without it | 16 |
| FC-01 Forecast engine | Any free round after AG-04 | Jonathan asked for it. It needs no agent and no model | 15 |
| FE-07 Forecast chart | After FE-06 | The visual part of the same request | 17 |

- **The argument.** All five are free of models, reuse what is in the code, and are what SAIC would point at in UAT.
- **What they cost.** One more round before UAT, and about 15 of the 30 working days of work added before UAT (9.10).
  The other choice, to build them first in wave 6, was not taken.

**3. Next, in order of value: approved in principle (decided, relayed).** Each is confirmed before a builder starts
(14.9). These follow the core slice, beside waves 6 and 7. **Firm mode now comes before this list** (10.2): FIRM-01,
FIRM-02 and FE-09, once SPK-05 has sized it. The rounds are in 9.10.

1. DATA-07: the data the second-wave tests need.
2. EVD-02: packs for the other four tasks.
3. EINV-01, then EINV-02, then EINV-03: e-invoices as files, then the sync, then the check.
4. REC-01: supplier statements.
5. FC-02: forecast against actual.
6. LRN-01, then LRN-02: nearest past lines, then the promotion gate.
7. AG-36, AG-37, AG-35: variance drivers, screening additions, accrual proposals.
8. DIG-01, then FE-08: the digest and its card.
9. BOX-04: handwriting and three languages, if SPK-03 passed.
10. CAP-01: the installable web app.

**4. Held (decided, relayed).** CAP-02 (chat channels), DIG-02 (reply tokens) and EINV-04 (sending e-invoices). Firm
mode was in this group and has moved up (point 3). Not packaged at all: fine-tuning a model (N10, level 4), which
Jonathan allows on synthetic documents only, as an experiment (10.2); client request links (N12, stage 4); and a
quarantined model that reads email (N14).

**5. With 13.7's nine packages, approved the same day.** Their own order stands: DOC-01, FIX-01, OPS-03 and OBS-01
first. Three of them unlock packages here: FIX-02 comes before CAP-01, EVAL-01 before LRN-02, and
OBS-01 before EINV-02, because its filter keeps secrets out of the logs.

### 14.8 The proposed packages

**Decided (relayed), 17 December.** The five spikes and the five core packages are approved. The 16 marked "next" are
approved in principle. Firm mode (FIRM-01, FIRM-02, FE-09) is approved in principle and comes first after the core
(10.2). CAP-02, DIG-02 and EINV-04 are held. The texts stay here: the first ten in the long form of section 9, the
rest in its short form. The rounds are in 9.10.

**What the decisions add to these texts.** Read each text below with its line here (14.9, 10.2).

| Package | Decided |
|---|---|
| EINV-02 | Encrypted storage, and only a local admin enters the credentials. Only LHDN's pre-production system and synthetic data until a real host is approved |
| EINV-04 | Held. Sending is not wanted for now: it needs a paid certificate |
| AG-35 | The reversal is a draft that needs one click next period |
| DIG-01, FE-08 | One email a day, opt-in, at about 08:00 Malaysia time. During UAT it goes only to team inboxes and plus-addresses, within Brevo's free limit of 300 a day `[61]` |
| CAP-01, CAP-02 | The web app is the only channel for now. WhatsApp later, and only on an account SAIC owns. No Telegram. CAP-02 is held |
| DIG-02 | Held |
| FIRM-01, FIRM-02, FE-09 | Firm first. SPK-05 sizes FIRM-01, and says how the role matrix and RBAC-05, written for one company per person, are extended. FE-09 no longer waits for CAP-01 |
| SPK-03, SPK-04, REC-01 | Synthetic data only. The team handwrites SPK-03's bills. Every result says it is synthetic |
| BOX-04, AG-37 | Each follows a stretch package: BOX-03 on the OCR call site, and AG-24. Those two are built just before them (9.10) |

| ID | Repository | Size | What it does | Status, 17 December | Runs after | Round |
|---|---|---|---|---|---|---|
| SPK-01 | Backend, spike folder | S | Builds one evidence pack by script | Approved; spike | Nothing | 1 |
| SPK-02 | Backend, spike folder | S | Reaches MyInvois's test system and maps 20 documents | Approved; spike | Jonathan's registration with LHDN | When Jonathan has registered |
| SPK-03 | AI box, spike folder | M | Reads 600 handwritten, Malay and Chinese pages on the laptop | Approved; spike | Nothing | Team activity |
| SPK-04 | Backend, spike folder | S | Back-tests the forecast two ways | Approved; spike | Nothing | 1 |
| SPK-05 | Backend, spike folder | S | Prototypes access for a user with several companies | Approved; spike | Nothing; before SEC-03 | 1 |
| EVD-01 | Backend | M | Evidence pack engine and the bank reconciliation pack | Approved; core | SPK-01, AG-03, AG-04, SEC-06 | 14 |
| AG-34 | Backend | M | Close board: steps, owners, status, proof | Approved; core | AG-08, AG-17, EVD-01 | 15 |
| FE-06 | Frontend | M | Close board and packs on screen | Approved; core | FE-02, AG-34 | 16 |
| FC-01 | Backend | M | Forecast engine: 13 weeks, committed and expected | Approved; core | SPK-04, AG-04 | 15 |
| FE-07 | Frontend | M | Forecast chart and what-if toggles | Approved; core | FC-01, FE-06 | 17 |
| DATA-07 | Backend, `ai/` | M | E-invoice files, supplier statements and payment habits for the world | In principle; next | DATA-05 | 20 |
| EVD-02 | Backend | M | Packs for payables, receivables, a posted bill and a close step | In principle; next | EVD-01, AG-10 | 21 |
| EINV-01 | Backend | M | An e-invoice file becomes a draft bill with no reading step | In principle; next | SPK-02, MAIL-02, DATA-07 | 23 |
| EINV-02 | Backend | M | Read-only MyInvois sync, with one secret per company | In principle; next | EINV-01, AG-08, SEC-05, OBS-01 | 25 |
| EINV-03 | Backend | S | Completeness against LHDN's record, and the 72-hour queue | In principle; next | EINV-02, AG-34 | 26 |
| REC-01 | Backend | M | Supplier statement reconciliation | In principle; next | EVD-01, AG-34, DATA-07 | 26 |
| FC-02 | Backend | S | Forecast snapshots and forecast against actual | In principle; next | FC-01, AG-08 | 27 |
| LRN-01 | Backend | M | Nearest approved lines suggest the account | In principle; next | RAG-03, AG-18, DATA-05 | 28 |
| LRN-02 | Backend | S | A change must win in shadow before a person promotes it | In principle; next | EVAL-01, AG-12 | 28 |
| AG-35 | Backend | S | Accrual proposals for regular bills, with reversal drafts | In principle; next | AG-19, EVD-01 | 29 |
| AG-36 | Backend | M | Variance drivers, account by account | In principle; next | DATA-05 | 28 |
| AG-37 | Backend | S | Four more screening checks and one risk score | In principle; next | AG-17, AG-24 | 30 |
| DIG-01 | Backend | S | The "what needs you" digest | In principle; next | SEC-05, MAIL-01, AG-08, AG-34 | 29 |
| FE-08 | Frontend | S | Digest card and its settings | In principle; next | DIG-01, FE-07 | 30 |
| BOX-04 | Backend and AI box | M | Two readings and the fused check | In principle; next | SPK-03, BOX-01, BOX-02, OPS-02, BOX-03 | 31 |
| CAP-01 | Frontend | M | Installable web app, share target, capture page | In principle; next | FIX-02, FE-08 | 31 |
| FIRM-01 | Backend | L | Firm membership and the active company | In principle; first after the core | SPK-05, SEC-03, AG-03 | 19 |
| FIRM-02 | Backend | M | One queue across clients, and the client board | In principle; first after the core | FIRM-01, AG-33, AG-34 | 20 |
| FE-09 | Frontend | M | Client switcher and client board | In principle; first after the core | FIRM-02 | 21 |
| CAP-02 | Backend | M | Intake from a chat channel | Held | MAIL-02, CAP-01 | None |
| DIG-02 | Backend | S | Reply tokens on document requests | Held | MAIL-03, AG-19, DIG-01 | None |
| EINV-04 | Backend | L | Sending sales e-invoices | Held | EINV-02, a paid certificate | None |

- **The count.** Of these 32, ten are decided, 19 are approved in principle and three are held. With the ten, the plan
  had 98 decided packages. With the UI track, decided later that day, it has 115 (9.7, 4.11). If every package
  approved in principle is confirmed it has 134; with the seven held, SEC-08 to SEC-11 among them, it would have 141.
- **The planner's order of value** is the order of 14.7.
- **FIRM-01 is the one large package,** and SPK-05 will say how to cut it.

**Shared files among these packages.** New files have one owner each. The shared ones, in order:

| Shared file | Order |
|---|---|
| `database/PostgreSQL Database schema.sql`, `database/migrations/` | After SEC-06: EVD-01, then AG-34. After the core: FIRM-01, EINV-02, REC-01 and FC-02, each in its round among the agreed ones (9.8). CAP-02 and DIG-02 are held. Each is alone on the schema file |
| `services/evidence/templates/` | EVD-01 creates the folder. EVD-02, REC-01 and AG-35 each add their own file |
| `services/close/sources/` | AG-34 creates the folder and its loader. REC-01 and EINV-03 each add one file. Nobody edits `services/close/missing.py` |
| `services/agents/playbooks/close.py`, `services/agents/actions/close.py` | AG-19 creates them (9.8); AG-35 extends them |
| `services/insights/commentary.py` | AG-36 only. FC-01 calls its guard and does not edit it |
| `services/anomalies/detectors.py`, `services/insights/fraud.py` | AG-37 only, after AG-17 and AG-24, which read them |
| `services/review/account_suggestions.py` | LRN-01 only |
| `services/extraction/ai/qwen_provider.py`, and the OCR call site | BOX-04, after OPS-02 and BOX-03 (9.8) |
| `services/admin/world_seed.py` | DATA-05, then DATA-07 |
| Frontend `routes.ts`, navigation and `next.config.mjs` | After FE-02 and FIX-02: FE-06, FE-07, FE-09, FE-08, CAP-01, one at a time. FE-09 came after CAP-01 only for this order; with firm mode first it no longer waits for it |
| `services/routes/registry.py`, `main.py`, `requirements.txt` | Not edited by any of these |

- **Routes.** Each backend package adds its own new file under `services/routes/agents/` (`evidence.py`,
  `close_board.py`, `forecast.py`, `einvoice.py`, `statements.py`, `digest.py`, `firm.py`,
  `channels.py`). **The planner assumes** that AG-04 leaves a registry which picks up a new route file
  without an edit, as 9.8 implies for the agreed packages. The coordinator's readiness check confirms
  it; if it is not so, these packages queue on the registry one at a time.
- **No new dependency is expected.** `openpyxl`, `Pillow` and `pypdfium2` are installed already. If a
  builder needs one, it follows SEC-02 on the requirements files.

**The five spikes**

**SPK-01 · Spike: an evidence pack for a bank reconciliation** (S, risk: low; backend repository, spike
folder; **approved 17 December**)
- Goal and tier: find out whether a pack can be built from today's data, and whether a person who did
  not build it can re-perform the work from it (N1). Moves no tier.
- Touches: new `evaluation/spikes/spk01_evidence_pack/`; new `docs/spikes/SPK-01.md`. No production file.
- Needs: nothing. It reads the KNT demo company through the existing report functions.
- Done when: a script writes the one-page PDF and the Excel working paper for one period's bank
  reconciliation; the result page shows the page and gives the four numbers below.
- Measure: every figure in the pack equals the reconciliation report's figure, checked by code; a
  teammate re-performs the reconciliation from the pack alone in 10 minutes or less and reaches the
  same difference; the pack is built in under 5 seconds for 500 bank lines; a second run gives
  identical bytes.
- It decides: EVD-01's template.

**SPK-02 · Spike: reaching MyInvois's test system** (S, risk: medium; backend repository, spike folder;
**approved 17 December**)
- Goal and tier: find out whether the team can get credentials for LHDN's pre-production system, and
  whether a received e-invoice maps to a bill with nothing lost (N7). Moves no tier.
- Touches: new `evaluation/spikes/spk02_myinvois/`; new `docs/spikes/SPK-02.md`. No production file.
- Needs: **a person registers on LHDN's pre-production portal.** An agent does not create accounts.
  Jonathan registers (decided; 14.9). No real taxpayer's credentials are used. The test secret stays in an
  environment variable on the tester's machine and is never committed.
- Done when: the result page records how registration went, or that it was refused and why; 20
  documents issued by a second test taxpayer are listed, fetched and mapped; the mapping table is in
  the result.
- Measure: credentials within one week of asking; every mandatory field of the 20 documents maps to a
  bill field, or is listed as unmapped with a reason; a 31-day window of 200 documents syncs inside
  LHDN's limits in under 20 minutes; a search of the spike's logs finds no secret.
- It decides: whether EINV-02 is built against the test system now, or is not confirmed and waits (14.9).

**SPK-03 · Spike: handwriting and three languages on the laptop** (M, risk: medium; AI box, spike
folder; **approved 17 December**)
- Goal and tier: measure how well a vision model that fits in 8 GB reads handwritten cash bills, and
  printed Malay and Chinese pages (N9). Moves no tier.
- Touches: new `evaluation/spikes/spk03_reading/` (scripts, the label file and a list of image
  hashes); new `docs/spikes/SPK-03.md`. The photographs stay on the box, outside the repository.
- Needs: the Katana with Ollama; BOX-01 is not required. About eight people each write 50 bills, copied
  from synthetic bill lists into blank cash bill books, and photograph them with a phone. 100 printed
  Malay pages and 100 Chinese or mixed pages come from DATA-03's styles if it is merged, and are
  rendered by hand if not.
- Done when: today's OCR and both sizes of the vision model have read all 600 pages on the box; the
  result is given by field, by language and by writer.
- Measure: the total and the date are exactly right on at least 90% of handwritten bills; fields the
  fused check calls "sure" are right at least 98% of the time and cover at least half of all fields;
  a page takes 20 seconds or less; the model fits in 8 GB; 40 bills with a deliberate adding mistake
  are reported as written, 40 of 40.
- It decides: BOX-04's shape, as the table in 14.6 says.

**SPK-04 · Spike: payment history against due dates** (S, risk: low; backend repository, spike folder;
**approved 17 December**)
- Goal and tier: find out whether the expected line forecasts cash better than the committed line
  (N11). Moves no tier.
- Touches: new `evaluation/spikes/spk04_forecast/`; new `docs/spikes/SPK-04.md`. No production file.
- Needs: nothing. It generates its own ledger: twelve months, about 40 customers, and planted habits
  (on time; always 20 days late; erratic; new). It does not wait for DATA-05.
- Done when: both lines are back-tested with the starting week rolled through the twelve months; the
  result gives the miss at one, four and thirteen weeks, and its direction.
- Measure: at four weeks the expected line's miss is at least 20% smaller than the committed line's;
  for on-time customers it is no worse; 2,000 open items are computed in under 2 seconds.
- It decides: whether FC-01 shows the expected line by default. The result page says plainly that a
  generated ledger proves the code and not the claim.

**SPK-05 · Spike: one user, several companies** (S, risk: medium; backend repository, spike folder;
**approved 17 December**)
- Goal and tier: find out whether a user can be given several companies by changing one place, and
  what SEC-03's isolation check must allow for (N12). Moves no tier.
- Touches: new `evaluation/spikes/spk05_firm_access/`; new `docs/spikes/SPK-05.md`. The prototype
  wraps the sign-in dependency inside the spike folder. No production file.
- Needs: nothing. It should finish before SEC-03 is built.
- Done when: a firm user is assigned to two of three seeded companies; a script calls every read route
  in the registry with the third company's identifiers; every route that takes the company from
  anywhere but the session is listed.
- Measure: nothing is returned across the boundary; every registered route was called; the result
  ends with a written recommendation for SEC-03's check.
- It decides: a design note for SEC-03, and how FIRM-01 is cut.

**Proposed for the core slice**

**EVD-01 · Evidence pack engine and the bank reconciliation pack** (M, risk: low; backend repository;
**approved 17 December**)
- Goal and tier: an agent's task can leave one fixed pack that a reviewer re-performs in minutes (N1).
  Moves no tier. It is what a person reads before approving, or when checking afterwards.
- Touches: new `services/evidence/` (`pack.py`, `page.py`, `workbook.py`, `marks.py`,
  `templates/bank_reconciliation.py`); new `services/routes/agents/evidence.py`; one new migration and
  the schema file (the table `evidence_packs`); new `tests/unit/evidence/`.
- Needs: SPK-01 passed; AG-03, for the log entry that carries the pack's hash; AG-04, for the registry.
  Alone on the schema file, after SEC-06.
- Done when: a pack is built for a company, a period and a task from one read-only snapshot; the page
  lists exceptions first, has the "not checked" box, says which evidence came from outside the
  company, names the agent and the reviewer, and prints the hash; the workbook has a summary, every
  line, the exceptions, the source of each figure (document, page and box) and tie-out sums left as
  live formulas; source pages are drawn with the stored boxes; no model is called; the same input
  gives the same bytes; the two files are stored and a rebuild makes a new row, never an overwrite;
  only the company's own users can fetch a pack; the hash is in the agent log.
- Measure: SPK-01's four numbers, as tests. A changed ledger gives a different hash. Company A cannot
  fetch company B's pack.
- Left for later: packs for other tasks (EVD-02).

**AG-34 · Close board: steps, owners and status** (M, risk: medium; backend repository; **approved 17 December**)
- Goal and tier: the month-end becomes steps, each with an owner, a status and proof (N2). Tier 1: it
  changes no ledger entry.
- Touches: new `services/close/board.py`; new `services/close/templates.py` (the default template: the
  nine coded checks, and steps a person signs for fixed assets, payroll and the final review); new
  `services/close/sources/__init__.py` (the loader, with the bank as its first source); new
  `services/routes/agents/close_board.py`; new `services/agents/jobs/close_board.py`; one new
  migration and the schema file (the table `close_steps`); new `tests/unit/close/test_board.py`.
- Needs: AG-08, for the daily job; AG-17, which edits `services/close/checks.py` first (AG-34 reads it
  and does not edit it); EVD-01, for the pack a step links to; AG-04. Alone on the schema file, after
  EVD-01.
- Done when: each open period has a board; coded steps are computed daily; the agent marks a step done
  only when its check passes and a pack is attached; a step a person signs can be marked only by a
  person, with who and when; the agent can never sign off the period; a step turning done queues the
  next step's job; every change is in the agent log; re-opening a step needs a reason and is recorded.
- Measure: the replay of a past period, day by day: no step shows done on a day when the books say it
  was not. The days from period end to ready, and the number of steps re-opened, are reported.
- Left for later: templates a firm edits on screen.

**FE-06 · Close board and evidence packs on screen** (M, risk: low; frontend repository; **approved 17 December**)
- Goal and tier: a person sees the month-end as steps and opens the proof (N1, N2). Moves no tier.
- Touches: `src/features/common/close/close-page.tsx` and `close-contract.ts`; new
  `src/features/common/close/close-board.tsx`. Navigation only if a new page is needed, after FE-02.
- Needs: AG-34 and EVD-01 merged; FE-02, which holds the navigation first.
- Done when: the board shows each step's owner, status, due day and pack; a step an agent ticked says
  so, with the agent's name; a person signs a person's step here; exceptions are listed before
  anything else; a pack opens and downloads; empty, loading and failed states are drawn; it works at
  a phone's width.
- Measure: a browser test walks a seeded period from open to ready for sign-off.

**FC-01 · Forecast engine: thirteen weeks, committed and expected** (M, risk: low; backend repository;
**approved 17 December**)
- Goal and tier: the cash projection becomes weekly, shows what payment history suggests beside what
  due dates say, and warns of a low week (N11). Moves no tier.
- Touches: new `services/forecast/` (`engine.py`, `habits.py`, `recurring.py`, `rows.py`); new
  `services/routes/agents/forecast.py`; new `tests/unit/forecast/`. `services/insights/overview.py` is
  not edited, so today's page keeps working.
- Needs: SPK-04; AG-04, for the registry. No migration.
- Done when: the response has thirteen weekly buckets of money in, money out and closing balance, for
  the committed line and the expected line; each customer's and supplier's median and quartiles of
  days late come from settled allocations, with the blend in N11; regular bills not yet billed are
  added and marked; the first week under the company's minimum is named with the items that cause it;
  item-level rows are returned for the what-if toggles; `kind` stays "projection", and the basis is
  returned as counts; the explanation is worded through the commentary guard, with the template
  fallback; it runs in one read-only snapshot.
- Measure: SPK-04's back-test as a test. The committed line's totals equal today's projection for the
  same dates. 2,000 open items in under 2 seconds.
- Left for later: snapshots and forecast against actual (FC-02); a forecast tool for Ask.

**FE-07 · Forecast chart and what-if toggles** (M, risk: low; frontend repository; **approved 17 December**)
- Goal and tier: the forecast as one picture a person can question (N11). Moves no tier.
- Touches: `src/features/common/insights/charts.tsx` (the `ForecastChart`), `insights-page.tsx`,
  `insights-api.ts`, `insights-data.ts` and `insights.css`. This package adds no chart library: it builds on the
  chart parts of UI-17 (decided, relayed, 17 December; 4.11).
- Needs: FC-01 merged; UI-17 merged, for the chart parts (4.11); after FE-06, because frontend packages run one at a
  time.
- Done when: the chart has bars for money in and out, a line for the closing balance, a band between
  the quartiles, a dashed line at the minimum and a marker on the warning week; the toggles are
  worked out in the browser and nothing is saved; the label reads "A projection, not a prediction",
  with the basis under the chart; clicking a week lists its invoices and bills; the same figures are
  in a table for screen readers; the expected line says "not yet checked against actuals" until FC-02
  reports otherwise.
- Measure: a browser test on seeded data finds the warning on the right week, and sees one toggle move
  the balance by that invoice's amount.

**Next**

**DATA-07 · E-invoice files, supplier statements and payment habits for the world** (M, risk: low;
**in principle, 17 December**): three things the second-wave tests need. E-invoice files in LHDN's format with a
simulator that answers in MyInvois's shapes from the world's truth; supplier statements in three
layouts with planted differences; and payment dates that follow a habit for each customer. Touches new
`ai/synthetic/world/ubl.py`, `statements.py` and `habits.py`, new `ai/evaluation/einvoice_simulator.py`,
its own truth schema `ai/schemas/world_extras_truth.schema.json`, and `services/admin/world_seed.py`
after DATA-05. Every file says SAMPLE and uses reserved test identifiers; no LHDN logo. Needs DATA-05.
Measure: each kind is scored against its labels.

**EVD-02 · Packs for payables, receivables, a posted bill and a close step** (M, risk: low;
**in principle, 17 December**): four more templates on EVD-01's engine. Supplier balances against the payables
account;
customer balances against the receivables account; one posted bill with its page, its fields and the
facts that allowed it; and one close step. Touches new files under `services/evidence/templates/` only.
Needs EVD-01; the posted-bill pack needs AG-10. Measure: each pack's figures equal the report's.

**EINV-01 · An e-invoice file becomes a draft bill with no reading step** (M, risk: medium;
**in principle, 17 December**): a user uploads the XML or JSON of an e-invoice; code maps it to a draft bill and keeps
the file. The values are marked as taken from the file, not read from a picture. **The file is
"unconfirmed" until EINV-03 finds the same identifier in LHDN's record,** because anyone can write such
a file. Touches new `services/einvoice/ubl.py` and `mapping.py`, and new
`services/routes/agents/einvoice.py`; it calls MAIL-02's upload function and does not edit
`services/routes/documents/routes.py`. XML is parsed with entity expansion off. The draft goes through
the same lanes as any bill. Needs SPK-02's mapping table, MAIL-02 and DATA-07. Measure: on DATA-07's
files every mandatory field arrives; a file whose totals do not add up is refused.

**EINV-02 · Read-only MyInvois sync, with one secret per company** (M, risk: high; **in principle, 17 December**): a
client with four read calls and no other: sign in as the company's system, search received documents,
get one document, get notifications. One encrypted secret per company, entered by that company's
admin, never logged and never shown again. A daily job syncs each open 31-day window inside LHDN's
limits and keeps the raw document as the local copy. **No call that submits, cancels or rejects exists
in the client.** Touches new `services/einvoice/client.py`, `secrets.py` and `sync.py`, new
`services/agents/jobs/einvoice_sync.py`, and one migration (`einvoice_credentials`,
`einvoice_documents`). Needs EINV-01, AG-08, SEC-05 for an alert on a failed sign-in or a changed
secret, and OBS-01. Alone on the schema file. Real credentials wait for a host approved for real data (10.2); until
then only LHDN's pre-production system and synthetic data are used. Measure: against the simulator, 200 documents sync
in under 20 minutes inside the limits; a seeded secret appears in no log; company A's documents are never returned for
company B.

**EINV-03 · Completeness against LHDN's record, and the 72-hour queue** (S, risk: medium;
**in principle, 17 December**): four findings from the local copy. An e-invoice with no bill. A bill whose identifier
does not match LHDN's record. A supplier that normally sends e-invoices, with a bill that has none. An
e-invoice cancelled after its bill was posted, which raises a reversal draft for a person. Received
e-invoices still inside their 72 hours are listed with the time left. Touches new
`services/einvoice/completeness.py` and `services/close/sources/einvoice.py`. Needs EINV-02 and AG-34.
"No e-invoice" is never shown as proof that a bill is false (N7). Measure: every planted case in
DATA-07 is raised, and no exempt supplier's bill is flagged.

**REC-01 · Supplier statement reconciliation** (M, risk: medium; **in principle, 17 December**): N3. Its first task is
the reading test on 30 statements. Touches new `services/reconciliation/statements.py`,
`services/close/sources/statements.py`, `services/evidence/templates/supplier_statement.py` and
`services/routes/agents/statements.py`, and one migration (statements and their lines). Needs EVD-01,
AG-34 and DATA-07. Alone on the schema file. Nothing is posted or paid from a statement. Measure: at
least 95% of lines read; every planted difference found; no statement called reconciled when it is
not.

**FC-02 · Forecast snapshots and forecast against actual** (S, risk: low; **in principle, 17 December**): a snapshot
each week; a comparison one, four and thirteen weeks later; the expected line hidden by default if it
has not beaten the committed line after eight weeks. Touches new `services/forecast/snapshots.py`, new
`services/agents/jobs/forecast_snapshot.py` and one migration (`forecast_snapshots`). Needs FC-01 and
AG-08. Alone on the schema file. Measure: on the generated ledger, the stored miss equals SPK-04's.

**LRN-01 · Nearest approved lines suggest the account** (M, risk: medium; **in principle, 17 December**): level 2 of
N10. Lines a person approved are embedded in RAG-03's store, per company; the nearest ones vote, and
the suggestion shows them. It runs in shadow first, beside today's counted suggestion. A stored line
can be removed. Touches new `services/agents/retrieval/lines.py`, new `services/review/nearest_lines.py`
and one call in `services/review/account_suggestions.py`. Needs RAG-03, AG-18 and DATA-05. Measure:
the month-by-month replay. By month six the first suggestion is right at least 85% of the time for
repeat suppliers, and beats counting by at least 10 points for new ones.

**LRN-02 · A change must win in shadow before a person promotes it** (S, risk: low; **in principle, 17 December**):
level 3 of N10. Any change to a prompt, an example set, a threshold or a model is replayed on the
world and the question set, then runs in shadow; a named person promotes it; going back is one
setting. Touches new `services/agents/learning/promotion.py` and new `docs/MODEL_CHANGES.md`. Needs
EVAL-01 (decided in 13.7) and AG-12. Measure: a seeded worse prompt is refused promotion.

**AG-35 · Accrual proposals for regular bills** (S, risk: low; **in principle, 17 December**): the first signal of N4.
When a regular bill has not arrived by period end, the agent drafts an accrual for the usual amount,
marked as an estimate, and a reversal draft for the next period. A person posts each as themselves.
It records how close the estimate was to the bill that later arrived. Extends
`services/agents/playbooks/close.py` and `services/agents/actions/close.py` after AG-19; new
`services/close/accruals.py` and `services/evidence/templates/accrual.py`. Needs AG-19 and EVD-01.
Left for later: service periods and prepayment schedules, after their reading test. Measure: the share
accepted without edits, and the estimate's error.

**AG-36 · Variance drivers, account by account** (M, risk: low; **in principle, 17 December**): N5. The server
compares
each account with last month, the three-month average and the same month last year, and names drivers
from a closed list. The model words them under the existing guard; a sentence with no driver behind it
is rejected. Touches `services/insights/commentary.py` and new `services/insights/drivers.py`. Needs
DATA-05 for the test. Measure: the first driver named is the planted cause in at least 90% of cases,
and fewer than 10% of model answers are rejected.

**AG-37 · Four more screening checks and one risk score** (S, risk: low; **in principle, 17 December**): N6. An amount
just under an approval limit; one purchase split across bills; a journal at an unexpected time; a
journal to a rarely used account. One score per entry, with its reasons, for AG-17's batch to sort on.
Each check's share of findings marked "Needs follow-up" is reported. Touches
`services/anomalies/detectors.py`, `services/insights/fraud.py` and new `services/anomalies/score.py`.
Needs AG-17 and AG-24. Measure: seeded cases of each kind are caught.

**DIG-01 · The "what needs you" digest** (S, risk: low; **in principle, 17 December**): N14. Events inside AccordAI
are
collected, ranked by fixed rules and shown as a card; an optional email carries counts and links only.
Touches new `services/digest/` (`collect.py`, `rank.py`, `message.py`), new
`services/routes/agents/digest.py` and new `services/agents/jobs/digest.py`. It calls the mailer and
does not edit it. Needs SEC-05, MAIL-01, AG-08 and AG-34. Measure: seeded events appear in the right
order, and the email contains no amount and no name.

**FE-08 · Digest card and its settings** (S, risk: low; frontend repository; **in principle, 17 December**): the card
at sign-in, and a setting for whether and when the email is sent. Needs DIG-01; after FE-07.

**BOX-04 · Two readings and the fused check** (M, risk: medium; **in principle, 17 December**): N9. A page is read by
the OCR and by the vision model on the box; a per-field check combines their agreement, the page's own
arithmetic, the field's format, the picture's quality and the supplier's history. An amount is never
tidied. A handwritten page is tier 3 by rule. Images never leave the box. Touches
`services/extraction/ai/qwen_provider.py` (the model becomes a setting; a local address only), new
`services/extraction/fusion.py`, the call site after OPS-02 and BOX-03 (9.8), and new
`docs/READING_HANDWRITING.md`. Needs SPK-03, BOX-01, BOX-02 and OPS-02. Measure: SPK-03's pages, kept
as a standing test.

**CAP-01 · Installable web app, share target and capture page** (M, risk: medium; frontend repository;
**in principle, 17 December**): stage 1 of N13. Touches new `public/manifest.webmanifest`, a new service worker,
`next.config.mjs` after FIX-02, and new `src/features/common/capture/`. The phone checks a picture
before it is sent. Needs FIX-02 (decided in 13.7); after FE-08. Measure: the phone test in N13.

**Stretch**

**FIRM-01 · Firm membership and the active company** (L, risk: high; **in principle, 17 December**): N12, stages 2 and
3. Four tables, and a session whose company comes from an assignment. Touches one migration and the
sign-in dependency that SPK-05 names. Needs SPK-05, SEC-03 and AG-03. Alone on the schema file. It is
cut into smaller packages once SPK-05 has reported. Measure: SEC-03's isolation check passes with a
user assigned to two of three companies.

**FIRM-02 · One queue across clients, and the client board** (M, risk: medium; **in principle, 17 December**): the
work
of every assigned client in one list, and clients against close steps. Touches new
`services/routes/agents/firm.py`. Needs FIRM-01, AG-33 and AG-34.

**FE-09 · Client switcher and client board** (M, risk: medium; frontend repository; **in principle, 17 December**).
Needs FIRM-02; after CAP-01.

**CAP-02 · Intake from a chat channel** (M, risk: high; **held, 17 December**): stages 2 and 3 of N13. A
Telegram bot first; WhatsApp only on an account SAIC owns. A chat is tied to one user and company by a
code typed in the app. Touches new `services/intake/channels/`, new
`services/routes/agents/channels.py` and one migration. Needs MAIL-02 and CAP-01. Demo data only until
SAIC decides.

**DIG-02 · Reply tokens on document requests** (S, risk: medium; **held, 17 December**): a reply that carries a
request's token becomes a to-do, and its attachments go through intake. No model sees the text.
Touches new `services/digest/replies.py` and one migration. Needs MAIL-03, AG-19 and DIG-01.

**EINV-04 · Sending sales e-invoices** (L, risk: high; **held, 17 December**): N8. A person sends each one; no
agent ever does. Needs EINV-02, a signing certificate that costs money, and Jonathan's decision on
10.1 row 12.

### 14.9 Decisions this section asks of Jonathan

**Decided (relayed), 17 December.** Jonathan accepted the coordinator's recommendations, in his words "Yes, accept
all". Points 9 to 11 were first recorded as questions for SAIC. Later the same day he answered them himself (10.2),
and the email to SAIC is not sent.

| # | Outcome | Where it is written |
|---|---|---|
| 1 | The five spikes and the core five (EVD-01, AG-34, FE-06, FC-01, FE-07) are approved. The 16 "next" packages are approved in principle, each confirmed by its spike's result. The six stretch packages were held; firm mode has since moved up (point 9) | 14.8, 9.10 |
| 2 | Start now, beside round 1 and on synthetic data: SPK-01, SPK-04, SPK-05. SPK-02 waits until Jonathan registers on LHDN's pre-production portal. SPK-03 is a team activity: the team handwrites the bills and the Katana runs it | 14.6, 9.9 |
| 3 | The core slice grows by five. Jonathan's figure was 52, counted from 47; with the four role packages it is 56 | 9.7, 14.7 |
| 4 | Submitting, cancelling or rejecting an e-invoice joins the "never without a person" list | 4.1 |
| 5 | Reading received e-invoices (N7) is in scope. Sending (N8) is not wanted for now: it needs a paid certificate | 10.1, row 12; EINV-04 held |
| 6 | An accrual reversal is a draft that needs one click next period | AG-35 |
| 7 | Chat channels: the web app only for now. WhatsApp later, only on an account SAIC owns. No Telegram | CAP-01; CAP-02 held |
| 8 | Digest emails: yes. One opt-in email a day at about 08:00 Malaysia time. During UAT it goes only to team inboxes and plus-addresses, within Brevo's free limit of 300 a day | DIG-01, FE-08 |
| 9 | **Decided by Jonathan (relayed):** both kinds of user, firm first. Firm mode moves ahead of the "next" group once SPK-05 has sized it | 10.2, point 2 |
| 10 | **Decided by Jonathan (relayed):** no samples from SAIC. The three tests use the synthetic world, the team handwrites the bills, and every result says it is synthetic | 10.2, point 6 |
| 11 | **Decided by Jonathan (relayed):** MyInvois credentials are designed in: encrypted, local admin only, and LHDN's pre-production system with synthetic data until a real host is approved. Fine-tuning: synthetic documents only, as an experiment | 10.2, points 4 and 5 |

- **How a package approved in principle is confirmed.** This is the planner's reading of "confirmed by its spike's
  result", and a **Proposal**. A package with a spike behind it waits for that result: EVD-02 (SPK-01), EINV-01 to
  EINV-03 (SPK-02), BOX-04 (SPK-03), FC-02 (SPK-04) and firm mode (SPK-05). A package whose first task is its own test
  is confirmed by that test: REC-01, LRN-01, AG-36 and CAP-01 (14.6). Six have neither: DATA-07, LRN-02, AG-35, AG-37,
  DIG-01 and FE-08. The coordinator's readiness check confirms each of those before a builder starts (4.9).

**The questions as they were asked**

1. **Which of the 32 packages to approve.**
2. **Whether the five spikes start now,** beside round 1. Two need more than a builder: SPK-02 needs a
   person to register on LHDN's pre-production portal, and SPK-03 needs the Katana, about eight
   writers and a few blank cash bill books.
3. **Whether the core slice grows by five,** to 52 (EVD-01, AG-34, FE-06, FC-01, FE-07), or stays at 47
   with those five first in wave 6.
4. **One line added to the "never without a person" list (4.1):** submitting, cancelling or rejecting
   an e-invoice. The planner recommends it whatever else is decided, because a company's MyInvois
   credentials can do all three.
5. **MyInvois and 10.1 row 12.** That row puts e-Invoice submission out of scope. Reading received
   e-invoices (N7) submits nothing: is it in? And is sending (N8) wanted as a stretch, given a
   certificate at about RM1,500 a year `[239]`?
6. **How an accrual is reversed:** a draft that needs one click next period, which the planner
   recommends, or approved together with the accrual.
7. **Chat channels:** the web app only, which the planner recommends for now; or a Telegram bot as
   well, for demo data; or WhatsApp on an account SAIC owns.
8. **Digest emails:** wanted or not, and at what times.
9. **For SAIC: is one accountant working across many clients the main use?** If so, firm mode moves
   ahead of the "next" group once SPK-05 has sized it.
10. **For SAIC: real material for three tests, with names removed.** Twelve months of one ledger, for
    the forecast; five supplier statements; and a handful of real handwritten bills. Until then every
    result is on synthetic data and says so.
11. **For SAIC: two questions about a host.** Whether a company may later enter its MyInvois system
    credentials into AccordAI, and where. And whether a model may ever be fine-tuned on corrected
    documents (N10, level 4); it stays off until SAIC agrees a host.

### 14.10 Limits of this section

- **Nothing was run.** Every pass bar is a proposal. The spikes exist to replace the planner's
  judgement with numbers.
- **The first source was not opened.** The five use cases of the podcast episode are as the
  coordinator summarised them, and a research agent found no episode with exactly that title in the
  show's feed `[233]`. The second source is a pasted summary with no source of its own. Both were used
  as lists of ideas, not as evidence.
- **Vendor figures are claims,** and some conflict: BlackLine gives both 94% and 92% for the same
  saving `[251]`. No independent accuracy figure was found for any close agent, statement reconciler,
  risk scorer or small-business forecast.
- **A synthetic world proves code, not behaviour.** Whether payment history forecasts cash, whether
  real statements can be read and how real handwriting reads all need material only SAIC can give.
- **Not established:**
  - whether a student team may register on MyInvois's pre-production portal, and whether the
    portal's download covers e-invoices a supplier sent through the API;
  - the speed of the vision model on an 8 GB laptop GPU, for which no figure is published;
  - any benchmark of handwritten receipts, or a public licensed set of Malaysian receipts;
  - which languages today's OCR models cover;
  - share-target support on iPhones, and Meta's own rate file for Malaysia;
  - how any product treats a customer with no payment history;
  - Bank Negara's open-finance timetable, because the policy document could not be opened;
  - the final paragraph numbers of ISA 240 (Revised), read only as an exposure draft, and the text of
    MPERS.
- **The registry assumption in 14.8** has to be confirmed before a route package starts.
- **The ranking is judgement.** Two reasonable people would order the middle of it differently.
- **The saved pages are of 17 December 2026.** Prices, limits and LHDN's rules change; the SDK's
  release notes list nine changes in 2026 `[235]`.
- **No saved page carried text addressed to AI agents.** The papers on hidden instructions quote
  attack strings as examples; they were read as data.

---

## 15. Roles: who can do what, and who answers for it

**Decided (relayed), 17 December 2026.** The planner wrote this earlier the same day as a separate page of
proposals. Jonathan then accepted all ten decisions in 15.11, in his words "yes accpt all", as the
coordinator relayed them, and asked for the page to be merged here with its sources. What he decided is
marked **Decided (relayed)**. Ideas that were never packaged stay **Proposal**.

- **What it answers.** How the local admin and the Super Admin are designed in the agentic system, and what
  is built first.
- **How it was made.** From three things only: the code on both `features` branches (backend `6b9d108`,
  frontend `d2c4c47`), the rules already agreed in sections 1 to 14, and published sources (15.4).
- **About independence.** The planner had read another session's proposal on this subject before being asked
  to set it aside. Nothing here is taken from it. Each item is traced to code, to an agreed rule or to a
  source.

### 15.1 In short

- **The idea.** A role is a bundle of powers at a scope. There are five kinds of power: operate the
  platform, govern a company, decide, prepare, and look. Today's three roles mix them. Naming them apart
  shows what each admin should hold in an agentic system, and what neither should.
- **The local admin governs and decides.** This role lends an agent its right to post, lane by lane, and
  can take it back. It is the only role that can start automation in its company.
- **The Super Admin operates.** It sets outer limits, keeps the platform running and can halt automation.
  It never starts a lane and never approves. It reads a company's books only inside a session that the
  company can see.
- **Four things in the code shape the design** (15.2):
  1. A list of 33 fine-grained permissions is stored and can be edited per user, but no request checks it.
  2. A company-wide approval limit is stored and nothing reads it.
  3. The Super Admin opens a support session alone. The company is not asked and is not told.
  4. No route can disable a local admin. An admin who leaves stays active unless the whole company is
     suspended.
- **Two gaps in the plan as it stood** (15.3). Agents could be stopped for a whole host only by changing
  an environment variable and deploying. And the plan did not say what happens to a lane when the admin
  who owns it leaves. RBAC-03 and a new rule in AG-05 close them.
- **Evidence** (15.4). The design leans on NIST's access-control rules, OWASP, the NIST AI framework,
  Singapore's framework for agents, and how Microsoft, Google, Xero and Intuit handle roles and support
  access. Every quotation was checked against a saved copy. Three parts are the planner's own inference and
  are marked as such.
- **Nine packages are decided** (15.9). Four join the core slice: RBAC-01, RBAC-03, FE-11 and RBAC-05. Four are next:
  RBAC-04, RBAC-02, FE-10 and, since Jonathan's answer on auditors (10.2), RBAC-06. One is later: RBAC-07. With these
  nine the plan had 79 packages and the core slice 51; the counts since then are in 9.7.
- **Three agreed packages change** (15.11): AG-05, FE-02 and SEC-05.
- **Build order** (15.10). Make today's three roles hold. Freeze the matrix as a test. Give agents their
  identity. Show before control. Build each stop before the switch it guards. Then the people and access
  views. New roles come last. No agreed package changes its round (9.9), and 9.10 is the one list.

### 15.2 What exists today

**Verified** on 17 December in code. Line numbers are on `origin/features`.

| # | Fact | Where | Why it matters |
|---|---|---|---|
| 1 | Three roles: `super_admin` with no company; `local_admin` and `accountant`, each with exactly one company | `users` table, schema file | A person cannot belong to two companies. Firm roles need a new table (SPK-05) |
| 2 | Each route names the roles it accepts, with `require_workspace_user(request, {...})` | `main.py:803`, and the route files | Who can do what is spread over about 300 routes. Nothing lists it in one place |
| 3 | 33 permissions are stored, granted to roles, and can be overridden for one user. No request reads them. A Super Admin can set one for a user in any company | `permission_catalog`, `role_permissions`, `user_permissions`; `services/routes/admin/routes.py:258-269` | A permission can be granted or removed and nothing changes. The list has no key for posting, reversing, signing off, bank work or lanes. If permissions are ever enforced, the Super Admin's reach must be closed first (RBAC-07) |
| 4 | The approver is never the submitter, and only a local admin posts | `tests/integration/test_review_lanes_postgres.py:250`; `POST_ROLES` (section 2) | Segregation of duties is already real for documents |
| 5 | Fraud Shield flags "Same person submitted and approved" (`FS-SOD`) | `services/insights/fraud.py:363-366` | A check after the fact exists beside the one before |
| 6 | One approval limit per company is stored. No Python file reads it | `validation_rules.approval_limit_amount` | The plan's "two people above RM X" (AG-05) is the same idea in a second place. Decided: AG-05 reads this column (15.11). The column is empty until a company sets it, so the rule is off by default |
| 7 | A Super Admin reads a company's financial rows only inside a support session: read-only, a reason of at least 3 characters, 15 minutes by default and 30 at most. Each read is logged without amounts | `main.py:252-300` and `589-592`; `services/routes/workspace/routes.py:102-140` | The session is strong. But the Super Admin opens it alone: nobody in the company approves it or is told |
| 8 | Eleven path prefixes are guarded this way. Exceptions, the audit log, the AI audit, processing jobs and users are not | `PROTECTED_FINANCIAL_PREFIXES`; 12.2, row A01 | SEC-03 (agreed) closes these |
| 9 | The authenticator rules apply to the two admin roles | `PRIVILEGED_ROLES`, `main.py:207` | A fresh code can be asked for before a sensitive change, with code that exists |
| 10 | A role is set when the user is created, and no route changes it. A local admin invites accountants (`invite_user`). The Super Admin can add a user of either role to any company (`add_company_user`) | 4.8; `services/routes/admin/routes.py:141-157`; `CompanyUserInput`, `main.py:549` | Making an admin is already a platform act. The platform can also add an accountant to a company that did not ask |
| 11 | The consoles exist: 37 pages for the local admin, 12 for the Super Admin and 17 for the accountant | page files under `src/app/` in the frontend | The work is what these pages mean once agents act, not new consoles |
| 12 | A schema comment says the API "should hide extracted financial values from SAIC in audit details" | `audit_logs`, schema file | Keeping the platform's own staff away from clients' figures was the design from the start |
| 13 | The only route that changes a user's status acts on accountants of the caller's own company. No route disables a local admin. The other writes to a user's status are in seed and set-up scripts | `change_user_status`, `services/routes/admin/routes.py:159-164` | A local admin who leaves, or whose account is taken over, cannot be switched off from any screen. Only the whole company can be suspended |

The Super Admin's twelve pages are: approvals, audit, dashboard, performance, processing, profile, records
(a list and one record), settings, tenants (a list and one company) and users. A relayed count said 13;
the planner counts 12 page files.

### 15.3 What the plan already fixed, and what it left open

**Decided** before this section, in the agreed plan:

- **Agents are users with the role `agent`.** They cannot sign in, be invited or reset, and they are absent
  from every people list (5.3, AG-03).
- **No user approves its own work.** An agent never counts as one of two people (5.1, 4.8).
- **A lane is off, shadow or live, per company.** Only a local admin switches it live, after its shadow
  report clears the threshold. That admin is recorded as the lane's owner (5.9, AG-05).
- **An agent's rights never exceed the delegating person's** (5.11).
- **Limits have two levels.** The platform admin edits three ceilings. Each company's local admin sets its
  own figures inside them (4.4, AG-05).
- **One switch per company stops all automatic actions** (5.11), on the Agents screen (5.12, FE-02).
- **`AGENTS` is `off`, `shadow` or `on` for a whole host,** read from the environment (section 9).
- **The Super Admin gets counts and rates across companies** (AG-33), and alerts for a short fixed list of
  security events (SEC-05).
- **The daily batch** can be checked by an accountant or a local admin. Only a local admin reverses (4.4).
  Only a local admin signs off a period (section 2).

**Left open** before this section (the planner's reading):

1. **No stop above the company at run time.** Changing `AGENTS` needs the host's dashboard and a deploy,
   and deploys are manual.
2. **A lane's owner can leave.** The plan records the owner and says the agent's rights come from that
   person. It does not say what the lane does when that account is disabled. In the code, no route can
   disable a local admin at all (15.2, fact 13).
3. **Nothing can only look.** The lowest role, the accountant, can upload and submit. An auditor or an owner
   who only reads has no role.
4. **Changing power needs no second proof.** Switching a lane live or raising a limit needs a signed-in
   session and nothing more.
5. **A company cannot easily see who looked at it.** A support session is one row among its audit rows.
6. **The matrix is nowhere.** It exists only as about 300 role sets in route files.

**What closes each gap now:** 1 by RBAC-03; 2 by AG-05's new rule and RBAC-05; 3 by RBAC-06, next; 4 by
RBAC-05; 5 by RBAC-04, next; 6 by RBAC-01.

### 15.4 What standards and other products do

**Verified** on 17 December in a saved copy of each page: every quotation below was found by an exact search
of the saved text. The sources are rows 269 to 287 of section 16. The right-hand column is the planner's
reading of what the source means for AccordAI.

**Roles, duties and checks**

| What the source says | Source | What the design takes from it |
|---|---|---|
| Role-based access control "was in fact designed with SoD in mind". The static kind of separation of duty "adds relations among roles with respect to user assignments". The dynamic kind covers "roles activated as part of a user's session" | NIST `[269]` | Separation comes in two kinds. Static: roles one person should not be given together. Dynamic: a person may hold both and may not use both at once. The code's "approver is never the submitter" is of the dynamic kind, applied to one document (rule 2) |
| AC-5: "Define system access authorizations to support separation of duties." It "helps to reduce the risk of malevolent activity without collusion" | NIST SP 800-53 `[270]` | Duties are split so that one person cannot do harm alone. Hence three duties: govern, decide, prepare |
| AC-6: least privilege covers "users (or processes acting on behalf of users)", limited to what is "necessary to accomplish assigned organizational tasks" | `[270]` | An agent is a process acting for a person. It gets a lane, not a role's full rights (rule 5) |
| AC-6(5): "Restrict privileged accounts on the system to" named people or roles. AC-6(9): "Log the execution of privileged functions." | `[270]` | Few admins, and every use of an admin power is logged. Both hold today |
| AC-3(2): "Enforce dual authorization for" chosen privileged actions. "Dual authorization, also known as two-person control, reduces risk related to insider threats" | `[270]` | Two people to make an admin (rule 6). For raising a platform ceiling the decision is a 24-hour wait with an alert, because two Super Admins is not practical yet (15.11) |
| IA-11: "Require users to re-authenticate when" the organisation says the situation calls for it | `[270]` | A fresh authenticator code before a sensitive change (rule 6, RBAC-05) |
| AC-2 j: "Review accounts for compliance with account management requirements" at a set frequency | `[270]` | The monthly look at access (15.7) |
| "Except for public resources, deny by default." And: "Implement access control mechanisms once and re-use them throughout the application" | OWASP A01 `[271]` | One matrix, and a route with no row is refused (rule 7) |
| The cheat sheet's headings include "Deny by Default", "Validate the Permissions on Every Request" and "Create Unit and Integration Test Cases for Authorization Logic" | OWASP `[272]` | RBAC-01 is exactly such a test |
| The same cheat sheet has a heading "Prefer Attribute and Relationship Based Access Control over RBAC" | `[272]` | A caution. Roles alone are too coarse, which is why every power here also has a scope: a company, a person's own items, a lane |

**Accounting products**

| What the source says | Source | What the design takes from it |
|---|---|---|
| "Read Only is now Viewer" and "Advisor is now Administrator". For purchase orders: "View, edit and approve are separate" | Xero `[273]` | A read-only role is normal in accounting software (RBAC-06). Approving is treated as its own permission (RBAC-07) |
| "Custom roles let you create your own roles and define access to specific areas in QuickBooks Online." The page links to custom roles "in QuickBooks Online Advanced" | Intuit `[274]` | Fine-grained roles are a higher-plan feature. A few fixed roles are the normal starting point |
| An approver has a limit: "Specify the maximum purchase amount in LCY that the person identified in the User ID field can approve." And: "it's important that the same user isn't both a requestor and an approver in a workflow user group" | Microsoft Business Central `[275]` | An approval limit is a standard control. AccordAI stores one per company and never reads it (15.2, fact 6). The requester is kept apart from the approver, as in AccordAI's code |
| AutoCount "allows you to set access rights of a user or user group to about 2,500 control items" | AutoCount `[276]` | Malaysian accountants know access rights. But 2,500 items is the other extreme. This design keeps about 35 rows |
| "Using Maintain User Group is an ideal method to apply the same access rights to certain users" | SQL Account `[277]` | Rights are given to groups, not person by person. A role is such a group |
| "When you can't segregate duties, establish properly designed compensating controls that are sufficient to mitigate key areas of risk." The duties to keep apart are "custody, recording, reconciliation and authorization" | Washington State Auditor `[278]` | A two-person company cannot split everything. Then the system must show the overlap and name the check that makes up for it (rule 2, RBAC-02). The guide is written for small public bodies; the principle carries over |

**People in control of AI**

| What the source says | Source | What the design takes from it |
|---|---|---|
| MANAGE 2.4: "Mechanisms are in place and applied, and responsibilities are assigned and understood, to supersede, disengage, or deactivate AI systems that demonstrate performance or outcomes inconsistent with intended use." | NIST AI RMF `[279]` | Stopping is a named duty of named roles, and it must work in practice (rule 4, RBAC-03) |
| The person overseeing must be able "to intervene in the operation of the high-risk AI system", or to "interrupt the system through a 'stop' button or a similar procedure that allows the system to come to a halt in a safe state" | EU AI Act, Article 14(4)(e) `[280]` | A stop that leaves things in a safe state: a hold that pauses, and lifting it gives back the same settings. Used as a benchmark only, not as a claim about AccordAI's legal class. Read from a mirror, not the official text |
| "Implement authorization in downstream systems rather than relying on an LLM to decide if an action is allowed or not." And: "require a human to approve high-impact actions before they are taken" | OWASP LLM06 `[281]` | The agent is one more column of the same matrix, checked by the same code as a person (rule 7) |
| An agent's authority should be "scoped, time- or session-bound, non-transferable, and follow the principle of least privilege by default". "Enforce human approval through system-level controls where possible" | IMDA, Singapore `[282]` | "Non-transferable" is the basis for rule 5: the right was lent by one named admin, so it does not pass to nobody when that admin leaves. That step is the planner's inference |
| The framework allows "temporarily halting agent execution until a human reviewer can assess" | `[282]` | A pause that waits for a person is a normal control |
| "Members of your organization can only access the agents that you have allowed." Admins manage agents, "including blocking agents that are deemed unsafe or noncompliant" | Microsoft 365 `[286]` | In a large product, the customer's own admin allows and blocks agents (rule 3) |

**The operator's access to a customer's data**

| What the source says | Source | What the design takes from it |
|---|---|---|
| Microsoft cannot "access your content to do service operations without your explicit approval". If the customer does not "approve the request within 12 hours, the request expires and no access is granted". "All actions performed by a Microsoft engineer are logged in the audit log." | Microsoft Customer Lockbox `[283]` | The strongest pattern: the customer approves first, the access is timed, and every action is logged. AccordAI has the timing and the log. It lacks the customer's part (RBAC-04) |
| "Access is granted only after the Access Approval request is approved." | Google Cloud `[284]` | The same pattern from a second vendor |
| For support to see a company's books, "you'll need to create a new accountant user profile for them" | Intuit `[285]` | In an accounting product, the customer lets support in. The page gives no time limit and no logging rule |
| "Configure alerts for every use of an emergency access account." After any use, "conduct a review to determine whether the use was authorized" | Microsoft Entra `[287]` | Where access cannot wait for approval: alert on every use and review afterwards. This is the "told" default of decision 5 (15.11) |

**What the sources do not show**

- No page read describes an AI agent's right to act ending when the person who granted it leaves. Rule 5's
  second half is the planner's inference from "non-transferable" `[282]` and least privilege `[270]`.
- No page read says whether any accounting vendor can switch an agent on for a customer. Rule 3 rests on the
  plan's own decision (5.9) and on separation of duties, not on a vendor's practice.
- Customer Lockbox and Access Approval are features of very large vendors. "The company is told" is the cheap
  step; "the company is asked first" is the Lockbox step.
- No page read shows access that ends by itself on a date in these accounting products. The viewer's end
  date (RBAC-06) is the planner's idea, taken from the time limit on support sessions.
- Not established: Xero's rule for its own support staff; whether QuickBooks support access expires; the
  official EUR-Lex wording of Article 14, which would not load; the wording of the accountancy bodies on
  compensating controls, which was seen in search results only and is not used here.

### 15.5 The categorisation

**Decided (relayed), 17 December** (decision 1 in 15.11). Three small tables: the kinds of power, where they
are held, and the roles as bundles.

**Five kinds of power**

| Power | What it is | Examples |
|---|---|---|
| Operate | Keep the platform running. Never a view of a company's books | Create a company, set seats, watch health, halt automation |
| Govern | Set the rules that others work under, inside one company | Invite people, switch a lane, set a limit, choose the intake mode |
| Decide | Give the approval that makes something final | Approve, post, reverse, sign off a period |
| Prepare | Do the work that someone else will decide on | Upload, correct, code, match, submit, draft |
| Look | Read, and nothing else | Reports, records, the agent log, evidence packs |

**Where a power is held:** the platform (no company); one company; a person's own items; and, for an
agent, one lane in one company. Firm mode would add "several companies" (N12).

**The roles, as bundles**

| Role | Scope | Powers | In the code today |
|---|---|---|---|
| Super Admin (`super_admin`) | Platform | Operate. Looks at one company only inside a support session | Yes |
| Local admin (`local_admin`) | One company | Govern and decide. Also prepares, except submitting for approval | Yes |
| Accountant (`accountant`) | One company | Prepare. Checks the daily batch | Yes |
| Agent (`agent`) | One lane in one company | Prepare. Decides only inside a live lane, on a right lent by a local admin | Agreed (AG-03) |
| Viewer | One company, until a date | Look | No. Decided, and next: RBAC-06 |
| Submitter | Own items in one company | Prepare, for capture only | No. An idea for later, with phone capture (N13) |
| Firm staff | Several companies | A company role in each client, and a view across them | No. Approved in principle and first after the core (FIRM-01, 14.8), after SPK-05 |
| System | The scheduler and its jobs | None of its own | Yes, as a name in the audit log |

**Eight rules that follow**

1. **A power is held per company.** One person has one role in each company they belong to. Today that is
   one company. The rule still holds when firm mode adds a membership table.
2. **Governing, deciding and preparing are three duties.** One person may hold two only where the system
   shows it and a second check exists. Today the approver is never the submitter, Fraud Shield flags it
   (both in code), and the daily batch looks afterwards (agreed). Basis: `[269]`, `[270]`, `[278]`.
3. **The platform never decides for a company.** The Super Admin sets ceilings and can halt. It cannot
   switch a lane on, approve, post, or change a company's settings.
4. **Stopping is cheap and starting is earned.** Anyone with authority over a scope may stop automation in
   it, with no evidence. Only the company's own admin may start it, and only with shadow evidence. This is
   principle 5 of 5.1, applied to roles. Basis: `[279]`, `[280]`.
5. **An agent's right to post is a loan.** A named local admin lends it by switching a lane live (decided,
   5.11). **Decided (relayed):** when that person is disabled or stops being an admin, the loan ends. The
   lane falls back to shadow until another admin confirms it. Basis: `[282]`, and the planner's inference (15.4).
6. **Giving and removing power is itself controlled.** A fresh authenticator code for the changes that
   matter; two people to make an admin; an admin who leaves can be disabled; a company never loses its last
   admin. Basis: `[270]` (IA-11 and AC-3(2)).
7. **Deny by default, in one place, and tested.** A route with no row in the matrix fails the test.
   Basis: `[271]`, `[272]`, `[281]`.
8. **A company can see everyone who can see it:** its people, its agents, its viewers, and each support
   session with its reason. Basis: `[283]`, `[284]`, `[287]`.

### 15.6 The matrix: role by action

**Decided (relayed), 17 December**, as the target. **Bold** cells are new, and each is built by a package in
15.9 unless the cell says otherwise. The other cells follow the code or the agreed plan, as read for 15.2
and 15.3. The planner did not read all 300 routes one by one; RBAC-01's test is what proves each cell.

- **Session:** read-only, inside a support session. **Counts:** totals and rates, never amounts or names.
- **Lane:** only inside a lane that a local admin has switched live, and within its limits.
- **Stop only:** may pause, and may not resume. **?:** not read in the code.
- The whole Viewer column is new, and it is built after the core (RBAC-06, next).

| Action | Super Admin | Local admin | Accountant | Viewer | Agent |
|---|---|---|---|---|---|
| **Look** | | | | | |
| A company's documents, records, ledger and reports | Session | Yes | Yes | Yes | Through its tools |
| The agent log, the shadow report and evidence packs | Session | Yes | Yes | Yes | Writes the log |
| The trail of people's actions in the company | Session | Yes | ? | Yes | No |
| Who has access, and each support session with its reason | Its own sessions | **Yes** | No | No | No |
| Platform health, and figures across companies | Counts | No | No | No | No |
| **Prepare** | | | | | |
| Upload or capture a document | No | Yes | Yes | No | Files what intake accepted |
| Correct fields, choose the account, submit for approval | No | No | Yes | No | Yes |
| Suggest a bank match; draft a journal, an accrual or a reminder | No | Yes | Yes | No | Yes |
| Mark a coded close step done, with its pack (AG-34, proposed) | No | Yes | Yes | No | When its check passes |
| **Decide** | | | | | |
| Approve a document that someone else submitted | No | Yes | No | No | Lane |
| Post to the ledger | No | Yes | No | No | Lane |
| Confirm a bank match, so that its payment posts | No | Yes | No. The match waits for an admin | No | Lane |
| Reverse a posted entry | No | Yes | Flags it | No | No |
| Review the daily batch | No | Yes | Yes | No | No |
| Sign off and lock a period; reopen it | No | Yes | No | No | No |
| Anything on the "never without a person" list (4.1) | No | Yes, each time | Prepares | No | Never |
| Release a held email (FE-05) | No | Yes | ? | No | No |
| **Govern a company** | | | | | |
| Invite an accountant | Can add one today. **Target: only on the company's request.** No decided package builds this yet (15.11) | Yes | No | No | No |
| Disable an accountant | No | Yes | No | No | No |
| Disable a local admin (nobody can today) | **Yes, on the company's request** | **Yes: another admin, never the last one** | No | No | No |
| Make someone a local admin | Yes, **on the company's request** | **Asks** | No | No | No |
| Put a lane in shadow; set its limit, caps and sample rate | No | Yes | No | No | No |
| Switch a lane live | No | Yes, with shadow evidence **and a fresh code** | No | No | No |
| Pause a lane, or everything in the company | **Stop only** | Yes | **Stop only** | No | Stop only |
| Resume after a pause | **Lifts its own hold only** | Yes | No | No | No |
| Intake mode, excluded suppliers, "two people above RM X" | No | Yes | No | No | No |
| Enter or replace MyInvois credentials (EINV-02, proposed) | No | Yes | No | No | No |
| Give a viewer access until a date | No | **Yes** | No | No | No |
| See and end support access; require to be asked first | No | **Yes** | No | No | No |

**Governing the platform** belongs to the Super Admin alone. Every other role has "No" in each row.

| Action | Super Admin |
|---|---|
| Create, suspend or close a company; set its seats | Yes |
| Approve an authenticator recovery (SEC-01) | Yes |
| Edit the three platform ceilings (AG-05) | Yes. **A raise takes effect 24 hours later, after an alert to each company's local admins. A cut is immediate** |
| Stop automation for one company, or for all | **Yes** |
| Choose the model and where it runs; promote a changed prompt or model (LRN-02, proposed) | Yes, after it has won in shadow |
| Open a support session | Yes: read-only, with a reason, 30 minutes at most. **The company is told, and a company can require to be asked first** |

### 15.7 The local admin: the person who lends and withdraws autonomy

**Decided (relayed)** as the design. The local admin's 37 pages stay. What changes is that this person now
answers for what agents do in the company. Seven areas, each marked with what exists.

| Area | What the local admin does there | State |
|---|---|---|
| Today | Decides what agents could not: "Needs you", "To approve", the daily batch | Agreed: FE-02. The pages `today` and `ai-inbox` exist |
| Automation | Sees each lane's mode, evidence, limits and owner. Switches a lane, pauses it, resumes it | Agreed: FE-01 (read-only), then FE-02 |
| People and duties | Sees who can do what, who owns each lane, and where one person holds two duties | Decided, next: RBAC-02, FE-10. The `users` page exists |
| Controls | Validation rules, the approval rule, the bank-detail hold, the intake mode, period locks | Exists, or agreed: AG-05, SEC-06, FE-05 |
| Trust and access | Sees each admin's authenticator state, recent alerts, every support session and every viewer | Decided: RBAC-04, FE-10 and RBAC-06 next. Alerts are agreed (SEC-05) |
| Connections | MyInvois credentials, the export | The `myinvois` page exists. EINV-02 is approved in principle; INT-01 is agreed |
| Results | Workload, review time, touchless rate, evaluation | Agreed: FE-03. The `evaluation` page exists |

Ideas for this role. Each says where it stands:

- **The switch explains itself.** A lane that cannot go live says which fact is missing: too few decided
  items, agreement under the threshold, or a batch overdue. It reads AG-05's reasons, and no model writes it.
  **Proposal**, not packaged.
- **A dry run before a limit is raised.** Before the admin saves a higher limit, the screen shows what it
  would have done last month: how many items would have moved from a person to the lane, and their total.
  It is counted from the log, in the way AG-12 already replays evidence. **Proposal**, not packaged.
- **The owner card.** Each live lane names its owner. If that account is disabled, the lane falls to shadow
  and every remaining admin is alerted (rule 5). **Decided**: AG-05 holds the rule, and FE-10 shows the card.
- **Anyone in the company can stop.** An accountant who sees something wrong can pause a lane. Only a local
  admin resumes it, and gives a reason. **Decided (relayed)**, and written into FE-02 and AG-05 (15.11).
- **A fresh code for six changes:** switching a lane live, raising a limit, switching off the bank-detail
  hold, widening the intake mode, entering MyInvois credentials, and asking for a new admin.
  **Decided** as part of RBAC-05, which wires three of the six (15.9).
- **A monthly look at access.** Once a month the admin confirms the people list and the lane owners. The
  confirmation is recorded. It costs one screen and catches accounts nobody remembers. **Proposal**, not packaged.

### 15.8 The Super Admin: the operator who can halt and cannot start

**Decided (relayed)** as the design. The Super Admin's twelve pages stay. Six areas:

| Area | What the Super Admin does there | State |
|---|---|---|
| Companies | Approves a company, sets seats, follows set-up: first admin active, authenticator set, lanes in shadow | The `tenants` and `approvals` pages exist. AG-33 (agreed) adds lanes, as counts |
| Safety | Stops automation for one company or for all, with a reason. Edits the three ceilings | Decided, core: RBAC-03, FE-11. The ceilings are agreed (AG-05) |
| AI release | Sees which model and prompt are live, and the results on the synthetic world. Promotes a change or goes back | Decided: EVAL-01 (13.7). In principle: LRN-02 (14.8) |
| Health | Queue, errors, speed, and use of the free model allowance by company, as counts | The `performance` and `processing` pages exist. FE-03 is agreed; OBS-01 is decided (13.7) |
| Support and security | Opens a support session. Approves an authenticator recovery. Reads security events as kinds and counts | Agreed: SEC-01, SEC-03, SEC-05. FIX-01 is decided (13.7) |
| Platform settings | Time zone, upload limits, session length | Exists |

What this role must never have:

- a switch that turns a lane on for a company, or changes a company's limit;
- an approve, post or reverse button;
- a way to change a company's people that the company did not ask for and cannot see;
- any amount, supplier name or document outside a support session;
- a company's MyInvois secret.

Two more points:

- **A stop is a layer, not an edit.** A platform hold sits on top of what the company chose. Lifting it
  gives back exactly the company's own settings, so the Super Admin never chooses which lanes run.
- **The role is three duties in one account:** operations, support and security, and AI release. **Decided by Jonathan
  (relayed), 17 December:** the student team holds the role, and all three duties, during development and UAT. It is
  looked at again at hand-over to SAIC (10.2). The duties stay named apart so that they can be split then. Splitting
  them is not packaged.

Above every role in the app sit the hosting, database and model-provider accounts. Whoever holds them can
read the database, and no role here limits them. Section 6 and GOV-01 handle them.

The Super Admin's two record pages stay, and show records only inside a support session (decision 10 in
15.11). FIX-01, decided on 17 December (13.7), is the package that lets that console open a session.

### 15.9 The nine role packages

**Decided (relayed), 17 December** (decision 2 in 15.11). All nine are agreed packages: four in the core
slice, four next and one later. RBAC-06 moved from later to next when Jonathan answered the question about
auditors (10.2). The texts follow the form of section 9, and the coordinator's readiness
check applies to each before a builder starts (4.9). Rounds are those of 9.9 and 9.10.

| ID | Repository | Size | Group, and round | What it does |
|---|---|---|---|---|
| RBAC-01 | Backend | S | Core, round 6 | The matrix as files, and a test that walks every route as every role |
| RBAC-03 | Backend | S | Core, round 10 | A platform hold at run time, for one company or for all |
| FE-11 | Frontend | S | Core, round 13 | Super Admin: the stop, the holds and their history |
| RBAC-05 | Backend | M | Core, round 16 | Two people to make an admin; disabling an admin; a fresh code for sensitive changes |
| RBAC-04 | Backend | S | Next, round 20 | Support access the company is told about, can end, and can ask to approve first |
| RBAC-02 | Backend | S | Next, round 22 | "People and duties": who can do what, each lane's owner, and one person holding two duties |
| FE-10 | Frontend | M | Next, round 24 | Local admin: "People and duties" and "Trust and access" |
| RBAC-06 | Backend | M | Next since 10.2, round 24 | Viewer: read-only access with an end date |
| RBAC-07 | Backend | M | Later (stretch in 9.10), round 33 | Duties split by the stored permissions: an approver who is not an admin |

**RBAC-01 · The role matrix as files, and a test that walks every route** (S, risk: low; **new, decided 17
December**; core)
- Goal and tier: one place that says which role may call which route, and a test that fails when the code
  and that place disagree (15.5, rule 7). Moves no tier.
- Touches: new `security/role_matrix/__init__.py` and one small data file beside it for each route module,
  found by folder; new `tests/integration/test_role_matrix_postgres.py`. No route file.
- Needs: SEC-03, whose route walk it reuses.
- Done when: every registered route has a row in the matrix file of its own route module, with the roles
  it accepts and whether a Super Admin needs a support session; the test calls each route as each of the
  three roles and as nobody, and compares the answer with the file; a route with no row fails; a route
  whose roles changed while its file did not fails; agents are not a column, because an agent cannot sign
  in (AG-03) and its actions are decided by `decide` (AG-05); the two permission routes are marked "stored,
  not enforced".
- Measure: no route is left out; the run takes under a minute; a role set changed on purpose fails the test.
- Rule for every later package: RBAC-01 covers every route that exists when it merges. From then on, a
  package that adds or changes a route edits the matrix file of that route module in the same pull request.
  One file for each route module keeps two parallel packages off the same file (9.8). The first version of
  this package named a single file, which every later package would have had to edit.

**RBAC-03 · Platform hold at run time** (S, risk: medium; **new, decided 17 December**; core)
- Goal and tier: the Super Admin can stop automatic actions for one company or for all, at once and with no
  deploy (15.5, rule 4). It can only lower a tier.
- Touches: one migration for `platform_holds`, with `database/PostgreSQL Database schema.sql` (after AG-03
  and before MAIL-02, 9.8); one check in `services/agents/policy_store.py` where the policy is loaded (after
  AG-05); new `services/routes/agents/platform_hold.py`; new
  `tests/integration/test_platform_hold_postgres.py`.
- Needs: AG-05 and AG-08. Alone on the schema file.
- Done when: `platform_holds` is append-only and records who placed a hold, when, on one company or on all,
  the reason, and who lifted it; only a Super Admin can place or lift one, each time with a reason; a hold
  is a layer over the company's settings and changes none of them, so lifting it gives back exactly what
  the company had chosen; while a hold is in force the held companies behave as paused, and from the next
  tick no agent job is claimed and no action runs for them; if the table cannot be read, nothing runs;
  placing and lifting are written to the agent log, where SEC-05's "the stop switch used" rule finds them;
  a Super Admin's call to any company policy route is still refused; a Super Admin lifts only a platform
  hold and cannot resume a company's own pause.
- Measure: a seeded company with a live lane and 20 queued jobs. After the hold, 0 of 20 act; with the table
  unreadable nothing acts; after lifting, every lane has the mode it had before.

**FE-11 · Platform stop on the Super Admin console** (S, risk: low; frontend repository; **new, decided 17
December**; core)
- Goal and tier: the screen for RBAC-03. Moves no tier.
- Touches: the Super Admin dashboard feature, and the frontend `routes.ts` and navigation, one package at a
  time and ahead of the settings screens (9.8). The planner read the frontend by file names only, so the
  folder is named at the readiness check.
- Needs: RBAC-03 and FE-01.
- Done when: a Super Admin sees every hold in force and the history of holds; can stop one company or all
  with a reason, and lift a hold in one step; sees for each company only counts of lanes by mode, never an
  amount, a supplier or a document; has no control that switches a lane on or changes a company's limit.
- Measure: a browser test: stop one company, see its lanes held, lift the hold, see them as before.

**RBAC-05 · Control over who holds power** (M, risk: medium; **new, decided 17 December**; core)
- Goal and tier: giving and removing power is itself controlled (15.5, rule 6). Moves no tier.
- Touches: new `security/step_up.py`; `services/routes/agents/policy.py` (after AG-05);
  `services/routes/admin/routes.py` (after AG-03); new `tests/integration/test_power_changes_postgres.py`.
  No migration: a request for a new admin is a row in the audit log.
- Needs: SEC-01, AG-03 and AG-05.
- Done when: a local admin can ask for another local admin, and the Super Admin's existing route adds one
  only when a recent request from an active local admin of that company exists, except for a company's
  first admin; a local admin can disable another local admin of the same company at once, and the Super
  Admin can do so on the company's request, each with a reason in the log; nobody can disable a company's
  last active local admin; on the first decision after its owner is disabled, that owner's lane reads
  "shadow" (AG-05's rule), and SEC-05's alert reaches the remaining admins; switching a lane live, raising
  a limit and asking for a new admin are refused, with a reason code, without an authenticator code from
  the last five minutes.
- Measure: each rule has one test that passes and one that is refused with its reason code.
- Limit: the fresh-code rule sits behind one setting that is off by default. A host switches it on once a
  screen can ask for the code (15.11, open points). Three more changes should ask for a code: switching off
  the bank-detail hold, widening the intake mode, and entering MyInvois credentials. Their route files
  belong to other packages, so this package does not edit them.
- Added on 17 December (decided, relayed; 4.11 and 15.11, open point 4): the request check covers both roles. The
  Super Admin's route also adds an accountant to a company only on a recent request from an active local admin of
  that company, since it is the same route.

**RBAC-04 · Support access the company can see** (S, risk: low; **new, decided 17 December**; next)
- Goal and tier: a company knows whenever the platform looks at its books (15.5, rule 8). Moves no tier.
- Touches: one rule in `services/alerts/rules.py` (after SEC-05); the session route in
  `services/routes/workspace/routes.py` (after SEC-03); new `services/routes/agents/support_access.py`; one
  migration that adds the state "requested" to `support_sessions`, with
  `database/PostgreSQL Database schema.sql`; new `tests/integration/test_support_access_postgres.py`.
- Needs: SEC-03 and SEC-05. Alone on the schema file. It is built and tested through the API. What puts a
  support session on the Super Admin's screen is FIX-01, which is decided (13.7).
- Done when: opening a session alerts the company's local admins on the next run with who, why and until
  when, and with no amount; a local admin can list every session on the company, past and present, with
  its reason, and can end one that is active; "the company is told" is the default; a company can switch
  on "ask first", and then a session starts only when one of its local admins approves the request;
  requests waiting for more than a day are counted for the platform admin; an authenticator recovery needs
  no session, so a locked-out admin is not blocked.
- Measure: tests for a session that is told, one that is asked for and approved, one that is asked for and
  never approved, and one that an admin ends.

**RBAC-02 · People and duties** (S, risk: low; **new, decided 17 December**; next)
- Goal and tier: a local admin sees who can do what, and where one person holds two duties (15.5, rule 2).
  Moves no tier.
- Touches: new `services/controls/duties.py`; new `services/routes/agents/duties.py`; new
  `tests/integration/test_duties_postgres.py`.
- Needs: AG-05 and RBAC-01.
- Done when: one read-only answer lists each person with role, status and authenticator state, and each
  lane with its mode and owner; it lists four conflicts: a company with one active local admin, a lane
  whose owner is disabled, an admin who is the only reviewer of the daily batch, and an admin with no
  authenticator; each conflict names the check that makes up for it, or says there is none; no model
  writes any of it.
- Measure: on the synthetic world, four planted conflicts: all four are listed and none is invented.

**FE-10 · Local admin: People and duties, Trust and access** (M, risk: low; frontend repository; **new,
decided 17 December**; next)
- Goal and tier: the screens for RBAC-02, RBAC-04 and RBAC-05. Moves no tier.
- Touches: the users feature and a new access tab; the frontend `routes.ts` and navigation, one package at
  a time (9.8). The folders are named at the readiness check.
- Needs: RBAC-02, RBAC-04, RBAC-05 and FE-02.
- Done when: the screen shows RBAC-02's answer, and each warning says what to do; it lists support sessions
  with their reasons, lets a local admin end one, and holds the "ask first" switch; a local admin can ask
  for a new admin and disable another admin; the screen asks for an authenticator code whenever the server
  requires one, after which RBAC-05's setting can be switched on for the host.
- Measure: a browser test on RBAC-02's planted conflicts.

**RBAC-06 · Viewer: read-only access with an end date** (M, risk: medium; **new, decided 17 December**;
next, since 10.2)
- Goal and tier: an auditor or an owner can look and do nothing else (15.5). Moves no tier.
- Touches: one migration for the role value and an end date, with
  `database/PostgreSQL Database schema.sql`; one read-only guard in `main.py`, beside the support-session
  guard (after AG-03); the invite route in `services/routes/admin/routes.py` (after RBAC-05); the matrix
  files gain a column; new `tests/integration/test_viewer_postgres.py`.
- Needs: SEC-03, AG-03, RBAC-01 and RBAC-05. Alone on the schema file. It reads best once evidence packs
  exist, and their package, EVD-01, is decided for the core (14.8).
- Done when: a local admin can give a named person viewer access to the company until a date; every request
  of a viewer that is not a read is refused; a read changes nothing except the audit log; the day after the
  end date, sign-in is refused; viewers are on the company's access list.
- Measure: walk every route as a viewer; table row counts are equal before and after, apart from the audit
  log.

**RBAC-07 · Duties by stored permission** (M, risk: medium; **new, decided 17 December**; later, if SAIC
asks)
- Goal and tier: a company can give approval to someone who is not an admin (15.5, rule 2). Moves no tier.
- Touches: `services/routes/admin/routes.py` (after RBAC-06); `services/routes/documents/routes.py` and
  `services/routes/bank/routes.py`, each after the last package that owns it (9.8); the other decision
  routes, named at the readiness check; new `tests/integration/test_permission_duties_postgres.py`.
- Needs: RBAC-01 and RBAC-05.
- Done when: first, only a company's own local admin can set a permission for its users, and a Super Admin
  no longer can; the catalogue gains keys for the decisions that have none; then the five decisions
  (approve, post, confirm a match, reverse, sign off) read the stored permissions; an accountant given
  approval approves another person's submission, never their own, and still cannot post.
- Measure: one test for each decision, as an accountant with and without the permission.

Each one in the north-star form: confidence, the cheapest test with its pass bar, and the biggest risk.

| ID | Confidence, and why | Cheapest test, and its pass bar | Biggest risk, and how we would know early |
|---|---|---|---|
| RBAC-01 | **High.** It is data files and a loop. SEC-03 builds the loop | Classify every registered route into a matrix row. Pass: no route is left out; the test fails when any route's role set changes and the file does not; it runs in under a minute | The file drifts from the code. A new route with no row fails the test on the same PR |
| RBAC-02 | **High.** It reads three tables and the log | On the synthetic world, plant four conflicts: a company with one admin; a lane whose owner is disabled; an admin who is the only batch reviewer; a person with no authenticator. Pass: all four listed, none invented | A warning nobody can act on in a two-person company. Each conflict names the check that compensates, or says there is none |
| RBAC-03 | **High.** One table and one check, in the place that already refuses when the policy cannot be loaded | A seeded company with a live lane and 20 queued jobs. Pass: after the hold, 0 of 20 act; with the table unreadable nothing acts; lifting gives back the same modes; a Super Admin's call to any company policy route is refused | The check sits on one path and misses another. A test per lane, found by folder, shows a lane that still acts |
| RBAC-04 | **High** for telling the company; **medium** for asking first | Open a session on a seeded company. Pass: its admins are alerted on the next run, with no amount in the message; the session is on the company's list with its reason; with "ask first" on, it cannot start until an admin approves | "Ask first" blocks help when the only admin is locked out. A recovery approval needs no session, and the count of requests waiting over a day is watched |
| RBAC-05 | **Medium to high.** The code check exists; the five rules touch two busy files | Each wired change without a code from the last five minutes. Pass: all refused with a reason code; one admin can disable another, and the last one cannot be disabled; a lane reads "shadow" on the first decision after its owner is disabled | Friction, so admins leave lanes off. Count the refused changes that were never tried again |
| RBAC-06 | **Medium.** The guard is simple; proving that no read has a side effect is the work | Walk every route as a viewer. Pass: every request that is not a read is refused; table row counts are the same before and after, apart from the audit log; the day after the end date, sign-in is refused | A read that writes. The row-count check finds it |
| RBAC-07 | **Medium.** It moves five decision routes from role names to stored permissions | An accountant given `documents.approve`. Pass: approves another's submission, never their own, and still cannot post | Two sources of truth while it is half done; RBAC-01's test covers both. Also, a Super Admin can set a permission for a user in any company today. That must be closed before permissions mean anything |
| FE-10 | **High** | A browser test on the planted conflicts of RBAC-02 | A page of warnings that reads as failure. Each line says what to do |
| FE-11 | **High** | A browser test: stop one company, see its lanes held, lift it, see them back | A stop pressed by mistake. It asks for a reason, and lifting is one click |

- **Not packaged:** the submitter role (with CAP-02 or firm mode); firm roles (FIRM-01, after SPK-05); the
  three Super Admin duties as separate accounts; the dry run of a limit; the monthly look at access.
- **Shared files** are listed in 9.8. RBAC-03, RBAC-04 and RBAC-06 each add a migration, so each is alone
  on the schema file in its round.
- **The count.** When these nine were decided there were 79 decided packages. Since the decisions on 13.7 and 14.8
  there were 98. With the UI track there are 115, with 19 more approved in principle (9.7).

**The stored permissions, and whether RBAC-07 needs an interim step**

- **Verified** on the frontend at `d2c4c47`: no screen shows or edits the 33 stored permissions. The client
  has two functions for them, in `src/lib/api/workflow.service.ts` at lines 177 and 178, and nothing calls
  either. So no user sees a permission editor today, and there is nothing to label or to hide.
- **Verified** on the backend: the two routes answer a direct call, and a Super Admin can set a permission
  for a user in any company (15.2, fact 3).
- **The planner's view.** No interim screen change is needed. RBAC-01 marks both routes "stored, not
  enforced" in the matrix, which is the label in the place builders read. Closing the Super Admin's reach
  is the first step of RBAC-07.
- **Decided (relayed), 17 December (4.11):** that first step moves forward into SEC-03's readiness check, as one more
  route on its list. It is a one-line refusal, and SEC-03 is already about the Super Admin's reach.

### 15.10 Build order: what comes first, and why

**Decided (relayed), 17 December.** The rounds are those of 9.9 and 9.10.

| Step | What | Group | Round | Why here |
|---|---|---|---|---|
| 1 | SEC-01, SEC-04, then SEC-03 | Core, agreed | 1 to 3 | Today's three roles must hold before a fourth is added |
| 2 | AG-03, then RBAC-01 beside AG-04 | Core | 4 to 6 | Agents get an identity. From round 7, every package that changes who can do what shows it on its pull request |
| 3 | AG-05 | Core, agreed | 7 | Only a local admin can change a lane. The four additions of 15.11 are built here |
| 4 | RBAC-03 | Core | 10 | The stop above the company exists before any screen can make a lane live |
| 5 | FE-01, then FE-11 | Core | 11 and 13 | People see what agents propose, and the Super Admin gets the stop, before anyone can switch a lane |
| 6 | FE-02 | Core, agreed | 15 | The company's own switches, limits and pause |
| 7 | RBAC-05 | Core | 16 | Before a lane goes live for any company that is not a demo company |
| 8 | RBAC-04 | Next | 20 | The alert that tells a company it was looked at needs SEC-05's job (round 8) |
| 9 | RBAC-02, then FE-10 | Next | 22 and 24 | Read-only, so it can wait. It shows SAIC who can do what |
| 10 | RBAC-06 | Next | 24 | After the routes it must refuse exist |
| 11 | RBAC-07 | Later | 33 | If SAIC asks for an approver who is not an admin |

- **The rule behind the order:** look before change, and stop before start.
- **No agreed package changes its round.** Three role packages share a slot with a small package that is
  already there: RBAC-01 after AG-08, RBAC-03 after RAG-01, and FE-11 after AG-18. RBAC-05 takes the free
  slot of round 16 (9.9).
- **One difference from the order first proposed.** RBAC-01 was placed before AG-03. Rounds 4 and 5 have
  no free slot, so it is in round 6, beside AG-04 and before AG-05.
- **Firm roles are approved in principle and come first after the core** (decided by Jonathan, relayed; 10.2). FIRM-01
  waits for SPK-05, which says how this matrix and RBAC-05 are extended for a person with several companies. The
  submitter role is still not decided.

### 15.11 Jonathan's ten decisions

**Decided (relayed), 17 December.** Jonathan's words, as the coordinator session reported them: "yes accpt
all". He accepted each point as the coordinator had recommended it to him.

| # | Decided | Where it is written |
|---|---|---|
| 1 | Use this categorisation: powers held at a scope. Merge the page into the plan as its own section, with its sources | Section 15; rows 269 to 287 of section 16 |
| 2 | The nine packages are approved. For now: RBAC-01, RBAC-03, FE-11, RBAC-05. Next: RBAC-04, RBAC-02, FE-10. Later: RBAC-06, RBAC-07. RBAC-06 moved to next later the same day (10.2, point 3) | 15.9, 9.7 to 9.10 |
| 3 | An accountant may pause automation, stop only. Only a local admin resumes | AG-05, FE-02 |
| 4 | When its owner leaves, a lane falls back to shadow until another local admin confirms it | AG-05. RBAC-05 adds the way to disable an admin and tests the whole path |
| 5 | Support access: the company is told by default. "Ask first" is a setting each company can switch on | RBAC-04 |
| 6 | Raising a platform ceiling: one Super Admin, then a 24-hour wait with an alert to each company's local admins before it takes effect. Two Super Admins is not practical during UAT; to be looked at again at hand-over to SAIC (10.2, point 1) | AG-05 (the wait), SEC-05 (the alert) |
| 7 | One approval limit. AG-05 reads the stored `approval_limit_amount`, and no second setting is added | AG-05, 4.8 |
| 8 | The three questions were to go to SAIC. **Decided by Jonathan (relayed), later the same day:** he answered them himself, and the email is not sent | 10.2, points 1 to 3 |
| 9 | A local admin can be disabled by another admin of the same company at once, or by the Super Admin on the company's request. The last admin never | RBAC-05 |
| 10 | The Super Admin's two record pages stay, and work only inside a support session | 15.8, and open point 1 below |

**What changed in agreed packages**

| Package | Change | From decision |
|---|---|---|
| AG-05 | An accountant or a local admin can pause, and only a local admin resumes. A live lane whose owner is no longer an active local admin of the company is treated as shadow. A raised platform ceiling takes effect 24 hours after it is saved; a lowered one at once. "Two people above RM X" reads the stored approval limit | 3, 4, 6, 7 |
| FE-02 | An accountant also sees the pause control and can only stop | 3 |
| SEC-05 | One more event raises an alert: a platform ceiling raised | 6 |

**Open points after the decisions.** None blocks a core package.

1. **FIX-01 is decided** (13.7), in round 3. Decision 10 and RBAC-04's screen both lean on it, because the Super
   Admin's console cannot open a support session today (13.3). This point is closed.
2. **Who asks for the fresh code?** RBAC-05 builds the rule in round 16, and FE-02's settings screen is
   built in round 15 without a prompt for it. So the rule stays switched off on a host until FE-10, which
   is next. **Decided (relayed), 17 December (4.11):** one more line in FE-02, so that the rule can be on for UAT.
   FE-10's long form also carries the two new actions of RBAC-05, asking for a new admin and disabling one.
   The short form on the first page did not spell that out.
3. **Three sensitive changes are not wired by RBAC-05:** switching off the bank-detail hold, widening the
   intake mode, and entering MyInvois credentials. SEC-06, MAIL-03 and EINV-02 (in principle) own those route
   files (15.9).
4. **The Super Admin can still add an accountant to a company** (15.2, fact 10). The matrix's target is
   "only on the company's request", and no decided package built it. **Decided (relayed), 17 December (4.11):**
   RBAC-05's request check covers both roles, since it is the same route.
5. **The stored permissions** need no interim screen change, because no screen shows them (15.9).
6. **Decision 6 is to be looked at again** at hand-over to SAIC. Until then the student team holds the Super Admin
   role (10.2, point 1).
7. **RBAC-06 reads best after EVD-01**, which is decided and in round 14 (14.8). RBAC-06 is in round 24.
8. **The matrix was written for one company per person.** Firm mode is now first after the core (10.2), so FIRM-01
   extends the matrix and RBAC-05. SPK-05's page says how.

### 15.12 Limits of this section

- **Nothing was run.** Every pass bar is a target until a builder measures it.
- **The planner read the roles in the schema, the session check, the support-session code, and the role
  sets in the bank and admin routes.** It did not read all 300 routes, and it listed the frontend pages
  without opening them.
- **Not checked in code:** whether an accountant can open the company's audit trail; who may record a
  bank-detail call-back; whether an accountant may release a held email (FE-05 names the local admin).
- **The matrix is a target.** Cells that are not bold were filled from 15.2 and 15.3, and RBAC-01 would
  prove or correct them.
- **SAIC has not answered** who should hold each role. The three questions are in 10.2.
- **Independence.** The planner cannot unread the other proposal. The method above is how it was kept out.
- **The decisions reached the planner through the coordinator session**, with Jonathan's words quoted once
  (15.11).
- **The frontend was searched for a permission screen** at `d2c4c47`, and none was found (15.9).

---

## 16. Sources

Status: **R** re-verified by the planning session on 16 Dec 2026; **V** opened by a research agent and opened
again by a second agent the same day; **O** opened by a research agent; **S** snippet, search result or
secondary summary only. Numbers 7, 11, 25, 26, 31 and 37 are unused. Sources 60 to 111 were added in
revision 2, 112 to 159 in revision 3, and 160 to 165 on approval. For those, **R** means the planner
re-opened the page on 16 December
and found the quoted words or figures on it. Some pages carried text addressed to AI agents: Digits' and
Rillet's help pages, the GLM-OCR model card, one Ollama and one Cloudflare documentation page, Google AI
Studio's terms and Voyage's FAQ. It was ignored. Sources 288 and 289 were added on 22 December; the planner
opened both that day.

Sources 166 to 200 were added on 17 December for section 12. For those, **R** means the planner found
the quoted words or figures in the copy of the page that a research agent saved on 16 or 17 December,
and **O** means a research agent opened the page on one of those days. One row can hold several pages
from the same publisher.

Sources 201 to 232 were added on 17 December for section 13, with the same meaning of **R** and **O**.
Where one row mixes the two, the pages the planner checked are marked (R). One vendor's documentation
carried a line addressed to automated readers (Curlec's). It was ignored.

Sources 233 to 268 were added on 17 December for section 14, with the same meaning of **R** and **O**.
Source 233 is marked **S**: the planner worked from a summary and did not open it. No page saved for
these rows carried text addressed to AI agents.

Sources 269 to 287 were added on 17 December for section 15. **R** means the planner found the quoted
words in the copy of the page that a research agent saved that day. Four Microsoft Learn pages carry a
line that points automated readers to a documentation index; it was not followed. The research notes are
files `agentic-research-22` and `agentic-research-23` in the same notes folder.

| # | Source | Status |
|---|---|---|
| 1 | Microsoft Learn, "Account Reconciliation Agent", updated 19 Nov 2026. https://learn.microsoft.com/en-us/dynamics365/finance/general-ledger/acct-rec-agent | R |
| 2 | Ramp Help Center, "AP Agents". https://support.ramp.com/hc/en-us/articles/47024360747027-AP-Agents-available-in-Ramp-Bill-Pay | R |
| 3 | Ramp Help Center, "Bill Pay Fraud". https://support.ramp.com/hc/en-us/articles/37791491771027-Bill-Pay-Fraud | O |
| 4 | Xero media release, 20 Aug 2026. https://www.xero.com/media-releases/new-ai-innovations-xerocon-denver/ | O |
| 5 | Vic.ai FAQ. https://www.vic.ai/faq | O |
| 6 | SAP News, 8 Oct 2025. https://news.sap.com/2025/10/sap-connect-finance-ai-innovation/ | O |
| 8 | Stampli, "Billy". https://www.stampli.com/billy/ | O |
| 9 | Tipalti, updated 24 Sep 2026. https://tipalti.com/?p=106124 | O |
| 10 | Deloitte, "Finance Trends 2027", 9 Sep 2026. https://www.deloitte.com/us/en/about/press-room/deloitte-finance-trends-2027-finance-leaders-balance-ambition-with-accountability.html | O |
| 12 | Workday (B. DeGraw, The Hackett Group), 8 Dec 2026. https://www.workday.com/en-us/perspectives/finance/ai-autonomy-finance-controls.html | R |
| 13 | Cloud Security Alliance, "Levels of Autonomy", 28 Jan 2026. https://cloudsecurityalliance.org/blog/2026/01/28/levels-of-autonomy | R |
| 14 | Cloud Security Alliance, "The Agentic Trust Framework", 2 Feb 2026. https://cloudsecurityalliance.org/blog/2026/02/02/the-agentic-trust-framework-zero-trust-governance-for-ai-agents | R |
| 15 | Feng, McDonald, Zhang, "Levels of Autonomy for AI Agents", 28 Jul 2025. https://knightcolumbia.org/content/levels-of-autonomy-for-ai-agents-1 | O |
| 16 | IMDA, "Model AI Governance Framework for Agentic AI" v1.5, 20 May 2026. https://www.imda.gov.sg/-/media/imda/files/about/emerging-tech-and-research/artificial-intelligence/mgf-for-agentic-ai.pdf (launch release, 22 Jan 2026: R) | O |
| 17 | Anthropic, "Building effective agents", 19 Dec 2024. https://www.anthropic.com/engineering/building-effective-agents | R |
| 18 | OpenAI, "A practical guide to building agents". https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf | O |
| 19 | Penrose, "Can LLMs Do Accounting?" (AccountingBench), undated. https://accounting.penrose.com/ | R |
| 20 | Berkeley Function Calling Leaderboard V4, updated 12 Apr 2026. https://gorilla.cs.berkeley.edu/leaderboard.html | O, figures not re-checked |
| 21 | Yao et al., "tau-bench", 17 Jun 2024. https://arxiv.org/abs/2406.12045 | O |
| 22 | Meta, "Agents Rule of Two", 31 Oct 2025. https://ai.meta.com/blog/practical-ai-agent-security/ | R |
| 23 | OWASP, LLM01:2025 and LLM06:2025. https://genai.owasp.org/llmrisk/llm01-prompt-injection/ | O |
| 24 | OWASP, "Top 10 for Agentic Applications 2026" (ASI01, ASI06), Dec 2025. https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/ | O |
| 27 | ICAEW on ISA 315 (Revised 2019), 8 Nov 2022. https://www.icaew.com/technical/audit-and-assurance/audit/risk-assessment-internal-control-and-response/isa-315-the-entitys-it-systems-and-related-risks | O |
| 28 | Journal of Accountancy on COSO's generative AI guidance, 26 Feb 2026. https://www.journalofaccountancy.com/news/2026/feb/coso-creates-audit-ready-guidance-for-governing-generative-ai/ | O, summary |
| 29 | ICAEW on the FRC's guidance, 6 May 2026. https://www.icaew.com/insights/viewpoints-on-the-news/2026/may-2026/how-helpful-is-frc-guidance-on-generative-and-agentic-ai | O, commentary |
| 30 | CFO Dive on the AICPA practice aid, 13 Oct 2026. https://www.cfodive.com/news/aicpa-issues-guidance-ai-assisted-auditing/832907/ | O, news |
| 32 | EU AI Act, Annex III. https://ai-act-service-desk.ec.europa.eu/en/ai-act/annex-3 | O |
| 33 | Companies Act 2016 (Act 777), s.245, text as at 1 Aug 2022. https://www.kpdn.gov.my/images/2024/awam/akta/ssm/Act%20777.pdf | R |
| 34 | Allen & Gledhill on the National Guidelines on AI Governance and Ethics, 28 Nov 2024. https://www.allenandgledhill.com/publication/articles/29430/national-guidelines-on-artificial-intelligence-governance-and-ethics-key-principles | O, secondary |
| 35 | Rahmat Lim & Partners on the AI Governance Bill consultation, 29 Jul 2026. https://www.rahmatlim.com/publication/articles/33265/national-ai-office-issues-public-consultation-paper-on-proposed-artificial-intelligence-ai-governance-bill | R, secondary |
| 36 | Bank Negara Malaysia, RMiT FAQ, 1 Jul 2026. https://www.bnm.gov.my/documents/20124/938039/faq-pd-rmit-jul2026.pdf | O |
| 38 | Personal Data Protection (Amendment) Act 2024 (Act A1727), s.12 amending s.129. https://www.pdp.gov.my/wp-content/uploads/2024/11/Act-A1727.pdf | R |
| 39 | Groq, "Rate Limits". https://console.groq.com/docs/rate-limits | R |
| 40 | Groq, `openai/gpt-oss-120b` model page. https://console.groq.com/docs/model/openai/gpt-oss-120b | R |
| 41 | Groq, "Your Data". https://console.groq.com/docs/your-data | R |
| 42 | Render, pricing and cron jobs. https://render.com/pricing , https://render.com/docs/cronjobs | R |
| 43 | Oracle, "Always Free Resources", "Free Tier", "Regions". https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm | R |
| 44 | Claude pricing; OpenAI pricing. https://platform.claude.com/docs/en/about-claude/pricing , https://developers.openai.com/api/docs/pricing | R |
| 45 | DBOS architecture; LangGraph interrupts. https://docs.dbos.dev/architecture , https://docs.langchain.com/oss/python/langgraph/interrupts | R (DBOS), O (LangGraph) |
| 46 | Ollama library. https://ollama.com/library/qwen3.5/tags | O |
| 47 | onnxruntime on PyPI, 1.32.0, 13 Nov 2026. https://pypi.org/project/onnxruntime/#files | R |
| 48 | ASEAN Guide on AI Governance and Ethics, 2024, pp. 25-26. https://asean.org/wp-content/uploads/2024/02/ASEAN-Guide-on-AI-Governance-and-Ethics_beautified_201223_v2.pdf | R |
| 49 | Income Tax Act 1967 (Act 53), s.82, text as at 1 Jan 2026. https://www.hasil.gov.my/wp-content/uploads/Income-Tax-Act-1967-online-version-as-at-1-January-2026.pdf | R |
| 50 | PDP Commissioner, Data Protection Impact Assessment Guideline, Apr 2026. https://www.pdp.gov.my/wp-content/uploads/2026/04/Data-Protection-Impact-Assessment-Guideline-DPIA.pdf | R |
| 51 | PDP Commissioner, Automated Decision-Making and Profiling Guideline, Apr 2026, para 10.2.6. https://www.pdp.gov.my/wp-content/uploads/2026/04/Automated-Decision-Making-And-Profiling-Guideline-ADMP.pdf | R |
| 52 | NACSA, AI Systems Cyber Security Framework, 2026. https://nacsa.gov.my/doc/AISCF.pdf | R |
| 53 | Skrine, "AI security guidelines expected in July 2026", 29 Apr 2026. https://www.skrine.com/insights/alerts/april-2026/ai-security-guidelines-expected-in-july-2026 | O |
| 54 | The Star, 28 Jul 2026. https://www.thestar.com.my/news/nation/2026/07/28/risk-based-approach-vital-in-ensuring-digital-safety | O, news |
| 55 | The Edge, "Gobind: Artificial Intelligence Governance Bill to be tabled in Parliament early next year", 29 Oct (year not printed on the page). https://theedgemalaysia.com/node/823773 | R, news |
| 56 | The Edge, "AI Malaysia replaces NAIO", 28 Jul (year not printed on the page). https://theedgemalaysia.com/node/812301 | R, news |
| 57 | IFAC, Malaysia jurisdiction profile, Apr 2026. https://www.ifac.org/about-ifac/membership/profile/malaysia | O |
| 58 | IRBM, e-Invoice Guideline v4.8, 30 Aug 2026. https://www.hasil.gov.my/wp-content/uploads/IRBM-e-Invoice-Guideline.pdf | O |
| 59 | Evidence Act 1950 (Act 56), s.90A, 2012 text. https://www.icj.org/wp-content/uploads/1950/05/Malaysia-Evidence-Act-1950-2012-eng.pdf | O |
| 60 | Hanley and Lippman-Hand, "If Nothing Goes Wrong, Is Everything All Right?", JAMA 249(13), 1983 (the "rule of three"). https://jamanetwork.com/journals/jama/article-abstract/389714 | S |
| 61 | Brevo: pricing page, which says a free account can send "up to 300 emails per day" https://www.brevo.com/pricing/ ; Brevo Help, limits of the free plan https://help.brevo.com/hc/en-us/articles/208580669-FAQs-What-are-the-limits-of-the-Free-plan | R (pricing page, 16 Dec 2026), S (help page) |
| 62 | QNE N3: pricing plans https://qne.cloud/my/pricing-plans/ ; home https://www.qne.cloud/my ; and the N3 AI Accounting page as captured by Jonathan on 16 Dec 2026 | V (pricing); O |
| 63 | QNE Open API, Swagger and specifications. https://openapi.account.qne.cloud/doc/index.html | V |
| 64 | QNE help, "Convert documents into transactions with AI QuickScan". https://qnemy.freshdesk.com/support/solutions/articles/81000410623-convert-documents-into-transactions-with-ai-quickscan | O |
| 65 | SQL Account: pricing https://sql.com.my/pricing ; AI Easy Scan https://sql.com.my/ai-easy-scan | O |
| 66 | SQL Accounting REST API. https://sql.com.my/api/ ; https://docs.sql.com.my/sqlacc/integration/sql-account-api/setup-configuration | O |
| 67 | AutoCount: Cloud Accounting pricing https://www.autocountsoft.com/pro-cloud-acc.html ; home https://www.autocountsoft.com/ | O |
| 68 | AutoCount Cloud Accounting Integration API. https://accounting-api.autocountcloud.com/documentation/ | V |
| 69 | Bukku: pricing https://bukku.my/pricing ; landing page https://bukku.my/i/ltt | O |
| 70 | Bukku API: help article https://intercom.help/bukku/en/articles/17684556-integrating-bukku-with-your-applications-via-api ; documents https://developers.bukku.my | V |
| 71 | Financio: pricing https://financio.co/my/pricing/ ; home https://financio.co | O |
| 72 | Xero Malaysia: pricing https://www.xero.com/my/pricing-plans/ ; JAX https://www.xero.com/my/just-ask-xero/ ; developer plans https://developer.xero.com/pricing | O |
| 73 | Xero, "Automatic bank reconciliation with JAX" (figures for April to July 2026). https://www.xero.com/uk/campaign/auto-bank-reconciliation/ | V |
| 74 | QuickBooks Malaysia: pricing https://quickbooks.intuit.com/my/pricing/ ; "AI agents for accountants", updated 19 Jan 2026 https://quickbooks.intuit.com/my/r/accountants/quickbooks-ai-agents-accountants/ | O |
| 75 | HASiL, e-Invoice implementation timeline, updated 30 Aug 2026. https://www.hasil.gov.my/en/e-invois/garis-masa-pelaksanaan-e-invois/ | V |
| 76 | KPMG TaxNewsFlash, 3 Sep 2026. https://kpmg.com/us/en/taxnewsflash/news/2026/09/malaysia-e-invoicing-threshold-increased-rm3-million-effective-september-1-2026.html | V |
| 77 | Xero's survey of 1,049 Malaysian MSMEs, as reported by ProductNation, 20 Nov 2026 https://productnation.co/my/32347/xero-malaysia-msme-digital-maturity-survey-qQyY/ and RinggitPlus, 24 Nov 2026 https://ringgitplus.com/en/blog/sme/only-35-of-msmes-can-see-their-cash-flow.html | O, news |
| 78 | Intuit, "QuickBooks Accounting Agent". https://quickbooks.intuit.com/global/resources/product-update/quickbooks-accounting-agent/ | V |
| 79 | Intuit help, "Get started with the Payments Agent", updated 5 Aug 2026. https://quickbooks.intuit.com/learn-support/en-us/help-article/intuit-assist/get-started-payments-agent/L5y4ix9cA_US_en_US | V. The page covers reviewing the schedule; it does not say what is sent afterwards |
| 80 | CPA Practice Advisor on Xerocon London, 9 Jul 2026. https://www.cpapracticeadvisor.com/?p=186427 | O, news |
| 81 | BILL: "What's new" (entries of 29 Jan, 19 Jun and 19 Oct 2026) https://www.bill.com/product/whats-new ; pricing https://www.bill.com/pricing | V (what's new); O |
| 82 | Rillet: Aura AI https://www.rillet.com/product/aura-ai ; bank reconciliation https://www.rillet.com/product/bank-reconciliation ; home https://www.rillet.com/ | V (Aura AI); O |
| 83 | Digits: help, "Digits AI" https://help.digits.com/firms-agentic-general-ledger/digits-ai ; pricing https://digits.com/pricing ; blog, 23 Jun 2025 https://digits.com/blog/introducing-digits-accounting-agents/ | V (help page); O |
| 84 | Puzzle, pricing. https://puzzle.io/pricing | O |
| 85 | Pilot: blog, "AI Accountant", 4 Feb 2026 https://pilot.com/blog/pilot-unveils-ai-accountant-a-major-leap-toward-artificial-general-intelligence-in-accounting ; pricing https://pilot.com/pricing | O |
| 86 | Sage Intacct help, "Get to know Sage AI". https://www-p02.intacct.com/ia/docs/en_US/help_action/Copilot/get-to-know-sage-ai.htm | O |
| 87 | Booke AI. https://booke.ai/ | O |
| 88 | OpenAI, Basis case study, 12 Aug 2025 https://openai.com/index/basis ; Basis https://www.getbasis.ai/ | O |
| 89 | Medius, Ardent Partners "AP Metrics that Matter in 2026". https://www.medius.com/resources/guides-reports/ardent-partners-accounts-payable-metrics-that-matter/ | V, sponsor's page |
| 90 | CFO.com on the DualEntry benchmark, 22 Apr 2026. https://www.cfo.com/news/the-best-ai-model-still-fails-1-in-5-accounting-tasks-Claude-Opus-OpenAI-GPT/818100/ | O, news of a vendor-run test |
| 91 | QuickBooks Community: disabling AI features, Nov 2025 to Oct 2026 https://quickbooks.intuit.com/community/other-questions-9/how-can-i-disable-all-ai-features-and-the-business-feed-92519 ; reminders sent to paid customers, Aug 2023 https://quickbooks.intuit.com/learn-support/en-us/payments/qbo-sending-email-reminders-to-paid-customers/00/1304163 | O, user reports |
| 92 | Karbon, "State of AI in Accounting 2026", 20 Jan 2026. https://karbonhq.com/resources/state-of-ai-accounting-2026/ | O, vendor survey |
| 93 | CPA Practice Advisor on Wolters Kluwer's Future Ready Accountant report, 18 Nov 2026. https://www.cpapracticeadvisor.com/2026/11/18/wolters-kluwers-future-ready-accountant-report-redesigning-work-around-ai-is-the-next-competitive-advantage/ | O, vendor survey |
| 94 | Thomson Reuters Institute, "2026 AI in Professional Services Report". https://www.thomsonreuters.com/content/dam/ewp-m/documents/thomsonreuters/en/pdf/reports/2026-ai-in-professional-services-report.pdf | O |
| 95 | ITPro on the Datarails survey of 270 CFOs, 8 Oct 2026. https://www.itpro.com/uk/business/business-strategy/finance-teams-are-wasting-a-quarter-of-their-week-checking-ai-slop | O, vendor survey |
| 96 | CFO Dive on the Wakefield study for Maximor, 28 Jan 2026. https://www.cfodive.com/news/cfos-insist-human-oversight-ai-accounting-study-finds/810786/ | O, vendor survey |
| 97 | ACCA, "The agentic shift" release, Dec 2026. https://www.accaglobal.com/gb/en/news/2026/December/human-judgement-must-lead-as-ai-agents-move-into-finance--says-a.html | O |
| 98 | ACCA AB magazine, "Audit's not so secret agents", Aug 2026 https://abmagazine.accaglobal.com/global/articles/2026/aug/practice/audit-s-not-so-secret-agents.html ; TechRound, 19 Nov 2026 https://techround.co.uk/artificial-intelligence/ey-deloitte-kpmg-and-pwc-are-racing-to-put-ai-agents-on-audits-while-training-staff-to-doubt-them-whats-going-on/ | O |
| 99 | CPA Practice Advisor, "The Work Between the Systems", 26 Oct 2026. https://www.cpapracticeadvisor.com/2026/10/26/the-work-between-the-systems-where-ai-in-the-close-needs-a-reviewer-and-a-record/192513/ | O, practitioner article |
| 100 | ICAEW, "Journals testing: meeting ISA 240", 4 Oct 2022. https://www.icaew.com/technical/audit-and-assurance/audit/risk-assessment-internal-control-and-response/journals-testing-meeting-isa-240-and-the-role-of-automated-software-tools | O |
| 101 | IAASB, ISA 240 (Revised) fact sheet, Jul 2025. https://ifacweb.blob.core.windows.net/publicfiles/2025-07/IAASB-ISA-240-Revised-Fraud-Fact-Sheet.pdf | O |
| 102 | Accounting Weekly on the IAASB's AI guide, 11 Dec 2026. https://www.accountingweekly.com/trending-news/iaasb-warns-that-ai-can-multiply-errors | O, news |
| 103 | Harvard Business School AI Institute on Dell'Acqua's recruiter study, 24 Apr 2026. https://aiinstitute.hbs.edu/is-ai-making-your-team-lazy/ | O, summary |
| 104 | Beck et al., "Bias in the Loop", Sep 2025. https://arxiv.org/abs/2509.08514 | O |
| 105 | Choi and Xie, "Human + AI in Accounting: Early Evidence from the Field", Stanford GSB working paper, 7 May 2025. https://www.gsb.stanford.edu/faculty-research/working-papers/human-ai-accounting-early-evidence-field | O |
| 106 | University of Amsterdam on Sara Bibler's study of 126 auditors, 10 Nov 2026. https://www.uva.nl/en/news/2026/international-accounting-day-sara-bibler | O, not yet peer reviewed |
| 107 | Khazanah Research Institute, press release, 25 May 2026. https://www.krinstitute.org/press-release/from-survival-to-scale-digitalisation-among-malaysias-micro-and-small-enterprises-remains-broad-but-shallow | O |
| 108 | Securities Commission Malaysia, Audit Oversight Board release, 6 Aug 2026. https://www.sc.com.my/resources/media/media-release/aob-audit-firms-strengthen-governance-transparency-and-commitment-to-audit-quality | O |
| 109 | Nacha on the AFP 2026 fraud survey, 13 May 2026 https://www.nacha.org/news/business-email-compromise-attempts-rose-sharply-2025-report-finds ; The Vibes on Kaspersky's Malaysian figures, 7 Jul 2025 https://www.thevibes.com/articles/lifestyles/110211/malaysia-suffers-rm7.5-million-losses-from-business-email-compromise-since-2023-kaspersky | O, news |
| 110 | Fortune on the Replit incident, 23 Jul 2025. https://fortune.com/2025/07/23/ai-coding-tool-replit-wiped-database-called-it-a-catastrophic-failure/ | O, news |
| 111 | Mazeika et al., "Remote Labor Index", 30 Oct 2025. https://arxiv.org/abs/2510.26787 | O |
| 112 | Groq, "Acceptable Use Policy", effective 15 Oct 2025. https://console.groq.com/docs/legal/ai-policy | R |
| 113 | Groq, "Services Agreement", last modified 22 Jun 2026. https://console.groq.com/docs/legal/services-agreement | O |
| 114 | Groq docs: Projects, Billing FAQs, Spend limits, Batch, Models. https://console.groq.com/docs/projects , https://console.groq.com/docs/billing-faqs , https://console.groq.com/docs/spend-limits , https://console.groq.com/docs/batch , https://console.groq.com/docs/models | R (Models; Projects, read on 16 Dec 2026 after the approval), O (the rest) |
| 115 | Oracle, "Cloud Free Tier FAQ". https://www.oracle.com/cloud/free/faq/ | R |
| 116 | Oracle, release note "Malaysia West 2 (Kulai) region now available", 2 Feb 2026 https://docs.oracle.com/iaas/releasenotes/oci/new-region-malaya-2.htm ; "Managing Regions" https://docs.oracle.com/en-us/iaas/Content/Identity/regions/managingregions.htm | O |
| 117 | NVIDIA, GeForce RTX 40 series and 30 series laptop specification tables. https://www.nvidia.com/en-us/geforce/laptops/40-series/ , https://www.nvidia.com/en-us/geforce/laptops/30-series/ | R (40 series), O (30 series) |
| 118 | MSI specification sheets: Katana 15 B13VFK (RTX 4060, 8 GB) and Katana 15 HX B14WFK, Malaysia (RTX 5060, 8 GB). https://storage-asset.msi.com/specSheet/uk/nb/Katana%2015%20B13VFK-039UK.pdf | O |
| 119 | OmniDocBench repository, version 1.6 leaderboard, updated 7 Dec 2026. https://github.com/opendatalab/OmniDocBench | R |
| 120 | Ollama library pages for glm-ocr, qwen3, gemma3, phi4-mini and gpt-oss; Ollama FAQ; structured outputs; OpenAI compatibility. https://ollama.com/library/glm-ocr , https://ollama.com/library/qwen3 , https://docs.ollama.com/faq | R (glm-ocr, qwen3, FAQ), O (the rest) |
| 121 | Hugging Face model cards: PaddleOCR-VL-1.8, GLM-OCR, bge-m3, Qwen3-Embedding-0.6B. https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8 , https://huggingface.co/zai-org/GLM-OCR , https://huggingface.co/BAAI/bge-m3 | O |
| 122 | "Multi-Modal Vision vs. Text-Based Parsing", arXiv 2509.04469, 29 Aug 2025. https://arxiv.org/html/2509.04469v1 | O |
| 123 | Tailscale, pricing; userspace networking; auth keys. https://tailscale.com/pricing , https://tailscale.com/kb/1112/userspace-networking | R (pricing), O (the rest) |
| 124 | Cloudflare: Tunnel overview; the guide to creating a remotely-managed tunnel, which requires a website added to Cloudflare; Quick Tunnels; Access service tokens. https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/ , https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/ , https://developers.cloudflare.com/cloudflare-one/access-controls/service-credentials/service-tokens/ | R (creating a tunnel, quick tunnels, service tokens), O (the overview) |
| 125 | Neon, "The pgvector extension", updated 29 Nov 2026; Neon pricing. https://neon.com/docs/extensions/pgvector , https://neon.com/pricing | R (pgvector), O (pricing) |
| 126 | pgvector README, version 1.0.0. https://github.com/pgvector/pgvector | R |
| 127 | PostgreSQL documentation, `pg_trgm`. https://www.postgresql.org/docs/current/pgtrgm.html | O |
| 128 | Supabase, "Hybrid search". https://supabase.com/docs/guides/ai/hybrid-search | O |
| 129 | Cloudflare Workers AI, pricing. https://developers.cloudflare.com/workers-ai/platform/pricing/ | R |
| 130 | Google AI Studio, terms (effective 23 Mar 2026) and pricing. https://aistudio.google.com/docs/terms | O |
| 131 | SAIL, "Sample-centric In-context Learning for Document Information Extraction", AAAI 2025, arXiv 2412.17092 https://arxiv.org/abs/2412.17092 ; RASG, arXiv 2405.20245 | O |
| 132 | IRBM (LHDN), "e-Invoice Guideline", version 4.8, 30 Aug 2026. https://www.hasil.gov.my/wp-content/uploads/IRBM-e-Invoice-Guideline.pdf | R |
| 133 | IRBM (LHDN), "e-Invoice Specific Guideline", version 4.7, 20 Apr 2026 https://www.hasil.gov.my/wp-content/uploads/irbm-e-invoice-specific-guideline.pdf ; MyInvois SDK FAQ https://sdk.myinvois.hasil.gov.my/faq/ | O |
| 134 | Royal Malaysian Customs, MySST, "Issuing invoices" (Service Tax Regulations 2018, regulation 10). https://mysst.customs.gov.my/issuing-invoices/ | R |
| 135 | MASB, website disclaimer. https://www.masb.org.my/hpages.php?id=3 | R |
| 136 | OWASP Top 10 for LLM Applications 2025 (LLM01, LLM08) https://genai.owasp.org/llm-top-10/ ; Ragas metrics https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/ | O |
| 137 | Ardent Partners, State of ePayables 2025 benchmarks, posted 22 Jan 2026. https://payablesplace.ardentpartners.com/2026/01/state-of-epayables-part-nine-ap-benchmarks-and-best-in-class-performance/ | O; the planner's re-check could not open it |
| 138 | CFO.com on APQC benchmarks: accounts-payable cost (5 Feb 2018) and monthly close cycle time (5 Mar 2018). https://www.cfo.com/news/metric-of-the-month-cycle-time-for-monthly-close/659297/ | O; the planner's re-check did not find the figures in the page text |
| 139 | Ledge, month-end close benchmarks 2025, and CFO.com's report of it, 23 Apr 2025. https://www.ledge.co/content/month-end-close-benchmarks-for-2025 | O, vendor |
| 140 | Intuit business solutions survey 2024 https://erp.intuit.com/blog/research/business-solutions-survey-2024/ ; Xero "spreadsheet tax", 10 Dec 2026 https://www.xero.com/my/media-releases/spreadsheet-tax/ ; Sage "hidden hours", 16 Jun 2026 https://www.sage.com/en-gb/blog/the-hidden-hours-of-accountancy-sage-research/ | O, vendor |
| 141 | TNGlobal on the Coface Asia-Pacific Payment Survey 2026, 9 Dec 2026. https://technode.global/2026/12/09/southeast-asian-firms-extend-payment-terms-despite-rising-late-payment-risks-cofaces-survey-shows/ | R, news report of the survey |
| 142 | World Bank blog on Malaysia in Doing Business 2020, 23 Jan 2020. https://blogs.worldbank.org/en/eastasiapacific/malaysia-doing-business-2020-pursuing-reforms-top | O |
| 143 | Xero on late payments, 10 Oct 2025 and 3 Mar 2026 https://blog.xero.com/small-business-resources/break-cycle-late-payments/ ; KashFlow on reminders https://kashflow.com/?p=56415 | O, vendor |
| 144 | The abstract of Choi and Xie `[105]` as quoted by Marginal Revolution, May 2025 https://marginalrevolution.com/marginalrevolution/2025/05/early-evidence-on-human-ai-in-accounting.html ; Stanford GSB and MIT Sloan articles on the study | R (abstract), O (articles) |
| 145 | SQL Account documentation, "XLS and MDB import". https://docs.sql.com.my/sqlacc/miscellaneous/acc-xls-mdb-import | R |
| 146 | AutoCount wiki, "Import From Excel". https://wiki.autocountsoft.com/wiki/Import_From_Excel | R |
| 147 | QNE support, migrating transactions by Excel through IO, modified 8 Mar 2023. https://qnemy.freshdesk.com/support/solutions/articles/81000403078-how-to-migrate-transactions-using-excel-file-through-io- | R (on a second check on 16 Dec 2026 the sentence naming supplier bills was found in the saved page) |
| 148 | Bukku help, batch creating and importing journal entries, 6 May 2026. https://intercom.help/bukku/en/articles/12898188-batch-creating-and-importing-journal-entries | R |
| 149 | Cloudflare Email Routing, addresses and limits. https://developers.cloudflare.com/email-routing/setup/email-routing-addresses/ | R |
| 150 | Google Help on Gmail aliases https://support.google.com/mail/answer/22370 ; Microsoft Learn, plus addressing in Exchange Online https://learn.microsoft.com/en-us/exchange/recipients-in-exchange-online/plus-addressing-in-exchange-online | R (both pages, 16 Dec 2026) |
| 151 | RFC 2606 and RFC 6761, reserved domain names for testing. https://www.rfc-editor.org/rfc/rfc2606.html , https://www.rfc-editor.org/rfc/rfc6761.html | O |
| 152 | Test-mail tools and their free plans: Mailpit, Mailtrap, Mailgun, Postmark. https://mailpit.axllent.org/ , https://mailtrap.io/pricing/ | O |
| 153 | Receipt and invoice datasets: SROIE (ICDAR 2019) https://rrc.cvc.uab.es/?ch=13 and a third-party copy of its labels; CORD; FATURA; DocILE | O |
| 154 | Generation tools and licences: Augraphy, WeasyPrint, ReportLab, Faker (`en_MS` locale), Noto CJK. https://github.com/sparkfish/augraphy , https://github.com/notofonts/noto-cjk | O |
| 155 | n8n: licence, hosting requirements, pricing, and reminder template 21692. https://github.com/n8n-io/n8n/blob/master/LICENSE.md , https://n8n.io/workflows/21692-send-staged-invoice-payment-reminders-from-google-sheets-via-gmail/ | O |
| 156 | PwC Tax Summaries, Malaysia, other taxes, reviewed 16 Jun 2026 https://taxsummaries.pwc.com/malaysia/corporate/other-taxes ; Ministry of Finance press release, 9 Jun 2025 | O |
| 157 | CIMB, DuitNow FAQ, Feb 2025. https://cimb.com.my/content/dam/cimb/business/documents/faq/cash-management/faq-duitnow-en.pdf | O |
| 158 | Intuit, QuickBooks help on invoice reminders, 10 May 2026. https://quickbooks.intuit.com/learn-support/en-us/help-article/invoicing/send-invoice-reminders-automatically-manually/L84cQjpxo_US_en_US | O |
| 159 | FastEmbed, supported models (file sizes of in-process embedding models). https://qdrant.github.io/fastembed/examples/Supported_Models/ | O |
| 160 | Bukku help, "How to create purchase bills in batch". https://intercom.help/bukku/en/articles/5871291-how-to-create-purchase-bills-in-batch | R |
| 161 | Google Help: signing in with app passwords https://support.google.com/accounts/answer/185833 ; adding Gmail to another email client (IMAP) https://support.google.com/mail/answer/7126229 ; Google Workspace Admin Help, Gmail bandwidth limits https://knowledge.workspace.google.com/admin/gmail/gmail-bandwidth-limits | R |
| 162 | Brevo developer documentation, "Parse inbound email". https://developers.brevo.com/docs/inbound-parse-webhooks | R |
| 163 | Vendors' own user counts, as shown on their home pages on 16 Dec 2026: SQL Account https://www.sql.com.my/ ; AutoCount https://www.autocountsoft.com/ ; QNE N3 https://qne.cloud/my/ | R, vendor claims |
| 164 | Render documentation on free instances (outbound ports blocked). https://render.com/docs/free | R |
| 165 | Groq community forum, "How can I add team members to my organization?" and "What are the different user roles in Groq organizations?". https://community.groq.com/t/how-can-i-add-team-members-to-my-organization/51 | S (search result only; the pages did not load as text) |
| 166 | OWASP, "Top 10:2025" for web applications: the introduction and the ten category pages. https://top10.owasp.org/2025/0x00_2025-Introduction/ | O |
| 167 | OWASP GenAI Security Project, "Top 10 for LLM Applications 2026", 4 Aug 2026. https://genai.owasp.org/resource/owasp-genai-llm-top-10-2026/ ; project README https://github.com/GenAI-Security-Project/GenAI-LLM-Top10/blob/main/2026/README.md ; entries under https://genai.owasp.org/top-10-for-llm-applications-2026/ | R (edition, date and item names), O (quotes) |
| 168 | OWASP GenAI Security Project, "Top 10 for Agentic Applications 2026", full document, Dec 2025 https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/ ; release announcement, 9 Dec 2025 https://genai.owasp.org/2025/12/09/owasp-genai-security-project-releases-top-10-risks-and-mitigations-for-agentic-ai-security/ | R (item names and the quoted examples), O (the rest) |
| 169 | OWASP, "Agentic AI - Threats and Mitigations", version 1.1, Dec 2025. https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/ | O |
| 170 | OWASP, "Multi-Agentic System Threat Modeling Guide" v1.0, 23 Apr 2025 https://genai.owasp.org/resource/multi-agentic-system-threat-modeling-guide-v1-0/ ; "Securing Agentic Applications Guide" 1.0, 27 Jul 2025 https://genai.owasp.org/resource/securing-agentic-applications-guide-1-0/ | O |
| 171 | OWASP guidance on MCP: cheat sheet on third-party MCP servers 1.0, 4 Nov 2025 https://genai.owasp.org/resource/cheatsheet-a-practical-guide-for-securely-using-third-party-mcp-servers-1-0/ ; guide to secure MCP server development 1.0, Feb 2026 https://genai.owasp.org/resource/a-practical-guide-for-secure-mcp-server-development/ ; MCP Top 10, beta https://owasp.org/www-project-mcp-top-10/ | O |
| 172 | MITRE ATLAS data, version 2026.11, 27 Nov 2026: techniques, mitigations M0027 to M0030 and case study AML.CS0026. https://github.com/mitre-atlas/atlas-data/releases/tag/v2026.11 | O (read from MITRE's data files; the website was not opened) |
| 173 | NIST AI 100-2e2025, "Adversarial Machine Learning: A Taxonomy and Terminology of Attacks and Mitigations", Mar 2025 https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-2e2025.pdf ; NIST SP 2400-102e2026, initial public draft, Nov 2026 https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.2400-102e2026.ipd.pdf | O |
| 174 | NIST AI 600-1, "Artificial Intelligence Risk Management Framework: Generative AI Profile", Jul 2024. https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf | O |
| 175 | NIST CAISI, "Strengthening AI Agent Hijacking Evaluations", 17 Jan 2025. https://www.nist.gov/news-events/news/2025/01/technical-blog-strengthening-ai-agent-hijacking-evaluations | O |
| 176 | NIST NCCoE, draft concept paper on software and AI agent identity and authorization, Feb 2026 https://www.nccoe.nist.gov/sites/default/files/2026-02/accelerating-the-adoption-of-software-and-ai-agent-identity-and-authorization-concept-paper.pdf ; NIST IR 8596, preliminary draft, "Cyber AI Profile", Dec 2025 https://nvlpubs.nist.gov/nistpubs/ir/2025/NIST.IR.8596.iprd.pdf | O (both are drafts) |
| 177 | Google Threat Intelligence Group and Mandiant, "Agentic Threat Activity Crosses a Significant Threshold", 17 Nov 2026. https://cloud.google.com/blog/topics/threat-intelligence/agentic-threat-activity-crosses-a-significant-threshold | R |
| 178 | Google Threat Intelligence Group, "From Prompting to Autonomy: The Evolution of Adversarial AI", 9 Sep 2026 https://cloud.google.com/blog/topics/threat-intelligence/from-prompting-to-autonomy-the-evolution-of-adversarial-ai ; "Adversaries Leverage AI for Vulnerability Exploitation, Augmented Operations, and Initial Access", 12 May 2026 https://cloud.google.com/blog/topics/threat-intelligence/ai-vulnerability-exploitation-initial-access | R (Sep 2026), O (May 2026) |
| 179 | Microsoft, "Digital Defense Report 2026", 1 Oct 2026. https://www.microsoft.com/en-us/security/security-insider/threat-landscape/2026-digital-defense-report | R |
| 180 | Microsoft Security blog, "When prompts become shells: RCE vulnerabilities in AI agent frameworks", 7 May 2026 https://www.microsoft.com/en-us/security/blog/2026/05/07/prompts-become-shells-rce-vulnerabilities-ai-agent-frameworks/ ; "Inside the LiteLLM 1.107.0 supply chain compromise", 23 Oct 2026 https://www.microsoft.com/en-us/security/blog/2026/10/23/inside-the-litellm-1-107-0-supply-chain-compromise-credential-theft-through-python-startup-hooks/ | R (LiteLLM date and method), O (the rest) |
| 181 | OpenAI, "Disrupting malicious uses of AI: October 2025", 7 Oct 2025. https://openai.com/global-affairs/disrupting-malicious-uses-of-ai-october-2025 | R |
| 182 | Anthropic, "Detecting and countering misuse of AI: September 2026" https://www.anthropic.com/threat-intelligence-report-september-2026 ; "Disrupting the first reported AI-orchestrated cyber espionage campaign", 13 Nov 2025 https://www.anthropic.com/news/disrupting-AI-espionage | R |
| 183 | Anthropic Frontier Red Team, "Measuring LLMs' impact on N-day exploits", 8 Jun 2026. https://red.anthropic.com/2026/n-days/ | R |
| 184 | CVE records: CVE-2025-32711 (EchoLeak), CVE-2025-6514 (mcp-remote), CVE-2026-25592 and CVE-2026-26030 (Semantic Kernel). https://www.cve.org/CVERecord?id=CVE-2025-32711 (the same address form for the others) | R (scores and dates, read from MITRE's CVE data) |
| 185 | CISA, "Widespread Supply Chain Compromise Impacting npm Ecosystem", 23 Sep 2025 https://www.cisa.gov/news-events/alerts/2025/09/23/widespread-supply-chain-compromise-impacting-npm-ecosystem ; DARPA, AI Cyber Challenge results, 8 Aug 2025 https://www.darpa.mil/news/2025/aixcc-results | O |
| 186 | UK NCSC, "Prompt injection is not SQL injection (it may be worse)", Dec 2025. https://www.ncsc.gov.uk/blog-post/prompt-injection-is-not-sql-injection | S |
| 187 | FBI Internet Crime Complaint Center, "2025 IC3 Annual Report" https://www.ic3.gov/AnnualReport/Reports/2025_IC3Report.pdf ; public service announcements of 3 Dec 2024 https://www.ic3.gov/PSA/2024/PSA241203 and 11 Sep 2024 https://www.ic3.gov/PSA/2024/PSA240911 | R (2025 totals), O (the rest) |
| 188 | UK Finance, "Annual Fraud Report 2026". https://www.ukfinance.org.uk/system/files/2026-06/UK%20Finance%20Fraud%20Report%202026.pdf | R |
| 189 | NCSC Ireland, "Protecting Against BEC and Payment Fraud", 25 Jul 2025 https://ncsc.gov.ie/pdfs/NCSC_BEC_Guidance.pdf ; ACCA, "Combatting fraud in a perfect storm: calls to action", Nov 2025 https://www.accaglobal.com/content/dam/gb/policy-and-insights/reports/2025/combatting-fraud-calls-to-action.pdf | R |
| 190 | Hong Kong Free Press (AFP), 5 Feb 2024 https://hongkongfp.com/2024/02/05/multinational-loses-hk200-million-to-deepfake-video-conference-scam-hong-kong-police-say/ ; Dezeen, citing the Financial Times, 17 May 2024 https://www.dezeen.com/2024/05/17/arup-victim-deepfake-video-scam/ | O (news reports of police and company statements) |
| 191 | Singapore Police Force, news release, 7 Apr 2025. https://www.police.gov.sg/media-hub/news/2025/04/20250407_singapore_and_hong_kong_police_force_recover_over_$670000_in_a_scam | R |
| 192 | ICAEW, "Expenses fraud: how to spot an AI-generated receipt", 13 Nov 2025 https://www.icaew.com/insights/viewpoints-on-the-news/2025/nov-2025/expenses-fraud-how-to-spot-an-ai-generated-receipt ; OpenAI Help Center, "C2PA in ChatGPT images" https://help.openai.com/en/articles/8912793-c2pa-in-chatgpt-images ; ACFE and SAS, 2026 anti-fraud technology benchmarking report, press release, 25 Mar 2026 https://cms.acfe.com/about-the-acfe/newsroom-for-media/press-releases/press-release-detail?s=2026-anti-fraud-technology-benchmarking-report-pr | O (the vendor's 14% figure is second-hand, through ICAEW) |
| 193 | Malay Mail, 24 Feb 2026, police figures for 2025 https://www.malaymail.com/news/malaysia/2026/02/24/bukit-aman-90pc-of-commercial-crime-now-online-as-scams-drain-billions/210162 ; The Star, 13 Nov 2026, January to October 2026 https://www.thestar.com.my/news/nation/2026/11/13/bukit-aman-sees-1588-surge-in-commercial-crime-arrests-from-last-year ; The Edge Malaysia, the minister's figure https://theedgemalaysia.com/node/790744 ; MyCERT, quarterly summary for Q4 2025, 11 Apr 2026 https://www.mycert.org.my/portal/advisory?id=SR-033.042026 | O (news reports of police figures; MyCERT is official) |
| 194 | Malay Mail, 9 Jul 2026, Ipoh https://www.malaymail.com/news/malaysia/2026/07/09/company-in-ipoh-loses-rm970000-after-clerk-duped-by-whatsapp-scam-posing-as-boss/226906 ; Bernama, 31 Oct 2026, Johor Bahru https://www.bernama.com/en/crime_courts/news.php?id=2628234 ; Malay Mail, 28 Aug 2024, deepfake cases https://www.malaymail.com/news/malaysia/2024/08/28/ccid-director-over-450-deepfake-scams-under-police-investigation-losses-reach-rm272m/148500 ; Bernama, 8 Dec 2026, MACC https://www.bernama.com/en/crime_courts/news.php?id=2645317 | O (news) |
| 195 | Swinburne, "Artificial intelligence guidelines" https://www.swinburne.edu.au/about/policies-regulations/artificial-intelligence-guidelines/ and "Artificial intelligence usage procedures" https://www.swinburne.edu.au/about/policies-regulations/artificial-intelligence-usage-procedures/ ; academic integrity pages, Australia https://www.swinburne.edu.au/student-login/academic-integrity/ and Sarawak https://www.swinburne.edu.my/current-students/manage-course/exams-results-assessment/academic-integrity/ | O (no date on the Australian pages; read 16 Dec 2026) |
| 196 | Personal Data Protection Act 2010 (Act 709), reprint as at 15 Sep 2026 https://www.pdp.gov.my/wp-content/uploads/2026/10/Akta-709-cetakan-semula-2026-BI.pdf ; PDP Commissioner, Data Breach Notification Guideline, 25 Feb 2025 https://www.pdp.gov.my/wp-content/uploads/2025/08/GP_DBN_ENG.pdf ; Cross Border Personal Data Transfer Guideline, 29 Apr 2025 https://pdp.gov.my/ppdpv1/wp-content/uploads/2025/08/GP_CBPDT_EN-1.pdf | O |
| 197 | Groq, "Customer Data Processing Addendum", effective 15 Oct 2025. https://console.groq.com/docs/legal/customer-data-processing-addendum | O |
| 198 | Anthropic: Consumer Terms of Service https://www.anthropic.com/legal/consumer-terms ; Usage Policy https://www.anthropic.com/legal/aup ; "How long do you store my data?" https://privacy.claude.com/en/articles/10023548-how-long-do-you-store-my-data ; Claude Code data usage https://docs.anthropic.com/en/docs/claude-code/data-usage | O |
| 199 | OpenAI: Terms of Use https://openai.com/policies/row-terms-of-use/ ; Usage policies https://openai.com/policies/usage-policies/ ; "Data controls in ChatGPT" https://help.openai.com/en/articles/7730893-data-controls-faq | O |
| 200 | MOSTI, "National Guidelines on AI Governance and Ethics", Nov 2024 https://www.mosti.gov.my/wp-content/uploads/2024/09/NATIONAL-GUIDELINES-OF-AIGE-20241118.pdf ; NIST AI RMF 1.0, Jan 2023 https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf ; Cyber Security Agency of Singapore, "Guidelines on Securing AI Systems", Oct 2024 https://www.csa.gov.sg/resources/publications/guidelines-and-companion-guide-on-securing-ai-systems/ ; UK NCSC, US CISA and partners, "Guidelines for secure AI system development", Nov 2023 https://www.ncsc.gov.uk/files/Guidelines-for-secure-AI-system-development.pdf | O |
| 201 | Anthropic, Claude Code documentation, read 17 Dec 2026: "How Claude remembers your project" https://code.claude.com/docs/en/memory (R) ; "Best practices for Claude Code" https://code.claude.com/docs/en/best-practices (R) ; "Settings" https://code.claude.com/docs/en/settings (O) ; "Hooks reference" https://code.claude.com/docs/en/hooks (O) | R, O |
| 202 | Anthropic, claude.dev blog: L. Hallie, "Rethinking Claude Code best practices", 16 Dec 2026 https://claude.dev/blog/rethinking-claude-code-best-practices/ (O) ; M. Hegazy, "Our PRs doubled every 45 days. Here's how code review kept up.", 8 Dec 2026 https://claude.dev/blog/our-prs-doubled-every-45-days/ (R) | R, O |
| 203 | Anthropic: J. Young, "Effective harnesses for long-running agents", 26 Nov 2025 https://www.anthropic.com/research/effective-harnesses-for-long-running-agents (O) ; N. Carlini, "Building a C compiler with a team of parallel Claudes", 5 Feb 2026 https://www.anthropic.com/research/building-c-compiler (R) | R, O |
| 204 | OpenAI, Codex documentation, read 17 Dec 2026: "Custom instructions with AGENTS.md" https://developers.openai.com/codex/guides/agents-md (redirects to learn.chatgpt.com/docs/agent-configuration/agents-md) ; "Codex best practices" https://developers.openai.com/codex/learn/best-practices | R |
| 205 | OpenAI: R. Lopopolo, "Harness engineering: leveraging Codex in an agent-first world", 11 Feb 2026 https://openai.com/index/harness-engineering/ (R) ; OpenAI Cookbook, "Using PLANS.md for multi-hour problem solving", 7 Oct 2025 https://developers.openai.com/cookbook/articles/codex_exec_plans (O) | R, O |
| 206 | AGENTS.md, home page of the format, LF Projects. https://agents.md/ | O |
| 207 | Gloaguen et al. (ETH Zurich), "Evaluating AGENTS.md: Are Repository-Level Context Files Helpful for Coding Agents?", arXiv 2602.11988, v3 of 29 Sep 2026 https://arxiv.org/abs/2602.11988 (R) ; Lulla et al., "On the Impact of AGENTS.md Files on the Efficiency of AI Coding Agents", arXiv 2601.20404, v2 of 30 Mar 2026 https://arxiv.org/abs/2601.20404 (abstract only) | R, O |
| 208 | The Register, "Vibe coding service Replit deleted user's production database", 21 Jul 2025 https://www.theregister.com/2025/07/21/replit_saastr_vibe_coding_incident/ (R) ; NIST NVD, CVE-2025-48757 (Lovable row-level security) https://nvd.nist.gov/vuln/detail/CVE-2025-48757 (O) ; Wiz Research, "Exposed Moltbook database reveals millions of API keys", Feb 2026 https://www.wiz.io/blog/exposed-moltbook-database-reveals-millions-of-api-keys (R) ; Veracode, "We Asked 100+ AI Models to Write Code", 30 Jul 2025, a vendor's blog https://www.veracode.com/blog/genai-code-security-report/ (R) | R, O |
| 209 | M. Nygard, "Documenting Architecture Decisions", 15 Nov 2011 https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions ; Markdown Architectural Decision Records (MADR) 4.0.0 https://adr.github.io/madr/ | O |
| 210 | OpenTelemetry: signal status for Python https://opentelemetry.io/docs/languages/python/ and JavaScript https://opentelemetry.io/docs/languages/js/ ; `opentelemetry-instrumentation-fastapi` 0.67b1 on PyPI, 4 Dec 2026 https://pypi.org/project/opentelemetry-instrumentation-fastapi/ ; the generative-AI conventions, status "Development" https://github.com/open-telemetry/semantic-conventions-genai | O |
| 211 | Error tracking and dashboards, pricing and requirements pages read 17 Dec 2026: Grafana Cloud https://grafana.com/pricing/ ; Sentry https://sentry.io/pricing/ and self-hosted Sentry https://develop.sentry.dev/self-hosted/ (R) ; GlitchTip https://glitchtip.com/documentation/install (R) and https://glitchtip.com/pricing ; Docker Hub's tags API for the architectures of 22 images, queried 17 Dec 2026 https://hub.docker.com/v2/repositories/ | R, O |
| 212 | Model-call tracing: Langfuse self-hosting https://langfuse.com/self-hosting/deployment/docker-compose and pricing https://langfuse.com/pricing ; Arize Phoenix self-hosting https://arize.com/docs/phoenix/self-hosting ; OpenAI's Python library, `completion_usage.py` https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/completion_usage.py | O |
| 213 | Evaluations: Anthropic, "Demystifying evals for AI agents", 9 Jan 2026 https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents (R) ; OpenAI, "Evaluation best practices" https://platform.openai.com/docs/guides/evaluation-best-practices (O) ; H. Husain, "Your AI Product Needs Evals", 29 Mar 2024 https://hamel.dev/blog/posts/evals/ (O) | R, O |
| 214 | P. Hodgson, "Feature Toggles (aka Feature Flags)", martinfowler.com, 9 Oct 2017 https://martinfowler.com/articles/feature-toggles.html ; OpenFeature https://openfeature.dev/docs/reference/intro | O |
| 215 | Backups: PostgreSQL documentation, "Backup and Restore" https://www.postgresql.org/docs/current/backup.html ; Neon, "Plans" https://neon.com/docs/introduction/plans (R) ; Render, "Deploy for free" https://render.com/docs/free (R) and "Postgres recovery and backups" https://render.com/docs/postgresql-backups | R, O |
| 216 | Google, "Site Reliability Engineering" (2016): ch. 14 "Managing Incidents" https://sre.google/sre-book/managing-incidents/ ; ch. 15 "Postmortem Culture" https://sre.google/sre-book/postmortem-culture/ ; ch. 26 "Data Integrity" https://sre.google/sre-book/data-integrity/ | O |
| 217 | Status pages: UptimeRobot pricing https://uptimerobot.com/pricing/ ; Uptime Kuma https://github.com/louislam/uptime-kuma ; Upptime https://github.com/upptime/upptime | O |
| 218 | Request IDs and error shapes: W3C, "Trace Context", Recommendation of 23 Nov 2021 https://www.w3.org/TR/trace-context/ ; IETF RFC 9457, "Problem Details for HTTP APIs", Jul 2023 https://www.rfc-editor.org/rfc/rfc9457.txt ; Heroku, "HTTP Request IDs" https://devcenter.heroku.com/articles/http-request-id ; Render, "Logs" https://render.com/docs/logging | O |
| 219 | Oracle free tier, re-checked 17 Dec 2026: the product list its free-tier page loads, last modified 19 Nov 2026 https://www.oracle.com/a/ocom/docs/oci-free-tier_v1.json ; "Oracle Cloud Infrastructure Free Tier" https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm ; news reports of the cut: Linuxiac, 14 Jun 2026 https://linuxiac.com/oracle-quietly-cuts-free-tier-ampere-a1-resources-in-half/ and InfoQ, 3 Jul 2026 https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/ | O |
| 220 | Arm builds, checked by a research agent on 17 Dec 2026: a `pip` resolver run for Linux on Arm with Python 3.12, wheels only, and the PyPI record of each compiled package https://pypi.org/ ; npm registry entries for the frontend's native packages https://registry.npmjs.org/ ; Docker Hub tag data for `python:3.12-slim`, `caddy`, `nginx` and `node:22-bookworm-slim` https://hub.docker.com/v2/repositories/ | O |
| 221 | Postgres on Arm: Docker Hub tag data for `postgres:17` and `pgvector/pgvector` ; pgvector README https://github.com/pgvector/pgvector ; PostgreSQL documentation, `pg_trgm` https://www.postgresql.org/docs/current/pgtrgm.html ; Neon, supported extensions https://neon.com/docs/extensions/pg-extensions ; Render, PostgreSQL extensions https://render.com/docs/postgresql-extensions | O |
| 222 | ClamAV: Docker Hub tag data for `clamav/clamav` and `clamav/clamav-debian`, 14 Dec 2026 https://hub.docker.com/r/clamav/clamav/tags ; ClamAV documentation, "Docker", memory figures dated 2020 https://docs.clamav.net/manual/Installing/Docker.html (R) | R, O |
| 223 | Oracle documentation: "Security Lists" https://docs.oracle.com/en-us/iaas/Content/Network/Concepts/securitylists.htm ; "Troubleshooting Email Delivery" https://docs.oracle.com/en-us/iaas/Content/Email/Concepts/troubleshooting.htm ; "Overview of Block Volume Backups" https://docs.oracle.com/en-us/iaas/Content/Block/Concepts/blockvolumebackups.htm | O |
| 224 | Local models on Arm: Ollama's Linux install page https://github.com/ollama/ollama/blob/main/docs/linux.mdx and library pages for `qwen3`, `llama3.2`, `qwen3-embedding` and `nomic-embed-text`, for example https://ollama.com/library/qwen3/tags ; Ampere Computing (the chip maker), "Llama3 on Ampere-based OCI A1" https://amperecomputing.com/blogs/llama3-on-Ampere-based-OCI-A1 and "AI is expensive, but it does not need to be" https://amperecomputing.com/blogs/ai-is-expensive-but-it-does-not-need-to-be ; Oracle's blog posts on the same tests were seen as search results only | O, S |
| 225 | Payment providers in Malaysia, pages read 17 Dec 2026: Stripe pricing https://stripe.com/en-my/pricing ; Stripe Billing https://stripe.com/en-my/billing ; Stripe Docs, "FPX payments" https://docs.stripe.com/payments/fpx (R) ; Stripe Services Agreement, Malaysia https://stripe.com/legal/ssa/my ; Razorpay Curlec, "Subscriptions" https://curlec.com/subscriptions/ (R) and "KYC Documents for Business Types" https://curlec.com/docs/payments/business-types-kyc-documents/ (R) ; Billplz, "Activate payments" https://support.billplz.com/guide/activate-payments ; toyyibPay, Terms of Service https://www.toyyibpay.com/wp-content/uploads/2026/08/TERMS-OF-SERVICE-210726.pdf | R, O |
| 226 | Royal Malaysian Customs Department, MySST, "Registering Business" https://mysst.customs.gov.my/registering-business/ (R) ; "Panduan Perkhidmatan Teknologi Maklumat", version 7, 26 Feb 2026, linked from https://mysst.customs.gov.my/industry-guides (R) ; LHDN, e-Invoice implementation timeline, updated 30 Aug 2026 https://www.hasil.gov.my/en/e-invois/pelaksanaan-e-invois-di-malaysia/garis-masa-pelaksanaan-e-invois/ (R) | R |
| 227 | Personal Data Protection (Amendment) Act 2024 (Act A1727), gazetted 17 Oct 2024 https://www.pdp.gov.my/ppdpv1/wp-content/uploads/2024/11/Act-A1727.pdf (R) ; PDP Commissioner, "Guideline: Appointment of Data Protection Officer", 25 Feb 2025 https://www.pdp.gov.my/wp-content/uploads/2025/08/GP_DPO_ENG.pdf (R) ; Public Consultation Paper 03/2024 on data portability https://www.pdp.gov.my/wp-content/uploads/2025/08/JPDP-FSB-190824-Data-Portability-PCP-ENG-TC.pdf (O) | R, O |
| 228 | Companies Act 2016, as at 31 Jan 2025, section 245 https://www.ssm.com.my/Pages/Legal_Framework/Document/Companies%20Act%202016_as%20at%2031%20January%202025.pdf (R) ; LHDN, Public Ruling 4/2000 (Revised), "Keeping Sufficient Records" https://www.hasil.gov.my/wp-content/uploads/PR4_2000_Rev.pdf (O) | R, O |
| 229 | Guidance for software that serves many companies: AWS Well-Architected SaaS Lens, "General design principles" https://docs.aws.amazon.com/wellarchitected/latest/saas-lens/general-design-principles.html and "Tenant Onboarding" https://docs.aws.amazon.com/wellarchitected/latest/saas-lens/tenant-onboarding.html ; Microsoft Learn, "Tenant lifecycle considerations", 16 Nov 2026 https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenant-lifecycle and "Measure consumption", 21 May 2026 https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/measure-consumption | O |
| 230 | W3C Web Accessibility Initiative, "WCAG 2 Overview" https://www.w3.org/WAI/standards-guidelines/wcag/ and "Web Accessibility Laws & Policies" https://www.w3.org/WAI/policies/ | O |
| 231 | Languages and phones: Next.js, "Internationalization" guide, updated 15 Dec 2026 https://nextjs.org/docs/app/guides/internationalization ; MDN, "HTML attribute: capture" https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Attributes/capture (R) and "Background Synchronization API" https://developer.mozilla.org/en-US/docs/Web/API/Background_Synchronization_API ; web.dev, "Learn PWA: Installation" https://web.dev/learn/pwa/installation (R) | R, O |
| 232 | Free plans of analytics, help and notification tools, pricing pages read 17 Dec 2026: PostHog https://posthog.com/pricing ; Umami https://umami.is/pricing ; Chatwoot https://www.chatwoot.com/pricing ; Novu https://novu.co/pricing | O |
| 233 | "Jason on Firms" podcast (the show's feed now carries the title "Accounting Firm Coach: Office Hours"), the episode given to the planner as "This Is How Accounting Firms Are Using AI". https://www.youtube.com/watch?v=QTLsNR6xPDE . The planner worked from the coordinator's summary of its five use cases and did not open the video. A research agent found no episode with exactly this title in the show's feed on 15 Dec 2026 | S |
| 234 | LHDN, MyInvois SDK (revision of 25 Sep 2026), read 17 Dec 2026: "Search Documents" https://sdk.myinvois.hasil.gov.my/einvoicingapi/09-search-documents/ (R) ; "Get Recent Documents" https://sdk.myinvois.hasil.gov.my/einvoicingapi/05-get-recent-documents/ (R) ; "Get Document" https://sdk.myinvois.hasil.gov.my/einvoicingapi/07-get-document/ (R) ; "Login as Taxpayer System" https://sdk.myinvois.hasil.gov.my/api/07-login-as-taxpayer-system/ (R) ; "Get Notifications" https://sdk.myinvois.hasil.gov.my/api/06-get-notifications/ (R) ; "Integration Practices", for the rate limits https://sdk.myinvois.hasil.gov.my/integration-practices/ | R, O |
| 235 | LHDN, MyInvois SDK, read 17 Dec 2026: "FAQ" https://sdk.myinvois.hasil.gov.my/faq/ (R) ; "SDK 1.0 Release notes" https://sdk.myinvois.hasil.gov.my/sdk-1-0-release/ ; "Signature" https://sdk.myinvois.hasil.gov.my/signature/ ; "Submit Documents" https://sdk.myinvois.hasil.gov.my/einvoicingapi/02-submit-documents/ | R, O |
| 236 | IRBM (LHDN), "e-Invoice Specific Guideline", version 4.10, PDF dated 16 Dec 2026. https://www.hasil.gov.my/wp-content/uploads/IRBM-e-Invoice-Specific-Guideline.pdf | R |
| 237 | The e-invoice threshold raised to RM3 million from 1 Sep 2026: KPMG, TaxNewsFlash, 3 Sep 2026 https://kpmg.com/us/en/taxnewsflash/news/2026/09/malaysia-e-invoicing-threshold-increased-rm3-million-effective-september-1-2026.html ; The Star, 30 Aug 2026 https://www.thestar.com.my/news/nation/2026/08/30/over-11-million-businesses-to-benefit-from-higher-e-invoicing-threshold-says-lhdn | O |
| 238 | Received e-invoices in two Malaysian accounting products, read 17 Dec 2026: SQL Account, "E-Invoice Operation" https://docs.sql.com.my/sqlacc/usage/myinvois/e-invoice-operation (R) ; QNE, "Download and Manage Supplier e-Invoices in QNE AI Cloud Accounting (Received e-Invoice Feature)" https://qnemy.freshdesk.com/support/solutions/articles/81000418701-download-and-manage-supplier-e-invoices-in-qne-ai-cloud-accounting-received-e-invoice-feature- (R) | R |
| 239 | Signing certificates for e-invoices: MSC Trustgate, "e-Invoice", prices read 17 Dec 2026 https://msctrustgate.com/e-invoice (R) ; MCMC, "List of Licensed Certification Authorities" https://www.mcmc.gov.my/en/sectors/digital-signature/list-of-licensees | R, O |
| 240 | HASiL, "About MyInvois Portal", updated 11 Jul 2026. https://www.hasil.gov.my/en/e-invois/portal-myinvois/mengenai-portal-myinvois/ | O |
| 241 | Handwriting read by vision models, arXiv: "WildHandBench", 2608.22959, 24 Aug 2026 https://arxiv.org/pdf/2608.22959 (R) ; "JaWildText", 2603.27942, 31 Mar 2026 https://arxiv.org/pdf/2603.27942 (R) ; "OmniHandwritingOCR", 2608.18586, 19 Aug 2026 https://arxiv.org/pdf/2608.18586 (R) ; "Benchmarking LLMs for Handwritten Text Recognition", 2503.15195 https://arxiv.org/pdf/2503.15195v2 (R) | R |
| 242 | Malay and other languages: "SEA-Vision", arXiv 2603.15409, 16 Mar 2026 https://arxiv.org/pdf/2603.15409 (R) ; "PaddleOCR-VL" technical report, arXiv 2510.14528 https://arxiv.org/pdf/2510.14528 (R) ; Qwen3-VL-8B-Instruct model card https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct (R) | R |
| 243 | Ollama library, read 17 Dec 2026: qwen3-vl tags https://ollama.com/library/qwen3-vl/tags (R) ; qwen2.5vl tags https://ollama.com/library/qwen2.5vl/tags ; glm-ocr https://ollama.com/library/glm-ocr | R, O |
| 244 | Photographed documents: "WildDoc", arXiv 2505.11015 https://arxiv.org/pdf/2505.11015v2 (R) ; "DocTr", arXiv 2110.12942 https://arxiv.org/pdf/2110.12942v2 | R, O |
| 245 | Knowing when a reading is wrong, arXiv: "Perception, Layout, and Validation", 2609.20110, 17 Sep 2026 https://arxiv.org/pdf/2609.20110 (R) ; "Beyond Logprobs", 2606.24420, 23 Jun 2026 https://arxiv.org/pdf/2606.24420 (R) ; "ConfBench", 2608.01792 https://arxiv.org/pdf/2608.01792 ; "Consensus Entropy", 2504.11101 https://arxiv.org/pdf/2504.11101 | R, O |
| 246 | Learning from a company's own history: Intuit, "Transaction Categorization with Relational Deep Learning in QuickBooks", arXiv 2506.09234, 10 Jun 2025 https://arxiv.org/pdf/2506.09234 (R) ; "SAIL", sample-centric in-context learning for document extraction, arXiv 2412.17092 https://arxiv.org/pdf/2412.17092 (R) ; Xero blog, "Behind the tech: bank rec predictions", 29 Nov 2021 https://blog.xero.com/product-updates/behind-the-tech-bank-rec-predictions/ | R, O |
| 247 | Fine-tuning, poisoning, reviewers and release gates: "Beyond Accuracy: VLMs in Templated Document Extraction", arXiv 2609.15706, 19 Sep 2026 https://arxiv.org/pdf/2609.15706 (R) ; a study that poisoning needs a near-constant number of samples, arXiv 2510.07192, 8 Oct 2025 https://arxiv.org/pdf/2510.07192 (R) ; "Bias in the Loop", arXiv 2509.08514, 10 Sep 2025 https://arxiv.org/pdf/2509.08514v1 (R) ; Google, "The ML Test Score", 2017 https://research.google.com/pubs/archive/aad9f93b86b7addfea4c419b9100c6cdd26cacea.pdf (R) ; Unsloth, requirements https://docs.unsloth.ai/get-started/beginner-start-here/unsloth-requirements | R, O |
| 248 | Vendors on reading accuracy, pages read 17 Dec 2026: Dext Prepare https://dext.com/uk/products/prepare (R) ; Amazon Textract FAQs https://aws.amazon.com/textract/faqs/ ; Microsoft, Document Intelligence receipt model https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/prebuilt/receipt ; Google Cloud, Document AI processor list https://cloud.google.com/document-ai/docs/processors-list | R, O |
| 249 | Cheques and test data, arXiv: "Check Field Detection Agent", 2509.18405, 22 Sep 2025 https://arxiv.org/pdf/2509.18405 (R) ; "Cross-Lingual Reusability of LLM Pipelines", 2610.27043, 19 Oct 2026 https://arxiv.org/pdf/2610.27043 (R) ; a study of zero-shot paragraph-level handwriting imitation, 2409.00786 https://arxiv.org/pdf/2409.00786 (R) ; "DiffusionPen", 2409.06065 https://arxiv.org/pdf/2409.06065 | R, O |
| 250 | Standards on documentation and evidence: IAASA, "ISA (Ireland) 230, Audit Documentation", Oct 2023 https://iaasa.ie/wp-content/uploads/2023/10/ISA_230_UpdatedOct2023.pdf (R) ; IAASA, "ISA (Ireland) 500, Audit Evidence", Oct 2023 https://iaasa.ie/wp-content/uploads/2023/10/ISA_500_UpdatedOct2023.pdf (R) ; IAASB, "ISRS 4410 (Revised), Compilation Engagements" https://www.ifac.org/system/files/publications/files/B012%202012%20IAASB%20Handbook%20ISRS%204410%20(revised).pdf (R). The two ISAs were read in the Irish regulator's edition | R |
| 251 | Agents in the close, as their makers describe them: FloQast, "Transform AI agents" https://floqast.com/ai-agents (R) ; Microsoft Learn, "Account Reconciliation Agent (preview)", the page of source 1, saved again on 17 Dec 2026 https://learn.microsoft.com/en-us/dynamics365/finance/general-ledger/acct-rec-agent (R) ; CPA Practice Advisor on Digits, 8 Jun 2026 https://www.cpapracticeadvisor.com/2026/06/08/digits-unveils-agentic-close-for-accounting-firms/184769/ (R) ; BlackLine blog, 23 Jul 2026 https://blackline.com/blog/verity-prepare-transforming-account-reconciliations/ (R) ; CPA Practice Advisor on BlackLine, 28 Jul 2026 https://cpapracticeadvisor.com/2026/07/28/blackline-introduces-multi-agent-ai-system-verity-prepare/187516/ ; Xero media release, 20 Aug 2026 https://www.xero.com/hk/media-releases/new-ai-innovations-xerocon-denver/ (R) ; CPA Practice Advisor on Trintech, 29 Sep 2026 https://www.cpapracticeadvisor.com/2026/09/29/trintech-launches-three-new-ai-agents-to-advance-governed-autonomous-finance/190762/ (R) | R, O |
| 252 | How long a close takes, and what AI changes: CFO.com, "Metric of the Month: Cycle Time for Monthly Close" (APQC data), 5 Mar 2018 https://www.cfo.com/news/metric-of-the-month-cycle-time-for-monthly-close/659297/ (R) ; MIT Sloan, "How generative AI can make accountants more productive", 5 Aug 2025 https://mitsloan.mit.edu/ideas-made-to-matter/how-generative-ai-can-make-accountants-more-productive (R) ; Choi and Xie, "Human-AI accounting: early evidence from the field", Stanford working paper, abstract https://www.gsb.stanford.edu/faculty-research/publications/human-ai-accounting-early-evidence-field ; CPA Practice Advisor, "Before you let the agents run the close: five controls to put in writing first", 13 Aug 2026 https://cpapracticeadvisor.com/2026/08/13/before-you-let-the-agents-run-the-close-five-controls-to-put-in-writing-first/188496 (R) ; Xero, "Month-end close process" guide, 25 Jul 2026 https://www.xero.com/au/guides/month-end-close-process/ (R) | R, O |
| 253 | MIT Sloan Management Review, "Nudge Users to Catch Generative AI Errors", 29 May 2024. https://sloanreview.mit.edu/article/nudge-users-to-catch-generative-ai-errors/ | R |
| 254 | Tools that tie a figure to its place in a document: DataSnipper help, "Getting started with Snipping" https://knowledge.datasnipper.com/en/articles/666608-getting-started-with-snipping (R) ; Trullion, "Auditable AI" https://trullion.com/auditable-ai/ ; Help Net Security on Optro's agents, 15 Oct 2026 https://www.helpnetsecurity.com/?p=388022 | R, O |
| 255 | Supplier statement reconciliation: Corpay, "Vendor statement reconciliation" https://www.corpay.com/resources/blog/vendor-statement-reconciliation (R) ; ACCA, "Supplier statement reconciliations", FA1 technical article https://www.accaglobal.com/gb/en/student/exam-support-resources/foundation-level-study-resources/fa1/technical-articles/supplier-statement-reconciliations.html ; Dext, "Supplier statements reconciliation" https://dext.com/en/business/products/supplier-statements-reconciliation (R) ; Basware, "Statement Matching" https://www.basware.com/en/solutions/ap-automation/statement-matching ; Medius, "Statement Reconciliation" https://www.medius.com/solutions/medius-accounts-payable-automation/statement-reconciliation/ | R, O |
| 256 | Accruals and prepayments: CPA Practice Advisor on Rillet, 4 Feb 2026 https://www.cpapracticeadvisor.com/2026/02/04/rillet-introduces-continuous-close-accruals/177492/ (R) ; Ramp help, "How to use Ramp's accruals feature" https://support.ramp.com/how-to-use-ramps-accruals-feature (R) ; Xero Malaysia glossary, "Accrual accounting", 24 Jul 2026 https://www.xero.com/my/glossary/accrual-accounting/ (R) ; PwC Malaysia, "MFRS disclosure checklist", June 2026 https://www.pwc.com/my/en/assets/publications/2026/mfrs-disclosure-checklist-june-2026.pdf (R) | R |
| 257 | Variance commentary in practice: Snowflake blog, "How Snowflake's accounting team cut variance commentary to minutes", 8 Dec 2026 https://www.snowflake.com/en/blog/ai-variance-commentary/ (R) ; FloQast help, "AI Variance Analysis Overview" https://help.floqast.com/hc/en-us/articles/50636715685659-AI-Variance-Analysis-Overview (R) ; Oracle NetSuite help, "Narrative Insights" https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/article_135342304.html (R) ; Numeric, "Flux analysis" https://www.numeric.io/product/flux-analysis | R, O |
| 258 | Language models and financial arithmetic, arXiv: "FinanceBench", 2311.11944, Nov 2023 https://arxiv.org/abs/2311.11944 (R) ; "FAITH", 2508.05201, Aug 2025 https://arxiv.org/pdf/2508.05201 (R) ; "FinSheet-Bench", 2603.07316, Mar 2026 https://arxiv.org/pdf/2603.07316 (R) ; "Program of Thoughts Prompting", 2211.12588 https://arxiv.org/abs/2211.12588 | R, O |
| 259 | Testing every entry: IAASB, proposed ISA 240 (Revised), exposure draft as reissued by MIA https://mia.org.my/wp-content/uploads/2024/06/1.-Proposed-ISA-240-Revised.pdf (R) ; IAASB, ISA 240 (Revised) fact sheet, Jul 2025 https://ifacweb.blob.core.windows.net/publicfiles/2025-07/IAASB-ISA-240-Revised-Fraud-Fact-Sheet.pdf ; ICAEW, "Journals testing: meeting ISA 240 and the role of automated software tools", 4 Oct 2022 https://www.icaew.com/technical/audit-and-assurance/audit/risk-assessment-internal-control-and-response/journals-testing-meeting-isa-240-and-the-role-of-automated-software-tools (R) ; ISACA Journal, "Understanding and Applying Benford's Law", 2011 https://www.isaca.org/resources/isaca-journal/past-issues/2011/understanding-and-applying-benfords-law (R) ; Schreyer et al., deep autoencoders on accounting data, arXiv 1709.05254 https://arxiv.org/pdf/1709.05254v2.pdf (R) ; MindBridge help, "What is a risk score?" https://support.mindbridge.ai/hc/en-us/articles/360058394393 | R, O |
| 260 | The 13-week forecast and how to measure one: AFP, "Building the Cash Muscle: How Private Equity Is Elevating the 13-Week Forecast" https://www.financialprofessionals.org/training-resources/resources/articles/Details/building-the-cash-muscle-how-private-equity-is-elevating-the-13-week-forecast (R) ; EY, Better Finance podcast, season 8 episode 6, transcript, Dec 2025 https://www.ey.com/en_us/media/podcasts/better-finance/2025/12/season-8-episode-6-when-ai-forecasts-cash-in-real-time-will-treasurers-finally-trust-the-numbers (R) ; Hyndman and Athanasopoulos, "Forecasting: Principles and Practice", 3rd edition, section on accuracy https://otexts.com/fpp3/accuracy.html (R) ; CFO.com on a PwC survey, 14 Feb 2017 https://www.cfo.com/news/cash-flow-forecasting-still-vexing/660699/ | R, O |
| 261 | Predicting when an invoice is paid: "Optimize Cash Collection: Use Machine Learning to Predict Invoice Payment", arXiv 1912.10828 https://arxiv.org/pdf/1912.10828 (R) ; "Predicting Account Receivables with Machine Learning", arXiv 2008.07363 https://arxiv.org/pdf/2008.07363 (R) ; "Invoice level forecasting with discrete survival methods", Discover Analytics, 2 Apr 2024 https://link.springer.com/article/10.1007/s44257-024-00013-2 (R) | R |
| 262 | Expected payment dates in products: Float, "How payment terms and late payment shape your cash timing" https://floatapp.com/blog/payment-terms-late-payment-cash-timing (R) ; Xero blog, "Xero Analytics Plus", 6 Oct 2025 https://blog.xero.com/product-updates/xero-analytics-plus (R) ; Xero, cash flow page https://www.xero.com/accounting-software/analytics/cash-flow/ ; Oracle NetSuite help, "Payment Date Prediction for Invoices" https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/article_0106021633.html (R) ; Agicap, AI cash flow management https://agicap.com/en/features/ai-cash-flow-management/ | R, O |
| 263 | Tools for accounting firms: Xero App Store, "Client Hub" https://apps.xero.com/us/function/practice-manager/app/client-hub (R) ; Xero App Store, "Uncat" https://apps.xero.com/us/app/uncat (R) ; Double (formerly Keeper) https://doublehq.com/?p=916 (R) ; Karbon, "Email management" https://karbonhq.com/features/email-management/ (R) ; Karbon, "Introducing Karbon AI" https://karbonhq.com/resources/introducing-karbon-ai/ (R) | R |
| 264 | Surveys of firms: Karbon, "The State of AI in Accounting Report 2026" https://a.storyblok.com/f/321253/x/e2116b7c8a/the-state-of-ai-in-accounting-report-2026-by-karbon.pdf (R) ; Karbon Magazine, "AI is giving accountants back 1 hour a day" https://karbonhq.com/resources/ai-accounting-time-savings-wellbeing/ (R) ; Thomson Reuters, generative AI in professional services, press release, 15 Apr 2025 https://thomsonreuters.com/en/press-releases/2025/april/from-incubation-to-integration-generative-ai-adoption-nearly-doubles-as-professional-services-reach-crossroads | R, O |
| 265 | WhatsApp Business Platform, Meta for Developers, read 17 Dec 2026: "Pricing" https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing.md (R) ; "Media" https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media.md (R) ; "Data privacy and security" https://developers.facebook.com/documentation/business-messaging/whatsapp/data-privacy-and-security.md (R) ; "Messaging limits" https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits.md (R) ; and a reseller's reading of the Malaysian rates, ChatMaxima https://chatmaxima.com/whatsapp-api-pricing/malaysia/ (R, secondary) | R |
| 266 | Other ways in: Bukku, "Record your Expense with Digital Shoebox - Via WhatsApp" https://intercom.help/bukku/en/articles/6691472-record-your-expense-with-digital-shoebox-via-whatsapp (R) ; Dext, "Adding documents via WhatsApp" https://help.dext.com/en/articles/402584-adding-documents-via-whatsapp (R) ; Sleek, "Submit your receipts via WhatsApp" https://help.sleek.com/article/1gp2bzz815-submit-your-receipts-via-whatsapp (R) ; Telegram, Bot API https://core.telegram.org/bots/api (R) and Bots FAQ https://core.telegram.org/bots/faq (R) ; Chrome for Developers, "Web Share Target" https://developer.chrome.com/docs/capabilities/web-apis/web-share-target (R) ; MDN, `share_target` https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/share_target | R, O |
| 267 | Instructions hidden in email, and defences: CVE-2025-32711 record https://cveawg.mitre.org/api/cve/CVE-2025-32711 (R) ; "EchoLeak", arXiv 2509.10540 https://arxiv.org/abs/2509.10540 (R) ; 0din, "Phishing for Gemini", 10 Jul 2025 https://0din.ai/blog/phishing-for-gemini (R) ; Simon Willison, "The Dual LLM pattern", 25 Apr 2023 https://simonwillison.net/2023/Apr/25/dual-llm-pattern/ (R) ; "CaMeL: Defeating Prompt Injections by Design", arXiv 2503.18813 https://arxiv.org/pdf/2503.18813 (R) ; "Spotlighting", arXiv 2403.14720 https://arxiv.org/pdf/2403.14720 (R) ; "Design Patterns for Securing LLM Agents against Prompt Injections", arXiv 2506.08837 https://arxiv.org/pdf/2506.08837 | R, O |
| 268 | Bank data in Malaysia: The Star, "BNM establishes regulatory framework for open finance", 17 Nov 2026 https://www.thestar.com.my/business/business-news/2026/11/17/bnm-establishes-regulatory-framework-for-open-finance (R) ; HHQ, on the exposure draft https://hhq.com.my/posts/open-finance-in-malaysia-bank-negara-malaysias-exposure-draft/ ; Maybank, bank feed FAQ https://maybank2u.com.my/iwov-resources/pdf/business/sme/bank-feed-faq.pdf ; Qorus, "Maybank's Bank Feed" https://www.qorusglobal.com/innovations/30054-maybanks-bank-feed (R) ; PayNet, "Open Finance Malaysia" https://paynet.my/digital-initiatives/open-finance-malaysia.html | R, O |
| 269 | NIST Computer Security Resource Center, "Role Based Access Control: FAQs" https://csrc.nist.gov/projects/role-based-access-control/faqs, read 17 Dec 2026 | R |
| 270 | NIST, SP 800-53 Rev. 5, "Security and Privacy Controls for Information Systems and Organizations": AC-2, AC-3(2), AC-5, AC-6 and IA-11 https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf, read 17 Dec 2026 | R |
| 271 | OWASP Top 10:2021, "A01 Broken Access Control" https://top10.owasp.org/2021/A01_2021-Broken_Access_Control/index.html, read 17 Dec 2026 | R |
| 272 | OWASP Cheat Sheet Series, "Authorization Cheat Sheet" https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html, read 17 Dec 2026 | R |
| 273 | Xero Blog, "Rebuilding user permissions: what's live and what's next" https://blog.xero.com/product-updates/user-permissions/, read 17 Dec 2026 | R |
| 274 | Intuit QuickBooks Help, "User roles and access rights in QuickBooks Online" https://quickbooks.intuit.com/learn-support/en-global/help-article/access-permissions/user-roles-access-rights-quickbooks-online/L66POfRrI_ROW_en, read 17 Dec 2026 | R |
| 275 | Microsoft Learn, Dynamics 365 Business Central, "Set up approval users" https://learn.microsoft.com/en-us/dynamics365/business-central/across-how-to-set-up-approval-users, read 17 Dec 2026 | R |
| 276 | Auto Count, AutoCount Accounting help file, "Access Rights" https://www.autocountsoft.com/products/ac_accounting/helpfile/access_rights.htm, read 17 Dec 2026 | R |
| 277 | eStream Software, SQL Account wiki, "Maintain User Group (Acc)" https://wiki.sql.com.my/wiki/Maintain_User_Group_(Acc), read 17 Dec 2026 | R |
| 278 | Office of the Washington State Auditor, Center for Government Innovation, "Segregation of Duties", first edition, Sept 2019; copy read at https://cms.lla.la.gov/assets/documents/Segregation-of-Duties-Handbook-WA.pdf, read 17 Dec 2026 | R |
| 279 | NIST, "Artificial Intelligence Risk Management Framework (AI RMF 1.0)", NIST AI 100-1: MANAGE 2.4 https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf, read 17 Dec 2026 | R |
| 280 | Regulation (EU) 2024/1689, Article 14(4)(e), human oversight. Read on the AI Act Explorer, a mirror kept by the Future of Life Institute; the official journal page would not load https://artificialintelligenceact.eu/article/14/, read 17 Dec 2026 | R |
| 281 | OWASP GenAI Security Project, "LLM06:2025 Excessive Agency" https://genai.owasp.org/llmrisk/llm062025-excessive-agency/, read 17 Dec 2026 | R |
| 282 | IMDA, "Model AI Governance Framework for Agentic AI", Version 1.5, published 20 May 2026, updated 5 June 2026. The same framework as row 16; this is the copy the quotations were checked in https://www.imda.gov.sg/assets/63438074-73f6-4dcc-a281-030f42642cf4.pdf, read 17 Dec 2026 | R |
| 283 | Microsoft Learn, "Microsoft Purview Customer Lockbox" https://learn.microsoft.com/en-us/purview/customer-lockbox-requests, read 17 Dec 2026 | R |
| 284 | Google Cloud documentation, "Overview of Access Approval" https://cloud.google.com/assured-workloads/access-approval/docs/overview, read 17 Dec 2026 | R |
| 285 | Intuit QuickBooks Help, "How to invite Intuit Experts to access your QuickBooks Online data" https://quickbooks.intuit.com/learn-support/en-us/help-article/access-permissions/invite-intuit-support-access-quickbooks-online/L8fBXSZPp_US_en_US, read 17 Dec 2026 | R |
| 286 | Microsoft Learn, "Manage agents in the Microsoft 365 admin center" https://learn.microsoft.com/en-us/microsoft-365/admin/manage/manage-copilot-agents-integrated-apps, read 17 Dec 2026 | R |
| 287 | Microsoft Learn, Entra ID, "Manage emergency access admin accounts" https://learn.microsoft.com/en-us/entra/identity/role-based-access-control/security-emergency-access, read 17 Dec 2026 | R |
| 288 | Nielsen Norman Group, "Response Times: The 3 Important Limits" https://www.nngroup.com/articles/response-times-3-important-limits/, read 22 Dec 2026 | R |
| 289 | web.dev, "Web Vitals" https://web.dev/articles/vitals, read 22 Dec 2026 | R |

Internal: `docs/MASTER_PLAN.md`, `docs/AI_SECURITY.md`, `docs/COMPETITOR_AND_AI_ROADMAP.md` (24 Nov 2026) and
`docs/api/*.md` on `origin/features`; `reports/RAM_and_extraction_options.md` (8 Dec 2026), an untracked local
file. Jonathan's capture of QNE's N3 AI Accounting page (16 Dec 2026) reached the planner through the
coordinator session. For revision 3 the planner also read, on `origin/features`: `docs/TEAM_DEMO_DATA_PLAN.md`,
`render.yaml`, `services/assistant/config.py`, `services/notifications/mailer.py`, the `ai/synthetic/`
generators and `services/admin/company_seed.py`. On approval the planner also read the upload route in
`services/routes/documents/routes.py`, the model client `services/extraction/ai/text_llm.py` and the
`documents` table in the schema file.

For section 12 a research agent audited `security/`, `services/routes/`, `main.py`, `render.yaml`, the
pipeline file, the requirements files and `docs/AI_SECURITY.md` on `origin/features`, and four areas of
the frontend. The planner re-read `services/routes/security/routes.py`. The research notes are files
`agentic-research-7` to `agentic-research-12` in the sessions' shared notes folder, outside the repository.

For section 13 a research agent audited both repositories on `features` for the checklist in 13.2, and
four more read published sources. The planner re-read `main.py`, `services/routes/security/routes.py`,
`services/notifications/mailer.py`, `services/routes/reporting/routes.py`, `docs/ASSISTANT_EVAL.md` and the
two evaluation scripts in the backend; and `next.config.mjs`, the camera screen, the help centre, the
footer and the API client folder in the frontend at `d2c4c47`. The research notes are files
`agentic-research-13` to `agentic-research-17` in the same notes folder.

For section 14 the planner read the code again on both `features` branches for every row of 14.3, and four
research agents read published sources and saved each page. The planner found every quoted word and figure
in the saved copy. The research notes are files `agentic-research-18` to `agentic-research-21` in the same
notes folder.
