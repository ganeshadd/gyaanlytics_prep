from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .models import InvoiceCounter, Payment
from .site import get_site


def financial_year(d) -> str:
    """Indian financial year, April to March, by the date in India."""
    from zoneinfo import ZoneInfo
    local = d.astimezone(ZoneInfo("Asia/Kolkata"))
    start = local.year if local.month >= 4 else local.year - 1
    return f"{start}-{str(start + 1)[2:]}"


def assign(db: Session, payment: Payment):
    """Gives a paid payment the next number, such as GA/2026-27/00042. Numbers never repeat or skip."""
    if payment.invoice_number:
        return
    year = financial_year(payment.paid_at)
    db.execute(insert(InvoiceCounter).values(year=year, last=0).on_conflict_do_nothing())
    counter = db.scalar(select(InvoiceCounter).where(InvoiceCounter.year == year).with_for_update())
    counter.last += 1
    site = get_site()
    payment.invoice_number = f"{site.invoice_prefix}/{year}/{counter.last:05d}"
    payment.seller = {"name": site.business_name, "address": site.business_address, "gstin": site.gstin, "state": site.business_state,
                      "sac": site.sac_code, "support_email": site.support_email}
