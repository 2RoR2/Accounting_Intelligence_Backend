# OPS-03 · Backups, a restore drill and the runbook

Plan: `docs/plan/agentic_ai_brainstorm.md`, OPS-03 (approved 17 December; decided 17 December, 4.11).

## Package text

- Goal and tier: a lost database can be brought back, and that has been tried (13.2). Moves no tier.
- Touches: new `.github/workflows/backup.yml`, a file of its own and not the pipeline file; new
  `scripts/ops/backup_db.sh`; new `scripts/ops/restore_drill.sh`; new `docs/RUNBOOK.md`;
  `services/routes/reporting/routes.py` (the three backup routes only; after SEC-04).
- Needs: SEC-04 first on the routes file (merged). Jonathan chooses where the dumps are kept and authorises the
  secret for it, because that is a secret change.
- Done when: a nightly job dumps the database with `pg_dump`, encrypts the file and stores it away from the
  database's host, keeping 14 days; a second copy is pulled to a team machine each week, by hand, as a step in
  the runbook; the drill restores the newest dump into an empty database, runs the migration check and compares
  row counts for the main tables; the drill's date, duration and result are written in the runbook; the backup
  routes show the real runs or are removed, and the builder shows which (no screen calls them today); the
  runbook covers who is told, rolling back a deploy, stopping the agents, restoring, rotating a secret, a spent
  Groq allowance, and a suspected breach with who decides and the 72-hour clock.
- Measure: the drill passes on a dump taken that day, and fails on a damaged one.
- Limit: uploaded documents are in object storage and not in the database. The runbook says how that bucket is
  protected, and the builder confirms what the provider offers.
- Decided (relayed), 17 December: the dumps go to a private store on a free tier that Jonathan creates. Setting
  the secret is still his step.
- Coordinator, 20 December: until the secrets for the storage target and the encryption key exist, the nightly
  workflow does nothing and succeeds with a clear notice. Never create or set a secret; describe the choice in
  the runbook. Prove dump, encrypt, restore and verify on local Postgres with synthetic data.

## What was built

### `scripts/ops/backup_db.sh`

- `preflight` names the settings that are missing (names only, never values) and exits 0. Under GitHub Actions it
  writes a `::notice`, a line in the job summary, and `configured=false` to the step output, so the later steps
  are skipped and the run is green.
- `dump <out-dir>`:
  1. opens one `REPEATABLE READ READ ONLY` transaction with `psql` and exports its snapshot;
  2. runs `pg_dump --format=custom --no-owner --no-privileges --snapshot=<that snapshot>`;
  3. counts the rows of every table in `public` inside the same transaction, so the counts are exactly what the
     dump holds;
  4. reads the whole archive back with `pg_restore` (every data block is decompressed);
  5. writes `manifest.txt` (format, time, server version, `pg_dump` version, the dump's SHA-256 and size, the key
     fingerprint and one `table <name> <rows>` line per table);
  6. packs `manifest.txt` and `db.dump` with `tar` and encrypts them with `gpg` to the backup public key;
  7. writes `accordai-<UTC time>.tar.gpg` and `accordai-<UTC time>.tar.gpg.sha256`. Nothing unencrypted is left:
     the work folder is made with `umask 077` and removed on exit.

### `scripts/ops/restore_drill.sh <backup.tar.gpg>`

1. checks the `.sha256` file when it is there;
2. decrypts with the private key (gpg asks for its passphrase) and unpacks;
3. checks the dump against the SHA-256 in the manifest;
3a. checks versions: the manifest's `pg_dump` major and this `pg_restore`'s major must not be newer than the
   target server's major (`server_version_num`). Otherwise it stops with `result=FAIL at version` and names all
   three, before it creates anything. An unreadable version is a failure too; nothing is guessed;
4. creates a new, empty database on a loopback PostgreSQL (`RESTORE_ADMIN_URL`; any other host is refused);
5. restores with `pg_restore --exit-on-error --no-owner --no-privileges`;
6. compares the row count of every table with the manifest, the main tables named in the output;
7. runs the migration check: `apply_migrations` from `database/schema_compatibility.py`, which applies any
   migration the dump is missing and then runs `check_runtime_schema`;
8. prints one result line (date, file, duration, tables, rows, migrations applied, PASS or FAIL with the failing
   step), appends it to `DRILL_LOG` when set, and drops the drill database unless `KEEP_RESTORED=1`.

### `.github/workflows/backup.yml`

