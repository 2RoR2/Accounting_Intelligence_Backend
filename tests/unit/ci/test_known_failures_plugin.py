"""The pipeline's known-failures plugin (tests/ci_known_failures.py, SEC-02).

Each case runs pytest in a subprocess on a throwaway project, with the plugin loaded as the pipeline loads it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT))

from tests.ci_known_failures import read_known_failures

SAMPLE_TESTS = '''
import pytest

def test_ok():
    pass

def test_broken():
    assert False

def test_broken_v2():
    pass

@pytest.mark.parametrize("value", ["a b", "c"])
def test_param(value):
    assert value == "c"

def test_subtest_fails(subtests):
    with subtests.test(msg="inner"):
        assert False

def test_fixed_now():
    pass
'''


def run(tmp_path: Path, known: str, *extra: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_sample.py").write_text(SAMPLE_TESTS, encoding="utf-8")
    (tmp_path / "known.txt").write_text(known, encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
    env.pop("GITHUB_STEP_SUMMARY", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "tests.ci_known_failures", "-p", "no:cacheprovider",
         "-q", "--known-failures=known.txt", *extra, "test_sample.py"],
        check=False, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )


def test_deselects_only_the_exact_id_so_a_v2_test_still_runs(tmp_path: Path) -> None:
    result = run(tmp_path, "test_sample.py::test_broken  # fails on purpose\n"
                           "test_sample.py::test_param[a b]  # an ID with a space\n"
                           "test_sample.py::test_subtest_fails  # a failing subtest\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "3 of 3 listed IDs matched exactly" in result.stdout
    # test_ok, test_broken_v2 (a name that starts with a listed one), test_param[c] and test_fixed_now ran
    assert "4 passed, 3 deselected" in result.stdout


def test_a_listed_id_that_is_not_collected_stops_the_run(tmp_path: Path) -> None:
    result = run(tmp_path, "test_sample.py::test_broken  # fails\ntest_sample.py::test_renamed  # gone\n")
    assert result.returncode == 4
    assert "KNOWN_FAILURE_NOT_COLLECTED" in result.stdout + result.stderr
    assert "test_sample.py::test_renamed" in result.stdout + result.stderr


def test_a_prefix_is_not_a_match(tmp_path: Path) -> None:
    result = run(tmp_path, "test_sample.py::test_param  # the old prefix form\n")
    assert result.returncode == 4
    assert "KNOWN_FAILURE_NOT_COLLECTED" in result.stdout + result.stderr


def test_recheck_reports_a_listed_test_that_now_passes(tmp_path: Path) -> None:
    known = ("test_sample.py::test_broken  # fails\n"
             "test_sample.py::test_subtest_fails  # only a subtest fails\n"
             "test_sample.py::test_fixed_now  # was broken, fixed since\n")
    result = run(tmp_path, known, "--known-failures-mode=recheck")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "NOW PASSES -> delete its line: test_sample.py::test_fixed_now" in result.stdout
    now_passes = [line for line in result.stdout.splitlines() if line.startswith("NOW PASSES")]
    assert len(now_passes) == 1  # a test whose only failure is a subtest still counts as failing
    assert "3 listed, 2 still fail" in result.stdout


def test_recheck_passes_when_every_listed_test_still_fails(tmp_path: Path) -> None:
    result = run(tmp_path, "test_sample.py::test_broken  # fails\n", "--known-failures-mode=recheck")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 listed, 1 still fail" in result.stdout


def test_recheck_treats_a_flaky_pass_as_information(tmp_path: Path) -> None:
    result = run(tmp_path, "test_sample.py::test_fixed_now  # flaky: passes most runs\n",
                 "--known-failures-mode=recheck")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "NOW PASSES (flaky: informational)" in result.stdout


def test_file_problems_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "known.txt"
    path.write_text("# comment\n\na::b  # one\na::b  # twice\nc::d no reason\n", encoding="utf-8")
    entries, problems = read_known_failures(path)
    assert [entry.node_id for entry in entries] == ["a::b"]
    assert any("already listed on line 3" in problem for problem in problems)
    assert any("line 5: no reason" in problem for problem in problems)


def test_the_pipeline_list_is_well_formed() -> None:
    entries, problems = read_known_failures(REPO_ROOT / ".github" / "known-test-failures.txt")
    assert problems == []
    assert len(entries) == len({entry.node_id for entry in entries})
