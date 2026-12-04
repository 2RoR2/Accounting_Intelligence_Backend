# Sprints 1–2 design archive

These are the team's first design and prototype documents (September–October 2026), restored here so they stay visible next to the current code. They are kept as they were written. The current implementation has since replaced parts of them; where they differ, the code and [`../../DEVELOPER_GUIDE.md`](../../DEVELOPER_GUIDE.md) are authoritative.

The complete October 2026 codebase, including the first prototype code, is preserved at tag [`archive/sprint1-2`](https://github.com/2RoR2/Accounting_Intelligence_Backend/tree/archive/sprint1-2).

## Validation and accounting design (Module 3)

| Document | What it defines |
|---|---|
| [`accounting_validation_architecture_v1.md`](accounting_validation_architecture_v1.md) | The validation architecture: layers, checks and where each rule runs |
| [`validation_workflow_v1.md`](validation_workflow_v1.md) | The validation workflow from extracted fields to an approved record |
| [`exception_taxonomy_v1.md`](exception_taxonomy_v1.md) | The exception codes, their meaning and severity |
| [`invoice_json_schema_documentation.md`](invoice_json_schema_documentation.md) | The invoice JSON schema used by the validation engine |
| [`canonical_accounting_record_schema_v1.json`](canonical_accounting_record_schema_v1.json) | JSON Schema for the canonical accounting record |
| [`ai_evidence_structure_v1.json`](ai_evidence_structure_v1.json) | JSON Schema for AI evidence and confidence attached to each field |

## Extraction baseline (Module 2)

| Document | What it defines |
|---|---|
| [`baseline/README.md`](baseline/README.md) | The unchanged Module 2 extraction baseline |
| [`baseline/ARCHITECTURE.md`](baseline/ARCHITECTURE.md) | Architecture and implementation boundaries of the baseline |
| [`baseline/CONTRACT.md`](baseline/CONTRACT.md) | Proposed Module 2 contract, draft 0.1 |
| [`baseline/EXTRACTION_RESULT_V1_PROPOSED.md`](baseline/EXTRACTION_RESULT_V1_PROPOSED.md) | Proposed `ExtractionResult` v1 structure |
| [`baseline/SOURCES.md`](baseline/SOURCES.md) | Setup references, checked 1 October 2026 |

## Research notebook and sample output

| File | What it is |
|---|---|
| [`GROUP_14_FYP.ipynb`](GROUP_14_FYP.ipynb) | The team's research notebook from the first sprints |
| [`extracted_invoices_batch.json`](extracted_invoices_batch.json) | Sample output from the first extraction batch |
