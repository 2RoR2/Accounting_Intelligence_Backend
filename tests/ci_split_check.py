"""Fail unless the parts of a split run together ran every test of the suite exactly once (CI-SPLIT).

``python tests/ci_split_check.py FOLDER --parts 4`` reads every ``part-*.json`` under ``FOLDER``, as tests/ci_split.py
writes them. ``--durations-out PATH`` also writes the seconds per file of this run, to refresh tests/ci_durations.json.
Standard library only: the job that runs it installs nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path


def _some(nodes: Counter) -> str:
    return "\n  ".join(sorted(nodes)[:20])


def check(parts: list[dict], total: int) -> list[str]:
    """Return what is wrong with the parts' manifests; an empty list means every test ran exactly once."""
    indexes = sorted(part["index"] for part in parts)
    if indexes != list(range(1, total + 1)) or any(part["total"] != total for part in parts):
        return [f"PART_MISSING: expected parts 1 to {total}, found {indexes}"]
    suite = Counter(parts[0]["suite"])
    different = [part["index"] for part in parts if Counter(part["suite"]) != suite]
    if different:
        return [f"PARTS_DIFFER: part(s) {different} collected another suite than part {parts[0]['index']}"]
    if not suite:
        return ["NOTHING_COLLECTED: no part collected a test"]
    ran = Counter(node for part in parts for node in part["ran"])
    problems = []
    if ran - suite:
        problems.append(f"RUN_TWICE or unknown: {sum((ran - suite).values())} test(s):\n  {_some(ran - suite)}")
    if suite - ran:
        problems.append(f"NOT_RUN: {sum((suite - ran).values())} test(s):\n  {_some(suite - ran)}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--parts", type=int, required=True)
    parser.add_argument("--durations-out", type=Path)
    args = parser.parse_args(argv)
    parts = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(args.folder.rglob("part-*.json"))]
    problems = check(parts, args.parts) if parts else [f"PART_MISSING: no manifest under {args.folder}"]
    lines = [f"Part {part['index']}: {len(part['ran'])} tests, {sum(part['seconds'].values()) / 60:.1f} minutes in tests"
             for part in sorted(parts, key=lambda part: part["index"])]
    if not problems:
        lines.append(f"Every one of the {len(parts[0]['suite'])} tests ran exactly once.")
    print("\n".join(lines + problems))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("### Test parts\n\n" + "\n".join(f"- {line}" for line in lines) + "\n")
    if args.durations_out:
        seconds = {name: value for part in parts for name, value in part["seconds"].items()}
        args.durations_out.write_text(json.dumps(seconds, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
