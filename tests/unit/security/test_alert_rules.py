"""SEC-05: the security alert rules and the job that sends them (docs/specs/SEC-05.md).

The first part needs no database: each rule on synthetic rows, the mail text, discovery by folder, and ``AGENTS`` off.

The second part runs on a disposable database next to TEST_DATABASE_URL (loopback only) and is skipped without it.
Events are seeded through their real writers (``security.events.record`` for SEC-01, ``policy_store`` for AG-05,
``ledger.append_action`` for the agent log). It shows that each rule fires once on a seeded event and not twice, the
caps, the digest, a failed mail, another company's events staying out, and that with ``AGENTS`` off nothing is queued
or sent. Mail runs with ``EMAIL_PROVIDER=capture``: nothing leaves the machine. Synthetic companies only.
"""
from __future__ import annotations

import json
import os
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from security import events
from services.agents import dispatcher, ledger, policy_store
from services.agents import lanes as lane_registry
from services.agents.jobs import security_digest as job
from services.agents.lanes import Lane
from services.agents.principals import ensure_agent_users
from services.alerts import rules
from services.notifications import mailer

ROOT = Path(__file__).resolve().parents[3]
T0 = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)  # 10:00 in Kuching
DOMAIN = "alerts.accordai.local"  # not a reserved test domain, so capture records it; never a real inbox
LANE = "bill.known_supplier"
TEST_LANES = lane_registry.build([Lane(LANE, "document.post_bill", "tier2", facts=("period_open",), limit="amount",
                                       description="SEC-05 test lane")], {"document.post_bill": "ledger"})


def _row(action, details, *, at=T0, user_id="u-1", name="Synthetic Admin"):
    text = details if isinstance(details, str) else json.dumps(details)
    return {"id": uuid.uuid4(), "tenant_id": "t-1", "user_id": user_id, "user_name": name, "action": action,
            "details": text, "created_at": at}


# ------------------------------------------------------------------------------------------------ the rules

def test_details_are_read_in_both_formats():
    assert rules.parse_details('{"key": "*", "reason": "x"}') == {"key": "*", "reason": "x"}
    assert rules.parse_details("outcome=ok reason=replaced_after_recovery request_id=abc") == {
        "outcome": "ok", "reason": "replaced_after_recovery", "request_id": "abc"}
    assert rules.parse_details("") == {}
    assert rules.parse_details("{not json") == {}


@pytest.mark.parametrize("action, details, rule", [
    ("AUTHENTICATOR_ENROLLED", "outcome=ok reason=replaced_after_recovery request_id=r1", "authenticator_reenrolled"),
    ("AUTHENTICATOR_ENROLLED", "outcome=ok reason=first_enrolment request_id=r1", None),
    ("agent_policy.paused", {"key": "*", "reason": "x"}, "stop_switch"),
    ("agent_policy.resumed", {"key": "*", "reason": "x"}, "stop_switch"),
    ("agent_policy.paused", {"key": LANE, "reason": "x"}, "lane_paused"),
    ("agent_policy.paused", {"key": "agent.bills", "reason": "x"}, "lane_paused"),
    ("agent_policy.resumed", {"key": LANE, "reason": "x"}, None),
    ("agent_policy.lane_set", {"lane": LANE, "mode": "shadow", "previousMode": "live"}, "lane_stepped_down"),
    ("agent_policy.lane_set", {"lane": LANE, "mode": "off", "previousMode": "shadow"}, "lane_stepped_down"),
    ("agent_policy.lane_set", {"lane": LANE, "mode": "shadow", "previousMode": "off"}, None),
    ("agent_policy.lane_set", {"lane": LANE, "mode": "live", "previousMode": "shadow"}, None),
    ("agent_policy.platform_raised", {"raised": {"amountCeiling": {"from": "5000", "to": "6000"}}},
     "platform_ceiling_raised"),
    ("agent_policy.owner_left", {"lanes": [LANE], "owner": "u-2"}, "lane_owner_left"),
    ("agent_policy.owner_left", {"lanes": []}, None),
    ("SIGNIN_SUCCEEDED", "outcome=ok request_id=r1", None),
    ("agent_policy.settings_saved", {"version": 2}, None),
])
def test_each_single_event_rule(action, details, rule):
    row = _row(action, details)
    alert = rules.alert_for_row(row)
    assert (alert.rule if alert else None) == rule
    if alert:
        assert alert.key == f"audit_logs:{row['id']}"
        assert f"audit_logs row {row['id']}" in alert.ref
        assert alert.platform_wide is (rule == "platform_ceiling_raised")


