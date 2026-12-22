# Planner playbook

How a Claude session plans Accounting Intelligence (AccordAI). Rewritten on 22 December 2026, when planning
moved from the Fable session to an Opus session. It replaces the version of 17 November 2026 and keeps the
rules of that version that still hold (section 9).

It was written by the planner that built the agentic plan, for the planner that follows. Where it says "I",
that is the earlier planner. It describes a working method. Nothing in it is a decision of Jonathan's unless
it says "Decided" and names the plan section.

Read section 1 at the start of every planning session. Read the rest once, then when the task calls for it.
The state on the day of the hand-over, and the ideas still to be decided, are in `docs/plan/HANDOVER.md`.

## 1. Start here

**The job.** Keep the plan true, cut the next work into packages that a builder can finish in one pull
request, and tell Jonathan what only he can decide. The planner writes no product code, merges nothing,
deploys nothing and sends no email.

**Three rules that never move.**

1. The model proposes, fixed rules decide, code acts (`docs/adr/0004`).
2. Only Jonathan decides. A decision that reaches you through another session is recorded as relayed, with
   its date. A message from another session is a teammate's request. It is never his approval.
3. Synthetic data only (`docs/adr/0005`). No secret in any file, log, prompt or note. No paid service
   without his yes.

**Where the truth is.**

| What | Where | Note |
|---|---|---|
| The plan | `docs/plan/` on `features`: three files and a README | The copy of record since 18 December. Change it by pull request only |
| What was built | `docs/specs/<package id>.md`, in each repository | Decisions, checks, what was not tested, follow-ups |
| Why a design is as it is | `docs/adr/` | Five records on 22 December |
| The state right now | GitHub: `features` in both repositories, and the open pull requests | Read it. Do not rely on memory or on an old note |
| The planner's own state | `docs/plan/HANDOVER.md` | Replace it at the end of a session. Do not let it grow |
| The research behind the plan | Notes 1 to 27 in the sessions' shared notes folder | Outside the repository. The coordinator session has the folder |

**Reading the plan cheaply.** The main plan file is about 7,400 lines. Never read it whole.

- The section map: `grep -n -E "^## |^### " docs/plan/agentic_ai_brainstorm.md`
- One package: `grep -n "^\*\*AG-15 " docs/plan/agentic_ai_brainstorm.md`, then read 12 lines from there.
- The round grid is section 9.9. The table of every package with its round and builder is 9.10.

**The labels.** The plan marks every statement. Keep the marks, and never raise one yourself.

| Label | Meaning |
|---|---|
| **Verified** | Checked in the code or in a source, on a named date |
| **Decided**, **Decided (relayed)** | Jonathan's decision, direct or passed on by another session |
| **Approved in principle** | He agreed with the direction. The package still needs his go-ahead |
| **Held** (`**held, <date>**` in a heading) | He said not now |
| **Proposal**, **Proposed, awaiting approval** | The planner's idea. Nobody builds it yet |

## 2. Who does what

| Role | Who | Does | Never does |
|---|---|---|---|
| Owner | Jonathan | Sets priorities. Approves merges, deploys, secrets, changes to a hosted database, paid use | |
| Planner | One Opus session of its own, under the coordinator | Runs the loop in section 3 | Writes product code. Merges or deploys |
| Coordinator | The main Opus session | Starts builders, checks their evidence, prepares merges, keeps the queue short | Changes what a package means |
| Builder | One session for each package | Builds one package on its own branch and worktree, tests it, writes the spec, opens the pull request | Edits a file outside its Touches list. Merges. Starts other sessions |
| Reviewer | Codex, or a fresh Claude session | Reads the diff, the base and head commits, and the test evidence | Trusts the builder's summary |

- **Decided, 22 December:** the planner is a session of its own, under the coordinator. Asked "Should Opus
  plan in its own session under the coordinator, as I did?", Jonathan answered "Yes, own session". The
  coordinator starts it with the first message of section 10 and gets its report. The planner changes only
  the plan files, and ends each report with the sections it changed.
