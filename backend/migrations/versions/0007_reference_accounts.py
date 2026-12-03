"""B: account details (cards, time deposits, reserved) and public bank reference data."""

import sqlalchemy as sa
from alembic import op

revision = "0007_reference_accounts"
down_revision = "0006_fx_agent"
branch_labels = None
depends_on = None

ACCOUNT_COLUMNS = [
    sa.Column("bank_id", sa.String(32), nullable=True),
    sa.Column("card_product_id", sa.String(64), nullable=True),
    sa.Column("statement_day", sa.Integer(), nullable=True),
    sa.Column("payment_due_day", sa.Integer(), nullable=True),
    sa.Column("start_date", sa.Date(), nullable=True),
    sa.Column("maturity_date", sa.Date(), nullable=True),
    sa.Column("interest_rate", sa.Numeric(10, 6), nullable=True),
    sa.Column("auto_renew", sa.Boolean(), nullable=True),
    sa.Column("reserved_amount", sa.Numeric(20, 6), nullable=True),
    sa.Column("note", sa.String(200), nullable=True),
]


def upgrade():
    with op.batch_alter_table("financial_accounts") as batch:
        for column in ACCOUNT_COLUMNS:
            batch.add_column(column.copy())
    op.create_table(
        "bank_rate_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("bank_id", sa.String(32), nullable=False, index=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("spot_buy", sa.Numeric(20, 6), nullable=True),
        sa.Column("spot_sell", sa.Numeric(20, 6), nullable=True),
        sa.Column("cash_buy", sa.Numeric(20, 6), nullable=True),
        sa.Column("cash_sell", sa.Numeric(20, 6), nullable=True),
        sa.Column("board_time", sa.String(40), nullable=True),
        sa.Column("source_url", sa.String(300), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        "reference_source_checks",
        sa.Column("source_url", sa.String(300), primary_key=True),
        sa.Column("content_hash", sa.String(64), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_table("reference_source_checks")
    op.drop_table("bank_rate_snapshots")
    with op.batch_alter_table("financial_accounts") as batch:
        for column in reversed(ACCOUNT_COLUMNS):
            batch.drop_column(column.name)
