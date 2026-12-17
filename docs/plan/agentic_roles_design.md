# Roles in agentic AccordAI: the planner's own design

**Status: merged into the plan on 17 December 2026. Do not build from this page.** Jonathan accepted all
ten decisions of section 11, in his words "yes accpt all", as the coordinator session relayed them. The
current text is section 15 of `agentic_ai_brainstorm.md`, and the sources are rows 269 to 287 of its
section 16. This page is kept only as the record of what was proposed. In the merge the package texts were
written out in full, RBAC-01 became one matrix file for each route module, every package got a round, and
the statuses changed from proposed to decided. The plan then had 79 decided packages and a core slice of 51.
Later the same day sections 13 and 14 were decided: the plan has 98 decided packages and a core slice of 56,
RBAC-06 moved from later to next, and the role packages after the core have new rounds (9.10 of the plan).
Last that day, with "Accept all, start", three small additions of section 15 were accepted and the UI track
was decided: the plan has 115 decided packages (its 4.11).

**As first written:** Proposed, awaiting approval. Written on 17 December 2026 by the planning session as a
separate page, with the plan (`agentic_ai_brainstorm.md`) unchanged at 70 agreed packages and a core slice
of 47.

- **What it answers.** Jonathan asked how the local admin and the Super Admin should be designed in the
  agentic system, and what to build first.
- **How it was made.** From three things only: the code on both `features` branches (backend `6b9d108`,
  frontend `d2c4c47`), the rules the plan has already agreed, and published sources (section 4).
- **About independence.** The planner had read another session's proposal on this subject before being
  asked to set it aside. Nothing below is taken from it. Each item is traced to code, to an agreed rule or
  to a source. Where the two would agree, it is because the same fact leads there.
- **Labels.** **Verified** was read in code or in a saved source. **Decided** is already in the plan.
  **Proposal** is the planner's idea. New packages are **Proposed, awaiting approval**.

## 1. In short

- **The idea.** A role is a bundle of powers at a scope. There are five kinds of power: operate the
  platform, govern a company, decide, prepare, and look. Today's three roles mix them. Naming them apart
  shows what each admin should hold in an agentic system, and what neither should.
- **The local admin governs and decides.** This role lends an agent its right to post, lane by lane, and
  can take it back. It is the only role that can start automation in its company.
- **The Super Admin operates.** It sets outer limits, keeps the platform running and can halt automation.
  It never starts a lane and never approves. It reads a company's books only inside a session that the
  company can see.
- **Four things in the code shape the design** (section 2):
  1. A list of 33 fine-grained permissions is stored and can be edited per user, but no request checks it.
  2. A company-wide approval limit is stored and nothing reads it.
  3. The Super Admin opens a support session alone. The company is not asked and is not told.
  4. No route can disable a local admin. An admin who leaves stays active unless the whole company is
     suspended.
- **Two gaps in the plan** (section 3). Agents can be stopped for a whole host only by changing an
  environment variable and deploying. And the plan does not say what happens to a lane when the admin who
  owns it leaves.
- **Evidence** (section 4). The design leans on NIST's access-control rules, OWASP, the NIST AI framework,
  Singapore's framework for agents, and how Microsoft, Google, Xero and Intuit handle roles and support
  access. Every quotation was checked against a saved copy. Three parts are the planner's own inference and
  are marked as such.
- **Nine packages are proposed** (section 9). The first is a test and not a screen: the matrix in section 6
  becomes a file, and a test walks every route as every role.
- **Build order** (section 10). Make today's three roles hold. Freeze the matrix as a test. Give agents
  their identity. Show before control. Build each stop before the switch it guards. Then the people and
  access views. New roles come last.

## 2. What exists today

**Verified** on 17 December in code. Line numbers are on `origin/features`.

