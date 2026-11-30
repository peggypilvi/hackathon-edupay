"""Create A's documents, payment, deduction, and income tables."""

import sqlalchemy as sa
from alembic import op

revision = "0002_document_payment"
down_revision = "0001_users"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(80), nullable=False),
        sa.Column("storage_ref", sa.String(80), nullable=False),
        sa.Column("extraction_status", sa.String(24), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "content_hash", name="uq_documents_user_hash"),
    )
    op.create_index("ix_documents_user_id", "documents", ["user_id"])

    op.create_table(
        "document_extractions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("document_ids", sa.JSON(), nullable=False),
        sa.Column("proposed_obligations", sa.JSON(), nullable=False),
        sa.Column("deductions", sa.JSON(), nullable=False),
        sa.Column("incomes", sa.JSON(), nullable=False),
        sa.Column("excluded", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("validation_errors", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=True),
        sa.Column("event_revision", sa.Integer(), nullable=True),
        sa.Column("confirmed_obligation_ids", sa.JSON(), nullable=False),
        sa.Column("confirmed_deduction_ids", sa.JSON(), nullable=False),
        sa.Column("confirmed_income_ids", sa.JSON(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_document_extractions_user_id", "document_extractions", ["user_id"]
    )

    op.create_table(
        "payment_obligations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("payee", sa.String(200), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("gross_amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("allowed_methods", sa.JSON(), nullable=False),
        sa.Column("reference_no", sa.String(120), nullable=True),
        sa.Column("source_document_ids", sa.JSON(), nullable=False),
        sa.Column("recurrence", sa.String(80), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("recipient_details", sa.JSON(), nullable=False),
        sa.Column("source_evidence", sa.JSON(), nullable=False),
        sa.Column("source_key", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("gross_amount > 0", name="ck_obligation_gross_positive"),
        sa.UniqueConstraint("user_id", "source_key", name="uq_obligation_source_key"),
    )
    op.create_index(
        "ix_payment_obligations_user_id", "payment_obligations", ["user_id"]
    )

    op.create_table(
        "deductions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "obligation_id",
            sa.Uuid(),
            sa.ForeignKey("payment_obligations.id"),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("condition", sa.String(500), nullable=True),
        sa.Column("effective_status", sa.String(24), nullable=False),
        sa.Column(
            "source_document_id", sa.Uuid(), sa.ForeignKey("documents.id"), nullable=True
        ),
        sa.Column("source_evidence", sa.JSON(), nullable=False),
        sa.Column("source_key", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("amount > 0", name="ck_deduction_amount_positive"),
        sa.UniqueConstraint("user_id", "source_key", name="uq_deduction_source_key"),
    )
    op.create_index("ix_deductions_user_id", "deductions", ["user_id"])

    op.create_table(
        "incomes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("expected_date", sa.Date(), nullable=True),
        sa.Column("condition", sa.String(500), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column(
            "source_document_id", sa.Uuid(), sa.ForeignKey("documents.id"), nullable=True
        ),
        sa.Column("source_evidence", sa.JSON(), nullable=False),
        sa.Column("source_key", sa.String(64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("amount > 0", name="ck_income_amount_positive"),
        sa.UniqueConstraint("user_id", "source_key", name="uq_income_source_key"),
    )
    op.create_index("ix_incomes_user_id", "incomes", ["user_id"])

    op.create_table(
        "a_user_revisions",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
    )
    op.create_table(
        "a_document_events",
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_a_document_events_user_id", "a_document_events", ["user_id"]
    )


def downgrade():
    op.drop_index("ix_a_document_events_user_id", table_name="a_document_events")
    op.drop_table("a_document_events")
    op.drop_table("a_user_revisions")
    op.drop_index("ix_incomes_user_id", table_name="incomes")
    op.drop_table("incomes")
    op.drop_index("ix_deductions_user_id", table_name="deductions")
    op.drop_table("deductions")
    op.drop_index("ix_payment_obligations_user_id", table_name="payment_obligations")
    op.drop_table("payment_obligations")
    op.drop_index(
        "ix_document_extractions_user_id", table_name="document_extractions"
    )
    op.drop_table("document_extractions")
    op.drop_index("ix_documents_user_id", table_name="documents")
    op.drop_table("documents")