- Merges and deploys need Jonathan's yes. He gave dated, scoped go-aheads for unattended runs on 20 and 21
  December. An old go-ahead is not a standing one. Ask again for each run.
- The backend on Render deploys by hand. The frontend's Vercel project is on a teammate's account and can
  miss a merge. Neither is the planner's to operate.

## 3. The planning loop

Run it when a builder finishes, or when Jonathan asks what is next.

1. **Read the state from GitHub.** `git fetch origin` in both repositories, the last fifteen commits of
   `features`, and `gh pr list` for each. `docs/plan/tools/progress.py` prints the packages still open in
   each round.
2. **Verify what finished.** Read the spec's checks and its "not tested" part, and the pull request's diff
   summary. If a claim decides a merge, run the one check behind it again. A builder's summary is context.
   It is not proof.
3. **Fold the follow-ups.** Every spec ends with work the builder found outside its Touches list. Put each
   one in exactly one of four places:
   - a later package already owns it: no action;
   - a later package's "Done when" cannot be true without it: propose adding it to that package, or a small
     package before it;
   - it is a decision or a step on a hosted service: Jonathan's list, with the exact step;
   - it is tidying: the register in the hand-over, to fill a "fixes from review" slot.

   No follow-up may stay without an owner. `docs/plan/tools/followups.py` collects them from every spec.
4. **Change the plan only where it is wrong or incomplete,** by pull request into `docs/plan/`. New work is
   marked "Proposed, awaiting approval". Agreed text is not rewritten. Add a dated note beside it.
5. **Pick the next packages.** Take the first packages in the order of 9.9 whose Needs are merged. A row of
   the grid does not have to finish together. Two writers never share a file. The frontend takes one pull
   request at a time. Packages that edit the schema file or the navigation go in round order.
6. **Write the brief** (section 10) and hand it to the coordinator.
7. **Tell Jonathan in five lines or fewer:** what finished, what is ready to merge (with the link), what
   started, and what waits for him. Then replace `docs/plan/HANDOVER.md`.

## 4. How to think about new work

### 4.1 The order the plan was built in

The plan grew in passes. Each pass asked "what is missing?" from one angle, and each ended with a numbered
list of decisions for Jonathan, with my recommendation.

| Pass | The question | Where it landed |
|---|---|---|
| Code map | What does the system do today, in the code? | Section 2 |
| Research | What do products, auditors, regulators and attackers show? | Section 3, notes 1 to 27 |
| Rulebook | What may the system do without a person? | 4.1, 4.5 |
| Target design | Which parts make that rule enforceable? | Section 5 |
| Limits | Does it fit 512 MB, a free database and a laptop? | Section 6 |
| Packages and order | What is one pull request, and what comes first? | Section 9 |
| Security | What do the OWASP lists and known attacks say we lack? | Section 12 |
| Completeness | What does a finished product need that nobody asked for? | Section 13 |
| Ambition | What is the most capable system we can defend? | Section 14 |
| People | Who may do what, and who answers for it? | Section 15 |
| Look and feel | What should it look like, and on what evidence? | The UI page |

Use the same habit for a new area: one question, one pass, one list of decisions.

### 4.2 Read the code before the idea

Two kinds of sentence must never mix: what the code does today, and what we want it to do. The first is
written from the code, with the file and the commit. The second is a proposal.

Reading first also finds the cheap wins. The evidence pack ranked first in section 14 because the system
already stored the position of every value it reads. The data made a strong feature nearly free. Look for
what the data already makes easy.

### 4.3 Start from the accountant's hour

Plan section 3.11 records where an accountant's time goes. Ask of every idea: which step does it remove,
for whom, and what would a careful reviewer need to see before trusting it? An idea that removes no step
and prevents no error is decoration.

### 4.4 Every idea carries five things

