"""D's application layer over H2 snapshots and the PostgreSQL store."""

from collections.abc import Callable
from datetime import datetime, timezone
from typing import cast
from uuid import UUID

from app.shared.models import User

from .confirmation import ConfirmationRequest, ConfirmedMockTransaction, UserDrafts, confirm_mock_draft
from .draft_inputs import load_draft_inputs
from .draft_policy import DraftRejected, MockDraft, RemittanceSnapshot, prepare_mock_draft
from .draft_store import PostgresDraftStore, PostgresUserDrafts


def _linked_user(drafts: PostgresUserDrafts) -> User:
    user = drafts.session.get(User, drafts.user_id)
    if user is None or not user.is_mock or user.customer_status != "huanan_linked":
        raise DraftRejected("HUANAN_NOT_LINKED")
    return user


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_huanan_draft(
    store: PostgresDraftStore, user_id: UUID, obligation_id: UUID, option_id: str,
    *, expected_revision: int, requires_extra_confirmation: bool, clock: Callable[[], datetime] = _now,
) -> tuple[UUID, MockDraft]:
    with store.locked_user(user_id) as drafts:
        user = _linked_user(drafts)
        if drafts.has_confirmed_obligation(str(obligation_id)):
            raise DraftRejected("OBLIGATION_ALREADY_CONFIRMED")
        inputs = load_draft_inputs(drafts.session, user, obligation_id, option_id, now=clock())
        draft = prepare_mock_draft(
            inputs.snapshot, linked=inputs.linked, expected_revision=expected_revision,
            available_twd=inputs.available_twd, now=clock(),
            requires_extra_confirmation=requires_extra_confirmation,
        )
        return drafts.add_draft(draft), draft


def confirm_huanan_draft(
    store: PostgresDraftStore, user_id: UUID, request: ConfirmationRequest,
    *, clock: Callable[[], datetime] = _now,
) -> ConfirmedMockTransaction:
    def load(drafts: UserDrafts, snapshot: RemittanceSnapshot):
        scope = cast(PostgresUserDrafts, drafts)
        return load_draft_inputs(
            scope.session, _linked_user(scope), UUID(snapshot.obligation_id), snapshot.option_id,
            now=clock(), for_confirmation=True,
        )

    return confirm_mock_draft(store, user_id, request, load_inputs=load, clock=clock)
