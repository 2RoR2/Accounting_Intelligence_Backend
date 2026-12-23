"""AG-32: the workload report's pure parts (docs/specs/AG-32.md). No database; synthetic data only."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from services.agents import dispatcher
from services.agents.jobs import workload

NOON = datetime(2026, 10, 5, 4, tzinfo=UTC)


def later(seconds: float) -> datetime:
    return NOON + timedelta(seconds=seconds)


def item(steps: int, *, completed=True, lane=None, kind="scanned bill", reviewed=False) -> dict:
    return {"type": kind, "completed": completed, "steps": steps, "lane": lane, "reviewed": reviewed}


# ------------------------------------------------------------------------------------------------ one decision

def test_rows_written_by_one_request_are_one_step():
    # Approve-and-post writes three audit rows in one transaction: one person, one item, one time.
    assert workload.decisions([NOON, NOON, NOON], []) == 1


def test_two_requests_are_two_steps():
    assert workload.decisions([NOON, later(1)], []) == 2


def test_an_approval_in_the_agent_log_is_not_counted_again_beside_its_own_audit_rows():
    assert workload.decisions([NOON], [later(0.2), later(0.3)]) == 1


def test_a_rejection_that_wrote_no_audit_row_is_one_step():
    assert workload.decisions([], [NOON]) == 1
    assert workload.decisions([NOON], [later(3600)]) == 2


# ------------------------------------------------------------------------------------------------ figures

def test_three_items_with_0_1_and_2_steps():
    group = workload.figures([item(0), item(1), item(2)])
    assert group["items"] == 3 and group["completed"] == 3 and group["unfinished"] == 0
    assert group["stepsPerItem"] == {"steps": 3, "items": 3, "mean": 1.0, "median": 1.0}
    assert group["touchless"] == {"count": 1, "of": 3, "share": 0.3333}
    assert group["oneTouch"] == {"count": 2, "of": 3, "share": 0.6667}


def test_rates_count_finished_items_only_and_all_items_keep_the_baseline_figure():
    group = workload.figures([item(0, completed=False), item(4, completed=False), item(2)])
    assert group["completed"] == 1 and group["unfinished"] == 2
    assert group["touchless"] == {"count": 0, "of": 1, "share": 0.0}
    assert group["allItems"] == {"steps": 6, "items": 3, "mean": 2.0}


def test_no_denominator_means_no_rate():
    group = workload.figures([item(0, completed=False)])
    assert group["touchless"] == {"count": 0, "of": 0, "share": None}
    assert group["oneTouch"]["share"] is None
    assert group["stepsPerItem"] == {"steps": 0, "items": 0, "mean": None, "median": None}


def test_with_no_agent_work_the_report_says_none_and_lists_no_lane():
    report = workload.summarise([item(1), item(2, kind="bank line")])
    assert report["agentWork"] == "none" and report["lanes"] == []
    assert [row["type"] for row in report["types"]] == ["bank line", "scanned bill"]
    assert report["noLane"]["items"] == 2


def test_lanes_are_counted_apart_from_the_items_no_lane_ran():
    report = workload.summarise([item(0, lane="bill.known_supplier"), item(3, lane="bill.known_supplier"),
                                 item(2), item(0, lane="bank.match.unique", kind="bank line", completed=False,
                                               reviewed=True)])
    assert report["agentWork"] == "present"
    lanes = {row["lane"]: row for row in report["lanes"]}
    assert lanes["bill.known_supplier"]["touchless"] == {"count": 1, "of": 2, "share": 0.5}
    assert lanes["bank.match.unique"]["touchless"]["share"] is None
    assert report["noLane"]["items"] == 1 and report["reviewedInBatch"] == 1


def test_an_empty_company():
    report = workload.summarise([])
    assert report["types"] == [] and report["lanes"] == [] and report["agentWork"] == "none"
    assert report["overall"]["touchless"]["share"] is None


# ------------------------------------------------------------------------------------------------ the job

def test_the_job_is_found_as_a_daily_controls_job():
    handler = dispatcher.discover()["workload.report"]
    assert handler.agent == "controls" and handler.every == timedelta(days=1)


def test_the_job_does_nothing_with_agents_off(monkeypatch):
    monkeypatch.delenv("AGENTS", raising=False)
    monkeypatch.setattr(workload, "_connect", lambda: (_ for _ in ()).throw(AssertionError("connected")))
    assert workload.run({"tenant_id": "x"}) == {"saved": False, "skipped": "agents_off"}


def test_the_report_date_is_the_company_day():
    # 16:00 UTC is midnight in Kuala Lumpur.
    assert workload.company_day(datetime(2026, 10, 5, 15, 59, tzinfo=UTC), "Asia/Kuala_Lumpur") == date(2026, 10, 5)
    assert workload.company_day(datetime(2026, 10, 5, 16, 0, tzinfo=UTC), "Asia/Kuala_Lumpur") == date(2026, 10, 6)
