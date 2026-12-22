"""AG-38: the runner, the policy store and the dispatcher, connected (docs/specs/AG-38.md, plan 9.11).

No database: the policy snapshot is built here and the database is a stand-in that records its statements. The lane is
a test lane registered only here; the shipped lane folder is never switched on. The same lines against PostgreSQL are
in ``tests/integration/test_agent_stops_postgres.py``.
"""
from __future__ import annotations

import asyncio
import threading
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

import pytest

from services.agents import dispatcher, policy, policy_store, runner
from services.agents import lanes as lane_registry
from services.agents.lanes import Lane, build
from services.agents.registry import Registry

TENANT = "22222222-2222-4222-8222-222222222222"
OWNER = "11111111-1111-4111-8111-111111111111"
ACTION = SimpleNamespace(name="memo.draft", effect_class="draft")
TEST_LANES = build([Lane("memo.test_only", "memo.draft", "tier1", facts=("memo_ready", "model_unchanged"))],
                   {"memo.draft": "draft"})
READERS = ["lite-structure/0.1"]


class Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)


class FakeDB:
    """Records each statement and answers every one with ``rows``."""

    def __init__(self, rows=None):
        self.statements: list[tuple[str, tuple]] = []
        self.rows = rows if rows is not None else [{"id": "x"}]

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, sql, params=()):
        self.statements.append((" ".join(sql.split()), tuple(params)))
        return Result(self.rows)


def _live(readers=READERS, **changes):
    entry = {"mode": "live", "owner": OWNER, "ownerActive": True,
             "confirmed": policy.lane_figures(TEST_LANES["memo.test_only"], policy_store.DEFAULT_SETTINGS),
             "readers": readers}
    return {**entry, **changes}


def snap(*, definitions=TEST_LANES, lanes=None, stops=None, batch=None):
    return {"id": "policy-row", "version": 2, "source": "stored",
            "platform": {"amountCeiling": Decimal("5000.00"), "smallItemsCeiling": Decimal("300.00"),
                         "sampleFloorOneIn": 10},
            "settings": dict(policy_store.DEFAULT_SETTINGS),
            "lanes": {"memo.test_only": _live()} if lanes is None else lanes, "definitions": definitions,
            "stops": {"company": False, "lanes": frozenset(), "agents": frozenset(), **(stops or {})},
            "batch": {"missing": False, "overdue": False, **(batch or {})}, "approvalLimit": None, "usage": {}}


def _model_unchanged(ctx):
    """The shape of the shipped fact: every reader of the document is one the lanes were confirmed with."""
    confirmed = ctx.snapshot["settings"].get("confirmedModels")
    return bool(confirmed) and all(name in confirmed for name in ctx.inputs["readers"])


def _registry(ready=True):
    reg = Registry()
    reg.add_fact("memo_ready", lambda ctx: ready)
    reg.add_fact("model_unchanged", _model_unchanged)
    return reg


@pytest.fixture
def stored(monkeypatch):
    """``policy_store.snapshot`` answers the snapshot the test sets."""
    holder = {"snap": snap()}
    monkeypatch.setattr(policy_store, "snapshot", lambda db, tenant_id, at=None: holder["snap"])
    return holder


# ------------------------------------------------------------------------------------------------ the tier

def test_with_no_lane_file_every_proposal_is_tier_3(monkeypatch, stored):
    monkeypatch.setattr(lane_registry, "_registry", build([], {}))
    stored["snap"] = snap(definitions=lane_registry.registry(), lanes={})
    for action in (ACTION, SimpleNamespace(name="document.post_bill", effect_class="ledger"),
                   SimpleNamespace(name="bank.confirm_match", effect_class="status")):
        decision = policy_store.evaluate(FakeDB(), TENANT, action, {"readers": READERS}, registry=_registry())
        assert (decision.tier, decision.lane, decision.reasons) == ("tier3", None, (policy.NO_LANE,)), action.name


def test_a_proposal_that_passes_every_fact_gets_the_lanes_tier(stored):
    decision = policy_store.evaluate(FakeDB(), TENANT, ACTION, {"readers": READERS}, registry=_registry())
    assert (decision.tier, decision.lane) == ("tier1", "memo.test_only")
    assert decision.reasons == ("passed:lane_on", "passed:under_limit", "passed:memo_ready", "passed:model_unchanged")
    assert decision.policy == {"id": "policy-row", "version": 2} and decision.lane_owner_id == OWNER


