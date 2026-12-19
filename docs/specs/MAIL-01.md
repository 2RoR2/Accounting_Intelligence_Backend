# MAIL-01 · Capture mode for outgoing mail

Spec for the MAIL-01 pull request. Written before the code, then updated with what was found while building.

## Package text (agreed plan, `docs/plan/agentic_ai_brainstorm.md`, section 9)

> **MAIL-01 · Capture mode for outgoing mail** (S, risk: medium; **new in revision 3**)
> - Goal and tier: make sure a test address never reaches a real mail provider. Moves no tier; it protects the
>   reminder lane.
> - Touches: `services/notifications/mailer.py`; new `tests/unit/notifications/test_mail_capture.py`.
> - Needs: nothing. Must merge before AG-31.
> - Done when: `EMAIL_PROVIDER=capture` records the message in the application log, with the recipient masked,
>   and sends nothing; under every provider setting, an address on a reserved test domain is refused before
>   any provider is called; `EMAIL_ALLOWLIST`, when set, limits real sending to the listed addresses or domains
>   and captures the rest, and an entry for an inbox also covers its plus-addresses (added on approval, 5.14);
>   sign-in codes to real addresses work as today.
> - Measure: a test shows that a reminder to a test address reaches no provider under each setting.

Also read: 5.14 and 5.15 (the address plan: fixture users on reserved test domains `[151]`, RFC 2606 and RFC 6761;
plus-addresses on team inboxes), and the AG-03 handover, which asked for the mailer to refuse the agent domain
`agents.accordai.invalid` whatever the provider.

## Scope

In, all in `services/notifications/mailer.py`:

1. One guard, `_guard(recipient, subject, text)`, called first by both senders (`_send_code` for sign-in and
   reset codes, `_deliver` for invitations), so every message the app sends passes it.
2. **Reserved test domains are refused** before any provider is called, with `MailRefused` (a `RuntimeError`
   with a reason code, `MAIL_RECIPIENT_RESERVED`). Reserved means the top-level label is `test`, `example`,
   `invalid` or `localhost`, or the domain is or ends in `example.com`, `example.net` or `example.org`
   (RFC 2606 sections 2 and 3, RFC 6761 section 6). This covers the agent domain `agents.accordai.invalid`,
   the seed's `*.demo.test` fixture users and the DATA-02 fallback addresses.
3. **`EMAIL_PROVIDER=capture`**: the message is written to the application log (logger
   `services.notifications.mailer`, level INFO, marker `MAIL_CAPTURED`) with the recipient masked, the subject
   and the body length, and nothing is sent: no Brevo call, no SMTP connection.
4. **`EMAIL_ALLOWLIST`**, when set (comma separated): under `brevo`, `smtp` or `auto`, a recipient is sent only
   when it matches an entry; every other message is captured as in 3. An entry with `@` is an inbox and also
   covers its plus-addresses (`name@host` covers `name+co3@host`); an entry without `@` (a leading `@` is
   allowed) is a domain and matches that exact domain. Matching ignores case.
5. Provider names accepted: `brevo`, `smtp`, `auto` (the default, unchanged) and `capture`.

Out: the reminder lane itself (AG-31), seeding (DATA-02), route changes, `scripts/load_test.py`, Render settings.

## Decisions

1. **The body is never logged, only its length.** The plan says "records the message"; the invitation body
   holds a single-use activation link (the code already says "never log it") and code emails hold a sign-in or
   reset code. A log is the wrong place for credentials, so capture records recipient (masked), subject, body
   length and the reason (`provider=capture` or `not_allowlisted`). Conservative reading.
2. **Refusal raises, it is not silent.** Callers already turn a mail exception into a coded refusal
   (`AUTH_CODE_DELIVERY_FAILED`, 503) or, for an invitation, hand the activation link back to the admin. A silent
   drop would leave a user waiting for a code that never comes.
3. **The refusal runs before the provider name is checked,** so a `.invalid` address is refused even when
   `EMAIL_PROVIDER` is mistyped, and under `capture` too ("every provider setting").
4. **One narrow exception: an explicit `EMAIL_PROVIDER=smtp` whose `SMTP_HOST` is a loopback address**
   (`localhost`, `127.0.0.0/8`, `::1`) may receive reserved addresses other than `.invalid`. That is a sink on
   the same machine, not a mail provider: `scripts/load_test.py --smtp-sink` signs in as
   `accountant@fnb.demo.test` this way, and refusing it would break the SC5 load test. `.invalid` (agents) is
   refused even there.
