"""AG-02: the opportunity report's pure parts (docs/specs/AG-02.md). No database; synthetic data only."""
from __future__ import annotations

import importlib.util
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("opportunity_report", ROOT / "scripts/agents/opportunity_report.py")
report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report)


# ------------------------------------------------------------------------------------------------ helpers

def test_a_figure_keeps_its_count_and_denominator():
    assert report.figure(22, 131) == {"count": 22, "of": 131, "share": 0.1679}
    assert report.show(report.figure(22, 131)) == "22 / 131 (16.8%)"
    assert report.figure(0, 0) == {"count": 0, "of": 0, "share": None}
    assert report.show(report.figure(0, 0)) == "0 / 0 (n/a)"


@pytest.mark.parametrize("url", [
    "postgresql://postgres@127.0.0.1:5433/accounting_test",
    "postgresql://postgres@localhost/demo",
    "postgresql://postgres@[::1]:5432/demo",
])
def test_a_database_on_this_machine_is_local(url):
    assert report.is_loopback_url(url, environ={})


@pytest.mark.parametrize("url,environ", [
    ("postgresql://operator@shared.example/demo", {}),
    ("postgresql://operator@db.hosted.example/demo?sslmode=require", {}),
    ("postgresql://operator@shared.example/demo?host=localhost", {}),
    ("postgresql://operator@127.0.0.1/demo?hostaddr=192.0.2.1", {}),
    ("postgresql://operator@localhost/demo", {"PGHOSTADDR": "192.0.2.1"}),
    ("postgresql://operator@localhost/demo?service=elsewhere", {}),
    ("postgresql:///demo", {}),
    ("postgresql:///demo", {"PGHOST": "shared.example"}),
])
def test_a_database_elsewhere_is_not_local(url, environ):
    assert not report.is_loopback_url(url, environ=environ)
    assert report.remote_reason(url, environ)


def test_a_database_elsewhere_is_refused_before_any_connection(monkeypatch):
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    with pytest.raises(report.RefusedError, match="Jonathan's approval") as refused:
        report.open_read_only("postgresql://operator:pw-not-real@shared.example/demo")
    assert "pw-not-real" not in str(refused.value)
    with pytest.raises(report.RefusedError):
        report.open_read_only("")


def test_the_command_refuses_a_shared_database_and_exits_2(monkeypatch, capsys):
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    code = report.main(["--database-url", "postgresql://operator@shared.example/demo", "--no-known-answers"])
    assert code == 2
    assert "Refused" in capsys.readouterr().err


@pytest.mark.parametrize("description,kind", [
    ("SERVICE CHARGE", "charge"),
    ("IBG FEE", "charge"),
    ("Stamp duty", "charge"),
    ("INTEREST CREDIT", "interest"),
    ("Hibah", "interest"),
    ("Interest on fee waiver", "interest"),
    ("CHARGEBACK REVERSAL", None),
    ("Payment to Feeder Supplies", None),
    ("DIVIDEND", None),
    (None, None),
])
def test_charge_and_interest_are_whole_words(description, kind):
    assert report.charge_kind(description) == kind


@pytest.mark.parametrize("party,text,agree", [
    ("Delima Office Supplies Sdn. Bhd.", "IBG DELIMA OFFICE", True),
    ("Kenari Logistik Sdn Bhd", "KENARY LOGISTIK", True),
    ("Kenari Logistik Sdn Bhd", "TRANSFER SDN BHD", False),
    ("Kenari Logistik Sdn Bhd", "Mutiara Paper Trading", False),
    (None, "anything", False),
])
def test_names_agree_on_a_shared_name_word_or_a_close_name(party, text, agree):
    assert report.names_agree(party, text) is agree


def test_steps_summary_counts_items_with_and_without_steps():
    summary = report.steps_summary({"a": 4, "b": 0, "c": 2}, report.Counter(approve=2, submit=3))
    assert summary["items"] == 3 and summary["steps"] == 6 and summary["mean"] == 2.0 and summary["median"] == 2.0
    assert summary["with_steps"] == {"count": 2, "of": 3, "share": 0.6667}
    assert list(summary["by_action"]) == ["submit", "approve"]
    assert report.steps_summary({})["mean"] is None


# ------------------------------------------------------------------------------------------------ wider rule

def _record(record_id, amount, party, day, category="accounts_payable", due=None):
    return {"record_id": record_id, "total_amount": amount, "currency": "MYR", "category": category,
            "party": party, "dates": (day, due)}


