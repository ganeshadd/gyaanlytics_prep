import uuid
from datetime import datetime, timezone

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


def uid() -> str:
    return str(uuid.uuid4())


class Row:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def fk(target: str, nullable=False, ondelete="CASCADE", index=True):
    return mapped_column(String(36), ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index)


TS = DateTime(timezone=True)


# ---------- People and sign-in ----------
class User(Row, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    mobile: Mapped[str | None] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    account_type: Mapped[str] = mapped_column(String(20), default="learner")
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    admin_role: Mapped[str | None] = mapped_column(String(10))  # owner | support, when is_platform_admin
    billing_state: Mapped[str | None] = mapped_column(String(2))  # GST state code, for invoices
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | suspended | deleted
    email_verified_at: Mapped[datetime | None] = mapped_column(TS)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(TS)
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_last_step: Mapped[int] = mapped_column(BigInteger, default=0)


class LoginSession(Row, Base):
    __tablename__ = "login_sessions"
    user_id: Mapped[str] = fk("users.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(TS)
    last_seen_at: Mapped[datetime] = mapped_column(TS, default=now)
    device: Mapped[str] = mapped_column(String(160), default="")
    passed_2fa: Mapped[bool] = mapped_column(Boolean, default=False)


class OneTimeToken(Row, Base):
    """Email verification and password reset links. Only the hash is stored."""
    __tablename__ = "one_time_tokens"
    user_id: Mapped[str] = fk("users.id")
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(TS)
    used_at: Mapped[datetime | None] = mapped_column(TS)


# ---------- Organizations ----------
class Organization(Row, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(20), default="institution")  # institution | trainer
    billing_name: Mapped[str | None] = mapped_column(String(160))  # legal name on invoices
    billing_state: Mapped[str | None] = mapped_column(String(2))
    billing_gstin: Mapped[str | None] = mapped_column(String(15))


class Membership(Row, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id"),)
    organization_id: Mapped[str] = fk("organizations.id")
    user_id: Mapped[str] = fk("users.id")
    role: Mapped[str] = mapped_column(String(20))  # admin | trainer | learner
    has_seat: Mapped[bool] = mapped_column(Boolean, default=False)


class Invitation(Row, Base):
    __tablename__ = "invitations"
    organization_id: Mapped[str] = fk("organizations.id")
    cohort_id: Mapped[str | None] = fk("cohorts.id", nullable=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(20), default="learner")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(TS)
    accepted_at: Mapped[datetime | None] = mapped_column(TS)


class Cohort(Row, Base):
    __tablename__ = "cohorts"
    organization_id: Mapped[str] = fk("organizations.id")
    name: Mapped[str] = mapped_column(String(120))
    trainer_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")


class CohortMember(Row, Base):
    __tablename__ = "cohort_members"
    __table_args__ = (UniqueConstraint("cohort_id", "user_id"),)
    cohort_id: Mapped[str] = fk("cohorts.id")
    user_id: Mapped[str] = fk("users.id")


class CohortAssistant(Row, Base):
    __tablename__ = "assistant_access"
    __table_args__ = (UniqueConstraint("cohort_id", "assistant_id"),)
    cohort_id: Mapped[str] = fk("cohorts.id")
    assistant_id: Mapped[str] = fk("assistants.id")


# ---------- Plans, payments, credits ----------
class Plan(Row, Base):
    __tablename__ = "subscription_plans"
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    tagline: Mapped[str] = mapped_column(String(200), default="")
    audience: Mapped[str] = mapped_column(String(10), default="b2c")  # b2c | b2b
    price_paise: Mapped[int] = mapped_column(Integer)  # what people pay, GST included
    list_price_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # shown struck through; 0 = no discount
    period_months: Mapped[int] = mapped_column(Integer, default=1)
    tier: Mapped[int] = mapped_column(Integer, default=0)
    monthly_credits: Mapped[int] = mapped_column(Integer)
    max_documents: Mapped[int] = mapped_column(Integer, default=0)
    storage_mb: Mapped[int] = mapped_column(Integer, default=0)
    seats: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class Subscription(Row, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (CheckConstraint("(user_id IS NULL) <> (organization_id IS NULL)", name="one_owner"),)
    user_id: Mapped[str | None] = fk("users.id", nullable=True)
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True)
    plan_id: Mapped[str] = fk("subscription_plans.id", ondelete="RESTRICT")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | grace | expired | suspended | refunded | replaced
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    next_plan_id: Mapped[str | None] = fk("subscription_plans.id", nullable=True, ondelete="SET NULL")
    period_start: Mapped[datetime] = mapped_column(TS, default=now)
    period_end: Mapped[datetime | None] = mapped_column(TS)  # None = free plan, never ends
    credits_refresh_at: Mapped[datetime] = mapped_column(TS)
    source: Mapped[str] = mapped_column(String(20), default="payment")  # payment | free | promotion
    reminded_days: Mapped[int | None] = mapped_column(Integer)  # the closest reminder already sent, in days before the end
    plan: Mapped[Plan] = relationship(foreign_keys=[plan_id], lazy="joined")


class PaymentLink(Row, Base):
    """Another way to pay, set up by an owner: a UPI link, a Razorpay payment page, a bank transfer page.
    The payer gives a reference afterwards and staff approve it."""
    __tablename__ = "payment_links"
    label: Mapped[str] = mapped_column(String(60))
    url: Mapped[str] = mapped_column(String(500))
    instructions: Mapped[str] = mapped_column(String(500), default="")
    plan_codes: Mapped[list] = mapped_column(JSONB, default=list)  # empty: every paid plan
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Payment(Row, Base):
    """One checkout attempt. Amount, owner and plan never change; only the status moves forward."""
    __tablename__ = "payments"
    user_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True, ondelete="SET NULL")
    plan_id: Mapped[str] = fk("subscription_plans.id", ondelete="RESTRICT")
    subscription_id: Mapped[str | None] = fk("subscriptions.id", nullable=True, ondelete="SET NULL")
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    gst_percent: Mapped[float] = mapped_column(Float, default=18, server_default="18")  # the rate on the day, so old receipts never change
    provider: Mapped[str] = mapped_column(String(20))
    provider_order_id: Mapped[str] = mapped_column(String(80), unique=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="created", index=True)  # created | claimed | failed | rejected | paid | refunded | expired
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    paid_at: Mapped[datetime | None] = mapped_column(TS)
    list_amount_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # before coupon and upgrade credit
    credit_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # unused part of the previous plan
    discount_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    coupon_id: Mapped[str | None] = fk("coupons.id", nullable=True, ondelete="SET NULL")
    invoice_number: Mapped[str | None] = mapped_column(String(40), unique=True)
    buyer_name: Mapped[str] = mapped_column(String(160), default="", server_default="")
    buyer_state: Mapped[str | None] = mapped_column(String(2))
    buyer_gstin: Mapped[str | None] = mapped_column(String(15))
    seller: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")  # business details on the day, so invoices never change
    checked_at: Mapped[datetime | None] = mapped_column(TS)  # last time the worker asked Razorpay about it
    link_id: Mapped[str | None] = fk("payment_links.id", nullable=True, ondelete="SET NULL")  # paid through an admin's payment link
    reference: Mapped[str | None] = mapped_column(String(60))  # the transaction reference the payer gave, such as a UPI reference


class WebhookEvent(Row, Base):
    """Every accepted webhook, so a replayed event is processed once. Append-only."""
    __tablename__ = "webhook_events"
    event_id: Mapped[str] = mapped_column(String(120), unique=True)
    event_type: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSONB)


class Wallet(Row, Base):
    __tablename__ = "credit_wallets"
    __table_args__ = (CheckConstraint("balance >= 0", name="balance_not_negative"),)
    user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    organization_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("organizations.id", ondelete="CASCADE"), unique=True)
    balance: Mapped[int] = mapped_column(Integer, default=0)
    allowance: Mapped[int] = mapped_column(Integer, default=0)
    notified_percent: Mapped[int] = mapped_column(Integer, default=0)