| # | Fact | Where | Why it matters |
|---|---|---|---|
| 1 | Three roles: `super_admin` with no company; `local_admin` and `accountant`, each with exactly one company | `users` table, schema file | A person cannot belong to two companies. Firm roles need a new table (SPK-05) |
| 2 | Each route names the roles it accepts, with `require_workspace_user(request, {...})` | `main.py:803`, and the route files | Who can do what is spread over about 300 routes. Nothing lists it in one place |
| 3 | 33 permissions are stored, granted to roles, and can be overridden for one user. No request reads them. A Super Admin can set one for a user in any company | `permission_catalog`, `role_permissions`, `user_permissions`; `services/routes/admin/routes.py:258-269` | A permission can be granted or removed and nothing changes. The list has no key for posting, reversing, signing off, bank work or lanes. If permissions are ever enforced, the Super Admin's reach must be closed first (RBAC-07) |
| 4 | The approver is never the submitter, and only a local admin posts | `tests/integration/test_review_lanes_postgres.py:250`; `POST_ROLES` (plan, section 2) | Segregation of duties is already real for documents |
| 5 | Fraud Shield flags "Same person submitted and approved" (`FS-SOD`) | `services/insights/fraud.py:363-366` | A check after the fact exists beside the one before |
| 6 | One approval limit per company is stored. No Python file reads it | `validation_rules.approval_limit_amount` | The plan's "two people above RM X" (AG-05) is the same idea in a second place |
| 7 | A Super Admin reads a company's financial rows only inside a support session: read-only, a reason of at least 3 characters, 15 minutes by default and 30 at most. Each read is logged without amounts | `main.py:252-300` and `589-592`; `services/routes/workspace/routes.py:102-140` | The session is strong. But the Super Admin opens it alone: nobody in the company approves it or is told |
| 8 | Eleven path prefixes are guarded this way. Exceptions, the audit log, the AI audit, processing jobs and users are not | `PROTECTED_FINANCIAL_PREFIXES`; plan 12.2, row A01 | SEC-03 (agreed) closes these |
| 9 | The authenticator rules apply to the two admin roles | `PRIVILEGED_ROLES`, `main.py:207` | A fresh code can be asked for before a sensitive change, with code that exists |
| 10 | A role is set when the user is created, and no route changes it. A local admin invites accountants (`invite_user`). The Super Admin can add a user of either role to any company (`add_company_user`) | plan 4.8; `services/routes/admin/routes.py:141-157`; `CompanyUserInput`, `main.py:549` | Making an admin is already a platform act. The platform can also add an accountant to a company that did not ask |
| 11 | The consoles exist: 37 pages for the local admin, 12 for the Super Admin and 17 for the accountant | page files under `src/app/` in the frontend | The work is what these pages mean once agents act, not new consoles |
| 12 | A schema comment says the API "should hide extracted financial values from SAIC in audit details" | `audit_logs`, schema file | Keeping the platform's own staff away from clients' figures was the design from the start |
| 13 | The only route that changes a user's status acts on accountants of the caller's own company. No route disables a local admin. The other writes to a user's status are in seed and set-up scripts | `change_user_status`, `services/routes/admin/routes.py:159-164` | A local admin who leaves, or whose account is taken over, cannot be switched off from any screen. Only the whole company can be suspended |

The Super Admin's twelve pages are: approvals, audit, dashboard, performance, processing, profile, records
(a list and one record), settings, tenants (a list and one company) and users. A relayed count said 13;
the planner counts 12 page files.

## 3. What the plan already fixes, and what it leaves open

**Decided**, in the agreed plan:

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

