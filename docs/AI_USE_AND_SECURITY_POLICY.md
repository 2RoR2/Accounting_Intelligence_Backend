# AccordAI: AI use and security policy

**Owner:** Jonathan, project lead. **Adopted:** with GOV-01, December 2026. **Next review:** 1 March 2027,
then at the start of every semester (R1.2). **Package:** GOV-01 (`docs/specs/GOV-01.md`).

One place for the rules on AI in the product and on the team's own AI tools. The outline follows NIST's
governance headings for parts 1 to 4 and Singapore's lifecycle headings for parts 5 to 10 `[200]`. The
one-page threat model is [docs/THREAT_MODEL.md](THREAT_MODEL.md). The 22 implemented AI controls are listed
in [docs/AI_SECURITY.md](AI_SECURITY.md), which AG-14 owns.

**How to read a rule.** Each rule is one row with an ID, a source, an owner and a status. Numbers in square
brackets are sources, listed at the end with their addresses; they use the numbering of the plan's section 16
(`docs/plan/agentic_ai_brainstorm.md`). "Plan 5.11" means that section of the plan. The status says what is
true today:

- **In place**: seen in the code or the repository; the file is named.
- **Practice**: a person does it; nothing in the code enforces it.
- **Gap**: not met yet; the row names the package or follow-up that closes it.
- **Open**: depends on an open question (end of this file).

Readings of Malaysian law here are the team's, not legal advice. Where this policy and a binding rule differ,
the binding rule wins and this file is corrected (R1.4).

## 1. Purpose, scope and owner

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R1.1 | This policy covers AI inside AccordAI (document reading, Ask AccordAI, the close and collections features, and the planned agents) and the AI tools the team uses to build it (Claude, Claude Code, ChatGPT, Codex, Copilot). Swinburne's AI procedures apply to students using AI "in any capacity related to Swinburne operations and commercial/academic endeavours", so they cover this project's client work too | NIST AI RMF, GOVERN 1 `[200]`; Swinburne procedures `[195]` | Project lead (Jonathan) | Practice |
| R1.2 | The owner reviews this policy and the threat model each semester and after any incident (part 10). A review updates the statuses and the open questions in a pull request | NIST AI RMF, GOVERN 1 `[200]` | Project lead (Jonathan) | Practice |
| R1.3 | A rule changes only through a pull request into `features` that edits this file; a new rule names its source and its owner | `AGENTS.md`, "Git and scope" | Project lead (Jonathan) | In place: `AGENTS.md` |
| R1.4 | Legal and university rules come first. When one changes, or a reading here proves wrong, this file is corrected in the next pull request | NIST AI RMF, GOVERN 1.1: legal requirements are "understood, managed, and documented" `[200]` | Security lead | Practice |

## 2. The rules that bind us

| Outside rule | Binding on whom | Where this policy meets it |
|---|---|---|
| Swinburne AI guidelines and AI usage procedures `[195]` | Every team member | R1.1, R4.1, R6.1 to R6.4, part 7 |
| Swinburne academic integrity rules, Australia and Sarawak `[195]` | Every team member, in assessed work | Part 7 |
| Personal Data Protection Act 2010 as amended by Act A1727, in force since 2025 `[196][38]` | The client as data controller; processors for the security principle | Parts 3, 4 and 10 |
| PDP Commissioner: Data Breach Notification Guideline and Cross Border Personal Data Transfer Guideline, 2025 `[196]` | The client as data controller | R4.2, part 10 |
| PDP Commissioner: Automated Decision-Making and Profiling Guideline, 2026 `[51]` | The client, where a decision significantly affects a person | R5.2 |
| Companies Act 2016 s.245 and Income Tax Act 1967 s.82: records kept seven years `[33][49]` | The client company | R4.7, R4.8 |
| Groq Acceptable Use Policy, Services Agreement, Data Processing Addendum and "Your Data" page `[112][113][197][41]` | The holder of the Groq account | Part 8, R10.1, R10.3 |
| Anthropic consumer terms and usage policy `[198]`; OpenAI terms and usage policies `[199]` | Each member, for their own accounts | Part 6 |
| NACSA AI Systems Cyber Security Framework `[52]` | Not binding on its face; followed as guidance | R5.4, R5.5 |
| MOSTI National Guidelines on AI Governance and Ethics `[200]` | Voluntary; followed as guidance | R5.5 |
| IMDA Model AI Governance Framework for Agentic AI `[16]` | Singapore guidance; followed for the agents | R5.2, R5.6, R9.3 |
| OWASP Top 10 for web applications 2025, for LLM applications 2026, for agentic applications 2026 `[166][167][168]` | Guidance; the threat model is built from them | Part 9; `docs/THREAT_MODEL.md` |
| NIST AI RMF 1.0 and the Generative AI Profile `[200][174]` | Voluntary framework | Parts 1, 8 and 9 |

