# Round 17 fixes B1: dependencies

Branch from `features` 19d27a8. Dependencies alone, so that the cryptography upgrade can be undone without losing
the other fixes of the package.

## Package

Before 17 January 2027:

1. `.github/pip-audit-known.txt` carries four cryptography advisories and one Pillow advisory that expire on
   2027-01-17. After that date the audit fails for everyone. cryptography is 46.0.7 and needs 50.0.0, a major
   version: read its change notes and test every use (session and code secrets, MyInvois, mail). Upgrade the pins
   and the hash locks, then remove the four lines.
2. Pillow had no fix when this was written. Look again. If there is still none, leave the line and its date alone
   and say so.

## Decisions

1. cryptography is pinned `>=50,<51` and locked at 50.0.2. 51.0.1 is newer, but 51.0.0 had Fernet regressions and
   no advisory asks for it. Only cryptography moved in both lock files.
2. The application uses `Fernet` and `MultiFernet` (`security/authentication.py`), and `scripts/load_test.py` uses
   `x509` and `ec`. Session tokens are HS256, and MyInvois and mail do not import cryptography. The change notes of
   47 to 50 do not alter Fernet.
3. Pillow: 13.0.0 is still the newest release and CVE-2026-137940 has no fix. The line and its date are unchanged.
   **On 17 January 2027 the audit fails again unless someone renews the line or a fix is out.**

## Checked

Windows, Python 3.12 venv from the new `requirements-dev.lock`.

| Check | Result |
|---|---|
| pip-audit on the old `requirements.lock` | the four cryptography advisories and the Pillow one |
| pip-audit on the new lock | the Pillow one only |
| `tests/unit/security/test_fernet_compatibility.py` | a token written by 46.0.7 decrypts |

The lock files were written with `uv pip compile --universal --python-version 3.12 --generate-hashes`, upgrading
only cryptography.

## Not tested

- The full suite (CI runs it).
- Installing the new lock files on Linux outside CI.
- `scripts/load_test.py`.