def test_an_alert_names_the_request_id_when_there_is_one():
    row = _row("AUTHENTICATOR_ENROLLED", "outcome=ok reason=replaced_after_recovery address=10.0.0.9 request_id=r77")
    alert = rules.alert_for_row(row)
    assert alert.ref == f"request ID r77, audit_logs row {row['id']}"
    assert "10.0.0.9" not in alert.summary + alert.ref  # no address in the mail
    assert rules.alert_for_row(_row("agent_policy.paused", {"key": "*"})).ref.startswith("audit_logs row ")


def test_stop_switch_and_agent_pause_wording():
    assert "set the company's stop switch" in rules.alert_for_row(_row("agent_policy.paused", {"key": "*"})).summary
    assert "lifted" in rules.alert_for_row(_row("agent_policy.resumed", {"key": "*"})).summary
    assert "the bills agent" in rules.alert_for_row(_row("agent_policy.paused", {"key": "agent.bills"})).summary


def _failures(count, spacing, user="u-1", start=T0, action="SIGNIN_FAILED"):
    return [_row(action, f"outcome=failed reason=bad_password request_id=f{i}", at=start + i * spacing,
                 user_id=user) for i in range(count)]


def test_failed_sign_ins_alert_at_five_within_fifteen_minutes():
    assert rules.signin_failure_alerts(_failures(4, timedelta(minutes=1))) == []
    five = rules.signin_failure_alerts(_failures(5, timedelta(minutes=3)))  # 12 minutes from first to fifth
    assert [(a.rule, a.key) for a in five] == [("signin_failures", "signin_failures:u-1:2026-12-20")]
    assert five[0].ref.startswith("request ID f4, ")
    assert rules.signin_failure_alerts(_failures(5, timedelta(minutes=5))) == []  # 20 minutes: too slow
    assert len(rules.signin_failure_alerts(_failures(12, timedelta(minutes=1)))) == 1  # once a day per account


def test_failed_sign_ins_count_codes_and_recovery_per_account():
    mixed = (_failures(2, timedelta(minutes=1)) + _failures(2, timedelta(minutes=1), action="MFA_CODE_REJECTED")
             + _failures(1, timedelta(minutes=1), action="RECOVERY_FAILED"))
    assert len(rules.signin_failure_alerts(mixed)) == 1
    two = _failures(5, timedelta(minutes=1)) + _failures(5, timedelta(minutes=1), user="u-2")
    assert {a.key for a in rules.signin_failure_alerts(two)} == {"signin_failures:u-1:2026-12-20",
                                                                "signin_failures:u-2:2026-12-20"}
    unknown = [{**row, "user_id": None} for row in _failures(6, timedelta(minutes=1))]
    assert rules.signin_failure_alerts(unknown) == []
    next_day = _failures(5, timedelta(minutes=1)) + _failures(5, timedelta(minutes=1), start=T0 + timedelta(days=1))
    assert len(rules.signin_failure_alerts(next_day)) == 2


def test_chain_alerts_name_the_first_bad_row():
    reports = [ledger.ChainReport("agent_actions", 3, False, 2, "row_hash does not match the row"),
               ledger.ChainReport("agent_action_events", 4, True)]
    alerts = rules.chain_alerts(reports, T0)
    assert [(a.rule, a.key, a.ref) for a in alerts] == [
        ("chain_check_failed", "chain:agent_actions:2", "agent log agent_actions, seq 2")]


def test_the_rule_list_is_short_and_fixed():
    assert set(rules.RULES) == {"authenticator_reenrolled", "signin_failures", "lane_paused", "lane_stepped_down",
                                "chain_check_failed", "stop_switch", "platform_ceiling_raised",
                                "lane_owner_left"}


# ------------------------------------------------------------------------------------------------ the job, no database

def test_the_job_is_found_by_folder():
    found = dispatcher.discover()
    assert found["security.digest"].agent == "controls"
    assert found["security.digest"].every == timedelta(hours=1)


def test_with_agents_off_the_job_reads_and_sends_nothing(monkeypatch):
    monkeypatch.setenv("AGENTS", "off")
    monkeypatch.setattr(job, "process", lambda *a, **k: pytest.fail("AGENTS is off: nothing may run"))
    assert job.run({"tenant_id": uuid.uuid4()})["skipped"] == "agents_off"
    monkeypatch.delenv("AGENTS")
    assert job.run({"tenant_id": uuid.uuid4()})["skipped"] == "agents_off"  # off is the default


