from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.database import engine
from app.modules.funding.money import latest_send_date as calculate_latest_send_date
from app.modules.funding.service import clear_selection, funding_revision, get_selection
from app.modules.documents.models import (
    Deduction,
    Income,
    PaymentObligation,
    UserRevision,
)
from app.modules.documents.service import money_text


def _selected_arrival_business_days(
    session: OrmSession, row: PaymentObligation
) -> int | None:
    selection = get_selection(session, row.user_id, row.id)
    if selection is None:
        return None
    if (
        selection["plan_revision"] != current_user_revision(session, row.user_id)
        or selection["funding_revision"] != funding_revision(session, row.user_id)
    ):
        return None

    arrival_business_days = selection["arrival_business_days"]
    if not isinstance(arrival_business_days, int) or arrival_business_days < 0:
        raise ValueError("Selected payment option has invalid arrival business days.")
    return arrival_business_days


def _latest_send_date(
    due_date: date,
    allowed_methods: list[str],
    arrival_business_days: int | None = None,
) -> date:
    if arrival_business_days is None:
        arrival_business_days = 5 if "wire" in allowed_methods else 0
    return calculate_latest_send_date(due_date, arrival_business_days)


def _effective_deductions(session: OrmSession, obligation: PaymentObligation) -> Decimal:
    rows = session.scalars(
        select(Deduction).where(
            Deduction.user_id == obligation.user_id,
            Deduction.obligation_id == obligation.id,
            Deduction.currency == obligation.currency,
            Deduction.effective_status == "confirmed",
        )
    ).all()
    return sum((row.amount for row in rows), start=Decimal("0"))


def serialize_obligation(session: OrmSession, row: PaymentObligation) -> dict:
    deduction_total = _effective_deductions(session, row)
    net_amount = max(Decimal("0"), row.gross_amount - deduction_total)
    latest_send_date = _latest_send_date(
        row.due_date,
        row.allowed_methods,
        _selected_arrival_business_days(session, row),
    )
    return {
        "id": str(row.id),
        "name": row.name,
        "payee": row.payee,
        "currency": row.currency,
        "gross_amount": money_text(row.gross_amount),
        "net_amount": money_text(net_amount),
        "due_date": row.due_date.isoformat(),
        "latest_send_date": latest_send_date.isoformat(),
        "allowed_methods": row.allowed_methods,
        "reference_no": row.reference_no,
        "recipient_details": row.recipient_details or {},
        "source_document_ids": row.source_document_ids,
        "source_evidence": row.source_evidence,
        "status": row.status,
        "revision": row.revision,
    }


def current_user_revision(session: OrmSession, user_id: UUID) -> int:
    row = session.get(UserRevision, user_id)
    return row.revision if row else 1


def get_obligations(user_id: UUID, session: OrmSession | None = None) -> list[dict]:
    if session is None:
        with OrmSession(engine()) as owned_session:
            return get_obligations(user_id, owned_session)
    rows = session.scalars(
        select(PaymentObligation)
        .where(PaymentObligation.user_id == user_id)
        .order_by(PaymentObligation.due_date, PaymentObligation.id)
    ).all()
    return [serialize_obligation(session, row) for row in rows]


def lock_obligation(session: OrmSession, user_id: UUID, obligation_id: UUID) -> dict | None:
    """Return one of the user's obligations and hold a row lock until the caller commits.

    For callers that must not miss an A-side change between validating and writing, for example
    the H2 remittance confirmation. A's status and deduction updates change the same row, so they
    wait behind this lock (PostgreSQL `SELECT … FOR UPDATE`; SQLite ignores it). Returns None when
    the obligation does not exist or belongs to someone else.
    """
    row = session.scalar(
        select(PaymentObligation)
        .where(PaymentObligation.user_id == user_id, PaymentObligation.id == obligation_id)
        .with_for_update()
    )
    return serialize_obligation(session, row) if row is not None else None


def get_incomes(user_id: UUID, session: OrmSession | None = None) -> list[dict]:
    if session is None:
        with OrmSession(engine()) as owned_session:
            return get_incomes(user_id, owned_session)
    rows = session.scalars(
        select(Income)
        .where(Income.user_id == user_id)
        .order_by(Income.expected_date, Income.created_at)
    ).all()
    return [
        {
            "id": str(row.id),
            "name": row.name,
            "currency": row.currency,
            "amount": money_text(row.amount),
            "expected_date": row.expected_date.isoformat() if row.expected_date else None,
            "condition": row.condition,
            "status": row.status,
            "source_document_id": str(row.source_document_id)
            if row.source_document_id
            else None,
            "source_evidence": row.source_evidence,
        }
        for row in rows
    ]


