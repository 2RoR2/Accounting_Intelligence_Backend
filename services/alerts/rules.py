"""Security alert rules (SEC-05; plan 9.3 and 12.2, OWASP A09; docs/specs/SEC-05.md).

A short fixed list of events raises an alert to the company's local admins and to the platform admin the same day.
Every other security event is only counted, in the company's daily digest. The rules only read; the job in
``services/agents/jobs/security_digest.py`` records what it raised and sends the mail.

The rules read two logs:

- ``audit_logs``: the sign-in and authenticator events SEC-01 writes (``security/events.py``; details are
  ``key=value`` text with the request ID) and the autonomy changes AG-05 writes (``services/agents/policy_store.py``;
  details are JSON).
- the agent log (``agent_actions`` and ``agent_action_events``): its hash chain is checked with
  ``services.agents.ledger.verify_company``.

Each alert has a ``key`` that names exactly one event (or, for failed sign-ins, one account and one day), so the job
raises it once however often it runs. Every query filters by the company, except the platform-ceiling rule, which
reads the events of the one platform row (``tenant_id IS NULL``), as ``policy_store`` does.

Not a rule yet: the intake mode switched. No such setting or event exists before MAIL-02, which adds its rule here
(as RBAC-04 will add one for support access).
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from services.agents import ledger

ZONE = ZoneInfo("Asia/Kuala_Lumpur")  # the company day, as in policy_store
LOOKBACK = timedelta(hours=48)  # each run looks this far back; the job's records stop a second alert

RULES = {
    "authenticator_reenrolled": "Authenticator set up again",
    "signin_failures": "Repeated failed sign-ins",
    "lane_paused": "Lane or agent paused",
    "lane_stepped_down": "Lane stepped down",
    "chain_check_failed": "Agent log failed its chain check",
    "stop_switch": "Stop switch used",
    "platform_ceiling_raised": "Platform ceiling raised",
    "lane_owner_left": "Lane without an owner",
}

# SEC-01's failure events for a known account. Its own lock is 10 in 15 minutes (LOGIN_ACCOUNT_LIMIT and
# MFA_ACCOUNT_FAILURES in services/routes/security/routes.py); people hear at half of that.
SIGNIN_FAILURES = ("SIGNIN_FAILED", "MFA_CODE_REJECTED", "RECOVERY_FAILED")
FAILURE_THRESHOLD = 5
FAILURE_WINDOW = timedelta(minutes=15)

ENROLLED = "AUTHENTICATOR_ENROLLED"
REENROLLED_REASON = "replaced_after_recovery"  # "first_enrolment" goes to the digest
PAUSED, RESUMED, LANE_SET = "agent_policy.paused", "agent_policy.resumed", "agent_policy.lane_set"
PLATFORM_RAISED = "agent_policy.platform_raised"
OWNER_LEFT = "agent_policy.owner_left"  # a disabled admin owned live lanes (RBAC-05)
STOP_KEY = "*"  # agent_lane_state: '*' is the company's stop switch (policy_store)
MODE_RANK = {"off": 0, "shadow": 1, "live": 2}

COMPANY_ACTIONS = (ENROLLED, PAUSED, RESUMED, LANE_SET, OWNER_LEFT, *SIGNIN_FAILURES)


@dataclass(frozen=True)
class Alert:
    rule: str
    key: str  # one event: the job records it so the alert is raised once
    summary: str  # one line for the mail; no address, code, secret or amount from the books
    ref: str  # the request ID and the log row, so the event can be found
    at: datetime
    platform_wide: bool = False  # an event of the platform, not of one company

    @property
    def title(self) -> str:
        return RULES[self.rule]


# ------------------------------------------------------------------------------------------------ reading rows

def parse_details(text) -> dict:
    """An audit row's details: AG-05 writes JSON, SEC-01 writes ``key=value`` pairs separated by spaces."""
    if isinstance(text, Mapping):
        return dict(text)
    text = str(text or "").strip()
    if text.startswith("{"):
        try:
            value = json.loads(text)
        except ValueError:
            value = None
        if isinstance(value, dict):
            return value
    pairs = {}
    for part in text.split():
        key, sep, value = part.partition("=")
        if sep and key:
            pairs[key] = value
    return pairs