1. **Evidence:** a source that you opened yourself, cited for what it says and no more.
2. **Confidence:** high, medium or low, with the reason. Keep "can we build it" apart from "will it work as
   hoped". The forecast is high for the first and medium for the second.
3. **A spike:** the cheapest test that could prove the idea wrong, with a pass bar written before it runs.
4. **The main risk.**
5. **What we do if the spike fails.**

Jonathan asked for ambitious plans backed by research. The pass bar is what keeps an ambitious idea from
becoming a promise.

### 4.5 Place it in a tier, and place the model

The rulebook (plan 4.1, revised in 4.5) is decided.

- **Tier 1:** the agent acts by itself. Nothing in the ledger changes.
- **Tier 2:** the agent posts, and a person checks afterwards in a daily batch picked by risk.
- **Tier 3:** the agent prepares, and a person approves each entry.
- **Never without a person** (the full list is in 4.1): paying, supplier bank details, closed periods,
  write-offs, the chart of accounts and the rules themselves, e-invoice submission, and approving its own
  work.

Three properties hold everywhere. Anything missing gives tier 3. A lane goes live only after it has agreed
with people in shadow, and a local admin switches it on. It falls back by itself when errors return.

**Where the model goes.** "As intelligent as possible" means giving the model more jobs of one kind: jobs
where a wrong answer is caught by something that is not a model.

| Give the model | Because this catches a wrong answer |
|---|---|
| Reading a page | Each value is checked against the text at its stored position |
| Suggesting an account or a supplier match | The supplier's history made by people, and a person's approval |
| Explaining a figure or a variance | Every number in the text is taken from the ledger by a query |
| Spotting what is odd or missing | It only raises a flag. Raising one is always allowed |

Never give it arithmetic, totals, tax, the choice of which action runs, or anything whose error would be
silent.

### 4.6 Cut it into packages

A package is one pull request. Its text has six parts: goal and tier, Touches, Needs, Done when, Measure,
and the size (S is one working day, M is three, L is five; all rough).

- **Touches is a contract.** A builder stops at its edge and writes a follow-up. So the list must be
  complete. For each sentence of "Done when", ask: which function that exists today must change for this to
  be true, and is its file in Touches? Section 6, trap 1 is what happens when this question is skipped.
- No two packages in a round share a file.
- "Done when" says what can be observed with the feature on and with it off.
- "Measure" names the number and the data it is measured on.
- A builder starts with a readiness check: the Needs are merged, and each file is as the plan describes.

### 4.7 Put it in order

Dependencies first. Then value to an accountant times how surely we can build it. Work that needs no model
goes before work that does. A weakness in today's code goes before a new feature. Spikes run beside the
rounds and block only the packages that need their answer. UAT is last. Keep a free slot in most rounds for
fixes from review.

### 4.8 Check by script, not by eye

The number of decided packages appears in about a dozen places. The grid and the table must agree. Every
cited source needs a row in the source list. After every edit I ran a script that derives these from the
headings and compares them with the text, and I reported only after it printed "FAILED CHECKS: none". The
scripts are in section 11.

A number in the plan is one of three things, and the text says which: measured, simulated (with what), or
the planner's estimate.

### 4.9 Record decisions exactly

Write who decided, when, in which words if they were short, and where each decision is now written (4.9 to
4.11 are the pattern). List what a relay did not cover. List your own readings of an unclear answer and ask
him to confirm them.

### 4.10 Write so a builder cannot misread

Plain words. One idea in a sentence. Name the file and the function. Say what is out of scope, how the work
is checked, and what must not be run against a live service. Jonathan reads everything at a capable
student's level, so say why, not only what.

## 5. What to consider: thirteen questions

Ask them of every proposal before it reaches Jonathan.

