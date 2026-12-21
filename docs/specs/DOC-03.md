# DOC-03 · Security and AI architecture pages

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 13.7; approved 17 December)

> **DOC-03 · Security and AI architecture pages** (S, risk: low; backend repository)
> - Goal and tier: two of the five architecture pages in 13.5. Moves no tier.
> - Touches: new `docs/SECURITY_ARCHITECTURE.md`; new `docs/AI_ARCHITECTURE.md`; one line for each in
>   `AGENTS.md` (after DOC-01).
> - Needs: SEC-01 to SEC-04 and GOV-01 merged, so that the pages describe what exists; DOC-01.
> - Done when: each page is at most two pages long, describes only what is in the code at that commit, links
>   to the existing documents and does not copy them, and names the test that proves a claim where one
>   exists.
> - Measure: DOC-01's path test also reads these two pages.

The coordinator's brief for round 11 named what to cover: SEC-01 to SEC-05, GOV-01, OBS-01, RBAC-01 and RBAC-03, the
agent runtime and its tiers, the extraction and model path (Groq), and RAG-01. It said to cite file paths and to
include no real names, emails, keys or hostnames beyond the public app URLs already in the repository.

## What was built

- `docs/SECURITY_ARCHITECTURE.md` (119 lines) covers:
  - the trust boundaries;
  - sign-in and sessions (SEC-01);
  - roles and the role matrix (RBAC-01, RBAC-03);
  - company isolation and support sessions (SEC-03);
  - uploads and fail-closed settings (SEC-04);
  - refusals, request IDs and logs (SEC-04, OBS-01);
  - secrets;
  - the audit log and alerts (SEC-05);
  - the supply chain (SEC-02);
  - what is not built.
- `docs/AI_ARCHITECTURE.md` (99 lines) covers:
  - the shared model client and the hosted Groq configuration;
  - a table of the seven places a model is called, with what is sent and the switch;
  - what is masked, sanitised and fenced before text leaves, and what is checked on return;
  - the fallback;
  - the caps;
  - retrieval (RAG-01);
  - the evaluation sets;
  - what is not built.
- `AGENTS.md`: one line for each page under "Where to read more".
- `tests/unit/docs/test_doc_paths.py`: the two pages are added to `CHECKED` (the Measure).

## Decisions

1. **The path test is changed, though it is not in Touches.** The Measure says the path test reads the two pages. That
   takes two entries in its `CHECKED` tuple, and nothing else changed in the test.
2. **The agent runtime gets one paragraph here.** It is described in full by `docs/AGENT_RUNTIME.md`, which arrives
   with AG-14 (#145, not yet merged). So that this pull request does not depend on that one, the security page names
   `services/agents/` rather than linking a page that does not exist on `features` yet. The tiers are covered in
   the AI page's rule and in `docs/AI_SECURITY.md`.
3. **"Groq" is described as the hosted configuration, not the code default.** The code's default provider is Gemini
   (`services/extraction/ai/text_llm.py`). `render.yaml` sets the custom provider at Groq's endpoint with
   `openai/gpt-oss-120b`. The page says both and writes no hostname.
4. **Seven model call sites, not the plan's "one shared client and five callers".** The code has six callers of the
   shared client, plus the vision path, which uses its own provider and is off by default. The page follows the code.
5. **Gaps are named, not filled.** No test reaches `AI_DAILY_LIMIT_REACHED`. The tuning and hold-out sets that
   `docs/ACCURACY_LOG.md` names are not committed. The page says so.
6. **Length.** The security page is 119 lines and the AI page 99, with prose wrapped at 120 characters. The AI page's
   tables have ten longer rows. Each is about two printed pages.

## How it was checked

- Every claim was read against the code at `origin/features` 69ee178. Most of the security page was read directly
  (`main.py`, `security/`, `services/routes/security/routes.py`, `services/alerts/rules.py`, `services/observability/`,
  `.github/workflows/ci-cd.yml`). A read-only search agent mapped the model call sites. I then re-read the claims
  the page depends on in the code: the provider defaults and `render.yaml`, the pipeline fallback, the collections
  switch and the assistant caps.
- `pytest tests/unit/docs -q -p no:cacheprovider`: 26 passed, including both new pages in the path test.
- `ruff check tests/unit/docs/test_doc_paths.py`: all checks passed.
- The pages hold no email, URL, key or hostname. The full suite was not run, because this is documentation and one
  test tuple, and the coordinator asked for doc and lint checks only this round.

## Not tested

- No route or model was called. No claim was checked against the hosted service; `render.yaml` is read as committed.

## Follow-ups

1. Once AG-14 merges, link `docs/AGENT_RUNTIME.md` from the security page.
2. A test that reaches `AI_DAILY_LIMIT_REACHED`.
3. Commit or document the hold-out set's location, so accuracy claims can be reproduced.
