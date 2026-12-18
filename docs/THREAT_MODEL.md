# AccordAI threat model (one page)

Part of GOV-01; the rules are in [docs/AI_USE_AND_SECURITY_POLICY.md](AI_USE_AND_SECURITY_POLICY.md) and are
cited here by ID. Built from the plan's security review, sections 12.2 to 12.4
(`docs/plan/agentic_ai_brainstorm.md`), which read the code at `origin/features` commit `6b9d108` against the
OWASP lists `[166][167][168]`. Statuses were brought up to date on 18 December 2026 for the packages merged
since (SEC-01, SEC-02, SEC-04, AG-01). Reviewed with the policy (R9.8).

**What we protect.** Each company's books and documents; the personal data in them; the approval that turns
a proposal into a posting; the provider key and session secrets; the build that becomes the hosted service.

**Who attacks.** A fraudster posing as a supplier or a boss; an outsider with a stolen password; a user of one
company reaching for another's data; text inside a document, email or passage that tries to steer a model; a
poisoned package or AI tool; a team member's mistake with a personal AI tool.

**Trust boundaries.** (1) Browser to API: every non-GET needs the custom header and an allowed origin; the
company comes from the session. (2) Uploaded file to reader: the file and its OCR text are untrusted data.
(3) Server to model provider: only masked text leaves (R4.3). (4) API to database: no row-level security,
so every query adds the company (R9.10). (5) Repository to build: hashed locks, audit and secret scan
(R9.6, R9.7). (6) Team member to AI assistant: personal-plan tools (part 6 of the policy).

| # | Threat (OWASP item) | What holds today | Gap, and what closes it |
|---|---|---|---|
| T1 | A changed bank account on a bill is approved and paid to a fraudster (ASI09; the largest gap) | Fraud Shield flags a changed account; no AI output pays anything (R5.2, R5.3) | The flag only advises: nothing holds the approval and no call-back is asked for. SEC-06, and the call-back form in FE-02 |
| T2 | A stolen admin password takes over the account (A07) | SEC-01 closed the password-only authenticator recovery, added rate limits and sign-in events | No alert on repeated failures: SEC-05 |
| T3 | A poisoned or vulnerable package reaches the build (A03, LLM supply chain, ASI04) | Hashed locks, a weekly and per-push audit with expiring exceptions, a secret scan (SEC-02; R9.6, R9.7) | Advisories carried until upgraded (`.github/pip-audit-known.txt`); the base image is pinned by tag only: OPS-01 |
| T4 | Text in a document, email or passage steers a model (LLM01, ASI01) | The reader has no tools, its output shape is closed, every value must be on the page, a person reviews (R5.1, R5.8) | The end-of-data marker can be faked; detection is English patterns only; no repeated attack runs: SEC-07 (R9.9) |
| T5 | One company sees another's data (A01) | The company comes from the session; route checks on every non-public route | No database-level isolation; a Super Admin without a support session can list five cross-company views: SEC-03, then SEC-10 (held) |
| T6 | Personal data reaches the model provider (LLM02) | Identifiers masked (R4.3); synthetic data only (R4.1) | Names, addresses and amounts still go; retention at Groq not switched off yet: R4.4, R8.3 (open questions Q4, Q6) |
| T7 | An error or a 0 setting fails open (A10, LLM unbounded consumption) | SEC-04: scanner errors refuse uploads when scanning is on; caps of 0 refuse to start in production; request-size cap; statement timeout (R5.10) | Upload malware scanning is off on Render today (`render.yaml`) |
| T8 | A security event goes unnoticed (A09, ASI08, ASI10) | Sign-in events (SEC-01); request IDs on every refusal (SEC-04, R9.2); the audit log is append-only (AG-01) | Nothing alerts a person: SEC-05 (R10.6) |
| T9 | An agent misuses a tool or exceeds its rights (ASI02, ASI03, ASI05) | No agent exists yet; no model output reaches SQL, a shell or a file path (R5.7) | The agent controls of plan 5.11 must be built as designed: AG-03 to AG-05 (R9.3) |
| T10 | Memory or supplier learning is poisoned (LLM data poisoning, ASI06) | Supplier memory learns only from a correction one person made and another approved | One approval creates a rule, and a later one can re-point a name silently: the proposed change to AG-18 |
| T11 | The team's own coding assistants are the way in (ASI04; plan 12.5) | `.env` denied to the Read tool; pushes to `features` and `main` denied (R6.7, R3.5) | Rules for assistant folders, tool servers and training settings are practice only: part 6, with each member's confirmation |
| T12 | A public weakness is found and used within a day (plan 12.5) | API docs pages off in production (SEC-04); weekly dependency check | The patch rule is practice: a critical fix within 48 hours (R9.5) |

**Not covered here.** Voice and video impersonation of a boss: AccordAI moves no money, so this belongs in the
guidance SAIC gives its clients (plan 12.5). AI-made receipts: no published figure supports any detector;
SEC-08 is held. The frontend's browser policy is report-only: SEC-11 is held.
