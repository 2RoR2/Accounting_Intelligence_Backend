# SPK-05 · Spike: one user, several companies

Result and recommendation: [docs/spikes/SPK-05.md](../spikes/SPK-05.md). Prototype and harness:
[evaluation/spikes/spk05_firm_access/](../../evaluation/spikes/spk05_firm_access/README.md).

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, approved 17 December 2026)

**SPK-05 · Spike: one user, several companies** (S, risk: medium; backend repository, spike folder)
- Goal and tier: find out whether a user can be given several companies by changing one place, and
  what SEC-03's isolation check must allow for (N12). Moves no tier.
- Touches: new `evaluation/spikes/spk05_firm_access/`; new `docs/spikes/SPK-05.md`. The prototype
  wraps the sign-in dependency inside the spike folder. No production file.
- Needs: nothing. It should finish before SEC-03 is built.
- Done when: a firm user is assigned to two of three seeded companies; a script calls every read route
  in the registry with the third company's identifiers; every route that takes the company from
  anywhere but the session is listed.
- Measure: nothing is returned across the boundary; every registered route was called; the result
  ends with a written recommendation for SEC-03's check.
- It decides: a design note for SEC-03, and how FIRM-01 is cut.

This file, `docs/specs/SPK-05.md`, is added because every package's pull request adds its spec (AGENTS.md).

## Decisions made while building

1. **The one place is `session_user` (`main.py:451`).** Every route learns who is signed in through it:
   `require_workspace_user` (`main.py:803`) calls it through `main`'s globals at call time, and so do the
   per-module wrappers (`erp_user`, the `_user` helpers in close, collections, insights, financial reports,
   assistant, demo, account suggestions) and the support-session middleware. The prototype wraps that one
   function. A monkeypatch cannot edit a function's body, so the harness also rebinds the copies that
   `from main import *` made in modules that call `session_user` directly; in production the same change is one
   edit to the body of `session_user`, and every copy runs it.
2. **The active company belongs to the web session**, in a spike table keyed by `web_sessions.session_id`. A
   refresh keeps it (`/api/auth/refresh` keeps the session id); a new sign-in starts without one; deleting the
   session deletes it. A header naming the company on each request was rejected: it is one more request field
   that every caller must send and every route could forget to check.
3. **Fail closed.** A firm user with no active company is refused (`403 ACTIVE_COMPANY_REQUIRED`); choosing a
   company the user is not assigned to is refused (`403 COMPANY_NOT_ASSIGNED`). The wrapper never leaves
   `tenant_id` as `None`, because 27 queries read `tenant_id IS NULL OR tenant_id = …` and would then answer
   with every company's rows.
4. **The role comes from the assignment.** The firm user is local admin in company A and accountant in company B;
   the wrapper sets `role` from the active company's assignment.
5. **The firm user keeps a home company.** `users_check` requires a `local_admin` or `accountant` to have a
   `tenant_id`. The prototype keeps the user's own `users.tenant_id` (company A) and does not change the schema;
   FIRM-01 must decide whether a firm member keeps a home company or the constraint changes.
6. **The walk is in-process** (FastAPI `TestClient`, the real middleware and routes, a real web session and
   access cookie). The firm user is signed in by writing the session row and cookie exactly as sign-in does, so
   no password or email code is needed.
7. **Identifiers are confirmed, not guessed.** For every read route that takes ids, the harness first calls it
   with the active company's own id of the same kind; a route is "confirmed" when that call succeeds, so a
   refusal of company C's id is a refusal of the company, not of a malformed id.
8. **Writes were called too.** "Every registered route was called" covers the 168 non-GET methods: each was
   called with company C's ids in the path and the body, and company C's rows were hashed table by table before
   and after.

## How it was checked

See the "Method" and "Results" sections of [docs/spikes/SPK-05.md](../spikes/SPK-05.md); the commands are in the
spike folder's README. The database was a throwaway PostgreSQL 18 cluster on `127.0.0.1:55441`, created with
`initdb` in a scratch folder, seeded with the synthetic KNT, TKK and EHB company packs, and deleted afterwards.

Lint: `ruff check evaluation/spikes/spk05_firm_access` passes. No production file, test or schema changed, so the
full suite is unaffected; it was not run.