EDITABLE_FIELDS = (
    "name", "payee", "gross_amount", "due_date", "allowed_methods", "reference_no",
    "recipient_details",
)
LOCKED_STATUSES = {"sent", "received"}


def update_obligation(
    session: OrmSession,
    *,
    user_id: UUID,
    obligation_id: UUID,
    changes: dict,
    expected_revision: int,
) -> dict:
    """Apply a user correction to a confirmed obligation.

    Bumps the obligation revision and the user revision when something changes, so B's selected
    option, C's FX plan and D's remittance draft all see a stale revision and re-check. Does not
    touch `source_key` (re-uploading the same document must still dedupe) or `source_evidence`.
    """
    row = session.scalar(
        select(PaymentObligation)
        .where(PaymentObligation.id == obligation_id, PaymentObligation.user_id == user_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Obligation not found."}
        )
    if row.revision != expected_revision:
        raise HTTPException(
            status_code=409,
            detail={"code": "STALE_REVISION", "message": "Refresh the obligation before editing it."},
        )
    if row.status in LOCKED_STATUSES:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "OBLIGATION_LOCKED",
                "message": "Sent or received obligations cannot be edited.",
            },
        )
    changed = False
    for field in EDITABLE_FIELDS:
        if field in changes and getattr(row, field) != changes[field]:
            setattr(row, field, changes[field])
            changed = True
    if changed:
        row.revision += 1
        user_revision = session.scalar(
            select(UserRevision).where(UserRevision.user_id == user_id).with_for_update()
        )
        if user_revision is None:
            user_revision = UserRevision(user_id=user_id, revision=1)
            session.add(user_revision)
        user_revision.revision += 1
        session.commit()
        session.refresh(row)
    return serialize_obligation(session, row)


def _locked_open_obligation(
    session: OrmSession, user_id: UUID, obligation_id: UUID, expected_revision: int
) -> PaymentObligation:
    row = session.scalar(
        select(PaymentObligation)
        .where(PaymentObligation.id == obligation_id, PaymentObligation.user_id == user_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Obligation not found."}
        )
    if row.revision != expected_revision:
        raise HTTPException(
            status_code=409,
            detail={"code": "STALE_REVISION", "message": "Refresh the obligation before deleting it."},
        )
    if row.status in LOCKED_STATUSES:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "OBLIGATION_LOCKED",
                "message": "Sent or received obligations cannot be deleted.",
            },
        )
    return row


def delete_obligation(
    session: OrmSession, *, user_id: UUID, obligation_id: UUID, expected_revision: int
) -> dict:
    """Hard-delete an open obligation and its deductions (DECISIONS「A 新增：刪除待繳款項」).

    Sent or received obligations stay (F8 history). B's selected option points at the row with a
    foreign key, so it is removed first through B's public `clear_selection`; that call commits and
    sends B's own `selection_changed` re-plan, so the row is locked and checked again afterwards.
    Incomes, documents and the confirmed extraction are kept: uploading and confirming the same
    document again recreates the obligation, because its `source_key` no longer exists.
    """
    row = _locked_open_obligation(session, user_id, obligation_id, expected_revision)
    selection_cleared = False
    if get_selection(session, user_id, obligation_id) is not None:
        clear_selection(session, user_id, str(obligation_id))
        selection_cleared = True
        row = _locked_open_obligation(session, user_id, obligation_id, expected_revision)
    removed_deductions = 0
    for deduction in session.scalars(
        select(Deduction).where(Deduction.user_id == user_id, Deduction.obligation_id == row.id)
    ).all():
        session.delete(deduction)
        removed_deductions += 1
    session.flush()
    session.delete(row)
    user_revision = session.scalar(
        select(UserRevision).where(UserRevision.user_id == user_id).with_for_update()
    )
    if user_revision is None:
        user_revision = UserRevision(user_id=user_id, revision=1)
        session.add(user_revision)
    user_revision.revision += 1
    session.commit()
    return {
        "id": str(obligation_id),
        "removed": True,
        "removed_deductions": removed_deductions,
        "selection_cleared": selection_cleared,
    }


def update_obligation_status(
    session: OrmSession,
    *,
    user_id: UUID,
    obligation_id: UUID,
    status: str,
    expected_revision: int,
) -> dict:
    # Lock the row so this waits for `lock_obligation` holders (H2 confirmation) and then checks
    # the revision against the committed value.
    row = session.scalar(
        select(PaymentObligation)
        .where(
            PaymentObligation.id == obligation_id,
            PaymentObligation.user_id == user_id,
        )
        .with_for_update()
    )
    if row is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Obligation not found."},
        )
    if row.revision != expected_revision:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "STALE_REVISION",
                "message": "Refresh the obligation before changing its status.",
            },
        )
    row.status = status
    row.revision += 1
    session.commit()
    session.refresh(row)
    return serialize_obligation(session, row)