Malaysia did not co-sign the 2023 joint "Guidelines for secure AI system development"; this policy does not
say it did `[200]`.

## 3. Roles

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R3.1 | The client company is treated as the data controller for the personal data in its documents. The team and the model host act on its behalf. This is the team's reading and is to be confirmed in writing (Q4) | PDPA, definitions of data controller and data processor `[196]` | Project lead (Jonathan) | Open: Q4 |
| R3.2 | The client, through SAIC, decides whether real data is used, which host and model provider may receive it, and its legal basis (R4.2). The team does not decide this for the client | PDPA s.129 and the transfer guideline `[38][196]` | Client (controller) | Open: Q4, Q7 |
| R3.3 | The security lead keeps the threat model and part 9 current and reviews pull requests from security packages | NIST AI RMF, GOVERN 2, accountability `[200]` | Security lead | Practice |
| R3.4 | Each member is responsible for what their AI tools produce and for the code they open for review: "You are responsible for any errors or omissions" | Swinburne academic integrity flyer `[195]` | Each team member | Practice |
| R3.5 | Only the project lead merges into `features` or `main`, deploys, changes secrets, or changes Render, Neon or Vercel settings. Builders and coding assistants open pull requests and stop | `AGENTS.md`; `docs/PLANNER_PLAYBOOK.md`, section 1 | Project lead (Jonathan) | In place: pushes to `features` and `main` are denied to assistants in `.claude/settings.json` |

## 4. Data

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R4.1 | Synthetic data only: the company packs, the documents in `ai/`, generated documents. No real client document, until SAIC approves a host and a legal basis | `docs/adr/0005-synthetic-data-only.md`; Swinburne procedures 4.1: sensitive data "Must not be entered into any AI system which does not have enterprise data protection" `[195]` | Project lead (Jonathan) | In place: ADR 0005; `seed-knt` refuses a non-local database (`AGENTS.md`) |
| R4.2 | Before any real personal data goes to a model host outside Malaysia, the client has: a basis under section 129; a transfer record naming the receiver, its country, the data, the purpose and the evidence for the basis; and a notice to the people concerned. Groq keeps any retained data in the United States | PDPA s.129 `[38]`; transfer guideline 4.3 and 16.1 `[196]`; Groq "Your Data" `[41]` | Client (controller); the project lead prepares the record | Open: Q4, Q7 |
| R4.3 | Before text leaves the server, emails, phone numbers, NRIC numbers, payment card numbers and bank or customer account numbers are replaced by tokens, which are restored only on the server | PDPA s.9, security principle `[196]`; OWASP LLM02 `[167]` | Security lead | In place: `services/extraction/lite/privacy.py` |
| R4.4 | Business names, addresses, registration and tax numbers, amounts and personal names on receipts are not masked, because reading needs them. They count as personal data where they identify a person, and fall under R4.2 | OWASP LLM02 `[167]`; plan 12.3 | Security lead | Open: Q4 |
| R4.5 | Prompts: the product keeps no copy of a prompt or an Ask question after the call. At the provider, zero data retention is switched on (R8.3); otherwise Groq may log inputs and outputs for up to 30 days | PDPA s.10, retention `[196]`; Groq "Your Data" `[41]` | Security lead | In place for the product: no table in `database/PostgreSQL Database schema.sql` holds prompts, and `services/assistant/` writes no rows. Open for the provider: Q6 |
| R4.6 | Server logs hold no document text, prompt, password or key, and are kept no longer than 30 days | PDPA s.10 `[196]` | Security lead | Gap: the host's log retention was not checked; follow-up with OBS-01 (structured logs) |
| R4.7 | Uploaded documents and the records made from them are the client's accounting records: kept seven years, then deleted on the client's instruction after an export. Working copies of OCR text are deleted when the reading job ends | Companies Act s.245 `[33]`; Income Tax Act s.82 `[49]`; PDPA s.10 `[196]` | Client (controller); project lead | Gap: no deletion job or retention setting exists, and full OCR text is written to local disk unencrypted (plan 12.2, A04); follow-up, not yet packaged |
| R4.8 | The audit log is kept seven years with the records it explains, and so is the agent log once it exists | Companies Act s.245 `[33]`; plan section 3 | Project lead (Jonathan) | In place: `audit_logs` is append-only since AG-01 and nothing deletes it |