def test_the_alert_mail_names_each_event_and_escapes_names():
    alert = rules.Alert("stop_switch", "audit_logs:1", "<b>Eve</b> set the company's stop switch.",
                        "audit_logs row 1", T0)
    mail = job.alert_mail({"name": "Ada", "email": f"ada@{DOMAIN}"}, "local_admin", "KNT <Synthetic>", [alert])
    assert mail.subject == "AccordAI security alert: 1 at KNT <Synthetic>"
    assert ("Stop switch used: <b>Eve</b> set the company's stop switch. (2026-12-20 10:00). "
            "Find it by audit_logs row 1.") in mail.text
    assert "&lt;b&gt;Eve&lt;/b&gt;" in mail.html and "<b>Eve</b>" not in mail.html
    assert mail.keys == ["audit_logs:1"]


# ------------------------------------------------------------------------------------------------ the job, on a database

def _loopback_url():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires the disposable local TEST_DATABASE_URL")
    assert urlsplit(url).hostname in {"127.0.0.1", "localhost", "::1"}
    return url


@pytest.fixture(scope="module")
def world():
    url = _loopback_url()
    name = "sec05_alerts_" + uuid.uuid4().hex[:12]
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target = urlsplit(url)._replace(path="/" + name).geturl()

    @contextmanager
    def connect():
        with psycopg.connect(target, row_factory=dict_row) as db:
            yield db

    try:
        from database.schema_compatibility import apply_migrations
        with connect() as db:
            apply_migrations(db, ROOT / "database/PostgreSQL Database schema.sql", ROOT / "database/migrations")
        with connect() as db:
            platform = db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (NULL,'SEC-05 Platform Admin',%s,'super_admin','active',false) RETURNING *""",
                                  (f"platform.sec05@{DOMAIN}",)).fetchone()
        yield {"connect": connect, "url": target, "platform": dict(platform)}
    finally:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _company(world, label, admins=2, domain=DOMAIN):
    marker = f"sec05-{label}-{uuid.uuid4().hex[:6]}"
    with world["connect"]() as db:
        tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email,seat_limit)
            VALUES (%s,%s,%s,10) RETURNING *""", (f"{marker} Trading", marker[:20], f"{marker}@example.test")).fetchone()
        people = {}
        for key, role in [(f"admin{i}", "local_admin") for i in range(1, admins + 1)] + [("accountant", "accountant")]:
            people[key] = dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,must_change_password)
                VALUES (%s,%s,%s,%s,'active',false) RETURNING *""",
                                          (tenant["id"], f"{marker} {key}", f"{key}.{marker}@{domain}", role)).fetchone())
        agents = ensure_agent_users(db, tenant["id"])
    return {"id": tenant["id"], "name": tenant["name"], "people": people, "agents": agents}


def _request(request_id):
    return SimpleNamespace(state=SimpleNamespace(request_id=request_id), headers={},
                           client=SimpleNamespace(host="127.0.0.1"))


@pytest.fixture
def mail(monkeypatch):
    """Capture every mail at MAIL-01's capture step: the guard still runs, and nothing is sent."""
    monkeypatch.setenv("EMAIL_PROVIDER", "capture")
    monkeypatch.delenv("EMAIL_ALLOWLIST", raising=False)
    sent = []
    original = mailer._capture

    def capture(recipient, subject, text, reason):
        sent.append({"to": recipient, "subject": subject, "text": text})
        return original(recipient, subject, text, reason)

    monkeypatch.setattr(mailer, "_capture", capture)
    monkeypatch.setattr(lane_registry, "_registry", TEST_LANES)
    return sent


def _raised(world, tenant_id):
    with world["connect"]() as db:
        rows = db.execute("SELECT resource, details FROM audit_logs WHERE action=%s AND tenant_id=%s",
                          (job.RAISED, tenant_id)).fetchall()
    return {row["resource"]: json.loads(row["details"]) for row in rows}


