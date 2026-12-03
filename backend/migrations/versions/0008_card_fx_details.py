"""B: credit-card foreign-transaction setting and foreign-currency average cost."""

import sqlalchemy as sa
from alembic import op

revision = "0008_card_fx_details"
down_revision = "0007_reference_accounts"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("financial_accounts") as batch:
        batch.add_column(sa.Column("foreign_txn_enabled", sa.Boolean(), nullable=True))
        batch.add_column(sa.Column("avg_cost_rate", sa.Numeric(20, 6), nullable=True))


def downgrade():
    with op.batch_alter_table("financial_accounts") as batch:
        batch.drop_column("avg_cost_rate")
        batch.drop_column("foreign_txn_enabled")