class UsageRecord(Row, Base):
    __tablename__ = "usage_records"
    __table_args__ = (Index("ix_usage_created", "created_at"),)
    user_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True, ondelete="SET NULL")
    assistant_id: Mapped[str | None] = fk("assistants.id", nullable=True, ondelete="SET NULL")
    plan_code: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    credits: Mapped[int] = mapped_column(Integer, default=0)
    queue_ms: Mapped[int] = mapped_column(Integer, default=0)
    first_token_ms: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    outcome: Mapped[str] = mapped_column(String(20), default="ok")  # ok | stopped | failed | blocked


# ---------- Assistants ----------
class Assistant(Row, Base):
    __tablename__ = "assistants"
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    subject: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(300))
    audience: Mapped[str] = mapped_column(String(120), default="")
    features: Mapped[list] = mapped_column(JSONB, default=list)
    starters: Mapped[list] = mapped_column(JSONB, default=list)
    cover: Mapped[str] = mapped_column(String(20), default="indigo")
    min_tier: Mapped[int] = mapped_column(Integer, default=0)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    published_version_id: Mapped[str | None] = mapped_column(String(36))
    archived_at: Mapped[datetime | None] = mapped_column(TS)  # hidden everywhere; old chats stay readable
    kind: Mapped[str] = mapped_column(String(12), default="chat")  # chat | resume (the resume builder's writing instructions)


