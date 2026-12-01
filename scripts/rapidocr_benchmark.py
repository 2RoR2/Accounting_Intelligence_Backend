"""Measure OCR recognition independently from accounting/LLM interpretation.

The manifest is intentionally small and human-auditable::

  [
    {"id": "invoice-001", "file": "ai/ocr-benchmark/invoice-001.png",
     "ground_truth_file": "ai/ocr-benchmark/invoice-001.txt",
     "category": "scanned_invoice", "engine": "rapidocr"},
    {"id": "pdf-001", "file": "ai/ocr-benchmark/pdf-001.pdf",
     "ground_truth_file": "ai/ocr-benchmark/pdf-001.txt",
     "category": "digital_invoice", "engine": "text_layer"}
  ]

``engine=rapidocr`` requires an image or scanned PDF. ``engine=text_layer``
requires a digital PDF and measures its native text extraction separately.
``engine=auto`` accepts either and records the actual source selected by the
lite reader. Ground-truth text must be manually verified; the script never
uses OCR output as ground truth.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def normalise_text(value: str) -> str:
    """Use a documented, deterministic normalisation before CER/WER scoring."""
    value = unicodedata.normalize("NFKC", value or "")
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(re.sub(r"[ \t\f\v]+", " ", line).strip() for line in value.split("\n")).strip()


def _edit_counts(reference, hypothesis):
    """Return substitutions, deletions, insertions and edit distance."""
    rows, cols = len(reference), len(hypothesis)
    matrix = [[(0, 0, 0, 0) for _ in range(cols + 1)] for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        matrix[i][0] = (0, i, i, 0)
    for j in range(1, cols + 1):
        matrix[0][j] = (0, 0, j, j)
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            if reference[i - 1] == hypothesis[j - 1]:
                matrix[i][j] = matrix[i - 1][j - 1]
                continue
            substitution = matrix[i - 1][j - 1]
            deletion = matrix[i - 1][j]
            insertion = matrix[i][j - 1]
            candidates = [
                (substitution[0] + 1, substitution[1], substitution[2], substitution[3] + 1),
                (deletion[0], deletion[1] + 1, deletion[2], deletion[3] + 1),
                (insertion[0], insertion[1], insertion[2] + 1, insertion[3] + 1),
            ]
            matrix[i][j] = min(candidates, key=lambda item: (item[3], item[1] + item[2]))
    return matrix[rows][cols]


def score_text(reference: str, hypothesis: str):
    """Return reproducible CER and WER measurements for two transcriptions."""
    reference = normalise_text(reference)
    hypothesis = normalise_text(hypothesis)
    char_counts = _edit_counts(list(reference), list(hypothesis))
    ref_words = reference.split()
    hyp_words = hypothesis.split()
    word_counts = _edit_counts(ref_words, hyp_words)
    return {
        "referenceCharacters": len(reference),
        "referenceWords": len(ref_words),
        "character": {"substitutions": char_counts[0], "deletions": char_counts[1], "insertions": char_counts[2],
                      "errors": char_counts[3], "cer": round(char_counts[3] / len(reference) * 100, 4) if reference else None,
                      "oneMinusCer": round((1 - char_counts[3] / len(reference)) * 100, 4) if reference else None},
        "word": {"substitutions": word_counts[0], "deletions": word_counts[1], "insertions": word_counts[2],
                 "errors": word_counts[3], "wer": round(word_counts[3] / len(ref_words) * 100, 4) if ref_words else None,
                 "oneMinusWer": round((1 - word_counts[3] / len(ref_words)) * 100, 4) if ref_words else None},
    }


def _safe_path(value, root, label):
    path = Path(value).expanduser().resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"{label} must be inside the project root")
    if not path.is_file():
        raise FileNotFoundError(f"{label} does not exist: {path}")
    return path


def _read_ground_truth(item, root):
    if "ground_truth_file" in item:
        return _safe_path(item["ground_truth_file"], root, "ground_truth_file").read_text(encoding="utf-8")
    if isinstance(item.get("ground_truth"), str):
        return item["ground_truth"]
    raise ValueError(f"{item.get('id', '<unnamed>')} requires ground_truth or ground_truth_file")


def _actual_engine(document):
    rows = document.get("rows") or []
    if rows and all(row.get("from_ocr") is False for row in rows):
        return "text_layer"
    if any(row.get("from_ocr") is True for row in rows):
        return "rapidocr"
    # Empty pages still need a source classification. PDF text-layer pages have
    # source=text_layer; image/PDF OCR pages have source=ocr.
    sources = {page.get("source") for page in document.get("pages", [])}
    return "text_layer" if sources == {"text_layer"} else "rapidocr"


def _summary(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["category"], row["engine"])].append(row)
    output = {}
    for (category, engine), values in sorted(grouped.items()):
        ref_chars = sum(value["metrics"]["referenceCharacters"] for value in values)
        ref_words = sum(value["metrics"]["referenceWords"] for value in values)
        char = sum(value["metrics"]["character"]["errors"] for value in values)
        word = sum(value["metrics"]["word"]["errors"] for value in values)
        seconds = [value["seconds"] for value in values]
        output[f"{category}:{engine}"] = {
            "documents": len(values), "referenceCharacters": ref_chars, "referenceWords": ref_words,
            "characterErrors": char, "wordErrors": word,
            "cer": round(char / ref_chars * 100, 4) if ref_chars else None,
            "wer": round(word / ref_words * 100, 4) if ref_words else None,
            "seconds": {"mean": round(sum(seconds) / len(seconds), 4), "max": round(max(seconds), 4)},
        }
    return output


def run(args):
    root = Path(args.project_root).expanduser().resolve()
    manifest_path = _safe_path(args.manifest, root, "manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, list):
        raise ValueError("The benchmark manifest must be a JSON array")
    sys.path.insert(0, str(root))
    from services.extraction.lite import pages

    rows = []
    for item in manifest[:args.limit or None]:
        source = _safe_path(item["file"], root, "file")
        expected_engine = item.get("engine", "auto")
        if expected_engine not in {"auto", "rapidocr", "text_layer"}:
            raise ValueError(f"Unsupported engine for {item.get('id')}: {expected_engine}")
        started = time.perf_counter()
        document = pages.load_pages(source)
        seconds = round(time.perf_counter() - started, 6)
        engine = _actual_engine(document)
        if expected_engine != "auto" and expected_engine != engine:
            raise ValueError(f"{item.get('id')} expected {expected_engine}, observed {engine}")
        text = "\n".join(row.get("text", "") for row in document.get("rows", []))
        metrics = score_text(_read_ground_truth(item, root), text)
        rows.append({"id": item.get("id", source.stem), "file": str(source.relative_to(root)),
                     "category": item.get("category", "uncategorised"), "engine": engine,
                     "sourceSha256": document["source_sha256"], "seconds": seconds,
                     "pageCount": document.get("page_count"), "metrics": metrics,
                     "versions": document.get("versions", {})})
        print(f"{rows[-1]['id']}: {engine} CER={metrics['character']['cer']}% WER={metrics['word']['wer']}% {seconds:.3f}s", flush=True)
    report = {
        "benchmark": "rapidocr-independent-accuracy", "createdAt": datetime.now(timezone.utc).isoformat(),
        "manifest": str(manifest_path.relative_to(root)),
        "manifestSha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "normalisation": "Unicode NFKC; CRLF/CR to LF; repeated horizontal whitespace collapsed; line edges stripped",
        "documents": rows, "byCategoryAndEngine": _summary(rows),
    }
    output = Path(args.output).expanduser().resolve() if args.output else root / "runs" / "rapidocr-benchmark.json"
    if not output.is_relative_to(root):
        raise ValueError("output must be inside the project root")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"report: {output}")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--manifest", required=True, help="manually verified JSON transcription manifest")
    parser.add_argument("--project-root", default=str(ROOT))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--output")
    run(parser.parse_args(argv))


if __name__ == "__main__":
    main()
