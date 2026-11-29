"""Create the shared users baseline."""

import sqlalchemy as sa
from alembic import op

revision = "0001_users"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("customer_status", sa.String(24), nullable=False),
        sa.Column("is_mock", sa.Boolean(), nullable=False),
    )


def downgrade():
    op.drop_table("users")
