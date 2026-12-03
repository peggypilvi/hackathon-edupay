"""Read-only reconciliation of confirmed mock wires against current obligations."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.payments.service import get_obligations

from .draft_store import confirmation_rows, draft_rows


class TransactionProgress(BaseModel):
    id: UUID
    obligation_id: UUID
    payment_reference: str
    amount: Decimal
    currency: str
    confirmed_at: datetime
    transfer_status: Literal["sent_mock"] = "sent_mock"
    receipt_status: Literal["pending", "received", "needs_review"]
    is_mock: Literal[True] = True


def transaction_progress(session: Session, user_id: UUID) -> list[TransactionProgress]:
    rows = session.execute(
        select(confirmation_rows.c.draft_id, confirmation_rows.c.obligation_id,
               confirmation_rows.c.confirmed_at, draft_rows.c.snapshot)
        .select_from(confirmation_rows.join(draft_rows))
        .where(confirmation_rows.c.user_id == user_id)
        .order_by(confirmation_rows.c.confirmed_at.desc(), confirmation_rows.c.draft_id)
    ).all()
    if not rows:
        return []

    payments = {payment["id"]: payment for payment in get_obligations(user_id, session)}
    transactions = []
    for row in rows:
        snapshot = row.snapshot
        amount = Decimal(snapshot["amount"])
        payment = payments.get(row.obligation_id)
        if (payment is None or (payment["reference_no"] or "").strip() != snapshot["payment_reference"]
                or payment["currency"] != snapshot["currency"] or Decimal(payment["net_amount"]) != amount):
            receipt_status = "needs_review"
        else:
            receipt_status = "received" if payment["status"] == "received" else "pending"
        transactions.append(TransactionProgress(
            id=row.draft_id, obligation_id=row.obligation_id,
            payment_reference=snapshot["payment_reference"], amount=amount, currency=snapshot["currency"],
            confirmed_at=row.confirmed_at, receipt_status=receipt_status,
        ))
    return transactions
