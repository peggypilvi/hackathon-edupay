"""C API request schemas。金額／匯率一律十進位字串，拒絕 JSON number。"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.shared.contracts import Currency

RiskProfile = Literal["conservative", "balanced", "aggressive"]
EventType = Literal["document_confirmed", "fx_changed", "funding_changed", "manual_refresh",
                    "obligation_edited", "selection_changed"]


def _decimal_text(value):
    if isinstance(value, (float, int, bool)):
        raise ValueError("匯率必須是十進位字串")
    return value


class FxEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Currency
    ask: Decimal = Field(gt=0, lt=1000, max_digits=12, decimal_places=6)

    _text = field_validator("ask", mode="before")(_decimal_text)


class ReplanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=64)
    type: EventType
    expected_revision: int = Field(ge=0)
    risk_profile: RiskProfile | None = None


class PendingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    risk_profile: RiskProfile | None = None
