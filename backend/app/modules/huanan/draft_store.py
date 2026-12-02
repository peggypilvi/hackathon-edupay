"""D-owned PostgreSQL repository prototype. Schema registration is pending review."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from hashlib import blake2b
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON, Boolean, Column, DateTime, ForeignKeyConstraint, Integer, MetaData, String,
    Table, UniqueConstraint, Uuid, func, select,
)
from sqlalchemy.orm import Session, sessionmaker

from .confirmation import ConfirmationRequest, ConfirmedMockTransaction
from .draft_policy import MockDraft, RemittanceSnapshot

# Keep proposed tables separate from the application's migration metadata.
metadata = MetaData()
draft_rows = Table(
    "huanan_mock_drafts", metadata,
    Column("user_id", Uuid(), primary_key=True),
    Column("draft_id", Uuid(), primary_key=True),
    Column("snapshot", JSON(), nullable=False),
    Column("requires_extra_confirmation", Boolean(), nullable=False),
)
confirmation_rows = Table(
    "huanan_mock_confirmations", metadata,
    Column("user_id", Uuid(), primary_key=True),
    Column("draft_id", Uuid(), primary_key=True),
    Column("idempotency_key", String(), nullable=False),
    Column("obligation_id", String(36), nullable=False),
    Column("expected_revision", Integer(), nullable=False),
    Column("reviewed", Boolean(), nullable=False),
    Column("extra_confirmed", Boolean(), nullable=False),
    Column("confirmed_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["user_id", "draft_id"], [draft_rows.c.user_id, draft_rows.c.draft_id],
    ),
    UniqueConstraint("user_id", "idempotency_key", name="uq_huanan_mock_confirmation_key"),
    UniqueConstraint("user_id", "obligation_id", name="uq_huanan_mock_confirmation_obligation"),
)


def _snapshot_payload(snapshot: RemittanceSnapshot) -> dict:
    return {
        **asdict(snapshot),
        "amount": str(snapshot.amount),
        "new_cash_twd": str(snapshot.new_cash_twd),
        "valid_until": snapshot.valid_until.isoformat(),
    }


def _parse_snapshot(payload: dict) -> RemittanceSnapshot:
    return RemittanceSnapshot(**{
        **payload,
        "amount": Decimal(payload["amount"]),
        "new_cash_twd": Decimal(payload["new_cash_twd"]),
        "valid_until": datetime.fromisoformat(payload["valid_until"]),
        "source_document_ids": tuple(payload["source_document_ids"]),
    })


class PostgresUserDrafts:
    def __init__(self, session: Session, user_id: UUID):
        self.session = session
        self.user_id = user_id

    def add_draft(self, draft: MockDraft) -> UUID:
        draft_id = uuid4()
        self.session.execute(draft_rows.insert().values(
            user_id=self.user_id, draft_id=draft_id,
            snapshot=_snapshot_payload(draft.snapshot),
            requires_extra_confirmation=draft.requires_extra_confirmation,
        ))
        return draft_id

    def get_draft(self, draft_id: UUID) -> MockDraft | None:
        row = self.session.execute(select(draft_rows).where(
            draft_rows.c.user_id == self.user_id, draft_rows.c.draft_id == draft_id,
        )).mappings().one_or_none()
        if row is None:
            return None
        return MockDraft(_parse_snapshot(row["snapshot"]), row["requires_extra_confirmation"])

    def _find_confirmation(self, criterion) -> ConfirmedMockTransaction | None:
        join = confirmation_rows.join(draft_rows)
        row = self.session.execute(
            select(confirmation_rows, draft_rows.c.snapshot).select_from(join).where(
                confirmation_rows.c.user_id == self.user_id, criterion,
            )
        ).mappings().one_or_none()
        if row is None:
            return None
        request = ConfirmationRequest(
            row["draft_id"], row["idempotency_key"], row["expected_revision"],
            row["reviewed"], row["extra_confirmed"],
        )
        return ConfirmedMockTransaction(request, _parse_snapshot(row["snapshot"]), row["confirmed_at"])

    def find_by_key(self, key: str) -> ConfirmedMockTransaction | None:
        return self._find_confirmation(confirmation_rows.c.idempotency_key == key)

    def find_by_draft(self, draft_id: UUID) -> ConfirmedMockTransaction | None:
        return self._find_confirmation(confirmation_rows.c.draft_id == draft_id)

    def has_confirmed_obligation(self, obligation_id: str) -> bool:
        return bool(self.session.scalar(select(select(confirmation_rows.c.draft_id).where(
            confirmation_rows.c.user_id == self.user_id,
            confirmation_rows.c.obligation_id == obligation_id,
        ).exists())))

    def save_confirmation(self, transaction: ConfirmedMockTransaction) -> None:
        self.session.execute(confirmation_rows.insert().values(
            user_id=self.user_id, obligation_id=transaction.snapshot.obligation_id,
            **asdict(transaction.request),
            confirmed_at=transaction.confirmed_at,
        ))


class PostgresDraftStore:
    def __init__(self, sessions: sessionmaker[Session]):
        self.sessions = sessions

    @contextmanager
    def locked_user(self, user_id: UUID) -> Iterator[PostgresUserDrafts]:
        digest = blake2b(user_id.bytes, digest_size=8, person=b"edupay-h2").digest()
        lock_id = int.from_bytes(digest, byteorder="big", signed=True)
        with self.sessions.begin() as session:
            if session.get_bind().dialect.name != "postgresql":
                raise ValueError("H2 draft storage requires PostgreSQL transaction locks.")
            # A waiter must see the earlier transaction after acquiring the lock.
            session.connection(execution_options={"isolation_level": "READ COMMITTED"})
            session.execute(select(func.pg_advisory_xact_lock(lock_id)))
            yield PostgresUserDrafts(session, user_id)
