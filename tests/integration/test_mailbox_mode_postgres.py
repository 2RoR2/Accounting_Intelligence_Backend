"""FIXES-18C item 4: accepting mail from more senders needs a fresh authenticator code, whichever way the change comes,
and the company's other admins are told in the app. Synthetic companies only; skipped without TEST_DATABASE_URL."""
from __future__ import annotations

import threading

import pytest

from security import step_up
from services.agents import policy, policy_store, runner
from services.intake import filing
from tests.integration import test_mail_intake_postgres as mail02
from tests.integration.test_mail_intake_postgres import _call, _code, one
from tests.integration.test_mail_intake_postgres import world as world  # noqa: PLC0414 -- the fixture

pytestmark = pytest.mark.runtime_defaults
PATH, WIDE, NARROW = "/api/agents/intake/mode", "staff_and_known_suppliers", "staff_only"


@pytest.fixture
def team(world, monkeypatch):
    """A new company with three admins, one of them disabled, and one accountant."""
    monkeypatch.delenv(step_up.SETTING, raising=False)
    with world["connect"]() as db:
        company = mail02._company(db, "mode")
        for key, status in (("second", "active"), ("gone", "disabled")):
            company["people"][key] = dict(db.execute("""INSERT INTO users(tenant_id,name,email,role,status,
                must_change_password) VALUES (%s,%s,%s,'local_admin',%s,false) RETURNING *""",
                (company["id"], f"{key} admin", f"{key}.{company['id'][:8]}@example.test", status)).fetchone())
    return company


def mode(world, team):
    return one(world, "SELECT mode FROM intake_addresses WHERE tenant_id=%s", team["id"])["mode"]


def notices(world, team):
    with world["connect"]() as db:
        return db.execute("SELECT * FROM notifications WHERE tenant_id=%s ORDER BY created_at", (team["id"],)).fetchall()


def traces(world, team):
    """How many actions, events and notices the company has."""
    return tuple(one(world, f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s", team["id"])["n"]
                 for table in ("agent_actions", "agent_action_events", "notifications"))


def put(world, team, wanted, who="admin"):
    return _call(world, "PUT", PATH, team["people"][who]["id"], json={"mode": wanted})


def test_accepting_more_senders_needs_a_fresh_code_and_a_refusal_leaves_nothing(world, team, monkeypatch):
    monkeypatch.setenv(step_up.SETTING, "on")
    _code(put(world, team, WIDE), 403, "STEP_UP_REQUIRED")
    assert mode(world, team) == NARROW and traces(world, team) == (0, 0, 0)
    assert put(world, team, NARROW).status_code == 200  # the mode it has already asks for nothing


def test_with_the_code_given_it_widens_and_narrowing_never_asks(world, team, monkeypatch):
    monkeypatch.setenv(step_up.SETTING, "on")
    asked = []
    with monkeypatch.context() as given:
        given.setattr(step_up, "require", lambda db, request, user, why: asked.append(why))
        assert put(world, team, WIDE).json()["mode"] == WIDE
        assert asked == ["intake_mode_widened"]
        assert put(world, team, WIDE).status_code == 200 and len(asked) == 1
    assert put(world, team, NARROW).json()["mode"] == NARROW


def test_the_other_active_admins_are_told_and_only_when_it_changed(world, team):
    assert put(world, team, NARROW).status_code == 200
    assert notices(world, team) == []
    assert put(world, team, WIDE).status_code == 200
    (told,) = notices(world, team)
    assert str(told["user_id"]) == str(team["people"]["second"]["id"])
    assert team["people"]["admin"]["name"] in told["message"] and "known suppliers" in told["message"]
    assert put(world, team, WIDE).status_code == 200 and len(notices(world, team)) == 1
    assert put(world, team, NARROW, "second").status_code == 200
    assert str(notices(world, team)[-1]["user_id"]) == str(team["people"]["admin"]["id"])
    assert "staff only" in notices(world, team)[-1]["message"].lower()


def test_without_a_check_supplied_a_widening_is_refused(world, team):
    with world["connect"]() as db:
        for change in (lambda: filing.set_mode(db, team["people"]["admin"], WIDE),
                       lambda: filing.act(db, team["people"]["admin"], "intake.set_mode", {"mode": WIDE})):
            with pytest.raises(filing.IntakeRefusal) as refused, db.transaction():
                change()
            assert refused.value.code == "INTAKE_MODE_CODE_REQUIRED"
        filing.set_mode(db, team["people"]["admin"], NARROW)
    assert mode(world, team) == NARROW and traces(world, team) == (0, 0, 0)


def test_a_proposal_can_never_be_approved(world, team):
    with world["connect"]() as db:
        row = runner.propose(db, team["people"]["admin"], "intake.set_mode", {"mode": WIDE})
        assert row["tier"] == "never"
        with pytest.raises(runner.RunnerRefusal) as refused:
            runner.decide(db, team["people"]["second"], row["id"], "approved")
        assert refused.value.code == "AGENT_ACTION_NOT_APPROVABLE"
    assert mode(world, team) == NARROW


def test_a_proposal_made_while_the_policy_cannot_be_read_cannot_be_approved_either(world, team, monkeypatch):
    """FIXES-18F1: the "never" ceiling comes before the policy is read."""
    def unreadable(*args, **kwargs):
        raise RuntimeError("synthetic: no policy")

    with world["connect"]() as db:
        with monkeypatch.context() as broken:
            broken.setattr(policy_store, "snapshot", unreadable)
            row = runner.propose(db, team["people"]["admin"], "intake.set_mode", {"mode": WIDE})
        assert (row["tier"], row["policy_id"]) == ("never", None)
        with pytest.raises(runner.RunnerRefusal) as refused:
            runner.decide(db, team["people"]["second"], row["id"], "approved")
        assert refused.value.code == "AGENT_ACTION_NOT_APPROVABLE"
    assert mode(world, team) == NARROW and notices(world, team) == []


def test_a_tier_3_proposal_from_before_the_fix_can_be_approved_and_still_changes_nothing(world, team):
    """Rows stored as tier 3 stay as they are, so the mode's own rule must hold when one is approved."""
    with world["connect"]() as db:
        with pytest.MonkeyPatch.context() as before:
            before.setattr(policy_store, "evaluate", lambda *_, **__: policy.Decision(
                tier="tier3", reasons=(policy.POLICY_UNAVAILABLE,), policy=None))
            row = runner.propose(db, team["people"]["admin"], "intake.set_mode", {"mode": WIDE})
        assert row["tier"] == "tier3"
        done = runner.decide(db, team["people"]["second"], row["id"], "approved")
        assert (done.status, done.error_code) == ("failed", "RunnerRefusal")  # the runner keeps the kind of error only
    assert mode(world, team) == NARROW and notices(world, team) == []


def test_two_changes_at_once_send_one_notice(world, team):
    answers = []

    def widen():
        with world["connect"]() as db:
            answers.append(filing.act(db, team["people"]["second"], "intake.set_mode", {"mode": WIDE},
                                      fresh_code=lambda why: answers.append(why)))

    with world["connect"]() as db:
        db.execute("SELECT 1")  # the transaction is open, so the change is not committed until the block ends
        filing.act(db, team["people"]["admin"], "intake.set_mode", {"mode": WIDE}, fresh_code=lambda why: None)
        other = threading.Thread(target=widen)
        other.start()
        other.join(timeout=1)
        assert other.is_alive()  # it waits for the company's lock
    other.join(timeout=10)
    (second,) = answers  # by then nothing widens: no code is asked for
    assert second["previousMode"] == WIDE and len(notices(world, team)) == 1