def test_a_proposal_that_fails_a_fact_is_tier_3_with_the_reason(stored):
    decision = policy_store.evaluate(FakeDB(), TENANT, ACTION, {"readers": READERS}, registry=_registry(ready=False))
    assert (decision.tier, decision.lane) == ("tier3", None)
    assert decision.reasons == ("lane:memo.test_only", "passed:lane_on", "passed:under_limit", "failed:memo_ready",
                                "passed:model_unchanged")


def test_a_policy_that_cannot_be_read_is_tier_3(monkeypatch):
    def broken(db, tenant_id, at=None):
        raise RuntimeError("synthetic: the policy table cannot be read")
    monkeypatch.setattr(policy_store, "snapshot", broken)
    decision = policy_store.evaluate(FakeDB(), TENANT, ACTION, {}, registry=_registry())
    assert (decision.tier, decision.reasons) == ("tier3", (policy.POLICY_UNAVAILABLE,))


def test_the_policy_reads_the_stored_arguments_and_the_agents_own_key():
    agent = {"role": "agent", "agent_key": "bills", "tenant_id": TENANT}
    person = {"role": "accountant", "tenant_id": TENANT}
    arguments = {"documentId": "d1", "agent_key": "bank", "amount": "1.00"}
    assert runner.policy_inputs(agent, arguments) == {"documentId": "d1", "amount": "1.00", "agent_key": "bills"}
    assert runner.policy_inputs(person, arguments) == {"documentId": "d1", "amount": "1.00"}
    import inspect
    assert "facts" not in inspect.signature(runner.propose).parameters  # a caller cannot pass a fact in


# ------------------------------------------------------------------------------------------------ the readers

def test_model_unchanged_passes_while_the_readers_stay_and_fails_after_one_changes(stored):
    same = policy_store.evaluate(FakeDB(), TENANT, ACTION, {"readers": READERS}, registry=_registry())
    changed = policy_store.evaluate(FakeDB(), TENANT, ACTION, {"readers": ["lite-structure/0.2"]},
                                    registry=_registry())
    assert same.tier == "tier1" and "passed:model_unchanged" in same.reasons
    assert changed.tier == "tier3" and "failed:model_unchanged" in changed.reasons


@pytest.mark.parametrize("readers, expected", [
    (READERS, READERS),
    (None, None),  # a lane confirmed before AG-38 records no readers, so the fact fails
    ([], None),
    (["", "x"], None),
])
def test_the_confirmed_readers_are_the_lanes_own(readers, expected):
    assert policy_store.confirmed_readers(snap(lanes={"memo.test_only": _live(readers)}), "memo.draft") == expected


def test_a_lane_that_is_off_gives_no_readers():
    off = snap(lanes={"memo.test_only": {"mode": "off", "readers": READERS}})
    assert policy_store.confirmed_readers(off, "memo.draft") is None
    assert "confirmedModels" not in policy_store._facts_snapshot(off, "memo.draft")["settings"]


def test_a_lane_in_shadow_gives_its_readers_while_no_lane_of_the_action_is_live():
    """AG-26: without them ``model_unchanged`` fails too, and the lane never collects evidence."""
    shadow = snap(lanes={"memo.test_only": {"mode": "shadow", "readers": READERS}})
    assert policy_store.confirmed_readers(shadow, "memo.draft") == READERS
    none_stored = snap(lanes={"memo.test_only": {"mode": "shadow", "readers": None}})
    assert policy_store.confirmed_readers(none_stored, "memo.draft") is None


TWO = build([Lane("memo.a", "memo.draft", "tier1", facts=("memo_ready",)),
             Lane("memo.b", "memo.draft", "tier1", facts=("memo_ready",))], {"memo.draft": "draft"})


@pytest.mark.parametrize("live", [{}, {"ownerActive": False}, {"confirmed": None}], ids=["on", "owner left", "unconfirmed"])
def test_shadow_readers_are_not_used_beside_a_live_lane(live):
    lanes = {"memo.a": {"mode": "live", "readers": ["r1"], **live}, "memo.b": {"mode": "shadow", "readers": ["r1", "r2"]}}
    assert policy_store.confirmed_readers(snap(definitions=TWO, lanes=lanes), "memo.draft") == ["r1"]
    lanes["memo.a"]["readers"] = None  # the live lane names none: the shadow lane's do not stand in for them
    assert policy_store.confirmed_readers(snap(definitions=TWO, lanes=lanes), "memo.draft") is None


def test_two_lanes_in_shadow_pass_only_the_readers_both_have():
    lanes = {"memo.a": {"mode": "shadow", "readers": ["r1", "r2"]}, "memo.b": {"mode": "shadow", "readers": ["r2"]}}
    assert policy_store.confirmed_readers(snap(definitions=TWO, lanes=lanes), "memo.draft") == ["r2"]


