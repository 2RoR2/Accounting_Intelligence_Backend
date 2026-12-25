"""Pipeline-only pytest plugin that runs one part of the suite (CI-SPLIT).

Loaded only by the pipeline, with ``-p tests.ci_split``. With ``--split-index=N --split-total=M`` every part collects the
whole suite, so imports and the known-failures checks are those of one unsplit run, and then keeps the test files that
fall to part N. A file is never divided, so its tests keep their order and share their fixtures.

Files are shared out by the seconds each took before (``--split-durations``, tests/ci_durations.json), longest first,
to the part with the least so far. A file that list does not name is weighed by its number of tests, so a new file is
taken in without editing anything.

``--split-manifest=PATH`` writes what the part saw (the whole suite), what it ran and the seconds per file.
``tests/ci_split_check.py`` reads the parts' manifests and fails unless every test of the suite ran exactly once.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import pytest


def assign(counts: dict[str, int], seconds: dict[str, float], total: int) -> dict[str, int]:
    """Return the part (1 to ``total``) of each file in ``counts``, which holds each file's number of tests."""
    timed = [name for name in counts if name in seconds]
    tests = sum(counts[name] for name in timed)
    per_test = sum(seconds[name] for name in timed) / tests if tests else 1.0
    weights = {name: seconds.get(name, count * per_test) for name, count in counts.items()}
    loads = [0.0] * total
    parts: dict[str, int] = {}
    for name in sorted(weights, key=lambda file: (-weights[file], file)):
        lightest = loads.index(min(loads))
        loads[lightest] += weights[name]
        parts[name] = lightest + 1
    return parts


def file_of(node_id: str) -> str:
    return node_id.split("::", 1)[0]


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("split", "run one part of the suite (CI-SPLIT, pipeline only)")
    group.addoption("--split-index", type=int, default=None, help="the part to run, from 1")
    group.addoption("--split-total", type=int, default=None, help="the number of parts")
    group.addoption("--split-manifest", metavar="PATH", default=None, help="write what this part saw and ran")
    group.addoption("--split-durations", metavar="PATH", default=None, help="seconds per test file, as JSON")


def pytest_configure(config: pytest.Config) -> None:
    index, total = config.getoption("--split-index"), config.getoption("--split-total")
    if index is None and total is None:
        return
    if index is None or total is None or not 1 <= index <= total:
        raise pytest.UsageError("SPLIT_OPTIONS_INVALID: give --split-index from 1 to --split-total")
    config.pluginmanager.register(SplitPlugin(config, index, total), "ci-split-part")


class SplitPlugin:
    def __init__(self, config: pytest.Config, index: int, total: int) -> None:
        self.index = index
        self.total = total
        self.manifest = config.getoption("--split-manifest")
        durations = config.getoption("--split-durations")
        path = Path(durations) if durations else None
        self.stored = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
        self.suite: list[str] = []
        self.ran: list[str] = []
        self.seconds: defaultdict[str, float] = defaultdict(float)

    @pytest.hookimpl(wrapper=True)  # after every other plugin, the known-failures one included
    def pytest_collection_modifyitems(self, config: pytest.Config, items: list[pytest.Item]):
        yield
        self.suite = [item.nodeid for item in items]
        parts = assign(Counter(file_of(node_id) for node_id in self.suite), self.stored, self.total)
        kept = [item for item in items if parts[file_of(item.nodeid)] == self.index]
        others = [item for item in items if parts[file_of(item.nodeid)] != self.index]
        config.hook.pytest_deselected(items=others)
        items[:] = kept
        reporter = config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(f"Part {self.index} of {self.total}: {len(kept)} of {len(self.suite)} tests.")

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "setup":
            self.ran.append(report.nodeid)
        self.seconds[file_of(report.nodeid)] += report.duration

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if not self.manifest:
            return
        Path(self.manifest).write_text(json.dumps({
            "index": self.index, "total": self.total, "suite": self.suite, "ran": self.ran,
            "seconds": {name: round(value, 2) for name, value in sorted(self.seconds.items())},
        }), encoding="utf-8")
