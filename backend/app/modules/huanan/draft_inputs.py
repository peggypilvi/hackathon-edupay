"""Read-only H2 integration with the existing A, B and C services."""

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.funding.service import funding_snapshot, get_selection, lock_funding_snapshot, options
from app.modules.fx.service import latest_plan_rows
from app.modules.payments.service import get_obligations, lock_obligation
from app.shared.models import User

from .confirmation import ConfirmationInputs
from .draft_policy import DraftRejected, RemittanceSnapshot
from .quotes import OFFER_END, mock_offers, quote_summary


def load_draft_inputs(
    session: Session, user: User, obligation_id: UUID, option_id: str, *, now: datetime, for_confirmation: bool = False,
) -> ConfirmationInputs:
    """Assemble inputs, locking funding before the obligation during confirmation."""
    if not user.is_mock or user.customer_status != "huanan_linked":
        raise DraftRejected("HUANAN_NOT_LINKED")

    funds = None
    if for_confirmation:
        funds = lock_funding_snapshot(session, user.id)
        obligation = lock_obligation(session, user.id, obligation_id)
    else:
        obligation = next(
            (item for item in get_obligations(user.id, session) if item["id"] == str(obligation_id)),
            None,
        )
    if obligation is None:
        raise DraftRejected("OBLIGATION_NOT_FOUND")
    if obligation["status"] in {"sent", "received"} or obligation["currency"] != "USD":
        raise DraftRejected("OPTION_UNAVAILABLE")
    if now >= OFFER_END:
        raise DraftRejected("QUOTE_EXPIRED")

    selection = get_selection(session, user.id, obligation_id)
    if not selection or selection["option_id"] != option_id or not selection["offer_applied"]:
        raise DraftRejected("HUANAN_OPTION_NOT_SELECTED")

    comparison = options(session, user.id, str(obligation_id), offers=mock_offers(now))
    quote = quote_summary(comparison, True, now)["quote"]
    if quote is None or not quote["eligible"] or quote["id"] != option_id:
        raise DraftRejected("OPTION_UNAVAILABLE")

    if funds is None:
        funds = funding_snapshot(session, user.id)
    if (selection["plan_revision"] != comparison["revision"]
            or selection["funding_revision"] != comparison["funding_revision"]
            or funds["funding_revision"] != comparison["funding_revision"]
            or Decimal(selection["cost_twd"]) != Decimal(quote["cost_twd"])
            or Decimal(selection["new_cash_twd"]) != Decimal(quote["new_cash_twd"])
            or selection["latest_send_date"] != quote["latest_send_date"]):
        raise DraftRejected("STALE_SELECTION")

    recipient = obligation["recipient_details"]
    name = recipient.get("recipient_name", "").strip()
    bank_code = recipient.get("recipient_bank_code", "").strip()
    account = recipient.get("account_number", "").strip()
    reference = (obligation["reference_no"] or "").strip()
    source_ids = tuple(obligation["source_document_ids"])
    if not all((name, bank_code, account, reference, source_ids)):
        raise DraftRejected("RECIPIENT_UNVERIFIED")

    amount = Decimal(obligation["net_amount"])
    if amount <= 0:
        raise DraftRejected("OPTION_UNAVAILABLE")
    allocated_usd = Decimal(quote["fee_breakdown"]["existing_fx_used"])
    fx_plan = next(
        (row for row in latest_plan_rows(session, user.id) if row.currency == obligation["currency"]),
        None,
    )
    if allocated_usd < amount and (fx_plan is None or fx_plan.revision != comparison["revision"]):
        raise DraftRejected("FX_PLAN_REQUIRED")

    snapshot = RemittanceSnapshot(
        obligation_id=str(obligation_id), option_id=option_id, revision=comparison["revision"],
        currency=obligation["currency"], amount=amount, new_cash_twd=Decimal(quote["new_cash_twd"]),
        valid_until=OFFER_END, recipient_name=name, recipient_bank_code=bank_code,
        payment_reference=reference, source_document_ids=source_ids, eligible=True,
        obligation_revision=obligation["revision"], funding_revision=funds["funding_revision"],
        fx_plan_id=str(fx_plan.id) if fx_plan else None,
        fx_plan_revision=fx_plan.revision if fx_plan else None,
        selection_timestamp=selection["selected_at"],
        recipient_account_digest=sha256(account.encode()).hexdigest(),
    )
    return ConfirmationInputs(snapshot, linked=True, available_twd=funds["available_twd"])