class AssistantVersion(Row, Base):
    """The proprietary part. Never serialized by any learner-facing route."""
    __tablename__ = "assistant_versions"
    __table_args__ = (UniqueConstraint("assistant_id", "number"),)
    assistant_id: Mapped[str] = fk("assistants.id")
    number: Mapped[int] = mapped_column(Integer)
    system_prompt: Mapped[str] = mapped_column(Text)
    model_id: Mapped[str | None] = fk("models.id", nullable=True, ondelete="SET NULL")
    temperature: Mapped[float] = mapped_column(Float, default=0.4)
    max_output_tokens: Mapped[int] = mapped_column(Integer, default=900)
    context_tokens: Mapped[int] = mapped_column(Integer, default=6000)
    knowledge_base_id: Mapped[str | None] = fk("knowledge_bases.id", nullable=True, ondelete="SET NULL")
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")


class Provider(Row, Base):
    """Where a model runs: a hosted service with an OpenAI-style API, or another Ollama server."""
    __tablename__ = "providers"
    name: Mapped[str] = mapped_column(String(60), unique=True)
    kind: Mapped[str] = mapped_column(String(12), default="openai")  # openai | ollama
    base_url: Mapped[str] = mapped_column(String(300))
    api_key: Mapped[str] = mapped_column(Text, default="")  # encrypted with SECRET_KEY
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)  # merged into every chat request
    privacy_note: Mapped[str] = mapped_column(String(300), default="")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class LlmModel(Row, Base):
    __tablename__ = "models"
    name: Mapped[str] = mapped_column(String(80), unique=True)
    provider_id: Mapped[str | None] = fk("providers.id", nullable=True, ondelete="RESTRICT")  # empty: the Ollama server in .env
    api_model: Mapped[str] = mapped_column(String(120), default="")  # the provider's name for it, if different
    price_input_usd: Mapped[float] = mapped_column(Float, default=0.0)  # per million tokens, for the spend estimate
    price_output_usd: Mapped[float] = mapped_column(Float, default=0.0)
    label: Mapped[str] = mapped_column(String(80))
    context_limit: Mapped[int] = mapped_column(Integer, default=8192)
    credits_per_1k_input: Mapped[float] = mapped_column(Float, default=1.0)
    credits_per_1k_output: Mapped[float] = mapped_column(Float, default=4.0)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    fallback_order: Mapped[int] = mapped_column(Integer, default=0)


