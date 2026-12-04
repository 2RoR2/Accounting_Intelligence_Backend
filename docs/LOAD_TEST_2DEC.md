# 50-document load test and first-pass exception rate (run 1 Dec 2026, for the 2 Dec demo)

Evidence for success criteria SC5 (many documents at once, none lost) and SC4 (first-pass exception rate below 10%,
every exception routed). One run, measured as it came out, with no documents dropped, rules changed or re-runs.

**Where it ran.** This was a **local backend on a Neon copy of UAT, not the Render instance**. The `features` code
(05c86e8) ran on a Windows laptop against a new Neon branch, `loadtest-2dec`, created from the `uat` branch. The hosted
`uat` database and the Render service were not touched and nothing was deployed.

## Results

| Criterion | Measured | Verdict |
|---|---|---|
| SC5: 50 concurrent submissions, none lost | 50 uploads started within 0.063 s. **All 50 were stored exactly once and all 50 were read to a final status** (26 extracted, 24 exception, 0 failed). 0 lost, 0 stuck, 0 duplicated: each document has 1 job, 1 attempt, 1 dispatch and 1 extraction run, and every job ended `succeeded`. | **Met for durability.** **Not met for responsiveness:** the server accepted uploads one at a time (about 4 s each), so 22 of 50 requests got no reply within the 120 s client timeout, which is the same timeout the web app uses. Those 22 were still stored and read. |
| Queue drain | **925.6 s (15.4 min)** from the first stored upload to the last result (server timestamps). Uploads finished arriving after 201.9 s. | One worker, as on Render. |
| Processing time per document (`documents.processing_seconds`, n = 50) | mean 12.62 s, **median 9.73 s, p90 17.65 s**, p95 42.81 s, max 47.22 s, min 5.60 s. PDFs (26): mean 9.99 s. JPGs (24): mean 15.47 s. | |
| Wait from upload to result | median 352 s, p90 672 s, max 730 s | Most of this is queueing behind one worker. |
| Backend memory | idle 107 MB before the burst; **peak working set 300 MB** | Below Render's 512 MB. This is the Windows working set, not Linux RSS, and the laptop was not capped at 512 MB or 0.5 CPU. |
| SC4: first-pass exception rate | **24 / 50 = 48.0%** (the app's own `/api/reports/workload` figure for the company: status just before the first human touch) | **Not met** (target < 10%). |
| SC4: every exception routed | **24 / 24** exception documents are in `exception` status with at least one open exception row with a reason message, read back through the app's `/api/exceptions` list. | **Met.** |

Full machine-readable results: `evaluation/load-test-2dec-all50.json` (all 50 documents, per-document status, seconds
and exception rows) and `evaluation/load-test-2dec-upload-run.json` (the upload burst: HTTP results, request times,
the first 28 documents). After the run, the percentile summaries in both files were recomputed with the corrected
nearest-rank formula (PostgreSQL `percentile_disc`); each file carries a note saying so.

### Upload burst

| | |
|---|---|
| Requests started | 50, all within 0.063 s (asyncio + httpx, one connection each) |
| HTTP 201 within 120 s | 28 (first reply after 26.1 s; every request had a reply or a timeout by 122.4 s) |
| No reply within 120 s (client `ReadTimeout`) | 22: 12 supplier invoices, 6 receipts, 3 utility bills, 1 debit note |
| Of those 22, stored by the server anyway | 22 (found by SHA-256 of the stored file; the last was stored 201.9 s after the first) |
| HTTP errors (4xx/5xx) | 0 |
| Duplicate documents or jobs | 0 (50 rows, 50 distinct hashes, 50 jobs, 50 extraction runs) |

A browser user would have seen an upload error for those 22 files even though the files were kept and read. The web
app's upload timeout is also 120 s (`src/lib/api/client.ts`, FormData requests). The likely cause, not profiled: the
upload handler (`services/routes/documents/routes.py`, `async def upload_document`) does its database work with
blocking psycopg calls on the event loop. With `DB_POOL_SIZE=0`, each call opens a new TLS connection, so concurrent
uploads run one after another. Here every round trip went from a laptop in Malaysia to Neon in Singapore. On Render,
which is in the same region as Neon, each upload should be faster, but that was **not measured**.

### Exceptions by code

A document can have several codes. Counts are documents.

| Code | Docs | What happened | Cause |
|---|---|---|---|
| EX-008 Supplier matching requires review | 16 | 12 receipts (high): the walk-in shop is not on the company's supplier list. 4 invoices (medium, `NO_MATCH`): OCR joined one supplier's name to the printed title, e.g. "…Pemborong Makanan Enterpris**NVOIS CUKAI / TAX INVOICE**" (one copy truncated to "Enterpris"), so it did not match the contact. | Receipts: company data (shops are never on the contact list). Invoices: extraction error on one supplier template. |
| EX-009 Purchase order not found | 6 | The invoice prints a PO number, but the company has no purchase orders. The pack, like `seed-demo-company`, creates none. | Company data |
| EX-001 Missing numeric value | 4 | A line-item quantity was not read. | Extraction |
| EX-003 Line maths | 1 | Line amount ≠ quantity × unit price (12.53 vs 62.65) on a misread line. | Extraction |
| EX-002 Document type unknown | 1 | Gemini returned a server error on all retries (`AI_PROVIDER_SERVER_ERROR`), so the type was not detected and the document went to manual review. | AI provider outage |
| DEBIT_NOTE-REQUIRED + NOTE-LINK | 1 | The supplier debit note must be linked to its original invoice. | Review step by design |

Per document, the 24 split as follows:

- **15** have only company-data causes: 12 receipts with EX-008, and 3 invoices whose only code is EX-009.
- **7** invoices involve an extraction error (EX-008 name merge, EX-001 or EX-003).
- **1** is the AI provider error.
- **1** is the debit note.

By document type:

| Type | Exceptions |
|---|---|
| Utility bills | **0 / 9** |
| Supplier invoices | 11 / 28 |
| Receipts | 12 / 12 |
| Debit note | 1 / 1 |

Type detection (`kind=auto`) matched the pack's type for 49 of 50 documents. The 50th is the one with the AI error.

Why SC4 is not met here: the biggest single cause, 12 of 24, is receipts from walk-in shops that are not on the
supplier list. The validator treats an unknown supplier as an exception that needs a decision, by design. The second
cause is purchase-order references with no purchase orders in the system. The 9.5% in the Sprint 3 report came from
21 documents of a different company and document set, so the two rates are not directly comparable.

## Method

1. **Branch and code.** I created the Neon branch `loadtest-2dec` (`br-super-fire-b33sesmr`, project "Accounting
   Intelligence") from `uat`. The worktree was reset to `origin/features` (05c86e8), and no application code was
   changed. The schema check passed against the branch.
2. **Test company.** I built "Cempedak Langsat Kafe Katering Sdn. Bhd." (the `fnb` pack of
   `ai/synthetic/company_pack.py`, default seed) on the branch with the building blocks of `manage.py
   seed-demo-company`: `ensure_company` (company plus accountant, local admin and super admin with generated
   passwords), the three accounting periods, and the chart of accounts (64 accounts), contacts (14) and opening
   balances (22) through the app's CSV import endpoints. `seed()` itself refuses a non-loopback database, so its
   functions were called directly against the disposable branch. Pack documents were **not** uploaded by the seed;
   the load test uploaded them. Passwords were kept in a local file outside the repository.
3. **Documents (fixed before any run).** Every purchase supplier invoice (28), utility bill (9) and receipt (12) of
   the pack, plus its one supplier debit note to reach 50. The pack structure always gives 49 of the first three
   kinds, whatever the seed. That makes 26 PDF and 24 JPG files, all addressed to the test company, with every
   invoice and bill from a supplier on its contact list and receipts from walk-in shops. The pack has no duplicate,
   tampered or fraud-trigger documents. The hold-out set was not used. Credit notes and sales documents were left out.
   - **Why not the tuning set:** the 50 tuning documents are each addressed to a different buyer (32 different
     company names). Uploaded into one company, the validator's addressee rule would flag almost every invoice and
     bill as "addressed to another company". That would measure the test set-up, not the product. The pack matches
     real use (a company's own purchase documents) and the method behind the earlier KNT figure.
4. **Run.** `scripts/load_test.py` signed in as the accountant through the API: `POST /api/auth/login`, then the
   emailed code, then `POST /api/auth/verify-mfa`. Email delivery pointed at the script's own TLS SMTP listener on
   127.0.0.1, so no email left the machine. The script then started all 50 `POST /api/documents` requests at once with
   `kind=auto&category=accounts_payable`, which is what the Inbox sends by default. It polled `GET /api/documents`
   every 5 s.
5. **Follow-up.** The first invocation tracked only the 28 documents that got a reply. After the run the script
   gained hash matching for client timeouts and an `--observe` mode, and a second invocation with `--observe` (no
   uploads) found all 50 by SHA-256 and confirmed every document was in a final status. Drain time, retries and
   duplicates were cross-checked with read-only SQL on the branch (`documents`, `document_status_history`,
   `pending_jobs`, `raw_extractions`, `exceptions`).

Reproduce (backend running with the configuration below):

```bash
python ai/synthetic/company_pack.py --company fnb --out <dir>
LOADTEST_PASSWORD=<accountant password> python scripts/load_test.py --base-url http://127.0.0.1:8791 \
  --email accountant@fnb.demo.test --pack <dir>/fnb --smtp-sink 127.0.0.1:465 --server-pid <uvicorn pid>
```

### Configuration (no secrets)

Same as `render.yaml` unless listed under "Local differences".

| Setting | Value |
|---|---|
| Process | one uvicorn process, `WEB_CONCURRENCY=1`; `QUEUE_BACKEND=inline`, `INLINE_WORKERS=1`, supervisor on, `QUEUE_DISPATCH_BATCH=50`, `INLINE_STALE_LEASE_SECONDS=90` |
| Extraction | `EXTRACTION_ENGINE=lite`, `OCR_THREADS=1`, `LITE_OCR_REC_BATCH=1`, `LITE_OCR_DET_SIDE=736`, `LITE_OCR_MAX_SIDE=1024`, `LITE_MAX_PAGES=10`, PP-OCRv6 small models, thread limits 1, `MALLOC_ARENA_MAX=2` |
| AI | `AI_EXTRACTION=text`, `AI_PREFILL=verified`, `AI_TIMEOUT_SECONDS=30`, `AI_MAX_RETRIES=2`, `AI_MAX_CONCURRENCY=2`, `AI_RESPONSE_FORMAT=json_object` |
| Database | `DB_POOL_SIZE=0`, Neon pooler endpoint of branch `loadtest-2dec` |

| Local differences from hosted | Why |
|---|---|
| Windows laptop, Python 3.13.7, no CPU or memory cap (hosted: Linux, Python 3.12.11, 0.5 CPU, 512 MB) | Local run |
| `AI_PROVIDERS=gemini` with the preset model (`gemini-3.5-flash-lite`), free tier (hosted: Groq `openai/gpt-oss-120b`) | Groq's free daily budget was in use by the parallel accuracy run. No DashScope/Qwen key was used. |
| `APP_ENV=development`, local file storage, `S3_BUCKET` empty | Production mode refuses uploads without object storage |
| `EMAIL_PROVIDER=smtp` to a loopback sink; Brevo key not loaded | Outbound email off |
| `QUEUE_TENANT_ID=<test company>` | The branch also holds a copy of the UAT company. Only the test company's jobs were taken (there were none waiting for other companies anyway). |
| Database reached over the internet from Malaysia (hosted: Render Singapore, same region as Neon) | Local run; it makes every database round trip slower than on Render |

## Limits

- One run of 50 documents. The numbers are not averaged over repeats.
- Local backend, not Render. Upload acceptance time and drain time depend on database latency and CPU, both of which
  differ on Render. The 300 MB peak is a Windows working set and is only indicative for Render's 512 MB.
- Gemini free tier instead of the hosted Groq model. One of 50 calls failed with a provider server error. Extraction
  results with Groq may differ.
- Synthetic documents (with "SYNTHETIC SAMPLE" printed on them), not client documents.
- The test company has contacts and opening balances but no purchase orders, products or supplier defaults. A company
  that keeps its purchase orders in the app, or adds the shops it buys from, would see fewer EX-009/EX-008 exceptions.
  That was **not measured** here.

## Follow-ups (not done here)

- Upload under burst: move the upload handler's blocking database work off the event loop (or make it a sync
  endpoint), then re-measure 50 concurrent uploads on Render or a Singapore host. The web app should also treat an
  upload timeout as "may have been stored" and check before reporting a failure.
- SC4: decide product-side how receipts from walk-in shops and PO references without purchase orders should be
  treated, then re-measure on a fresh document set. Do not re-run this set.

The Neon branch `loadtest-2dec` is left in place for inspection; deleting it is Jonathan's decision.