**Left open** (the planner's reading):

1. **No stop above the company at run time.** Changing `AGENTS` needs the host's dashboard and a deploy,
   and deploys are manual.
2. **A lane's owner can leave.** The plan records the owner and says the agent's rights come from that
   person. It does not say what the lane does when that account is disabled. In the code, no route can
   disable a local admin at all (section 2, fact 13).
3. **Nothing can only look.** The lowest role, the accountant, can upload and submit. An auditor or an owner
   who only reads has no role.
4. **Changing power needs no second proof.** Switching a lane live or raising a limit needs a signed-in
   session and nothing more.
5. **A company cannot easily see who looked at it.** A support session is one row among its audit rows.
6. **The matrix is nowhere.** It exists only as about 300 role sets in route files.

## 4. What standards and other products do

**Verified** on 17 December in a saved copy of each page: every quotation below was found by an exact search
of the saved text. Numbers in square brackets are this page's own source list (section 13), not the plan's.
The right-hand column is the planner's reading of what the source means for AccordAI.

**4.1 Roles, duties and checks**

| What the source says | Source | What the design takes from it |
|---|---|---|
| Role-based access control "was in fact designed with SoD in mind". The static kind of separation of duty "adds relations among roles with respect to user assignments". The dynamic kind covers "roles activated as part of a user's session" | NIST `[1]` | Separation comes in two kinds. Static: roles one person should not be given together. Dynamic: a person may hold both and may not use both at once. The code's "approver is never the submitter" is of the dynamic kind, applied to one document (rule 2) |
| AC-5: "Define system access authorizations to support separation of duties." It "helps to reduce the risk of malevolent activity without collusion" | NIST SP 800-53 `[2]` | Duties are split so that one person cannot do harm alone. Hence three duties: govern, decide, prepare |
| AC-6: least privilege covers "users (or processes acting on behalf of users)", limited to what is "necessary to accomplish assigned organizational tasks" | `[2]` | An agent is a process acting for a person. It gets a lane, not a role's full rights (rule 5) |
| AC-6(5): "Restrict privileged accounts on the system to" named people or roles. AC-6(9): "Log the execution of privileged functions." | `[2]` | Few admins, and every use of an admin power is logged. Both hold today |
| AC-3(2): "Enforce dual authorization for" chosen privileged actions. "Dual authorization, also known as two-person control, reduces risk related to insider threats" | `[2]` | Two people to make an admin, and to raise a platform ceiling (rule 6) |
| IA-11: "Require users to re-authenticate when" the organisation says the situation calls for it | `[2]` | A fresh authenticator code before a sensitive change (rule 6, RBAC-05) |
| AC-2 j: "Review accounts for compliance with account management requirements" at a set frequency | `[2]` | The monthly look at access (section 7) |
| "Except for public resources, deny by default." And: "Implement access control mechanisms once and re-use them throughout the application" | OWASP A01 `[3]` | One matrix, and a route with no row is refused (rule 7) |
| The cheat sheet's headings include "Deny by Default", "Validate the Permissions on Every Request" and "Create Unit and Integration Test Cases for Authorization Logic" | OWASP `[4]` | RBAC-01 is exactly such a test |
| The same cheat sheet has a heading "Prefer Attribute and Relationship Based Access Control over RBAC" | `[4]` | A caution. Roles alone are too coarse, which is why every power here also has a scope: a company, a person's own items, a lane |

**4.2 Accounting products**

| What the source says | Source | What the design takes from it |
|---|---|---|
| "Read Only is now Viewer" and "Advisor is now Administrator". For purchase orders: "View, edit and approve are separate" | Xero `[5]` | A read-only role is normal in accounting software (RBAC-06). Approving is treated as its own permission (RBAC-07) |
| "Custom roles let you create your own roles and define access to specific areas in QuickBooks Online." The page links to custom roles "in QuickBooks Online Advanced" | Intuit `[6]` | Fine-grained roles are a higher-plan feature. A few fixed roles are the normal starting point |
| An approver has a limit: "Specify the maximum purchase amount in LCY that the person identified in the User ID field can approve." And: "it's important that the same user isn't both a requestor and an approver in a workflow user group" | Microsoft Business Central `[7]` | An approval limit is a standard control. AccordAI stores one per company and never reads it (section 2, fact 6). The requester is kept apart from the approver, as in AccordAI's code |
| AutoCount "allows you to set access rights of a user or user group to about 2,500 control items" | AutoCount `[8]` | Malaysian accountants know access rights. But 2,500 items is the other extreme. This design keeps about 35 rows |
| "Using Maintain User Group is an ideal method to apply the same access rights to certain users" | SQL Account `[9]` | Rights are given to groups, not person by person. A role is such a group |
| "When you can't segregate duties, establish properly designed compensating controls that are sufficient to mitigate key areas of risk." The duties to keep apart are "custody, recording, reconciliation and authorization" | Washington State Auditor `[10]` | A two-person company cannot split everything. Then the system must show the overlap and name the check that makes up for it (rule 2, RBAC-02). The guide is written for small public bodies; the principle carries over |

**4.3 People in control of AI**

| What the source says | Source | What the design takes from it |
|---|---|---|
| MANAGE 2.4: "Mechanisms are in place and applied, and responsibilities are assigned and understood, to supersede, disengage, or deactivate AI systems that demonstrate performance or outcomes inconsistent with intended use." | NIST AI RMF `[11]` | Stopping is a named duty of named roles, and it must work in practice (rule 4, RBAC-03) |
| The person overseeing must be able "to intervene in the operation of the high-risk AI system", or to "interrupt the system through a 'stop' button or a similar procedure that allows the system to come to a halt in a safe state" | EU AI Act, Article 14(4)(e) `[12]` | A stop that leaves things in a safe state: a hold that pauses, and lifting it gives back the same settings. Used as a benchmark only, not as a claim about AccordAI's legal class. Read from a mirror, not the official text |
| "Implement authorization in downstream systems rather than relying on an LLM to decide if an action is allowed or not." And: "require a human to approve high-impact actions before they are taken" | OWASP LLM06 `[13]` | The agent is one more column of the same matrix, checked by the same code as a person (rule 7) |
| An agent's authority should be "scoped, time- or session-bound, non-transferable, and follow the principle of least privilege by default". "Enforce human approval through system-level controls where possible" | IMDA, Singapore `[14]` | "Non-transferable" is the basis for rule 5: the right was lent by one named admin, so it does not pass to nobody when that admin leaves. That step is the planner's inference |
| The framework allows "temporarily halting agent execution until a human reviewer can assess" | `[14]` | A pause that waits for a person is a normal control |
| "Members of your organization can only access the agents that you have allowed." Admins manage agents, "including blocking agents that are deemed unsafe or noncompliant" | Microsoft 365 `[18]` | In a large product, the customer's own admin allows and blocks agents (rule 3) |

**4.4 The operator's access to a customer's data**

| What the source says | Source | What the design takes from it |
|---|---|---|
| Microsoft cannot "access your content to do service operations without your explicit approval". If the customer does not "approve the request within 12 hours, the request expires and no access is granted". "All actions performed by a Microsoft engineer are logged in the audit log." | Microsoft Customer Lockbox `[15]` | The strongest pattern: the customer approves first, the access is timed, and every action is logged. AccordAI has the timing and the log. It lacks the customer's part (RBAC-04) |
| "Access is granted only after the Access Approval request is approved." | Google Cloud `[16]` | The same pattern from a second vendor |
| For support to see a company's books, "you'll need to create a new accountant user profile for them" | Intuit `[17]` | In an accounting product, the customer lets support in. The page gives no time limit and no logging rule |
| "Configure alerts for every use of an emergency access account." After any use, "conduct a review to determine whether the use was authorized" | Microsoft Entra `[19]` | Where access cannot wait for approval: alert on every use and review afterwards. This is the "told" option of decision 5 |

**What the sources do not show**

- No page read describes an AI agent's right to act ending when the person who granted it leaves. Rule 5's
  second half is the planner's inference from "non-transferable" `[14]` and least privilege `[2]`.
- No page read says whether any accounting vendor can switch an agent on for a customer. Rule 3 rests on the
  plan's own decision (5.9) and on separation of duties, not on a vendor's practice.
- Customer Lockbox and Access Approval are features of very large vendors. "The company is told" is the cheap
  step; "the company is asked first" is the Lockbox step.
- No page read shows access that ends by itself on a date in these accounting products. The viewer's end
  date (RBAC-06) is the planner's idea, taken from the time limit on support sessions.
- Not established: Xero's rule for its own support staff; whether QuickBooks support access expires; the
  official EUR-Lex wording of Article 14, which would not load; the wording of the accountancy bodies on
  compensating controls, which was seen in search results only and is not used here.

## 5. The categorisation

**Proposal.** Three small tables: the kinds of power, where they are held, and the roles as bundles.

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
| Viewer | One company, until a date | Look | No. Proposed here |
| Submitter | Own items in one company | Prepare, for capture only | No. An idea for later, with phone capture (N13) |
| Firm staff | Several companies | A company role in each client, and a view across them | No. Proposed in 14.8 (FIRM-01), after SPK-05 |
| System | The scheduler and its jobs | None of its own | Yes, as a name in the audit log |

**Eight rules that follow**

1. **A power is held per company.** One person has one role in each company they belong to. Today that is
   one company. The rule still holds when firm mode adds a membership table.
2. **Governing, deciding and preparing are three duties.** One person may hold two only where the system
   shows it and a second check exists. Today the approver is never the submitter, Fraud Shield flags it
   (both in code), and the daily batch looks afterwards (agreed). Basis: `[1]`, `[2]`, `[10]`.
3. **The platform never decides for a company.** The Super Admin sets ceilings and can halt. It cannot
   switch a lane on, approve, post, or change a company's settings.
4. **Stopping is cheap and starting is earned.** Anyone with authority over a scope may stop automation in
   it, with no evidence. Only the company's own admin may start it, and only with shadow evidence. This is
   principle 5 of the plan's 5.1, applied to roles. Basis: `[11]`, `[12]`.
5. **An agent's right to post is a loan.** A named local admin lends it by switching a lane live (decided,
   5.11). Proposal: when that person is disabled or stops being an admin, the loan ends. The lane falls back
   to shadow until another admin confirms it. Basis: `[14]`, and the planner's inference (section 4).
