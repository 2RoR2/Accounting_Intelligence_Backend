# AccordAI: backend

**AccordAI** is an AI-assisted accounting workspace for small Malaysian firms. It reads supplier bills, invoices and receipts, checks every value against the page, flags fraud before anyone pays, and keeps the books up to month-end close. A person approves everything that posts.

This repository is the **FastAPI backend**. The web app is in [2RoR2/Accounting_Intelligence_Frontend](https://github.com/2RoR2/Accounting_Intelligence_Frontend).

- **Live system:** https://accounting-intelligence-frontend.vercel.app/
- **Release shown at the final demo (2 Dec 2026):** tag [`v1.0-final-demo`](https://github.com/2RoR2/Accounting_Intelligence_Backend/releases/tag/v1.0-final-demo)
- **Project:** COS40005 final-year project, Group 14, Swinburne University of Technology Sarawak, for the **Sarawak Artificial Intelligence Centre (SAIC)**

## What it does

| Area | What the system does | What a person does |
|---|---|---|
| Document reading | Reads PDFs from their text layer, and scans and phone photos with on-server OCR (RapidOCR). An AI model proposes each field; a value is kept only if it is printed on the page. | Confirms fields, then submits |
| Fraud Shield | Compares each bill with the supplier's history: changed bank account, near-duplicate invoice numbers, unusual new suppliers | Approves with a written reason, or sets the bill aside |
| AI Inbox | Lists what needs attention, riskiest first, each with a plain reason | Accepts, dismisses or opens each item |
| Approval and posting | Separates preparer and approver; previews the journal | A different person approves and posts |
| Ledger and reports | Chart of accounts, journals, bank matching, trial balance, ageing, 25+ reports with Excel and PDF export | Reviews and exports |
| Month-end close | Nine checks, a ready score and a list of documents to request | Fixes blockers and signs off the month |
| Collections | Drafts reminders by stage in English or Bahasa Melayu | Sends them personally |
| Ask AccordAI | Answers questions about the books in plain words; the server calculates every figure | Asks follow-ups and takes any action |

**Design rules:** the AI never posts, pays or sends anything; it never writes a figure on its own; tax is read as printed and never calculated; personal and bank numbers are masked before any text reaches an AI model; every decision is in the audit trail.

## Security and privacy

Led by the team's cybersecurity member. The AI boundary is defensive by default: uploaded documents and OCR text are untrusted data, and AI output is only a candidate until an authorised person approves it.

- **Prompt injection.** Text inside a document is treated as data, never as instructions. Injection signals are detected, the text is delimited in the prompt, and a suspicious document cannot prefill accounting values.
- **Data minimisation.** Only masked OCR text reaches a hosted model: personal and bank numbers are replaced with tokens. Uploaded files, page images, the full OCR text and the token mapping stay on the server.
- **Provider hardening.** Model endpoints are allowlisted, redirects are disabled, request and response sizes are bounded, and API keys are never logged.
- **Output contract.** Model output is checked against an allowlisted accounting schema. Unknown fields, command-like output, oversized values and malformed line items are rejected, and a value is kept only if it appears in the local OCR evidence.
- **Safe learning.** Supplier memory is scoped to one company and learns only from values a person has corrected; raw AI predictions never train it.
- **Traceability.** Each AI call records provider, model, prompt and response hashes, schema status, masking counts and security findings, without storing the raw prompt.
- **Uploads.** Bounded reads, file-signature checks, image limits, archive-expansion checks and an optional fail-closed malware scan (ClamAV).
- **Roles.** Three roles with separate duties: the accountant prepares and submits, the company administrator approves and posts, and the platform administrator manages companies and users. Every API enforces sign-in, role and company scope.
- **Accounts and web.** Argon2 password hashing, TOTP multi-factor sign-in for administrators, company-level data isolation, an append-only audit trail, explicit CORS, and clickjacking, MIME-sniffing, referrer and permissions headers.
- **On-premises option.** With `AI_PROVIDERS=ollama`, the masked text goes to a model on the organisation's own network instead of a hosted provider, so nothing leaves the organisation.

Controls are reviewed against the OWASP Top 10 for LLM Applications and the NIST AI Risk Management Framework. Control-by-control status and test evidence: [`docs/AI_SECURITY.md`](docs/AI_SECURITY.md) and [`docs/SECURITY_TEST_RESULTS.md`](docs/SECURITY_TEST_RESULTS.md).

## Measured results (published runs)

| Target from the brief | Result |
|---|---|
| Manual data entry reduced by at least 70% | 91.8% of fields (85.7% of characters) no longer need typing, on 60 unseen documents ([`docs/ACCURACY_LOG.md`](docs/ACCURACY_LOG.md)) |
| At most 20 s per document | 6.1 s mean, 8.5 s at the 90th percentile |
| Field accuracy of at least 95% | 91.8% strict on the 60-document hold-out set (not met; no false fills) |
| Many documents at once | 50 concurrent uploads: all processed, none lost ([`docs/LOAD_TEST_2DEC.md`](docs/LOAD_TEST_2DEC.md)) |

## Architecture

| Layer | Technology |
|---|---|
| API and worker | One FastAPI process (`main.py`, `services/`), with an inline PostgreSQL job queue |
| Database | PostgreSQL (Neon in the hosted system); schema and migrations in `database/` |
| Reading | `pypdfium2` text layer and RapidOCR (PaddleOCR models) on the CPU |
| AI | Open-weight `gpt-oss-120b` through Groq, with Gemini as a fallback; masked text only |
| Hosting | Render (backend), Vercel (frontend), Neon (database) |
| Security | `security/` (AI guard, authentication, upload checks); see [Security and privacy](#security-and-privacy) |

## Run locally

```powershell
copy .env.example .env            # set DATABASE_URL and AUTH_SECRET (see docs/LOCALHOST.md)
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Full laptop setup: [`docs/LOCALHOST.md`](docs/LOCALHOST.md). Test, lint and type-check commands: [`AGENTS.md`](AGENTS.md#commands).
The system on one page: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Known limitations

AccordAI is a proof of concept built for user acceptance testing, not a production service.

- Field accuracy is 91.8% on unseen documents, below the 95% target. Most errors come from "PAID" stamps over totals and damaged scans; those documents go to a person.
- It runs on free AI tiers, so reading and Ask can be slow or rate-limited at busy times.
- A burst of many uploads is slow to acknowledge: in the 50-document test every file was processed, but 22 uploads took longer than the browser's 120-second wait.
- Production use would also need a secrets manager, encrypted storage and backups, shared rate limiting, malware scanning and alerting.
- Out of scope by design: tax calculation or filing, MyInvois submission, payments, live bank feeds and statutory reporting.

## Documentation

| Topic | Document |
|---|---|
| Developer guide (architecture, extraction flow, validation rules, APIs) | [`docs/DEVELOPER_GUIDE.md`](docs/DEVELOPER_GUIDE.md) |
| Staging server: the container stack and its restore drill | [`docs/DEPLOY_STAGING.md`](docs/DEPLOY_STAGING.md), specs [OPS-01](docs/specs/OPS-01-staging.md) and [OPS-05](docs/specs/OPS-05.md) |
| Hosted deployment and CI | [`docs/DEPLOY_UAT.md`](docs/DEPLOY_UAT.md), [`docs/CI_CD.md`](docs/CI_CD.md) |
| Accuracy, load and assistant evaluation | [`docs/ACCURACY_LOG.md`](docs/ACCURACY_LOG.md), [`docs/LOAD_TEST_2DEC.md`](docs/LOAD_TEST_2DEC.md), [`docs/ASSISTANT_EVAL.md`](docs/ASSISTANT_EVAL.md) |
| Security | [`docs/AI_SECURITY.md`](docs/AI_SECURITY.md), [`docs/SECURITY_TEST_RESULTS.md`](docs/SECURITY_TEST_RESULTS.md) |
| User acceptance testing | [`docs/UAT_PLAN.md`](docs/UAT_PLAN.md) |
| Plan and audits | [`docs/MASTER_PLAN.md`](docs/MASTER_PLAN.md), [`docs/AUDIT_2026-11-29.md`](docs/AUDIT_2026-11-29.md) |

## Earlier work (Sprints 1–2)

The first design and prototype work is kept in [`docs/archive/sprint1-2/`](docs/archive/sprint1-2/): the team notebook, the validation architecture and workflow, the exception taxonomy, the canonical accounting record schema and the first extraction baseline. The full October 2026 codebase is preserved at tag [`archive/sprint1-2`](https://github.com/2RoR2/Accounting_Intelligence_Backend/tree/archive/sprint1-2).

## Branches

- `main`: released code. `v1.0-final-demo` is the build shown on 2 Dec 2026.
- `features`: integration branch for ongoing work. Changes reach `main` through a release.

## Team

| Member | Areas of work |
|---|---|
| Jonathan | Team lead; system architecture, backend and AI features; integration and hosting; evaluation and UAT (accuracy, load test, audit); demos and project management (Jira, Confluence, report templates) |
| Rachel | Cybersecurity; integration, repository and hosting (Render, Vercel); bug fixes and interface improvements |
| Angeline | UX and interface design |
| Aina | Scrum Master; validation and anomaly review |
| Aleeya | Ledger and data; Neon database |

Integration and hosting were shared by Jonathan and Rachel.

Built with the accountants at SAIC. Not tax advice; AccordAI does not calculate tax or submit to MyInvois.
