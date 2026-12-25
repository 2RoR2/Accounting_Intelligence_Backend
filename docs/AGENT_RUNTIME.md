# Agent runtime

How the agents work, as built on `features` on 21 December 2026. It is section 5 of the agentic plan
(`docs/plan/agentic_ai_brainstorm.md`) cut down to what exists. The routes are in `docs/api/agents.md`; the
security controls are in `docs/AI_SECURITY.md` ("Agents"). Each piece names the package spec in `docs/specs/` that
built it.

**The rule it serves** (house rule 8, `docs/MASTER_PLAN.md`): nothing is paid automatically, and approving, posting
and sending happen automatically only under an explicit, logged company policy, in the lanes and tiers below. The
model proposes, fixed rules decide, and code acts (`docs/adr/0004-model-proposes-rules-decide-code-acts.md`).

**Where it stands.** No lane ships, so every agent proposal is tier 3: a person decides. The agents that run do so
in shadow mode only: they record what they would do and change nothing. `AGENTS` is `off` by default, and then no
agent job runs at all.

## The pieces

```
 Dispatcher tick (services/agents/dispatcher.py)  -- AGENTS off: returns at once
        |  claims one agent_jobs row at a time
        v
 Playbook or scheduled job (services/agents/playbooks/, services/agents/jobs/)
        |  proposes an action, as the agent user
        v
 Runner (services/agents/runner.py) --asks--> Policy engine (services/agents/policy.py,
        |                                       services/agents/policy_store.py)
        |                                       stops, hard ceilings, lanes and their facts -> tier
        v
 Agent log (services/agents/ledger.py): agent_actions + agent_action_events, append-only, hash-chained
        |  a person approves in "Needs you" (/api/agents/actions), or an agent runs a live tier 1 or 2 decision
        v
 The action (services/agents/actions/): the same inner functions the screens use
```

### Agents are users (AG-03)

Each company has one `users` row per agent, with role `agent`: Intake, Bills, Bank, Close, Collections, Controls
and Analyst (`services/agents/config.py`). An agent has no password and no authenticator (the database refuses
both), and its address is on a domain that can never be delivered. It cannot sign in, and it is left out of people
lists, invitations and seat counts (`services/agents/principals.py`; ADR 0003). Because it is a user, "who
submitted, approved or posted this" names the agent, and "the approver differs from the submitter" holds for it.

### Actions (AG-04, AG-06, AG-07)

An action is a function `run(db, actor, args)` with strict arguments and no company argument: the company is the
actor's. Each is registered with its effect class (`read`, `draft`, `status`, `ledger`, `external`, `config`), the
roles that may approve it, its subject and its undo (`services/agents/registry.py`). Actions are found by folder in
`services/agents/actions/`. Registered today:

| Action | Effect class | File |
|---|---|---|
| `document.submit_for_review` | status | `services/agents/actions/documents.py` |
| `document.approve_under_policy` | status | `services/agents/actions/documents.py` |
| `document.post_bill` | ledger | `services/agents/actions/documents.py` |
| `document.approve_and_post` | ledger (never an agent's) | `services/agents/actions/documents.py` |
| `bank.confirm_match` | status | `services/agents/actions/bank.py` |
| `bank.post_matched_payment` | ledger | `services/agents/actions/bank.py` |
| `bank.record_charge` | ledger | `services/agents/actions/bank.py` |

A ledger action shows its journal before anything is written: its `plan` runs the steps in a savepoint that is
always rolled back and returns the journal's hash. The runner checks that hash again just before the action runs
and refuses a changed journal (`AGENT_ACTION_PLAN_CHANGED`).

### The runner (AG-04)

`services/agents/runner.py` is the one way an action is proposed, decided and executed. Its hard rules hold
whatever the policy answers:

1. Only an agent or a company person (local admin, accountant) proposes; an agent never proposes a `config` action.
2. Only a person decides: never an agent, the system or a Super Admin.
3. The person deciding is not the proposer and holds one of the action's roles.
4. An agent runs an action only on a stored tier 1 or tier 2 decision that names a policy and a lane, in live mode,
   and only its own proposal (`execute_as_agent`; nothing calls it automatically yet).
5. A `never` proposal cannot be approved.
6. A shadow proposal cannot be approved, rejected or run (`AGENT_ACTION_SHADOW`).

Each decision runs under an advisory lock per action. The action and its `executed` event are written in one
transaction, so both are kept or neither is, and a second approval returns the stored result without running again.

### The policy engine and lanes (AG-05)

`policy.decide(action, facts, policy)` is a pure function that gives one tier: `tier1` (the agent acts), `tier2`
(the agent acts and a person reviews it in the daily batch), `tier3` (a person decides) or `never` (a person does it
on their own screen). It checks, in order:

0. **The `never` ceiling** (step 3), before anything that can answer tier 3, because a person can approve a tier 3
   proposal. It holds with no policy at all, under a stop and with a batch missing or overdue (FIXES-18F1).
1. **Deny by default.** A missing or malformed policy answers tier 3. `policy_store.evaluate` answers tier 3 with
   `stop:policy_unavailable` when the policy cannot be read.
2. **Stops.** The company's stop switch, a platform hold, this agent paused, or the daily review batch missing or
   overdue.
3. **Hard ceilings in code that no setting reaches.** Paying or releasing a payment, and every `config` action, are
   `never`. Suppliers and their bank details, e-invoices, credit notes, write-offs, periods, tax codes, the chart of
   accounts and policy are tier 3 at most. The effect-class table caps each action (a `ledger` action is tier 2 at
   best, and only if listed). "Two people above RM X" applies.
4. **Lanes.** Each lane registered for the action, in name order. The first that passes gives the tier.
5. Otherwise tier 3, with the facts of the nearest lane as "why this needs you".

A **lane** is one named way for an action to run without a person approving first: its action, its tier (1 or 2),
the facts it needs, its limit and its start sample. Lanes live in `services/agents/lanes/`, one module each, and are
refused at start-up if their action is on the "never" list or their tier is above the ceiling. **None ships yet.**
A lane is off for every company until that company's local admin switches it live, confirming its figures; that
admin becomes its owner (`policy_store.set_lane`). The company's figures (limits, sample rates, daily caps) sit
inside the platform ceilings a Super Admin sets (`services/agents/policy_store.py`).

**Facts** are functions `fact(ctx) -> bool`, found by folder in `services/agents/facts/`. A missing fact, an error
or anything but `True` counts as not passed.

| Facts | File | Package |
|---|---|---|
| `lane_on`, `under_limit` (worked out by the engine), `period_open` | `services/agents/facts/policy.py` | AG-05 |
| `fields_verified`, `no_flags`, `not_sampled`, `model_unchanged` | `services/agents/facts/controls.py` | AG-09 |
| `supplier_known` (a near match never passes it) | `services/agents/facts/suppliers.py` | AG-10 |
| `payee_account_same` (the printed bank account is one stored at an earlier approval; "not known" and an account in another name fail) | `services/agents/facts/payee.py` | FIXES-18E |
| `bank_reference_match`, `bank_unique_match` | `services/agents/facts/bank.py` | AG-11 |

### The dispatcher, playbooks and jobs (AG-08)

The queue supervisor's cycle (`services/queue/inline.py`, `run_cycle`) calls the dispatcher's `tick()`. With `AGENTS`
off, the default, it returns at once. With it on, it waits while this process is extracting a document, releases
jobs whose worker died (`AGENT_JOB_LEASE_SECONDS`), queues the scheduled jobs, and lets one worker thread claim
`agent_jobs` rows one at a time (`FOR UPDATE SKIP LOCKED`), with retries and backoff. Handlers are found by folder.

| Job type | Agent | File | What it does |
|---|---|---|---|
| `bills.scan` (hourly) | Bills | `services/agents/jobs/bills_scan.py` | Queues one `bills.shadow` job per ready bill revision with no proposal yet |
| `bills.shadow` | Bills | `services/agents/playbooks/bills.py` | One shadow proposal per bill revision: submit, approve and post, with the journal, the facts and each step's tier (AG-10) |
| `bank.shadow` | Bank | `services/agents/playbooks/bank.py` | One shadow `bank.confirm_match` proposal per open statement line, with the candidates and their labels (AG-11). Nothing in the app queues it yet |
| `supplier_link.shadow` | Bills | `services/agents/playbooks/supplier_link.py` | One tier 3 shadow proposal to link a bill to a near-match supplier (`services/agents/retrieval/suppliers.py`, RAG-01). Nothing in the app queues it yet |
| `mail.intake` (hourly) | Intake | `services/agents/jobs/mail_intake.py` | Reads the intake mailbox for every company ([MAIL_INTAKE.md](MAIL_INTAKE.md), MAIL-03). No model |
| `security.digest` (hourly) | Controls | `services/agents/jobs/security_digest.py` | SEC-05's security alerts and the daily digest |

No model is called by any of these. Each run that proposes writes one `agent_runs` row with no model and no tokens.

### Shadow mode

A shadow proposal (`agent_actions.mode = 'shadow'`) records what an agent would have done under the company's policy
now, with its tier, lane and reasons. It changes nothing, and no one can approve, reject or run it. The Bills and
supplier-link proposals also use actions that are deliberately not registered, so they could never run even then.
Shadow records are what the shadow report (AG-12, not yet merged) will measure before any lane goes live.

### The stop switch, pauses and the platform hold (AG-05, RBAC-03)

- `agent_lane_state` holds the company's stop switch (`*`), a lane's pause (its name) and one agent's pause
  (`agent.<key>`). An accountant or a local admin sets one, with a reason; only a local admin lifts it, with a reason.
- `platform_holds` holds a Super Admin's hold on one company or every company. It is read as the company's stop switch
  and changes no company row. If the table cannot be read, `PolicyUnavailable` is raised and nothing runs.
- A stopped or held company's jobs are still claimed. The Bills and supplier-link playbooks then do nothing; the
  Bank playbook stores tier 3 proposals only, as `decide` answers under a stop.

### The two logs (AG-03)

- **The agent log**, `agent_actions` (one row per proposal: who, what, why, under which policy version, lane and tier)
  and `agent_action_events` (approved, rejected, executed, failed). Both are append-only (`AGENT_LOG_APPEND_ONLY`) and
  hash-chained per company: each row stores the previous row's hash, and `ledger.verify_chain` recomputes it. Arguments
  are stored with personal data masked.
- **The audit log**, `audit_logs`, append-only since `database/migrations/20261217_audit_logs_append_only.sql`. Every
  policy change, stop, pause, lift and platform hold is written there, and SEC-05's alerts read it.

## Not built yet

- No lane, so nothing is tier 1 or 2 and no agent acts on its own; `execute_as_agent` is never called automatically.
- The shadow report and supplier levels (AG-12).
- Calling the Bank and supplier-link playbooks from the app (follow-ups of AG-11 and RAG-01).
- The daily review batch screen, Activity with undo, and the Super Admin console (frontend packages).
- `dispatcher.claim()` skipping a stopped or held company before claiming its jobs (a follow-up of RBAC-03).