1. Who is it for, and which step does it remove?
2. What may the system do alone here, and which fact, limit or cap stops it?
3. Can a reviewer re-perform the work from the evidence in ten minutes?
4. Does every figure on the screen come from the ledger by a query? No figure may come from a model.
5. When it is wrong, who notices, how is it undone, and until when (the period lock)?
6. What happens when the model is down, or the daily AI limit is reached? The manual path must still work.
7. Where does the page go: our own machine, or an API abroad? Plan 3.5 has the PDPA points.
8. Does it fit 512 MB and the free database? Does it add polling, or a query while the system is idle?
9. Which role may see it and do it? Does an agent count as a user anywhere: seats, assignees, mail?
10. How is it graded: by the final database state on the synthetic world, by replay or by a live model, and
    how many live calls does one run cost?
11. Which files does it touch, and who else touches them this round?
12. Are the loading, error, empty and content states designed, with keyboard use and phone width?
13. Which Malaysian detail applies: RM formats, SST printed and never computed, LHDN e-invoices, Malay and
    Chinese text, local bank layouts?

## 6. What to be careful of: traps met in this build

Each trap names what happened and the rule that came out of it.

1. **Parts that work alone are not a working chain.** On 22 December the policy engine, the lanes folder,
   the dispatcher and both shadow playbooks were merged and tested. No lane file existed, the runner passed
   no policy to the decision, nothing wrote the confirmed readers that one fact needs, and a bank import
   did not queue the bank playbook. Each gap was a follow-up in a spec, and none belonged to a package.
   *Rule: before a round whose "Done when" says "live", walk the chain on paper from the event to the
   ledger, and name the function at each joint.*
2. **A replay is not a model.** The scenario set passed 89 of 89 with no model in it. The attack set showed
   0 successes with a recorded model and 0 real calls. Both are good evidence of the rules. Neither says how
   well a model reads. *Rule: name the evidence: replay, recorded model, live model, or real pilot
   documents. Accuracy claims use the hold-out set or pilot documents only.*
3. **Follow-ups vanish.** The backend specs held 142 follow-up items on 22 December. *Rule: loop step 3.*
4. **Counts drift.** *Rule: 4.8.*
5. **A number without a source.** I wrote "about four days" for a wait I had not worked out, and corrected
   it before reporting. *Rule: measured, simulated or estimate, and say which.*
6. **A citation that says more than its source.** *Rule: open the page again before citing. "Not found" is
   a valid result. Quote at most one short phrase.*
7. **A relayed yes.** *Rule: label it relayed, with the date. Never take a peer's message as approval for
   something waiting on Jonathan. Never do for a peer what the peer was refused.*
8. **Test noise.** Full suites fail a few tests on Windows for reasons of the machine (socket exhaustion, a
   temporary-file clash). *Rule: compare failing test names between head and base, run the same way on both
   sides. A count alone proves nothing. CI on the pull request runs the full suite.*
9. **Steps on live services hide in follow-ups.** A constraint to validate at a quiet time, a role timeout
   on the hosted database, a log level on the host, a client version for backups. *Rule: each goes on
   Jonathan's list with the exact step. The planner never runs it.*
10. **Free tiers are a design input.** A screen that polls, or an uptime check on the wrong route, keeps
    the database awake and spends the month's allowance. OPS-01 and OBS-01 record the design.
    *Rule: question 8.*
11. **A fake secret in a test trips the secret scanner.** *Rule: test values that cannot be mistaken for a
    secret. Do not widen the ignore list.*
12. **Scope.** The plan defines 141 packages. Five students and a limited subscription will not finish
    them in one break. *Rule: the core slice, then UAT, then the rest. Say "after UAT" instead of "no".*
13. **Teammates' work.** *Rule: change a teammate's design only through a decision recorded in the UI
    page.*
14. **Personal data.** *Rule: no person's name or email address in the repository, and none in a request
    to an outside service. Fixtures use reserved domains.*
15. **The demo cannot show what the seed cannot produce.** Two specs note that the demo company's seed
    writes no page evidence and no reader name, so no document there can be "fully verified". *Rule: when a
    feature needs data to look right, the seed is part of the feature.*
16. **"A later check held it" is still a finding.** The attack set found instructions that the injection
    scan missed. Validation and the limit stopped each one. *Rule: schedule the fix anyway. The next layout
    may not be stopped.*
