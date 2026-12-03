"""F6 換匯策略（純函式，不碰 DB、不呼叫外部服務、不用 LLM）。

規則（docs/DATA.md、tasks/C.md）：
- 歷史區間只描述過去的波動，不是預測，也不保證省錢。
- 換匯步驟總量 = 該幣別未備足金額（B 的 gaps）；每一步日期都不晚於「最晚安全換匯日」
  ＝ 最晚匯出日再往前 1 個營業日（只排除週末）。
- 已過安全日、沒有匯率或台幣不足，都要回報 warning，不假裝可以完成。
- 風險偏好只改變「分幾批、什麼時間點」，總額不變：
    conservative 保守：盡早換完大部分，降低等待期間的匯率風險
    balanced     平衡：在剩餘期間平均分三批
    aggressive   積極：分四批、較晚才換最大一批，並附「歷史低檔參考價」可提前執行
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Mapping, Sequence

from app.modules.funding.money import dec, fmt, subtract_business_days, to_date

ZERO = Decimal("0")
FX_STEP = Decimal("0.01")
RATE_STEP = Decimal("0.0001")
SAFE_BUFFER_BUSINESS_DAYS = 1
DEFAULT_RANGE_WINDOW = 60
DISCLAIMER = "歷史區間只描述過去 {n} 個營業日的波動，不是匯率預測，也不保證比較省錢。"


@dataclass(frozen=True)
class Profile:
    label: str
    positions: tuple[Decimal, ...]  # 0 = 今天，1 = 最晚安全換匯日
    weights: tuple[Decimal, ...]
    trigger_percentile: int | None = None


RISK_PROFILES: dict[str, Profile] = {
    "conservative": Profile("保守", (Decimal("0"), Decimal("0.25")), (Decimal("0.6"), Decimal("0.4"))),
    "balanced": Profile("平衡", (Decimal("0"), Decimal("0.5"), Decimal("1")),
                        (Decimal("0.34"), Decimal("0.33"), Decimal("0.33"))),
    "aggressive": Profile("積極", (Decimal("0.25"), Decimal("0.5"), Decimal("0.75"), Decimal("1")),
                          (Decimal("0.2"), Decimal("0.2"), Decimal("0.25"), Decimal("0.35")),
                          trigger_percentile=25),
}
DEFAULT_RISK_PROFILE = "balanced"


class StrategyError(ValueError):
    """輸入不合法（例如未知的風險偏好）。"""


# ------------------------------------------------------------------ 歷史區間

def _sqrt(value: Decimal) -> Decimal:
    return value.sqrt() if value > 0 else ZERO


def _percentile(sorted_values: Sequence[Decimal], pct: int) -> Decimal:
    """nearest-rank 百分位，不內插，結果一定是實際出現過的值。"""
    if not sorted_values:
        raise StrategyError("empty series")
    rank = max(1, -(-pct * len(sorted_values) // 100))  # ceil
    return sorted_values[min(rank, len(sorted_values)) - 1]


def volatility_range(points: Sequence[Mapping[str, Any]], current_ask: Any = None, *,
                     window: int = DEFAULT_RANGE_WINDOW) -> dict:
    """以歷史 ask 計算統計區間。low/high 給 B 的現金流換台幣上下限（含目前報價）。"""
    asks = [dec(p["ask"]) for p in points[-window:]] if window > 0 else [dec(p["ask"]) for p in points]
    current = dec(current_ask) if current_ask not in (None, "") else None
    if not asks:
        if current is None:
            return {"available": False, "window_days": 0, "reason": "沒有歷史匯率，也沒有目前報價。"}
        text = fmt(current)
        return {"available": False, "window_days": 0, "low": text, "high": text, "current_ask": text,
                "reason": "沒有歷史匯率，區間以目前報價代替。"}
    ordered = sorted(asks)
    n = len(asks)
    mean = sum(asks, ZERO) / n
    stdev = _sqrt(sum(((a - mean) ** 2 for a in asks), ZERO) / n)
    p10 = _percentile(ordered, 10)
    p25 = _percentile(ordered, 25)
    p90 = _percentile(ordered, 90)
    low = min(p10, current) if current is not None else p10
    high = max(p90, current) if current is not None else p90
    q = lambda v: fmt(v.quantize(RATE_STEP, rounding=ROUND_HALF_UP))  # noqa: E731
    position = None
    if current is not None and ordered[-1] > ordered[0]:
        position = q((current - ordered[0]) / (ordered[-1] - ordered[0]) * 100)
    return {
        "available": True, "window_days": n,
        "from": str(points[-n]["date"]), "to": str(points[-1]["date"]),
        "mean": q(mean), "stdev": q(stdev), "min": fmt(ordered[0]), "max": fmt(ordered[-1]),
        "p10": fmt(p10), "p25": fmt(p25), "p90": fmt(p90),
        "low": fmt(low), "high": fmt(high),
        "current_ask": fmt(current) if current is not None else None,
        "current_percentile_position": position,
        "disclaimer": DISCLAIMER.format(n=n),
    }


# ------------------------------------------------------------------ 日期

def _business_day_on_or_before(day: date) -> date:
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _business_day_on_or_after(day: date) -> date:
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def safe_conversion_date(latest_send: Any) -> date:
    """最晚安全換匯日：最晚匯出日前 1 個營業日（留時間處理換匯與匯款）。"""
    return subtract_business_days(to_date(latest_send), SAFE_BUFFER_BUSINESS_DAYS)


def _step_dates(start: date, end: date, positions: Sequence[Decimal]) -> list[date]:
    span = (end - start).days
    out = []
    for pos in positions:
        offset = int((Decimal(span) * pos).to_integral_value(rounding=ROUND_DOWN))
        day = _business_day_on_or_before(start + timedelta(days=offset))
        out.append(max(day, start))
    return out


def _split(total: Decimal, weights: Sequence[Decimal]) -> list[Decimal]:
    """依權重拆金額，前面各批無條件捨去到 0.01，最後一批補差額，總和一定等於 total。"""
    parts = [(total * w).quantize(FX_STEP, rounding=ROUND_DOWN) for w in weights[:-1]]
    parts.append(total - sum(parts, ZERO))
    return parts


# ------------------------------------------------------------------ 計畫

def _obligation_steps(obligation: Mapping[str, Any], amount: Decimal, profile: Profile, today: date,
                      latest_send: date, trigger_ask: Decimal | None,
                      warnings: list[dict]) -> list[dict]:
    safe = safe_conversion_date(latest_send)
    start = _business_day_on_or_after(today)
    name = obligation.get("name") or obligation["id"]
    if safe < start:
        warnings.append({
            "code": "DEADLINE_AT_RISK", "obligation_id": obligation["id"],
            "message": f"{name} 已超過最晚安全換匯日 {safe.isoformat()}，請立即處理並確認對方能否延後收款。",
        })
        return [{"date": start.isoformat(), "amount": amount, "reason": name,
                 "obligation_id": obligation["id"], "latest_safe_date": safe.isoformat(),
                 "trigger_ask": None, "urgent": True}]

    merged: dict[date, Decimal] = {}
    for day, part in zip(_step_dates(start, safe, profile.positions), _split(amount, profile.weights)):
        merged[day] = merged.get(day, ZERO) + part  # 期間太短時同一天的批次合併
    steps = []
    last_day = max(merged)
    for day in sorted(merged):
        if merged[day] <= 0:
            continue
        steps.append({
            "date": day.isoformat(), "amount": merged[day], "reason": name,
            "obligation_id": obligation["id"], "latest_safe_date": safe.isoformat(),
            # 只在不是最後一批時提供參考價：最後一批無論匯率如何都要在安全日前完成
            "trigger_ask": fmt(trigger_ask) if trigger_ask is not None and day != last_day else None,
            "urgent": False,
        })
    return steps


def build_fx_plan(snapshot: Mapping[str, Any], risk_profile: str = DEFAULT_RISK_PROFILE) -> list[dict]:
    """Service contract：C build_fx_plan(snapshot, risk_profile)。

    snapshot：
      obligations   A 的款項（id, name, currency, due_date, latest_send_date?）
      gaps          B allocate_funds 的 gaps（obligation_id, currency, amount）＝ 待換外幣
      rates         get_rates 的報價（currency, bid, ask, provider, as_of, is_mock）
      ranges        {currency: volatility_range(...)}（可省略）
      send_dates    {obligation_id: "YYYY-MM-DD"}：B 選定方案的最晚匯出日（優先使用）
      exchange_banks {obligation_id: {needs_fx, bank_id, bank_name, source, bank_ask, adjust}}：
                    B exchange_bank 的結果（可省略）。needs_fx=False 的款項不排批次；
                    有 bank_name 的批次標示換匯銀行，台幣估算加上 adjust（該行賣出價 − 基準）。
      today, revision
    回傳每個幣別一份計畫；金額為字串。台幣是否足夠由呼叫端用 B 的現金流另行檢查。
    """
    if risk_profile not in RISK_PROFILES:
        raise StrategyError(f"unknown risk_profile: {risk_profile}")
    profile = RISK_PROFILES[risk_profile]
    today = to_date(snapshot.get("today") or date.today())
    revision = int(snapshot.get("revision", 1))
    obligations = {str(o["id"]): o for o in snapshot.get("obligations", [])}
    rates = {r["currency"]: r for r in snapshot.get("rates", [])}
    ranges = snapshot.get("ranges") or {}
    send_dates = snapshot.get("send_dates") or {}
    banks = snapshot.get("exchange_banks") or {}
    skipped: list[dict] = []

    gaps_by_currency: dict[str, list[tuple[Mapping[str, Any], Decimal]]] = {}
    for gap in snapshot.get("gaps", []):
        amount = dec(gap["amount"])
        if amount <= 0 or gap["currency"] == "TWD":
            continue
        obligation = obligations.get(str(gap["obligation_id"]),
                                     {"id": str(gap["obligation_id"]), "currency": gap["currency"]})
        bank = banks.get(str(gap["obligation_id"])) or {}
        if bank.get("needs_fx") is False:  # 刷卡／第三方支付以清算日匯率計價，不必事先換匯
            skipped.append({"obligation_id": str(obligation["id"]), "name": obligation.get("name"),
                            "currency": gap["currency"], "amount": fmt(amount),
                            "method": bank.get("method"), "reason": bank.get("reason")})
            continue
        gaps_by_currency.setdefault(gap["currency"], []).append((obligation, amount))

    plans = []
    for currency in sorted(gaps_by_currency):
        rate = rates.get(currency)
        rng = ranges.get(currency) or {}
        warnings: list[dict] = []
        trigger = None
        if profile.trigger_percentile and rng.get("available"):
            trigger = dec(rng[f"p{profile.trigger_percentile}"])
        steps: list[dict] = []
        for obligation, amount in gaps_by_currency[currency]:
            send = send_dates.get(str(obligation["id"])) or obligation.get("latest_send_date")
            if not send:
                send = subtract_business_days(to_date(obligation["due_date"]), 5)
            steps += _obligation_steps(obligation, amount, profile, today, to_date(send), trigger, warnings)
        steps.sort(key=lambda s: (s["date"], s["obligation_id"]))

        low = dec(rng["low"]) if rng.get("low") else (dec(rate["ask"]) if rate else None)
        high = dec(rng["high"]) if rng.get("high") else (dec(rate["ask"]) if rate else None)
        for step in steps:
            bank = banks.get(str(step["obligation_id"])) or {}
            adjust = dec(bank["adjust"]) if bank.get("adjust") else ZERO
            step["bank_id"] = bank.get("bank_id")
            step["bank_name"] = bank.get("bank_name")
            step["bank_source"] = bank.get("source") if bank.get("bank_name") else None
            step["twd_low"] = fmt((step["amount"] * (low + adjust)).quantize(Decimal("1"), ROUND_HALF_UP)) if low else None
            step["twd_high"] = fmt((step["amount"] * (high + adjust)).quantize(Decimal("1"), ROUND_HALF_UP)) if high else None
            step["amount"] = fmt(step["amount"])
        if rate is None:
            warnings.append({"code": "NO_RATE", "message": f"目前沒有 {currency} 匯率，無法估算台幣金額。"})
        for item in skipped:
            if item["currency"] == currency:
                warnings.append({"code": "NO_FX_NEEDED", "obligation_id": item["obligation_id"],
                                 "message": f"{item['name'] or item['obligation_id']} 選擇刷卡或第三方支付，"
                                            "以清算日匯率計價，不排換匯批次。"})
        required = sum((a for _, a in gaps_by_currency[currency]), ZERO)
        plans.append({
            "currency": currency, "required_amount": fmt(required), "steps": steps,
            "risk_profile": risk_profile, "risk_label": profile.label, "revision": revision,
            "as_of": rate["as_of"] if rate else None,
            "rate": rate, "range": rng, "warnings": warnings,
            "twd_estimate_low": _sum_text(s["twd_low"] for s in steps),
            "twd_estimate_high": _sum_text(s["twd_high"] for s in steps),
        })
    return plans


def _sum_text(values: Iterable[str | None]) -> str | None:
    items = list(values)
    if not items or any(v is None for v in items):
        return None
    return fmt(sum((dec(v) for v in items), ZERO))


def fx_steps_for_cashflow(plans: Iterable[Mapping[str, Any]]) -> list[dict]:
    """轉成 B calculate_cashflow 的 fx_steps 格式：[{date, currency, amount}]。"""
    return [{"date": s["date"], "currency": p["currency"], "amount": s["amount"],
             "obligation_id": s.get("obligation_id")}
            for p in plans for s in p["steps"]]


def triggered_steps(plans: Iterable[Mapping[str, Any]], rates: Iterable[Mapping[str, Any]]) -> list[dict]:
    """目前 ask 已低於參考價的步驟（可考慮提前執行；只是提示，不會自動下單）。"""
    asks = {r["currency"]: dec(r["ask"]) for r in rates}
    hits = []
    for plan in plans:
        ask = asks.get(plan["currency"])
        if ask is None:
            continue
        for step in plan["steps"]:
            if step.get("trigger_ask") and ask <= dec(step["trigger_ask"]):
                hits.append({"currency": plan["currency"], "ask": fmt(ask), **step})
    return hits
