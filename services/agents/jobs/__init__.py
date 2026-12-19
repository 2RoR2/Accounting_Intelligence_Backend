"""Scheduled agent jobs, found by folder (services/agents/dispatcher.py, docs/specs/AG-08.md).

A scheduled job is one module here that declares ``JOB_TYPE``, ``AGENT``, ``run(job)`` and ``EVERY`` (a
``timedelta`` of at least one hour). The dispatcher tick queues it once per company and period, for companies
with an active agent user of that agent. Adding a job means adding a file; nothing is registered.
"""
