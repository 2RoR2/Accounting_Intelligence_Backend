"""SEC-01: sign-in and authenticator recovery.

The first class needs no database. The second runs with TEST_DATABASE_URL pointing at a disposable local
PostgreSQL (tests/conftest.py refuses anything else); it creates one unique schema and drops it afterwards.
All accounts, passwords and seeds here are synthetic.
"""
import logging
import os
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psycopg
from cryptography.fernet import InvalidToken
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

import main as api
import security.authentication as auth
import services.routes.security.routes as security_routes
from security import events
from security.authentication import (
    backup_code_hash,
    hash_password,
    totp_code,
    totp_step,
)
from security.refusals import refuse, request_id

PASSWORD = "StrongPass123!"
SEED = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
AUTH_SECRET = "sec01-unit-test-auth-secret-" * 2
NEW_KEY = "sec01-unit-test-seed-key-0123456789abcdef"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}


def _request(headers=None, host="10.0.0.9", state=None):
    return SimpleNamespace(headers={k.lower(): v for k, v in (headers or {}).items()},
                           client=SimpleNamespace(host=host), state=state or SimpleNamespace(),
                           method="POST", url=SimpleNamespace(path="/api/auth/login"))


class RefusalAndAddressTests(unittest.TestCase):
    def setUp(self):
        auth._seed_key_warned.clear()
        self.env = patch.dict(os.environ, {"AUTH_SECRET": AUTH_SECRET})
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("TOTP_ENCRYPTION_KEY", None)
        os.environ.pop("CLIENT_ADDRESS_PROXY_HOPS", None)

    def test_refusal_carries_code_and_the_logged_request_id(self):
        request = _request()
        with self.assertLogs("security.refusals", level="WARNING") as logs:
            exc = refuse(request, 401, "AUTH_INVALID_CREDENTIALS", "Words.", why="wrong_password")
        rid = exc.detail["requestId"]
        self.assertEqual(exc.status_code, 401)
        self.assertEqual(exc.detail["code"], "AUTH_INVALID_CREDENTIALS")
        self.assertEqual(exc.headers["X-Request-ID"], rid)
        self.assertIn(f"request_id={rid}", logs.output[0])
        self.assertIn("why=wrong_password", logs.output[0])
        self.assertNotIn("wrong_password", exc.detail["message"])
        # One request keeps one ID, and the SEC-04 middleware's ID wins when present.
        self.assertEqual(request_id(request), rid)
        self.assertEqual(request_id(_request(state=SimpleNamespace(request_id="from-middleware"))), "from-middleware")

    def test_client_address_reads_the_entry_the_proxy_appended(self):
        spoofed = {"X-Forwarded-For": "1.2.3.4, 203.0.113.7"}
        self.assertEqual(events.client_address(_request(spoofed)), "203.0.113.7")
        self.assertEqual(events.client_address(_request()), "10.0.0.9")
        self.assertEqual(events.client_address(_request({"X-Forwarded-For": "not-an-ip"})), "10.0.0.9")
        with patch.dict(os.environ, {"CLIENT_ADDRESS_PROXY_HOPS": "2"}):
            self.assertEqual(events.client_address(_request(spoofed)), "1.2.3.4")
        with patch.dict(os.environ, {"CLIENT_ADDRESS_PROXY_HOPS": "0"}):
            self.assertEqual(events.client_address(_request(spoofed)), "10.0.0.9")

    def test_seed_key_missing_falls_back_to_the_old_key_with_a_warning(self):
        with self.assertLogs("security.authentication", level="WARNING") as logs:
            stored = auth.encrypt_totp_secret(SEED)
        self.assertIn("TOTP_ENCRYPTION_KEY is not set", logs.output[0])
        self.assertEqual(auth.decrypt_totp_secret_for_use(stored), (SEED, False))
        self.assertEqual(auth._legacy_fernet().decrypt(stored.encode()).decode(), SEED)

    def test_seed_under_the_old_key_decrypts_and_asks_for_rekey(self):
        legacy = auth.encrypt_totp_secret(SEED)  # no TOTP_ENCRYPTION_KEY yet
        with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY": NEW_KEY}):
            self.assertEqual(auth.decrypt_totp_secret_for_use(legacy), (SEED, True))
            fresh = auth.encrypt_totp_secret(SEED)
            self.assertEqual(auth.decrypt_totp_secret_for_use(fresh), (SEED, False))
        # The new key is its own secret: the old derivation cannot read a seed stored under it.
        with self.assertRaises(InvalidToken):
            auth._legacy_fernet().decrypt(fresh.encode())

    def test_short_seed_key_is_ignored(self):
        with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY": "too-short"}),                 self.assertLogs("security.authentication", level="WARNING") as logs:
            stored = auth.encrypt_totp_secret(SEED)
        self.assertIn("shorter than 32", logs.output[0])
        self.assertEqual(auth._legacy_fernet().decrypt(stored.encode()).decode(), SEED)

    def test_totp_step_names_the_matching_counter(self):
        now = 1_800_000_000
        self.assertEqual(totp_step(SEED, totp_code(SEED, now), now), now // 30)
        self.assertEqual(totp_step(SEED, totp_code(SEED, now - 30), now), now // 30 - 1)
        self.assertIsNone(totp_step(SEED, totp_code(SEED, now - 90), now))


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL integration tests")
class SigninHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url = os.environ["TEST_DATABASE_URL"]
        cls.schema = "sec01_test_" + uuid.uuid4().hex
        with psycopg.connect(cls.url) as db:
            db.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
            db.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema)))
        cls.addClassCleanup(cls._drop_schema)
        import sys
        cls.patches = [patch.object(module, "connect", cls.connect) for name, module in list(sys.modules.items())
                       if (name == "main" or (name.startswith("services.routes.") and name.endswith(".routes")))
                       and hasattr(module, "connect")]
        for item in cls.patches:
            item.start()
        cls.addClassCleanup(lambda: [item.stop() for item in cls.patches])
        with cls.connect() as db:
            schema = (Path(__file__).resolve().parents[3] / "database/PostgreSQL Database schema.sql").read_text(encoding="utf-8-sig")
            db.execute(schema[schema.index("CREATE TABLE tenants ("):])

    @classmethod
    def connect(cls):
        db = psycopg.connect(cls.url, row_factory=dict_row)
        db.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(cls.schema)))
        return db

    @classmethod
    def _drop_schema(cls):
        with psycopg.connect(cls.url) as db:
            db.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(cls.schema)))

    def setUp(self):
        auth._seed_key_warned.clear()
        self.env = patch.dict(os.environ, {"AUTH_SECRET": AUTH_SECRET, "COOKIE_SECURE": "false"})
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("TOTP_ENCRYPTION_KEY", None)
        os.environ.pop("CLIENT_ADDRESS_PROXY_HOPS", None)
        with self.connect() as db:
            db.execute("""TRUNCATE users,tenants,auth_rate_limits,auth_challenges,audit_logs,mfa_backup_codes,
                mfa_recovery_requests,password_challenges,web_sessions CASCADE""")
            self.tenant = db.execute("""INSERT INTO tenants(name,registration_number,admin_email)
                VALUES ('SEC01 Test Co','REG-SEC01','admin@sec01.test') RETURNING id""").fetchone()["id"]
        self.admin_id = self.add_user("admin@sec01.test", "local_admin", seed=SEED)
        mail = patch.object(security_routes, "send_login_code")
        self.login_mail = mail.start()
        self.addCleanup(mail.stop)
        reset_mail = patch.object(security_routes, "send_reset_code")
        self.reset_mail = reset_mail.start()
        self.addCleanup(reset_mail.stop)
        self.client = self.new_client()

    def new_client(self, address="198.51.100.10"):
        client = TestClient(api.app, headers={**HEADERS, "X-Forwarded-For": address})
        self.addCleanup(client.close)
        return client

    def add_user(self, email, role, *, seed=None, tenant=True):
        with self.connect() as db:
            return db.execute("""INSERT INTO users(tenant_id,name,email,password_hash,role,status,totp_enabled,totp_secret_enc)
                VALUES (%s,%s,%s,%s,%s,'active',%s,%s) RETURNING id""",
                (self.tenant if tenant else None, email.split("@")[0], email, hash_password(PASSWORD), role,
                 bool(seed), auth.encrypt_totp_secret(seed) if seed else None)).fetchone()["id"]

    def add_backup_codes(self, user_id, *codes):
        with self.connect() as db:
            for code in codes:
                db.execute("INSERT INTO mfa_backup_codes(user_id,code_hash) VALUES (%s,%s)", (user_id, backup_code_hash(code)))

    def post(self, path, body=None, client=None):
        return (client or self.client).post("/api/" + path, json=body or {})

    def login(self, email="admin@sec01.test", password=PASSWORD, client=None):
        return self.post("auth/login", {"email": email, "password": password}, client)

    def code(self, seed=SEED, offset=0):
        return totp_code(seed, time.time() + offset)

    def actions(self):
        with self.connect() as db:
            return [row["action"] for row in db.execute("SELECT action FROM audit_logs ORDER BY created_at, action")]

    def user(self, user_id):
        with self.connect() as db:
            return db.execute("SELECT * FROM users WHERE id=%s", (user_id,)).fetchone()

    def assertRefused(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], code)
        self.assertEqual(detail["requestId"], response.headers["X-Request-ID"])
        return detail

    # --- The flaw in 12.2: a password alone replaced a privileged account's authenticator -----------------

    def test_password_only_recovery_is_refused(self):
        before = self.user(self.admin_id)["totp_secret_enc"]
        response = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": PASSWORD})
        self.assertRefused(response, 403, "RECOVERY_SECOND_FACTOR_REQUIRED")
        self.assertNotIn("totpSecret", response.text)
        self.assertNotIn("ai_mfa", self.client.cookies)
        self.assertEqual(self.user(self.admin_id)["totp_secret_enc"], before)
        self.assertIn("RECOVERY_REFUSED", self.actions())

    def test_recovery_with_current_code_re_enrols(self):
        response = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": PASSWORD, "code": self.code()})
        self.assertEqual(response.status_code, 200, response.text)
        new_seed = response.json()["totpSecret"]
        self.assertNotEqual(new_seed, SEED)
        # The old authenticator stays in place until the new one is proved.
        self.assertEqual(auth.decrypt_totp_secret(self.user(self.admin_id)["totp_secret_enc"]), SEED)
        verified = self.post("auth/verify-mfa", {"code": totp_code(new_seed)})
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(auth.decrypt_totp_secret(self.user(self.admin_id)["totp_secret_enc"]), new_seed)
        self.assertTrue({"RECOVERY_STARTED", "AUTHENTICATOR_ENROLLED", "SIGNIN_SUCCEEDED"} <= set(self.actions()))

    def test_recovery_with_backup_code_works_once(self):
        self.add_backup_codes(self.admin_id, "ABCD1234-EF567890")
        body = {"email": "admin@sec01.test", "password": PASSWORD, "backupCode": "abcd1234-ef567890"}
        self.assertEqual(self.post("auth/recover-authenticator", body).status_code, 200)
        self.assertRefused(self.post("auth/recover-authenticator", body), 400, "RECOVERY_FACTOR_INVALID")

    def test_recovery_with_wrong_code_is_refused(self):
        wrong = "000000" if self.code() != "000000" else "111111"
        response = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": PASSWORD, "code": wrong})
        self.assertRefused(response, 400, "RECOVERY_FACTOR_INVALID")
        self.assertNotIn("totpSecret", response.text)

    def test_recovery_hides_which_accounts_exist(self):
        unknown = self.post("auth/recover-authenticator", {"email": "nobody@sec01.test", "password": PASSWORD, "code": "123456"})
        wrong = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": "WrongPass123!", "code": "123456"})
        self.add_user("clerk@sec01.test", "accountant")
        accountant = self.post("auth/recover-authenticator", {"email": "clerk@sec01.test", "password": PASSWORD})
        first = self.assertRefused(unknown, 401, "AUTH_INVALID_CREDENTIALS")
        for response in (wrong, accountant):
            self.assertEqual(self.assertRefused(response, 401, "AUTH_INVALID_CREDENTIALS")["message"], first["message"])

    def test_super_admin_approval_allows_re_enrolment(self):
        self.add_user("root@sec01.test", "super_admin", seed=SEED, tenant=False)
        # The admin has lost the authenticator: sign in with the password, then ask for recovery.
        self.assertTrue(self.login().json()["mfaRequired"])
        requested = self.post("auth/mfa-recovery-requests/lost-authenticator", {"reason": "Phone lost"})
        self.assertEqual(requested.status_code, 200, requested.text)
        # A Super Admin approves it.
        admin_client = self.new_client("198.51.100.20")
        self.assertEqual(self.login("root@sec01.test", client=admin_client).status_code, 200)
        self.assertEqual(self.post("auth/verify-mfa", {"code": self.code()}, admin_client).status_code, 200)
        approved = self.post(f"admin/mfa-recovery-requests/{requested.json()['id']}/approve", client=admin_client)
        self.assertEqual(approved.status_code, 200, approved.text)
        # Now the password leads to enrolment, as it does for any account without an authenticator.
        response = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["enrollmentRequired"])
        self.assertTrue({"RECOVERY_REQUESTED", "RECOVERY_APPROVED", "RECOVERY_STARTED"} <= set(self.actions()))

    # --- Second factor at sign-in -----------------------------------------------------------------------

    def test_enrolled_account_still_signs_in_with_password_and_authenticator(self):
        challenge = self.login()
        self.assertEqual(challenge.status_code, 200, challenge.text)
        self.assertEqual(challenge.json(), {"mfaRequired": True, "enrollmentRequired": False})
        verified = self.post("auth/verify-mfa", {"code": self.code()})
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        self.assertEqual(self.actions().count("SIGNIN_SUCCEEDED"), 1)
        self.assertIn("SIGNIN_PASSWORD_ACCEPTED", self.actions())

    def test_account_enrolled_under_old_key_signs_in_and_is_rekeyed(self):
        legacy = self.user(self.admin_id)["totp_secret_enc"]  # stored with no TOTP_ENCRYPTION_KEY
        os.environ["TOTP_ENCRYPTION_KEY"] = NEW_KEY
        self.login()
        self.assertEqual(self.post("auth/verify-mfa", {"code": self.code()}).status_code, 200)
        stored = self.user(self.admin_id)["totp_secret_enc"]
        self.assertNotEqual(stored, legacy)
        self.assertEqual(auth.decrypt_totp_secret_for_use(stored), (SEED, False))
        self.assertIn("TOTP_SEED_REKEYED", self.actions())

    def test_used_code_is_refused_inside_its_window(self):
        code = self.code()
        self.login()
        self.assertEqual(self.post("auth/verify-mfa", {"code": code}).status_code, 200)
        self.post("auth/logout")
        self.login()
        self.assertRefused(self.post("auth/verify-mfa", {"code": code}), 400, "MFA_CODE_INVALID")
        # The next step's code is still accepted.
        self.assertEqual(self.post("auth/verify-mfa", {"code": self.code(offset=30)}).status_code, 200)
        with self.connect() as db:
            details = [r["details"] for r in db.execute("SELECT details FROM audit_logs WHERE action='MFA_CODE_REJECTED'")]
        self.assertTrue(any("code_already_used" in d for d in details), details)

    def test_backup_code_signs_in_once(self):
        self.add_backup_codes(self.admin_id, "0A1B2C3D-4E5F6A7B", "11111111-22222222")
        self.login()
        self.assertEqual(self.post("auth/verify-mfa", {"code": "0A1B2C3D-4E5F6A7B"}).status_code, 200)
        self.post("auth/logout")
        self.login()
        self.assertRefused(self.post("auth/verify-mfa", {"code": "0a1b2c3d4e5f6a7b"}), 400, "MFA_CODE_INVALID")
        with self.connect() as db:
            used = db.execute("SELECT count(*) AS n FROM mfa_backup_codes WHERE used_at IS NOT NULL").fetchone()["n"]
        self.assertEqual(used, 1)
        self.assertIn("BACKUP_CODE_USED", self.actions())

    def test_backup_code_cannot_finish_enrolment(self):
        new_id = self.add_user("new@sec01.test", "local_admin")
        self.add_backup_codes(new_id, "ABCDABCD-12341234")
        self.assertTrue(self.login("new@sec01.test").json()["enrollmentRequired"])
        self.assertRefused(self.post("auth/verify-mfa", {"code": "ABCDABCD-12341234"}), 400, "MFA_CODE_INVALID")
        self.assertFalse(self.user(new_id)["totp_enabled"])

    # --- Sign-in failures and events ----------------------------------------------------------------------

    def test_wrong_email_and_wrong_password_get_one_code_and_are_logged(self):
        unknown = self.login("nobody@sec01.test")
        wrong = self.login(password="WrongPass123!")
        first = self.assertRefused(unknown, 401, "AUTH_INVALID_CREDENTIALS")
        self.assertEqual(self.assertRefused(wrong, 401, "AUTH_INVALID_CREDENTIALS")["message"], first["message"])
        with self.connect() as db:
            rows = db.execute("SELECT user_id,role,resource,details FROM audit_logs WHERE action='SIGNIN_FAILED' ORDER BY created_at").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]["user_id"])
        self.assertEqual(rows[0]["role"], "system")
        self.assertNotIn("nobody@sec01.test", rows[0]["resource"] + rows[0]["details"])
        self.assertIn(f"request_id={first['requestId']}", rows[0]["details"])
        self.assertIn("address=198.51.100.10", rows[0]["details"])
        self.assertEqual(rows[1]["user_id"], self.admin_id)
        self.assertNotIn(PASSWORD, " ".join(r["details"] for r in rows))

    def test_wrong_code_is_logged(self):
        self.login()
        wrong = "000000" if self.code() != "000000" else "111111"
        self.assertRefused(self.post("auth/verify-mfa", {"code": wrong}), 400, "MFA_CODE_INVALID")
        self.assertIn("MFA_CODE_REJECTED", self.actions())

    # --- Limits: per account and per client address ----------------------------------------------------

    def test_login_limit_per_account(self):
        for index in range(security_routes.LOGIN_ACCOUNT_LIMIT[0]):
            self.login(password="WrongPass123!", client=self.new_client(f"192.0.2.{index + 1}"))
        self.assertRefused(self.login(client=self.new_client("192.0.2.200")), 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_login_limit_per_address_counts_failures_only(self):
        with patch.object(security_routes, "LOGIN_ADDRESS_FAILURES", (3, 900)):
            for _ in range(5):  # successes do not count
                self.assertEqual(self.login().status_code, 200)
            with self.connect() as db:
                db.execute("DELETE FROM auth_rate_limits")  # reset the per-account counter only
            for index in range(3):
                self.login(f"person{index}@sec01.test")
            self.assertRefused(self.login(), 429, "AUTH_TOO_MANY_ATTEMPTS")
            self.assertEqual(self.login(client=self.new_client("198.51.100.99")).status_code, 200)

    def test_spoofed_forwarded_for_does_not_escape_the_address_limit(self):
        with patch.object(security_routes, "LOGIN_ADDRESS_FAILURES", (2, 900)):
            for index in range(2):
                self.login(f"person{index}@sec01.test", client=self.new_client(f"10.9.9.{index}, 198.51.100.10"))
            response = self.login(client=self.new_client("10.9.9.77, 198.51.100.10"))
        self.assertRefused(response, 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_code_check_limit_per_account(self):
        with patch.object(security_routes, "MFA_ACCOUNT_FAILURES", (2, 900)):
            # The final attempt comes from another address, so only the per-account counter can refuse it.
            client = self.new_client("192.0.2.50")
            for index in range(2):
                self.login(client=client)
                self.post("auth/verify-mfa", {"code": "ABCDEF12-ABCDEF12"}, client)
            other = self.new_client("192.0.2.60")
            self.login(client=other)
            self.assertRefused(self.post("auth/verify-mfa", {"code": self.code()}, other), 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_code_check_limit_per_address(self):
        with patch.object(security_routes, "MFA_ADDRESS_FAILURES", (2, 900)):
            for _ in range(2):
                self.post("auth/verify-mfa", {"code": "123456"})  # no live challenge
            self.login()
            self.assertRefused(self.post("auth/verify-mfa", {"code": self.code()}), 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_recovery_limit_per_account(self):
        body = {"email": "admin@sec01.test", "password": PASSWORD}
        for index in range(security_routes.RECOVERY_ACCOUNT_LIMIT[0]):
            self.post("auth/recover-authenticator", body, self.new_client(f"192.0.2.{index + 1}"))
        self.assertRefused(self.post("auth/recover-authenticator", body, self.new_client("192.0.2.200")),
                           429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_recovery_limit_per_address(self):
        with patch.object(security_routes, "RECOVERY_ADDRESS_FAILURES", (2, 3600)):
            for index in range(2):
                self.post("auth/recover-authenticator", {"email": f"p{index}@sec01.test", "password": PASSWORD, "code": "123456"})
            response = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": PASSWORD, "code": self.code()})
        self.assertRefused(response, 429, "AUTH_TOO_MANY_ATTEMPTS")

    # --- Password reset code (decision B1) -------------------------------------------------------------

    def test_reset_code_lasts_ten_minutes(self):
        self.add_user("clerk@sec01.test", "accountant")
        self.assertEqual(self.post("auth/forgot-password", {"email": "clerk@sec01.test"}).status_code, 200)
        with self.connect() as db:
            seconds = db.execute("SELECT extract(epoch FROM expires_at - sent_at) AS s FROM password_challenges").fetchone()["s"]
        self.assertAlmostEqual(float(seconds), 600, delta=5)
        from services.notifications import mailer
        source = Path(mailer.__file__).read_text(encoding="utf-8")
        self.assertIn('"password reset code", "10 minutes"', source)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    unittest.main()
