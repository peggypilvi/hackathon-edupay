"""B 計算引擎共用的小工具：Decimal 解析、進位、營業日、淨額。

全部是純函式，不碰資料庫、不呼叫外部服務。金額輸入可以是字串、int 或 Decimal（不收 float）。
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Mapping

TWD_STEP = Decimal("1")
FX_STEP = Decimal("0.01")
DEFAULT_WIRE_BUSINESS_DAYS = 5


def dec(value: Any) -> Decimal:
    """把契約中的十進位字串轉成 Decimal；拒絕 float 以免精度錯誤。"""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError(f"金額必須是字串、int 或 Decimal，收到 {type(value).__name__}")
    if value is None or value == "":
        return Decimal("0")
    return Decimal(str(value))


def round_twd(value: Decimal) -> Decimal:
    return value.quantize(TWD_STEP, rounding=ROUND_HALF_UP)


def round_fx(value: Decimal) -> Decimal:
    return value.quantize(FX_STEP, rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    """輸出成契約用的十進位字串，去掉多餘的 0（16330.00 → "16330"）。"""
    normalized = value.normalize()
    text = format(normalized, "f")
    return "0" if text in ("-0", "") else text


def to_date(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def subtract_business_days(day: date, business_days: int) -> date:
    """往前推 N 個營業日。MVP 只排除週六日，不含各國假日與銀行 cut-off（DATA.md）。"""
    current = day
    remaining = business_days
    while remaining > 0:
        current -= timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def latest_send_date(due_date: Any, business_days: int = DEFAULT_WIRE_BUSINESS_DAYS) -> date:
    """最晚匯出日 = 截止日（對方應收日）往前扣到帳營業日。"""
    return subtract_business_days(to_date(due_date), business_days)


def _clamp_day(year: int, month: int, day: int) -> date:
    import calendar
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _shift_month(year: int, month: int, n: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + n
    return total // 12, total % 12 + 1


def card_payment_date(charge_date: Any, statement_day: int | None = None,
                      due_day: int | None = None) -> date:
    """刷卡後實際繳款日。有結帳日／繳款日時依帳單週期算；沒有時假設次月同日繳款。"""
    charge = to_date(charge_date)
    if not statement_day or not due_day:
        y, mth = _shift_month(charge.year, charge.month, 1)
        return _clamp_day(y, mth, charge.day)
    y, mth = charge.year, charge.month
    if charge.day > statement_day:  # 已過本期結帳日，入下一期帳單
        y, mth = _shift_month(y, mth, 1)
    if due_day <= statement_day:  # 繳款日在結帳日之後的下個月
        y, mth = _shift_month(y, mth, 1)
    return _clamp_day(y, mth, due_day)


def effective_deductions(obligation_id: str, deductions: Iterable[Mapping[str, Any]]) -> Decimal:
    """只計已確認的抵扣，每筆（依 id）只算一次。"""
    seen: set[str] = set()
    total = Decimal("0")
    for item in deductions:
        if item.get("obligation_id") != obligation_id:
            continue
        if item.get("effective_status") != "confirmed":
            continue
        key = str(item.get("id", id(item)))
        if key in seen:
            continue
        seen.add(key)
        total += dec(item["amount"])
    return total


def net_amount(obligation: Mapping[str, Any], deductions: Iterable[Mapping[str, Any]] = ()) -> Decimal:
    """淨額 = max(0, gross − 有效抵扣)。若 A 已提供 net_amount 就直接用。"""
    if obligation.get("net_amount") not in (None, ""):
        return dec(obligation["net_amount"])
    gross = dec(obligation["gross_amount"])
    return max(Decimal("0"), gross - effective_deductions(obligation["id"], deductions))
