# SPK-01 · An evidence pack for a bank reconciliation (spike)

Throwaway prototype. The application never imports anything in this folder. The result and what it decides for
EVD-01 are in [docs/spikes/SPK-01.md](../../../docs/spikes/SPK-01.md).

| File | What it does |
|---|---|
| `pack.py` | `snapshot` reads one reconciliation inside the caller's read-only transaction: the existing `report_pack.bank_reconciliation` report, plus the statement lines and bank-ledger entries behind it, traced line by line with the report's own rules (and refused if the trace disagrees with the report). `build_pack` turns the snapshot into the one-page PDF and the Excel working paper. No clock, no randomness, no model. |
| `verify.py` | Measure 1 by code. Opens the workbook from its bytes and works out its live formulas with a small evaluator; reads the page's text back from the PDF content stream; compares every figure with the report's. |
| `scale_seed.py` | A clearly synthetic second company with one December of 500 statement lines, for measure 3. Journals go through the existing `record_journal`. |
| `run_spike.py` | The harness: makes a throwaway database on a loopback server, seeds KNT and the 500-line company, builds and measures both packs, writes `results/` and drops the database. |
| `test_pack.py` | Database-free tests of the builder and the checker on a synthetic snapshot. |
| `results/` | `summary.json` (the four measures), `figure_checks.json` (every comparison), the KNT 23 November 2026 pack (`knt_2026-11_pack.pdf`, `.xlsx`, a picture of the page) and the 500-line page. |

## Running it

Only against a PostgreSQL server on your own machine. The harness refuses any address that is not `127.0.0.1` or
`localhost`, creates its own `spk01_<random>` database there, and drops it at the end (`--keep` keeps it). It sets
the application's settings for its own process only (a random `AUTH_SECRET`, `APP_ENV=development`, no S3) and
reads no `.env`.

```powershell
# the Docker database from AGENTS.md, or any local PostgreSQL; the user needs CREATE DATABASE
docker compose up -d db
.venv\Scripts\python evaluation\spikes\spk01_evidence_pack\run_spike.py --admin-url "postgresql://postgres:<DB_PASSWORD>@127.0.0.1:5433/postgres" --runs 20

# the database-free tests
.venv\Scripts\python -m pytest evaluation/spikes/spk01_evidence_pack/test_pack.py -q -p no:cacheprovider
```

Loading the schema and seeding KNT takes a few minutes; the packs take well under a second each. The command
prints the four measures and exits 1 if a measure that code can check failed.

## Re-perform it (measure 2, needs a person: not done yet)

Measure 2 is that a teammate who did not build the pack re-performs the reconciliation from the pack alone in
10 minutes or less and reaches the same difference. Code cannot do this; nobody has done it yet.

1. Give the teammate `results/knt_2026-11_pack.pdf` and `results/knt_2026-11_pack.xlsx` and nothing else: no access
   to the application, the database or this folder.
2. They follow the workbook's `Re-perform` sheet (eight steps: filter, add, compare, and spot-check three lines
   cleared by date and amount), using the spreadsheet's own filter and sum, or a calculator.
3. Time it from opening the files to writing down the difference.
4. Record in `docs/spikes/SPK-01.md`: who (a role, not a name, is enough), the minutes taken, the difference they
   reached, and anything they could not find in the pack. Pass: 10 minutes or less and a difference of 0.00, which
   is the report's.
