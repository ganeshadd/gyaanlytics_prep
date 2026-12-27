"""Creates plans, models, assistants and the first administrator. Safe to run again: it never overwrites your edits."""
from sqlalchemy import select

from .access import start_free_plan
from .config import get_settings
from .content.assistants import ASSISTANTS
from .db import SessionLocal
from .models import Assistant, AssistantVersion, LlmModel, Plan, User, now
from .security import hash_password, password_problem

# Prices include GST. Change any of this in Administration > Plans, not here.
PLANS = [
    dict(code="free", name="Free", tagline="Try two assistants and the resume builder.", price_paise=0, tier=0, monthly_credits=100),
    dict(code="pro", name="Pro", tagline="Every assistant, for one learner.", price_paise=49900, list_price_paise=99900, tier=3, monthly_credits=5000, max_documents=50, storage_mb=500),
    # The four plans from the BRD. Off sale, because Pro replaces them. An administrator can switch them on.
    dict(code="starter", name="Starter", tagline="For one skill at a time.", price_paise=29900, tier=1, monthly_credits=1500, max_documents=3, storage_mb=50, is_active=False),
    dict(code="learner-pro", name="Learner Pro", tagline="For serious, weekly practice.", price_paise=59900, tier=2, monthly_credits=4000, max_documents=25, storage_mb=250, is_active=False),
    dict(code="career-pro", name="Career Pro", tagline="For interviews and client projects.", price_paise=99900, tier=3, monthly_credits=8000, max_documents=100, storage_mb=1000, is_active=False),
    dict(code="annual-pro", name="Annual Pro", tagline="Learner Pro, paid once a year.", price_paise=599900, period_months=12, tier=2, monthly_credits=4000, max_documents=25, storage_mb=250, is_active=False),
]
PER_LEARNER = 19900
for _seats in (50, 100, 250, 500):
    PLANS.append(dict(code=f"seats-{_seats}", name=f"{_seats} seats", tagline="Every assistant, cohorts and progress reports.", audience="b2b", price_paise=_seats * PER_LEARNER,
                      tier=3, seats=_seats, monthly_credits=_seats * 2000, max_documents=_seats, storage_mb=_seats * 20))
# Qwen 3.5: strong in Indian languages and code, open licence, fits one 24 GB card with room for several learners at once.
MODELS = [
    dict(name="qwen3.5:9b", label="Qwen 3.5 9B", context_limit=8192, credits_per_1k_input=1, credits_per_1k_output=4, is_default=True, fallback_order=0),
    dict(name="qwen3.5:4b", label="Qwen 3.5 4B", context_limit=8192, credits_per_1k_input=0.5, credits_per_1k_output=2, fallback_order=1),
]


def seed():
    s = get_settings()
    with SessionLocal() as db:
        for i, p in enumerate(PLANS):
            if not db.scalar(select(Plan.id).where(Plan.code == p["code"])):
                db.add(Plan(position=i, **p))
        has_models = db.scalar(select(LlmModel.id).limit(1))
        for m in MODELS:  # an installation that already has models keeps its own choice
            if not has_models and not db.scalar(select(LlmModel.id).where(LlmModel.name == m["name"])):
                db.add(LlmModel(**m))
        db.flush()
        for i, a in enumerate(ASSISTANTS):
            if db.scalar(select(Assistant.id).where(Assistant.slug == a["slug"])):
                continue
            row = Assistant(position=i, **{k: v for k, v in a.items() if k not in ("prompt", "temperature")})
            db.add(row)
            db.flush()
            v = AssistantVersion(assistant_id=row.id, number=1, system_prompt=a["prompt"], temperature=a["temperature"], note="First version")
            db.add(v)
            db.flush()
            row.published_version_id = v.id
        if s.admin_email and s.admin_password:
            email = s.admin_email.strip().lower()
            if not db.scalar(select(User.id).where(User.email == email)):
                if problem := password_problem(s.admin_password, email):
                    raise SystemExit(f"ADMIN_PASSWORD: {problem}")
                admin = User(email=email, name="Admin", password_hash=hash_password(s.admin_password), is_platform_admin=True, admin_role="owner",
                             email_verified_at=now(), terms_accepted_at=now())
                db.add(admin)
                db.flush()
                start_free_plan(db, admin.id)
        db.commit()
    print("Seed complete.")


if __name__ == "__main__":
    seed()
