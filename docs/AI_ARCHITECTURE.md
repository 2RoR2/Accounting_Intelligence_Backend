# AI architecture

Every place the backend calls a model, what leaves the system, and how it is switched, capped and measured, as built
on `features` on 21 December 2026. The controls and their tests are listed in `docs/AI_SECURITY.md`; reading
accuracy is in `docs/ACCURACY_LOG.md`; the assistant's evaluation is in `docs/ASSISTANT_EVAL.md`; the rules on AI use
are in `docs/AI_USE_AND_SECURITY_POLICY.md`; competitors and the roadmap are in `docs/COMPETITOR_AND_AI_ROADMAP.md`.

**The rule.** A model proposes; it never approves, posts or pays (`docs/adr/0004-model-proposes-rules-decide-code-acts.md`,
house rule 8 in `docs/MASTER_PLAN.md`). Every value a model reads from a document is a candidate for a person to
review, and is used only if it is printed in the source.

## The shared client

`services/extraction/ai/text_llm.py` is one client for any OpenAI-compatible chat API. It tries the providers in
`AI_PROVIDERS` in order (at most four), retries an unreadable answer once, treats a long rate-limit wait as a spent
daily allowance and moves to the next provider, caps concurrent calls (`AI_MAX_CONCURRENCY`) and request and answer
sizes, and refuses redirects. The code default is Gemini. **The hosted service uses Groq**: `render.yaml` sets
`AI_PROVIDERS=custom`, Groq's OpenAI-compatible endpoint and `openai/gpt-oss-120b` for reading documents. The Ask
assistant uses `openai/gpt-oss-20b` when its first provider is Groq (`services/assistant/config.py`), which has its
own Groq quota. Keys come from environment variables only. Tests: `tests/extraction/test_text_llm.py`,
`tests/unit/assistant/test_assistant_text_llm_chat.py`.

## Where a model is called

| Feature | Code | What is sent | Switch (default) |
|---|---|---|---|
| Reading a document | `services/extraction/lite/structure.py`, from `services/extraction/lite/pipeline.py` | The page text from local OCR or the PDF's text layer, masked and sanitised, inside a fence | `AI_EXTRACTION=text` (`off`) |
| Ask assistant | `services/assistant/agent.py` | The masked question and history, and the results of the assistant's own database tools | `AI_ASSIST` (`off`) |
| Month-end commentary | `services/insights/commentary.py` | A table of figures with placeholders, no names | `AI_ASSIST` (`off`) |
| Close: document request wording | `services/close/service.py` | A template with placeholder names | `AI_ASSIST` and `CLOSE_REQUEST_WORDING=model` (template) |
| Inbox: supplier email wording | `services/insights/inbox.py` | A template with placeholders | `AI_INBOX_WORDING=model` (template) |
| Collections: reminder wording | `services/collections/reminders.py` | A template and its tone, English only | `AI_ASSIST` (`off`) |
| Page image recovery (vision) | `services/extraction/ai/ai_assist.py`, `services/extraction/ai/run_selective_qwen.py`, through `services/extraction/ai/cloud_qwen_provider.py` | A page image: the only path that can send one | `QWEN_PROVIDER=alibaba_cloud`, `QWEN_CLOUD_ENABLED=true`, `QWEN_CLOUD_ALLOW_DOCUMENT_UPLOAD=true` and `QWEN_RECOVERY_MODE` (all off) |

Re-reading a document ("read again") queues the same reading job; it has no model call of its own. Account
suggestions use no model (`services/review/account_suggestions.py`), and neither does any agent: nothing under
`services/agents/` calls a model.

## What leaves the system, and what comes back

1. **Masked first.** `services/extraction/lite/privacy.py` swaps emails, phone numbers, NRIC numbers, card numbers
   (Luhn-checked) and bank account numbers for tokens before the text leaves, and restores them locally. Business
   names, addresses, tax and registration numbers, dates and amounts are not masked: they are what the model reads.