def _line(transaction_id, amount, text, day, direction="money_out"):
    return {"transaction_id": transaction_id, "amount": Decimal(amount), "currency": "MYR",
            "direction": direction, "posted_date": day, "text": text}


def test_the_wider_rule_confirms_a_unique_amount_near_in_date_with_the_payee_name():
    records = [_record("bill-1", "450.00", "Delima Office Supplies", date(2026, 9, 1))]
    lines = [_line("line-1", "450.00", "IBG DELIMA OFFICE", date(2026, 9, 6))]
    assert report.wider_rule(records, lines) == {"line-1": {"bill-1"}}


def test_the_wider_rule_uses_the_due_date_too():
    records = [_record("bill-1", "450.00", "Delima Office", date(2026, 8, 1), due=date(2026, 8, 31))]
    lines = [_line("line-1", "450.00", "DELIMA OFFICE", date(2026, 9, 3))]
    assert report.wider_rule(records, lines) == {"line-1": {"bill-1"}}


@pytest.mark.parametrize("change", ["second record", "second line", "late", "other name", "wrong way",
                                    "other currency", "taken"])
def test_the_wider_rule_holds_back_when_any_condition_fails(change):
    records = [_record("bill-1", "450.00", "Delima Office Supplies", date(2026, 9, 1))]
    lines = [_line("line-1", "450.00", "IBG DELIMA OFFICE", date(2026, 9, 6))]
    taken = ()
    if change == "second record":
        records.append(_record("bill-2", "450.00", "Kenari Logistik", date(2026, 9, 2)))
    elif change == "second line":
        lines.append(_line("line-2", "450.00", "IBG KENARI", date(2026, 9, 7)))
    elif change == "late":
        lines[0]["posted_date"] = date(2026, 9, 1) + timedelta(days=report.MATCH_DAYS + 1)
    elif change == "other name":
        lines[0]["text"] = "IBG MUTIARA PAPER"
    elif change == "wrong way":
        lines[0]["direction"] = "money_in"
    elif change == "other currency":
        lines[0]["currency"] = "SGD"
    elif change == "taken":
        taken = {"bill-1"}
    assert report.wider_rule(records, lines, taken_records=taken) == {}


def test_the_wider_rule_leaves_a_line_the_reference_rule_took():
    records = [_record("bill-1", "450.00", "Delima Office", date(2026, 9, 1))]
    lines = [_line("line-1", "450.00", "DELIMA OFFICE", date(2026, 9, 2))]
    assert report.wider_rule(records, lines, taken_lines={"line-1"}) == {}


def test_scoring_counts_correct_complete_wrong_and_missed():
    lines = [{"transaction_id": key} for key in ("a", "b", "c", "d", "e")]
    truth = {"a": {"r1"}, "b": {"r2", "r3"}, "c": {"r4"}, "d": {"r5"}}
    proposals = {"a": {"r1"}, "b": {"r2"}, "c": {"r9"}, "e": {"r6"}}
    assert report.score(truth, lines, proposals) == {
        "bank_lines": 5, "lines_with_documents": 4, "confirmed": 4, "correct": 2, "complete": 1, "wrong": 2,
        "missed": 1}


# ------------------------------------------------------------------------------------------------ lane facts

def test_a_known_supplier_needs_three_earlier_approvals_of_other_bills():
    moment = datetime(2026, 9, 1, 9)
    approvals = [{"document_id": f"old-{n}", "supplier": "delima", "approved_at": moment + timedelta(days=n)}
                 for n in range(3)]
    approvals.append({"document_id": "old-0", "supplier": "delima", "approved_at": moment + timedelta(days=9)})
    bills = [{"id": "early", "supplier": "delima", "uploaded_at": moment + timedelta(days=2)},
             {"id": "late", "supplier": "delima", "uploaded_at": moment + timedelta(days=5)},
             {"id": "other", "supplier": "kenari", "uploaded_at": moment + timedelta(days=5)},
             {"id": "no name", "supplier": None, "uploaded_at": moment + timedelta(days=5)}]
    assert report.known_supplier_flags(bills, approvals) == {"early": False, "late": True, "other": False,
                                                            "no name": False}