def reference(row: Mapping, details: Mapping | None = None) -> str:
    """The request ID when the event has one, and always the audit_logs row."""
    details = parse_details(row.get("details")) if details is None else details
    request_id = str(details.get("request_id") or "").strip()
    row_ref = f"audit_logs row {row['id']}"
    return f"request ID {request_id}, {row_ref}" if request_id and request_id != "-" else row_ref


def _who(row: Mapping) -> str:
    return str(row.get("user_name") or "Someone").strip()[:120] or "Someone"


def _stop_target(key: str) -> str:
    if key.startswith("agent."):
        return f"the {key.removeprefix('agent.')} agent"
    return f"the lane {key}"


def alert_for_row(row: Mapping) -> Alert | None:
    """The alert one audit row raises on its own, or None (it is then only counted in the digest)."""
    action, details = row.get("action"), parse_details(row.get("details"))
    key, at, who = f"audit_logs:{row['id']}", row["created_at"], _who(row)
    if action == ENROLLED and details.get("reason") == REENROLLED_REASON:
        return Alert("authenticator_reenrolled", key, f"{who} set up an authenticator again after a recovery.",
                     reference(row, details), at)
    if action in (PAUSED, RESUMED):
        target = str(details.get("key") or "")
        if target == STOP_KEY:
            verb = "set" if action == PAUSED else "lifted"
            return Alert("stop_switch", key, f"{who} {verb} the company's stop switch.", reference(row, details), at)
        if action == PAUSED and target:
            return Alert("lane_paused", key, f"{who} paused {_stop_target(target)}.", reference(row, details), at)
        return None
    if action == LANE_SET:
        mode, before = str(details.get("mode") or ""), str(details.get("previousMode") or "off")
        if mode in MODE_RANK and before in MODE_RANK and MODE_RANK[mode] < MODE_RANK[before]:
            lane = str(details.get("lane") or "a lane")
            return Alert("lane_stepped_down", key, f"{who} moved the lane {lane} from {before} to {mode}.",
                         reference(row, details), at)
        return None
    if action == OWNER_LEFT:
        lanes = details.get("lanes")
        if not isinstance(lanes, list) or not lanes:
            return None
        return Alert("lane_owner_left", key,
                     f"The owner of {', '.join(map(str, lanes))} is no longer an active admin. Until another admin "
                     "confirms it, each of these lanes runs in shadow.", reference(row, details), at)
    if action == PLATFORM_RAISED:
        raised = details.get("raised")
        if not isinstance(raised, Mapping):
            raised = {}
        changes = ", ".join(f"{name} from {change.get('from')} to {change.get('to')}"
                            for name, change in sorted(raised.items()) if isinstance(change, Mapping))
        when = details.get("effectiveFrom")
        text = f"{who} raised a platform ceiling" + (f": {changes}" if changes else "") + \
            (f". It takes effect at {when}." if when else ".")
        return Alert("platform_ceiling_raised", key, text, reference(row, details), at, platform_wide=True)
    return None


def day_of(moment: datetime) -> str:
    """The company day (Asia/Kuala_Lumpur) a moment falls in, as YYYY-MM-DD."""
    return moment.astimezone(ZONE).date().isoformat()


