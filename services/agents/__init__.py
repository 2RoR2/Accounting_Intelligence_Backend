"""The agent runtime (plan 5.2 to 5.10). AG-03 gives agents an identity and a tamper-evident log.

- ``config``: the fixed list of agents.
- ``principals``: each company's agent users, created idempotently, and the actor an agent acts as.
- ``ledger``: the append-only, hash-chained agent log (``agent_actions`` and ``agent_action_events``).

Later packages add the action registry and runner (AG-04), the policy engine (AG-05) and the job queue (AG-08).
"""
