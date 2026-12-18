# GOV-01 · AI use and security policy

The policy: [docs/AI_USE_AND_SECURITY_POLICY.md](../AI_USE_AND_SECURITY_POLICY.md). The threat model:
[docs/THREAT_MODEL.md](../THREAT_MODEL.md).

## Package text (agreed plan, section 9.1, approved 17 December 2026)

- Goal and tier: one place for the rules on AI in the product and on the team's own AI tools (12.7). Moves
  no tier.
- Touches: new `docs/AI_USE_AND_SECURITY_POLICY.md`; new `docs/THREAT_MODEL.md`.
- Needs: nothing. It leaves `docs/AI_SECURITY.md` to AG-14 (9.8); linking the two is a proposed wording
  change (12.6). It refuses nothing, so it has no debugging note; it records the rule of 4.10 in part 9.
- Done when: the policy has the ten parts in 12.7; each rule names its source; the threat model is one page
  built from 12.2 to 12.4; the points that 12.7 lists as not established are written in it as open
  questions; each team member has confirmed the two settings in part 6.
- Measure: every rule has a source and an owner, and the open questions are listed.

The outline the policy follows is the plan's 12.7 (`docs/plan/agentic_ai_brainstorm.md`). The source numbers
in the policy (`[195]` and so on) are the plan's section 16 numbers, so a reader can follow one numbering
across both documents. The policy repeats each URL in its own source list.

## Decisions made while building

1. **Every rule is one numbered row** (`R4.2`, `R6.1`, ...) with four columns: the rule, its source, its
   owner and its status. That makes the Measure checkable by a test instead of by reading.
2. **Status says what is true today, not what is wanted.** Four values: *In place* (seen in the code or the
   repository, with the file named), *Practice* (a person does it; nothing in code), *Gap* (the rule is not
   met yet, and the row names the package or follow-up that closes it), *Open* (depends on an open
   question). A policy that described the planned system as if it existed would mislead a reviewer.
3. **Owners are roles, with the person where the repository names one.** The project lead is Jonathan
   (`docs/PLANNER_PLAYBOOK.md`, section 1). The security lead is "the team's cybersecurity member"
   (`README.md`); the policy does not guess a name. Where the client company owns a duty under the PDPA, the
   owner is "Client (controller)", because the team cannot discharge it.
4. **The model provider part covers what the code can call, not only Groq.** `render.yaml` points the hosted
   backend at Groq (`AI_PROVIDERS=custom`, `AI_BASE_URL=https://api.groq.com/openai/v1`), but
   `services/extraction/ai/text_llm.py` can also call Gemini, Qwen, OpenRouter and Ollama, and
   `docs/ARCHITECTURE.md` names Gemini as a fallback. The policy's rules apply to any provider switched on,
   and whether the live dashboard holds a second provider's key is an open question (the repository cannot
   show it).
5. **Deletion periods.** The plan asks for periods for prompts, logs and uploads. The policy sets them, and
   marks each one *Gap* where nothing in the code enforces it today (no deletion job exists for uploads,
   OCR text or logs; only idempotency keys and rate-limit rows are pruned). Accounting records and source
   documents follow the client's seven-year duty (Companies Act s.245, Income Tax Act s.82), not a shorter
   product period.
6. **The emergency stop today is a setting, not a button.** `AI_EXTRACTION=off` and `AI_ASSIST=off` (both
   read in code: `ai_mode` in `services/extraction/ai/text_llm.py`, `enabled` in
   `services/assistant/config.py`) stop every model call; documents are still read by the local reader. The
   agents' stop switch (plan 5.10) does not exist yet, so the in-app switch is a *Gap* row pointing at the
   agent packages.
7. **Review date.** Each semester, per the outline. The first review is set for 1 March 2027, near the start
   of the first semester of 2027; Jonathan can move it.
8. **Part 6 confirmations are a table each member fills in.** The done-when asks that each member confirm
   the two settings (no client data in personal-plan assistants; training switched off). A builder cannot
   do that for them. The table is in the policy with empty rows, and the pull request asks Jonathan to have
   it filled before merge or to accept it as a follow-up.
9. **One test, outside the Touches list.** `tests/unit/docs/test_gov01_policy.py` turns the Measure into a
   check: every rule row has a source and an owner, every status is one of the four values, a *Gap* row
   names what closes it, the open points of 12.7 are listed, the ten parts are present, every repository
   path the two documents name exists (reusing DOC-01's `paths_in`), and every cited source number has an
   entry in the source list. It is a new file under `tests/unit/docs/`, next to DOC-01's path check, and the
   only file outside the package's list; the pull request names it so the coordinator can drop it.
10. **Nothing in `docs/AI_SECURITY.md` changed.** It belongs to AG-14. The policy links to it.

## How it was checked

- Every rule taken from an outside source comes from the plan's 12.7 and from the research note behind it
  (research note 12, "sources for an AI use and security policy", in the coordinator's shared notes outside
  this repository), which records each page as fetched and read on
  16 to 17 December 2026. No new outside source was added. Where the research marked a point as not
  established, the policy says so.
- Every statement about the code was read on `origin/features` at `7a51e3f`: the provider presets and host
  checks (`services/extraction/ai/text_llm.py`), the masking list (`services/extraction/lite/privacy.py`),
  the assistant switch and limits (`services/assistant/config.py`), the hosted settings (`render.yaml`), the
  deny rules (`.claude/settings.json`), the audit gate and its expiry rule (`.github/pip-audit-known.txt`,
  `docs/CI_CD.md`), the weekly Dependabot run (`.github/dependabot.yml`) and the 22 controls
  (`docs/AI_SECURITY.md`).
- `.venv\Scripts\python -m pytest tests/unit/docs -q -p no:cacheprovider` (result in the pull request).
- `.venv\Scripts\python -m ruff check tests/unit/docs/test_gov01_policy.py`.

## Not done here, and why

- **The members' confirmations (part 6).** Only the members can give them; see decision 8.
- **Legal confirmation.** The PDPA readings are the planner's, not legal advice. Roles (controller and
  processor), the transfer basis and the breach clock are open questions for SAIC and, where needed, a
  lawyer.
- **Swinburne's unit rules.** They sit inside Canvas and were not read; the open questions name the unit
  convenor as the person to ask.
