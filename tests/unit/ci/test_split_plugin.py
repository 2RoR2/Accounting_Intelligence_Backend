"""The pipeline's test-splitting plugin and its check (tests/ci_split.py, tests/ci_split_check.py; CI-SPLIT).

The plugin cases run pytest in a subprocess on a throwaway project, with the plugins loaded as the pipeline loads them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from tests.ci_split import assign
from tests.ci_split_check import check

REPO_ROOT = Path(__file__).resolve().parents[3]

FILES = {
    "test_a.py": "def test_one():\n    pass\n\ndef test_two():\n    pass\n",
    "test_b.py": "def test_one():\n    pass\n\ndef test_broken():\n    assert False\n",
    "test_c.py": ("import pytest\n\n@pytest.mark.parametrize('value', [1, 2, 3])\ndef test_many(value):\n    pass\n\n"
                  "@pytest.mark.skip(reason='x')\ndef test_skipped():\n    pass\n"),
    "test_d.py": "def test_one():\n    pass\n",
}
SUITE = 8  # nine collected tests, one of them a listed known failure


def run(tmp_path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
    env.pop("GITHUB_STEP_SUMMARY", None)
    return subprocess.run([sys.executable, "-m", "pytest", "-p", "tests.ci_split", "-p", "no:cacheprovider", "-q",
                           *arguments, "."], check=False, cwd=tmp_path, env=env, capture_output=True, text=True,
                          timeout=120)


def run_part(tmp_path: Path, index: int, total: int, *extra: str) -> subprocess.CompletedProcess[str]:
    return run(tmp_path, "-p", "tests.ci_known_failures", "--known-failures=known.txt", f"--split-index={index}",
               f"--split-total={total}", f"--split-manifest=part-{index}.json", *extra)


def project(tmp_path: Path) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "known.txt").write_text("test_b.py::test_broken  # fails on purpose\n", encoding="utf-8")


def manifests(tmp_path: Path, total: int) -> list[dict]:
    return [json.loads((tmp_path / f"part-{index}.json").read_text(encoding="utf-8")) for index in range(1, total + 1)]


def test_the_parts_run_the_whole_suite_exactly_once(tmp_path: Path) -> None:
    project(tmp_path)
    for index in (1, 2, 3):
        result = run_part(tmp_path, index, 3)
        assert result.returncode == 0, result.stdout + result.stderr
    parts = manifests(tmp_path, 3)
    ran = [node for part in parts for node in part["ran"]]
    assert len(ran) == len(set(ran)) == SUITE
    assert check(parts, 3) == []


def test_a_listed_id_in_another_part_does_not_stop_the_run_but_a_missing_one_still_does(tmp_path: Path) -> None:
    project(tmp_path)
    assert [run_part(tmp_path, index, 4).returncode for index in (1, 2, 3, 4)] == [0, 0, 0, 0]
    (tmp_path / "known.txt").write_text("test_b.py::test_gone  # renamed\n", encoding="utf-8")
    result = run_part(tmp_path, 1, 4)
    assert result.returncode == 4 and "KNOWN_FAILURE_NOT_COLLECTED" in result.stdout + result.stderr


def test_a_new_test_file_is_taken_in_though_no_duration_names_it(tmp_path: Path) -> None:
    project(tmp_path)
    (tmp_path / "durations.json").write_text(json.dumps({"test_a.py": 50.0, "test_gone.py": 9.0}), encoding="utf-8")
    (tmp_path / "test_new.py").write_text("def test_new():\n    pass\n", encoding="utf-8")
    for index in (1, 2):
        assert run_part(tmp_path, index, 2, "--split-durations=durations.json").returncode == 0
    parts = manifests(tmp_path, 2)
    assert [node for part in parts for node in part["ran"]].count("test_new.py::test_new") == 1
    assert check(parts, 2) == []


def test_without_the_options_nothing_is_split(tmp_path: Path) -> None:
    project(tmp_path)
    result = run(tmp_path)
    assert "1 failed, 7 passed, 1 skipped" in result.stdout, result.stdout


def test_a_part_outside_the_range_is_refused(tmp_path: Path) -> None:
    project(tmp_path)
    result = run(tmp_path, "--split-index=5", "--split-total=4")
    assert result.returncode == 4 and "SPLIT_OPTIONS_INVALID" in result.stdout + result.stderr


def test_files_are_shared_out_by_their_stored_seconds_and_stay_whole() -> None:
    counts = {"slow.py": 1, "a.py": 4, "b.py": 4, "c.py": 2}
    seconds = {"slow.py": 100.0, "a.py": 30.0, "b.py": 30.0, "c.py": 30.0}
    parts = assign(counts, seconds, 2)
    assert set(parts) == set(counts)
    assert parts["slow.py"] not in {parts["a.py"], parts["b.py"], parts["c.py"]}
    assert assign(counts, {}, 2) == assign(dict(reversed(list(counts.items()))), {}, 2)


def part(index: int, suite: list[str], ran: list[str], total: int = 2) -> dict:
    return {"index": index, "total": total, "suite": suite, "ran": ran, "seconds": {}}


def test_the_check_refuses_a_missing_test_a_double_one_a_missing_part_and_parts_that_differ() -> None:
    suite = ["a::1", "a::2", "b::1"]
    assert check([part(1, suite, ["a::1", "a::2"]), part(2, suite, ["b::1"])], 2) == []
    assert "NOT_RUN" in check([part(1, suite, ["a::1"]), part(2, suite, ["b::1"])], 2)[0]
    assert "RUN_TWICE" in check([part(1, suite, ["a::1", "a::2"]), part(2, suite, ["b::1", "a::1"])], 2)[0]
    assert "PART_MISSING" in check([part(1, suite, suite)], 2)[0]
    assert "PARTS_DIFFER" in check([part(1, suite, ["a::1", "a::2"]), part(2, suite[1:], ["b::1"])], 2)[0]
    assert "NOTHING_COLLECTED" in check([part(1, [], []), part(2, [], [])], 2)[0]


class OneOfEachKey(yaml.SafeLoader):
    """GitHub refuses a workflow that names a key twice; PyYAML on its own keeps the last one and says nothing."""

    def construct_mapping(self, node, deep=False):
        keys = [key.value for key, _ in node.value]
        assert len(keys) == len(set(keys)), f"a key is named twice at line {node.start_mark.line + 1}"
        return super().construct_mapping(node, deep)


def test_the_workflow_runs_as_many_parts_as_it_checks_and_test_backend_still_gates_the_deploy() -> None:
    jobs = yaml.load((REPO_ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8"), OneOfEachKey)["jobs"]
    parts = jobs["test-part"]["strategy"]["matrix"]["part"]
    total = len(parts)
    assert parts == list(range(1, total + 1)) and 3 <= total <= 4
    run_step = next(step["run"] for step in jobs["test-part"]["steps"] if "--split-index" in step.get("run", ""))
    assert f"--split-total={total}" in run_step
    final = jobs["test"]
    assert final["name"] == "Test backend" and set(final["needs"]) == {"test-checks", "test-part"}
    assert final["if"].startswith("always()")  # a skipped required check would count as passed
    assert f"--parts {total}" in final["steps"][-2]["run"]
    assert "needs.test-part.result" in str(final["steps"][0]["env"])
    assert "test" in jobs["deploy"]["needs"]