6. **Giving and removing power is itself controlled.** A fresh authenticator code for the changes that
   matter; two people to make an admin; an admin who leaves can be disabled; a company never loses its last
   admin. Basis: `[2]` (IA-11 and AC-3(2)).
7. **Deny by default, in one place, and tested.** A route with no row in the matrix fails the test.
   Basis: `[3]`, `[4]`, `[13]`.
8. **A company can see everyone who can see it:** its people, its agents, its viewers, and each support
   session with its reason. Basis: `[15]`, `[16]`, `[19]`.

## 6. The matrix: role by action

**Proposal.** The cells are the target. **Bold** cells are new in this design. The other cells follow the
code or the agreed plan, as read for sections 2 and 3. The planner did not read all 300 routes one by one;
RBAC-01's test is what proves each cell.

- **Session:** read-only, inside a support session. **Counts:** totals and rates, never amounts or names.
- **Lane:** only inside a lane that a local admin has switched live, and within its limits.
- **Stop only:** may pause, and may not resume. **?:** not read in the code.
- The whole Viewer column is new.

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
| Invite an accountant | Can add one today. **Target: only on the company's request** | Yes | No | No | No |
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
| Edit the three platform ceilings (AG-05) | Yes. **Raising one needs a second Super Admin, or waits a day** |
| Stop automation for one company, or for all | **Yes** |
| Choose the model and where it runs; promote a changed prompt or model (LRN-02, proposed) | Yes, after it has won in shadow |
| Open a support session | Yes: read-only, with a reason, 30 minutes at most. **The company is told** |