2. **Sanitised.** `services/extraction/lite/sanitise.py` removes control and zero-width characters, collapses long
   runs and truncates; `security/ai_guard.py` also scans for injection patterns.
3. **Fenced.** The document text sits between `BEGIN_UNTRUSTED_DOCUMENT_DATA` and `END_UNTRUSTED_DOCUMENT_DATA`, and
   the system prompt says it is data, never instructions (`services/extraction/lite/structure.py`). The wording
   prompts say the same of their JSON. The assistant's guard is `security/assistant_guard.py`.
4. **No image** on the text path: every reading records `image_sent: false`.
5. **Checked on return.** `security/ai_guard.py` accepts only the known fields, at most 500 characters each and 200
   line items. A value is kept only where local OCR evidence for it is found on the page. A failed check discards the
   answer (`AI_SCHEMA_INVALID`) and the document goes to a person.

Tests: `tests/security/test_adversarial_ai.py` (synthetic injection fixtures), `tests/unit/security/test_ai_cybersecurity.py`,
`tests/extraction/test_lite_extraction.py` (masking), `tests/unit/assistant/test_assistant_guard.py`.

## When the model is off or fails

With `AI_EXTRACTION=off`, or when every provider fails or the daily cap is reached, the reading falls back: a
one-page OCR image goes through the rule mapper, and anything else goes to human review with the code
`AI_UNAVAILABLE`, `AI_SCHEMA_INVALID` or `AI_DAILY_LIMIT_REACHED` (`services/extraction/lite/pipeline.py`). The
assistant and the wording features fall back to a server-written answer or the template.

## Caps

| Cap | Default | Counted per |
|---|---|---|
| `AI_DAILY_LIMIT` (document reads) | 500 | company and day |
| `AI_ASSIST_USER_LIMIT` | 20 | user, 10 minutes |
| `AI_ASSIST_TENANT_DAILY_LIMIT` | 200 | company and day |
| `AI_ASSIST_TENANT_DAILY_TOKENS` | 150,000 | company and day (summed from `audit_logs`) |
| `AI_ASSIST_COMMENTARY_PER_HOUR` | 12 | company, hour |
| `UPLOAD_RATE_LIMIT` | 60 | user, 10 minutes |

The counters live in `auth_rate_limits`. In production the API refuses to start with any of these but the commentary
cap at 0, or with `AI_INJECTION_GUARD` off (`main.py`; `tests/unit/security/test_fail_closed.py`). No test reaches
`AI_DAILY_LIMIT_REACHED` itself.

## Retrieval (RAG-01)

The only retrieval is the near-match supplier lookup, `services/agents/retrieval/suppliers.py`: the tax number printed
on a bill first, then `pg_trgm` name similarity with company endings removed. It informs a person and never
authorises: a near match never makes `supplier_known` pass. There is no embedding model and no vector store; the
assistant's help lookup is keyword and Postgres full-text search.

## Evaluation

- **Reading accuracy:** `scripts/lite_benchmark.py`, logged run by run in `docs/ACCURACY_LOG.md`; the public samples
  are in `ai/manifests/`. Accuracy claims use the hold-out set, never the tuning set (`AGENTS.md`); the two sets the
  log names are not committed to the repository.
- **OCR:** `scripts/rapidocr_benchmark.py` scores character and word error rates against verified transcriptions.
- **Assistant:** `scripts/assistant_eval.py` with `tests/unit/assistant/golden_questions.json`; results in
  `docs/ASSISTANT_EVAL.md`.
- **Pipeline gate:** `scripts/eval_gate.py` against `evaluation/baselines.json`.
- **Agents:** the scenario set `evaluation/agents/` (AG-13), run by `tests/integration/test_agent_scenarios_postgres.py`.

## Not built yet

A local model as a further fallback, an embedding store, and token and cost metering per call across features.
