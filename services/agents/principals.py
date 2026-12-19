"""Each company's agent users (plan 5.3).

An agent is a ``users`` row with role ``agent``: it belongs to one company, has no password and no authenticator
(the database refuses both), and its address can never be delivered. Because it is a user, the foreign keys that
name who submitted, reviewed or posted something work unchanged, the rule "the approver differs from the
submitter" holds for agents too, and every history screen shows the agent by name.

An actor is the same dictionary the routes pass today, the ``users`` row, so an inner function takes an agent
unchanged. Agents are kept out of sign-in, invitation, reset, people lists, seat counts and assignment
(``main.active`` and the people queries; docs/specs/AG-03.md).
"""
from __future__ import annotations

from services.agents.config import AGENT_ROLE, AGENTS, agent_email


def ensure_agent_users(db, tenant_id) -> dict[str, dict]:
    """Create the company's missing agent users and return all of them by key. Safe to run again, and at once.

    Raises LookupError for an unknown company.
    """
    if not db.execute("SELECT 1 FROM tenants WHERE id=%s", (tenant_id,)).fetchone():
        raise LookupError("Company not found.")
    for key, name in AGENTS.items():
        db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password,agent_key)
            VALUES (%s,%s,%s,%s,'active',false,%s)
            ON CONFLICT DO NOTHING""",
                   (tenant_id, name, agent_email(tenant_id, key), AGENT_ROLE, key))
    rows = db.execute("SELECT * FROM users WHERE tenant_id=%s AND role=%s AND agent_key=ANY(%s)",
                      (tenant_id, AGENT_ROLE, list(AGENTS))).fetchall()
    found = {row["agent_key"]: dict(row) for row in rows}
    missing = set(AGENTS) - set(found)
    if missing:  # only if another writer removed a row between the insert and the read
        raise LookupError("Agent users missing: " + ", ".join(sorted(missing)))
    return {key: found[key] for key in AGENTS}


def agent_actor(db, tenant_id, agent_key: str) -> dict:
    """The users row an agent acts as, created if missing. Same shape as the actor the routes pass."""
    if agent_key not in AGENTS:
        raise ValueError(f"Unknown agent: {agent_key}")
    row = db.execute("SELECT * FROM users WHERE tenant_id=%s AND role=%s AND agent_key=%s",
                     (tenant_id, AGENT_ROLE, agent_key)).fetchone()
    return dict(row) if row else ensure_agent_users(db, tenant_id)[agent_key]


def is_agent(user) -> bool:
    return bool(user) and user.get("role") == AGENT_ROLE