## 7. The local admin: the person who lends and withdraws autonomy

**Proposal.** The local admin's 37 pages stay. What changes is that this person now answers for what agents
do in the company. Seven areas, each marked with what exists.

| Area | What the local admin does there | State |
|---|---|---|
| Today | Decides what agents could not: "Needs you", "To approve", the daily batch | Agreed: FE-02. The pages `today` and `ai-inbox` exist |
| Automation | Sees each lane's mode, evidence, limits and owner. Switches a lane, pauses it, resumes it | Agreed: FE-01 (read-only), then FE-02 |
| People and duties | Sees who can do what, who owns each lane, and where one person holds two duties | New: RBAC-02, FE-10. The `users` page exists |
| Controls | Validation rules, the approval rule, the bank-detail hold, the intake mode, period locks | Exists, or agreed: AG-05, SEC-06, FE-05 |
| Trust and access | Sees each admin's authenticator state, recent alerts, every support session and every viewer | New: RBAC-04, RBAC-06, FE-10. Alerts are agreed (SEC-05) |
| Connections | MyInvois credentials, the export | The `myinvois` page exists. EINV-02 is proposed; INT-01 is agreed |
| Results | Workload, review time, touchless rate, evaluation | Agreed: FE-03. The `evaluation` page exists |

Ideas for this role that the plan does not have:

- **The switch explains itself.** A lane that cannot go live says which fact is missing: too few decided
  items, agreement under the threshold, or a batch overdue. It reads AG-05's reasons, and no model writes it.
- **A dry run before a limit is raised.** Before the admin saves a higher limit, the screen shows what it
  would have done last month: how many items would have moved from a person to the lane, and their total.
  It is counted from the log, in the way AG-12 already replays evidence.
- **The owner card.** Each live lane names its owner. If that account is disabled, the lane falls to shadow
  and every remaining admin is alerted (rule 5).
- **Anyone in the company can stop.** An accountant who sees something wrong can pause a lane. Only a local
  admin resumes it, and gives a reason. This changes FE-02 and AG-05, so it is a decision (section 11).
- **A fresh code for six changes:** switching a lane live, raising a limit, switching off the bank-detail
  hold, widening the intake mode, entering MyInvois credentials, and asking for a new admin.
- **A monthly look at access.** Once a month the admin confirms the people list and the lane owners. The
  confirmation is recorded. It costs one screen and catches accounts nobody remembers.

## 8. The Super Admin: the operator who can halt and cannot start

**Proposal.** The Super Admin's twelve pages stay. Six areas:

| Area | What the Super Admin does there | State |
|---|---|---|
| Companies | Approves a company, sets seats, follows set-up: first admin active, authenticator set, lanes in shadow | The `tenants` and `approvals` pages exist. AG-33 (agreed) adds lanes, as counts |
| Safety | Stops automation for one company or for all, with a reason. Edits the three ceilings | New: RBAC-03, FE-11. The ceilings are agreed (AG-05) |
| AI release | Sees which model and prompt are live, and the results on the synthetic world. Promotes a change or goes back | Proposed already: EVAL-01 (13.7), LRN-02 (14.8) |
| Health | Queue, errors, speed, and use of the free model allowance by company, as counts | The `performance` and `processing` pages exist. FE-03 is agreed; OBS-01 is proposed (13.7) |
| Support and security | Opens a support session. Approves an authenticator recovery. Reads security events as kinds and counts | Agreed: SEC-01, SEC-03, SEC-05. FIX-01 is proposed (13.7) |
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
- **The role is three duties in one account:** operations, support and security, and AI release. One
  account may hold all three at first. They are named apart so that SAIC can split them when it has the
  people. Splitting them is not packaged.

Above every role in the app sit the hosting, database and model-provider accounts. Whoever holds them can
read the database, and no role here limits them. The plan handles them in section 6 and in GOV-01.

