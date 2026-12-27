import base64
import hashlib
import hmac
import secrets
import time

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet

from .config import get_settings

_hasher = PasswordHasher()
# Checked when an email is unknown, so a login takes the same time whether or not the account exists.
_DUMMY = _hasher.hash(secrets.token_hex(16))

COMMON = {"password", "12345678", "123456789", "1234567890", "qwertyuiop", "password123", "password1234",
          "iloveyou123", "gyaanlytics", "welcome123", "admin12345", "india12345"}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY, password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def password_problem(password: str, email: str = "") -> str | None:
    if len(password) < 10:
        return "Use at least 10 characters."
    if len(password) > 128:
        return "Use at most 128 characters."
    lowered = password.lower()
    if lowered in COMMON or len(set(lowered)) < 5:
        return "That password is too easy to guess. Try three or four unrelated words."
    local = email.split("@")[0].lower()
    if len(local) > 3 and local in lowered:
        return "Leave your email name out of your password."
    return None


def new_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _key(label: str) -> bytes:
    return hmac.new(get_settings().secret_key.encode(), label.encode(), hashlib.sha256).digest()


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_key("totp")))


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(text: str) -> str:
    return _fernet().decrypt(text.encode()).decode()


def check_totp(secret: str, code: str, last_step: int) -> int | None:
    """Return the time step that matched, or None. A step already used is refused, so a code works once."""
    totp = pyotp.TOTP(secret)
    current = int(time.time()) // 30
    for step in (current, current - 1, current + 1):
        if step > last_step and hmac.compare_digest(totp.at(step * 30), code.strip()):
            return step
    return None


def prompt_canary(version_id: str) -> str:
    """A marker placed inside each master prompt. If a reply contains it, the prompt is leaking."""
    return "gx-" + hmac.new(_key("canary"), version_id.encode(), hashlib.sha256).hexdigest()[:16]


def sign_webhook(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
