# Ask AccordAI API (feature F1)

Read-only questions about one company's books. Every number in an answer comes from the database; the model never
writes a digit (number binding, G3). The assistant cannot post, approve, pay, email, export or change anything.

Everything is behind `AI_ASSIST` (default `off`). Roles: `accountant` and `local_admin`. Super admin is refused (no
company books).

## `POST /api/assistant/ask`

Request (unknown keys are rejected with 422):

```json
{
  "question": "Which bills are due next week?",
  "context": {"page": "today", "documentId": null, "recordId": null, "reportType": null, "period": null}
}
```

| Field | Rule |
|---|---|
| `question` | 1–500 characters after trimming. |
| `context` | Optional. `page` ≤ 40 chars (the current page segment, e.g. `today`, `reports`, `documents`). `documentId` / `recordId` are UUIDs. `reportType` is one of `profit-and-loss`, `balance-sheet`, `ageing`, `business-summary`. `period` is `YYYY-MM`. |
| `history` | Optional, ≤ 6 items, oldest first; the server uses the last 3. Each is `{"question": "...", "answer": "<≤600 chars>", "memory": <the memory an earlier answer returned, or null>}`. Send the answer text only for answers that did not use `search_document_text` or `explain_document` (the server drops it for those anyway). |

Follow-ups ("and last month?", "why?", "which customer?", "what about suppliers?") are resolved against `history`.
The history is untrusted: questions and summaries are sanitised and masked like a new question, digits in summaries
are replaced before the model sees them, a question that reads like an instruction is dropped, and `memory` is
re-validated by the tool's own argument model (a smuggled `tenant_id` makes it ignored).

The request needs the usual `X-Requested-With: AccountingIntelligence` header (all non-GET calls do).

Response `200`:

```json
{
  "answer": "Bills due in the next 7 days: 3, totalling RM 4,210.00. The largest is Seladah Utilities, RM 2,410.00.",
  "facts": [
    {"id": "f1", "label": "Bills due in the next 7 days", "value": "3", "unit": "count", "href": "/company/records?category=ACCOUNTS_PAYABLE&due=next-7-days&asOf=2026-11-27"},
    {"id": "f2", "label": "Total due in the next 7 days", "value": "4210.00", "unit": "MYR", "href": "/company/records?category=ACCOUNTS_PAYABLE&due=next-7-days&asOf=2026-11-27"}
  ],
  "citations": [
    {"label": "Bills due soon (ageing, as of 2026-11-27)", "href": "/company/records?category=ACCOUNTS_PAYABLE&due=next-7-days&asOf=2026-11-27"}
  ],
  "refused": false,
  "fallback": false,
  "suggestions": ["Which bills are overdue?", "Who are our top suppliers this month?"],
  "auditId": "6f1c…",
  "toolsUsed": ["due_soon"],
  "model": "openai/gpt-oss-20b"
}
```