## 9. What is new: nine proposed packages

**All of this is Proposed, awaiting approval.** None is in the 70 agreed packages or in section 14's 32.
The texts are short on purpose. An approved one would be written out in the long form of section 9 of the
plan before a builder starts.

| ID | Repository | Size | What it does | Touches | Needs |
|---|---|---|---|---|---|
| RBAC-01 | Backend | S | The matrix as a file, and a test that walks every route as every role | New `security/role_matrix.py` (data only); new `tests/integration/test_role_matrix_postgres.py`. No route file | SEC-03, whose route walk it reuses; AG-03, for the `agent` role |
| RBAC-02 | Backend | S | "People and duties": who can do what, each lane's owner, and one person holding two duties | New `services/controls/duties.py`; new `services/routes/agents/duties.py` | AG-05, RBAC-01 |
| RBAC-03 | Backend | S | A platform hold at run time, for one company or for all | One migration and the schema file (`platform_holds`, append-only); one check where the policy is loaded (`services/agents/policy_store.py`, after AG-05); new `services/routes/agents/platform_hold.py` | AG-05, AG-08. SEC-05 already alerts on "the stop switch used" |
| RBAC-04 | Backend | S | Support access the company can see, end, and ask to approve first | One rule in `services/alerts/rules.py` (after SEC-05); new `services/routes/agents/support_access.py`; one migration (a "requested" state) | SEC-03, SEC-05, FIX-01 |
| RBAC-05 | Backend | M | A fresh code for sensitive changes; two people to make an admin; a way to disable a local admin, never the last one; a lane falls to shadow when its owner leaves | New `security/step_up.py`; calls from `services/routes/agents/policy.py` (after AG-05) and `services/routes/admin/routes.py` (after AG-03) | SEC-01, AG-05 |
| RBAC-06 | Backend | M | Viewer: read-only access with an end date | One migration (the role value and an end date); one read-only guard in `main.py`, beside the support-session guard and in the agreed `main.py` order | SEC-03, AG-03, EVD-01 |
| RBAC-07 | Backend | M | Duties split by the stored permissions: an approver who is not an admin | The five decision routes, each after the package that owns it | RBAC-01 |
| FE-10 | Frontend | M | Local admin: "People and duties" and "Trust and access" | The `users` feature and a new access tab | RBAC-02, RBAC-04, FE-02 |
| FE-11 | Frontend | S | Super Admin: the stop, the holds and their history | The `dashboard` feature | RBAC-03, FE-01 |

Each one in the north-star form: confidence, the cheapest test with its pass bar, and the biggest risk.

| ID | Confidence, and why | Cheapest test, and its pass bar | Biggest risk, and how we would know early |
|---|---|---|---|
| RBAC-01 | **High.** It is a data file and a loop. SEC-03 builds the loop | Classify every registered route into a matrix row. Pass: no route is left out; the test fails when any route's role set changes and the file does not; it runs in under a minute | The file drifts from the code. A new route with no row fails the test on the same PR |
| RBAC-02 | **High.** It reads three tables and the log | On the synthetic world, plant four conflicts: a company with one admin; a lane whose owner is disabled; an admin who is the only batch reviewer; a person with no authenticator. Pass: all four listed, none invented | A warning nobody can act on in a two-person company. Each conflict names the check that compensates, or says there is none |
| RBAC-03 | **High.** One table and one check, in the place that already refuses when the policy cannot be loaded | A seeded company with a live lane and 20 queued jobs. Pass: after the hold, 0 of 20 act; with the table unreadable nothing acts; lifting gives back the same modes; a Super Admin's call to any company policy route is refused | The check sits on one path and misses another. A test per lane, found by folder, shows a lane that still acts |
| RBAC-04 | **High** for telling the company; **medium** for asking first | Open a session on a seeded company. Pass: its admins are alerted on the next run, with no amount in the message; the session is on the company's list with its reason; with "ask first" on, it cannot start until an admin approves | "Ask first" blocks help when the only admin is locked out. A recovery approval needs no session, and the count of requests waiting over a day is watched |
| RBAC-05 | **Medium to high.** The code check exists; the five rules touch two busy files | Each of the six changes without a code from the last five minutes. Pass: all refused with a reason code; one admin can disable another, and the last one cannot be disabled; a lane reads "shadow" on the first decision after its owner is disabled | Friction, so admins leave lanes off. Count the refused changes that were never tried again |
| RBAC-06 | **Medium.** The guard is simple; proving that no read has a side effect is the work | Walk every route as a viewer. Pass: every request that is not a read is refused; table row counts are the same before and after, apart from the audit log; the day after the end date, sign-in is refused | A read that writes. The row-count check finds it |
| RBAC-07 | **Medium.** It moves five decision routes from role names to stored permissions | An accountant given `documents.approve`. Pass: approves another's submission, never their own, and still cannot post | Two sources of truth while it is half done; RBAC-01's test covers both. Also, a Super Admin can set a permission for a user in any company today. That must be closed before permissions mean anything |
| FE-10 | **High** | A browser test on the planted conflicts of RBAC-02 | A page of warnings that reads as failure. Each line says what to do |
| FE-11 | **High** | A browser test: stop one company, see its lanes held, lift it, see them back | A stop pressed by mistake. It asks for a reason, and lifting is one click |

