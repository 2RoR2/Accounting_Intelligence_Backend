# 0002. Documents are read by the lite engine, not Docling

- Status: built (commit `ad0b70a`, 14 November 2026)
- Date: 2026-11-14
- Decided by: the team, in the Phase 0 slimming; recorded in `docs/UPGRADE_PHASE0.md` and
  `docs/ACCURACY_LOG.md`

## Context

The first reading path used Docling, which brings PyTorch and layout models. It needed a GPU or a large
machine, did not fit the 512 MB hosted service, and the archived architecture page built around it
(`docs/archive/sprint1-2/baseline/ARCHITECTURE.md`) no longer matches the code.

## Decision

`EXTRACTION_ENGINE=lite` is the default (`services/extraction/lite/`). Digital PDF pages are read from their
own text layer with pypdfium2; scans, photos and images go through RapidOCR on the CPU, in process. A hosted
text model is optional (`AI_EXTRACTION=text`): it receives masked OCR text only, never the image
(`services/extraction/lite/privacy.py`), and a value it returns is used only if it is found printed in the
local OCR rows (`services/extraction/lite/structure.py`). Docling stays behind `EXTRACTION_ENGINE=docling`
and `requirements-docling.txt`.

## Consequences

- The backend installs without PyTorch and runs in the hosted memory limit.
- Accuracy is measured and logged per change in `docs/ACCURACY_LOG.md`; claims use the hold-out set.
- Older tests still use the Docling path: `tests/conftest.py` sets it as the default unless a test is
  marked `runtime_defaults`.