def _seed_every_rule(world, company):
    admin, accountant = company["people"]["admin1"], company["people"]["accountant"]
    with world["connect"]() as db:
        events.record(db, "AUTHENTICATOR_ENROLLED", _request("req-sec05-reenrol"), user=admin,
                      reason="replaced_after_recovery")
        events.record(db, "AUTHENTICATOR_ENROLLED", _request("req-sec05-first"), user=accountant,
                      reason="first_enrolment")  # digest only
        for i in range(5):
            events.record(db, "SIGNIN_FAILED", _request(f"req-sec05-fail-{i}"), user=accountant,
                          email=accountant["email"], outcome="failed", reason="bad_password")
        policy_store.pause(db, accountant, company["id"], LANE, "SEC-05 test: pause a lane")
        policy_store.pause(db, accountant, company["id"], "*", "SEC-05 test: stop everything")
        policy_store.lift(db, admin, company["id"], "*", "SEC-05 test: lift the stop")
        policy_store.set_lane(db, admin, company["id"], LANE, "shadow")  # a step up: digest only
        policy_store.set_lane(db, admin, company["id"], LANE, "off")  # a step down
        controls = company["agents"]["controls"]
        for _ in range(2):
            ledger.append_action(db, controls, action="test.sec05", effect_class="read", tier="tier3")
    with world["connect"]() as db:
        db.execute("SET LOCAL session_replication_role = replica")  # past the append-only trigger, for this test
        db.execute("UPDATE agent_actions SET actor_name='Tampered' WHERE tenant_id=%s AND seq=2", (company["id"],))


def _raise_platform(world):
    with world["connect"]() as db:
        current = policy_store.active_platform(db)
        amount = Decimal(str(current["amountCeiling"])) + Decimal("1.00")
        policy_store.save_platform(db, world["platform"], {"amountCeiling": str(amount)}, "SEC-05 test raise")
        return db.execute("""SELECT id FROM audit_logs WHERE action='agent_policy.platform_raised'
            ORDER BY created_at DESC LIMIT 1""").fetchone()["id"]


def test_each_rule_fires_once_on_a_seeded_event_and_not_twice(world, mail):
    alpha, bravo = _company(world, "alpha"), _company(world, "bravo", admins=1)
    _seed_every_rule(world, alpha)
    raise_id = _raise_platform(world)
    with world["connect"]() as db:
        policy_store.pause(db, bravo["people"]["accountant"], bravo["id"], "*", "SEC-05 test: bravo stop")

    first = job.process(alpha["id"], connect=world["connect"])
    raised = _raised(world, alpha["id"])
    assert Counter(detail["rule"] for detail in raised.values()) == {
        "authenticator_reenrolled": 1, "signin_failures": 1, "lane_paused": 1, "lane_stepped_down": 1,
        "chain_check_failed": 1, "stop_switch": 2, "platform_ceiling_raised": 1}
    assert first["alerts"] == 8 and first["mails"] == 3 and first["held"] == 0 and first["failed"] == 0
    to = Counter(m["to"] for m in mail)
    assert to == {alpha["people"]["admin1"]["email"]: 1, alpha["people"]["admin2"]["email"]: 1,
                  world["platform"]["email"]: 1}
    body = next(m["text"] for m in mail if m["to"] == alpha["people"]["admin1"]["email"])
    assert "request ID req-sec05-reenrol" in body and "request ID req-sec05-fail-4" in body
    assert "agent log agent_actions, seq 2" in body and f"audit_logs row {raise_id}" in body
    assert bravo["name"] not in body
    assert "address=" not in body and "127.0.0.1" not in body

    mail.clear()
    again = job.process(alpha["id"], connect=world["connect"])
    assert again["alerts"] == 0 and again["mails"] == 0 and mail == []
    assert _raised(world, alpha["id"]) == raised

    with world["connect"]() as db:  # a sixth failure the same day: counted in the digest, no second alert
        accountant = alpha["people"]["accountant"]
        events.record(db, "SIGNIN_FAILED", _request("req-sec05-fail-5"), user=accountant, email=accountant["email"],
                      outcome="failed", reason="bad_password")
    assert job.process(alpha["id"], connect=world["connect"])["alerts"] == 0 and mail == []

    other = job.process(bravo["id"], connect=world["connect"])
    assert other["alerts"] == 2  # its own stop switch and the platform raise
    bravo_mail = next(m for m in mail if m["to"] == bravo["people"]["admin1"]["email"])
    assert "stop switch" in bravo_mail["text"] and "raised a platform ceiling" in bravo_mail["text"]
    assert alpha["name"] not in bravo_mail["text"] and "req-sec05" not in bravo_mail["text"]
    platform_mail = next(m for m in mail if m["to"] == world["platform"]["email"])
    assert "stop switch" in platform_mail["text"]
    assert "raised a platform ceiling" not in platform_mail["text"]  # the platform admin had it from alpha's run


