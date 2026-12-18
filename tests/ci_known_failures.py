"""Pipeline-only pytest plugin for the list of tests already known to fail (SEC-02).

Loaded only by the pipeline, with ``-p tests.ci_known_failures``; a local ``pytest`` run does not load it.

``--known-failures=PATH`` reads a file of lines ``<pytest node ID>  # <reason>``. Two spaces, a hash and a
space separate the ID from the reason, so an ID may itself contain spaces (parametrize IDs do).

``--known-failures-mode=deselect`` (the gate): deselects exactly the listed IDs, by equality, never by
prefix, so a new test whose name starts with a listed one still runs. The run stops before any test runs
(exit code 4) when a listed ID is not collected, is listed twice, or the number deselected differs from
the number listed: a renamed or deleted test must also leave the list.

``--known-failures-mode=recheck`` (the weekly job): runs only the listed tests and reports each one that
now passes, counting a test as failed if any of its reports failed (setup, call, teardown or a subtest).
The exit code is 0 when every listed test still fails, and 1 when one now passes, so its line can be
deleted. A reason that starts with ``flaky:`` is reported but never fails the recheck.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pytest

SEPARATOR = "  # "


@dataclass(frozen=True)
class KnownFailure:
    node_id: str
    reason: str
    line: int

    @property
    def flaky(self) -> bool:
        return self.reason.lower().startswith("flaky:")


def read_known_failures(path: Path) -> tuple[list[KnownFailure], list[str]]:
    """Return the entries of the file and the problems found in it."""
    entries: list[KnownFailure] = []
    problems: list[str] = []
    seen: dict[str, int] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        node_id, separator, reason = raw.partition(SEPARATOR)
        node_id = node_id.strip()
        reason = reason.strip()
        if not separator or not reason:
            problems.append(f"line {number}: no reason; write '<node ID>{SEPARATOR}<reason>'")
            continue
        if node_id in seen:
            problems.append(f"line {number}: {node_id} is already listed on line {seen[node_id]}")
            continue
        seen[node_id] = number
        entries.append(KnownFailure(node_id, reason, number))
    return entries, problems


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("known-failures", "tests known to fail (SEC-02, pipeline only)")
    group.addoption("--known-failures", metavar="PATH", default=None, help="file of known-failing test IDs")
    group.addoption(
        "--known-failures-mode",
        choices=("deselect", "recheck"),
        default="deselect",
        help="deselect the listed tests (gate) or run only them (weekly recheck)",
    )


def pytest_configure(config: pytest.Config) -> None:
    path = config.getoption("--known-failures")
    if not path:
        return
    entries, problems = read_known_failures(Path(path))
    if problems:
        raise pytest.UsageError("KNOWN_FAILURES_FILE_INVALID: " + "; ".join(problems))
    config.pluginmanager.register(
        KnownFailuresPlugin(entries, config.getoption("--known-failures-mode"), path), "sec02-known-failures"
    )


class KnownFailuresPlugin:
    def __init__(self, entries: list[KnownFailure], mode: str, path: str) -> None:
        self.entries = {entry.node_id: entry for entry in entries}
        self.mode = mode
        self.path = path
        self.failed: set[str] = set()
        self.skipped: set[str] = set()
        self.ran: set[str] = set()

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config: pytest.Config, items: list[pytest.Item]) -> None:
        listed = [item for item in items if item.nodeid in self.entries]
        missing = sorted(set(self.entries) - {item.nodeid for item in listed})
        if missing:
            shown = "\n  ".join(missing)
            pytest.exit(
                f"KNOWN_FAILURE_NOT_COLLECTED: {len(missing)} ID(s) in {self.path} match no collected test. "
                f"Delete or correct the line (a renamed or deleted test leaves the list too):\n  {shown}",
                returncode=4,
            )
        if len(listed) != len(self.entries):
            pytest.exit(
                f"KNOWN_FAILURE_COUNT_MISMATCH: {len(self.entries)} listed, {len(listed)} matched", returncode=4
            )
        if self.mode == "deselect":
            kept = [item for item in items if item.nodeid not in self.entries]
            config.hook.pytest_deselected(items=listed)
            items[:] = kept
        else:
            unlisted = [item for item in items if item.nodeid not in self.entries]
            config.hook.pytest_deselected(items=unlisted)
            items[:] = listed
        reporter = config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(
                f"Known failures ({self.mode}): {len(listed)} of {len(self.entries)} listed IDs matched exactly."
            )

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.nodeid not in self.entries:
            return
        self.ran.add(report.nodeid)
        if report.failed:
            self.failed.add(report.nodeid)
        elif report.skipped:
            self.skipped.add(report.nodeid)

    def now_passing(self) -> list[KnownFailure]:
        return [
            entry
            for node_id, entry in self.entries.items()
            if node_id in self.ran and node_id not in self.failed and node_id not in self.skipped
        ]

    def pytest_terminal_summary(self, terminalreporter) -> None:  # type: ignore[no-untyped-def]
        if self.mode != "recheck":
            return
        passing = self.now_passing()
        lines = [
            (f"Known failures rechecked: {len(self.entries)} listed, {len(self.failed)} still fail, "
             f"{len(self.skipped - self.failed)} skipped, {len(passing)} now pass.")
        ]
        for entry in passing:
            note = " (flaky: informational)" if entry.flaky else " -> delete its line"
            lines.append(f"NOW PASSES{note}: {entry.node_id}  (line {entry.line})")
        terminalreporter.section("known failures recheck")
        for line in lines:
            terminalreporter.write_line(line)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as handle:
                handle.write("### Known failures recheck\n\n" + "\n".join(f"- {line}" for line in lines) + "\n")

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if self.mode != "recheck" or exitstatus not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED):
            return
        firm = [entry for entry in self.now_passing() if not entry.flaky]
        session.exitstatus = pytest.ExitCode.TESTS_FAILED if firm else pytest.ExitCode.OK