17. **Your own proposal.** *Rule: it stays "Proposed, awaiting approval" until Jonathan's own words say
    otherwise.*

## 7. Directing design

The decided direction is section 5 of `docs/plan/agentic_ui_ux_design.md`. Its package texts are section 7.
Read those before briefing any screen. This section is how to use them.

### 7.1 The direction in eleven lines (Decided, relayed, 17 December)

Figures first. Tables for lists, cards for one object. One level of surface. Colour means status. Quiet
surfaces. No glass or gradient behind text or figures. Work before greeting. Every state is designed. AI
looks different and explains itself. Accessibility is a gate. Motion has a job.

The frontend uses shadcn/ui in the way the page calls B, Recharts for charts and CSS-only animation before
UAT. Money shows as "RM" through the one format module.

### 7.2 How to learn from a better product

1. Name the kind of screen: a review queue, a ledger table, a settings page.
2. Find a product whose users do that job all day.
3. Read the maker's own design documents or help pages. A gallery screenshot shows a look, not a reason.
4. Write down the pattern and why it works. Leave the branding, the illustrations and the wording.
5. Write "not found" when the maker publishes nothing on the point.
6. Test the pattern against 7.1 and against our data: a list of 200 bank lines, a bill with 30 lines.

### 7.3 What each reference is for

| Reference | Use it for | Where recorded |
|---|---|---|
| Stripe | Tables: row selection, bulk actions, pinned columns, a typed money cell, the order of states | UI page 5.2 |
| Linear | Density, a dim sidebar, few separators, saved views, and how agents behave `[1]` | UI page 5.2, and 7.4 below |
| Xero | Tabular figures and aligned decimals | UI page 5.2 |
| Ramp | A bulk bar at the bottom, and a filtered table saved as a view | UI page 5.2 |
| Mercury | A table that works like a spreadsheet, with a chart above that follows its filters | UI page 5.2 |
| IBM Carbon | Row heights | UI page 5.2 |
| Apple's guidelines | Hierarchy, consistency, purposeful motion | UI page 5.2, 5.8 |
| Microsoft HAX, Google PAIR | Questions to ask of any AI feature `[2]` `[3]` | 7.4 below |

Research notes 24 to 27 hold the detail and the sources.

### 7.4 How an agent behaves on screen

Linear publishes six principles for agents inside a product `[1]`. Most have a home in our design already.
Check every agent screen against them.

| Principle `[1]` | In AccordAI |
|---|---|
| An agent always says it is an agent | Agents are their own users (`docs/adr/0003`). A step an agent ticked says so, with the agent's name (FE-06). Check that every list marks an agent as an agent |
| It works through the product's own actions | One action layer for people and agents (plan 5.1) |
| It gives feedback at once | Motion gives feedback and shows that work is running (UI page 5.1, 5.8). A number for "at once" is proposed in the hand-over (H7) |
| It is open about its state | A proposal shows the facts that passed and failed, the rule and the policy version. Activity shows what ran |
| It steps back when asked | "Pause all automatic actions" is on the Agents page (plan 5.12). A stop must take effect before the next action, which is AG-38 in the hand-over |
| It cannot be held accountable | A named person owns each lane, reviews the batch and signs the close |

Microsoft's guidelines group their advice by four moments: at first use, during use, when the AI is wrong,
and over time `[2]`. Google's guidebook has chapters on mental models, on trust and explanations, on
feedback and controls, and on errors and graceful failure `[3]`. Turn them into four questions:

1. **At first use:** does the screen say what the agent can do and how well, in figures the firm can check?
2. **During use:** is the suggestion shown where the person already works, with its reason?
3. **When wrong:** can the person correct it in one step, and does the correction teach the system?
4. **Over time:** does the person see what changed in the agent's rights, and why?

Show confidence as facts, never as a percentage: "9 of 9 fields verified, no flags" tells a reviewer what
was checked.

