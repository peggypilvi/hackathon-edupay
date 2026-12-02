"""B API request schemas。金額一律十進位字串（Decimal 驗證），拒絕 JSON number 以免 float。"""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.shared.contracts import Currency

AccountType = Literal["deposit", "fx_deposit", "savings", "credit_card"]


def _decimal_text(value):
    if isinstance(value, (float, bool)):
        raise ValueError("金額必須是十進位字串")
    return value


_MONEY_FIELDS = ("balance", "available_amount", "card_fee_rate", "card_reward_rate",
                 "interest_rate", "reserved_amount", "avg_cost_rate")


class _AccountDetails(BaseModel):
    """手動帳戶的細節（新增與修改共用）。依類型使用：信用卡看卡片與結帳／繳款日，定存看起存／到期日。"""

    model_config = ConfigDict(extra="forbid")

    nickname: str | None = Field(default=None, max_length=80)
    bank_id: str | None = Field(default=None, max_length=32)  # GET /reference/banks 的 id
    card_product_id: str | None = Field(default=None, max_length=64)  # GET /reference/cards 的 id
    card_fee_rate: Decimal | None = Field(default=None, ge=0, le=1)
    card_reward_rate: Decimal | None = Field(default=None, ge=0, le=1)
    statement_day: int | None = Field(default=None, ge=1, le=31)
    payment_due_day: int | None = Field(default=None, ge=1, le=31)
    start_date: date | None = None
    maturity_date: date | None = None
    interest_rate: Decimal | None = Field(default=None, ge=0, le=1)
    auto_renew: StrictBool | None = None
    reserved_amount: Decimal | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=200)
    foreign_txn_enabled: StrictBool | None = None  # 信用卡：是否已開啟國外／網路交易
    avg_cost_rate: Decimal | None = Field(default=None, gt=0)  # 外幣：平均買入匯率（台幣／每單位）

    _no_float = field_validator(*_MONEY_FIELDS, mode="before", check_fields=False)(_decimal_text)

    @model_validator(mode="after")
    def _dates_in_order(self):
        if self.start_date and self.maturity_date and self.maturity_date < self.start_date:
            raise ValueError("到期日不能早於起存日")
        return self


class AccountCreate(_AccountDetails):
    bank_code: str = Field(min_length=1, max_length=32)
    type: AccountType = "deposit"
    currency: Currency
    balance: Decimal = Field(ge=0)
    available_amount: Decimal | None = Field(default=None, ge=0)


class AccountUpdate(_AccountDetails):
    """只限手動帳戶；沒給的欄位不變，給 null 代表清除。"""

    bank_code: str | None = Field(default=None, min_length=1, max_length=32)
    balance: Decimal | None = Field(default=None, ge=0)
    available_amount: Decimal | None = Field(default=None, ge=0)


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
