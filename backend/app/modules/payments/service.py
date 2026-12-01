from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.database import engine
from app.modules.documents.models import (
    Deduction,
    Income,
    PaymentObligation,
    UserRevision,
)
from app.modules.documents.service import money_text


def _latest_send_date(due_date: date, allowed_methods: list[str]) -> date:
    business_days = 5 if "wire" in allowed_methods else 0
    result = due_date
    while business_days:
        result -= timedelta(days=1)
        if result.weekday() < 5:
            business_days -= 1
    return result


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
    return {
        "id": str(row.id),
        "name": row.name,
        "payee": row.payee,
        "currency": row.currency,
        "gross_amount": money_text(row.gross_amount),
        "net_amount": money_text(net_amount),
        "due_date": row.due_date.isoformat(),
        "latest_send_date": _latest_send_date(row.due_date, row.allowed_methods).isoformat(),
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


def update_obligation_status(
    session: OrmSession,
    *,
    user_id: UUID,
    obligation_id: UUID,
    status: str,
    expected_revision: int,
) -> dict:
    row = session.scalar(
        select(PaymentObligation).where(
            PaymentObligation.id == obligation_id,
            PaymentObligation.user_id == user_id,
        )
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
