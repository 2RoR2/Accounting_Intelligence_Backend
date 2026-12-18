# Architecture: AccordAI on one page

AccordAI reads accounting documents for small Malaysian companies, keeps their books and helps accountants
review them. This page is the map. Decisions and their reasons are in [docs/adr/](adr/); the hosted set-up is
in [DEPLOY_UAT.md](DEPLOY_UAT.md), the pipeline in [CI_CD.md](CI_CD.md), and the newer API areas in
[docs/api/](api/).

## Two repositories, five hosts

| Piece | Where | Notes |
|---|---|---|
| Frontend (Next.js) | Vercel, from the frontend repository | Sends every `/api/*` call to the backend; the browser sees one origin |
| Backend (FastAPI, this repository) | Render, one web service from `render.yaml` | One process: the API, the job queue and document reading |
| Database (PostgreSQL) | Neon | Schema in `database/PostgreSQL Database schema.sql`, changes in `database/migrations/` |
| Uploaded files | An S3-compatible bucket (`database/object_storage/object_store.py`) | On a laptop, `storage/` instead when `S3_BUCKET` is empty |
| Email (sign-in codes, invitations) | Brevo, or SMTP (`services/email/`, `services/notifications/`) | |
| Model provider | `openai/gpt-oss-120b` through Groq, Gemini as fallback (`services/extraction/ai/text_llm.py`) | Off unless switched on; masked text only |

Render runs `python services/admin/manage.py migrate` before each deploy. Deploys are started by a person.

## The path of one request

1. The browser calls `/api/...` with the session cookie. Writes also carry `X-Requested-With` and the
   `Origin` header.
2. The `protect_requests` middleware in `main.py` refuses a write from another origin, and for a super admin
   on financial routes checks the support session.
3. The handler in `services/routes/<area>/routes.py` calls `require_workspace_user(request, roles)`, which
   reads the `ai_access` cookie and joins `web_sessions`, `users` and `tenants`.
4. The handler opens `with connect() as db:` (`database/connection.py`) and runs SQL that filters by
   `tenant_id`, then returns a dict that FastAPI serialises.

**How a company is identified.** From the signed-in user's `tenant_id`, through `tenant_scope(user)` in
`main.py`. A super admin has no company of their own and works in one only through a logged support session
(`X-Support-Session`). PostgreSQL has no row-level security here, so every query must filter by company.

**The route registry.** `main.py` holds the app, the middleware and the session helpers. Each area registers
its routes in `services/routes/registry.py` (about 300 routes). `services/routes/idempotency.py` makes
retried writes safe.

## Jobs and reading

**The queue** is the `pending_jobs` table, run inside the API process (`services/queue/inline.py`): worker
threads claim jobs under a lease, and a supervisor thread dispatches them and recovers stale ones after a
restart. The supervisor polls only while a job is open; an idle API sends the database no query, so Neon can
scale it to zero, and `/api/health` never touches the database ([OPS-01](specs/OPS-01.md)). Redis and RQ remain behind `QUEUE_BACKEND=rq` ([ADR 0001](adr/0001-inline-postgres-queue.md)).

**Reading a document** (`services/extraction/lite/`, [ADR 0002](adr/0002-lite-reading-engine.md)). The
upload is checked and stored, and a job is queued. The job takes a digital PDF's own text layer, or reads a
scan or photo with RapidOCR on the CPU. Rules then map the text to fields. If `AI_EXTRACTION=text`, a hosted
model also receives the OCR text with emails, phone numbers, identity and account numbers masked
(`services/extraction/lite/privacy.py`); a value it returns is used only when it is found printed in the OCR
rows (`services/extraction/lite/structure.py`). Validation rules (`validation/`) raise exceptions, and a
person reviews, corrects and approves. Nothing is approved or posted automatically.

## Where each part lives

| Folder | Holds |
|---|---|
| `main.py` | The app, CORS, middleware, session and company helpers, shared inputs |
| `services/routes/` | Every HTTP handler, by area (documents, review, accounting, bank, erp, reporting, admin, ...) |
| `services/extraction/` | The reading pipeline: `lite/` (default), `ai/` (model client), `ocr/`, `parsing/`, `persistence/` |
| `services/queue/` | The inline queue, leases and recovery; the legacy RQ worker |
| `services/assistant/` | Ask AccordAI: questions over the books, with refusals |
| `services/insights/`, `services/anomalies/`, `services/close/`, `services/collections/` | The AI Inbox, checks, month-end close and collections |
| `services/review/`, `services/bank/`, `services/imports/` | Review lanes, bank matching, CSV imports |
| `services/admin/` | The command line in `services/admin/manage.py`: migrate, seeds, demo companies, test users |
| `security/` | Passwords, sessions, TOTP, upload checks, AI and assistant guards |
| `validation/` | Document rules, bank, vendor and purchase-order matching, transaction checks |
| `database/` | Connection, schema, migrations, object storage, demo SQL |
| `ai/`, `evaluation/`, `scripts/` | Labelled documents and the synthetic generator, results, benchmarks |
| `tests/` | `unit/`, `integration/` (PostgreSQL), `extraction/`, `acceptance/`, `live/` |

## What is not built

- Agents that prepare and propose work, the policy that decides what they may do, and their log. They are
  planned ([ADR 0003](adr/0003-agents-are-users.md), [ADR 0004](adr/0004-model-proposes-rules-decide-code-acts.md)).
- Retrieval over company documents (RAG). Real backups and a restore drill (`POST /api/backups` only records
  a request). Searchable logs, error reports and alerts.
- Billing, plans and payments; tax computation or filing; payment initiation; live posting to another ERP.
- Real client data: everything runs on synthetic data until SAIC approves a host
  ([ADR 0005](adr/0005-synthetic-data-only.md)).
