"""Password, token, session, and TOTP primitives for the account API."""
import base64, hashlib, hmac, logging, os, re, secrets, struct, time
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("security.authentication")
PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)
JWT_ISSUER = "accounting-intelligence"
JWT_AUDIENCE = "accounting-intelligence-web"
ACCESS_TOKEN_SECONDS = 15 * 60
SESSION_SECONDS = 8 * 60 * 60
TOTP_PERIOD = 30

def strong_password(password: str) -> bool:
    return 8 <= len(password) <= 256 and all(re.search(pattern, password) for pattern in (r"[A-Z]", r"[a-z]", r"[0-9]", r"[^A-Za-z0-9]"))

def hash_password(password: str) -> str:
    return PASSWORDS.hash(password)

def verify_password(password: str, encoded: str) -> bool:
    if encoded.startswith("$argon2id$"):
        try: return PASSWORDS.verify(encoded, password)
        except (InvalidHashError, VerificationError, VerifyMismatchError): return False
    try:
        algorithm, salt, expected = encoded.split("$")
        if algorithm != "scrypt": return False
        return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex(), expected)
    except (ValueError, TypeError): return False

def needs_rehash(encoded: str) -> bool:
    if encoded.startswith("$argon2id$"):
        try: return PASSWORDS.check_needs_rehash(encoded)
        except (InvalidHashError, VerificationError): return True
    return encoded.startswith("scrypt$")

def digest(value: str) -> str: return hashlib.sha256(value.encode()).hexdigest()
def otp_hash(secret: str, email: str, code: str) -> str: return hmac.new(secret.encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()

def revoke_user_sessions(db, user_id, *, keep_session_id=None):
    if keep_session_id is None:
        db.execute("DELETE FROM web_sessions WHERE user_id=%s", (user_id,))
    else:
        db.execute("DELETE FROM web_sessions WHERE user_id=%s AND session_id<>%s",
                   (user_id, keep_session_id))


def jwt_secret() -> str:
    value = os.getenv("AUTH_SECRET", "")
    if len(value) < 32 or value.startswith("replace-"): raise RuntimeError("Configure a random AUTH_SECRET of at least 32 characters.")
    return value

def create_access_token(user_id: str, session_id: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user_id, "jti": session_id, "iat": now, "nbf": now, "exp": now + ACCESS_TOKEN_SECONDS, "iss": JWT_ISSUER, "aud": JWT_AUDIENCE}, jwt_secret(), algorithm="HS256")

def decode_access_token(token: str) -> dict:
    return jwt.decode(token, jwt_secret(), algorithms=["HS256"], issuer=JWT_ISSUER, audience=JWT_AUDIENCE, options={"require": ["sub", "jti", "iat", "exp", "iss", "aud"]})

# Authenticator seeds are encrypted with their own secret, TOTP_ENCRYPTION_KEY (SEC-01). Before SEC-01 the key
# was derived from AUTH_SECRET, which also signs tokens. Seeds stored under that legacy key still decrypt, and
# verify-mfa re-encrypts them under the new key on the next successful sign-in. With TOTP_ENCRYPTION_KEY unset
# or unusable, the legacy key keeps working and a warning is logged, so sign-in never depends on the new secret.
TOTP_KEY_ENV = "TOTP_ENCRYPTION_KEY"
_seed_key_warned: set[str] = set()


def _derived_fernet(material: str, label: bytes) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(material.encode() + label).digest()))


def _legacy_fernet() -> Fernet:
    return _derived_fernet(jwt_secret(), b":totp-encryption")


def _warn_once(reason: str, message: str) -> None:
    if reason not in _seed_key_warned:
        _seed_key_warned.add(reason)
        log.warning(message)


def _seed_fernet() -> Fernet | None:
    """The dedicated seed key, or None (and a one-time warning) when it is missing or unusable."""
    value = os.getenv(TOTP_KEY_ENV, "").strip()
    if not value:
        _warn_once("missing", f"{TOTP_KEY_ENV} is not set; authenticator seeds use the legacy key derived from "
                              "AUTH_SECRET. Set it to a random string of at least 32 characters.")
        return None
    if len(value) < 32 or value.startswith("replace-"):
        _warn_once("weak", f"{TOTP_KEY_ENV} is shorter than 32 characters or a placeholder; it is ignored and "
                           "authenticator seeds use the legacy key derived from AUTH_SECRET.")
        return None
    if value == os.getenv("AUTH_SECRET", "").strip():
        _warn_once("same", f"{TOTP_KEY_ENV} equals AUTH_SECRET; use a different random value so token signing "
                           "and seed encryption do not share a secret.")
    return _derived_fernet(value, b":totp-seed-key")


