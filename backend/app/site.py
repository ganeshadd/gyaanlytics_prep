"""Business settings that only an owner administrator can change, in Administration > Settings."""
import re
import time

from pydantic import BaseModel, Field, field_validator

from .db import SessionLocal
from .models import SiteSettings
from .states import STATES

GSTIN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
CACHE_SECONDS = 10  # other API processes pick up a change within this time


def clean_gstin(v: str) -> str:
    v = (v or "").strip().upper()
    if v and not GSTIN.match(v):
        raise ValueError("That GSTIN isn't valid. It has 15 letters and numbers, such as 27ABCDE1234F1Z5.")
    if v and v[:2] not in STATES:
        raise ValueError("That GSTIN starts with an unknown state code.")
    return v


class Site(BaseModel):
    business_name: str = Field("Gyaanlytics AI Pvt. Ltd.", min_length=2, max_length=160)
    business_address: str = Field("", max_length=400)
    business_state: str = Field("", max_length=2)
    support_email: str = Field("", max_length=254, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    grievance_officer: str = Field("", max_length=300)
    refund_policy: str = Field("", max_length=2000)
    gstin: str = Field("", max_length=15)
    gst_percent: float = Field(18, ge=0, le=40, multiple_of=0.01)
    sac_code: str = Field("999293", pattern=r"^$|^[0-9]{4,8}$")
    invoice_prefix: str = Field("GA", pattern=r"^[A-Z0-9-]{1,8}$")
    reminder_days: list[int] = Field([7, 3, 1], max_length=5)
    reminder_message: str = Field("Renew now to keep your assistants and credits without a break.", min_length=5, max_length=300)
    grace_days: int = Field(3, ge=0, le=30)
    announcement: str = Field("", max_length=300)
    maintenance: bool = False
    maintenance_message: str = Field("The assistants are paused for maintenance. Lessons and your chats are still available.", min_length=5, max_length=300)

    @field_validator("gstin")
    @classmethod
    def valid_gstin(cls, v):
        v = clean_gstin(v)
        return v

    @field_validator("business_state")
    @classmethod
    def valid_state(cls, v):
        if v and v not in STATES:
            raise ValueError("Choose a state from the list.")
        return v

    @field_validator("reminder_days")
    @classmethod
    def valid_days(cls, v):
        if any(d < 1 or d > 30 for d in v):
            raise ValueError("Reminder days must be between 1 and 30.")
        return sorted(set(v), reverse=True)


_cache: dict[int, tuple[float, dict]] = {}


def _row(key: int) -> dict:
    hit = _cache.get(key)
    if not hit or time.monotonic() - hit[0] > CACHE_SECONDS:
        with SessionLocal() as db:
            row = db.get(SiteSettings, key)
        hit = _cache[key] = (time.monotonic(), dict(row.values) if row else {})
    return hit[1]


def get_site() -> Site:
    values = _row(1)
    try:
        return Site(**values)
    except ValueError:  # a field added later with stricter rules; fall back to defaults for bad values
        return Site(**{k: v for k, v in values.items() if k in Site.model_fields and _ok(k, v)})


def _ok(k, v) -> bool:
    try:
        Site(**{k: v})
        return True
    except ValueError:
        return False


def save_row(db, key: int, values: dict):
    """Adds the change to the caller's transaction. Call forget() after it commits."""
    row = db.get(SiteSettings, key) or SiteSettings(id=key)
    row.values = values
    db.add(row)


def save_site(db, new: Site):
    save_row(db, 1, new.model_dump())


def private_row(key: int) -> dict:
    return _row(key)


def forget():
    _cache.clear()


def split_gst(amount_paise: int, percent: float) -> dict:
    """Prices include GST. Work back to the part before tax."""
    before = round(amount_paise * 100 / (100 + percent))
    return {"gst_percent": percent, "before_gst_paise": before, "gst_paise": amount_paise - before}


def tax_lines(amount_paise: int, percent: float, seller_state: str, buyer_state: str | None) -> dict:
    """CGST and SGST inside the seller's state, IGST across states. Without a buyer state, the seller's state is used."""
    parts = split_gst(amount_paise, percent)
    same = not buyer_state or not seller_state or buyer_state == seller_state
    if same:
        half = parts["gst_paise"] // 2
        return {**parts, "cgst_paise": half, "sgst_paise": parts["gst_paise"] - half, "igst_paise": 0}
    return {**parts, "cgst_paise": 0, "sgst_paise": 0, "igst_paise": parts["gst_paise"]}