## 5. AI in the product

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R5.1 | The model proposes, fixed rules decide, code acts | `docs/adr/0004-model-proposes-rules-decide-code-acts.md`; MITRE ATLAS: enforce outside the model `[172]` | Project lead (Jonathan) | In place: ADR 0004 |
| R5.2 | A person approves every posting outside a lane that a person switched on. No AI output posts, approves, pays or sends anything by itself | Groq AUP: no automated decisions in finance "without human supervision" `[112]`; Swinburne procedures: AI "not as the sole authority in critical decisions" `[195]`; PDP automated decision guideline `[51]`; IMDA, human approval at high-stakes checkpoints `[16]` | Project lead (Jonathan) | In place: `docs/AI_SECURITY.md`, control 19; no lane exists yet |
| R5.3 | The product records tax as printed and never computes or files tax, and never starts a payment | `AGENTS.md`, guard rails | Project lead (Jonathan) | In place: `AGENTS.md` |
| R5.4 | AI output is marked as AI output where a user sees it, shows its evidence, and can be corrected or rejected by the user. People must be able to "review outputs, challenge decisions, intervene, and override" | Swinburne guidelines 4.3 `[195]`; NACSA `[52]` | Project lead (Jonathan) | In place for reading: evidence, method and reason codes are kept and every read needs review (`docs/AI_SECURITY.md`, controls 16 and 19). The screen labels are in the frontend repository and were not checked here |
| R5.5 | An emergency stop exists. Today a person sets `AI_EXTRACTION=off` and `AI_ASSIST=off` on the host: every model call stops, and documents are still read by the local reader | MOSTI guidelines, emergency shut-off `[200]`; NACSA `[52]` | Project lead (Jonathan) | In place: both settings are read in `services/extraction/ai/text_llm.py` and `services/assistant/config.py` |
| R5.6 | Each company also has a stop switch inside the product that an accountant or local admin can set without a deploy | Plan 5.11; IMDA `[16]` | Project lead (Jonathan) | Gap: AG-05 |
| R5.7 | No action and no model output runs code, a shell or a free-form query; model output never reaches SQL text, a shell or a file path | OWASP ASI02 and ASI05 `[168]`; MITRE ATLAS `[172]` | Security lead | In place for today's code (plan 12.3, LLM10). Gap for agent actions: binds AG-04 |
| R5.8 | Text from documents, emails and retrieved passages is data, never instructions, and a model that reads it has no tools | NIST: assume injection is possible where untrusted input is present `[173]`; OWASP LLM01 `[167]` | Security lead | In place: `docs/AI_SECURITY.md`, control 1. Gap: the end-of-data marker can be faked; SEC-07 |
| R5.9 | No third-party tool server (MCP) is connected to the product | OWASP MCP guidance `[171]`; OWASP ASI04 `[168]` | Security lead | In place: none exists; an adapter would need SEC-09 first |
| R5.10 | In production no AI cap is switched off: a cap of 0, or an injection guard set to off, refuses to start | OWASP LLM10 (2026 numbering LLM06), unbounded consumption `[167]` | Security lead | In place: `production_setting_problems` in `main.py` (SEC-04) |