def test_a_regular_monthly_bill_needs_each_of_three_months_and_the_band():
    def bill(key, month, amount, supplier="tnb"):
        return {"id": key, "supplier": supplier, "day": date(2026, month, 15), "amount": Decimal(amount)}

    history = [bill("jun", 6, "100"), bill("jul", 7, "104"), bill("aug", 8, "98")]
    flags = report.recurring_flags([*history, bill("sep", 9, "109"), bill("sep-high", 9, "111")])
    assert flags["sep"] is True and flags["sep-high"] is False and flags["aug"] is False
    gap = report.recurring_flags([bill("jun", 6, "100"), bill("aug", 8, "100"), bill("sep", 9, "100")])
    assert gap["sep"] is False


def test_the_daily_cap_counts_days_over_twenty_items():
    busy, quiet = date(2026, 9, 1), date(2026, 9, 2)
    items = [{"day": busy, "amount": Decimal(10)} for _ in range(report.DAILY_ITEM_CAP + 1)]
    items += [{"day": quiet, "amount": Decimal(10)}, {"day": None, "amount": Decimal(10)}]
    load = report.daily_load(items)
    assert load["busiest_day"] == "2026-09-01" and load["busiest_count"] == 21 and load["busiest_value"] == "210.00"
    assert load["days"] == 2 and load["days_over_item_cap"] == 1
    assert report.daily_load([])["busiest_day"] is None
    assert report.value_cap_days([{"day": busy, "amount": Decimal(5001)}])["days_over_value_cap"] == 1


def test_per_company_daily_loads_are_never_added_across_companies():
    day = date(2026, 9, 1)
    one = report.daily_load([{"day": day, "amount": Decimal(1)}] * 15)
    two = report.daily_load([{"day": day, "amount": Decimal(1)}] * 12)
    merged = report.merge_daily([one, two])
    assert merged["busiest_count"] == 15 and merged["days_over_item_cap"] == 0 and merged["items"] == 27


def test_printed_limits_keep_world_companies_apart():
    def bill(company, month, amount):
        return {"record_id": f"{company}-{month}", "total_amount": amount, "kind": "bill", "company": company,
                "party": "Tenaga Supply", "dates": (date(2026, month, 15),)}

    # The same supplier name in two companies is not one regular supplier.
    records = [bill("co1", 6, "100"), bill("co2", 7, "100"), bill("co1", 8, "100"), bill("co1", 9, "100")]
    limits = report.printed_limits(records, [])
    assert limits["recurring_in_band"]["count"] == 0
    assert limits["bills_under_amount_limit"] == {"count": 4, "of": 4, "share": 1.0}


# ------------------------------------------------------------------------------------------------ known answers

def test_the_reference_rule_on_the_packs_is_the_known_baseline():
    from services.admin.demo_company import PACK_ROOT, matcher_baseline, pack_folder

    answers = report.known_answers(worlds=())
    total = answers["packs_total"]["reference"]
    assert (total["lines_with_documents"], total["confirmed"], total["wrong"]) == (131, 22, 0)
    for key in report.PACKS:
        expected = matcher_baseline(pack_folder(key, PACK_ROOT))
        found = answers["packs"][key]["reference"]
        assert {name: found[name] for name in ("correct", "wrong", "missed")} == \
            {name: expected[name] for name in ("correct", "wrong", "missed")}
    wider, both = answers["packs_total"]["wider"], answers["packs_total"]["both"]
    assert wider["wrong"] == 0 and both["wrong"] == 0
    assert both["correct"] == total["correct"] + wider["correct"]
    knt = answers["knt"]
    assert knt["reference"]["wrong"] == 0 and knt["wider"]["wrong"] == 0


def test_the_reference_rule_on_the_uat_world_is_the_data04_matcher_report():
    from ai.synthetic.world.books import build_world
    from ai.synthetic.world.cases import build_cases, matcher_report

    expected = matcher_report(build_cases(build_world("uat")))
    found = report.known_answers(packs=(), knt=False, worlds=("uat",))["worlds"]["uat"]
    for code, rules in found["companies"].items():
        assert {k: rules["reference"][k] for k in ("correct", "wrong", "missed", "lines_with_documents")} == \
            {k: expected[code][k] for k in ("correct", "wrong", "missed", "lines_with_documents")}
    assert found["total"]["reference"]["confirmed"] == 67
    assert found["total"]["wider"]["wrong"] == 0


def test_the_markdown_shows_every_figure_with_its_denominator():
    answers = report.known_answers(packs=("trading",), knt=False, worlds=())
    text = report.markdown({"version": report.VERSION, "known_answers": answers})
    assert "| pack trading | reference | 12 | 12 | 0 |" in text
    assert "Bills at or under RM 1000 | 8 / 29 (27.6%)" in text