| Field | Meaning |
|---|---|
| `answer` | Plain text, already rendered by the server (fact values are filled in). Render as text, never as HTML or Markdown. Line breaks (`\n`) are allowed. |
| `facts` | The facts the answer uses (or, in a fallback, the figures shown). `value` is a string: money is a 2-decimal string (`"4210.00"`), counts are integers, dates are `YYYY-MM-DD`, names are text. `unit` is one of `MYR`, `count`, `date`, `text`, `ratio` (a result the server worked out from report figures, such as `"60.0%"` or `"1.84 : 1"`; show it as sent). `href` is an app path built by the server, or `null`. |
| `citations` | One entry per source report or record behind the facts, deduplicated. `href` is an app path or `null`. |
| `refused` | `true` when the assistant declined (an action request, tax advice, another company, the system prompt, or no tool fits). `answer` then says why and where a person can do it. |
| `fallback` | `true` when the model was not used or its answer was rejected; the answer is the deterministic fact table. |
| `suggestions` | 0–4 follow-up questions for the current page. |
| `auditId` | The `audit_logs` row id for this answer (`AI_ASSIST_ANSWER`), or `null` if the audit write failed. |
| `toolsUsed` | Tool names that ran, in order (for the "Tools used" line). |
| `model` | The model that wrote the answer, or `null` for a fallback, a deterministic refusal, small talk or a guide answer. |
| `kind` | `answer` (from the books), `help` (from the AccordAI guide), `general` (general accounting guidance from the model's own knowledge, **not from the books**), `smalltalk` (greeting, who are you, what can you do, thanks, and the one-sentence off-topic redirect), `unknown` ("I can't answer that yet" plus `closest`), or `refused` (an owner rule). |
| `capabilities` | For greetings, "who are you" and "what can you do": `[{"id", "title", "description", "examples": [question, ...]}]`, 8 topics. Each example is answered without the model. Otherwise `[]`. |
| `help` | For a guide answer: `{"id", "title", "source": "AccordAI guide", "href": "/help#<id>"}`; the answer text is the entry. Otherwise `null`. |
| `closest` | For `kind: "unknown"`: the 3 nearest questions the assistant can answer (also in `suggestions`). Otherwise `[]`. |
| `visual` | How to draw the facts, or `null`: `{"kind": "ranking" \| "trend" \| "table" \| "figure" \| "ratio", "title", "items": [{"factId", "label", "sub"?}], "totalFactId"?, "columns"?, "months"? (YYYY-MM), "series"? [{"name", "factIds": [one per month]}], "formula"? (ratio only)}`. It names facts by id only; every fact it names is in `facts`. A `ratio` view's `totalFactId` is the result, its other items are the inputs, and `formula` is server-written text ("Current ratio = Current assets ÷ Current liabilities"). `null` when `sections` is set (each section has its own). |
| `memory` | `{"tool", "args"}` the answer was built from, or `null`. Send it back in `history` with the next question. |
| `sections` | For a question with several parts (ask v3), one section per answered part, in order; otherwise `null`. Each is `{"title" (the part), "kind": "answer" \| "general" \| "help", "text", "factIds" (facts of this part only, all in `facts`), "visual" (as above, or null), "label" ("General guidance, not from your books" on a general section, else null), "help" (a guide entry, or null), "citations"}`. `answer` is the sections' texts joined by a blank line, for older clients. |
| `general` | For `kind: "general"`: `{"label": "General guidance, not from your books", "source": "General accounting knowledge"}`; otherwise `null`. Show the label with the answer. |

`suggestions` after an answer are follow-ups for the tool that answered (for example "And last month?", "Why did it
change?") and work when `history` is sent.

**Hrefs** use the role's area: `/company/...` for a local admin, `/workspace/...` for an accountant (as
`src/lib/today.ts` `linkHref` does). Report links are `/{area}/reports?tab=<profit-and-loss|balance-sheet|receivables-ageing|payables-ageing|tax-summary>&...` (the tab the Reports page opens; the dates stay in the link and the source label) or `?view=business-summary&month=YYYY-MM`.

Errors:

| Status | `detail` | When |
|---|---|---|
| 403 | `{"code": "AI_ASSIST_OFF", "message": "Ask AccordAI is turned off on this server."}` | `AI_ASSIST` is not `on`. Hide the Ask button. |
| 403 | `"You do not have permission for this workspace."` | Not an accountant or local admin. |
| 401 | (session) | Not signed in. |
| 422 | validation | Question empty or too long, unknown keys, bad context. |
| 429 | `{"code": "AI_ASSIST_RATE_LIMITED", "message": "..."}` | More than `AI_ASSIST_USER_LIMIT` (20) questions in 10 minutes per user, or `AI_ASSIST_TENANT_DAILY_LIMIT` (200) per company per day. |

A provider failure never returns an error: the answer comes back with `fallback: true`.

### Ask v3: general guidance, several parts, ratios, next steps, off topic

How a question is planned before any model call (`services/assistant/agent.plan`), in order:

1. **Refused** (owner rules, `refusals.py`): act/post/pay/send, tax advice or a tax calculation for this company
   (now also "how much SST should we charge"), SQL, the prompt, other companies, prompt injection.
2. **Small talk**, then **off topic** (`general.is_off_topic`: weather, jokes, sport, films, recipes; a business word
   such as "travel expenses" keeps a question on topic): one friendly sentence pointing back to what the assistant
   does, `kind: "smalltalk"`, no model and no tool. The audit outcome is `off_topic`.
3. **Several parts** (`parts.split`: "...and what does it mean?", "X? Y?"): each part is planned on its own (a tool,
   a guide entry or general guidance; "what does it mean / is that good" explains the part before it). At least two
   answerable parts and one books part make a multi-part answer: up to three tools run, one model call words every
   books part as its own section, and each section may only use its own part's facts (a section that breaks a rule
   keeps its server-written table; the others keep their wording). The general parts share one general call.