# ---------- Conversations ----------
class Conversation(Row, Base):
    __tablename__ = "conversations"
    user_id: Mapped[str] = fk("users.id")
    assistant_id: Mapped[str] = fk("assistants.id")
    assistant_version_id: Mapped[str] = fk("assistant_versions.id", ondelete="RESTRICT")  # pinned when the chat starts
    title: Mapped[str] = mapped_column(String(160), default="New chat")
    summary: Mapped[str] = mapped_column(Text, default="")
    summarized_count: Mapped[int] = mapped_column(Integer, default=0)
    document_ids: Mapped[list] = mapped_column(JSONB, default=list)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, index=True)


class Message(Row, Base):
    __tablename__ = "messages"
    conversation_id: Mapped[str] = fk("conversations.id")
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="complete")  # complete | stopped | blocked
    credits: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    feedback: Mapped[str | None] = mapped_column(String(8))


class Report(Row, Base):
    __tablename__ = "reports"
    message_id: Mapped[str | None] = fk("messages.id", nullable=True, ondelete="SET NULL")
    user_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    assistant_id: Mapped[str | None] = fk("assistants.id", nullable=True, ondelete="SET NULL")
    reason: Mapped[str] = mapped_column(String(500))
    excerpt: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="open")


# ---------- Documents ----------
class KnowledgeBase(Row, Base):
    """A collection. Personal (user), institutional (organization) or platform-wide (neither)."""
    __tablename__ = "knowledge_bases"
    name: Mapped[str] = mapped_column(String(120))
    user_id: Mapped[str | None] = fk("users.id", nullable=True)
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True)


class Document(Row, Base):
    __tablename__ = "documents"
    user_id: Mapped[str | None] = fk("users.id", nullable=True)
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True)
    knowledge_base_id: Mapped[str | None] = fk("knowledge_bases.id", nullable=True, ondelete="SET NULL")
    uploaded_by: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    filename: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)  # queued | processing | ready | failed
    error: Mapped[str | None] = mapped_column(String(300))
    pages: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(TS)


class DocumentChunk(Row, Base):
    __tablename__ = "document_chunks"
    document_id: Mapped[str] = fk("documents.id")
    position: Mapped[int] = mapped_column(Integer)
    location: Mapped[str] = mapped_column(String(120), default="")
    content: Mapped[str] = mapped_column(Text)


# ---------- Learning ----------
class TopicProgress(Row, Base):
    __tablename__ = "topic_progress"
    __table_args__ = (UniqueConstraint("user_id", "subject", "topic"),)
    user_id: Mapped[str] = fk("users.id")
    subject: Mapped[str] = mapped_column(String(40))
    topic: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(12), default="started")  # started | done
    updated_at: Mapped[datetime] = mapped_column(TS, default=now)


class AssessmentAttempt(Row, Base):
    __tablename__ = "assessment_attempts"
    user_id: Mapped[str] = fk("users.id")
    subject: Mapped[str] = mapped_column(String(40))
    question_ids: Mapped[list] = mapped_column(JSONB)
    answers: Mapped[dict] = mapped_column(JSONB, default=dict)
    results: Mapped[list] = mapped_column(JSONB, default=list)
    score: Mapped[int | None] = mapped_column(Integer)
    submitted_at: Mapped[datetime | None] = mapped_column(TS)


class Coupon(Row, Base):
    __tablename__ = "coupons"
    __table_args__ = (CheckConstraint("value > 0", name="value_positive"),)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    description: Mapped[str] = mapped_column(String(200), default="")
    kind: Mapped[str] = mapped_column(String(10))  # percent | flat
    value: Mapped[int] = mapped_column(Integer)  # percent, or paise
    plan_codes: Mapped[list] = mapped_column(JSONB, default=list)  # empty means every paid plan
    audience: Mapped[str] = mapped_column(String(10), default="any")  # any | b2c | b2b
    starts_at: Mapped[datetime | None] = mapped_column(TS)
    ends_at: Mapped[datetime | None] = mapped_column(TS)
    max_uses: Mapped[int | None] = mapped_column(Integer)
    uses_per_customer: Mapped[int] = mapped_column(Integer, default=1)
    new_customers_only: Mapped[bool] = mapped_column(Boolean, default=False)
    show_on_pricing: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")


