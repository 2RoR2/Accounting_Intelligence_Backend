"""MAIL-02 measure: on DATA-06's labelled emails every outcome equals its label, in both intake modes.

The set is built in memory with DATA-06's fast stand-in drawings (the rules do not depend on the picture), written to
a temporary folder, and read by the folder reader's world dry run (scripts/mail/ingest_folder.py): the files, their
sender-check labels and the world's own company facts. The expected outcomes in the labels are read only by the
scorer, never by the checks.
"""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path

import pytest

from ai.evaluation.world_mail_score import IntakeResults, load_mail_truth, score
from ai.synthetic.world import mail
from services.intake import checks
from services.intake import folder_source as source
from services.intake.filing import DEFAULT_ADDRESS
from tests.unit.ai.test_world_mail import built

ROOT = Path(__file__).resolve().parents[3]
ON = {"AGENTS": "on", "MAIL_INTAKE": "on", "APP_ENV": "development"}


def reader():
    spec = importlib.util.spec_from_file_location("ingest_folder", ROOT / "scripts/mail/ingest_folder.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    _world, _book, _chosen, messages, _shortfall, labels = built("uat")
    out = tmp_path_factory.mktemp("mail02")
    mail.write(out, "uat", labels, messages)
    return out / "uat"


def counts(report):
    return {part: (sum(r["right"] for r in report[part].values()),
                   sum(r["expected"] - r["right"] for r in report[part].values())) for part in ("attachments", "messages")}


@pytest.mark.parametrize("mode", checks.MODES)
def test_every_outcome_equals_its_label(folder, mode):
    ingest = reader()
    companies = source.world_companies(folder, mode)
    decided = ingest.dry_run(source.items(folder), checks.Limits(), DEFAULT_ADDRESS,
                             lambda tag, _message: companies.get(tag))
    truth = load_mail_truth(folder / source.TRUTH_FILE)
    report = score(truth, IntakeResults.model_validate(ingest.results_file(truth.world_id, mode, decided)))
    right, wrong = counts(report)["attachments"]
    assert wrong == 0 and right == sum(len(m.attachments) for m in truth.messages)
    assert counts(report)["messages"] == (len(truth.messages), 0)
    outcomes = {o: sum(1 for _i, d in decided if d.outcome == o) for o in ("filed", "held", "refused", "duplicate")}
    # The counts reported in docs/specs/MAIL-02.md (28 messages, 33 attachments in the uat set).
    assert outcomes == {"staff_only": {"filed": 9, "held": 14, "refused": 3, "duplicate": 2},
                        "staff_and_known_suppliers": {"filed": 15, "held": 8, "refused": 3, "duplicate": 2}}[mode]


def test_the_reader_command_prints_right_and_wrong_counts(folder, tmp_path):
    out = io.StringIO()
    code = reader().main([str(folder), "--facts", "world", "--results", str(tmp_path)], out=out, environ=ON)
    assert code == 0
    text = out.getvalue()
    assert text.count("attachments: 33 right, 0 wrong") == 2 and text.count("messages: 28 right, 0 wrong") == 2
    for mode in checks.MODES:
        results = json.loads((tmp_path / f"world_mail_results_{mode}.json").read_text(encoding="utf-8"))
        assert results["artifact_type"] == "world_mail_results" and results["mode"] == mode


def test_a_label_gives_only_the_sender_checks_and_the_receive_time(folder):
    """The checks never see a label's expected outcome: the reader takes two facts from each label."""
    truth = json.loads((folder / source.TRUTH_FILE).read_text(encoding="utf-8"))
    read = source.labels(folder)
    assert read.keys() == {m["file"] for m in truth["messages"]}
    assert all(set(label) == {"sender_checks", "received_at"} for label in read.values())
