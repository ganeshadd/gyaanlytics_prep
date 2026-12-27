"""Hosted model providers."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"


def upgrade():
    op.create_table(
        "providers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("base_url", sa.String(300), nullable=False),
        sa.Column("api_key", sa.Text(), nullable=False),
        sa.Column("extra", postgresql.JSONB(), nullable=False),
        sa.Column("privacy_note", sa.String(300), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
    )
    op.add_column("models", sa.Column("provider_id", sa.String(36), sa.ForeignKey("providers.id", ondelete="RESTRICT"), nullable=True))
    op.create_index("ix_models_provider_id", "models", ["provider_id"])
    op.add_column("models", sa.Column("api_model", sa.String(120), nullable=False, server_default=""))
    op.add_column("models", sa.Column("price_input_usd", sa.Float(), nullable=False, server_default="0"))
    op.add_column("models", sa.Column("price_output_usd", sa.Float(), nullable=False, server_default="0"))
    for c in ("api_model", "price_input_usd", "price_output_usd"):
        op.alter_column("models", c, server_default=None)


def downgrade():
    op.drop_index("ix_models_provider_id", "models")
    for c in ("price_output_usd", "price_input_usd", "api_model", "provider_id"):
        op.drop_column("models", c)
    op.drop_table("providers")
