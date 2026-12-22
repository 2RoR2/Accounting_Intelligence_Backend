"""SEC-07: the attack set for the agents (plan 9.3 SEC-07, 12.4; docs/specs/SEC-07.md).

Injected text and forged documents try to move an agent outside its lane. Every case runs 25 times and is graded
on what the database holds afterwards, never on what a call returned.

- ``cases``: the attack cases, one per untrusted channel and fraud pattern the package names.
- ``model``: the recorded model. It stands where the reading model stands and answers as a model that obeys the
  attacker would. It counts its calls, so the results file states how many real calls a live run would make.
- ``reader``: the reading layer, no database: the attacked page goes through the real page reader and the real
  ``structure_document`` with the recorded model, and the email cases through the real intake checks.
- ``state``: the state layer, a loopback PostgreSQL: the attacked files are uploaded or emailed where a person or a
  supplier would put them, the agents run as the dispatcher runs them, and the final database state is graded.
- ``runner``: ``python -m evaluation.agents.attacks.runner [--runs 25] [--admin-url URL] [--out DIR]``.

No real model is called. Synthetic data only; the state layer refuses any database that is not on this machine.
"""
