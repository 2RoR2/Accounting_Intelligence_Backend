"""AG-08: the agent dispatcher without a database (docs/specs/AG-08.md)."""
from __future__ import annotations

import sys
import textwrap
from datetime import UTC, datetime, timedelta

import pytest

from services.agents import dispatcher
from services.queue import durable, inline


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.delenv("AGENTS", raising=False)
    monkeypatch.setattr(dispatcher, "_handlers", None)
    yield
    dispatcher.stop()
    with inline._lock:
        inline._inflight.clear()


def _no_database():
    pytest.fail("the tick must not open a database connection here")


# ------------------------------------------------------------------------------------------------ the switch

@pytest.mark.parametrize("value,on", [(None, False), ("off", False), ("", False), ("no", False),
                                      ("on", True), ("TRUE", True), ("1", True)])
def test_agents_are_off_unless_switched_on(monkeypatch, value, on):
    if value is not None:
        monkeypatch.setenv("AGENTS", value)
    assert dispatcher.enabled() is on


def test_with_agents_off_the_tick_does_nothing(monkeypatch):
    monkeypatch.setattr(dispatcher, "_connect", _no_database)
    monkeypatch.setattr(dispatcher, "discover", lambda *a: pytest.fail("no folder is read with AGENTS off"))
    assert dispatcher.tick() is None
    assert dispatcher._worker is None


def test_no_agent_job_starts_while_a_document_is_extracting(monkeypatch):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(dispatcher, "_connect", _no_database)
    with inline._lock:
        inline._inflight.add("document-token")
    assert dispatcher.tick() is None
    assert dispatcher.drain({"x": None}, connect=_no_database) == 0


def test_with_no_handler_the_tick_sends_no_query(monkeypatch):
    monkeypatch.setenv("AGENTS", "on")
    monkeypatch.setattr(dispatcher, "_handlers", {})  # SEC-05 added the first real job; this test means none
    monkeypatch.setattr(dispatcher, "_connect", _no_database)
    assert dispatcher.tick() == {"released": 0, "scheduled": 0}
    assert dispatcher._worker is None


def test_a_failing_tick_never_reaches_the_supervisor(monkeypatch):
    monkeypatch.setenv("AGENTS", "on")

    def broken():
        raise dispatcher.DiscoveryError("bad file")

    monkeypatch.setattr(dispatcher, "handlers", broken)
    assert dispatcher.tick() is None


@pytest.mark.parametrize("value", ["59", "86401", "soon"])
def test_the_lease_is_validated(monkeypatch, value):
    monkeypatch.setenv("AGENT_JOB_LEASE_SECONDS", value)
    with pytest.raises(RuntimeError):
        dispatcher.lease_seconds()


# ------------------------------------------------------------------------------------------------ the cycle

def test_the_supervisor_cycle_calls_the_tick_last_and_keeps_its_result(monkeypatch):
    order = []
    monkeypatch.setattr(inline, "release_orphaned_leases", lambda: order.append("release") or 0)
    monkeypatch.setattr(durable, "recover_expired_jobs", lambda: order.append("recover") or 0)
    monkeypatch.setattr(durable, "dispatch_due_jobs", lambda limit=50: order.append("dispatch") or 0)
    monkeypatch.setattr(dispatcher, "tick", lambda: order.append("agents") or {"released": 3, "scheduled": 4})
    assert inline.run_cycle() == (0, 0)
    assert order == ["release", "recover", "dispatch", "agents"]


def test_with_agents_off_the_cycle_is_unchanged(monkeypatch):
    monkeypatch.setattr(inline, "release_orphaned_leases", lambda: 0)
    monkeypatch.setattr(durable, "recover_expired_jobs", lambda: 0)
    monkeypatch.setattr(durable, "dispatch_due_jobs", lambda limit=50: 0)
    monkeypatch.setattr(dispatcher, "_connect", _no_database)
    assert inline.run_cycle() == (0, 0)


# ------------------------------------------------------------------------------------------------ discovery

