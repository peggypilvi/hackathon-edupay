"""Create B's payment_selections table."""

import sqlalchemy as sa
from alembic import op

revision = "0005_payment_selections"
down_revision = "0004_funding_revision"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payment_selections",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("obligation_id", sa.Uuid(), sa.ForeignKey("payment_obligations.id"), primary_key=True),
        sa.Column("option_id", sa.String(200), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(80), nullable=False),
        sa.Column("cost_twd", sa.Numeric(20, 6), nullable=False),
        sa.Column("new_cash_twd", sa.Numeric(20, 6), nullable=False),
        sa.Column("arrival_business_days", sa.Integer(), nullable=False),
        sa.Column("latest_send_date", sa.String(10), nullable=False),
        sa.Column("offer_applied", sa.Boolean(), nullable=False),
        sa.Column("option", sa.JSON(), nullable=False),
        sa.Column("plan_revision", sa.Integer(), nullable=False),
        sa.Column("funding_revision", sa.Integer(), nullable=False),
        sa.Column("selected_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("payment_selections")
