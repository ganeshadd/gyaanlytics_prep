"""coupons, invoices, admin roles, support requests, email outbox, archived assistants"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def row(*cols):
    return [sa.Column("id", sa.String(36), primary_key=True), sa.Column("created_at", TS, nullable=False), *cols]


def upgrade():
    op.add_column("users", sa.Column("admin_role", sa.String(10), nullable=True))
    op.add_column("users", sa.Column("billing_state", sa.String(2), nullable=True))
    op.execute("update users set admin_role = 'owner' where is_platform_admin")
    for name, typ in (("billing_name", sa.String(160)), ("billing_state", sa.String(2)), ("billing_gstin", sa.String(15))):
        op.add_column("organizations", sa.Column(name, typ, nullable=True))
    op.add_column("assistants", sa.Column("archived_at", TS, nullable=True))
    op.create_table("coupons", *row(
        sa.Column("code", sa.String(30), nullable=False, unique=True), sa.Column("description", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False), sa.Column("value", sa.Integer(), nullable=False),
        sa.Column("plan_codes", postgresql.JSONB(), nullable=False), sa.Column("audience", sa.String(10), nullable=False),
        sa.Column("starts_at", TS), sa.Column("ends_at", TS), sa.Column("max_uses", sa.Integer()), sa.Column("uses_per_customer", sa.Integer(), nullable=False),
        sa.Column("new_customers_only", sa.Boolean(), nullable=False), sa.Column("show_on_pricing", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False), sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.CheckConstraint("value > 0", name="value_positive")))
    for name, typ, default in (("list_amount_paise", sa.Integer(), "0"), ("credit_paise", sa.Integer(), "0"), ("discount_paise", sa.Integer(), "0"),
                               ("buyer_name", sa.String(160), ""), ("seller", postgresql.JSONB(), "{}")):
        op.add_column("payments", sa.Column(name, typ, nullable=False, server_default=default))
    op.add_column("payments", sa.Column("coupon_id", sa.String(36), sa.ForeignKey("coupons.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_payments_coupon_id", "payments", ["coupon_id"])
    for name, typ in (("invoice_number", sa.String(40)), ("buyer_state", sa.String(2)), ("buyer_gstin", sa.String(15)), ("checked_at", TS)):
        op.add_column("payments", sa.Column(name, typ, nullable=True))
    op.create_unique_constraint("payments_invoice_number_key", "payments", ["invoice_number"])
    op.create_table("coupon_redemptions", *row(
        sa.Column("coupon_id", sa.String(36), sa.ForeignKey("coupons.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("payment_id", sa.String(36), sa.ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id", ondelete="SET NULL"), index=True),
        sa.Column("discount_paise", sa.Integer(), nullable=False), sa.Column("status", sa.String(10), nullable=False)))
    op.create_table("invoice_counters", sa.Column("year", sa.String(9), primary_key=True), sa.Column("last", sa.Integer(), nullable=False))
    op.create_table("tickets", *row(
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True), sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("category", sa.String(20), nullable=False), sa.Column("status", sa.String(10), nullable=False, index=True), sa.Column("updated_at", TS, nullable=False)))
    op.create_table("ticket_messages", *row(
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("author_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("from_staff", sa.Boolean(), nullable=False), sa.Column("body", sa.Text(), nullable=False)))
    op.create_table("user_notes", *row(
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("author_email", sa.String(254), nullable=False), sa.Column("body", sa.String(1000), nullable=False)))
    op.create_table("outbox", *row(
        sa.Column("to", sa.String(254), nullable=False), sa.Column("subject", sa.String(200), nullable=False), sa.Column("body", sa.Text(), nullable=False),
        sa.Column("link", sa.String(500), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("next_try_at", TS, nullable=False, index=True),
        sa.Column("sent_at", TS), sa.Column("error", sa.String(300))))
    # Payments made before invoice numbers existed get numbers in the order they were paid.
    op.execute("""
        with ordered as (
          select id, to_char(paid_at at time zone 'Asia/Kolkata' - interval '3 months', 'YYYY') as y,
                 row_number() over (partition by to_char(paid_at at time zone 'Asia/Kolkata' - interval '3 months', 'YYYY') order by paid_at) as n
          from payments where status in ('paid', 'refunded') and paid_at is not null)
        update payments p set invoice_number = 'GA/' || o.y || '-' || right((o.y::int + 1)::text, 2) || '/' || lpad(o.n::text, 5, '0'),
               list_amount_paise = p.amount_paise
        from ordered o where p.id = o.id""")
    op.execute("""
        insert into invoice_counters (year, last)
        select split_part(invoice_number, '/', 2), max(split_part(invoice_number, '/', 3)::int) from payments where invoice_number is not null group by 1""")


def downgrade():
    for t in ("outbox", "user_notes", "ticket_messages", "tickets", "invoice_counters", "coupon_redemptions"):
        op.drop_table(t)
    op.drop_constraint("payments_invoice_number_key", "payments")
    op.drop_index("ix_payments_coupon_id", "payments")
    for c in ("coupon_id", "invoice_number", "buyer_state", "buyer_gstin", "checked_at", "list_amount_paise", "credit_paise", "discount_paise", "buyer_name", "seller"):
        op.drop_column("payments", c)
    op.drop_table("coupons")
    op.drop_column("assistants", "archived_at")
    for c in ("billing_name", "billing_state", "billing_gstin"):
        op.drop_column("organizations", c)
    op.drop_column("users", "billing_state")
    op.drop_column("users", "admin_role")
