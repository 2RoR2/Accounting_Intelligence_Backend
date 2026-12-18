# DOC-01 · Instruction files and the architecture page

## The package (plan section 9, approved 17 December)

**DOC-01 · Instruction files and the architecture page** (S, risk: low; backend repository; **approved 17 December**)
- Goal and tier: every builder session starts from the same short, true instructions and one map of the
  system (13.4, 13.5). Moves no tier.
- Touches: new `AGENTS.md`; new `CLAUDE.md`; new `docs/ARCHITECTURE.md`; new `docs/adr/` with a template and
  five records; `docs/DEVELOPER_GUIDE.md` and `README.md` (only the out-of-date lines that note 17 lists,
  replaced by a pointer); new `tests/unit/docs/test_doc_paths.py`.
- Needs: nothing. No agreed package owns these files.
- Done when: `AGENTS.md` is under 200 lines and holds what 13.4 point 2 lists; `CLAUDE.md` is the import
  line; every command in the file was run, and its output is in the pull request; a new session of each
  tool, asked how to run one test file, answers from the file; the architecture page fits one page; the five
  records in 13.5 exist; the out-of-date lines are gone.
- Measure: the new test fails when `AGENTS.md` or the architecture page names a path that does not exist.
- Added on 17 December (decided, relayed; 4.11): it also commits `.claude/settings.json` with deny rules for the
  backend repository, for example against reading `.env` (13.4, point 9). It changes every teammate's tool, so the
  pull request lists each rule and why.

## What was built

- `AGENTS.md` (under 140 lines): the commands to set up, migrate, seed, run, run one test file and one test,
  run the database tests, run the full suite, lint, type-check and benchmark; the rules the code does not show
  (13.4 point 2); the definition of done (13.4 point 4); one line to each page in 13.5 that exists.
- `CLAUDE.md`: the single line `@AGENTS.md`.
- `docs/ARCHITECTURE.md`: one page. The two repositories, the hosts, the path of one request, how a company is
  identified, the route registry, the inline Postgres queue, the reading pipeline, where each part lives, and
  what is not built.
- `docs/adr/`: `0000-template.md` and five records: 0001 inline Postgres queue, 0002 lite reading engine, 0003
  agents are users, 0004 the model proposes, rules decide, code acts, 0005 synthetic data only.
- `docs/DEVELOPER_GUIDE.md`: the Redis/RQ and Docling diagram, the old repository tree, the
  `ap_controls_migration.sql` step and the Verification section (which named two test files that do not exist)
  are replaced by pointers to `AGENTS.md` and `docs/ARCHITECTURE.md`.
- `README.md`: the test line is replaced by a pointer to `AGENTS.md`.
- `tests/unit/docs/test_doc_paths.py`: reads every path that `AGENTS.md`, `CLAUDE.md` and
  `docs/ARCHITECTURE.md` name (inline code, fenced command blocks, Markdown links) and fails on any that does not
  exist.
- `.claude/settings.json`: deny rules (below).
- `.gitignore`: `.claude/settings.local.json` and `.claude/worktrees/`.

## Decisions made while building

1. **Python version.** CI and Render use Python 3.12. Some team laptops answer `python` with 2.7, so the file
   says to make the venv with `py -3.13` when `python --version` is wrong. 3.13 was used for every command
   below.
2. **The PowerShell empty-variable trap.** In PowerShell `$env:TEST_DATABASE_URL = ""` deletes the variable,
   and `database/connection.py` then loads the value from `.env`. The no-database suite command therefore uses
   `Remove-Item Env:TEST_DATABASE_URL`, with a comment saying why.
3. **A separate `accounting_test` database.** The database tests drop and create tables, so the file creates a
   disposable `accounting_test` beside the development database.
4. **The seed command.** `docs/LOCALHOST.md` gives `seed-demo-company --pack trading`, which now refuses with
   "Use manage.py seed-knt or reset-knt for Ketapang Nibong Trading." `AGENTS.md` uses `seed-knt` and points to
   `docs/COMPANY_PACKS.md`. `LOCALHOST.md` is outside this package's Touches, so it is left as it is (follow-up).
5. **What the path test reads.** Inline code and the words in command blocks are read from the repository root;
   Markdown links are read from the document's own folder, as GitHub resolves them. A word counts as a path when
   its first folder exists at the root, or it is a bare file name with a known extension. While writing, the test
   caught two faults in the drafts (`YYYYMMDD_name.sql` and a bare `manage.py`).
6. **Out-of-date lines.** Only the lines note 17 lists were changed in `DEVELOPER_GUIDE.md` and `README.md`, each
   replaced by a pointer. The rest of both files is unchanged.
7. **`.gitignore` is outside Touches.** The A4 decision asks that `.claude/settings.local.json` stay ignored.
   Claude Code ignores that file on its own only when it created it, so the rule is written down. The same lines
   ignore `.claude/worktrees/`, which only a local exclude ignored before.
