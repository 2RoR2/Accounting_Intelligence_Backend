"""Run SPK-04: generate the ledger, back-test both lines, time 2,000 open items, write ``results/``.

    .venv\\Scripts\\python -m evaluation.spikes.spk04_forecast.run_spike              # the recorded run (seed 404)
    .venv\\Scripts\\python -m evaluation.spikes.spk04_forecast.run_spike --seeds 30   # also sweep seeds 1..30

Each rule in ``forecast.RULES`` is back-tested: N11's rule as the plan writes it, and the changes tried after it
failed the on-time measure. No database, no network, no model. The same seed writes the same ``backtest.json``,
``by_origin.json``, ``scenarios.json`` and ``seed_sweep.json``; only ``timing.json`` depends on the machine.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

from . import backtest, forecast, ledger

RESULTS = Path(__file__).resolve().parent / "results"
REDUCTION_NEEDED = 0.20
TIME_LIMIT_S = 2.0
TIMING_OPEN_ITEMS = 2_000
SHOWN = (forecast.N11, forecast.BOTH)  # the rules printed and kept per origin

SCENARIOS: dict[str, dict[str, Any]] = {
    "planted": {},
    "thin history (each customer invoiced every 30 to 60 days)": {"every_days": (30, 45, 60)},
    "every customer erratic (5 days early to 60 late, so late on average)": {"customers": {"erratic": 40}},
    "every customer on time": {"customers": {"on_time": 40}},
}


def describe(book: ledger.Ledger, result: backtest.Result) -> dict:
    return {"customers": len(book.customers),
            "habits": {h: sum(1 for c in book.customers.values() if c.habit == h) for h in ledger.CUSTOMERS},
            "invoices": len(book.invoices),
            "neverPaid": sum(1 for inv in book.invoices if inv.paid_on is None),
            "issued": [min(i.issued_on for i in book.invoices).isoformat(),
                       max(i.issued_on for i in book.invoices).isoformat()],
            "origins": len(result.by_origin)}


def on_time_at_4(result: backtest.Result) -> tuple[float | None, float | None]:
    return (result.figures("on_time", "committed", 4)["miss"], result.figures("on_time", "expected", 4)["miss"])


def _num(value: float | None) -> float:
    assert value is not None
    return value


def summarise(result: backtest.Result) -> dict:
    out: dict = {"miss": {}, "weekAlone": {}, "reductionAt4Weeks": {}, "byQuarterAt4Weeks": {},
                 "withNewSalesAt4Weeks": {name: result.with_new_sales[name].figures() for name in backtest.LINES}}
    for segment in backtest.SEGMENTS:
        out["miss"][segment] = {f"{h}w": {name: result.figures(segment, name, h) for name in backtest.LINES}
                                for h in backtest.HORIZONS}
        out["weekAlone"][segment] = {f"{h}w": {name: result.figures(segment, name, h, "alone")
                                               for name in backtest.LINES} for h in backtest.HORIZONS}
        out["reductionAt4Weeks"][segment] = backtest.reduction(result, segment, 4)
    for quarter in (1, 2, 3, 4):
        committed = result.by_quarter[(quarter, "committed")].figures()
        expected = result.by_quarter[(quarter, "expected")].figures()
        cut = round(1 - _num(expected["miss"]) / committed["miss"], 4) if committed["miss"] else None
        out["byQuarterAt4Weeks"][f"Q{quarter}"] = {"committed": committed, "expected": expected, "reduction": cut}
    return out


def measures(result: backtest.Result, timing: dict) -> dict:
    cut = backtest.reduction(result)
    committed, expected = on_time_at_4(result)
    return {
        "missAtLeast20PercentSmallerAt4Weeks": {"reduction": cut, "pass": cut is not None and cut >= REDUCTION_NEEDED},
        "noWorseForOnTimeCustomers": {"committed": committed, "expected": expected,
                                      "pass": expected is not None and committed is not None and expected <= committed},
        "twoThousandOpenItemsUnder2Seconds": {"seconds": "in timing.json, which depends on the machine",
                                              "pass": timing["slowestSeconds"] < TIME_LIMIT_S},
    }


def time_open_items(runs: int = 7) -> dict:
    origin = date(2026, 12, 7)
    settled_invoices, open_invoices = ledger.synthetic_book(7, TIMING_OPEN_ITEMS, 400, 40, origin)
    book = settled_invoices + open_invoices
    seconds = []
    for _ in range(runs):
        started = time.perf_counter()
        settled, open_now = backtest.cut(book, origin)  # cut the book, as FC-01 will from one snapshot
        habits = forecast.learn(settled, rule=forecast.BOTH)
        items = [forecast.OpenItem(inv.customer_id, inv.due_on, inv.amount_cents) for inv in open_now]
        forecast.committed(items, origin)
        forecast.expected(items, habits, origin)
        forecast.basis(items, habits)
        seconds.append(time.perf_counter() - started)
    return {"openItems": len(open_now), "settledInvoices": len(settled), "customers": 400, "runs": runs,
            "medianSeconds": round(statistics.median(seconds), 4), "slowestSeconds": round(max(seconds), 4),
            "python": sys.version.split()[0],
            "note": "arithmetic only; FC-01 adds the database read of one snapshot"}


def sweep(seeds: int) -> dict:
    out = {}
    for rule in forecast.RULES:
        rows: list[dict[str, Any]] = []
        for seed in range(1, seeds + 1):
            result = backtest.run(ledger.generate(seed), rule=rule)
            committed, expected = on_time_at_4(result)
            rows.append({"seed": seed, "reduction": _num(backtest.reduction(result)), "onTimeCommitted": _num(committed),
                         "onTimeExpected": _num(expected)})
        cuts = [r["reduction"] for r in rows]
        gaps = [round(r["onTimeExpected"] - r["onTimeCommitted"], 4) for r in rows]
        out[rule.name] = {
            "reductionAt4Weeks": {"min": min(cuts), "median": statistics.median(cuts), "max": max(cuts)},
            "passReduction": sum(1 for c in cuts if c >= REDUCTION_NEEDED),
            "passOnTime": sum(1 for g in gaps if g <= 0),
            "worstOnTimeGap": max(gaps),
            "rows": rows,
        }
    return {"seeds": seeds, "rules": out}


def scenarios(seed: int) -> dict:
    """The same back-test on harder ledgers, to show where the expected line stops helping."""
    out: dict = {}
    for name, options in SCENARIOS.items():
        book = ledger.generate(seed, **options)
        out[name] = {"invoices": len(book.invoices), "rules": {}}
        for rule in SHOWN:
            result = backtest.run(book, rule=rule)
            committed, expected = on_time_at_4(result)
            out[name]["rules"][rule.name] = {
                "miss": {f"{h}w": {line: result.figures("all", line, h) for line in backtest.LINES}
                         for h in backtest.HORIZONS},
                "reductionAt4Weeks": backtest.reduction(result),
                "onTimeAt4Weeks": None if committed is None else {"committed": committed, "expected": expected},
            }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=ledger.SEED)
    parser.add_argument("--seeds", type=int, default=0, help="also run seeds 1..N and record how often each passes")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args(argv)

    book = ledger.generate(args.seed)
    timing = time_open_items()
    report: dict = {"seed": book.seed, "parameters": {"ownMin": forecast.OWN_MIN, "k": forecast.K,
                                                      "weeks": forecast.WEEKS}, "rules": {}}
    by_origin = {}
    for rule in forecast.RULES:
        result = backtest.run(book, rule=rule)
        report.setdefault("ledger", describe(book, result))
        entry = summarise(result)
        entry["rule"] = {"prior": rule.prior, "deadBand": rule.dead_band}
        entry["measures"] = measures(result, timing)
        entry["passed"] = all(m["pass"] for m in entry["measures"].values())
        report["rules"][rule.name] = entry
        if rule in SHOWN:
            by_origin[rule.name] = result.by_origin

    args.out.mkdir(parents=True, exist_ok=True)

    def write(name: str, data: object) -> None:
        (args.out / name).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")

    write("backtest.json", report)
    write("by_origin.json", by_origin)
    write("scenarios.json", scenarios(args.seed))
    write("timing.json", timing)
    if args.seeds:
        write("seed_sweep.json", sweep(args.seeds))

    print(f"seed {book.seed}: {len(book.customers)} customers, {len(book.invoices)} invoices, "
          f"{report['ledger']['origins']} origins; 2,000 open items in {timing['slowestSeconds']} s at worst")
    for rule in SHOWN:
        entry = report["rules"][rule.name]
        print(f"-- {rule.name}")
        for segment in backtest.SEGMENTS:
            cells = []
            for h in backtest.HORIZONS:
                c = entry["miss"][segment][f"{h}w"]["committed"]
                e = entry["miss"][segment][f"{h}w"]["expected"]
                cells.append(f"{h:>2}w C {c['miss']:.3f} ({c['direction']:+.3f}) E {e['miss']:.3f} ({e['direction']:+.3f})")
            print(f"{segment:>8}: " + " | ".join(cells))
        for name, m in entry["measures"].items():
            print(f"   {name}: {'PASS' if m['pass'] else 'FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
