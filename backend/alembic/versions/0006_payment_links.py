"""Payment links and approvals."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"


def upgrade():
    op.create_table(
        "payment_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("label", sa.String(60), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("instructions", sa.String(500), nullable=False),
        sa.Column("plan_codes", postgresql.JSONB(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
    )
    op.add_column("payments", sa.Column("link_id", sa.String(36), sa.ForeignKey("payment_links.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_payments_link_id", "payments", ["link_id"])
    op.add_column("payments", sa.Column("reference", sa.String(60), nullable=True))
    op.create_index("ix_payments_status", "payments", ["status"])


def downgrade():
    op.drop_index("ix_payments_status", "payments")
    op.drop_column("payments", "reference")
    op.drop_index("ix_payments_link_id", "payments")
    op.drop_column("payments", "link_id")
    op.drop_table("payment_links")
