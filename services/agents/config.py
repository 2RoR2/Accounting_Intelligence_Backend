"""The agents of plan 5.7 and how their user rows are named. AG-03 owns this file (plan 9.8).

Later packages keep their settings in their own module or in the policy's settings column, not here.
"""
from __future__ import annotations

import re
from types import MappingProxyType

# agent_key -> the name people see in history screens. The order is the order of plan 5.7.
AGENTS = MappingProxyType({
    "intake": "Intake agent",
    "bills": "Bills agent",
    "bank": "Bank agent",
    "close": "Close agent",
    "collections": "Collections agent",
    "controls": "Controls agent",
    "analyst": "Analyst agent",
})

AGENT_ROLE = "agent"

# RFC 2606 reserves .invalid: an address here can never be delivered. People may not be invited on this domain.
AGENT_EMAIL_DOMAIN = "agents.accordai.invalid"

# The same rule as the users_agent_identity_check constraint.
AGENT_KEY_PATTERN = re.compile(r"^[a-z][a-z_]{0,31}$")


def agent_email(tenant_id, agent_key: str) -> str:
    """The agent's non-deliverable address: unique per company, as the global email index needs."""
    if agent_key not in AGENTS:
        raise ValueError(f"Unknown agent: {agent_key}")
    company = str(tenant_id).replace("-", "").lower()
    if not re.fullmatch(r"[0-9a-f]{32}", company):
        raise ValueError("A company id is a UUID.")
    return f"agent-{agent_key}-{company}@{AGENT_EMAIL_DOMAIN}"


def is_agent_email(email: str | None) -> bool:
    return str(email or "").strip().lower().endswith("@" + AGENT_EMAIL_DOMAIN)
