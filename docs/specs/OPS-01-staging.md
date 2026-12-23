# OPS-01 · Portable container profile and staging host

This is the plan's OPS-01. `docs/specs/OPS-01.md` is an older spec for other work (letting an idle API leave the
database alone) that reused the ID. It is not touched here; see question 1 below.

The guide for people who run it: [docs/DEPLOY_STAGING.md](../DEPLOY_STAGING.md).

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`)

- Goal: run the same image on a larger host. Moves no tier.
- Touches: new `deploy/` folder (compose file for API, Postgres and HTTPS proxy; example environment file;
  build-and-smoke script; seed script); new `docs/DEPLOY_STAGING.md`; optionally a new scheduled workflow file for the
  uptime check. `Dockerfile` only if the Arm build needs it. `render.yaml`: declare `AI_ASSIST`, with its value kept in
  the dashboard. Section 12's table adds: pin the base image by digest.
- Needs: SEC-02 (merged). The first target is the MSI Katana with Docker Desktop.
- Done when: the image builds and passes one OCR run on the Katana, and on an Arm machine too if the Oracle account
  opens; all secrets come from environment variables; a 512 MB memory cap can be switched on to reproduce the Render
  profile; the host can be rebuilt from the repository in under an hour; an outside uptime check reports a stopped
  server, where the host is meant to be always on; no paid upgrade is needed; the document says demo data only, how to
  move to another account, and how SAIC would run the same image itself.
- Measure: OCR peak memory with and without the cap; rebuild time.

## What was built

| File | What it is for |
|---|---|
| `deploy/compose.yaml` | API, PostgreSQL 16 and the Caddy HTTPS proxy, plus two profiles: `tools` (seeding, internal network only) and `smoke` |
| `deploy/Caddyfile`, `deploy/staging.env.example` | Proxy settings; every setting by name, with no value for a secret |
| `deploy/build-smoke.ps1`, `deploy/smoke.py` | Build, start a throwaway stack, read two generated image-only invoices through the proxy, measure memory, remove the stack |
| `deploy/seed.ps1` | Loads the made-up demo companies; a dry run unless told otherwise |
| `deploy/uptime-probe.sh`, `.github/workflows/staging-uptime.yml` | Outside check; the workflow starts by hand only, and its schedule is commented out |
| `docs/DEPLOY_STAGING.md` | Setting up, moving to another account, how SAIC would run it, backups, rebuilding |
| `tests/unit/ops/test_staging_profile.py` | Pins the rules above: no secret has a default, digests are pinned, the schedule is off, nothing is public by default |

## Decisions made while building

1. **The cap is one setting.** `ACCORDAI_API_MEMORY=512m` and `ACCORDAI_API_CPUS=0.5` reproduce the Render profile; `0` means
   no limit. Swap is set equal to memory, so the cap cannot be hidden by swapping.
2. **Memory is sampled from a second container** that shares the API's process list, as proportional set size (PSS).
   Sampling from inside the API container would count against the cap being measured.
3. **`APP_ENV=test` on staging.** `production` demands object storage and a TLS database, which a one-machine stack does
   not have; `development` opens the API docs page.
4. **Secrets come only from environment variables.** The stack refuses to start without the database password, the
   sign-in secret and the two-factor key. AI and email are off unless switched on.
5. **Ports listen on 127.0.0.1 by default.** Opening them to a network is a deliberate edit by the owner.
6. **Seeding asks the operator.** `seed-world` treats the Compose host name `db` as remote and wants written consent.
   The script passes that on only when the operator types it.
7. **The smoke script checks for room first** (1.5 GB of free memory, 5 GB of disk) and stops before starting anything.

## Differences from the package's "Touches" list

- `Dockerfile`: the base image is pinned by digest (section 12's table asks for it). One line was added,
  `mkdir -p /app/storage`, so a mounted volume is writable by the image's non-root user. No Arm change was made.
- `.dockerignore`: `deploy/` and nested `.env` files are kept out of the image.
- `deploy/smoke.py`, `deploy/uptime-probe.sh`, `deploy/Caddyfile`: helpers of the listed scripts, inside `deploy/`.
- `tests/unit/ops/test_staging_profile.py`: the package names no test file.
