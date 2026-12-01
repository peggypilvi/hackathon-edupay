"""Create B's per-user funding_revisions table."""

import sqlalchemy as sa
from alembic import op

revision = "0004_funding_revision"
down_revision = "0003_funding"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "funding_revisions",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("funding_revisions")