class CouponRedemption(Row, Base):
    """Held while someone pays; counted once paid; let go if the payment fails or is abandoned."""
    __tablename__ = "coupon_redemptions"
    coupon_id: Mapped[str] = fk("coupons.id")
    payment_id: Mapped[str] = mapped_column(String(36), ForeignKey("payments.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True, ondelete="SET NULL")
    discount_paise: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="held")  # held | used | released


class InvoiceCounter(Base):
    """One row for each financial year, locked while a number is taken, so numbers never repeat or skip."""
    __tablename__ = "invoice_counters"
    year: Mapped[str] = mapped_column(String(9), primary_key=True)  # 2026-27
    last: Mapped[int] = mapped_column(Integer, default=0)


class Ticket(Row, Base):
    __tablename__ = "tickets"
    user_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    subject: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(20))  # billing | technical | account | content | other
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open | answered | closed
    updated_at: Mapped[datetime] = mapped_column(TS, default=now)


class TicketMessage(Row, Base):
    __tablename__ = "ticket_messages"
    ticket_id: Mapped[str] = fk("tickets.id")
    author_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    from_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = mapped_column(Text)


class UserNote(Row, Base):
    """Notes staff keep about a person, such as a special arrangement. Never shown to the person."""
    __tablename__ = "user_notes"
    user_id: Mapped[str] = fk("users.id")
    author_email: Mapped[str] = mapped_column(String(254))
    body: Mapped[str] = mapped_column(String(1000))


class Outbox(Row, Base):
    """Emails waiting to be sent. The worker retries failures, so a mail server outage loses nothing."""
    __tablename__ = "outbox"
    to: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[str] = mapped_column(String(500), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime] = mapped_column(TS, default=now, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(TS)
    error: Mapped[str | None] = mapped_column(String(300))


# ---------- Operations ----------
class SiteSettings(Base):
    """One row. See site.py for the fields and their limits."""
    __tablename__ = "site_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    values: Mapped[dict] = mapped_column(JSONB, default=dict)


class AuditLog(Row, Base):
    __tablename__ = "audit_logs"
    actor_id: Mapped[str | None] = fk("users.id", nullable=True, ondelete="SET NULL")
    actor_email: Mapped[str] = mapped_column(String(254), default="")
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True, ondelete="SET NULL")
    action: Mapped[str] = mapped_column(String(80))
    object_type: Mapped[str] = mapped_column(String(40), default="")
    object_id: Mapped[str] = mapped_column(String(80), default="")
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip: Mapped[str] = mapped_column(String(64), default="")


class Notification(Row, Base):
    __tablename__ = "notifications"
    user_id: Mapped[str] = fk("users.id")
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(String(500), default="")
    link: Mapped[str] = mapped_column(String(200), default="")
    read_at: Mapped[datetime | None] = mapped_column(TS)


# ---------- Resume builder ----------
class CareerProfile(Row, Base):
    """Everything a learner has done, entered once. Each resume is tailored from it."""
    __tablename__ = "career_profiles"
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, onupdate=now)


class Resume(Row, Base):
    __tablename__ = "resumes"
    user_id: Mapped[str] = fk("users.id")
    title: Mapped[str] = mapped_column(String(160))
    jd_text: Mapped[str] = mapped_column(Text)
    analysis: Mapped[dict] = mapped_column(JSONB, default=dict)  # role, company, must_have, nice_to_have
    content: Mapped[dict] = mapped_column(JSONB, default=dict)  # the resume itself, same shape as a profile
    flags: Mapped[list] = mapped_column(JSONB, default=list)  # things to check before sending
    model: Mapped[str] = mapped_column(String(80), default="")
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, onupdate=now)