8. **Known failures.** The plan counts 101; a Windows run of the suite on 17 December counted 121 failures
   (92 distinct test names) on `features`. `AGENTS.md` says "over 100" and defines passing as no new failing
   test name.
9. **A `.env` changes the suite.** With the `.env` from the set-up step in the checkout, 10 more tests fail
   (in `tests/extraction/test_execution.py`, `tests/extraction/test_real_document_recovery.py` and
   `tests/integration/test_processing_attempts.py`): `database/connection.py` loads `DATABASE_URL` from it,
   and these tests then reach for a database instead of failing early. `AGENTS.md` says to run both sides of
   a comparison the same way. Making those tests independent of `.env` is a follow-up, outside Touches.

## The deny rules in `.claude/settings.json`

Deny rules are checked before allow rules, and a teammate's own allow rule cannot override them.

| Rule | Why |
|---|---|
| `Read(**/.env)`, `Read(**/.env.*)` | `.env` holds the database URL, `AUTH_SECRET` and API keys. An agent has no need to read it. `.env.*` also matches `.env.example`; permission rules have no `!` exception, so agents see the variable names with `git show HEAD:.env.example`. |
| `Bash(git push * features)`, `Bash(git push * features *)`, `Bash(git push *:features)`, `Bash(git push *:features *)`, `Bash(git push *refs/heads/features*)` | `features` is the shared integration branch; changes reach it only through a reviewed pull request. |
| The same five for `main` | `main` is the release branch. |
| `Bash(git push --force*)`, `Bash(git push * --force*)`, `Bash(git push -f *)`, `Bash(git push * -f)`, `Bash(git push * -f *)`, `Bash(git push * +*)` | No force push or `+refspec` push to any branch: it rewrites history others may have pulled. |
| A `PowerShell(...)` copy of each `Bash(...)` rule | Bash rules do not cover the PowerShell tool, which the team uses on Windows. |

Limits: the rules are a safety net, not a guarantee. They stop the Read tool and the listed push forms, not
every shell command (`Get-Content .env` still works); the real protection is that secrets live only in
git-ignored `.env` files. The push rules are pattern matches on the command text. A bare `git push` while on
`features`, `git -C . push`, `-c` options, `--all`, `--mirror` and combined flags such as `-uf` are not matched.
Branch protection on GitHub remains the real guard. The rules apply to Claude Code only; Codex has its own
settings.

## How it was checked

All against a throwaway Postgres 18 cluster on `127.0.0.1:55432` created for this run, never a shared database.
Docker Desktop did not start its engine on this laptop, so the two `docker compose` lines were not run;
`migrate`, `seed-knt` and the database test ran against the throwaway cluster instead. Synthetic data only. The
seed prints new demo passwords once; they are redacted in the pull request.

| Command | Result |
|---|---|
| `py -3.13 -m venv .venv`, then `pip install -r requirements-dev.txt` | exit 0 |
| `copy .env.example .env` | done (the copy was deleted afterwards) |
| `manage.py migrate` | schema and 15 migrations applied, "Schema prerequisites verified." |
| `manage.py seed-knt` | 2 demo logins, the KNT tally, "PASS: trial balance, P&L, AR/AP open items and bank reconciliation for all three cutoffs." |
| `uvicorn main:app`, `GET /api/health` | 200 `{"status":"ok"}` |
| `pytest tests/unit/docs/test_doc_paths.py` | 8 passed |
| `pytest tests/unit/docs/test_doc_paths.py::test_a_missing_path_is_reported` | 1 passed |
| `pytest tests/integration/test_idempotency_postgres.py` with `TEST_DATABASE_URL` set | 8 passed |
| the full no-database suite | 131 failed, 2710 passed, 437 skipped with a `.env` present; 102 distinct failing names against 92 on `features` run without one. The 10 extra are the `.env` effect (decision 9): with the `.env` removed, those three files fail exactly the 5 tests they fail on `features`. No new failing name otherwise |
| the CI two-file pytest command | 35 passed |
| `ruff check` on the CI files | All checks passed! |
| `mypy` on the CI file | Success: no issues found in 1 source file |
| `scripts\lite_benchmark.py --ai off` | field accuracy 0.0068 (2 of 292), as `DEVELOPER_GUIDE.md` records |

The path test was also broken on purpose: a made-up path in `AGENTS.md` and a made-up record link in the
architecture page each made it fail, and it passed again once they were removed.

Not tested:
- the deny rules in a live Claude Code session (a nested `claude -p` could not authenticate from this session).
  Jonathan can check by asking a new session to read `.env`, and to run `git push origin features`; both should
  be refused;
- "a new session of each tool, asked how to run one test file, answers from the file": a builder session cannot
  start a fresh Codex or Claude Code session. Left for the reviewer;
- the two `docker compose` lines (see above).