@pytest.mark.parametrize("readers", [READERS, ["another/9"], None])
def test_a_lane_in_shadow_never_gives_an_automatic_tier(stored, monkeypatch, readers):
    monkeypatch.setattr(policy_store, "snapshot", lambda *_args, **_kwargs: snap(
        lanes={"memo.test_only": {"mode": "shadow", "readers": readers}}))
    found = policy_store.evaluate(FakeDB(), TENANT, ACTION, {"readers": READERS}, registry=_registry())
    assert (found.tier, found.lane) == ("tier3", None)
    assert ("shadow:memo.test_only" in found.reasons) is (readers == READERS)


def test_two_live_lanes_of_one_action_pass_only_the_readers_both_were_confirmed_with():
    two = build([Lane("memo.a", "memo.draft", "tier1", facts=("memo_ready",)),
                 Lane("memo.b", "memo.draft", "tier1", facts=("memo_ready",))], {"memo.draft": "draft"})
    lanes = {"memo.a": {"mode": "live", "readers": ["r1", "r2"]}, "memo.b": {"mode": "live", "readers": ["r2", "r3"]}}
    assert policy_store.confirmed_readers(snap(definitions=two, lanes=lanes), "memo.draft") == ["r2"]


def test_the_readers_in_use_are_the_companys_recent_non_manual_fields():
    db = FakeDB(rows=[{"reader": "lite-structure/0.1"}, {"reader": None}, {"reader": "gpt-x"}])
    assert policy_store.readers_in_use(db, TENANT) == ["gpt-x", "lite-structure/0.1"]
    sql, params = db.statements[0]
    assert "d.tenant_id=%s" in sql and "MANUAL_CORRECTION" in sql and "e.is_current" in sql
    assert params == (TENANT, policy_store.READERS_DAYS)


# ------------------------------------------------------------------------------------------------ the plan hash

def _action(plan):
    return SimpleNamespace(name="memo.draft", plan=plan)


def test_the_record_is_locked_before_the_plan_is_checked():
    db, seen = FakeDB(), []

    def plan(db_, actor, args):
        seen.append(len(db_.statements))
        return {}, "h1"
    runner.check_plan(db, {"tenant_id": TENANT}, {"subject_type": "document", "subject_id": "d1"}, _action(plan),
                      None, "h1")
    assert seen == [1]
    assert db.statements[0] == (" ".join(runner.SUBJECT_LOCKS["document"].split()), ("d1", TENANT))
    assert db.statements[0][0].endswith("FOR UPDATE")


def test_a_bank_match_locks_its_bank_line_as_the_match_route_does():
    assert runner.SUBJECT_LOCKS["reconciliation_candidate"].rstrip().endswith("FOR UPDATE OF b")
    assert set(runner.SUBJECT_LOCKS) >= {"document", "reconciliation_candidate", "bank_transaction",
                                         "inbound_message", "journal"}
    assert all("tenant_id=%s" in sql for sql in runner.SUBJECT_LOCKS.values())


@pytest.mark.parametrize("stored_hash", ["h0", None, ""])
def test_a_plan_hash_that_differs_refuses_the_run(stored_hash):
    row = {"subject_type": "document", "subject_id": "d1"}
    with pytest.raises(runner.RunnerRefusal) as refused:
        runner.check_plan(FakeDB(), {"tenant_id": TENANT}, row, _action(lambda *a: ({}, "h1")), None, stored_hash)
    assert (refused.value.code, refused.value.why) == ("AGENT_ACTION_PLAN_CHANGED", "plan_hash_differs")


def test_a_record_of_another_company_is_not_found():
    row = {"subject_type": "document", "subject_id": "d1"}
    with pytest.raises(runner.RunnerRefusal) as refused:
        runner.check_plan(FakeDB(rows=[]), {"tenant_id": TENANT}, row, _action(lambda *a: ({}, "h1")), None, "h1")
    assert refused.value.why == "subject_not_found"