## 6. The team's own AI tools

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R6.1 | No client, personal or confidential data goes into a personal-plan assistant: Claude Free, Pro or Max, ChatGPT Free, Plus or Pro, and Claude Code or Codex signed in with those accounts. Synthetic or public data only | Swinburne procedures 4.1: non-enterprise tools "may retain and use input data for model training" and users "must not use Swinburne data with these tools" `[195]` | Each team member | Practice: confirmed in the table below |
| R6.2 | Model training is switched off in each member's accounts: in Claude, the model-improvement setting at claude.ai/settings/data-privacy-controls; in ChatGPT, "Improve the model for everyone" under Data controls. The same settings govern Claude Code and Codex on those accounts. With training left on, Anthropic keeps chats for up to five years | Anthropic consumer terms and retention page `[198]`; OpenAI data controls `[199]` | Each team member | Practice: confirmed in the table below |
| R6.3 | When non-public university material needs an AI tool, use Microsoft Copilot signed in with the Swinburne account, the enterprise service the procedures name | Swinburne procedures `[195]` | Each team member | Practice |
| R6.4 | A person reviews every AI-written line before it is merged. A pull request says what was tested and what was not | Anthropic: do not rely on outputs "without independently confirming their accuracy" `[198]`; OpenAI: users "must evaluate Output for accuracy" `[199]` | Each team member; the reviewer | In place: `AGENTS.md`, definition of done; only the project lead merges (R3.5) |
| R6.5 | Files that assistants read or obey are reviewed like code: `AGENTS.md`, `CLAUDE.md`, `.claude/`, and any `.codex/`, `.vscode/` or `.cursor/` folder. A pull request that changes one says so in its description | Google threat intelligence: attackers edited `.claude/settings.json` and hid files in `.claude/`, `.vscode/` and `.cursor/` `[177][178]` | Security lead | Practice |
| R6.6 | A tool server or plug-in connected to an assistant that works in this repository comes from its publisher's own source, and the member lists it in the table below | OWASP MCP cheat sheet `[171]`; the fake `postmark-mcp` package `[168]` | Each team member | Practice |
| R6.7 | No secret goes into a prompt, a chat, a commit or a file an assistant reads. Keys and passwords live only in git-ignored `.env` files and the host's settings | `AGENTS.md`; Anthropic: treat AI keys "with the same level of seriousness as they do production credentials" `[182]` | Each team member | In place: `.claude/settings.json` denies the Read tool on `.env` files. A shell can still read a file, so this is also a practice |
| R6.8 | One account per person per tool; no shared logins | OpenAI terms, no sharing of account credentials `[199]`; Anthropic usage policy, no multiple accounts to evade guardrails `[198]` | Each team member | Practice |

