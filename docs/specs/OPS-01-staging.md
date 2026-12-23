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
