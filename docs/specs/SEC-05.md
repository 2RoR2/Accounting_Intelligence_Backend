# SEC-05 · Security events and alerts

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md` line 2988)

- Goal and tier: a person hears about a security event the same day (12.2, A09). Moves no tier.
- Touches: new `services/alerts/rules.py`; new `services/agents/jobs/security_digest.py`, found by folder as AG-08
  provides; new `tests/unit/security/test_alert_rules.py`.
- Needs: AG-08 for the scheduler tick, MAIL-01 for safe sending, SEC-01 for the sign-in events.
- Done when: a short fixed list raises an alert to the company's local admin and to the platform admin:
  - an authenticator re-enrolled;
  - repeated failed sign-ins;
  - a lane paused or stepped down;
  - a failed chain check;
  - the intake mode switched;
  - the stop switch used;
  - a platform ceiling raised (added on 17 December; 15.11).

  Everything else goes into one daily digest. An alert names the request ID or the log row, so the event can be
  found. Alerts are capped so that they cannot use up the mail allowance (6.2). The job reads the audit log and the
  agent log and sends through the existing mailer.
- Measure: each rule fires once on a seeded event and not twice.
- Limit: the job runs on the agent scheduler, which does nothing while `AGENTS` is `off`. On such a host the events
  are still logged and shown in the audit screen, but no alert is sent.

The coordinator's brief for round 8 added:
- with `AGENTS` off, nothing is sent;
- tests run with `EMAIL_PROVIDER=capture`;
- say so if the intake-mode event does not exist yet (MAIL-02 is later);
- take the conservative option each time.

## What it does

### The rules (`services/alerts/rules.py`)

There are seven rules. Each reads only, and each alert carries a key that names one event.

| Rule | Source | Fires on | Key |
|---|---|---|---|
| `authenticator_reenrolled` | `audit_logs`, SEC-01 | `AUTHENTICATOR_ENROLLED` with `reason=replaced_after_recovery` | `audit_logs:<row id>` |
| `signin_failures` | `audit_logs`, SEC-01 | 5 of `SIGNIN_FAILED`, `MFA_CODE_REJECTED`, `RECOVERY_FAILED` on one known account within 15 minutes | `signin_failures:<user id>:<company day>` |
| `lane_paused` | `audit_logs`, AG-05 | `agent_policy.paused` for a lane or an agent (`agent.<key>`) | `audit_logs:<row id>` |
| `lane_stepped_down` | `audit_logs`, AG-05 | `agent_policy.lane_set` to a lower mode (live to shadow or off, shadow to off) | `audit_logs:<row id>` |
| `chain_check_failed` | agent log | `ledger.verify_company` finds a bad row in `agent_actions` or `agent_action_events` | `chain:<table>:<first bad seq>` |
| `stop_switch` | `audit_logs`, AG-05 | `agent_policy.paused` or `agent_policy.resumed` for `*` (set or lifted) | `audit_logs:<row id>` |
| `platform_ceiling_raised` | `audit_logs`, AG-05 | `agent_policy.platform_raised` (the platform row, no company) | `audit_logs:<row id>` |

**The intake mode switched is not a rule yet.** No intake-mode setting or event exists on `features` (d33c44f).
MAIL-02 adds the setting; it should add its rule to `RULES` and `alert_for_row` in this file, as RBAC-04 will for
support access.

**Where an alert points.** Each alert names the request ID when the event has one (SEC-01's events), and always the
`audit_logs` row. A chain alert names the agent log table and the `seq` of the first bad row.

**What a mail leaves out.** It names people, as the audit screen does, but never the address, a code, a secret or an
amount from the books.

**The digest.** `digest_counts` counts one company's security events for one day, by kind:
- SEC-01's events (upper-case action names);
- AG-05's `agent_policy.*` changes;
- the agent log's `rejected`, `failed`, `flagged` and `undone` events.

### The job (`services/agents/jobs/security_digest.py`)

`JOB_TYPE = "security.digest"`, `AGENT = "controls"`, `EVERY = 1 hour`. AG-08's tick finds it by folder and queues it
once an hour for each company with an active Controls agent (AG-03 creates all seven agents together).

Each run takes one advisory lock shared by every company, then works in one transaction:

1. **Alerts.**
   - The rules give the alerts of the last 48 hours. An alert whose key already has a `security_alert.raised` row is
     dropped: for that company, or, for a platform-wide alert to the platform admin, with no company.
   - Each new alert gets its `security_alert.raised` row.
   - Each recipient gets one mail with every new alert of that run.
2. **Caps.** A mail within the caps gets a `security_alert.mailed` row. A mail over a cap gets a
   `security_alert.held` row, and the next digest reports it.
3. **Digest.**
   - At the first run of a company day (Asia/Kuala_Lumpur), the previous day is counted and recorded as
     `security_digest.sent`.
   - The digest is mailed to the company's local admins only when something happened.
   - It holds kinds and counts, plus the number of alerts raised, held and failed.

**After the commit,** the mails are sent through MAIL-01's guarded sender (`mailer._deliver`). A mail that fails
gets a `security_alert.mail_failed` row with its reason code and the address masked. It is not retried.

**Recipients.**
- The company's active local admins.
- Every active super admin.
- Never an agent, and never anyone outside the company the event belongs to.
- A platform ceiling raise reaches each company's local admins at that company's next run, and the platform admin
  once.

**Caps (plan 6.2).** Brevo's 300 messages a day are shared with sign-in codes and invitations. Each company day
allows:
- at most 10 alert mails for one company's events, to its admins and the platform admin together;
- at most 40 alert and digest mails across the platform.

Bundling one run's alerts into one mail per person keeps a burst of events to a few messages.

**`AGENTS` off.**
- The tick returns before anything (AG-08), so the job is never queued.
- `run()` checks again and returns before reading or sending.
- The events stay in `audit_logs` and the audit screen, as the package's limit says.

## Decisions (the conservative option each time)

1. **No migration, and records in `audit_logs`.**
   - The Touches list has no schema file. `audit_logs` is append-only (`20261217_audit_logs_append_only.sql`), so a
     "raised" row can never be removed to make an alert fire again.
   - Rows are written as the company's Controls agent (role `agent`), so the audit screen shows who wrote them.
2. **Once means once.**
   - The job records the alert in the same transaction that plans the mail, and sends only after the commit.
   - A failed send is recorded and reported in the digest, never retried. This prefers a missed mail, which the
     digest reports, over a second one.
3. **The failed sign-in threshold is 5 in 15 minutes per account,** half of SEC-01's own lock (10 in 15 minutes):
   - The rule counts password, code and recovery failures together.
   - It raises at most one alert per account per company day; later failures that day are counted in the digest.
4. **Unknown-account failures** (an email that matches no account) have no company, so a company job cannot own
   them. They are not alerted. They are in the audit log, and follow-up 3 covers them.
5. **Pausing one agent counts as "a lane paused".** Lifting a lane pause goes to the digest. Both setting and lifting
   the stop switch alert, since lifting it re-enables the agents.
6. **"Stepped down" is a logged change to a lower mode.**
   - A live lane whose owner left reads as shadow only at decision time (AG-05). That is not logged, so it is not
     alerted here; follow-up 2 covers it.
7. **The job runs the chain check itself, every hour.** Nothing else runs it yet (AG-24's nightly sweep is later).
   - It walks the company's two log tables in order.
   - A broken chain is alerted once per first bad row.
8. **The platform admin gets alerts, not a digest.** AG-08 schedules per company, so one platform digest would need
   a platform job (follow-up 3). Platform-wide events reach the platform admin once.
9. **The digest is sent only when something happened.** It is recorded either way, so it is counted once a day.
10. **Mail goes through `mailer._deliver`.**
    - MAIL-01 has no public function for a plain notice, and `mailer.py` is outside Touches.
    - `_deliver` runs MAIL-01's guard: capture, the allowlist and the reserved-domain refusal (follow-up 4).
11. **The lookback is 48 hours.** A job delayed by an idle app still finds the event. An event older than that when
    alerts are first switched on is not alerted, only counted in its day's digest.
12. **The tests that need a database are in the unit file the package names.** They are skipped without
    `TEST_DATABASE_URL`, rather than living in a new `tests/integration` file outside Touches.

## Outside the Touches list

- `services/alerts/__init__.py`: a one-line package file. The plan's ownership table gives `services/alerts/` to
  SEC-05.
- `tests/unit/agents/test_dispatcher.py`: two AG-08 tests assumed the jobs folder held no job.
  - One now asserts the folder holds exactly `security.digest`.
  - The other sets an empty handler set for its "no handler" case.
  - AG-08's contract is "later packages add files only"; these tests were written before any file existed.
- `docs/specs/SEC-05.md`: this file, which every package adds.

## How it was checked

All runs used Windows, Python 3.13 and a throwaway PostgreSQL 18 on `127.0.0.1`, with synthetic companies only and
`EMAIL_PROVIDER=capture`. The comparison base is `origin/features` at d33c44f, run the same way.

| Check | Command | Result |
|---|---|---|
| The new tests, no database | `pytest tests/unit/security/test_alert_rules.py` | 24 passed, 5 skipped |
| The new tests, with the disposable database | the same, with `TEST_DATABASE_URL` set | 29 passed |
| Agent unit tests | `pytest tests/unit/agents tests/unit/security/test_alert_rules.py` | 219 passed, 5 skipped |
| Agent, audit, bank, document and role-matrix PostgreSQL files, plus `tests/unit/security` and `tests/unit/agents` | see "Comparison" | see "Comparison" |
| Full suite without a database | `pytest tests -q -p no:cacheprovider --ignore=tests/acceptance --ignore=tests/live` on both sides | see "Comparison" |
| Lint | `ruff check services/alerts services/agents/jobs tests/unit/security/test_alert_rules.py tests/unit/agents/test_dispatcher.py` | clean |
| Types | `mypy -m services.alerts.rules -m services.agents.jobs.security_digest --ignore-missing-imports --follow-imports=silent --explicit-package-bases` | no issues |

The database tests seed through the real writers: `security.events.record` (SEC-01), `policy_store.pause`, `lift`,
`set_lane` and `save_platform` (AG-05), and `ledger.append_action`. Against the done-when, they show:

- **Each rule fires once and not twice.** One company with one seeded event per rule raises exactly 8 alerts on the
  first run:
  - re-enrolled, failed sign-ins, lane paused, stepped down, chain check and platform raise, once each;
  - the stop switch twice, once when set and once when lifted.

  Each of the two local admins and the platform admin gets one mail. A second run raises nothing and sends nothing.
  A sixth failed sign-in the same day raises nothing.
- **Things that do not alert:** a first enrolment, a step up (off to shadow), a lifted lane pause and a successful
  sign-in.
- **Each mail points to the event.** It names `request ID req-sec05-reenrol`, the failure's request ID, `agent log
  agent_actions, seq 2` for the tampered row and the platform raise's `audit_logs` row. It contains no address.
- **Another company stays out.** The second company's mail has its own stop switch and the platform raise, and
  nothing of the first company's. The platform admin is not sent the platform raise a second time.
- **The company cap.** With the cap at 2 and four recipients, 2 mails go and 2 are held. Next day's digest says "Alert
  mails held back by the daily cap: 2" and lists `agent_policy.paused: 1`. A second run that day sends no second
  digest.
- **The platform cap** counts every company's mails: with one mail left, one goes and two are held.
- **A failed mail.** A local admin on `example.test` is refused by MAIL-01 (`MAIL_RECIPIENT_RESERVED`). The failure is
  recorded with the address masked and not sent again.
- **`AGENTS` off.**
  - The tick returns `None`, no `agent_jobs` row is queued, `run()` returns `agents_off`, and nothing is recorded or
    mailed.
  - Switched on, `schedule_due` queues the job once, and `run_one` runs it through the dispatcher to `succeeded`,
    mailing the local admin and the platform admin.

### Comparison

Both sides ran the same commands on the same machine; failing test names were compared, not only counts.

| Set | `features` d33c44f | This branch | Failing names only on the branch |
|---|---|---|---|
| PostgreSQL set (below), with `TEST_DATABASE_URL` | 9 failed, 555 passed, 2 skipped | 9 failed, 584 passed, 2 skipped | none |
| Full suite without a database | 124 failed, 3358 passed, 617 skipped | 124 failed, 3382 passed, 622 skipped | none |

- **The PostgreSQL set.** The ten `tests/integration` files for agent actions, the dispatcher, policy, the agent
  schema, the append-only audit log, audit fixes, bank actions, document actions, the idle queue and the role matrix,
  plus `tests/unit/security` and `tests/unit/agents`.
- **The 9 failures** are on `features` too:
  - `test_api_hardening::test_document_preview_uses_file_signature` (5 cases);
  - 3 in `test_integration_safety`;
  - `test_security::test_csrf_and_password_policy`.

## Not tested

- Real delivery through Brevo or SMTP: only `capture`, and MAIL-01's reserved-domain refusal.
- **Same-day delivery on an idle host.** AG-08's tick runs only inside a supervisor cycle, so on an idle API a due run
  waits for the next request, document or the 6-hour safety net. That is still the same day in most cases, but not
  guaranteed.
- Two processes running the job at once. The advisory lock serialises them, but no race was run.
- A large audit log. The "already raised" lookup filters by company, action and resource without an index on those
  columns (follow-up 5).
- The OCR memory peak: no extraction code changed.

## Follow-ups

1. **MAIL-02:** add the "intake mode switched" rule when its setting and event exist.
2. **RBAC-03, RBAC-04 and RBAC-05.**
   - Platform holds should write `agent_policy.paused` and `agent_policy.resumed` rows for `*`, or add their own
     rule.
   - RBAC-04 adds its support-access rule.
   - RBAC-05's "owner left, lane reads shadow" needs an event to alert on.
3. **A platform-level job** for a platform admin digest and for floods of failed sign-ins on unknown accounts (by
   `email_hint`). The dispatcher schedules per company only.
4. **MAIL-01:** a public `send_notice(recipient, subject, text, html)`, so this job stops calling `_deliver`.
5. **A migration:** an index such as `audit_logs (action, resource)` once the log grows.
6. **AG-24:** when the nightly sweep runs the chain check, the rule could read its result instead of walking the
   chain every hour.
