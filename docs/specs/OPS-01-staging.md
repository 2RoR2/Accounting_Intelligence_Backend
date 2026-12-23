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

## How it was checked

All on Jonathan's laptop (MSI Katana, Windows 11, Docker 28.4.0, Compose 2.39.4, linux/amd64) on 23 December 2026, with
generated data. Each stack was removed afterwards.

**Measure 1: OCR memory.** `deploy\build-smoke.ps1 -SkipBuild -ApiCpus 0.5` with the two memory settings, one run each (the rebuild below is a second capped run, peak 278.2 MB):

| | 512 MB cap | No 512 MB cap (1,536 MB safety ceiling) |
|---|---|---|
| API at rest | 95.5 MB | 95.2 MB |
| Peak while reading, PNG | **270.5 MB** in 6.3 s | **267.6 MB** in 5.2 s |
| Peak while reading, scanned PDF | 258.5 MB in 6.4 s | 258.9 MB in 5.8 s |
| Three seconds after reading | 104 to 109 MB | 104 to 109 MB |
| Kernel's own peak for the container | 222 MB | 221 MB |
| Killed for memory, restarts | None | None |

- The first four rows are proportional set size, sampled every 0.1 s, so a shorter spike can be missed. The kernel's
  number is lower because it counts shared files differently. Use the higher one.
- The "no cap" run kept a 1.5 GB ceiling to protect a laptop that other work was using. The peak is far below it. A
  container created with the default setting (`0`) was inspected and has no memory limit; OCR was not run in it.
- These are two simple one-page invoices. OPS-02 measured about 320 to 330 MB with its own documents, so 270 MB is not a
  new worst case.
- Both files were read by OCR, with the invoice number and total correct, and left for a person to review
  (status `exception`). The second made-up company got 404 for the file.

**Measure 2: rebuild time.** **170 s, just under 3 minutes**, from a fresh clone with `-NoCache` and the 512 MB cap: build 118 s, start with
migrations 24 s, then OCR (peak 278.2 MB, both invoices read). The three base images were already on the laptop, and the
time leaves out the clone, installing Docker, filling in secrets and loading demo data.

| Other check | Result |
|---|---|
| Uptime probe, run from this laptop | Up: exit 0. API stopped: 502, exit 1. Proxy stopped as well: no answer, exit 1. Started again: exit 0 |
| Stop, then start on the same data | Ready again in 15 s; both documents still there |
| Backup commands of the guide's section 7 | Dump, copy and restore into an empty database gave the same row counts (4 counts compared); the documents archive was made and unpacked |
| Secrets | The three secrets were in no container log, image layer, image setting or script output |
| A missing secret | Compose stops and names it |
| Seeding, dry run | Listed the 3 demo companies and wrote nothing |
| Seeding with `-Apply` but without consent | Refused, exit 2, nothing written |
| `tests/unit/ops/test_staging_profile.py`, ruff | 15 passed; clean |

One fault was found and fixed on the way: the first drawn invoice had no `Qty` column, so OCR read it but the document
rules did not accept it as an invoice. The sample now has a normal item table. No reading code was changed.

## Not tested

- **Arm.** Not verified. The three pinned base images are published for Arm; nothing was built or run there.
- **A real always-on server**: no public address, public certificate or firewall was tried.
- **The uptime check from another machine**, its email, and the GitHub workflow itself. The workflow can only be started
  once it is on the default branch. The probe script was run only from the laptop that also ran the server, so the
  "outside check" part of "Done when" is prepared, not proved.
- **Loading the demo companies into this stack.** `seed-world` asks for Jonathan's approval for any database it sees as
  remote, so only the dry run and the refusal were run.
- **Signing in through a browser**, and a frontend pointed at this stack. The smoke test makes its own session.
- **Model calls and email** from this stack; both stayed off.
- **SAIC's production settings** (guide section 8): written from the start-up checks, not run.
- **The guide's Linux commands**, and the smoke script on Linux or PowerShell 7.
- **The full test suite** locally; the pull request's checks run it.

## Questions for the owner

Each was built with the recommended default, **for the owner to confirm**.

1. **Two packages are called OPS-01.** Recommended default: this one keeps the ID, because the plan uses it, and the older
   idle-database work (`docs/specs/OPS-01.md`) becomes OPS-04. Nothing was renamed.
2. **Which host first?** Recommended default: the Katana, for test sessions and demos. Oracle's free Arm server only if
   an account opens, after the smoke test passes there.
3. **Which outside check?** Recommended default: one the owner controls, on `/api/ready`, and only once a server is
   always on. GitHub Actions is prepared; the guide compares it with UptimeRobot.

## Steps left for Jonathan (none was done)

- [ ] Answer the three questions above.
- [ ] Approve loading the demo companies into the laptop stack, then run the guide's section 4.
- [ ] Decide whether to open an Oracle account (guide, section 7). If yes, run the smoke test there first.
- [ ] When a server is always on: add the `STAGING_UPTIME_URL` secret, switch on the schedule on `main`, stop the server
      on purpose, and wait for the email (guide, section 6).
- [ ] In the Render dashboard, check that `AI_ASSIST` has the value you want. `render.yaml` now names it with
      `sync: false`, which leaves the value to the dashboard.

## Follow-ups, not in this change

- Nothing refreshes the pinned base images: Dependabot has no `docker` entry. A person must update the digests.
- `README.md` and `docs/RUNBOOK.md` do not link to the new guide yet.
- `seed-world` counts the stack's own `db` container as remote. That is safe, but it means consent for a laptop too.