- **Not packaged:** the submitter role (with CAP-02 or firm mode); firm roles (FIRM-01, after SPK-05); the
  three Super Admin duties as separate accounts; the dry run of a limit; the monthly look at access.
- **Shared files.** RBAC-03, RBAC-04 and RBAC-06 each add a migration, so each is alone on the schema file,
  after the agreed order in 9.8. RBAC-06 edits `main.py`, after SEC-04, SEC-03 and AG-03. No two of the nine
  touch the same file at the same time if they run in the order of section 10.
- **The count.** With these nine, and everything else proposed, the plan would be 124 packages.

## 10. Build order: what comes first, and why

| Step | What | Why here |
|---|---|---|
| 1 | SEC-01, SEC-04, then SEC-03, with FIX-01 live before SEC-03 is deployed | Agreed, except FIX-01, which is proposed. Today's three roles must hold before a fourth is added |
| 2 | RBAC-01, the matrix as a test | From here on, every package that changes who can do what shows it on its PR. It is cheapest before agents arrive |
| 3 | AG-03, AG-04, AG-05 | Agreed. Agents get an identity, and only a local admin can change a lane |
| 4 | FE-01 | Agreed. People see what agents propose before anyone can switch anything |
| 5 | RBAC-03, then FE-11 | The stop above the company exists before the switch that makes a lane live. Until FE-11, the team can call the route directly |
| 6 | FE-02 | Agreed. The company's own switches, limits and pause |
| 7 | RBAC-05 | Before a lane goes live for any company that is not a demo company |
| 8 | SEC-05, then RBAC-04 | SEC-05 is agreed. The alert that tells a company it was looked at needs SEC-05's job |
| 9 | RBAC-02, then FE-10 | Read-only, so it can wait. It should exist before UAT, to show SAIC who can do what |
| 10 | RBAC-06 | After EVD-01, because evidence packs are what a viewer comes to read |
| Later | RBAC-07; firm roles; the submitter | Each waits for a reason to exist: SAIC asking for it, or SPK-05's answer |

- **The rule behind the order:** look before change, and stop before start.
- **Against the agreed rounds (9.9):** steps 1, 3, 4 and 6 are the agreed order. The proposed packages are
  small and fit between them. None moves an agreed package.

## 11. Decisions this page asks of Jonathan

1. **Whether this categorisation is the one to use,** and whether it should be merged into the plan.
2. **Which of the nine packages to approve.** The planner would start with RBAC-01 and RBAC-03.
3. **May an accountant pause automation?** The planner recommends yes: stop only. It changes FE-02 and AG-05.
4. **When its owner leaves, does a lane fall back to shadow?** The planner recommends yes. It adds a rule
   to AG-05.
5. **Support access: is the company told, or asked first?** The planner recommends "told" as the default,
   with "asked first" as a setting each company can turn on.
6. **Raising a ceiling:** one Super Admin, or a second one, or a day's wait with an alert.
7. **One approval limit, not two.** Either AG-05's "two people above RM X" reads the stored
   `approval_limit_amount`, or that column is retired. This is a question on an agreed package.
8. **For SAIC:** who holds the Super Admin role in production, and how many people; whether SAIC's own
   accountants will work inside client companies, which makes firm roles urgent; and whether clients'
   auditors should be given viewer access.
9. **Who can disable a local admin?** Today nobody can. The planner recommends: another admin of the same
   company, at once; or the Super Admin on the company's request; and never the last admin.
10. **The Super Admin's two record pages.** Keep them, working only inside a support session, or remove
    them. FIX-01 (proposed in 13.7) covers how a session is opened from that console.

## 12. Limits of this page

- **Nothing was run.** Every pass bar is a proposal.
- **The planner read the roles in the schema, the session check, the support-session code, and the role
  sets in the bank and admin routes.** It did not read all 300 routes, and it listed the frontend pages
  without opening them.