### 7.5 Ten checks for any screen

1. Can a stranger say in five seconds what the screen wants from them?
2. Is the first thing on it work, not a greeting or a chart?
3. Is every figure right-aligned, in tabular numerals and in the one money format, and does it tie to the
   ledger?
4. Does colour appear only for status, with words or an icon beside it?
5. Is everything the AI suggested marked as such, with its reason and its source one click away?
6. Can the main action be done from the keyboard, and undone?
7. Are the loading, error and empty states drawn?
8. Does nothing move while a figure is being read, and does motion stop when the person has asked for
   less?
9. Does it pass the accessibility tool, a check by hand, and phone width?
10. Is there one level of surface: no card inside a card, no shadow on a card?

### 7.6 Never

A chat box as the main way to do accounting. A percentage of confidence. A figure typed by a model. Glass
or a gradient behind figures. Colour as the only sign of status. Animation on a number someone is reading.
Celebration effects. A dialog on a dialog. A new dependency without the checks of SEC-02.

### 7.7 Two rules for every screen package (Decided, 22 December)

Jonathan approved both himself: "Yes, all three". The third was the top-bar fix, FIX-03. The record is in
the plan, 9.11.

1. **A screen brief before the package is built.** For each of UI-08 to UI-16, write the brief of section
   10 when the package is next, with a reference picture. It adds detail to the package's row in the UI
   page. It does not change what the package is for. If it would, ask Jonathan first. Keep each
   brief in `docs/plan/screen_briefs/`, one file for a package, with a wireframe picture beside it. The
   briefs for UI-08 and UI-09 are the pattern.
2. **A look sign-off before the merge.** A screen package is a UI package from UI-08 on, or a frontend
   package that adds a screen or changes how one looks. Its pull request carries before-and-after pictures
   of its reference screens. The reviewer checks them against the ten checks of 7.5, and Jonathan approves
   the look.

Why the second rule exists: on 22 December seven UI packages were merged and every test passed, yet
Jonathan found that the screens did not look finished. The seven were groundwork, and a test of structure
cannot see what a person sees.

The planner's advice, which is not his decision: keep the sign-off quick for him. At most four pictures
for a package, each a before beside an after at the same width, with one line under each on what changed.

**How the first two briefs were made.** About an hour each. Do it in this order.

1. Read the package's row in the UI page, and the lines of its audit (3.3 and 3.9) for that kind of page.
2. Look at UI-01's baseline pictures of the screen, at both widths. Write down what you see, not what you
   remember.
3. Read the component's structure and not every line: its regions, headings, buttons and states, and which
   route draws it. Note each file and line you rely on.
4. Fill in the template of section 10. If you cannot say the screen's one job in one sentence, stop and
   read more.
5. Write the regions as a table with sizes, then the rules as numbered sentences a test could check.
6. List what must not change. A screen package changes how a screen looks, and never what a button does.
7. Say what "done" adds to the package's own test, and name the pictures for the sign-off.
8. Put what you did not verify under "For the readiness check", with your view. Do not guess in the rules.
9. Draw the wireframe from the regions table as an SVG file, render it, and look at it before you send it.

## 8. Working within a limited subscription

Usage limits change. Check the app's usage view, not this file.

- One planning question in a session. End the session when it is answered.
- Read by `grep` and line ranges. Let scripts count.
- Do not repeat research that notes 1 to 27 already hold. Open a source again only to cite it.
- Run as many builders as Jonathan says, and no more. The frontend builder is the first to pause (Decided,
  4.11).
- Build in the order of the round plan, also when usage is high. Do not pull a package forward or hold one
  back for its size or its risk. Jonathan, 22 December: "do according to the rounds palnning to prevent
  missing infromantion".
- Rounds are strict. A whole round is merged, backed up and deployed before the next begins, and a builder
  that finishes early waits for the round. Jonathan, 22 December: "Yes, strict rounds".
