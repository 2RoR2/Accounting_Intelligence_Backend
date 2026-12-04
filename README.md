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
| Security | Argon2 passwords, TOTP MFA for administrators, tenant isolation, prompt-injection and upload guards (`security/`) |

## Run locally

```powershell
copy .env.example .env            # set DATABASE_URL and AUTH_SECRET (see docs/LOCALHOST.md)
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Full laptop setup: [`docs/LOCALHOST.md`](docs/LOCALHOST.md). Tests: `pip install -r requirements-dev.txt`, then `python -m pytest tests -q`.

## Documentation

| Topic | Document |
|---|---|
| Developer guide (architecture, extraction flow, validation rules, APIs) | [`docs/DEVELOPER_GUIDE.md`](docs/DEVELOPER_GUIDE.md) |
| Hosted deployment and CI | [`docs/DEPLOY_UAT.md`](docs/DEPLOY_UAT.md), [`docs/CI_CD.md`](docs/CI_CD.md) |
| Accuracy, load and assistant evaluation | [`docs/ACCURACY_LOG.md`](docs/ACCURACY_LOG.md), [`docs/LOAD_TEST_2DEC.md`](docs/LOAD_TEST_2DEC.md), [`docs/ASSISTANT_EVAL.md`](docs/ASSISTANT_EVAL.md) |
| Security | [`docs/AI_SECURITY.md`](docs/AI_SECURITY.md), [`docs/SECURITY_TEST_RESULTS.md`](docs/SECURITY_TEST_RESULTS.md) |
| User acceptance testing | [`docs/UAT_PLAN.md`](docs/UAT_PLAN.md) |
| Plan and audits | [`docs/MASTER_PLAN.md`](docs/MASTER_PLAN.md), [`docs/AUDIT_2026-11-29.md`](docs/AUDIT_2026-11-29.md) |

## Branches

- `main`: released code. `v1.0-final-demo` is the build shown on 2 Dec 2026.
- `features`: integration branch for ongoing work. Changes reach `main` through a release.

## Team

| Member | Role |
|---|---|
| Jonathan | Team lead; backend, AI features and integration |
| Rachel | Cybersecurity |
| Angeline | UX and interface design |
| Aina | Scrum Master; validation and OCR |
| Aleeya | Ledger and data |

Built with the accountants at SAIC. Not tax advice; AccordAI does not calculate tax or submit to MyInvois.
