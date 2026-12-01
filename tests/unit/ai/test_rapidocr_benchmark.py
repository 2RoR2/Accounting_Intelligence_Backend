from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "rapidocr_benchmark.py"
SPEC = importlib.util.spec_from_file_location("rapidocr_benchmark", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_cer_counts_substitution():
    result = MODULE.score_text("RM108.00", "RM1O8.00")
    assert result["character"] == {
        "substitutions": 1, "deletions": 0, "insertions": 0,
        "errors": 1, "cer": 12.5, "oneMinusCer": 87.5,
    }


def test_wer_counts_deletion_and_insertion():
    result = MODULE.score_text("Invoice number INV 001", "Invoice INV 001 extra")
    assert result["word"]["deletions"] == 1
    assert result["word"]["insertions"] == 1
    assert result["word"]["errors"] == 2
    assert result["word"]["wer"] == 50.0


def test_summary_aggregates_by_category_and_engine():
    one = MODULE.score_text("a b", "a x")
    rows = [
        {"category": "scanned_invoice", "engine": "rapidocr", "seconds": 1.0, "metrics": one},
        {"category": "scanned_invoice", "engine": "rapidocr", "seconds": 3.0, "metrics": one},
    ]
    summary = MODULE._summary(rows)["scanned_invoice:rapidocr"]
    assert summary["documents"] == 2
    assert summary["cer"] == 33.3333
    assert summary["wer"] == 50.0
    assert summary["seconds"] == {"mean": 2.0, "max": 3.0}