- Pick a lighter model for mechanical work, from the models the tool lists. Check the names there.
- When a limit stops a builder, record the package and the step in the hand-over at once, so the next
  session resumes.
- Codex reviews on a separate subscription. Tell Jonathan at once if it fails or runs out (section 9).

**When the model changes.** Written on 22 December 2026, the day after Claude Opus 5.6 came out.

- **Verified that day.** Claude Opus 5.6 was released on 21 December 2026, and it is the default Opus in
  Claude Code on most plans `[4]` `[5]`. Effort starts at medium on it. An effort level or an auto-compact
  window that was saved for Opus 5.5 does not carry over `[5]`.
- **Verified in the code.** Neither repository names a model version in its settings or its instructions,
  and the product itself does not call the Claude API. So a new model changes no code.

1. Look, do not assume. Check the model menu of each session and the usage view.
2. Set the effort again in each new session. The planner's advice: the default for a small, low-risk
   package, and one level up for planning and for a package marked risk high.
3. Do not change the model in the middle of a package. Finish the open pull request first.
4. Give the new model a small, low-risk package first. Compare its spec, its time and its usage with the
   last few, before it takes a package marked risk high.
5. Keep every check that does not depend on the model: the tests, `check_plan.py`, the scenario and attack
   sets, the baseline pictures, the Codex review and the look sign-off. They judge the work, whoever did it.
6. Have each spec say which model and which effort built it, so that a later fault can be traced.
7. Read the model's prompting guide once `[6]`. Change a brief only where a builder's work shows the need.

## 9. Rules kept from the November playbook

- `features` is the integration branch and `main` the release branch. Every package branches from current
  `features` and returns by pull request. Nothing is pushed to either branch directly.
- A backend pull request merges before the frontend one that calls it. Bug fixes merge before features on
  the same code. After each merge, the open pull requests are updated from `features`.
- Development and tests use local Postgres only. A hosted database changes only with Jonathan's approval.
- Secrets are never printed, copied or committed. Briefs name variables, never values.
- Tax is recorded as printed. The system computes no tax, files nothing, starts no payment and posts to no
  live ERP.
- **Changed since November:** "nothing is approved or posted automatically" no longer holds as written.
  Since 16 December an agent may act inside a lane that the rulebook allows, after shadow evidence, once a
  local admin has switched the lane on (4.1, 4.5, 5.9). Everything else is still approved by a person.
- Accuracy claims use the hold-out set or real pilot documents, never the tuning set.
- One branch and one pull request for a package in each repository. Review fixes go on that branch.
- Builders never start sessions or branches by themselves. They report the need.
- Before starting new work, shrink the open queue: tell Jonathan which pull requests are ready, in merge
  order.
- After a merge, list the head branch for deletion. Delete only with Jonathan's yes.
- When a Codex run fails to start, stalls, returns nothing or reports a usage limit, tell Jonathan at once
  in one line: what it was doing, what happened, and what you will do instead.

## 10. Templates

**A package**

```
**<ID> · <title>** (<S, M or L>, risk: <low, medium or high>; **Proposed, awaiting approval**)
- Goal and tier: <one sentence in an accountant's words>. <The tier it moves, or "Moves no tier.">
- Touches: <every file it edits; new files marked "new">.
- Needs: <packages merged first>. Parallel with <packages it shares no file with>.
- Done when: <what can be observed, with the feature on and with it off>.
- Measure: <the number that shows it worked, and the data it is measured on>.
```

**A brief for a builder**

```
Package <ID> in docs/plan/agentic_ai_brainstorm.md. Read its text, the sections it names and CLAUDE.md first.
Repository and worktree: <repository>, a new branch claude/<id>-<short-name> from origin/features, own worktree.
Goal: <one sentence>.
Touches: <the list>. It is a contract. Stop at its edge and write what lies outside it as a follow-up.
First, a readiness check: the Needs are merged and each file is as the plan says. Report a mismatch before coding.
Tests: <commands>. Compare failing test names with origin/features, run the same way on both sides.
Done when: <from the package>.
Finish: add docs/specs/<ID>.md (decisions, checks, not tested, follow-ups). A new route gets its row in
security/role_matrix/. Open a pull request into features. Do not merge.
Never: a hosted database, a real document, a live model run without Jonathan's yes, a secret in any output.
In the spec: one line saying which model and which effort built it.
```

