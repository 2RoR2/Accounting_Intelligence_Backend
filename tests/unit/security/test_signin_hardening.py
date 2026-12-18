"""SEC-01: sign-in and authenticator recovery.

The first class needs no database. The second runs with TEST_DATABASE_URL pointing at a disposable local
PostgreSQL (tests/conftest.py refuses anything else); it creates one unique schema and drops it afterwards.
All accounts, passwords, seeds and secrets here are synthetic.
"""
import hashlib
import logging
import os
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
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
NEWER_KEY = "sec01-unit-test-seed-key-rotated-fedcba9876"
CLIENT_IP_SECRET = "sec01-unit-test-client-ip-secret-0123456789"
HEADERS = {"X-Requested-With": "AccountingIntelligence", "Origin": "http://localhost:3000"}
ENV_NAMES = ("TOTP_ENCRYPTION_KEY", "TOTP_ENCRYPTION_KEY_PREVIOUS", "CLIENT_ADDRESS_PROXY_HOPS", "CLIENT_IP_HEADER_SECRET")


def _request(headers=None, host="10.0.0.9", state=None):
    return SimpleNamespace(headers={k.lower(): v for k, v in (headers or {}).items()},
                           client=SimpleNamespace(host=host), state=state or SimpleNamespace(),
                           method="POST", url=SimpleNamespace(path="/api/auth/login"))


def _clean_env(test):
    auth._seed_key_warned.clear()
    env = patch.dict(os.environ, {"AUTH_SECRET": AUTH_SECRET, "COOKIE_SECURE": "false"})
    env.start()
    test.addCleanup(env.stop)
    for name in ENV_NAMES:
        os.environ.pop(name, None)


