"""F5 付款方式比較（純函式）。

台幣總成本 = 外幣經濟價值（既有外幣也以同一個銀行賣出價估值）＋各項費用 − 適用回饋。
另外算「新增台幣支出」：扣掉已分配的既有外幣後，這次實際要拿出多少台幣。

- 不可行的方式保留原因，但不排名（DATA.md）。
- 一律依台幣總成本排名；華南優惠用 offers 參數帶入，和其他方案一起排，不置頂。
- 費率預設值是模擬值，見 fees.py。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any, Mapping, Sequence

from app.modules.funding.allocation import AllocationResult, allocate_funds
from app.modules.funding.money import (
    dec, fmt, latest_send_date, net_amount, round_twd, to_date,
)
from app.modules.optimizer.fees import DEFAULT_FEES, FeeSchedule

ZERO = Decimal("0")


@dataclass
class PaymentOption:
    obligation_id: str
    method: str
    provider: str
    eligible: bool
    reason: str | None = None
    cost_twd: Decimal | None = None
    new_cash_twd: Decimal | None = None
    fee_breakdown: dict[str, Decimal] = field(default_factory=dict)
    arrival_business_days: int | None = None
    latest_send_date: date | None = None
    offer_applied: bool = False
    is_mock: bool = True
    as_of: str | None = None
    revision: int = 1
    rank: int | None = None
    delta_vs_best_twd: Decimal | None = None

    @property
    def id(self) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", self.provider.lower()).strip("-")
        if not slug or slug != self.provider.lower():  # 中文等名稱：加短雜湊避免撞號
            digest = hashlib.sha1(self.provider.encode("utf-8")).hexdigest()[:8]
            slug = f"{slug}-{digest}" if slug else digest
        return f"{self.obligation_id}-{self.method}-{slug}"

    def to_dict(self) -> dict:
        def money(v):
            return None if v is None else fmt(v)
        return {
            "id": self.id, "obligation_id": self.obligation_id, "method": self.method,
            "provider": self.provider, "eligible": self.eligible, "reason": self.reason,
            "cost_twd": money(self.cost_twd), "new_cash_twd": money(self.new_cash_twd),
            "fee_breakdown": {k: fmt(v) for k, v in self.fee_breakdown.items()},
            "arrival_business_days": self.arrival_business_days,
            "latest_send_date": self.latest_send_date.isoformat() if self.latest_send_date else None,
            "offer_applied": self.offer_applied, "is_mock": self.is_mock,
            "as_of": self.as_of, "revision": self.revision,
            "rank": self.rank, "delta_vs_best_twd": money(self.delta_vs_best_twd),
        }


@dataclass
class OptionsResult:
    eligible_options: list[PaymentOption]
    ineligible_options: list[PaymentOption]

    @property
    def best(self) -> PaymentOption | None:
        return self.eligible_options[0] if self.eligible_options else None

    def to_dict(self) -> dict:
        return {"eligible_options": [o.to_dict() for o in self.eligible_options],
                "ineligible_options": [o.to_dict() for o in self.ineligible_options]}


def _allowed(obligation: Mapping[str, Any], method: str) -> bool:
    allowed = obligation.get("allowed_methods")
    return True if not allowed else method in allowed


def _deadline_reason(send_by: date, today: date | None) -> str | None:
    if today is not None and send_by < today:
        return f"已來不及：最晚要在 {send_by.isoformat()} 匯出才能在截止日前到帳"
    return None


def _wire(obligation, amount, fx_used, rate, fees, today, *, provider, revision,
          fx_discount=ZERO, fee_discount=ZERO, offer=False) -> PaymentOption:
    ask = dec(rate["ask"]) - fx_discount
    currency = obligation["currency"]
    send_by = latest_send_date(obligation["due_date"], fees.wire_business_days)
    option = PaymentOption(obligation["id"], "wire", provider, True,
                           arrival_business_days=fees.wire_business_days,
                           latest_send_date=send_by, offer_applied=offer,
                           is_mock=bool(rate.get("is_mock", True)) or fees.is_mock or offer,
                           as_of=rate.get("as_of"), revision=revision)
    if not _allowed(obligation, "wire"):
        option.eligible, option.reason = False, "收款方不接受電匯"
        return option
    if reason := _deadline_reason(send_by, today):
        option.eligible, option.reason = False, reason
        return option
    convert = amount - fx_used
    fx_value = amount * ask
    new_fx = convert * ask
    fee = fees.wire_fee_twd(fx_value) * (1 - fee_discount)
    cable = fees.wire_cable_fee_twd * (1 - fee_discount)
    intermediary = fees.intermediary_fee_fx.get(currency, ZERO) * ask
    option.fee_breakdown = {
        "fx_value_twd": round_twd(fx_value),
        "existing_fx_used": fx_used,
        "wire_fee_twd": round_twd(fee),
        "cable_fee_twd": round_twd(cable),
        "intermediary_fee_twd": round_twd(intermediary),
    }
    fees_twd = fee + cable + intermediary
    option.cost_twd = round_twd(fx_value + fees_twd)
    option.new_cash_twd = round_twd(new_fx + fees_twd)
    return option


def card_label(card: Mapping[str, Any]) -> str:
    """信用卡方案的 provider 名稱（畫面顯示、選定方案對回帳戶都用這個）。"""
    return str(card.get("nickname") or card.get("bank_code") or "信用卡")


def _cards(accounts, connections) -> list[Mapping[str, Any]]:
    inactive = {str(c["id"]) for c in connections if c.get("status") in {"revoked", "expired"}}
    return [a for a in accounts
            if a.get("type") == "credit_card" and a.get("status") not in {"revoked", "expired"}
            and str(a.get("connection_id")) not in inactive]


def _card(obligation, amount, rate, fees, today, accounts, connections, merchant_rate,
          *, revision) -> PaymentOption:
    send_by = latest_send_date(obligation["due_date"], fees.card_business_days)
    base = PaymentOption(obligation["id"], "card", "信用卡", False,
                         arrival_business_days=fees.card_business_days,
                         latest_send_date=send_by, as_of=rate.get("as_of"), revision=revision)
    if not _allowed(obligation, "card"):
        base.reason = "收款方不接受信用卡"
        return base
    if reason := _deadline_reason(send_by, today):
        base.reason = reason
        return base
    cards = _cards(accounts, connections)
    if not cards:
        base.reason = "尚未登錄信用卡"
        return base

    ask = dec(rate["ask"])
    fx_value = amount * ask
    merchant_fee = amount * merchant_rate * ask   # 收款方加收（例：學費刷卡 2.85%）
    charged = fx_value + merchant_fee             # 刷卡金額（台幣）
    best: PaymentOption | None = None
    short_of_limit = False
    for card in cards:
        fee_rate = dec(card["card_fee_rate"]) if card.get("card_fee_rate") not in (None, "") \
            else fees.card_overseas_fee_rate
        reward_rate = dec(card.get("card_reward_rate") or 0)
        overseas_fee = charged * fee_rate
        reward = charged * reward_rate
        total = charged + overseas_fee
        if dec(card.get("available_amount")) < total:
            short_of_limit = True
            continue
        cost = round_twd(total - reward)
        candidate = PaymentOption(
            obligation["id"], "card", card_label(card), True,
            cost_twd=cost, new_cash_twd=round_twd(total),
            fee_breakdown={"fx_value_twd": round_twd(fx_value),
                           "merchant_fee_twd": round_twd(merchant_fee),
                           "card_overseas_fee_twd": round_twd(overseas_fee),
                           "card_reward_twd": -round_twd(reward)},
            arrival_business_days=fees.card_business_days, latest_send_date=send_by,
            as_of=rate.get("as_of"), revision=revision)
        if best is None or candidate.cost_twd < best.cost_twd:
            best = candidate
    if best is None:
        base.reason = "信用卡可用額度不足" if short_of_limit else "沒有可用的信用卡"
        return base
    return best


def _third_party(obligation, amount, rate, fees, today, *, revision) -> PaymentOption:
    send_by = latest_send_date(obligation["due_date"], fees.third_party_business_days)
    option = PaymentOption(obligation["id"], "third_party", fees.third_party_provider, True,
                           arrival_business_days=fees.third_party_business_days,
                           latest_send_date=send_by, as_of=rate.get("as_of"), revision=revision)
    if not _allowed(obligation, "third_party"):
        option.eligible, option.reason = False, "收款方未列出第三方支付"
        return option
    if reason := _deadline_reason(send_by, today):
        option.eligible, option.reason = False, reason
        return option
    mid = (dec(rate["bid"]) + dec(rate["ask"])) / 2
    quoted = mid * (1 + fees.third_party_markup_rate)
    fx_value = amount * quoted
    option.fee_breakdown = {"fx_value_twd": round_twd(fx_value),
                            "platform_fee_twd": round_twd(fees.third_party_fee_twd)}
    option.cost_twd = round_twd(fx_value + fees.third_party_fee_twd)
    option.new_cash_twd = option.cost_twd
    return option


def _ach(obligation, rules, *, revision) -> PaymentOption | None:
    if not _allowed(obligation, "ach") or obligation.get("allowed_methods") is None:
        return None
    eligible = bool(rules.get("ach_eligible", False))
    return PaymentOption(obligation["id"], "ach", "Mock ACH", eligible,
                         reason=None if eligible else "ACH 只限美國銀行帳戶",
                         revision=revision)


def compare_options(
    obligation: Mapping[str, Any],
    accounts: Sequence[Mapping[str, Any]],
    rates: Sequence[Mapping[str, Any]],
    offers: Sequence[Mapping[str, Any]] | None = None,
    *,
    deductions: Sequence[Mapping[str, Any]] = (),
    allocation: AllocationResult | None = None,
    connections: Sequence[Mapping[str, Any]] = (),
    rules: Mapping[str, Any] | None = None,
    fees: FeeSchedule = DEFAULT_FEES,
    wire_fees: Mapping[str, FeeSchedule] | None = None,
    today: Any = None,
    revision: int = 1,
) -> OptionsResult:
    """比較一筆款項的所有付法。

    allocation：整體資金分配結果（allocate_funds），用來知道這筆款項分到多少既有外幣，
    避免同一筆外幣在兩筆款項重複使用；沒給時只對這一筆單獨分配。
    wire_fees：依 rate 的 provider 指定該銀行的電匯收費（bank_rates.wire_fee_schedule）；沒指定的用 fees。
    offers：D 傳入的已驗證優惠，例如
        {"provider": "華南（模擬優惠）", "fx_discount": "0.03", "fee_discount": "0.5",
         "valid_until": "2027-01-31", "base_provider": "HNCB"}
    """
    rules = rules or {}
    today = to_date(today) if today is not None else None
    currency = obligation["currency"]
    amount = net_amount(obligation, deductions)
    if allocation is None:
        allocation = allocate_funds([obligation], accounts, deductions=deductions,
                                    connections=connections, revision=revision)
    fx_used = min(amount, allocation.allocated_for(str(obligation["id"])))
    merchant_rate = dec(obligation.get("card_merchant_fee_rate",
                                       rules.get("card_merchant_fee_rate", "0")))
    if "wire_business_days" in rules:
        fees = replace(fees, wire_business_days=int(rules["wire_business_days"]))

    options: list[PaymentOption] = []
    fx_rates = [r for r in rates if r.get("currency") == currency]
    if not fx_rates:
        options.append(PaymentOption(obligation["id"], "wire", "—", False,
                                     reason=f"沒有 {currency} 匯率", revision=revision))
    for rate in fx_rates:
        provider = str(rate.get("provider", "bank"))
        bank_fees = (wire_fees or {}).get(provider)
        if bank_fees is not None:
            bank_fees = replace(bank_fees, wire_business_days=fees.wire_business_days)
        options.append(_wire(obligation, amount, fx_used, rate, bank_fees or fees, today,
                             provider=provider, revision=revision))
    if fx_rates:
        primary = fx_rates[0]
        options.append(_card(obligation, amount, primary, fees, today, accounts, connections,
                             merchant_rate, revision=revision))
        options.append(_third_party(obligation, amount, primary, fees, today, revision=revision))
        for offer in offers or ():
            if today is not None and offer.get("valid_until") and to_date(offer["valid_until"]) < today:
                continue
            base = next((r for r in fx_rates if r.get("provider") == offer.get("base_provider")),
                        primary)
            options.append(_wire(obligation, amount, fx_used, base, fees, today,
                                 provider=str(offer.get("provider", "offer")), revision=revision,
                                 fx_discount=dec(offer.get("fx_discount") or 0),
                                 fee_discount=dec(offer.get("fee_discount") or 0), offer=True))
    if ach := _ach(obligation, rules, revision=revision):
        options.append(ach)

    eligible = sorted((o for o in options if o.eligible and o.cost_twd is not None),
                      key=lambda o: (o.cost_twd, o.arrival_business_days or 0, o.provider))
    ineligible = [o for o in options if not (o.eligible and o.cost_twd is not None)]
    for o in ineligible:
        if o.eligible:  # 例如 ACH 可用但沒有成本資料
            o.eligible, o.reason = False, o.reason or "缺少成本資料"
    if eligible:
        best_cost = eligible[0].cost_twd
        for i, o in enumerate(eligible, start=1):
            o.rank, o.delta_vs_best_twd = i, o.cost_twd - best_cost
    return OptionsResult(eligible, ineligible)
