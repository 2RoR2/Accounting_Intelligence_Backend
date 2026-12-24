# Runbook

What to do when something goes wrong with the hosted system, and the routine checks that make the bad days
shorter: backups, the weekly copy and the restore drill. OPS-03 (`docs/specs/OPS-03.md`). Deploying is in
[DEPLOY_UAT.md](DEPLOY_UAT.md); this page points there rather than repeating it. The staging server, its container
stack and its backups are in [DEPLOY_STAGING.md](DEPLOY_STAGING.md) ([OPS-01](specs/OPS-01-staging.md),
[OPS-05](specs/OPS-05.md)).

The hosted system holds synthetic data only (`docs/adr/0005-synthetic-data-only.md`). Every procedure here is
still followed as if it did not: the habits are the point.

| Section | When |
|---|---|
| [1. Who is told](#1-who-is-told) | Any incident |
| [2. Backups: what Jonathan sets up](#2-backups-what-jonathan-sets-up) | Once, before backups run |
| [3. Checking last night's backup](#3-checking-last-nights-backup) | Each morning, or after a red run |
| [4. The weekly copy](#4-the-weekly-copy) | Each week |
| [5. The restore drill](#5-the-restore-drill) | Each week with the copy; at least monthly |
| [6. Restoring for real](#6-restoring-for-real) | The database is lost or damaged |
| [7. Rolling back a deploy](#7-rolling-back-a-deploy) | A deploy broke something |
| [8. Stopping the agents](#8-stopping-the-agents) | An agent misbehaves |
| [9. Rotating a secret](#9-rotating-a-secret) | A secret leaked, or a person left |
| [10. A spent Groq allowance](#10-a-spent-groq-allowance) | AI reading or Ask stops working |
| [11. A suspected breach](#11-a-suspected-breach) | Someone may have seen data they should not |
| [12. The documents bucket](#12-the-documents-bucket) | Uploaded files are lost or exposed |

## 1. Who is told

| Who | Role | Told about |
|---|---|---|
| Jonathan | Owner. Decides on every incident, deploys, holds every secret and the backup private key | Everything, first |
| The builder on duty | Investigates, prepares the fix, writes the record | What they are asked to fix |
| The team | Testers and developers | Anything that stops testing (downtime, a rollback, a reset of test data) |
| SAIC | The firm the system is built with | A suspected breach, or downtime during a session with them; Jonathan tells them |

- Tell Jonathan in the team chat as soon as you notice, with what you saw, when, and any request ID
  (`X-Request-ID` on every refusal). Do not wait until you understand it.
- Write the record as you go: date, time, what happened, what was done, by whom. A pull request that fixes the
  cause links to it.

## 2. Backups: what Jonathan sets up

The nightly job (`.github/workflows/backup.yml`, 02:40 Kuching time) dumps the database with `pg_dump`,
encrypts it to a public key, and stores it in an S3-compatible bucket away from Neon and Render. Until the
settings below exist, it ends green with the notice "Backups are not configured, so nothing was dumped" and the
names of the missing settings. Creating the settings is a secret change: only Jonathan does it.

### The choice: where the dumps are kept

The database is small (tens of MB). Fourteen nightly dumps fit any free tier below.

| | Cloudflare R2 | Backblaze B2 |
|---|---|---|
| Free | 10 GB-month of storage each month | The first 10 GB of storage |
| Deletes after 14 days | Object lifecycle rule (objects go within about 24 hours of expiry) | Lifecycle rule |
| A leaked key cannot erase backups | Bucket lock (no deletion or overwrite for a set period). The object read-and-write token can delete, so the lock is what protects | An application key without `deleteFiles`, limited to the bucket; Object Lock as well if wanted |
| `BACKUP_S3_ENDPOINT` | `https://<account id>.r2.cloudflarestorage.com` | `https://s3.<region>.backblazeb2.com` |
| `BACKUP_S3_REGION` | `auto` (the default) | the bucket's region, for example `us-west-004` |

Recommendation: Backblaze B2, because its key can be made unable to delete. R2 is as good with a 14-day bucket
lock. Check the provider's current pricing page before signing up; these are the provider's documented terms
on 20 December 2026 ([R2 pricing](https://developers.cloudflare.com/r2/pricing/),
[R2 lifecycles](https://developers.cloudflare.com/r2/buckets/object-lifecycles/),
[R2 bucket locks](https://developers.cloudflare.com/r2/buckets/bucket-locks/),
[B2 key capabilities](https://www.backblaze.com/docs/cloud-storage-application-key-capabilities),
[B2 lifecycle rules](https://www.backblaze.com/docs/cloud-storage-lifecycle-rules)).

Not built, if neither suits: GitHub Actions artifacts with a 14-day retention need no new account, but anyone who
can read the repository can download them (still encrypted). That is a small change to the workflow.

### Steps

1. **The encryption key pair**, on Jonathan's machine in Git Bash (gpg asks for a passphrase):

   ```bash
   gpg --quick-generate-key "AccordAI backups" default default never
   gpg --armor --export "AccordAI backups" > accordai-backups-public.asc
   gpg --armor --export-secret-keys "AccordAI backups" > accordai-backups-PRIVATE.asc
   ```

   Keep the private key file and its passphrase in two places only Jonathan controls (for example the password
   manager and an offline drive), then delete the file from the working folder. Without it no backup can be
   read. The public key is not secret.
2. **A read-only database role** in the Neon console for the production branch: a role that can read every
   table (in PostgreSQL 14 and later the built-in `pg_read_all_data` role gives that). If Neon refuses that
   grant, use the owner role and note it here. Copy the **direct** connection string, not the pooled one: the
   dump and the row counts share one snapshot, which a pooler cannot carry.
3. **The bucket** at the chosen store: private, with a lifecycle rule that deletes objects under the prefix
   after 14 days (and on R2 a 14-day bucket lock). A key limited to that bucket that can write and list (and, on
   B2, not delete).
4. **The settings**, in GitHub: Settings > Secrets and variables > Actions.

   | Kind | Name | Value |
   |---|---|---|
   | Secret | `BACKUP_DATABASE_URL` | the direct connection string of step 2 |
   | Secret | `BACKUP_S3_ACCESS_KEY_ID` | the bucket key's id |
   | Secret | `BACKUP_S3_SECRET_ACCESS_KEY` | the bucket key's secret |
   | Variable | `BACKUP_GPG_PUBLIC_KEY` | the whole of `accordai-backups-public.asc` |
   | Variable | `BACKUP_S3_URI` | `s3://<bucket>/<prefix>`, for example `s3://accordai-backups/neon` |
   | Variable | `BACKUP_S3_ENDPOINT` | the endpoint in the table above |
   | Variable | `BACKUP_S3_REGION` | only for B2 |
   | Variable | `BACKUP_PG_MAJOR` | only when Neon's PostgreSQL is not 16: its major version. Keep it equal to Neon's |

5. Run the workflow by hand (Actions > Nightly database backup > Run workflow) and check section 3. Then run
   the drill on that backup (section 5) and record it.

## 3. Checking last night's backup

- Actions > Nightly database backup: the last run is green and its summary says "Stored accordai-…tar.gpg".
- "Backup skipped" means a setting is missing; the summary names it.
- A warning "older than 15 days are still stored" means the lifecycle rule is missing (section 2, step 3).
- A red run: open the failing step. `backup_db.sh` names what failed (connection, snapshot, `pg_dump`, the read
  back, encryption) without printing a URL or key. "could not export a snapshot" means the pooled connection
  string was used.

## 4. The weekly copy

Each Monday, one person pulls the newest backup to a team machine, so one copy is outside the store:

1. Download the newest `accordai-<time>.tar.gpg` and its `.sha256` from the store's dashboard (or with a
   read-only key Jonathan holds; the job's key is not used on laptops).
2. Keep it in a folder on an encrypted disk. Keep the last four; delete older ones.
3. Run the drill on it (section 5) and record the result.

## 5. The restore drill

`scripts/ops/restore_drill.sh` restores one backup into a new, empty database on a PostgreSQL on your own
machine, compares the row count of every table with the backup's manifest (counted in the dump's own snapshot),
runs the migration check (applies any migration the backup is missing, then checks the schema the API needs),
prints one result line and drops the drill database. It refuses any server that is not on your machine.

You need: Git Bash; PostgreSQL client tools and a server of the backup's major version or newer. Restore into a
server at least as new as the dump, with a `pg_restore` no newer than that server: `pg_restore` 17 writes settings
(`transaction_timeout`) that PostgreSQL 16 rejects. The drill checks both and stops with `result=FAIL at version`
before it creates anything (it prints the `pg_dump` version from the manifest); the repository's `.venv` (for the migration check); the private
key in your gpg keyring (`gpg --import accordai-backups-PRIVATE.asc`, once).

```bash
# a throwaway server matching Neon's version, on this machine only
docker run --rm -d --name drill-db -p 127.0.0.1:5434:5432 -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16
RESTORE_ADMIN_URL="postgresql://postgres@127.0.0.1:5434/postgres" \
PG_BIN="C:/Program Files/PostgreSQL/16/bin" \
DRILL_LOG=drill-log.txt \
bash scripts/ops/restore_drill.sh ~/accordai-backups/accordai-20261221T184001Z.tar.gpg
docker stop drill-db
```

The result line, for example
`drill 2026-12-19T20:10:45Z file=accordai-20261219T201022Z.tar.gpg duration=21s tables=108 rows=185 migrations_applied=0 result=PASS`
(times are UTC).
A failure says where: `checksum`, `decrypt` (wrong key or a damaged file), `manifest`, `restore`, `counts` (the
differing tables are listed), `migrations`. Copy the line into the record below.

### Drill record

| Date | Backup | Who | Duration | Result | Notes |
|---|---|---|---|---|---|
| 2026-12-20 (04:10 Kuching) | synthetic local database (3 companies, 108 tables, 185 rows), dumped minutes before | OPS-03 builder | 21 s | PASS | Proof of the scripts on PostgreSQL 18 on a laptop; not the production database |
| 2026-12-20 (04:11 Kuching) | the same backup with 16 bytes changed in the middle | OPS-03 builder | 1 s | FAIL at decrypt, as intended | The checksum was recomputed so that decryption itself had to catch it |
| | first production backup | | | | After section 2 is done |

## 6. Restoring for real

First choice: Neon's own restore, which is faster and keeps everything Neon holds. In the Neon console, restore
the branch to a time before the damage (within the plan's restore window); [DEPLOY_UAT.md](DEPLOY_UAT.md),
section 6, has the steps. Use a backup from section 2 when Neon's history does not reach far enough, or the
project itself is gone.

Jonathan does these steps, from a private terminal on his machine:

1. Pause the Render service so nothing writes while you restore.
2. Create the new database (a new Neon branch or project) and copy its direct connection string.
3. Run the drill on the backup first (section 5). Restore only a backup that passes.
4. Decrypt and restore:

   ```bash
   mkdir restore && cd restore
   gpg -o backup.tar --decrypt ../accordai-<time>.tar.gpg
   tar -xf backup.tar          # manifest.txt and db.dump
   pg_restore --exit-on-error --no-owner --no-privileges -d "<new direct connection string>" db.dump
   ```

5. Set `DATABASE_URL` in Render to the new database and deploy: the pre-deploy `migrate` applies anything newer.
   Check `/api/health`, sign in, open a few documents.
6. Documents uploaded after the backup's time are in the bucket but not in the database (section 12): list them
   for the people affected. Delete the `restore` folder.

## 7. Rolling back a deploy

[DEPLOY_UAT.md](DEPLOY_UAT.md), section 6. In short: Render does not redeploy by itself, so a rollback is
**Manual Deploy > Deploy a specific commit** with the last known-good backend commit, and the matching frontend
commit in Vercel. Migrations only add, so an older backend runs on a newer schema. If the data must go back too,
see section 6 here.

## 8. Stopping the agents

What an agent can do today: propose. Every proposal waits for a person, because the placeholder policy
(`services/agents/policy.py`, AG-04) answers tier 3 for everything, and an agent can never approve its own or
anyone's proposal. There is no switch that stops agents yet; the kill switch comes with the policy packages.

Until then, to stop an agent:

1. Reject what it has pending: a local admin, in the approvals list (`GET /api/agents/actions?status=pending`,
   then `POST /api/agents/actions/<id>/reject` with a reason).
2. If it keeps proposing, roll back to a deploy without the agent's code (section 7).
3. Record what it proposed and why it was stopped. The agent log (`agent_actions`, `agent_action_events`) is
   hash-chained: do not edit or delete its rows.

## 9. Rotating a secret

Rotate when a secret may have been seen by someone who should not have it, when a person with access leaves,
and once a year. Jonathan does it.

1. Make the new value at the provider (Neon role password, bucket key, Brevo key, AI provider key) or generate it
   (`AUTH_SECRET`: at least 32 random characters).
2. Put it where it is used: Render's environment for the API, GitHub's Actions settings for the backup job.
   Never in a file in the repository.
3. Deploy by hand in Render (it does not redeploy by itself) and check `/api/health`.
4. Revoke the old value at the provider.
5. Record which secret, when and why (not the value).

Side effects:
- `AUTH_SECRET` signs sessions: everyone is signed out.
- `TOTP_ENCRYPTION_KEY` encrypts authenticator secrets: set the old value as `TOTP_ENCRYPTION_KEY_PREVIOUS` for
  the change, or people must enrol again.
- `BACKUP_GPG_PUBLIC_KEY`: keep the old private key until the last backup made with it has expired (14 days).
- The database password: update both `DATABASE_URL` in Render and `BACKUP_DATABASE_URL` in GitHub.

## 10. A spent Groq allowance

What people see: documents read without the AI step carry the issue "The text model could not be used
(AI_RATE_LIMITED)" and wait for manual review; Ask answers from the facts it gathered, or says it cannot answer
yet. Nothing is lost.

- A rate limit that resets within a minute is retried. A longer one (a spent daily allowance) fails at once and
  the next provider in `AI_PROVIDERS` is tried (`services/extraction/ai/text_llm.py`, `exhausted_limit`).
- The system's own cap is `AI_DAILY_LIMIT` per company per day (500 by default); hitting it gives
  `AI_DAILY_LIMIT_REACHED`.

What to do: tell the team (section 1); wait for the reset, or Jonathan adds a second provider to `AI_PROVIDERS`
in Render and deploys. Documents read in the meantime can be read again with AI once it is back.

## 11. A suspected breach

A breach is anyone seeing, changing or taking data they should not: another company's records, a leaked secret
that was used, an uploaded file exposed.

**Jonathan decides** whether it is a breach and who is notified. The person who noticed tells him at once
(section 1) and does not try to investigate alone.

1. **Contain.** Rotate the secret involved (section 9). If data is still leaking, pause the Render service.
2. **Keep the evidence.** Do not delete rows or logs. Note request IDs, times and the affected companies. The
   audit log and the agent log are evidence.
3. **The clock.** Under Malaysia's Personal Data Protection (Amendment) Act 2024, a breach of personal data is
   notified to the Personal Data Protection Commissioner within **72 hours** of becoming aware of it, and the
   people affected within 7 days after that when it is likely to cause them significant harm (plan reference
   `[196]`). Write down the time you became aware: the 72 hours start then.
4. **Tell SAIC** the same day if anything of theirs may be involved.
5. **Record** what happened, what data, who was affected, what was done and when. Fix the cause in a pull
   request that links to the record.

The hosted system holds synthetic data only, so a breach of it should not involve personal data. Real personal
data in the hosted system is itself an incident under ADR 0005: remove it and follow this section.

## 12. The documents bucket

Uploaded files are in the object store (`S3_BUCKET`), not in the database, so the nightly dump does not hold
them. A restored database lists documents whose files the bucket must still have.

How it is protected now: the bucket is private and the API's key is limited to it ([DEPLOY_UAT.md](DEPLOY_UAT.md),
section 2, step 3). Which provider hosts it is not recorded in the repository, and the builder did not open any
hosted console (OPS-03 never connects to hosted services). Jonathan to confirm, and write the answers here:

| Check | Answer |
|---|---|
| Provider and bucket region | |
| Public access is off | |
| Versioning, or object lock, keeps deleted or overwritten files for a time (R2 offers bucket locks; B2 offers Object Lock and keeps file versions) | |
| The API's key can reach only this bucket | |
| Who else holds a key to it | |

If a file is lost and the bucket keeps versions, restore the version from the provider's console. If it does not,
the file is gone: the document's row stays, and the person who uploaded it uploads it again.