class RefusalAndAddressTests(unittest.TestCase):
    def setUp(self):
        _clean_env(self)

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
        self.assertEqual(events.client_address_info(_request(spoofed)), ("203.0.113.7", False))
        self.assertEqual(events.client_address(_request()), "10.0.0.9")
        self.assertEqual(events.client_address(_request({"X-Forwarded-For": "not-an-ip"})), "10.0.0.9")
        with patch.dict(os.environ, {"CLIENT_ADDRESS_PROXY_HOPS": "2"}):
            self.assertEqual(events.client_address(_request(spoofed)), "1.2.3.4")
        with patch.dict(os.environ, {"CLIENT_ADDRESS_PROXY_HOPS": "0"}):
            self.assertEqual(events.client_address(_request(spoofed)), "10.0.0.9")

    def test_client_ip_header_is_trusted_only_with_the_shared_secret(self):
        named = {"X-Forwarded-For": "203.0.113.7", "X-Client-IP": "198.51.100.44"}
        # Without the variable the header is ignored, whatever secret is sent.
        self.assertEqual(events.client_address_info(_request({**named, "X-Client-IP-Secret": CLIENT_IP_SECRET})),
                         ("203.0.113.7", False))
        with patch.dict(os.environ, {"CLIENT_IP_HEADER_SECRET": CLIENT_IP_SECRET}):
            self.assertEqual(events.client_address_info(_request({**named, "X-Client-IP-Secret": CLIENT_IP_SECRET})),
                             ("198.51.100.44", True))
            for forged in ("", "wrong", CLIENT_IP_SECRET[:-1], CLIENT_IP_SECRET + "x"):
                self.assertEqual(events.client_address_info(_request({**named, "X-Client-IP-Secret": forged})),
                                 ("203.0.113.7", False), forged)
            bad_ip = {**named, "X-Client-IP": "not-an-ip", "X-Client-IP-Secret": CLIENT_IP_SECRET}
            self.assertEqual(events.client_address_info(_request(bad_ip)), ("203.0.113.7", False))

    def test_unusable_client_ip_secret_stops_startup(self):
        events.check_config()  # unset is fine
        for value in ("short", "replace-with-a-random-value-of-32-characters"):
            with patch.dict(os.environ, {"CLIENT_IP_HEADER_SECRET": value}), self.assertRaises(RuntimeError):
                events.check_config()

    def test_email_hint_is_keyed(self):
        hint = events.email_hint("Nobody@Example.test")
        self.assertEqual(hint, events.email_hint(" nobody@example.test "))
        self.assertNotEqual(hint, hashlib.sha256(b"nobody@example.test").hexdigest()[:12])
        with patch.dict(os.environ, {"AUTH_SECRET": AUTH_SECRET + "-other"}):
            self.assertNotEqual(events.email_hint("nobody@example.test"), hint)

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

    def test_rotation_reads_the_previous_key_and_asks_for_rekey(self):
        with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY": NEW_KEY}):
            under_old = auth.encrypt_totp_secret(SEED)
        with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY": NEWER_KEY, "TOTP_ENCRYPTION_KEY_PREVIOUS": NEW_KEY}):
            auth.check_seed_key_config()
            self.assertEqual(auth.decrypt_totp_secret_for_use(under_old), (SEED, True))
            under_new = auth.encrypt_totp_secret(SEED)
            self.assertEqual(auth.decrypt_totp_secret_for_use(under_new), (SEED, False))
        # Once the previous key is dropped, a seed nobody re-encrypted cannot be read: a coded error, not a crash.
        with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY": NEWER_KEY}), self.assertRaises(auth.SeedKeyError):
            auth.decrypt_totp_secret_for_use(under_old)

    def test_unusable_seed_key_stops_startup(self):
        auth.check_seed_key_config()  # unset is fine
        for value in ("too-short", "replace-with-a-random-value-of-32-characters"):
            with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY": value}), self.assertRaises(RuntimeError):
                auth.check_seed_key_config()
        with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY_PREVIOUS": NEW_KEY}), self.assertRaises(RuntimeError):
            auth.check_seed_key_config()  # a previous key without a current one is a half-done rotation
        with patch.dict(os.environ, {"TOTP_ENCRYPTION_KEY": "too-short"}), self.assertRaises(RuntimeError):
            auth.encrypt_totp_secret(SEED)  # never silently falls back to a different key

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
        cls._load_schema()

    @classmethod
    def _load_schema(cls):
        with cls.connect() as db:
            schema = (Path(__file__).resolve().parents[3] / "database/PostgreSQL Database schema.sql").read_text(encoding="utf-8-sig")
            db.execute(schema[schema.index("CREATE TABLE tenants ("):])

    @classmethod
    def _fresh_schema(cls):
        """Drop and rebuild the test schema before each test, as AG-01 does in test_security.py. audit_logs is
        append-only, so `TRUNCATE ... audit_logs ... CASCADE` is refused; dropping the schema fires no trigger."""
        cls._drop_schema()
        with psycopg.connect(cls.url) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(cls.schema)))
        cls._load_schema()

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
        _clean_env(self)
        os.environ["CLIENT_IP_HEADER_SECRET"] = CLIENT_IP_SECRET
        self._fresh_schema()
        with self.connect() as db:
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

    def new_client(self, address="198.51.100.10", *, trusted=True):
        """A browser. trusted: the frontend's server names its address with the shared secret."""
        headers = {**HEADERS, "X-Forwarded-For": address}
        if trusted:
            headers.update({"X-Client-IP": address, "X-Client-IP-Secret": CLIENT_IP_SECRET})
        client = TestClient(api.app, headers=headers)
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

    def sign_in(self, client=None, offset=0):
        """Password and current authenticator code: a signed-in session for the admin."""
        self.assertEqual(self.login(client=client).status_code, 200)
        response = self.post("auth/verify-mfa", {"code": self.code(offset=offset)}, client)
        self.assertEqual(response.status_code, 200, response.text)

    def code(self, seed=SEED, offset=0):
        return totp_code(seed, time.time() + offset)

    def actions(self):
        with self.connect() as db:
            return [row["action"] for row in db.execute("SELECT action FROM audit_logs ORDER BY created_at, action")]

    def user(self, user_id):
        with self.connect() as db:
            return db.execute("SELECT * FROM users WHERE id=%s", (user_id,)).fetchone()

    def count(self, query, *args):
        with self.connect() as db:
            return db.execute(query, args).fetchone()["n"]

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

    def test_code_used_at_sign_in_cannot_start_recovery(self):
        code = self.code()
        self.login()
        self.assertEqual(self.post("auth/verify-mfa", {"code": code}).status_code, 200)
        response = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": PASSWORD, "code": code})
        self.assertRefused(response, 400, "RECOVERY_FACTOR_INVALID")

    def test_parallel_recoveries_with_one_backup_code_succeed_once(self):
        self.add_backup_codes(self.admin_id, "FEEDFACE-0BADF00D")
        body = {"email": "admin@sec01.test", "password": PASSWORD, "backupCode": "FEEDFACE-0BADF00D"}
        self.assertEqual(sorted(self._race(body)), [200, 400])

    def test_parallel_recoveries_with_one_authenticator_code_succeed_once(self):
        body = {"email": "admin@sec01.test", "password": PASSWORD, "code": self.code()}
        self.assertEqual(sorted(self._race(body)), [200, 400])

    def _race(self, body):
        clients = [self.new_client(f"192.0.2.{70 + index}") for index in range(2)]
        barrier = threading.Barrier(2)

        def attempt(client):
            barrier.wait()
            return self.post("auth/recover-authenticator", body, client).status_code

        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(attempt, clients))

    def test_recovery_hides_which_accounts_exist(self):
        unknown = self.post("auth/recover-authenticator", {"email": "nobody@sec01.test", "password": PASSWORD, "code": "123456"})
        wrong = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": "WrongPass123!", "code": "123456"})
        self.add_user("clerk@sec01.test", "accountant")
        accountant = self.post("auth/recover-authenticator", {"email": "clerk@sec01.test", "password": PASSWORD})
        first = self.assertRefused(unknown, 401, "AUTH_INVALID_CREDENTIALS")
        for response in (wrong, accountant):
            self.assertEqual(self.assertRefused(response, 401, "AUTH_INVALID_CREDENTIALS")["message"], first["message"])

    def test_super_admin_approval_allows_re_enrolment_and_clears_the_old_factor(self):
        self.add_user("root@sec01.test", "super_admin", seed=SEED, tenant=False)
        self.add_backup_codes(self.admin_id, "AAAAAAAA-BBBBBBBB")
        laptop = self.new_client("198.51.100.30")
        self.sign_in(laptop)  # a session still open somewhere else
        # The admin has lost the authenticator: sign in with the password, then ask for recovery.
        self.assertTrue(self.login().json()["mfaRequired"])
        requested = self.post("auth/mfa-recovery-requests/lost-authenticator", {"reason": "Phone lost"})
        self.assertEqual(requested.status_code, 200, requested.text)
        # A Super Admin approves it.
        admin_client = self.new_client("198.51.100.20")
        self.assertEqual(self.login("root@sec01.test", client=admin_client).status_code, 200)
        self.assertEqual(self.post("auth/verify-mfa", {"code": self.code(offset=30)}, admin_client).status_code, 200)
        approved = self.post(f"admin/mfa-recovery-requests/{requested.json()['id']}/approve", client=admin_client)
        self.assertEqual(approved.status_code, 200, approved.text)
        # Approval removes the old backup codes and signs the account out everywhere.
        self.assertEqual(self.count("SELECT count(*) AS n FROM mfa_backup_codes WHERE user_id=%s", self.admin_id), 0)
        self.assertEqual(self.count("SELECT count(*) AS n FROM web_sessions WHERE user_id=%s", self.admin_id), 0)
        self.assertEqual(laptop.post("/api/auth/refresh").status_code, 401)
        # Now the password leads to enrolment, as it does for any account without an authenticator.
        response = self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["enrollmentRequired"])
        self.assertTrue({"RECOVERY_REQUESTED", "RECOVERY_APPROVED", "RECOVERY_STARTED"} <= set(self.actions()))

    def test_replacing_the_authenticator_clears_backup_codes_and_other_sessions(self):
        self.add_backup_codes(self.admin_id, "CCCCCCCC-DDDDDDDD", "EEEEEEEE-FFFFFFFF")
        laptop = self.new_client("198.51.100.31")
        self.sign_in(laptop)
        self.assertEqual(laptop.get("/api/auth/me").status_code, 200)
        started = self.post("auth/recover-authenticator",
                            {"email": "admin@sec01.test", "password": PASSWORD, "backupCode": "CCCCCCCC-DDDDDDDD"})
        self.assertEqual(started.status_code, 200, started.text)
        verified = self.post("auth/verify-mfa", {"code": totp_code(started.json()["totpSecret"])})
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)  # the new session works
        self.assertEqual(laptop.get("/api/auth/me").status_code, 401)  # the old one does not
        self.assertEqual(self.count("""SELECT count(*) AS n FROM mfa_backup_codes
            WHERE user_id=%s AND used_at IS NULL""", self.admin_id), 0)
        with self.connect() as db:
            details = db.execute("SELECT details FROM audit_logs WHERE action='AUTHENTICATOR_ENROLLED'").fetchone()["details"]
        self.assertIn("backup_codes_removed=1", details)
        self.assertIn("sessions_revoked=1", details)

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

    def test_untrusted_address_still_signs_in(self):
        """Today's deployment: no trusted header yet. Sign-in works exactly as before."""
        del os.environ["CLIENT_IP_HEADER_SECRET"]
        self.sign_in(self.new_client("203.0.113.5", trusted=False))

    def test_account_enrolled_under_old_key_signs_in_and_is_rekeyed(self):
        legacy = self.user(self.admin_id)["totp_secret_enc"]  # stored with no TOTP_ENCRYPTION_KEY
        os.environ["TOTP_ENCRYPTION_KEY"] = NEW_KEY
        self.login()
        self.assertEqual(self.post("auth/verify-mfa", {"code": self.code()}).status_code, 200)
        stored = self.user(self.admin_id)["totp_secret_enc"]
        self.assertNotEqual(stored, legacy)
        self.assertEqual(auth.decrypt_totp_secret_for_use(stored), (SEED, False))
        self.assertIn("TOTP_SEED_REKEYED", self.actions())

    def test_removing_the_seed_key_after_rekey_is_a_coded_refusal_and_rotation_recovers(self):
        os.environ["TOTP_ENCRYPTION_KEY"] = NEW_KEY
        self.sign_in()  # re-encrypts the seed under NEW_KEY
        self.post("auth/logout")
        del os.environ["TOTP_ENCRYPTION_KEY"]  # the mistake: the key is removed
        self.assertEqual(self.login().status_code, 200)
        with self.assertLogs("security.signin", level="ERROR"):
            response = self.post("auth/verify-mfa", {"code": self.code(offset=30)})
        self.assertRefused(response, 503, "AUTH_SEED_KEY_UNAVAILABLE")
        # The fix: put the key back, here as the previous key of a rotation to a new one.
        os.environ.update({"TOTP_ENCRYPTION_KEY": NEWER_KEY, "TOTP_ENCRYPTION_KEY_PREVIOUS": NEW_KEY})
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.post("auth/verify-mfa", {"code": self.code(offset=30)}).status_code, 200)
        del os.environ["TOTP_ENCRYPTION_KEY_PREVIOUS"]
        self.assertEqual(auth.decrypt_totp_secret_for_use(self.user(self.admin_id)["totp_secret_enc"]), (SEED, False))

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
        self.assertEqual(self.count("SELECT count(*) AS n FROM mfa_backup_codes WHERE used_at IS NOT NULL"), 1)
        self.assertIn("BACKUP_CODE_USED", self.actions())

    def test_backup_code_cannot_finish_enrolment(self):
        new_id = self.add_user("new@sec01.test", "local_admin")
        self.add_backup_codes(new_id, "ABCDABCD-12341234")
        self.assertTrue(self.login("new@sec01.test").json()["enrollmentRequired"])
        self.assertRefused(self.post("auth/verify-mfa", {"code": "ABCDABCD-12341234"}), 400, "MFA_CODE_INVALID")
        self.assertFalse(self.user(new_id)["totp_enabled"])

    # --- Refusals carry a code and the request ID ---------------------------------------------------------

    def test_malformed_input_is_a_coded_refusal(self):
        self.login()
        detail = self.assertRefused(self.post("auth/verify-mfa", {"code": "12-34"}), 422, "AUTH_INPUT_INVALID")
        self.assertIn("code", detail["message"])
        self.assertRefused(self.post("auth/login", {"email": "not-an-email", "password": "x"}), 422, "AUTH_INPUT_INVALID")
        self.assertRefused(self.post("auth/recover-authenticator", {"email": "admin@sec01.test"}), 400,
                           "RECOVERY_INPUT_REQUIRED")
        # A route outside SEC-01 keeps FastAPI's own validation answer.
        self.assertIsInstance(self.post("auth/forgot-password", {"email": "x"}).json()["detail"], list)

    def test_code_delivery_failure_is_a_coded_refusal(self):
        self.add_user("clerk@sec01.test", "accountant")
        self.login_mail.side_effect = OSError("smtp down")
        self.assertRefused(self.login("clerk@sec01.test"), 503, "AUTH_CODE_DELIVERY_FAILED")

    def test_signed_in_user_cannot_probe_for_privileged_emails(self):
        self.add_user("clerk@sec01.test", "accountant")
        self.assertEqual(self.login("clerk@sec01.test").status_code, 200)
        emailed = self.login_mail.call_args[0][1]
        self.assertEqual(self.post("auth/verify-mfa", {"code": emailed}).status_code, 200)
        for email in ("admin@sec01.test", "nobody@sec01.test"):
            response = self.post("auth/mfa-recovery-requests", {"email": email, "reason": "probe"})
            self.assertRefused(response, 403, "RECOVERY_NOT_ALLOWED")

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
        self.assertIn(f"email_hint={events.email_hint('nobody@sec01.test')}", rows[0]["details"])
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

    def test_code_check_without_a_challenge_counts_nothing(self):
        for _ in range(3):
            self.assertRefused(self.post("auth/verify-mfa", {"code": "123456"}), 400, "MFA_CHALLENGE_EXPIRED")
        self.assertEqual(self.count("SELECT count(*) AS n FROM auth_rate_limits"), 0)
        self.assertNotIn("MFA_CODE_REJECTED", self.actions())

    def test_untrusted_shared_address_over_the_limit_is_logged_not_blocked(self):
        del os.environ["CLIENT_IP_HEADER_SECRET"]  # today: the frontend does not send the trusted header yet
        shared = self.new_client("203.0.113.9", trusted=False)
        with patch.object(security_routes, "LOGIN_ADDRESS_FAILURES", (2, 900)), \
                patch.object(security_routes, "MFA_ADDRESS_FAILURES", (2, 900)):
            for index in range(3):
                self.login(f"person{index}@sec01.test", client=shared)
            with self.assertLogs("security.events", level="INFO") as logs:
                self.sign_in(shared)
        self.assertTrue(any("ADDRESS_LIMIT_REACHED" in line and "enforced=no" in line for line in logs.output))

    def test_direct_caller_is_address_limited_once_the_secret_is_set(self):
        """With CLIENT_IP_HEADER_SECRET set, a request without the trusted header did not come through the
        frontend (for example straight to *.onrender.com): its own address is limited and blocked."""
        direct = self.new_client("203.0.113.10", trusted=False)
        with patch.object(security_routes, "LOGIN_ADDRESS_FAILURES", (2, 900)):
            for index in range(2):
                self.assertRefused(self.login(f"person{index}@sec01.test", client=direct), 401, "AUTH_INVALID_CREDENTIALS")
            self.assertRefused(self.login(client=direct), 429, "AUTH_TOO_MANY_ATTEMPTS")
            # A browser coming through the frontend is not affected.
            self.assertEqual(self.login().status_code, 200)
            # Without the secret (today) the same caller would only be logged.
            del os.environ["CLIENT_IP_HEADER_SECRET"]
            self.assertEqual(self.login(client=direct).status_code, 200)

    def test_login_limit_per_account(self):
        for index in range(security_routes.LOGIN_ACCOUNT_LIMIT[0]):
            self.login(password="WrongPass123!", client=self.new_client(f"192.0.2.{index + 1}"))
        self.assertRefused(self.login(client=self.new_client("192.0.2.200")), 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_login_limit_per_trusted_address_counts_failures_only(self):
        with patch.object(security_routes, "LOGIN_ADDRESS_FAILURES", (3, 900)):
            for _ in range(5):  # successes do not count
                self.assertEqual(self.login().status_code, 200)
            with self.connect() as db:
                db.execute("DELETE FROM auth_rate_limits")  # reset the per-account counter only
            for index in range(3):
                self.login(f"person{index}@sec01.test")
            self.assertRefused(self.login(), 429, "AUTH_TOO_MANY_ATTEMPTS")
            self.assertEqual(self.login(client=self.new_client("198.51.100.99")).status_code, 200)

    def test_forged_client_ip_header_is_not_trusted(self):
        forged = TestClient(api.app, headers={**HEADERS, "X-Forwarded-For": "203.0.113.8",
                                              "X-Client-IP": "192.0.2.123", "X-Client-IP-Secret": "guess"})
        self.addCleanup(forged.close)
        self.login("nobody@sec01.test", client=forged)
        with self.connect() as db:
            details = db.execute("SELECT details FROM audit_logs WHERE action='SIGNIN_FAILED'").fetchone()["details"]
        self.assertIn("address=203.0.113.8", details)

    def test_code_check_limit_per_account(self):
        with patch.object(security_routes, "MFA_ACCOUNT_FAILURES", (2, 900)):
            # The final attempt comes from another address, so only the per-account counter can refuse it.
            client = self.new_client("192.0.2.50")
            for _ in range(2):
                self.login(client=client)
                self.post("auth/verify-mfa", {"code": "ABCDEF12-ABCDEF12"}, client)
            other = self.new_client("192.0.2.60")
            self.login(client=other)
            self.assertRefused(self.post("auth/verify-mfa", {"code": self.code()}, other), 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_code_check_limit_per_trusted_address(self):
        self.add_user("second@sec01.test", "local_admin", seed=SEED)
        with patch.object(security_routes, "MFA_ADDRESS_FAILURES", (2, 900)):
            for email in ("admin@sec01.test", "second@sec01.test"):
                self.login(email)
                self.post("auth/verify-mfa", {"code": "ABCDEF12-ABCDEF12"})
            self.login()
            self.assertRefused(self.post("auth/verify-mfa", {"code": self.code()}), 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_naming_an_email_elsewhere_does_not_block_its_recovery(self):
        attacker = self.new_client("192.0.2.66")
        wrong = {"email": "admin@sec01.test", "password": "WrongPass123!", "code": "123456"}
        for _ in range(security_routes.RECOVERY_ACCOUNT_FAILURES[0]):
            self.assertRefused(self.post("auth/recover-authenticator", wrong, attacker), 401, "AUTH_INVALID_CREDENTIALS")
        self.assertRefused(self.post("auth/recover-authenticator", wrong, attacker), 429, "AUTH_TOO_MANY_ATTEMPTS")
        # The owner, from their own address, is not affected.
        body = {"email": "admin@sec01.test", "password": PASSWORD, "code": self.code()}
        self.assertEqual(self.post("auth/recover-authenticator", body).status_code, 200)

    def test_password_only_recoveries_are_not_counted(self):
        body = {"email": "admin@sec01.test", "password": PASSWORD}
        for _ in range(security_routes.RECOVERY_ACCOUNT_FAILURES[0] + 2):
            self.assertRefused(self.post("auth/recover-authenticator", body), 403, "RECOVERY_SECOND_FACTOR_REQUIRED")

    def test_wrong_passwords_at_recovery_use_the_sign_in_allowance(self):
        with patch.object(security_routes, "LOGIN_ACCOUNT_LIMIT", (3, 900)):
            for index in range(3):
                self.post("auth/recover-authenticator", {"email": "admin@sec01.test", "password": "WrongPass123!"},
                          self.new_client(f"192.0.2.{90 + index}"))
            self.assertRefused(self.login(client=self.new_client("192.0.2.99")), 429, "AUTH_TOO_MANY_ATTEMPTS")

    def test_recovery_limit_per_trusted_address(self):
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
