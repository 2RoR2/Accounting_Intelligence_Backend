# AccordAI AI security controls

The following controls are the implementation baseline for document extraction.
Uploaded files and OCR are untrusted data. AI output is a candidate only: a
model never approves, posts or pays anything. A record is approved and posted
by an authorised person, or by an agent only where that company's local admin
has switched a lane on under the company's logged policy (house rule 8 in
`docs/MASTER_PLAN.md`; the agent controls are below). Nothing is ever paid
automatically.

| # | Control | Status | Implementation / verification |
|---:|---|---|---|
| 1 | Prompt-injection resistance | Implemented | `services/extraction/lite/structure.py`; untrusted delimiters and system rule; adversarial test |
| 2 | OCR input sanitisation | Implemented | `services/extraction/lite/sanitise.py`; `AI_INPUT_SANITISED` count-only issue |
| 3 | Strict output schema | Implemented | `security/ai_guard.py`; allow-list, `{value, raw}`, 500-char fields, 200 lines |
| 4 | Schema failure handling | Implemented | `AI_SCHEMA_INVALID` becomes review-required fallback, not a crash |
| 5 | Evidence grounding | Implemented | Local OCR evidence is required before a value is used |
| 6 | Confidence and suspicious-source review | Implemented | Source confidence and injection findings suppress verified prefill |
| 7 | Sensitive-data masking | Implemented | `services/extraction/lite/privacy.py` masks identifiers before AI calls |
| 8 | External-provider privacy boundary | Implemented | Provider receives masked text only; image sending is disabled for this flow |
| 9 | Supplier-memory poisoning prevention | Implemented | Learning is based on verified human corrections and can be revoked |
| 10 | Tenant isolation | Implemented | Tenant-scoped document resolution, audit queries, and daily AI quota keys |
| 11 | API-key protection | Implemented | Provider keys are read from environment/secrets, never returned in responses |
| 12 | AI rate and cost limits | Implemented | `AI_DAILY_LIMIT` defaults to 500 per company/day; `0` disables |
| 13 | Upload abuse limits | Implemented | `UPLOAD_RATE_LIMIT` defaults to 60 per user/10 minutes; `0` disables |
| 14 | Secure response validation | Implemented | JSON-only provider boundary plus application contract validation |
| 15 | Hallucination prevention | Implemented | Printed-source matching, no inference/calculation, explicit discarded-value outcomes |
| 16 | Explainability | Implemented | Evidence, method, confidence, reason codes, and safe audit metadata are retained |
| 17 | AI auditability | Implemented | Admin-only `/api/ai-audit` and System/Audit read-only table; no prompt/text exposure |
| 18 | Adversarial testing | Implemented | Six synthetic fixtures in `tests/security/test_adversarial_ai.py` |
| 19 | Human approval gate | Implemented | Extraction remains review-required; a model cannot approve, post or pay. An agent acts only in a lane a local admin switched on (see "Agents" below); payments are never automatic |
| 20 | Security headers and deployment hardening | Implemented | Frame, MIME, referrer, permissions headers; CSP is report-only while frontend compatibility is verified |
| 21 | RapidOCR independent accuracy measurement | Implemented | `scripts/rapidocr_benchmark.py` scores manually verified transcriptions with CER/WER and separates text-layer PDFs from RapidOCR |
| 22 | Super Admin privileged financial reads | Implemented | Tenant-bound, expiring `READ_ONLY` support sessions gate protected financial APIs; each read is audited |

## Super Admin support mode

Super Admins can use `POST /api/support-sessions` with a selected active tenant,
an explicit reason and a duration of 1–30 minutes. The returned ID is sent as
`X-Support-Session` for protected financial reads. The session is bound to the
issuing admin and tenant, expires automatically, can be revoked, and cannot be
used for mutations. Every accepted protected request creates a
`PRIVILEGED_FINANCIAL_READ` audit event without copying query strings or
financial response data into the log.

## Agents

House rule 8 was reworded on 21 December 2026 (AG-14; agreed on 16 December):
nothing is paid automatically, and approving, posting and sending happen
automatically only under an explicit, logged company policy, in the lanes and
tiers of `docs/AGENT_RUNTIME.md`. The controls that hold it, as built:

| Control | Implementation / verification |
|---|---|
| Deny by default | `services/agents/policy.py` answers tier 3 (a person decides) for a missing or malformed policy, a stop, or no lane that passes; `policy_store.evaluate` answers tier 3 when the policy cannot be read |
| Hard ceilings no setting reaches | The "never" list and the effect-class table in `services/agents/policy.py`: paying or releasing a payment and every `config` action are tier `never` (cannot be approved as an agent proposal); suppliers and their bank details, e-invoices, credit notes, write-offs, periods, tax codes and policy are tier 3 at most |
| Every lane off until a person switches it on | `policy_store.set_lane`: only a local admin, who confirms the lane's figures and becomes its owner; no lane ships on `features` yet, so every agent proposal is tier 3 |
| Shadow mode | A shadow proposal (`mode='shadow'`) records what an agent would do; the runner refuses to approve, reject or run it (`AGENT_ACTION_SHADOW`) |
| Stop switch, pauses and platform hold | `agent_lane_state` (company stop, lane and agent pauses; an accountant or local admin sets one, only a local admin lifts it) and `platform_holds` (a Super Admin's hold, RBAC-03); a hold changes no company setting and an unreadable hold table stops everything |
| Separation of duties | `services/agents/runner.py`: only a company person decides, never an agent, the system or a Super Admin; the person deciding is not the proposer |
| Agents are users without sign-in | `services/agents/principals.py`: role `agent`, no password, no authenticator, an address that cannot be delivered |
| Tamper-evident agent log | `services/agents/ledger.py`: `agent_actions` and `agent_action_events` are append-only and hash-chained per company |
| Agents off by default | `AGENTS` defaults to `off` (`services/agents/dispatcher.py`): no agent job runs |

The routes are described in `docs/api/agents.md`.

## OCR benchmark

Create a JSON manifest containing manually verified `ground_truth_file` values
and run:

```powershell
python scripts/rapidocr_benchmark.py --manifest ai/ocr-benchmark/manifest.json
```

Use `engine: "rapidocr"` for scans/photos and `engine: "text_layer"` for
digital PDFs. The report includes CER, WER, substitutions, deletions,
insertions, processing time, source hashes, package versions, and results by
document category and engine. The LLM extraction benchmark remains separate.

## Operational settings

`AI_INJECTION_GUARD` defaults to `on`. `AI_DAILY_LIMIT` defaults to `500` per
tenant per day. `UPLOAD_RATE_LIMIT` defaults to `60` per authenticated user per
10-minute window. Set either limit to `0` only when an operator intentionally
disables that safeguard.

## Reference frameworks

The controls map to the OWASP Top 10 for LLM Applications (2025), especially
prompt injection, sensitive information disclosure, data/model poisoning,
improper output handling, excessive agency, and unbounded consumption. The
governance lifecycle follows the NIST AI Risk Management Framework: govern,
map, measure, and manage, with evidence and human review retained for each
high-impact decision.
