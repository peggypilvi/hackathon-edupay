"""H1 mock offer policy. Authoritative cost calculations stay in B."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response

from app.modules.funding.service import options
from app.shared.contracts import Envelope
from app.shared.models import User

from .session import Database, require_demo_user

router = APIRouter(tags=["huanan"])
TAIPEI = ZoneInfo("Asia/Taipei")
OFFER_END = datetime(2027, 2, 1, tzinfo=TAIPEI)
OFFER = {
    "provider": "華南（模擬優惠）",
    "base_provider": "fixture",
    "fx_discount": "0.03",
    "fee_discount": "0.5",
    "valid_until": "2027-01-31",  # OFFER_END（台北 2/1 0:00）前一天；B 用來算提早付款少領的利息
}


def mock_offers(now: datetime) -> list[dict]:
    if now >= OFFER_END:
        return []
    return [OFFER.copy()]


def quote_summary(comparison: dict, linked: bool, now: datetime) -> dict:
    eligible = comparison["eligible_options"]
    baseline = next((item for item in eligible if not item["offer_applied"]), None)
    quote = next((
        item for item in eligible + comparison["ineligible_options"]
        if item["provider"] == OFFER["provider"] and item["offer_applied"]
    ), None)
    delta = None
    if baseline and quote and quote["eligible"]:
        delta = str(Decimal(quote["cost_twd"]) - Decimal(baseline["cost_twd"]))
    return {
        "quote": quote,
        "eligibility": bool(linked and quote and quote["eligible"]),
        "baseline_delta": delta,
        "valid_until": OFFER_END if quote and now < OFFER_END else None,
    }


@router.get("/huanan/quotes/{obligation_id}")
def get_quote(
    obligation_id: UUID, response: Response, database: Database,
    user: Annotated[User, Depends(require_demo_user)],
) -> Envelope[dict]:
    from app.modules.payments.service import get_obligations

    now = datetime.now(TAIPEI)
    obligation = next(
        (item for item in get_obligations(user.id, database) if item["id"] == str(obligation_id)),
        None,
    )
    offers = mock_offers(now) if obligation and obligation["currency"] == "USD" else []
    comparison = options(database, user.id, str(obligation_id), offers=offers)
    response.headers["Cache-Control"] = "no-store"
    return Envelope(
        data=quote_summary(comparison, user.customer_status == "huanan_linked", now),
        revision=comparison["revision"],
    )