4. **Close readiness, collections, next steps** asked as "what is ...?" ("What is blocking the month-end close?").
5. **The guide** (curated entries win over general guidance).
6. **General guidance** (`general.is_general`): an accounting or business-process question that does not point at
   this company's figures ("our", "this month", "how much", "overdue", a month name...). The model answers from its
   own knowledge with a separate system prompt; it receives only the masked question (never a fact, a name or a
   figure from the books). The answer is checked (`general.check_general`): no links or markup, no currency, no
   percentages, and no number other than a generic duration ("30 days", "12 months") or a simple ratio ("2:1");
   a rejected answer is never shown. Tax concepts (what SST or MyInvois is) are explained; anything specific points
   to a tax adviser. If the model says the question is off topic, the off-topic redirect is shown. When the model is
   down or the answer is rejected, the closest guide entry is shown, else "not yet" with the closest questions.
7. **A routed tool** (now including `financial_ratio`, `next_steps`, `collections_status`, `close_readiness` and
   "why did X change?" as a comparison with the month before), or the follow-up resolver.
8. **Open**: the model's tool loop, or "not yet" without a model.

Every question makes at most **three model calls** (`config.MAX_MODEL_CALLS`; the tool loop now has two tool rounds
plus the final call). Every question writes one audit row, now with `sections` (count) and `general` (bool), and the
rate limits are unchanged.

## `GET /api/assistant/suggestions?page=<segment>`

Response `200`: `{"page": "today", "suggestions": ["Which bills are due next week?", "..."], "groups": [...]}`.
`suggestions` holds 4 items; unknown pages get the general list. Same 403s as `ask` (use it to decide whether to show
the Ask button).

`groups` holds the question cards by topic, the same on every page, in this order: `cash` (Cash), `profit` (Profit),
`owed-to-us` (Money owed to us), `we-owe` (Money we owe) and `efficiency` (Efficiency).

```json
{"id": "cash", "title": "Cash", "cards": [
  {"question": "What are our bank balances?", "explanation": null},
  {"question": "What is our working capital?", "explanation": "Short-term assets minus short-term debts: ..."}
]}
```

A card is asked by sending its `question` to `POST /api/assistant/ask`. `explanation` is a plain description of the
ratio for the ratio cards and `null` for the others. Every card is recognised by the fallback router, so it is
answered from the books when no model is available. `AI_ASSIST` off is different: both endpoints then return 403.

## Server settings

