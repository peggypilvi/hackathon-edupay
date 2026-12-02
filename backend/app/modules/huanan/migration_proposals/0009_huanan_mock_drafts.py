"""Review candidate for D's mock drafts and confirmations."""

import sqlalchemy as sa
from alembic import op

revision = "0009_huanan_mock_drafts"
down_revision = "0008_card_fx_details"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "huanan_mock_drafts",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("draft_id", sa.Uuid(), primary_key=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("requires_extra_confirmation", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "huanan_mock_confirmations",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("draft_id", sa.Uuid(), primary_key=True),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("obligation_id", sa.String(36), nullable=False),
        sa.Column("expected_revision", sa.Integer(), nullable=False),
        sa.Column("reviewed", sa.Boolean(), nullable=False),
        sa.Column("extra_confirmed", sa.Boolean(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "draft_id"],
            ["huanan_mock_drafts.user_id", "huanan_mock_drafts.draft_id"],
        ),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_huanan_mock_confirmation_key"),
        sa.UniqueConstraint("user_id", "obligation_id", name="uq_huanan_mock_confirmation_obligation"),
    )


def downgrade():
    op.drop_table("huanan_mock_confirmations")
    op.drop_table("huanan_mock_drafts")
