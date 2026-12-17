# 0003. Agents are rows in `users` with the role `agent`

- Status: accepted, not yet built (the agent runtime packages build it)
- Date: 2026-12-16
- Decided by: Jonathan, in the agreed agentic plan (decision 4.4 point 9); the plan is not in the
  repository, and this record carries the decision

## Context

The agentic plan lets software agents prepare and propose work: match a bank line, prepare a clean
document, draft a reminder. Every action needs an actor in the audit log, the same role checks as a person,
and the rule that nobody approves their own work. A separate kind of actor would need its own copy of each
of those rules.

## Decision

Each agent is a row in `users` with the role `agent`, inside one company. An agent account cannot sign in.
Screens and agents call the same actions, so the same checks apply to both. When a person accepts an
agent's proposal, the action runs as that person, and the agent is recorded as the proposer. `audit_logs`
accepts the role `agent` (package AG-01).

## Consequences

- Company isolation, role checks and the audit log cover agents without a second set of rules.
- Every query and screen that lists users must leave agent accounts out where a person is meant, and
  sign-in must refuse them; the runtime packages carry those tests.
- An agent never approves work it proposed, because it is a different user from the approver.
