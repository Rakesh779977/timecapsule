from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE_NAME = "timecapsule_session"
CSRF_COOKIE_NAME = "timecapsule_csrf"
API_KEY_PREFIX = "tc_live_"


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 210_000)
    return f"pbkdf2_sha256$210000${salt.hex()}${digest.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a password against a PBKDF2-HMAC-SHA256 hash using constant-time comparison."""
    try:
        scheme, iterations_str, salt_hex, digest_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iterations_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False

    actual = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def verify_admin_credentials(
    email: str, password: str, expected_email: str, expected_password: str
) -> bool:
    """Constant-time check for administrator credentials."""
    email_ok = hmac.compare_digest(email.strip().lower(), expected_email.strip().lower())
    # Allow expected_password to be either a stored pbkdf2 hash or plain env secret
    if expected_password.startswith("pbkdf2_sha256$"):
        password_ok = verify_password(password, expected_password)
    else:
        password_ok = hmac.compare_digest(password, expected_password)
    return email_ok and password_ok


def generate_api_key() -> tuple[str, str, str]:
    """Generate a new project API key returning (raw_key, key_hash, key_prefix)."""
    raw_token = secrets.token_urlsafe(32)
    raw_key = f"{API_KEY_PREFIX}{raw_token}"
    key_hash = hash_api_key(raw_key)
    key_prefix = raw_key[:14] + "..."
    return raw_key, key_hash, key_prefix


def hash_api_key(raw_key: str) -> str:
    """Return SHA-256 hex digest of a raw API key."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="timecapsule-session-v1")


def create_session_token(email: str, secret_key: str) -> tuple[str, str]:
    """Create a signed session token and an accompanying CSRF token."""
    csrf_token = secrets.token_urlsafe(24)
    payload = {"sub": email, "csrf": csrf_token}
    token = _serializer(secret_key).dumps(payload)
    return token, csrf_token


def decode_session_token(token: str, secret_key: str, max_age: int) -> dict[str, Any] | None:
    """Verify and decode a signed session token."""
    try:
        data = _serializer(secret_key).loads(token, max_age=max_age)
        if not isinstance(data, dict) or "sub" not in data or "csrf" not in data:
            return None
        return data
    except (BadSignature, SignatureExpired):
        return None
