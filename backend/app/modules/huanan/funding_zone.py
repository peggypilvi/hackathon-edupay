"""Virtual payment funding partitions for the linked Hua Nan mock account."""

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.modules.funding.allocation import allocate_funds
from app.modules.funding.service import DONE_STATUSES, funding_inputs
from app.modules.payments.service import current_user_revision, get_obligations
from app.shared.contracts import Envelope


class PaymentFunding(BaseModel):
    obligation_id: UUID
    name: str
    currency: str
    required: Decimal
    allocated: Decimal
    gap: Decimal


class FundingZone(BaseModel):
    connection_active: bool
    payments: list[PaymentFunding]
    is_mock: Literal[True] = True


def funding_zone(session: Session, user_id: UUID) -> Envelope[FundingZone]:
    accounts, connections = funding_inputs(session, user_id)
    active_connections = {
        item["id"] for item in connections
        if item["bank_code"] == "HNCB" and item["is_mock"] and item["status"] == "active"
    }
    eligible_ids = [
        account["id"] for account in accounts
        if account["connection_id"] in active_connections and account["is_mock"]
    ]
    payments = [item for item in get_obligations(user_id, session) if item["status"] not in DONE_STATUSES]
    revision = current_user_revision(session, user_id)
    allocation = allocate_funds(payments, accounts, connections=connections, selected_account_ids=eligible_ids)
    return Envelope(data=FundingZone(
        connection_active=bool(active_connections),
        payments=[
            PaymentFunding(
                obligation_id=item["id"], name=item["name"], currency=item["currency"],
                required=allocation.net_amounts[item["id"]], allocated=allocation.allocated_for(item["id"]),
                gap=allocation.gap_for(item["id"]),
            )
            for item in payments
        ],
    ), revision=revision)
