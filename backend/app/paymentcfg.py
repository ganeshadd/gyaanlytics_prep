"""Razorpay keys. Set them in Administration > Payments (stored encrypted), or in the environment, which wins."""
import re
from dataclasses import dataclass

import httpx

from .config import get_settings
from .security import decrypt, encrypt
from .site import private_row, save_row

KEY = 2  # site_settings row
SANDBOX_SECRET = "sandbox-webhook-secret"
KEY_ID = re.compile(r"^rzp_(test|live)_[A-Za-z0-9]{6,40}$")
EVENTS = ["payment.captured", "payment.failed", "refund.processed"]


@dataclass
class Keys:
    key_id: str
    key_secret: str
    webhook_secret: str
    from_env: bool

    @property
    def mode(self) -> str:
        if get_settings().payments == "sandbox":
            return "sandbox"
        return "live" if self.key_id.startswith("rzp_live_") else "test" if self.key_id else "none"

    @property
    def ready(self) -> bool:
        return self.mode == "sandbox" or bool(self.key_id and self.key_secret and self.webhook_secret)


def _plain(enc: str | None) -> str:
    try:
        return decrypt(enc) if enc else ""
    except Exception:  # SECRET_KEY changed since it was saved
        return ""


def keys() -> Keys:
    s, row = get_settings(), private_row(KEY)
    env = bool(s.razorpay_key_id or s.razorpay_key_secret)
    webhook = s.razorpay_webhook_secret or _plain(row.get("webhook_secret"))
    if s.payments == "sandbox":
        webhook = webhook or SANDBOX_SECRET
    return Keys(s.razorpay_key_id or row.get("key_id", ""), s.razorpay_key_secret or _plain(row.get("key_secret")), webhook, env)


def save(db, key_id: str, key_secret: str, webhook_secret: str):
    """Blank secrets keep the saved ones, so an administrator never has to see them again."""
    row = dict(private_row(KEY))
    row["key_id"] = key_id.strip()
    if key_secret.strip():
        row["key_secret"] = encrypt(key_secret.strip())
    if webhook_secret.strip():
        row["webhook_secret"] = encrypt(webhook_secret.strip())
    save_row(db, KEY, row)


def check() -> tuple[bool, str]:
    k = keys()
    if k.mode == "sandbox":
        return True, "Test payments are switched on in this copy of the app. No keys are needed."
    if not (k.key_id and k.key_secret):
        return False, "Add the Key ID and Key Secret first."
    try:
        res = httpx.get("https://api.razorpay.com/v1/orders", params={"count": 1}, auth=(k.key_id, k.key_secret), timeout=10)
    except httpx.HTTPError:
        return False, "Razorpay couldn't be reached from the server. Check the server's internet connection."
    if res.status_code == 401:
        return False, "Razorpay didn't accept these keys. Copy them again from Razorpay's dashboard, under Account & Settings > API keys."
    if res.status_code >= 400:
        return False, f"Razorpay answered with an error ({res.status_code}). Try again in a minute."
    note = "" if k.webhook_secret else " Add the webhook secret too, or payments won't activate plans."
    return True, f"Connected to Razorpay in {k.mode} mode.{note}"
