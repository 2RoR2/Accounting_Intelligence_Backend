"""SPK-04's back-test against the production arithmetic (FC-01's first measure).

The spike's ledger, origins and miss are used as they are; both lines come from ``services/forecast``. The figures
must equal the ones the spike recorded for N11's rule (docs/spikes/SPK-04.md). A generated ledger proves the code,
not the claim: the spike's on-time measure fails on most seeds, which is why the expected line is hidden by default.
"""
import json
from decimal import Decimal
from pathlib import Path

from evaluation.spikes.spk04_forecast import backtest, ledger
from services.forecast import engine, habits
from services.forecast.rows import IN, LedgerItem

RECORDED = Path(__file__).resolve().parents[3] / "evaluation/spikes/spk04_forecast/results/backtest.json"
SEGMENTS = ("all", "on_time", "late_20", "erratic", "new")


def _replay(book):
    tallies = {}
    invoices = book.invoices
    for origin in backtest.mondays(min(i.issued_on for i in invoices), max(i.issued_on for i in invoices)):
        settled, open_invoices = backtest.cut(invoices, origin)
        learned = {IN: habits.learn(settled)}
        for segment in SEGMENTS:
            chosen = [i for i in open_invoices if segment == "all" or book.habit_of(i.customer_id) == segment]
            rows = engine.place([LedgerItem(str(n), "typed", IN, i.customer_id, i.customer_id, None, i.issued_on,
                                            i.due_on, Decimal(i.amount_cents), None) for n, i in enumerate(chosen)], learned)
            actual = backtest.actual_line(chosen, origin)
            for name, field in (("committed", "due_on"), ("expected", "expected_on")):
                line = [int(b["moneyIn"]) for b in engine.build_line(rows, origin, Decimal(0), field)["buckets"]]
                for weeks in backtest.HORIZONS:
                    tallies.setdefault((segment, f"{weeks}w", name), backtest.Tally()).add(line, actual, range(weeks))
    return {key: tally.figures() for key, tally in tallies.items()}


def test_the_production_lines_reproduce_the_spikes_back_test():
    figures = _replay(ledger.generate(404))
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))["rules"]["N11"]["miss"]
    for (segment, horizon, line), found in figures.items():
        assert found == recorded[segment][horizon][line], (segment, horizon, line)
    committed, expected = (figures[("all", "4w", line)]["miss"] for line in ("committed", "expected"))
    assert expected <= 0.8 * committed  # at least 20% smaller at four weeks
    assert figures[("on_time", "4w", "expected")]["miss"] <= figures[("on_time", "4w", "committed")]["miss"]