def signin_failure_alerts(rows: Iterable[Mapping], threshold: int = FAILURE_THRESHOLD,
                          window: timedelta = FAILURE_WINDOW) -> list[Alert]:
    """One alert per account and company day once ``threshold`` failures fall within ``window``.

    ``rows`` are failure rows of known accounts (user_id set). The alert names the failure that crossed the
    threshold; the failures after it that day are counted in the digest only."""
    by_user: dict[str, list[Mapping]] = {}
    for row in rows:
        if row.get("action") in SIGNIN_FAILURES and row.get("user_id"):
            by_user.setdefault(str(row["user_id"]), []).append(row)
    alerts = []
    for user_id, failures in by_user.items():
        failures.sort(key=lambda item: (item["created_at"], str(item["id"])))
        days_done: set[str] = set()
        for index in range(threshold - 1, len(failures)):
            last, first = failures[index], failures[index - threshold + 1]
            day = day_of(last["created_at"])
            if day in days_done or last["created_at"] - first["created_at"] > window:
                continue
            days_done.add(day)
            minutes = int(window.total_seconds() // 60)
            alerts.append(Alert("signin_failures", f"signin_failures:{user_id}:{day}",
                                f"{threshold} failed sign-in or code attempts on {_who(last)}'s account within "
                                f"{minutes} minutes.", reference(last), last["created_at"]))
    return alerts


def chain_alerts(reports: Iterable, at: datetime) -> list[Alert]:
    """One alert per agent log table whose chain breaks, keyed by the first bad row."""
    return [Alert("chain_check_failed", f"chain:{report.table}:{report.first_bad_seq}",
                  f"The agent log {report.table} failed its chain check at row {report.first_bad_seq}: "
                  f"{report.problem}.", f"agent log {report.table}, seq {report.first_bad_seq}", at)
            for report in reports if not report.ok]


# ------------------------------------------------------------------------------------------------ collecting

_COLUMNS = "id, tenant_id, user_id, user_name, role, action, resource, details, created_at"


def collect(db, tenant_id, now: datetime) -> list[Alert]:
    """Every alert one company's logs raise in the lookback window, oldest first. Reads only."""
    since = now - LOOKBACK
    rows = db.execute(f"""SELECT {_COLUMNS} FROM audit_logs
        WHERE tenant_id = %s AND action = ANY(%s) AND created_at >= %s AND created_at <= %s
        ORDER BY created_at, id""", (tenant_id, list(COMPANY_ACTIONS), since, now)).fetchall()
    platform = db.execute(f"""SELECT {_COLUMNS} FROM audit_logs
        WHERE tenant_id IS NULL AND action = %s AND created_at >= %s AND created_at <= %s
        ORDER BY created_at, id""", (PLATFORM_RAISED, since, now)).fetchall()
    alerts = [alert for alert in map(alert_for_row, [*rows, *platform]) if alert]
    alerts += signin_failure_alerts(rows)
    alerts += chain_alerts(ledger.verify_company(db, tenant_id), now)
    return sorted(alerts, key=lambda alert: (alert.at, alert.key))


def digest_counts(db, tenant_id, start: datetime, end: datetime) -> dict[str, int]:
    """Every security event of one company in [start, end), by kind: SEC-01's events (upper-case names), AG-05's
    autonomy changes, and the agent log's refusals, failures, flags and undos. Kinds and counts only."""
    counts: dict[str, int] = {}
    for row in db.execute("""SELECT action, count(*) AS n FROM audit_logs
            WHERE tenant_id = %s AND created_at >= %s AND created_at < %s
              AND (action ~ '^[A-Z][A-Z0-9_]*$' OR action LIKE 'agent\\_policy.%%')
            GROUP BY action""", (tenant_id, start, end)).fetchall():
        counts[row["action"]] = int(row["n"])
    for row in db.execute("""SELECT event_type, count(*) AS n FROM agent_action_events
            WHERE tenant_id = %s AND created_at >= %s AND created_at < %s
              AND event_type IN ('rejected', 'failed', 'flagged', 'undone')
            GROUP BY event_type""", (tenant_id, start, end)).fetchall():
        counts[f"agent log: {row['event_type']}"] = int(row["n"])
    return dict(sorted(counts.items()))
