"""付款費率假設。

這裡的預設值是**模擬值**（is_mock），用來讓引擎在沒有正式費率表前也能跑。
正式數字要從各行公開收費表整理（data/reference/payment_methods.csv、credit_cards.csv），
再用 FeeSchedule(...) 覆寫，不要直接改公式。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class FeeSchedule:
    # 國際電匯（台灣常見：手續費 0.05%，最低 100、最高 800，另收郵電費）
    wire_fee_rate: Decimal = Decimal("0.0005")
    wire_fee_min_twd: Decimal = Decimal("100")
    wire_fee_max_twd: Decimal = Decimal("800")
    wire_cable_fee_twd: Decimal = Decimal("300")
    # 中轉行費用估計（原幣），寄款人付全額（OUR）時可能發生
    intermediary_fee_fx: dict[str, Decimal] = field(default_factory=lambda: {"USD": Decimal("15")})
    wire_business_days: int = 5
    # 信用卡：帳戶沒填 card_fee_rate 時用這個海外手續費
    card_overseas_fee_rate: Decimal = Decimal("0.015")
    card_business_days: int = 1
    # 第三方教育支付平台（模擬報價）：以中價加碼、無手續費
    third_party_provider: str = "第三方支付平台（模擬報價）"
    third_party_markup_rate: Decimal = Decimal("0.004")
    third_party_fee_twd: Decimal = Decimal("0")
    third_party_business_days: int = 2
    is_mock: bool = True

    def wire_fee_twd(self, twd_amount: Decimal) -> Decimal:
        fee = twd_amount * self.wire_fee_rate
        return min(self.wire_fee_max_twd, max(self.wire_fee_min_twd, fee))


DEFAULT_FEES = FeeSchedule()