def encrypt_totp_secret(secret: str) -> str:
    return (_seed_fernet() or _legacy_fernet()).encrypt(secret.encode()).decode()


def decrypt_totp_secret_for_use(encrypted: str) -> tuple[str, bool]:
    """Decrypt a stored seed. Returns (seed, needs_rekey): True when it is still under the legacy key while a
    dedicated key is configured, so the caller can store ``encrypt_totp_secret(seed)`` in its place."""
    dedicated = _seed_fernet()
    if dedicated is not None:
        try:
            return dedicated.decrypt(encrypted.encode()).decode(), False
        except (InvalidToken, ValueError):
            pass
    try:
        legacy = _legacy_fernet()
    except RuntimeError as exc:
        raise RuntimeError("Stored TOTP secret cannot be decrypted; verify TOTP_ENCRYPTION_KEY and AUTH_SECRET.") from exc
    try:
        return legacy.decrypt(encrypted.encode()).decode(), dedicated is not None
    except (InvalidToken, ValueError) as exc:
        raise RuntimeError("Stored TOTP secret cannot be decrypted; verify TOTP_ENCRYPTION_KEY and AUTH_SECRET.") from exc


def decrypt_totp_secret(encrypted: str) -> str:
    return decrypt_totp_secret_for_use(encrypted)[0]


def new_totp_secret() -> str: return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")

def totp_code(secret: str, timestamp: float | None = None) -> str:
    counter = int((time.time() if timestamp is None else timestamp) // TOTP_PERIOD)
    key = base64.b32decode(secret + "=" * ((8 - len(secret) % 8) % 8), casefold=True)
    value = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = value[-1] & 0x0F
    return f"{(struct.unpack('>I', value[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"

def verify_totp(secret: str, code: str, timestamp: float | None = None) -> bool:
    return totp_step(secret, code, timestamp) is not None

def totp_step(secret: str, code: str, timestamp: float | None = None) -> int | None:
    """The time step (counter) the code belongs to, within one step either side of now, or None."""
    now = time.time() if timestamp is None else timestamp
    matched = None
    for offset in (-1, 0, 1):
        moment = now + offset * TOTP_PERIOD
        if hmac.compare_digest(totp_code(secret, moment), code) and matched is None:
            matched = int(moment // TOTP_PERIOD)
    return matched

# A used one-time code is remembered in auth_rate_limits (no schema change). The key is plain text with a
# prefix so old entries can be pruned; it holds a digest of the user, a fingerprint of the seed and the step,
# never the code. The seed fingerprint lets a new authenticator use the same step as the old one.
USED_TOTP_PREFIX = "totp-used:"
USED_TOTP_KEEP_SECONDS = 10 * 60

def claim_totp_step(db, user_id, secret: str, step: int) -> bool:
    """Mark the step used for this user and seed. False when it was already used (a replay)."""
    db.execute("DELETE FROM auth_rate_limits WHERE key LIKE %s AND window_start < now() - %s * interval '1 second'",
               (USED_TOTP_PREFIX + "%", USED_TOTP_KEEP_SECONDS))
    key = USED_TOTP_PREFIX + digest(f"{user_id}:{digest(secret)[:16]}:{step}")
    row = db.execute("""INSERT INTO auth_rate_limits(key, window_start, hits) VALUES (%s, now(), 1)
        ON CONFLICT (key) DO NOTHING RETURNING key""", (key,)).fetchone()
    return row is not None

# Failure counters for the per-address limits. They count failures only, because the address can be shared
# (see security/events.py client_address), and a success must not use up anyone's allowance.
def recent_failures(db, key: str, seconds: int) -> int:
    row = db.execute("""SELECT hits FROM auth_rate_limits WHERE key=%s
        AND window_start >= now() - %s * interval '1 second'""", (digest(key), seconds)).fetchone()
    return int(row["hits"]) if row else 0

def add_failure(db, key: str, seconds: int) -> None:
    db.execute("""INSERT INTO auth_rate_limits(key) VALUES (%s)
        ON CONFLICT(key) DO UPDATE SET
          hits = CASE WHEN auth_rate_limits.window_start < now() - %s * interval '1 second'
                      THEN 1 ELSE auth_rate_limits.hits + 1 END,
          window_start = CASE WHEN auth_rate_limits.window_start < now() - %s * interval '1 second'
                              THEN now() ELSE auth_rate_limits.window_start END""", (digest(key), seconds, seconds))

BACKUP_CODE_PATTERN = re.compile(r"^[0-9A-F]{8}-?[0-9A-F]{8}$")

def looks_like_backup_code(code: str) -> bool:
    return bool(BACKUP_CODE_PATTERN.match((code or "").strip().upper()))

def backup_code_hash(code: str) -> str:
    return digest(code.strip().upper().replace("-", ""))