- Nightly at 18:40 UTC (02:40 in Kuching) and by hand (`workflow_dispatch`). `permissions: contents: read`; one
  run at a time; 30-minute limit.
- After the checkout, the first step is `backup_db.sh preflight`. With any setting missing it ends there, green, with the notice.
- Otherwise: installs the PostgreSQL client of `BACKUP_PG_MAJOR` (default 16) from the PostgreSQL apt
  repository, dumps, uploads both files with the AWS CLI to the S3-compatible store, then lists the prefix and
  warns when a backup older than 15 days is still there (the 14-day lifecycle rule is missing).

### Routes

`POST /api/backups`, `GET /api/backups` and `GET /api/backups/{backup_id}` are removed (decision 2).

### `docs/RUNBOOK.md`

Who is told; the backup settings Jonathan creates and the choice of store; checking last night's run; the
weekly copy; the restore drill and its record; restoring for real; rolling back a deploy; stopping the agents;
rotating a secret; a spent Groq allowance; a suspected breach (who decides, the 72-hour clock); the documents
bucket.

## Decisions

1. **No secret is created or set, and the job is green without them.** `preflight` checks every setting the job
   needs and, when one is missing, the run ends with a notice naming it. Creating the bucket, the key pair, the
   read-only role and the GitHub settings is Jonathan's, in `docs/RUNBOOK.md` section 2.