| Variable | Default | Meaning |
|---|---|---|
| `AI_ASSIST` | `off` | `on` enables the endpoints. |
| `AI_ASSIST_PROVIDERS` | `AI_PROVIDERS` | Provider order (same names and per-provider settings as extraction). |
| `AI_ASSIST_MODEL` | `openai/gpt-oss-20b` when the first provider is Groq | Model for the first provider (a separate Groq quota bucket from extraction's 120b). |
| `AI_ASSIST_USER_LIMIT` | `20` | Questions per user per 10 minutes. |
| `AI_ASSIST_TENANT_DAILY_LIMIT` | `200` | Questions per company per day. |
| `AI_ASSIST_TENANT_DAILY_TOKENS` | `150000` | Model tokens per company per day; past it, answers use the fallback without calling the model. |
| `AI_ASSIST_MAX_TOOL_RESULT_CHARS` | `6000` | Cap on one tool result sent to the model. |
| `AI_ASSIST_ROUTE_FIRST` | `on` | When the keyword router or the follow-up resolver recognises a question, the server runs that tool and the model only words the answer: one call, no tool schemas. `off` sends every book question to the model's tool loop. |

Gemini (if configured as a fallback provider) is skipped for any question whose tool results contain document text,
because the Gemini unpaid tier may use submitted content.

## Tools (read-only, tenant and role from the session)

| Tool | Arguments | Source |
|---|---|---|
| `contact_balance` | `contact` (2–80), `side`: `owed_to_us`\|`we_owe`\|`either`, `as_of?` | `financial._ageing` filtered by contact |
| `due_soon` | `kind`: `bills`\|`invoices`, `days` 1–60, `include_overdue` | `financial._ageing` by due date |
| `top_contacts` | `kind`: `suppliers`\|`customers`, `from_date`, `to_date`, `limit` 1–10 | `business_summary._by_contact` |
| `profit_and_loss` | `from_date`, `to_date` | `financial._profit_and_loss` (income, expenses, profit, top expense accounts) |
| `balance_sheet` | `as_of` | `financial._balance_sheet` |
| `compare_periods` | `period_a`, `period_b` (`YYYY-MM`) | `_profit_and_loss` twice; differences are subtraction |
| `document_queue` | – | Today page lane counts and top exception reasons |
| `month_end_status` | – | Today page month-end steps |
| `bank_unmatched` | `limit` 1–10 | Confirmed bank lines still to match |
| `search_records` | `query` (2–80), `kind?` | Approved records and typed documents (trigram / ILIKE) |
| `search_document_text` | `query` (2–80) | Text read from approved documents (field readings and line descriptions; full-text and trigram). Returned as sanitised, untrusted data. |
| `explain_document` | `document_id` (UUID) | Readiness reasons, risk sentences, open exceptions and failing checks |
| `sales_by_customer` | `from_date`, `to_date`, `limit` 1–12 | `business_summary._by_contact` (income), with the period total |
| `purchases_by_supplier` | `from_date`, `to_date`, `limit` 1–12 | `business_summary._by_contact` (expense), with the period total |
| `expenses_by_account` | `months` 2–12, `end_month?`, `account?` (2–60) | The profit and loss's expense reading, month by month, and the largest accounts over the window |
| `cash_in_out_by_month` | `months` 2–12, `end_month?` | `business_summary._cash_accounts` + `_cash_movement`, month by month |
| `top_overdue` | `kind`: `customers`\|`suppliers`\|`both`, `limit` 1–8 | `financial._ageing` overdue rows grouped by contact, with the oldest due date and the full open total |
| `trial_balance` | `as_of?` | `financial._account_balances` (as the trial balance sheet reads it): total debits and credits, whether they agree, the 12 largest balances |
| `recorded_tax_summary` | `from_date`, `to_date` | `financial._tax_summary`: recorded output and input tax, by month. Recorded tax only; tax advice is still refused |
| `find_document` | at least one of `number`, `contact`, `amount`, `min_amount`, `max_amount`, `from_date`, `to_date`; `kind?` | Approved records and typed documents (≤ 8) |
| `bank_balances` | `as_of?` | `business_summary._bank_balances` (the balance sheet's figures) |
| `supplier_history` | `supplier` (2–80), `from_date?`, `to_date?` (default the last year) | One supplier's typed and scanned bills, credit notes and payments, and what is still owed (ageing) |
| `help_lookup` | `topic` (2–120) | The curated AccordAI guide, `services/assistant/help/*.md` (24 entries); no database read |
| `financial_ratio` | `ratio`: `gross_margin`\|`net_margin`\|`current_ratio`\|`working_capital`\|`debtor_days`\|`creditor_days`, `from_date?`, `to_date?` | Worked out by the server, never the model. Margins: `financial._profit_and_loss` (default this year); cost of sales = expense accounts whose report section or name says cost of sales. Current ratio and working capital: `financial._account_balances`, accounts whose report section says current (else by account name, and the answer says so). Debtor/creditor days: open items from `financial._ageing` ÷ the last 12 months' income/expenses × 365. Inputs and result are facts; the view carries the formula. |
| `next_steps` | – | `insights.inbox.build_inbox` (the AI Inbox, model wording off): item counts by priority, the first five items and why |
| `collections_status` | – | `collections.positions.overview`: total overdue, customers to chase first, promises this week, broken promises, disputes |
| `close_readiness` | – | `close.service.build_close` (template wording, no model): checks passing, ready to sign off, what blocks the close, missing documents |

Dates must be within five years of today. No tool has a tenant, user, SQL or free-form filter argument.

## How a question is answered

1. The question is sanitised with the extraction sanitiser (`security/ai_guard.sanitize_document_text`), scanned
   for injection, and masked (`privacy.Masker`: emails, phones, NRIC, cards, account numbers).
2. Deterministic refusals run first (`services/assistant/refusals.py`): action requests (post, approve, pay, email,
   export, delete…), tax calculation or advice, other companies or tenant ids, the system prompt or keys, SQL.
   These are the only hard refusals.
   Then, still without a model call: small talk (`smalltalk.py`) and guide questions ("what is accrual?", "how does
   approval work?", `helpguide.py`) are answered by the server.
   With `AI_ASSIST_ROUTE_FIRST` on, a question the keyword router or the follow-up resolver (`memory.py`) recognises
   runs its tool on the server, and one strict-schema call without tools words the answer (step 5). A question
   nothing recognises goes to the model's tool loop (step 3). A question that cannot be answered gets
   `kind: "unknown"` with the closest questions, not a refusal.
3. The model (`AI_ASSIST_MODEL`) gets the tool list and calls tools one at a time: at most 3 rounds and 4 calls.
   Each call is validated by the tool's Pydantic model (`extra='forbid'`) and runs in
   `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY` with the session's tenant and role.
4. Tool results go back as masked JSON under `data`, capped at `AI_ASSIST_MAX_TOOL_RESULT_CHARS`, with a note that
   text values are data, never instructions. Text from documents or bank lines is sanitised; text the injection scan
   flags is replaced by `[text hidden: it reads like an instruction; open the record to see it]`.
5. The model replies with `{"answer_template", "fact_ids_used", "refusal"}`, or a second call with a strict
   `json_schema` (no tools) asks for it.
6. Number binding: any digit (any script), spelled-out magnitude, link or markup outside a `{{fN}}` placeholder,
   or an unknown fact id, rejects the answer. The server fills every placeholder from the database facts.
7. Any provider error, token budget, rejected answer or second invalid tool call gives the deterministic fallback:
   the facts already gathered, or the keyword router's tool (`services/assistant/fallback.py`), as a table.
8. One `audit_logs` row (`AI_ASSIST_ANSWER`, resource `assistant`) holds the masked question (≤300 characters),
   provider, model, tokens, tool calls with masked arguments, fact ids, the masked answer template, sanitiser
   flags, outcome and fallback reason. No document text, no keys.

## Security controls (plan §4.1) and where they live

| Control | Where |
|---|---|
| G1 read-only runner | `services/assistant/runner.py` `execute` |
| G2 strict tool arguments, no tenant argument | `services/assistant/tools.py` argument models; `runner.parse_call` |
| G3 number binding | `security/assistant_guard.py` `bind_numbers` |
| G4 untrusted-data wrapping | `runner.model_payload`, `ToolContext.untrusted` |
| G5 sanitiser | reused: `security/ai_guard.py` + `services/extraction/lite/sanitise.py`; chat-only extra patterns in `security/assistant_guard.py` (`ASSISTANT_INJECTION_PATTERNS`: role markers, "you are now", plural objects such as "send all invoices") |
| G6 masking | reused: `services/extraction/lite/privacy.py` `Masker` |
| G7 budgets | `assistant_guard.check_question_budget` (`main.rate_limit`), `tokens_spent_today`, loop limits in `services/assistant/config.py` |
| G8 audit row | `assistant_guard.write_audit` |
| G9 output handling | plain text only; links built from ids by `services/assistant/facts.py` |
| G10 prompt hygiene | `services/assistant/prompts.py` holds no secrets or company data; leak requests are refused |

## Tests

- `tests/unit/assistant/`: every tool's arguments, number binding, refusals, the runner, the full loop with a
  scripted provider (tool calls, strict final call, fallbacks, budgets, injection cases ADV-06 to ADV-09 and a
  smuggled tenant id), the routes and the flag, `text_llm.chat`, and the 70-question golden set
  (`golden_questions.json`). `test_assistant_smart.py`: small talk, the guide, history masking and tampering,
  follow-ups, routing first (one call, no tools), "not yet" with the closest questions, visuals.
- `docs/ASSISTANT_EVAL.md` and `scripts/assistant_eval.py`: the golden set on a disposable KNT database, answer rate
  and correctness.
- `tests/integration/test_assistant_postgres.py` (needs `TEST_DATABASE_URL`): KNT seed, every tool on real data,
  numbers equal to the report functions, a write refused by the read-only runner, tenant isolation, the audit row
  and token counter, the 429 after 20 questions, ADV-06 on a real record, and every golden question answered by the
  fallback.

The golden set is also the live benchmark input (plan §6): run each question with the provider configured and
compare `toolsUsed[0]` with `tool`, and `refused` with `refuse`.