def test_the_company_cap_holds_mails_and_the_digest_reports_them(world, mail, monkeypatch):
    monkeypatch.setattr(job, "COMPANY_ALERT_MAILS_PER_DAY", 2)
    gamma = _company(world, "gamma", admins=3)
    with world["connect"]() as db:
        policy_store.pause(db, gamma["people"]["accountant"], gamma["id"], "*", "SEC-05 test: gamma stop")
    first = job.process(gamma["id"], connect=world["connect"])
    assert first["alerts"] >= 1 and first["mails"] == 2 and first["held"] == 2  # one admin, the platform admin
    held = [d["held"] for d in _raised(world, gamma["id"]).values() if d["rule"] == "stop_switch"]
    assert held == [2]

    mail.clear()
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    digest = job.process(gamma["id"], connect=world["connect"], now=tomorrow)
    assert digest["digest"] == 3 and digest["alerts"] == 0
    text = mail[0]["text"]
    assert "Alert mails held back by the daily cap: 2" in text and "- agent_policy.paused: 1" in text
    assert {m["to"] for m in mail} == {p["email"] for k, p in gamma["people"].items() if k.startswith("admin")}
    mail.clear()
    assert job.process(gamma["id"], connect=world["connect"], now=tomorrow)["digest"] == 0 and mail == []


def test_the_platform_cap_counts_every_company(world, mail, monkeypatch):
    delta = _company(world, "delta", admins=2)
    with world["connect"]() as db:
        policy_store.pause(db, delta["people"]["accountant"], delta["id"], "*", "SEC-05 test: delta stop")
        used = job._mails_used(db, delta["id"], job._day_start(datetime.now(UTC)))[1]
    monkeypatch.setattr(job, "PLATFORM_MAILS_PER_DAY", used + 1)
    result = job.process(delta["id"], connect=world["connect"])
    assert result["mails"] == 1 and result["held"] == 2 and len(mail) == 1


def test_a_failed_mail_is_recorded_and_not_sent_again(world, mail):
    echo = _company(world, "echo", admins=1, domain="example.test")  # a reserved test domain: MAIL-01 refuses it
    with world["connect"]() as db:
        policy_store.pause(db, echo["people"]["accountant"], echo["id"], "*", "SEC-05 test: echo stop")
    result = job.process(echo["id"], connect=world["connect"])
    assert result["failed"] == 1
    with world["connect"]() as db:
        failed = db.execute("SELECT details FROM audit_logs WHERE action=%s AND tenant_id=%s",
                            (job.MAIL_FAILED, echo["id"])).fetchall()
    assert [json.loads(row["details"])["code"] for row in failed] == ["MAIL_RECIPIENT_RESERVED"]
    assert "example.test" not in failed[0]["details"]  # the address is masked
    assert job.process(echo["id"], connect=world["connect"])["failed"] == 0


def test_agents_off_queues_and_sends_nothing_and_on_runs_through_the_dispatcher(world, mail, monkeypatch):
    foxtrot = _company(world, "foxtrot", admins=1)
    with world["connect"]() as db:
        policy_store.pause(db, foxtrot["people"]["accountant"], foxtrot["id"], "*", "SEC-05 test: foxtrot stop")
    monkeypatch.setenv("DATABASE_URL", world["url"])
    monkeypatch.setenv("DB_POOL_SIZE", "0")
    monkeypatch.setenv("QUEUE_TENANT_ID", str(foxtrot["id"]))
    monkeypatch.setattr(dispatcher, "_handlers", None)
    monkeypatch.setenv("AGENTS", "off")
    assert dispatcher.tick() is None
    assert job.run({"tenant_id": foxtrot["id"]})["skipped"] == "agents_off"
    with world["connect"]() as db:
        assert db.execute("SELECT count(*) AS n FROM agent_jobs WHERE tenant_id=%s",
                          (foxtrot["id"],)).fetchone()["n"] == 0
    assert _raised(world, foxtrot["id"]) == {} and mail == []

    monkeypatch.setenv("AGENTS", "on")
    # Found by folder, as the tick finds it; other packages' scheduled jobs (AG-10's Bills scan) are left out.
    found = {key: handler for key, handler in dispatcher.discover().items() if key == job.JOB_TYPE}
    with world["connect"]() as db:
        assert dispatcher.schedule_due(db, found) == 1
    ran = dispatcher.run_one(found, connect=world["connect"])
    assert ran["job_type"] == "security.digest" and ran["outcome"] == "succeeded"
    assert [m["to"] for m in mail if "stop switch" in m["text"]] == [foxtrot["people"]["admin1"]["email"],
                                                                     world["platform"]["email"]]