**Confirmations (GOV-01's done-when).** Each member fills in one row in a pull request, or asks the project
lead to record it. "Yes" means the member checked the setting in their own account on that date.

| Member | R6.1: no client or personal data in personal-plan assistants | R6.2: training off in Claude | R6.2: training off in ChatGPT | Tool servers or plug-ins in use (R6.6) | Date |
|---|---|---|---|---|---|
| Jonathan (project lead) | to confirm | to confirm | to confirm | to list | |
| Member 2 | to confirm | to confirm | to confirm | to list | |
| Member 3 | to confirm | to confirm | to confirm | to list | |
| Member 4 | to confirm | to confirm | to confirm | to list | |

## 7. Assessed work

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R7.1 | AI is used in assessed work only where the unit allows it, "under the direction of unit teaching staff and with proper acknowledgement". Unacknowledged AI work is treated as contract cheating | Swinburne academic integrity, Australia and Sarawak `[195]` | Each team member | Open: Q1 (the unit's own rules) |
| R7.2 | For every assessed deliverable where AI was used, keep a list of the prompts and outputs and attach it as an appendix | Swinburne: "always include as an appendix to your final submission, a list of all your genAI prompts and outputs" `[195]` | Each team member | Practice |
| R7.3 | AI-written code in assessed work is acknowledged like AI-written text. Co-author lines in commits help, but do not replace the appendix | Swinburne flyer: acknowledgement covers "images, coding, mathematic symbols" `[195]` | Each team member | Practice |
| R7.4 | Every AI-assisted fact, figure and reference in a report is checked against its source. No invented citation, measurement or result | Swinburne flyer: AI output can be "fictitious or incorrect" `[195]` | Each team member | Practice |

## 8. The model provider

`render.yaml` sends the hosted backend's model calls to Groq (`AI_PROVIDERS=custom`,
`AI_BASE_URL=https://api.groq.com/openai/v1`, model `openai/gpt-oss-120b`). The code can also call Gemini,
Qwen, OpenRouter and a local Ollama (`services/extraction/ai/text_llm.py`). These rules apply to each one.

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R8.1 | One Groq organisation per deployment. No extra accounts, organisations or keys to get more quota | Groq AUP: not "registering multiple accounts or orchestrating usage between multiple organizations" `[112]` | Project lead (Jonathan) | Practice |
| R8.2 | The provider key stays on the server: read from the host's settings, and never sent to the browser, returned in a response, logged or committed | Groq agreement 6.1, prevent unauthorised use `[113]`; `docs/AI_SECURITY.md`, control 11 | Project lead (Jonathan) | In place: `render.yaml` marks `AI_API_KEY` as `sync: false`; `TextModelError` never holds the key (`services/extraction/ai/text_llm.py`) |
| R8.3 | Zero data retention is switched on in the Groq console if the account is eligible | Groq "Your Data": all customers may enable it `[41]`; Groq agreement 4.2: "eligible customers" `[113]` | Project lead (Jonathan) | Open: Q6 |
| R8.4 | Calls go only to the provider's own host, over https, with redirects refused | OWASP LLM supply chain (2026 numbering LLM04) `[167]` | Security lead | In place for the presets in `services/extraction/ai/text_llm.py`. Gap: the `custom` provider that reaches Groq has no host list (plan 12.3); follow-up, a Groq preset with its host |
| R8.5 | Before another provider serves the hosted service, its terms on training, retention, location and breach notice are checked and it gets its own transfer record (R4.2) | NIST Generative AI Profile: an inventory of third parties that receive the organisation's content `[174]`; transfer guideline 16.1 `[196]` | Project lead (Jonathan) | Open: Q8 |
| R8.6 | The outside services that receive the product's content are listed in the inventory below, and the list is checked at each review | NIST Generative AI Profile `[174]` | Project lead (Jonathan) | Practice |

**Inventory of outside services that receive content**

| Service | Receives | Where it keeps data | Terms read for this policy |
|---|---|---|---|
| Groq (model) | Masked document text; Ask questions and the facts the server sends with them | United States, when retained `[41]` | `[112][113][197][41]` |
| Render (backend host) | Everything the backend handles | Not established (Q10) | No |
| Neon (database) | Everything stored | Not established (Q10) | No |
| Vercel (frontend host) | What the browser sends and receives | Not established (Q10) | No |

## 9. Security controls

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R9.1 | The 22 controls in `docs/AI_SECURITY.md` stay in force. Changing one is a pull request that updates that file | OWASP LLM top 10 `[167]`; NIST AI RMF `[200]` | Security lead | In place: `docs/AI_SECURITY.md` |
| R9.2 | Every security refusal returns a reason code and a request ID that matches the server log, and each security package's pull request adds a "how to debug this" note at `docs/security/debug/<package id>.md` (the rule of plan 4.10) | Plan 4.10; OWASP A09, logging and alerting `[166]` | Security lead | In place: `security/refusals.py` (SEC-01), the request ID in `main.py` (SEC-04), the notes in `docs/security/debug/` |
| R9.3 | The agent controls of plan 5.11 bind every agent: its own identity, deny by default, never more rights than the local admin who owns its lane, ceilings in code, an append-only log | OWASP agentic top 10, "least agency" `[168]`; NIST agent identity draft `[176]`; IMDA `[16]` | Security lead | Gap: the agent runtime is not built; AG-03 to AG-05 |
| R9.4 | The approved security packages are built: SEC-01 sign-in and recovery, SEC-02 dependencies and build, SEC-03 company isolation, SEC-04 fail closed, SEC-05 events and alerts, SEC-06 bank-detail change hold, SEC-07 attack set | Plan 4.10 and 12.6 | Security lead | Gap: SEC-01, SEC-02 and SEC-04 are merged; SEC-03, SEC-05, SEC-06 and SEC-07 are not |
| R9.5 | Patch rule: a fix for a critical vulnerability in an internet-facing part is deployed within 48 hours of the fix being available, or a mitigation is in place within that time. The audit gate already refuses to carry a known advisory for more than 30 days | Microsoft: the median time from discovery to weaponisation "has fallen to well below 24 hours" `[179]`; `.github/pip-audit-known.txt` | Security lead; the project lead deploys | Practice |
| R9.6 | Dependencies are checked weekly: Dependabot opens update pull requests, and the audit runs every Monday and on every push | Microsoft on the LiteLLM compromise: hash-pinned lock files `[180]`; OWASP A03 `[166]` | Security lead | In place: `.github/dependabot.yml`, `.github/workflows/ci-cd.yml` (SEC-02) |
| R9.7 | Every install comes from a lock file with hashes | OWASP A03 `[166]`; `[180]` | Security lead | In place: `requirements.lock`, `scripts/render_build.sh` (SEC-02) |
| R9.8 | The threat model is reviewed at each policy review and whenever a package adds an untrusted input or a new outside service | NIST Generative AI Profile, threat modelling `[174]` | Security lead | Practice: `docs/THREAT_MODEL.md` |
| R9.9 | Prompt-injection tests run as a red-team set, each attack repeated 25 times | NIST Generative AI Profile `[174]`; NIST CAISI: 25 repeats raised the average success from 57% to 80% `[175]` | Security lead | Gap: SEC-07. Today six fixtures run once (`tests/security/test_adversarial_ai.py`) |
| R9.10 | Every query filters by company (`tenant_id`); the company comes from the session, never from a request argument | OWASP A01 `[166]`; OWASP ASI02 `[168]` | Security lead | In place by rule (`AGENTS.md`). Gap: five cross-company lists, SEC-03; isolation enforced by the database, SEC-10 (held) |

## 10. Incidents

| ID | Rule | Source | Owner | Status |
|---|---|---|---|---|
| R10.1 | Anyone who suspects a leak of personal data, of a key, or of one company's data to another tells the project lead and the security lead at once, before investigating further | Groq may take up to 72 hours to tell us of its own breach `[197]`, and the client's clock is also 72 hours `[196]` | Each team member | Practice |
| R10.2 | The project lead tells the client at once, and within 24 hours of the suspicion at the latest, so that the client can notify the Commissioner within 72 hours and the people affected within 7 days after that. The 24 hours is this team's own limit; the guideline asks the controller to require prompt notice from its processors | PDP breach notification guideline 6.1, 9.1 and 12 `[196]` | Project lead (Jonathan) | Practice. When the 72 hours start is Q5 |
| R10.3 | A leaked key or password is revoked and replaced first and investigated second. Unauthorised access to the Groq account is reported to Groq promptly | Groq agreement 6.1 `[113]` | Project lead (Jonathan) | Practice |
| R10.4 | A breach register records every suspected or confirmed breach, notifiable or not, and is kept at least two years. It holds no personal data beyond what the record needs and is not kept in the public repository | PDP breach notification guideline 14.1 `[196]` | Project lead (Jonathan) | Gap: no register exists yet; follow-up for the project lead |
| R10.5 | Logs let the team reconstruct what happened: when it was detected, which data, how many people and records, which system, and a timeline | PDP breach notification guideline 7.4 `[196]` | Security lead | Gap: sign-in events are logged (SEC-01) and requests carry an ID (SEC-04); the security event list and alerts are SEC-05 |
| R10.6 | A security event alerts a person. OWASP: "Great logging with no alerting is of minimal value" | OWASP A09 `[166]` | Security lead | Gap: SEC-05 |
| R10.7 | After an incident, a short write-up without personal data goes in `docs/`, and the threat model and this policy are reviewed (R1.2) | NIST AI RMF, MANAGE `[200]` | Security lead | Practice |

## Open questions

Each was looked for and not found. The person to ask is named. Rules that depend on one are marked Open.

1. **Q1. The unit's own AI rules, and the Sarawak campus genAI guides.** They sit inside Canvas and are not
   public, so they were not read. Ask: the unit convenor. Rules: R7.1.
2. **Q2. Swinburne's list of approved AI tools and allowed data classifications.** The procedures say it is
   kept on the intranet. Ask: the unit convenor. Rules: R6.1, R6.3.
3. **Q3. Whether client documents count as "Swinburne data"** under the AI usage procedures. Ask: the unit
   convenor. Rules: R6.1.
4. **Q4. Whether the team is a "data processor" in law**, or acts as the client's agent, and the client's and
   SAIC's roles. To be confirmed in writing. Ask: SAIC, and a lawyer if needed. Rules: R3.1, R3.2, R4.2,
   R4.4.
5. **Q5. Whether the 72 hours run from the breach or from its discovery.** The guideline's wording (6.1)
   counts from the occurrence; its worked examples (6.2) start when the controller learns of it. Until this
   is answered the team works from the earlier time. Ask: SAIC, and a lawyer if needed. Rules: R10.2.
6. **Q6. Whether the Groq account is eligible for zero data retention.** Groq's data page says all customers
   may switch it on; the agreement says "eligible customers". Ask: the project lead, in the Groq console.
   Rules: R4.5, R8.3.
7. **Q7. Which section 129 basis the client will rely on** for a transfer to the United States. Ask: the
   client, through SAIC. Rules: R3.2, R4.2.
8. **Q8. Whether the hosted service has a second provider's key set.** `docs/ARCHITECTURE.md` names Gemini
   as a fallback; `render.yaml` lists only Groq; the dashboard cannot be seen from the repository. Ask: the
   project lead. Rules: R8.5.
9. **Q9. Whether Swinburne's AI procedures, published by the Australian university, formally bind the
   Sarawak campus.** The Sarawak pages carry the same academic integrity wording. Ask: the unit convenor.
   Rules: R1.1.
10. **Q10. Where Render, Neon and Vercel keep this project's data, and how long they keep logs.** Ask: the
    project lead, from each dashboard. Rules: R4.6, R8.6.

## Sources

Numbers follow the plan's section 16, which records whether each page was re-verified by the planner or
opened by a research agent, and when.

- `[16]` IMDA, "Model AI Governance Framework for Agentic AI" v1.5, 20 May 2026. https://www.imda.gov.sg/-/media/imda/files/about/emerging-tech-and-research/artificial-intelligence/mgf-for-agentic-ai.pdf
- `[33]` Companies Act 2016 (Act 777), s.245. https://www.kpdn.gov.my/images/2024/awam/akta/ssm/Act%20777.pdf
- `[38]` Personal Data Protection (Amendment) Act 2024 (Act A1727), s.12 amending s.129. https://www.pdp.gov.my/wp-content/uploads/2024/11/Act-A1727.pdf
- `[41]` Groq, "Your Data". https://console.groq.com/docs/your-data
- `[49]` Income Tax Act 1967 (Act 53), s.82, text as at 1 Jan 2026. https://www.hasil.gov.my/wp-content/uploads/Income-Tax-Act-1967-online-version-as-at-1-January-2026.pdf
- `[51]` PDP Commissioner, Automated Decision-Making and Profiling Guideline, Apr 2026. https://www.pdp.gov.my/wp-content/uploads/2026/04/Automated-Decision-Making-And-Profiling-Guideline-ADMP.pdf
- `[52]` NACSA, AI Systems Cyber Security Framework, 2026. https://nacsa.gov.my/doc/AISCF.pdf
- `[112]` Groq, "Acceptable Use Policy", effective 15 Oct 2025. https://console.groq.com/docs/legal/ai-policy
- `[113]` Groq, "Services Agreement", last modified 22 Jun 2026. https://console.groq.com/docs/legal/services-agreement
- `[166]` OWASP, "Top 10:2025" for web applications. https://top10.owasp.org/2025/0x00_2025-Introduction/
- `[167]` OWASP GenAI Security Project, "Top 10 for LLM Applications 2026", 4 Aug 2026. https://genai.owasp.org/resource/owasp-genai-llm-top-10-2026/
- `[168]` OWASP GenAI Security Project, "Top 10 for Agentic Applications 2026", Dec 2025. https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/
- `[171]` OWASP, cheat sheet on third-party MCP servers 1.0, 4 Nov 2025. https://genai.owasp.org/resource/cheatsheet-a-practical-guide-for-securely-using-third-party-mcp-servers-1-0/
- `[172]` MITRE ATLAS data, version 2026.11. https://github.com/mitre-atlas/atlas-data/releases/tag/v2026.11
- `[173]` NIST AI 100-2e2025, "Adversarial Machine Learning: A Taxonomy and Terminology of Attacks and Mitigations", Mar 2025. https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-2e2025.pdf
- `[174]` NIST AI 600-1, "Artificial Intelligence Risk Management Framework: Generative AI Profile", Jul 2024. https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf
- `[175]` NIST CAISI, "Strengthening AI Agent Hijacking Evaluations", 17 Jan 2025. https://www.nist.gov/news-events/news/2025/01/technical-blog-strengthening-ai-agent-hijacking-evaluations
- `[176]` NIST NCCoE, draft concept paper on software and AI agent identity and authorization, Feb 2026. https://www.nccoe.nist.gov/sites/default/files/2026-02/accelerating-the-adoption-of-software-and-ai-agent-identity-and-authorization-concept-paper.pdf
- `[177]` Google Threat Intelligence Group and Mandiant, "Agentic Threat Activity Crosses a Significant Threshold", 17 Nov 2026. https://cloud.google.com/blog/topics/threat-intelligence/agentic-threat-activity-crosses-a-significant-threshold
- `[178]` Google Threat Intelligence Group, "From Prompting to Autonomy: The Evolution of Adversarial AI", 9 Sep 2026. https://cloud.google.com/blog/topics/threat-intelligence/from-prompting-to-autonomy-the-evolution-of-adversarial-ai
- `[179]` Microsoft, "Digital Defense Report 2026", 1 Oct 2026. https://www.microsoft.com/en-us/security/security-insider/threat-landscape/2026-digital-defense-report
- `[180]` Microsoft Security blog, "Inside the LiteLLM 1.107.0 supply chain compromise", 23 Oct 2026. https://www.microsoft.com/en-us/security/blog/2026/10/23/inside-the-litellm-1-107-0-supply-chain-compromise-credential-theft-through-python-startup-hooks/
- `[182]` Anthropic, "Detecting and countering misuse of AI: September 2026". https://www.anthropic.com/threat-intelligence-report-september-2026
- `[195]` Swinburne, "Artificial intelligence guidelines" https://www.swinburne.edu.au/about/policies-regulations/artificial-intelligence-guidelines/ ; "Artificial intelligence usage procedures" https://www.swinburne.edu.au/about/policies-regulations/artificial-intelligence-usage-procedures/ ; academic integrity, Australia https://www.swinburne.edu.au/student-login/academic-integrity/ and Sarawak https://www.swinburne.edu.my/current-students/manage-course/exams-results-assessment/academic-integrity/ ; flyer "Using generative AI with academic integrity" https://www.swinburne.edu.au/content/dam/media/docs/academic_integrity_flyers_Aug24.pdf
- `[196]` Personal Data Protection Act 2010 (Act 709), reprint as at 15 Sep 2026 https://www.pdp.gov.my/wp-content/uploads/2026/10/Akta-709-cetakan-semula-2026-BI.pdf ; PDP Commissioner, Data Breach Notification Guideline, 25 Feb 2025 https://www.pdp.gov.my/wp-content/uploads/2025/08/GP_DBN_ENG.pdf ; Cross Border Personal Data Transfer Guideline, 29 Apr 2025 https://pdp.gov.my/ppdpv1/wp-content/uploads/2025/08/GP_CBPDT_EN-1.pdf
- `[197]` Groq, "Customer Data Processing Addendum", effective 15 Oct 2025. https://console.groq.com/docs/legal/customer-data-processing-addendum
- `[198]` Anthropic: Consumer Terms of Service https://www.anthropic.com/legal/consumer-terms ; Usage Policy https://www.anthropic.com/legal/aup ; "How long do you store my data?" https://privacy.claude.com/en/articles/10023548-how-long-do-you-store-my-data ; Claude Code data usage https://docs.anthropic.com/en/docs/claude-code/data-usage
- `[199]` OpenAI: Terms of Use https://openai.com/policies/row-terms-of-use/ ; Usage policies https://openai.com/policies/usage-policies/ ; "Data controls in ChatGPT" https://help.openai.com/en/articles/7730893-data-controls-faq
- `[200]` MOSTI, "National Guidelines on AI Governance and Ethics", Nov 2024 https://www.mosti.gov.my/wp-content/uploads/2024/09/NATIONAL-GUIDELINES-OF-AIGE-20241118.pdf ; NIST AI RMF 1.0, Jan 2023 https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf ; Cyber Security Agency of Singapore, "Guidelines on Securing AI Systems", Oct 2024 https://www.csa.gov.sg/resources/publications/guidelines-and-companion-guide-on-securing-ai-systems/ ; UK NCSC, US CISA and partners, "Guidelines for secure AI system development", Nov 2023 https://www.ncsc.gov.uk/files/Guidelines-for-secure-AI-system-development.pdf
