# 0001. The job queue is a PostgreSQL table run inside the API process

- Status: built (commit `ad0b70a`, 14 November 2026)
- Date: 2026-11-14
- Decided by: the team, in the Phase 0 slimming; recorded in `docs/UPGRADE_PHASE0.md`

## Context

Reading a document used three hosted processes: the API, a Redis + RQ worker and a queue supervisor. The
hosted plan gives one small web service (512 MB on Render), and Redis was one more service to pay for, run
and secure. The job rules that matter (reserve, claim, lease, fence, recover) already lived in PostgreSQL in
the `pending_jobs` table.

## Decision

`QUEUE_BACKEND=inline` is the default. The API process claims jobs from `pending_jobs` and runs extraction on
a small thread pool, with a supervisor thread that dispatches and recovers stale leases
(`services/queue/inline.py`). Redis + RQ stays available behind `QUEUE_BACKEND=rq`,
`requirements-rq.txt` and the `rq` profile in `docker-compose.yml`.

## Consequences

- One service to deploy and one database to back up. No Redis on Render.
- OCR and agent jobs share the one process and its memory, so they take turns; a burst of uploads queues in
  the database instead of failing (`docs/LOAD_TEST_2DEC.md`).
- A restart drops jobs that were running in memory; the supervisor recovers them from their lease on start.
- The older test suites still run on the RQ path: `tests/conftest.py` sets the RQ default unless a test is
  marked `runtime_defaults`.