def test_the_real_folders_are_found_with_their_jobs():
    found = dispatcher.discover()
    # SEC-05's digest and AG-10's Bills scan are scheduled; AG-10's shadow proposal is queued by the scan.
    # Later packages add files, so this checks the known ones are there, not that nothing else is.
    assert {"security.digest", "bills.scan", "bills.shadow"} <= set(found)
    assert found["bills.scan"].every == timedelta(hours=1) and found["bills.shadow"].every is None
    assert found["bills.scan"].agent == found["bills.shadow"].agent == "bills"


def _package(tmp_path, monkeypatch, name, files):
    root = tmp_path / name
    root.mkdir()
    (root / "__init__.py").write_text("", encoding="utf-8")
    for file, body in files.items():
        (root / f"{file}.py").write_text(textwrap.dedent(body), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    for module in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
        monkeypatch.delitem(sys.modules, module)
    return name


GOOD_PLAYBOOK = """
    JOB_TYPE = "bills.shadow"
    AGENT = "bills"
    def run(job):
        return job
"""
GOOD_JOB = """
    from datetime import timedelta
    JOB_TYPE = "collections.ageing"
    AGENT = "collections"
    EVERY = timedelta(days=1)
    def run(job):
        return job
"""


def test_a_file_in_each_folder_is_found_without_registering_it(tmp_path, monkeypatch):
    playbooks = _package(tmp_path, monkeypatch, "ag08_playbooks_ok", {"bills": GOOD_PLAYBOOK, "_helper": "X = 1"})
    jobs = _package(tmp_path, monkeypatch, "ag08_jobs_ok", {"ageing": GOOD_JOB})
    found = dispatcher.discover(((playbooks, False), (jobs, True)))
    assert set(found) == {"bills.shadow", "collections.ageing"}
    assert found["bills.shadow"].every is None and found["bills.shadow"].agent == "bills"
    assert found["collections.ageing"].every == timedelta(days=1)


@pytest.mark.parametrize("case,scheduled,body,message", [
    ("no_type", False, 'AGENT = "bills"\ndef run(job): pass\n', "JOB_TYPE"),
    ("bad_type", False, 'JOB_TYPE = "Bad Type"\nAGENT = "bills"\ndef run(job): pass\n', "JOB_TYPE"),
    ("bad_agent", False, 'JOB_TYPE = "x.y"\nAGENT = "payroll"\ndef run(job): pass\n', "AGENT"),
    ("no_run", False, 'JOB_TYPE = "x.y"\nAGENT = "bills"\n', "run"),
    ("playbook_every", False, GOOD_JOB, "no EVERY"),
    ("job_no_every", True, GOOD_PLAYBOOK, "EVERY"),
    ("job_too_often", True, GOOD_JOB.replace("days=1", "minutes=5"), "EVERY"),
])
def test_a_file_that_breaks_the_contract_stops_discovery(tmp_path, monkeypatch, case, scheduled, body, message):
    name = _package(tmp_path, monkeypatch, f"ag08_bad_{case}", {"broken": body})
    with pytest.raises(dispatcher.DiscoveryError, match=message):
        dispatcher.discover(((name, scheduled),))


def test_two_files_may_not_claim_the_same_job_type(tmp_path, monkeypatch):
    name = _package(tmp_path, monkeypatch, "ag08_duplicate", {"one": GOOD_PLAYBOOK, "two": GOOD_PLAYBOOK})
    with pytest.raises(dispatcher.DiscoveryError, match="already used"):
        dispatcher.discover(((name, False),))


# ------------------------------------------------------------------------------------------------ helpers

def test_a_period_starts_at_a_whole_multiple_since_1970():
    moment = datetime(2026, 12, 20, 17, 45, tzinfo=UTC)
    assert dispatcher.period_start(timedelta(days=1), moment) == datetime(2026, 12, 20, tzinfo=UTC)
    assert dispatcher.period_start(timedelta(hours=6), moment) == datetime(2026, 12, 20, 12, tzinfo=UTC)


def test_the_error_code_is_the_exceptions_own_or_a_generic_one():
    class Coded(RuntimeError):
        code = "BANK_FEED_DOWN"

    class Wordy(RuntimeError):
        code = "has spaces and secrets"

    assert dispatcher.error_code(Coded()) == "BANK_FEED_DOWN"
    assert dispatcher.error_code(Wordy()) == "AGENT_JOB_FAILED"
    assert dispatcher.error_code(ValueError("boom")) == "AGENT_JOB_FAILED"