def test_a_subject_with_no_table_is_locked_by_name():
    db = FakeDB()
    runner.lock_subject(db, {"tenant_id": TENANT}, {"subject_type": "note", "subject_id": "n1"})
    assert db.statements == [("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                              (f"agent_subject:{TENANT}:note:n1",))]


# ------------------------------------------------------------------------------------------------ the stops

@pytest.mark.parametrize("changes, reasons", [
    ({}, ()),
    ({"stops": {"company": True}}, (policy.STOP_COMPANY,)),
    ({"stops": {"agents": frozenset({"bills"})}}, (policy.STOP_AGENT,)),
    ({"stops": {"agents": frozenset({"bank"})}}, ()),
    ({"stops": {"lanes": frozenset({"memo.test_only"})}}, ("stop:lane_paused",)),
    ({"lanes": {"memo.test_only": {"mode": "off"}}}, ("stop:lane_off",)),
    ({"lanes": {"memo.test_only": {"mode": "shadow"}}}, ("stop:lane_shadow",)),
    ({"lanes": {"memo.test_only": _live(ownerActive=False)}}, ("stop:lane_owner_left",)),
    ({"batch": {"overdue": True}}, (policy.STOP_BATCH_OVERDUE,)),
    ({"definitions": build([], {})}, (policy_store.STOP_LANE_UNKNOWN,)),
])
def test_an_action_decided_before_a_stop_does_not_run_after_it(stored, changes, reasons):
    stored["snap"] = snap(**changes)
    db = FakeDB()
    assert policy_store.stopped(db, TENANT, agent_key="bills", lane="memo.test_only") == reasons
    shared = "SELECT pg_advisory_xact_lock_shared(hashtextextended(%s, 0))"
    assert db.statements[:2] == [(shared, (policy_store.HOLD_LOCK,)), (shared, (policy_store.STOP_LOCK + TENANT,))]


def test_stops_that_cannot_be_read_stop_everything(monkeypatch):
    def broken(db, tenant_id, at=None):
        raise RuntimeError("synthetic")
    monkeypatch.setattr(policy_store, "snapshot", broken)
    assert policy_store.stopped(FakeDB(), TENANT, agent_key="bills", lane="x") == (policy.POLICY_UNAVAILABLE,)


def test_the_agent_run_is_refused_while_stopped(monkeypatch):
    row = {"id": "a1", "tenant_id": TENANT, "tier": "tier1", "policy_id": "p", "lane": "memo.x", "mode": "live",
           "effect_class": "draft", "actor_id": "agent-1", "agent_key": "bills", "action": "memo.draft"}
    monkeypatch.setattr(runner, "load", lambda db, tenant_id, action_id: (dict(row), []))
    calls = []
    monkeypatch.setattr(policy_store, "stopped", lambda db, tenant_id, **kw: calls.append(kw) or ("stop:company",))
    monkeypatch.setattr(runner, "_execute", lambda *a: pytest.fail("a stopped action must not run"))
    registry = SimpleNamespace(action=lambda name: object())
    agent = {"id": "agent-1", "role": "agent", "agent_key": "bills", "tenant_id": TENANT}
    with pytest.raises(runner.RunnerRefusal) as refused:
        runner.execute_as_agent(FakeDB(), agent, "a1", registry=registry)
    assert (refused.value.code, refused.value.why) == ("AGENT_ACTION_STOPPED", "stop:company")
    assert calls == [{"agent_key": "bills", "lane": "memo.x"}]


# ------------------------------------------------------------------------------------------------ the worker

def test_the_agent_worker_stops_when_the_api_stops(monkeypatch):
    import main
    from services.queue import inline
    monkeypatch.setattr(main, "check_schema_compatibility", lambda: None)
    monkeypatch.setattr(main, "log_statement_timeout", lambda: None)
    monkeypatch.setattr(main, "warm_ocr_on_start", lambda: None)
    monkeypatch.setattr(inline, "start_supervisor", lambda: None)
    monkeypatch.setattr(inline, "stop_supervisor", lambda: None)
    monkeypatch.delenv("QUEUE_BACKEND", raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    drained = threading.Event()
    monkeypatch.setattr(dispatcher, "drain", lambda handlers: drained.set())
    monkeypatch.setattr(dispatcher, "handlers", dict)

    async def serve():
        async with main.lifespan(main.app):
            dispatcher._ensure_worker()  # what a supervisor tick does
            assert drained.wait(5)
            worker = dispatcher._worker
            assert worker is not None and worker.is_alive()
        return worker
    worker = asyncio.run(serve())
    assert not worker.is_alive() and dispatcher._worker is None
    assert not dispatcher._stop.is_set()  # a later start works again
    try:
        dispatcher._ensure_worker()  # a supervisor tick that outlived the shutdown's wait
        assert dispatcher._worker is None  # starts no worker in an API that has stopped
        assert asyncio.run(serve()) is not worker  # until the API starts again
    finally:
        dispatcher.start()  # for the tests after this one
