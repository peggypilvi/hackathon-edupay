"""Application service for mock confirmation. The application does not expose an H2 API yet."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

from .draft_policy import DraftRejected, MockDraft, RemittanceSnapshot, validate_mock_confirmation


@dataclass(frozen=True)
class ConfirmationRequest:
    draft_id: UUID
    idempotency_key: str
    expected_revision: int
    reviewed: bool
    extra_confirmed: bool


@dataclass(frozen=True)
class ConfirmedMockTransaction:
    request: ConfirmationRequest
    snapshot: RemittanceSnapshot
    confirmed_at: datetime
    status: Literal["confirmed_mock"] = "confirmed_mock"
    is_mock: Literal[True] = True


@dataclass(frozen=True)
class ConfirmationInputs:
    snapshot: RemittanceSnapshot
    linked: bool
    available_twd: Decimal


class UserDrafts(Protocol):
    """All reads and writes are scoped to the user in the enclosing transaction."""

    def find_by_key(self, key: str) -> ConfirmedMockTransaction | None: ...
    def find_by_draft(self, draft_id: UUID) -> ConfirmedMockTransaction | None: ...
    def has_confirmed_obligation(self, obligation_id: str) -> bool: ...
    def get_draft(self, draft_id: UUID) -> MockDraft | None: ...
    def save_confirmation(self, transaction: ConfirmedMockTransaction) -> None: ...


class DraftStore(Protocol):
    def locked_user(self, user_id: UUID) -> AbstractContextManager[UserDrafts]:
        """Serialize confirmation requests for the user and commit or roll back atomically."""
        ...


def confirm_mock_draft(
    store: DraftStore,
    user_id: UUID,
    request: ConfirmationRequest,
    *,
    load_inputs: Callable[[UserDrafts, RemittanceSnapshot], ConfirmationInputs],
    clock: Callable[[], datetime],
) -> ConfirmedMockTransaction:
    if not request.idempotency_key.strip():
        raise DraftRejected("IDEMPOTENCY_KEY_REQUIRED")

    with store.locked_user(user_id) as drafts:
        previous = drafts.find_by_key(request.idempotency_key)
        if previous is not None:
            if previous.request != request:
                raise DraftRejected("IDEMPOTENCY_CONFLICT")
            return previous
        if drafts.find_by_draft(request.draft_id) is not None:
            raise DraftRejected("DRAFT_ALREADY_CONFIRMED")

        draft = drafts.get_draft(request.draft_id)
        if draft is None:
            raise DraftRejected("DRAFT_NOT_FOUND")
        inputs = load_inputs(drafts, draft.snapshot)
        now = clock()
        validate_mock_confirmation(
            draft, inputs.snapshot, linked=inputs.linked, expected_revision=request.expected_revision,
            available_twd=inputs.available_twd, now=now,
            reviewed=request.reviewed, extra_confirmed=request.extra_confirmed,
        )
        if drafts.has_confirmed_obligation(draft.snapshot.obligation_id):
            raise DraftRejected("OBLIGATION_ALREADY_CONFIRMED")
        transaction = ConfirmedMockTransaction(request, draft.snapshot, now)
        drafts.save_confirmation(transaction)
        return transaction