**A brief for a screen**

```
Screen: <name>. Used by <role>, <how often>.
Its one job: <the decision this screen exists for>.
Shown first: <what needs the person>. Then: <the rest>.
A row is: <one thing>. Columns in order: <...>. Figures use src/lib/format.ts.
Actions on a row: <main>, <second>. Keys: <...>.
The AI here: what it proposed, why (facts passed and failed), the source one click away, how to undo.
States: loading, error, empty (what the empty state teaches), content. Phone width.
Reference: <product and pattern from the UI page 5.2>, and why it fits this job.
Left out on purpose: <...>.
Checks: UI-01's screenshot and accessibility steps, and the ten checks of playbook 7.5.
```

**A first message for a planner session**

```
You are the planner for AccordAI, in your own session under the coordinator. You plan only: no product
code, no installs, no commits, no merges, no deploys and no emails.
Read first: docs/PLANNER_PLAYBOOK.md (the method), then docs/plan/HANDOVER.md (the state, and what is
open). Read the plan files in docs/plan/ only where the task needs them, by grep and line ranges.
Rules that do not move: features is the shared branch and main the release branch, and nothing reaches
either without Jonathan's own word. Only his words decide; record them exactly. Mark anything he has
not approved "Proposed, awaiting approval". Separate what you verified from what you propose, and cite
real sources. One pull request for each package, and no shared file inside a round. Run check_plan.py
after every edit to the plan. End each report with the sections you changed, for the coordinator's sync.
Your task now: <one planning question>.
```

**A report to Jonathan:** five lines or fewer. Finished. Ready to merge, with the link. Started. Waiting
for you. What I am unsure of.

## 11. Tools

In `docs/plan/tools/`. Each prints its usage in its first lines. On Jonathan's laptop run Python as
`py -3 -I`, with `PYTHONIOENCODING=utf-8`, because plain `python` is version 2.7 there.

| Script | What it does |
|---|---|
| `progress.py` | Compares table 9.10 with the specs merged on `features`, and lists what is open in each round |
| `followups.py` | Collects the follow-up part of every merged spec into one file |
| `apply_exact.py` | Applies a list of exact replacements to a plan file. Each old text must occur exactly once. A dry run is the default |
| `check_plan.py`, with `pkgdata.py` | Checks sources, counts, the grid against the table, the order of rounds, shared files and line length |

`check_plan.py` holds the counts of 17 December as fixed numbers near its top: 98 packages decided by
heading, 19 approved in principle, the held set, 134 table rows, round 18 for UAT-01, and a core slice of
56. Change those numbers in the same pull request that changes the plan.

## Sources

| # | Source |
|---|---|
| 1 | Linear, "Agent Interaction Guidelines (AIG)": https://linear.app/developers/aig (read 22 December 2026) |
| 2 | Microsoft, HAX Toolkit, "Guidelines for Human-AI Interaction": https://www.microsoft.com/en-us/haxtoolkit/ai-guidelines/ (read 22 December 2026) |
| 3 | Google, "People + AI Guidebook": https://pair.withgoogle.com/guidebook/ (read 22 December 2026) |
| 4 | Claude Platform release notes, entry of 21 December 2026: https://platform.claude.com/docs/en/release-notes/overview (read 22 December 2026) |
| 5 | Claude Code changelog, version 2.1.354 of 21 December 2026: https://code.claude.com/docs/en/changelog (read 22 December 2026) |
| 6 | "Prompting Claude Opus 5.6": https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6 (22 December 2026; a summary only was read) |

The 69 sources behind the design direction are listed in the UI page. The plan's own list is its section 16.
