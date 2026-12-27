"""original prices, GST, repeated reminders and admin settings"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

OLD_SEATS = {50: 1500000, 100: 2500000, 250: 5000000, 500: 8500000}
OLD_PLANS = {"starter": 29900, "learner-pro": 59900, "career-pro": 99900, "annual-pro": 599900}


def upgrade():
    op.create_table("site_settings", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("values", postgresql.JSONB(), nullable=False))
    op.add_column("subscription_plans", sa.Column("list_price_paise", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("payments", sa.Column("gst_percent", sa.Float(), nullable=False, server_default="18"))
    op.add_column("subscriptions", sa.Column("reminded_days", sa.Integer(), nullable=True))
    op.execute("update subscriptions set reminded_days = 7 where reminder_sent_at is not null")
    op.drop_column("subscriptions", "reminder_sent_at")
    # Installations that already had the first prices. A plan an administrator has edited is left alone.
    db = op.get_bind()
    for code, price in OLD_PLANS.items():
        db.execute(sa.text("update subscription_plans set is_active = false where code = :c and price_paise = :p"), {"c": code, "p": price})
    for seats, price in OLD_SEATS.items():
        db.execute(sa.text("update subscription_plans set price_paise = :n where code = :c and price_paise = :p"), {"n": seats * 19900, "c": f"seats-{seats}", "p": price})


def downgrade():
    op.add_column("subscriptions", sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_column("subscriptions", "reminded_days")
    op.drop_column("payments", "gst_percent")
    op.drop_column("subscription_plans", "list_price_paise")
    op.drop_table("site_settings")
