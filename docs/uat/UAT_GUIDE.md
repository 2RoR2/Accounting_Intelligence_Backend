# UAT guide

This kit lets a tester who did not build AccordAI try it on made-up companies. Nothing in it is a real business,
person, supplier or document.

| Page | What it holds |
|---|---|
| This guide | Sign-in, screens, set-up, how to run a scenario, defects, replay evidence, reset |
| [ACCOUNTS.md](ACCOUNTS.md) | The six companies and their role slots |
| [scenarios/](scenarios/README.md) | The scripted scenarios |
| [EVIDENCE.md](EVIDENCE.md) | The replay evidence pack, generated from the world's labels |
| [../UAT_PLAN.md](../UAT_PLAN.md) | The acceptance plan: usability scenarios, the effort study, the pass rule |

The proposed window is **4 to 15 January 2027, to be confirmed** with SAIC. Times are open.

**State of this kit.** A dry run by a teammate who did not build it has **not been done**. Email intake is
**switched off** on every environment and has **never read a real mailbox**.

## 1. Sign in

You are given your slot, your sign-in email and, where it applies, your password, outside this repository. Never
write them into a screenshot name, a defect or this folder.

| Role | How you sign in |
|---|---|
| Accountant | Your email and password, then a 6-digit code sent to your email. The code lasts 60 seconds; "Resend code" sends another. Check the spam folder the first time |
| Company admin | Your email and password, then the 6-digit code from your authenticator app. The first sign-in shows a QR code to scan |
| Super Admin | As the company admin. Held by the team only |

If a code is refused, check that your phone and laptop set their time automatically. A lost authenticator is reset
by the team.

## 2. What each screen is for

The menu shows what your role may do.

| Menu | What it is for | Accountant | Company admin |
|---|---|---|---|
| Dashboard | What needs attention today, money in and out, month-end | Yes | Yes |
| AI Inbox | Items the assistant has raised (only where the assistant is on) | Yes | Yes |
| Agents | What the agents proposed and why; held email; switches and limits | Yes | Yes |
| Documents → Upload & capture | Add bills and receipts, by file or phone photo | Yes | Yes |
| Documents → All documents, To review | Read a document beside what was read from it, correct it, submit it | Yes | Yes |
| Documents → Exceptions, Approved records | What failed a check; what has been approved | Yes | Yes |
| Sales | Quotations to invoices, payments received, Collections (reminders) | Yes | Yes |
| Purchases | Bills, expense receipts, payments made | Yes | Yes |
| Bank | Accounts, money in and out, reconciliation | Yes | Yes |
| Accounting | Chart of accounts, journals, general ledger | Yes | Yes |
| Month-end | The month-end close and the period locks | Yes | Yes |
| Reports | All reports, the business summary, the Monthly Accounting Pack | Yes | Yes |
| Insights | The 13-week cash forecast and trends (only where the assistant is on) | Yes | Yes |
| Contacts, Settings | Customers, suppliers, company settings | Yes | Yes |
| Company admin → Admin | Approval queue, users and roles, check rules, audit trail, system | No | Yes |

The system records the tax printed on a document. It never works out or files tax, never pays anyone, and posts
nothing automatically unless a person has switched that on.

## 3. How to run a scenario

1. Pick a scenario from [scenarios/](scenarios/README.md) and sign in as the role it names, to the company it names.
2. Check its **Before you start** line. If an earlier run changed the company, ask the team to reset it (section 7).
3. Do the steps in order. Do not ask for help unless you are stuck.
4. Compare what you see with **Screen**, **Ledger** and **Log**.
   - **Ledger** is what should change in the books. "No change" means the trial balance is the same before and after
     (Reports → All reports → Trial balance).
   - **Log** is the entry to find under Admin → Audit trail (company admin) or on the Agents page. An accountant who
     cannot open the audit trail asks a company admin to look.
5. Record the result: **Pass** (all three match, unaided), **Pass with help**, **Fail** (any of the three differs),
   or **Not run**, with the reason.

### Known faults today

Some steps are marked **check again after FIXES E** or **FIXES F1** in [scenarios/](scenarios/README.md). Until
those are merged: a changed supplier bank account is not held, and a freshly loaded company shows differences in
**Books balance**, an empty Collections list and a forecast that pays every old bill in week 1. Do not report
these again.

## 4. How to report a defect

Add a row to the defect log in [../UAT_PLAN.md](../UAT_PLAN.md) section 7, or send the team these facts:

| Field | What to write |
|---|---|
| Scenario and step | For example `R2, step 3` |
| Company and role | For example `co2`, Accountant |
| What you did | The clicks and values |
| What you expected, what happened | One line each |
| Request ID | Shown with most error messages. Copy it exactly |
| Screenshot | `UAT-<scenario>-<n>.png`. Cover any email address |
| Severity | Critical, Major, Minor or Cosmetic, as in the plan |

Do not write a password, a code, an intake address or a real email address in a defect.

## 5. Set-up (the team, before handover)

The testers do not do this section. It needs a database the team controls; a database that is not on the machine
running the command needs Jonathan's approval each time (`--allow-remote --database <name>`).

1. **Load the world** (about half an hour on a laptop):

   ```powershell
   .venv\Scripts\python services\admin\manage.py seed-world --size uat --apply
   ```

   On a hosted test environment, add the private roster (`--roster <file outside the repository>`), so that each slot
   is a team inbox that can receive sign-in codes. The command prints new logins and passwords. Copy them into the
   private hand-over notes and **never paste its output** into a document, a ticket or a chat.
2. **Switch agents on**: `AGENTS=on`. The assistant screens (AI Inbox, Insights) also need `AI_ASSIST=on`.
   **Switch document reading on**: `AI_EXTRACTION=text` with a provider key, as the hosted settings file does.
   With it off, an uploaded bill cannot be approved: nobody can add its line rows by hand. Reading by a real
   model was not run while preparing this kit.
3. **Set the intake modes.** `co5` is switched to **staff and known suppliers** before handover. `co2` stays
   **staff only**, as do the others. The console switch for this is not built yet (FE-05), so it is done through
   MAIL-03's route. A company admin of `co5` signs in, opens the browser's developer console on the app and runs:

   ```javascript
   await (await fetch("/api/agents/intake/mode", { method: "PUT", credentials: "include",
     headers: { "Content-Type": "application/json", "X-Requested-With": "AccountingIntelligence" },
     body: JSON.stringify({ mode: "staff_and_known_suppliers" }) })).json()
   ```

   The answer shows `"mode": "staff_and_known_suppliers"`, and the change is in the agent log under that admin's name.

   > **Where `FRESH_CODE_REQUIRED` is on** (it is off by default), accepting mail from more senders needs a code from
   > the last five minutes. Going back to staff only never does. Without it the change is refused with
   > `STEP_UP_REQUIRED`. First confirm a code from your authenticator app (not the one you just signed in with), then
   > run the command above:
   >
   > ```javascript
   > await (await fetch("/api/auth/step-up", { method: "POST", credentials: "include",
   >   headers: { "Content-Type": "application/json", "X-Requested-With": "AccountingIntelligence" },
   >   body: JSON.stringify({ code: "<6 digits>" }) })).json()
   > ```
   >
   > The other admins of the company are told of the change. Checked through the server's API: the refusal. The change
   > after confirming a code has not been tried with this kit.
4. **Email** stays off unless Jonathan decides otherwise: `MAIL_INTAKE` is not set and no mailbox exists. The five
   email scenarios are run by the team on a **local copy**, from files, as
   [scenarios/email.md](scenarios/email.md) describes. Setting up a real mailbox is in
   [../MAIL_INTAKE.md](../MAIL_INTAKE.md); it has never been tried on a live message.
5. **Hand over outside the repository:** each tester's slot, email, password, authenticator set-up, the intake
   address where a scenario needs it, and the files to upload (`ai/synthetic/output/world/uat/upload/<company>/`).

## 6. What "replay evidence" means

[EVIDENCE.md](EVIDENCE.md) is **replay evidence from synthetic data. It is not from SAIC's accountants.** The team
loads the made-up companies, puts their labelled documents in as already read (no OCR, no AI model), lets the agents
propose without acting, and compares each proposal with the label that says what should happen.

It shows that the rules behave as designed on documents with known answers. It does not show how well the system
reads real paperwork, and its figures are not the pass rate of these scenarios. To make it again:

```powershell
.venv\Scripts\python scripts\uat\replay_pack.py --admin-url postgresql://postgres:<password>@127.0.0.1:5433/postgres
```

It needs a PostgreSQL on your own machine where it may create and drop a database.

## 7. Reset a company

One command returns one company to its starting state, so a scenario can be run again:

```powershell
.venv\Scripts\python services\admin\manage.py seed-world --size uat --company co3 --reset --apply
```

It removes that company's documents, books, agent rows and received email, then loads it again. Change `co3` to the
company you need. Without `--apply` it only says what it would do.

After a reset the company's **lane settings are removed**, so set again any that a scenario needs. Sign-in accounts,
passwords, the **intake mode** and the intake address are kept, and so is the audit trail. To return a company to
staff only, use the command in section 5.