2. **The three `/api/backups` routes are removed, not rebuilt.** `POST` only inserted a `queued` row in
   `backup_runs` that nothing ever picked up, so the list showed runs that never happened. No frontend screen
   calls them (the frontend's `requestBackup` export in `src/lib/api/workflow.service.ts` is unused). The real
   runs are in GitHub Actions. The `backup_runs` table stays: no data is dropped. `BackupInput` and the
   `/api/backups` entry in `main.py`'s route groups are outside the Touches (follow-ups 1 and 2).
3. **Encryption is gpg to a public key**, not a passphrase secret. The job holds only the public key (a GitHub
   variable, not a secret: it cannot decrypt), so a leak of the job's settings exposes no backup. The private key
   stays with Jonathan, offline. `backup_db.sh` refuses a key that holds a private part, or that cannot encrypt.
4. **Counts and dump come from one snapshot.** The row counts are taken in the transaction whose snapshot
   `pg_dump` uses, so the drill's comparison is exact, not "about the same". This needs the direct (unpooled)
   connection; the runbook and the error message say so.
5. **Retention is the store's lifecycle rule (14 days)**, not a delete step in the job. The job's key can then be
   one that cannot delete (B2), and a stolen key cannot erase the backups. The job warns when it sees a backup
   older than 15 days.
6. **The store is any S3-compatible bucket**, chosen by Jonathan. The runbook compares Cloudflare R2 and
   Backblaze B2 (free tiers, lifecycle rules, locks, key capabilities, from their documentation on 20 December)
   and recommends B2 for its no-delete key. GitHub artifacts are named as an option and not built.
7. **The drill restores only to a PostgreSQL on the same machine.** `RESTORE_ADMIN_URL` must be a
   `postgresql://` URL whose host is `127.0.0.1`, `localhost` or `::1`, with no `host`, `hostaddr` or `service`
   parameter; key=value connection strings are refused. The drill database is dropped on exit, pass or fail.
8. **The migration check is `apply_migrations`**, the same function `manage.py migrate` uses, so it applies what a
   restored old dump is missing and then runs `check_runtime_schema`. A dump taken today shows
   `migrations_applied=0`.
9. **The PostgreSQL client in the job is version `BACKUP_PG_MAJOR` (default 16)** from the PostgreSQL apt
   repository. The coordinator checked that the live Neon project runs PostgreSQL 16, and a dump made by `pg_dump` 17
   fails to restore into Neon 16 (`transaction_timeout`). Keep the variable equal to Neon's major version; the
   runbook says so. This package made no hosted connection.
10. **A test outside the Touches:** `tests/integration/test_backup_restore_postgres.py` runs the backup and the
    drill end to end on the disposable local database, so the measure is repeatable. It skips without
    `TEST_DATABASE_URL`, bash, gpg or the PostgreSQL client tools, so CI and laptops without them are unaffected.
    The two tests that restore also skip, with the reason, when `pg_restore` is newer than the server. CI's runner
    has client 17 and a PostgreSQL 16 service, and the drill refuses that. The version stage itself is tested on
    every machine, with a manifest that names a newer `pg_dump`.
11. **Two scripts in bash**, run by Git Bash on Windows and bash on the runner, because `pg_dump`, `gpg` and `tar`
    are command-line tools and the job runs on Linux. Python is used only for the URL check and the migration
    check.

## How it was checked

On this laptop: PostgreSQL 18.0 (server and client tools), Git Bash, gpg from Git for Windows, Python 3.13,
synthetic data only, 20 December (Kuching time).

**The measure, by hand.** A disposable source database built with `apply_migrations` and seeded with 3 synthetic
companies, 12 users and 60 audit-log rows, then `backup_db.sh dump` with a throwaway key pair:

```text
accordai-20261219T201022Z.tar.gpg   71,185 bytes, 108 tables, 185 rows, pg_dump 18.0
drill 2026-12-19T20:10:45Z file=accordai-20261219T201022Z.tar.gpg duration=21s tables=108 rows=185 migrations_applied=0 result=PASS
drill 2026-12-19T20:11:21Z file=damaged.tar.gpg duration=1s tables=- rows=- migrations_applied=- result=FAIL at decrypt
drill 2026-12-19T20:11:38Z file=altered.tar.gpg duration=15s tables=108 rows=186 migrations_applied=- result=FAIL at counts
```

`damaged` has 16 bytes inverted in the middle, with its `.sha256` recomputed so that decryption itself has to
catch it; `altered` has the manifest's `tenants` count changed from 3 to 4. A remote host, a `?host=` parameter and
a key=value string each gave `FAIL at target`. No `restore_drill_*` database was left behind. `preflight` with
nothing set printed the notice, wrote `configured=false` and exited 0. The PASS line is in `docs/RUNBOOK.md`'s
drill record.

**The same, as a test** (`tests/integration/test_backup_restore_postgres.py`, its own source database, 2 companies,
6 users, a key pair made for the run):

```text
TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55433/<scratch> PG_BIN="C:/Program Files/PostgreSQL/18/bin"   python -m pytest tests/integration/test_backup_restore_postgres.py -v
test_the_backup_routes_are_gone PASSED
test_preflight_without_settings_is_a_green_notice PASSED
test_the_drill_passes_on_a_dump_taken_today PASSED
test_the_drill_fails_on_a_damaged_backup_even_with_a_matching_checksum PASSED
test_the_drill_fails_when_a_row_count_differs PASSED
test_the_drill_refuses_a_server_that_is_not_on_this_machine[3 cases] PASSED
test_the_backup_refuses_a_private_key PASSED
9 passed in 66.78s
```

**The workflow file** parses (PyYAML: triggers `schedule` and `workflow_dispatch`, `contents: read`, 7 steps).

**Lint:** `ruff check` passes on the new test. On `services/routes/reporting/routes.py` the findings are those of
`origin/features` less one (the removed `request_backup` had an unused `user`).

**RBAC-01** (merged into `features` as #127 after this was opened): `origin/features` (`2c34fdb`) merged in, and
the three `/api/backups` rows deleted from `security/role_matrix/reporting.routes.toml`, so the no-stale-row check
passes.

```text
python -m pytest tests/integration/test_role_matrix_postgres.py tests/integration/test_backup_restore_postgres.py -q
22 passed in 54.29s
```

FULLSUITE_PENDING

## Not tested

- The workflow on GitHub: it has not run. Its YAML parses and its gate was run locally with the variables it
  sets. The first manual run (runbook section 2, step 5) is the test.
- Upload, listing and the retention warning against a real R2 or B2 bucket (no hosted service in this package).
- The live Neon database: its version, a read-only role, and the dump's size and time.
- `pg_dump` 17 against the local data: the proof used PostgreSQL 18 (server and client), the version on this
  laptop.
- A restore into Neon (runbook section 6), which is Jonathan's step.
- The weekly copy (a manual step).

## Follow-ups

1. `main.py`: remove `BackupInput` (now unused) and the `("/api/backups", "System Operations")` route-group entry.
2. `docs/ARCHITECTURE.md` and `docs/ACCOUNTANT_FUNCTION_AUDIT.md` still mention the backup routes.
3. The frontend: remove the unused `requestBackup` export.
4. `backup_runs`: drop the table in a later, deliberate migration if nothing will use it (this package drops no
   data).
5. Record the documents bucket's provider and protection in `docs/RUNBOOK.md` section 12 (Jonathan).
6. None for RBAC-01: the three matrix rows of the removed routes were deleted here.
