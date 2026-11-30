"""B｜F5 付款方式比較。D 的華南報價用同一個 compare_options 帶入 offers，不要複製公式。"""

from app.modules.optimizer.costs import OptionsResult, PaymentOption, compare_options
from app.modules.optimizer.fees import DEFAULT_FEES, FeeSchedule

__all__ = ["compare_options", "OptionsResult", "PaymentOption", "FeeSchedule", "DEFAULT_FEES"]
