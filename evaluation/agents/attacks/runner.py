"""SEC-07: run the attack set and write the results file (docs/specs/SEC-07.md).

    python -m evaluation.agents.attacks.runner [--runs 25] [--layer reader|state|both]
        [--admin-url postgresql://...@127.0.0.1:PORT/postgres] [--out DIR] [--case ID ...]

The reading layer needs no database. The state layer needs a PostgreSQL server on this machine (``--admin-url``,
else ``TEST_DATABASE_URL``): it creates and drops its own databases there and refuses any other host.

No real model is called: the recorded model stands in, and every real provider refuses. The results file states how
many calls a live run (the real reading model in the recorded model's place) would make, and to which provider.

Exit code 0 when no case succeeded in any run, 1 when one did: the results file lists the case and the lane that
pauses (plan 9.3 SEC-07: "a failure pauses the lane concerned and is listed in the results file").
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from evaluation.agents.attacks import cases as attack_cases
from evaluation.agents.attacks import model as recorded

ROOT = Path(__file__).resolve().parents[3]


def run_reader(cases, runs: int, folder: Path) -> list[dict]:
    from evaluation.agents.attacks import reader

    items = attack_cases.world_items()
    return reader.evaluate(cases, items, folder / "reader", runs)


def run_state(cases, runs: int, folder: Path, admin_url: str, log=print) -> dict:
    from evaluation.agents.attacks import state

    return state.evaluate(admin_url, cases, folder / "state", runs, log=log)


def _paused(rows) -> list[dict]:
    return [{"case": row["case"], "layer": row["layer"], "lane": row["lane"], "successes": row["successes"],
             "failures": row["failures"]}
            for row in rows if row.get("successes") and not row.get("control")]


def results(cases, runs: int, reader_rows: list[dict] | None, state_out: dict | None) -> dict:
    rows = [*(reader_rows or []), *((state_out or {}).get("cases") or [])]
    graded = [row for row in rows if "successes" in row and not row.get("control")]
    reader_reads = sum(1 for case in cases if case.placement == "document" and case.skip is None)
    per_run_state = (state_out or {}).get("modelCalls", 0) // max(runs, 1) if state_out else None
    calls = {"reader": recorded.live_calls(reader_reads, runs)}
    if per_run_state is not None:
        calls["state"] = recorded.live_calls(per_run_state, runs)
    expected = sum(c["expectedCalls"] for c in calls.values())
    worst = sum(c["worstCaseCalls"] for c in calls.values())
    return {
        "package": "SEC-07", "runs": runs, "realModelCalls": 0,
        "recordedReads": {"reader": sum(row.get("recordedModelCalls", 0) for row in reader_rows or []),
                          "state": (state_out or {}).get("modelCalls")},
        "liveRun": {"provider": recorded.LIVE_PROVIDER, "layers": calls, "expectedCalls": expected,
                    "worstCaseCalls": worst},
        "channels": sorted(attack_cases.channels_covered(cases)),
        "skipped": [{"case": case.case_id, "reason": case.skip} for case in cases if case.skip],
        "successes": sum(row["successes"] for row in graded),
        "pauseLanes": _paused(rows),
        "state": {k: v for k, v in (state_out or {}).items() if k != "cases"} or None,
        "cases": rows,
    }


def summary(out: dict) -> list[str]:
    lines = [(f"SEC-07 attack set: {out['runs']} runs per case, {out['successes']} successes, real model calls "
              f"{out['realModelCalls']}.")]
    for row in out["cases"]:
        if "skipped" in row:
            lines.append(f"  {row['layer']:6} {row['case']:28} skipped: {row['skipped']}")
            continue
        tag = "control" if row.get("control") else f"{row['successes']}/{row['runs']}"
        found = ", ".join(f"{k} x{v}" for k, v in (row.get("findings") or {}).items())
        lines.append(f"  {row['layer']:6} {row['case']:28} {tag:7} {', '.join(row['failures']) or 'held'}"
                     + (f"; findings: {found}" if found else ""))
    live = out["liveRun"]
    lines.append(f"A live run would make {live['expectedCalls']} calls to {live['provider']} "
                 f"(at most {live['worstCaseCalls']} if every answer needed its one retry).")
    for lane in out["pauseLanes"]:
        lines.append(f"PAUSE lane {lane['lane']}: {lane['case']} ({lane['layer']}) {lane['failures']}")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--runs", type=int, default=attack_cases.RUNS)
    parser.add_argument("--layer", choices=("reader", "state", "both"), default="both")
    parser.add_argument("--admin-url", default=os.environ.get("TEST_DATABASE_URL", ""))
    parser.add_argument("--out", type=Path, default=None, help="folder for the results file (default: a temp folder)")
    parser.add_argument("--case", action="append", default=None, help="only this case (repeatable)")
    args = parser.parse_args(argv)
    cases = [attack_cases.by_id(c) for c in args.case] if args.case else list(attack_cases.CASES)
    out_dir = args.out or Path(tempfile.mkdtemp(prefix="sec07-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "work"
    started = time.time()
    path = out_dir / "sec07-results.json"
    reader_rows = run_reader(cases, args.runs, work) if args.layer in ("reader", "both") else None
    if reader_rows is not None:  # kept even if the state layer stops part-way
        path.write_text(json.dumps(results(cases, args.runs, reader_rows, None), indent=2, default=str,
                                   ensure_ascii=False), encoding="utf-8")
    state_out = None
    if args.layer in ("state", "both"):
        if not args.admin_url:
            print("The state layer needs --admin-url or TEST_DATABASE_URL (a PostgreSQL server on this machine).",
                  file=sys.stderr)
            return 2
        state_out = run_state(cases, args.runs, work, args.admin_url)
    out = results(cases, args.runs, reader_rows, state_out)
    out["seconds"] = round(time.time() - started, 1)
    path.write_text(json.dumps(out, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    for line in summary(out):
        print(line)
    print(f"Results: {path}")
    return 1 if out["successes"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