5. **The allowlist does not apply to `capture`** (everything is captured) and does not lift the reserved-domain
   refusal. A domain entry matches the exact domain, not its subdomains.
6. **Masking** keeps the first letter of the local part, the first letter of the host and the last label:
   `f***@e***.com`, the same shape as `services/admin/test_users.mask_email`. The plus-tag is hidden. The helper
   is written in the mailer rather than imported, so the mailer gains no dependency on the admin scripts.
7. **Default unchanged.** With `EMAIL_PROVIDER` unset or `auto` and no `EMAIL_ALLOWLIST`, a real address goes to
   Brevo or SMTP exactly as before. The duplicated, unreachable second `auto` block in `_send_code` is removed.
8. **Production value.** The live host should keep `EMAIL_PROVIDER=brevo` (real people sign in with emailed
   codes), with `EMAIL_ALLOWLIST` left unset unless the host holds test data that could email strangers. Local
   machines and CI should use `EMAIL_PROVIDER=capture`. This pull request changes no Render setting.

## Tests

`tests/unit/notifications/test_mail_capture.py`, with Brevo and SMTP stubbed and the network blocked:

- capture: each sender (sign-in code, reset code, invitation) logs one `MAIL_CAPTURED` line with the recipient
  masked and no code or link, and calls no provider;
- the measure: an invitation (the nearest message to a reminder today) to a reserved address reaches no provider
  under `brevo`, `smtp`, `auto`, `capture`, a mistyped provider, and with an allowlist naming that address;
- `.invalid` is refused even under smtp to a loopback host; `.demo.test` is accepted there and refused when the
  SMTP host is not loopback;
- allowlist: a listed inbox and its plus-addresses are sent, a listed domain is sent, the rest are captured;
- default: a real address under `auto`, `brevo` and `smtp` reaches the provider as today.

`tests/unit/security/test_integration_safety.py` sends through the real mailer to `synthetic@example.invalid`;
that address is now refused, so its two tests change recipient to an invented, non-reserved one (providers are
stubbed there). This file is outside the Touches list; the change is forced by the guard the coordinator asked
for, and is listed in the pull request.

## How it was checked (20 December 2026)

Windows, Python 3.13, no `.env` in either checkout, `PYTHON_DOTENV_DISABLED=1`, no `TEST_DATABASE_URL`.

| Check | Result |
|---|---|
| `pytest tests/unit/notifications/test_mail_capture.py` | 76 passed |
| Mailer, invitation and sign-in tests: `test_integration_safety.py`, `test_invitations.py`, `test_signin_hardening.py`, `test_security.py` | all mail tests pass; 4 failures, all present on `origin/features` too (no `AUTH_SECRET` without `.env`); PostgreSQL tests skipped |
| CI's tests: `tests/extraction/test_text_llm.py`, `tests/extraction/test_extraction_lift.py` | 35 passed |
| Full suite (`pytest tests --ignore=tests/acceptance --ignore=tests/live`), this branch and `origin/features` (aa6b2e1) run side by side | both 124 failed; the same 95 failing test names; no new failing name. This branch has 3116 passed, `features` 3040 |
| `ruff check` on the three changed Python files | clean (the import-order fixes in `mailer.py` and `test_integration_safety.py` were there before) |
| `mypy services/notifications/mailer.py --ignore-missing-imports --explicit-package-bases` | no issues |

Not tested: a real Brevo or SMTP send (the instruction for this round forbids it); the PostgreSQL-backed invitation
and sign-in tests (no local database in this run; they stub the mailer anyway); `scripts/load_test.py --smtp-sink`
end to end (covered by the loopback unit test only).

## Follow-ups (not in this diff)

- `POST /api/auth/forgot-password` for an active account on a reserved domain now answers 503 instead of the
  generic 200, which tells a caller that the fixture account exists. The fixture addresses are public in the
  repository already; the route could treat `MailRefused` like an unknown address (outside Touches).
- `docs/LOCALHOST.md` and `.env.example` could document `capture` and `EMAIL_ALLOWLIST` (outside Touches).
