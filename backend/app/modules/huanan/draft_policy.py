"""Pure H2 draft checks. Inputs must come from verified server-side data."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


class DraftRejected(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RemittanceSnapshot:
    obligation_id: str
    option_id: str
    revision: int
    currency: str
    amount: Decimal
    new_cash_twd: Decimal
    valid_until: datetime
    recipient_name: str
    recipient_bank_code: str
    payment_reference: str
    source_document_ids: tuple[str, ...]
    eligible: bool
    obligation_revision: int | None = None
    funding_revision: int | None = None
    fx_plan_id: str | None = None
    fx_plan_revision: int | None = None
    selection_timestamp: str | None = None
    recipient_account_digest: str | None = None


@dataclass(frozen=True)
class MockDraft:
    snapshot: RemittanceSnapshot
    requires_extra_confirmation: bool


def _validate_snapshot(
    snapshot: RemittanceSnapshot, *, linked: bool, expected_revision: int,
    available_twd: Decimal, now: datetime,
) -> None:
    if not linked:
        raise DraftRejected("HUANAN_NOT_LINKED")
    if now >= snapshot.valid_until:
        raise DraftRejected("QUOTE_EXPIRED")
    if snapshot.revision != expected_revision:
        raise DraftRejected("STALE_REVISION")
    if not snapshot.eligible or not snapshot.amount.is_finite() or snapshot.amount <= 0:
        raise DraftRejected("OPTION_UNAVAILABLE")
    if not snapshot.source_document_ids or not all(value.strip() for value in (
        snapshot.recipient_name, snapshot.recipient_bank_code, snapshot.payment_reference,
    )):
        raise DraftRejected("RECIPIENT_UNVERIFIED")
    if not snapshot.new_cash_twd.is_finite() or snapshot.new_cash_twd < 0:
        raise DraftRejected("OPTION_UNAVAILABLE")
    if not available_twd.is_finite() or available_twd < snapshot.new_cash_twd:
        raise DraftRejected("INSUFFICIENT_FUNDS")


def prepare_mock_draft(
    snapshot: RemittanceSnapshot, *, linked: bool, expected_revision: int,
    available_twd: Decimal, now: datetime, requires_extra_confirmation: bool,
) -> MockDraft:
    _validate_snapshot(snapshot, linked=linked, expected_revision=expected_revision,
                       available_twd=available_twd, now=now)
    return MockDraft(snapshot, requires_extra_confirmation)


def validate_mock_confirmation(
    draft: MockDraft, latest: RemittanceSnapshot, *, linked: bool, expected_revision: int,
    available_twd: Decimal, now: datetime, reviewed: bool, extra_confirmed: bool,
) -> None:
    if not reviewed or (draft.requires_extra_confirmation and not extra_confirmed):
        raise DraftRejected("REVIEW_REQUIRED")
    _validate_snapshot(latest, linked=linked, expected_revision=expected_revision,
                       available_twd=available_twd, now=now)
    if now >= draft.snapshot.valid_until:
        raise DraftRejected("QUOTE_EXPIRED")
    if draft.snapshot != latest:
        raise DraftRejected("DRAFT_CHANGED")
