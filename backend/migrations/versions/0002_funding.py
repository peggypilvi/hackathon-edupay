"""Create B's bank_connections and financial_accounts tables.

整合注意：A 的 0002_document_payment 也接在 0001_users 後面。兩邊都合進 main 時，
後合的那一支要把 down_revision 改成另一支的 revision，保持單一 head（Dockerfile 用 upgrade head）。
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_funding"
down_revision = "0001_users"
branch_labels = None
depends_on = None


def _timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade():
    op.create_table(
        "bank_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("bank_code", sa.String(32), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_mock", sa.Boolean(), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_bank_connections_user_id", "bank_connections", ["user_id"])
    op.create_table(
        "financial_accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("bank_code", sa.String(32), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("balance", sa.Numeric(20, 6), nullable=False),
        sa.Column("available_amount", sa.Numeric(20, 6), nullable=True),
        sa.Column("connection_id", sa.Uuid(), sa.ForeignKey("bank_connections.id"), nullable=True),
        sa.Column("external_id", sa.String(64), nullable=True),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("nickname", sa.String(80), nullable=True),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=True),
        sa.Column("card_fee_rate", sa.Numeric(10, 6), nullable=True),
        sa.Column("card_reward_rate", sa.Numeric(10, 6), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("balance >= 0", name="ck_account_balance_nonneg"),
        sa.UniqueConstraint("user_id", "connection_id", "external_id", name="uq_account_external"),
    )
    op.create_index("ix_financial_accounts_user_id", "financial_accounts", ["user_id"])


def downgrade():
    op.drop_index("ix_financial_accounts_user_id", "financial_accounts")
    op.drop_table("financial_accounts")
    op.drop_index("ix_bank_connections_user_id", "bank_connections")
    op.drop_table("bank_connections")
