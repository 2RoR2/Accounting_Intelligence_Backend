"""MAIL-02: email intake, checks and filing (plan 5.15; docs/MAIL_INTAKE.md, docs/specs/MAIL-02.md).

- ``message``: one email, parsed into what the checks read. The body is kept only as shortened plain text.
- ``checks``: the checks of 5.15, one pure function over a parsed message, the company's facts and its intake mode.
- ``filing``: reads a company's facts, records the message, files trusted attachments through the upload function
  and turns a held message into a proposal of the Intake agent.
- ``folder_source``: reads a folder of ``.eml`` files and the label beside each one (the folder reader).
- ``imap_source`` (MAIL-03): reads the intake mailbox, and changes nothing in it. The only file here with a network.

What this package never does: send mail, change or delete mail, follow a link, fetch remote content, display HTML, or
give the body to a model.

Intake reads nothing unless both switches are on: ``AGENTS`` (the agent runtime, services/agents/dispatcher.py) and
``MAIL_INTAKE``. Both are off unless set.
"""
from __future__ import annotations

import os
from collections.abc import Mapping

ON = frozenset({"on", "true", "1"})


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    """True only when ``AGENTS`` and ``MAIL_INTAKE`` are both on. Either one off means nothing is read."""
    env = os.environ if environ is None else environ
    return (env.get("AGENTS", "off").strip().lower() in ON
            and env.get("MAIL_INTAKE", "off").strip().lower() in ON)
