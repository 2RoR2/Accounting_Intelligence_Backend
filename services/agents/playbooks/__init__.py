"""Agent playbooks: event-driven agent work, found by folder (services/agents/dispatcher.py, docs/specs/AG-08.md).

A playbook is one module here that declares ``JOB_TYPE`` (the ``agent_jobs.job_type`` it runs), ``AGENT`` (a key of
``services.agents.config.AGENTS``) and ``run(job)``. Adding a playbook means adding a file; nothing is registered.
"""
