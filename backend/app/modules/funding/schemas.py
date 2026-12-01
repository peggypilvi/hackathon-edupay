"""B API request schemas。金額一律十進位字串（Decimal 驗證），拒絕 JSON number 以免 float。"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.shared.contracts import Currency

AccountType = Literal["deposit", "fx_deposit", "savings", "credit_card"]


def _decimal_text(value):
    if isinstance(value, (float, bool)):
        raise ValueError("金額必須是十進位字串")
    return value


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bank_code: str = Field(min_length=1, max_length=32)
    type: AccountType = "deposit"
    currency: Currency
    balance: Decimal = Field(ge=0)
    available_amount: Decimal | None = Field(default=None, ge=0)
    nickname: str | None = Field(default=None, max_length=80)
    card_fee_rate: Decimal | None = Field(default=None, ge=0, le=1)
    card_reward_rate: Decimal | None = Field(default=None, ge=0, le=1)

    _no_float = field_validator(
        "balance", "available_amount", "card_fee_rate", "card_reward_rate", mode="before",
    )(_decimal_text)


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    balance: Decimal | None = Field(default=None, ge=0)
    available_amount: Decimal | None = Field(default=None, ge=0)
    nickname: str | None = Field(default=None, max_length=80)
    card_fee_rate: Decimal | None = Field(default=None, ge=0, le=1)
    card_reward_rate: Decimal | None = Field(default=None, ge=0, le=1)

    _no_float = field_validator(
        "balance", "available_amount", "card_fee_rate", "card_reward_rate", mode="before",
    )(_decimal_text)


class MockConnectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bank_code: str = Field(min_length=1, max_length=32)
    consent: StrictBool


class AllocateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_account_ids: list[str] | None = None


class SelectOptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_id: str = Field(min_length=1, max_length=200)
    expected_revision: int