- **Not checked in code:** whether an accountant can open the company's audit trail; who may record a
  bank-detail call-back; whether an accountant may release a held email (the plan names the local admin).
- **The matrix is a target.** Cells that are not bold were filled from sections 2 and 3, and RBAC-01 would
  prove or correct them.
- **SAIC was not asked** who should hold each role.
- **Independence.** The planner cannot unread the other proposal. The method above is how it was kept out.

## 13. Sources

The numbers are local to this page. If the page is merged into the plan, these become new rows in its
section 15. Each page was opened on 17 December 2026 and a copy was saved; every quotation in section 4 was
found in that copy by an exact search.

| # | Title | Publisher | Address |
|---|---|---|---|
| 1 | Role Based Access Control: FAQs | NIST Computer Security Resource Center | https://csrc.nist.gov/projects/role-based-access-control/faqs |
| 2 | SP 800-53 Rev. 5, Security and Privacy Controls for Information Systems and Organizations | NIST | https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf |
| 3 | A01:2021 Broken Access Control | OWASP Top 10 | https://top10.owasp.org/2021/A01_2021-Broken_Access_Control/index.html |
| 4 | Authorization Cheat Sheet | OWASP Cheat Sheet Series | https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html |
| 5 | Rebuilding user permissions: what's live and what's next | Xero Blog | https://blog.xero.com/product-updates/user-permissions/ |
| 6 | User roles and access rights in QuickBooks Online | Intuit QuickBooks Help | https://quickbooks.intuit.com/learn-support/en-global/help-article/access-permissions/user-roles-access-rights-quickbooks-online/L66POfRrI_ROW_en |
| 7 | Set up approval users (Dynamics 365 Business Central) | Microsoft Learn | https://learn.microsoft.com/en-us/dynamics365/business-central/across-how-to-set-up-approval-users |
| 8 | Access Rights (AutoCount Accounting help file) | Auto Count | https://www.autocountsoft.com/products/ac_accounting/helpfile/access_rights.htm |
| 9 | Maintain User Group (Acc) | eStream Software, SQL Account wiki | https://wiki.sql.com.my/wiki/Maintain_User_Group_(Acc) |
| 10 | Segregation of Duties, first edition, September 2019 | Office of the Washington State Auditor, Center for Government Innovation (copy read at lla.la.gov) | https://cms.lla.la.gov/assets/documents/Segregation-of-Duties-Handbook-WA.pdf |
| 11 | Artificial Intelligence Risk Management Framework (AI RMF 1.0), NIST AI 100-1 | NIST | https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf |
| 12 | Regulation (EU) 2024/1689, Article 14: Human oversight | Read on the AI Act Explorer, a mirror kept by the Future of Life Institute. The official journal page would not load | https://artificialintelligenceact.eu/article/14/ |
| 13 | LLM06:2025 Excessive Agency | OWASP GenAI Security Project | https://genai.owasp.org/llmrisk/llm062025-excessive-agency/ |
| 14 | Model AI Governance Framework for Agentic AI, Version 1.5 (published 20 May 2026, updated 5 June 2026) | IMDA, Singapore | https://www.imda.gov.sg/assets/63438074-73f6-4dcc-a281-030f42642cf4.pdf |
| 15 | Microsoft Purview Customer Lockbox | Microsoft Learn | https://learn.microsoft.com/en-us/purview/customer-lockbox-requests |
| 16 | Overview of Access Approval | Google Cloud documentation | https://cloud.google.com/assured-workloads/access-approval/docs/overview |
| 17 | How to invite Intuit Experts to access your QuickBooks Online data | Intuit QuickBooks Help | https://quickbooks.intuit.com/learn-support/en-us/help-article/access-permissions/invite-intuit-support-access-quickbooks-online/L8fBXSZPp_US_en_US |
| 18 | Manage agents in the Microsoft 365 admin center | Microsoft Learn | https://learn.microsoft.com/en-us/microsoft-365/admin/manage/manage-copilot-agents-integrated-apps |
| 19 | Manage emergency access admin accounts | Microsoft Learn (Entra ID) | https://learn.microsoft.com/en-us/entra/identity/role-based-access-control/security-emergency-access |

- **Code.** Backend `origin/features` at `6b9d108`; frontend `origin/features` at `d2c4c47`.
- **Plan.** `reports/agentic_ai_brainstorm.md`, sections 2, 4.1, 4.4, 4.8, 5.1, 5.3, 5.6, 5.9, 5.11, 5.12, 9,
  12.2, 13.7 and 14.8.
- **Research notes** with more than is used here, in the shared notes folder:
  `agentic-research-22-roles-access-control.md` and `agentic-research-23-operator-and-ai-oversight.md`.
