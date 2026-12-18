# 0004. The model proposes, fixed rules decide, code acts

- Status: accepted; built for reading documents, to be built for agents
- Date: 2026-12-16
- Decided by: Jonathan, in the agreed agentic plan (principle 5.1 point 1); the plan is not in the
  repository, and this record carries the decision

## Context

A language model can be wrong, and text inside an uploaded document can try to steer it. In accounting, a
wrong posting or payment is costly and must be explainable afterwards. The reading pipeline already works
this way: a model's value is used only if it is found printed on the page (ADR 0002).

## Decision

- A model's output is data in a strict shape, checked against the source. It never chooses which action
  runs.
- Fixed rules in code decide whether a proposal may go ahead, and at which level of automation.
- Code performs the action through the same typed actions a screen uses, and logs it.
- A person approves every posting outside a lane that has been switched on with measured evidence. Nothing
  is paid, filed or submitted to a tax authority automatically.

## Consequences

- A model outage or a bad answer leads to more work for a person, never to a wrong posting.
- Each automated decision can be explained from the rule and the facts it used.
- Rules must be written and tested for every kind of action; adding automation is slower than letting a
  model act.
