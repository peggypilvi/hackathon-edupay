"""F5 付款方式比較（純函式）。

台幣總成本 = 動用的既有外幣價值＋新換外幣的台幣＋各項費用 − 適用回饋。
另外算「新增台幣支出」：扣掉已分配的既有外幣後，這次實際要拿出多少台幣。

- 既有外幣（existing_fx）：所有方案用同一個價值估算，不會因為選哪家銀行電匯而變貴。
  之後還需要這個幣別（待付總額＞持有）就用「重新買回的成本」（最低銀行賣出價）；用不完就用「賣回台幣
  能拿到的錢」（最高銀行買入價）。當初買入的平均成本是沉沒成本，只顯示匯差、不影響排名。
- 信用卡以國際組織清算日匯率計價；比較時用各銀行牌告中價估算（card_rate），並檢查卡片是否開啟國外交易、
  回饋是否適用線上／海外、活動是否到期。
- 尚未到期的外幣定存不算可用；另外列出「提前解約」的估計利息損失供參考（locked_fx）。
- 只比較使用者有帳戶的銀行（華南例外：合作銀行，沒有帳戶也列出並標「需先開戶」）。
- 錢放在哪：電匯要從該行帳戶扣台幣。該行台幣不夠就加計跨行轉入手續費，並提醒非約定轉帳上限。
  既有外幣只在從持有它的那家銀行匯出時使用；外幣跨行轉帳實務上麻煩，不考慮，其他銀行的方案全額換匯。
- 機會成本：信用卡到繳款日才扣款，這段期間台幣留在活存的利息算進成本（負值）；電匯提醒最晚匯出日；
  既有外幣另算「留著外幣多領的利息」對比「多付的買賣價差」（只供參考）。

- 不可行的方式保留原因，但不排名（DATA.md）。
- 一律依台幣總成本排名；華南優惠用 offers 參數帶入，和其他方案一起排，不置頂。
- 費率預設值是模擬值，見 fees.py。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Mapping, Sequence

from app.modules.funding.allocation import AllocationResult, allocate_funds, matures_after
from app.modules.funding.money import (
    dec, fmt, latest_send_date, net_amount, round_twd, to_date,
)
from app.modules.optimizer.fees import DEFAULT_FEES, FeeSchedule

ZERO = Decimal("0")
INTERBANK_TRANSFER_FEE = Decimal("15")   # 網銀跨行轉帳一般手續費（不少數位帳戶有免費次數）
NON_DESIGNATED_LIMIT = Decimal("50000")  # 非約定轉帳每筆上限（每日 10 萬、每月 20 萬）
CARD_POSTING_DAYS = 2                    # 刷卡到入帳（清算）通常 1–3 天
PARTNER_BANK_ID = "hncb"                 # 華南：沒有帳戶也列入比較（開戶即可用）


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
    notes: list[str] = field(default_factory=list)
    rate_source: str | None = None
    needs_new_account: bool = False
    bank_id: str | None = None  # 電匯從哪家銀行換匯、匯出（C 的換匯批次也在這家）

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
            "notes": list(self.notes), "rate_source": self.rate_source,
            "needs_new_account": self.needs_new_account, "bank_id": self.bank_id,
        }


@dataclass
class OptionsResult:
    eligible_options: list[PaymentOption]
    ineligible_options: list[PaymentOption]
    existing_fx: dict | None = None
    locked_fx: list[dict] = field(default_factory=list)

    @property
    def best(self) -> PaymentOption | None:
        return self.eligible_options[0] if self.eligible_options else None

    def to_dict(self) -> dict:
        return {"eligible_options": [o.to_dict() for o in self.eligible_options],
                "ineligible_options": [o.to_dict() for o in self.ineligible_options],
                "existing_fx": self.existing_fx, "locked_fx": self.locked_fx}


def _allowed(obligation: Mapping[str, Any], method: str) -> bool:
    allowed = obligation.get("allowed_methods")
    return True if not allowed else method in allowed


def _deadline_reason(send_by: date, today: date | None) -> str | None:
    if today is not None and send_by < today:
        return f"已來不及：最晚要在 {send_by.isoformat()} 匯出才能在截止日前到帳"
    return None


def _wire(obligation, amount, fx_used, rate, fees, today, *, provider, revision,
          fx_discount=ZERO, fee_discount=ZERO, offer=False, existing_rate=None,
          profile=None, bank_id=None, bank_name=None, fx_elsewhere=ZERO,
          pay_by: date | None = None) -> PaymentOption:
    """pay_by：優惠期限。比最晚匯出日早時要提早付款，少領的利息算進成本（比較基準是最晚匯出日）。"""
    ask = dec(rate["ask"]) - fx_discount
    currency = obligation["currency"]
    basis = latest_send_date(obligation["due_date"], fees.wire_business_days)
    send_by = min(basis, pay_by) if pay_by is not None else basis
    option = PaymentOption(obligation["id"], "wire", provider, True,
                           arrival_business_days=fees.wire_business_days,
                           latest_send_date=send_by, offer_applied=offer,
                           is_mock=bool(rate.get("is_mock", True)) or fees.is_mock or offer,
                           as_of=rate.get("as_of"), revision=revision,
                           rate_source=rate.get("source"), bank_id=bank_id)
    if not _allowed(obligation, "wire"):
        option.eligible, option.reason = False, "收款方不接受電匯"
        return option
    if reason := _deadline_reason(send_by, today):
        option.eligible, option.reason = False, reason
        return option
    convert = amount - fx_used
    new_fx = convert * ask
    # 既有外幣用統一價值；沒給時沿用舊算法（同一家銀行賣出價）
    fx_value = (fx_used * existing_rate if existing_rate is not None else fx_used * ask) + new_fx
    fee = fees.wire_fee_twd(fx_value) * (1 - fee_discount)
    cable = fees.wire_cable_fee_twd * (1 - fee_discount)
    intermediary = fees.intermediary_fee_fx.get(currency, ZERO) * ask
    option.fee_breakdown = {
        "fx_value_twd": round_twd(fx_value),
        "existing_fx_used": fx_used,
        "existing_fx_value_twd": round_twd(fx_value - new_fx),
        "converted_twd": round_twd(new_fx),
        "wire_fee_twd": round_twd(fee),
        "cable_fee_twd": round_twd(cable),
        "intermediary_fee_twd": round_twd(intermediary),
    }
    fees_twd = fee + cable + intermediary
    if profile is not None and bank_id:
        fees_twd += _wire_funding(option, profile, bank_id, bank_name or provider,
                                  new_fx + fees_twd, fx_used, currency, send_by, today, fx_elsewhere)
    early = _early_interest(basis, send_by, new_fx + fees_twd, fx_value - new_fx, profile)
    if early > 0:
        option.fee_breakdown["early_payment_interest_twd"] = round_twd(early)
        option.notes.append(f"優惠要在 {send_by.isoformat()} 前匯出，比最晚匯出日早 {(basis - send_by).days} 天，"
                            f"少領約 TWD {_twd(early)} 利息（已算進成本）。")
    option.cost_twd = round_twd(fx_value + fees_twd + early)
    option.new_cash_twd = round_twd(new_fx + fees_twd)
    return option


def _early_interest(basis: date, pay_on: date, twd_out: Decimal, fx_value: Decimal, profile) -> Decimal:
    """比基準日早付款少領的利息：台幣按台幣活存利率、動用的既有外幣按外幣活存利率。"""
    days = (basis - pay_on).days
    if days <= 0 or not profile:
        return ZERO
    twd_rate, fx_rate = profile.get("twd_rate") or ZERO, profile.get("fx_rate") or ZERO
    return (twd_out * twd_rate + fx_value * fx_rate) * days / 365


def _twd(value: Decimal) -> str:
    """畫面說明用的台幣金額：四捨五入到元、加千分位。"""
    return f"{int(round_twd(value)):,}"


def _amount(value: Decimal) -> str:
    """畫面說明用的外幣金額：加千分位，小數有才顯示。"""
    return f"{value.normalize():,f}"



def _funding_profile(accounts: Sequence[Mapping[str, Any]], currency: str,
                     usable_by: date | None = None) -> dict:
    """錢放在哪家銀行、活存利率（加權平均；沒填利率的帳戶不列入平均）。

    外幣定存（savings）在 usable_by（最晚匯出日）前到期才算該行可用的外幣，與資金分配的規則一致；
    之後才到期的列在 locked_fx，不算進方案。
    """
    twd_by_bank: dict[str, Decimal] = {}
    fx_by_bank: dict[str, Decimal] = {}
    banks: set[str] = set()
    rates = {"TWD": [ZERO, ZERO], currency: [ZERO, ZERO]}
    for a in accounts:
        if a.get("status") not in (None, "active"):
            continue
        bank = a.get("bank_id")
        if bank:
            banks.add(bank)
        free = dec(a.get("available_amount") or a.get("balance")) - dec(a.get("reserved_amount") or 0)
        if a.get("type") == "deposit" and a.get("currency") == "TWD":
            if bank:
                twd_by_bank[bank] = twd_by_bank.get(bank, ZERO) + max(free, ZERO)
        elif (a.get("currency") == currency and currency != "TWD"
              and (a.get("type") in ("deposit", "fx_deposit")
                   or (a.get("type") == "savings" and usable_by is not None
                       and not matures_after(a, usable_by)))):
            if bank:
                fx_by_bank[bank] = fx_by_bank.get(bank, ZERO) + max(free, ZERO)
        else:
            continue
        if a.get("interest_rate") not in (None, ""):
            bucket = rates[a["currency"]]
            bucket[0] += max(free, ZERO) * dec(a["interest_rate"])
            bucket[1] += max(free, ZERO)

    def avg(key):
        total, weight = rates[key]
        return (total / weight) if weight > 0 else None
    return {"twd_by_bank": twd_by_bank, "fx_by_bank": fx_by_bank, "banks": banks,
            "twd_total": sum(twd_by_bank.values(), ZERO),
            "twd_rate": avg("TWD"), "fx_rate": avg(currency)}


def _bank_name(bank_id: str) -> str:
    from app.modules.optimizer import bank_rates
    info = bank_rates.bank(bank_id) or {}
    return info.get("short_name") or bank_id


def _wire_funding(option, profile, bank_id, bank_name, need_twd, fx_used, currency, send_by, today,
                  fx_elsewhere=ZERO) -> Decimal:
    """電匯要從該行帳戶扣款：台幣夠不夠、要不要先轉帳或開戶；回傳要加計的費用。"""
    extra = ZERO
    here = profile["twd_by_bank"].get(bank_id, ZERO)
    if bank_id not in profile["banks"]:
        option.needs_new_account = True
        option.notes.append(f"還沒有{bank_name}帳戶，要先線上開戶（預留幾個工作日）。")
    if need_twd > 0 and here >= need_twd:
        option.notes.append(f"{bank_name}台幣足夠，直接扣款。")
    elif need_twd > 0:
        shortfall = need_twd - here
        if profile["twd_total"] - here > 0:
            extra = INTERBANK_TRANSFER_FEE
            option.fee_breakdown["transfer_in_twd"] = extra
        if extra:
            text = f"需先從其他銀行轉入約 TWD {_twd(shortfall)} 到{bank_name}（跨行轉帳約 NT$15）。"
            if shortfall > NON_DESIGNATED_LIMIT:
                text += "超過 5 萬要先設定約定轉帳。"
        else:
            text = f"{bank_name}台幣還差約 TWD {_twd(shortfall)}，付款前要先存入。"
        option.notes.append(text)
    if fx_elsewhere > 0:
        where = "已先留給其他款項" if profile["fx_by_bank"].get(bank_id, ZERO) > 0 else "在其他銀行"
        option.notes.append(f"既有 {currency} {_amount(fx_elsewhere)} {where}，這筆全部用台幣換匯。")
    return extra


def _card_debit_date(card: Mapping[str, Any], today: date) -> date | None:
    """今天刷卡，實際從帳戶扣款（繳款截止）的日期；沒填結帳日／繳款日回 None。"""
    statement_day, due_day = card.get("statement_day"), card.get("payment_due_day")
    if not statement_day or not due_day:
        return None

    def on_day(year, month, day):
        import calendar
        return date(year, month, min(int(day), calendar.monthrange(year, month)[1]))

    posted = today + timedelta(days=CARD_POSTING_DAYS)
    statement = on_day(posted.year, posted.month, statement_day)
    if statement < posted:
        y, m = (posted.year + 1, 1) if posted.month == 12 else (posted.year, posted.month + 1)
        statement = on_day(y, m, statement_day)
    due = on_day(statement.year, statement.month, due_day)
    if due <= statement:
        y, m = (statement.year + 1, 1) if statement.month == 12 else (statement.year, statement.month + 1)
        due = on_day(y, m, due_day)
    return due


def card_label(card: Mapping[str, Any]) -> str:
    """信用卡方案的 provider 名稱（畫面顯示、選定方案對回帳戶都用這個）。"""
    return str(card.get("nickname") or card.get("bank_code") or "信用卡")


def _cards(accounts, connections) -> list[Mapping[str, Any]]:
    inactive = {str(c["id"]) for c in connections if c.get("status") in {"revoked", "expired"}}
    return [a for a in accounts
            if a.get("type") == "credit_card" and a.get("status") not in {"revoked", "expired"}
            and str(a.get("connection_id")) not in inactive]


CARD_RATE_NOTE = "匯率以 Visa／Mastercard 清算日為準（這裡用銀行中價估算），只能在刷卡那天一次鎖定，不能分批換；請選外幣計價。"


def _card(obligation, amount, rate, fees, today, accounts, connections, merchant_rate,
          *, revision, card_products=None, profile=None, pay_on: date | None = None) -> PaymentOption:
    """pay_on：比較基準日（電匯最晚匯出日）。假設同一天刷卡，卡費晚繳的利息算到這天之後。"""
    send_by = latest_send_date(obligation["due_date"], fees.card_business_days)
    base = PaymentOption(obligation["id"], "card", "信用卡", False,
                         arrival_business_days=fees.card_business_days,
                         latest_send_date=send_by, as_of=rate.get("as_of"), revision=revision,
                         rate_source=rate.get("source"))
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
    online = obligation.get("payment_channel", "online") != "in_person"  # 學費多半線上繳
    best: PaymentOption | None = None
    short_of_limit = disabled = False
    for card in cards:
        if card.get("foreign_txn_enabled") is False:
            disabled = True
            continue
        product = (card_products or {}).get(card.get("card_product_id") or "")
        notes = [CARD_RATE_NOTE]
        fee_rate = dec(card["card_fee_rate"]) if card.get("card_fee_rate") not in (None, "") \
            else fees.card_overseas_fee_rate
        reward_rate = dec(card.get("card_reward_rate") or 0)
        if product and online and product.get("online_overseas_reward") is False and reward_rate:
            notes.append(f"{product['name']}海外回饋只限實體商店，線上繳費沒有回饋。")
            reward_rate = ZERO
        swipe_day = pay_on or today
        if product and product.get("valid_until") and swipe_day is not None \
                and to_date(product["valid_until"]) < swipe_day:
            if reward_rate:
                notes.append(f"回饋活動到 {product['valid_until']}，{swipe_day.isoformat()} 刷卡已沒有回饋。")
            reward_rate = ZERO
        elif product and product.get("valid_until"):
            notes.append(f"回饋活動到 {product['valid_until']}。")
        if card.get("foreign_txn_enabled") is None:
            notes.append("請確認已開啟國外交易（部分銀行預設關閉）。")
        overseas_fee = charged * fee_rate
        reward = charged * reward_rate
        total = charged + overseas_fee
        if dec(card.get("available_amount")) < total:
            short_of_limit = True
            continue
        breakdown = {"fx_value_twd": round_twd(fx_value),
                     "merchant_fee_twd": round_twd(merchant_fee),
                     "card_overseas_fee_twd": round_twd(overseas_fee),
                     "card_reward_twd": -round_twd(reward)}
        float_interest = ZERO
        swipe = pay_on or today
        debit = _card_debit_date(card, swipe) if swipe is not None else None
        if debit is not None and profile and profile.get("twd_rate"):
            days = (debit - swipe).days
            float_interest = total * profile["twd_rate"] * days / 365
            breakdown["float_interest_twd"] = -round_twd(float_interest)
            notes.append(f"{swipe.isoformat()} 刷卡、卡費 {debit.isoformat()} 才用台幣繳，"
                         f"台幣多放約 TWD {_twd(float_interest)} 利息（已算進成本）。")
        cost = round_twd(total - reward - float_interest)
        candidate = PaymentOption(
            obligation["id"], "card", card_label(card), True,
            cost_twd=cost, new_cash_twd=round_twd(total),
            fee_breakdown=breakdown,
            arrival_business_days=fees.card_business_days, latest_send_date=send_by,
            as_of=rate.get("as_of"), revision=revision, is_mock=bool(rate.get("is_mock", True)),
            notes=notes, rate_source=rate.get("source"))
        if best is None or candidate.cost_twd < best.cost_twd:
            best = candidate
    if best is None:
        base.reason = ("信用卡可用額度不足" if short_of_limit
                       else "信用卡未開啟國外交易" if disabled else "沒有可用的信用卡")
        return base
    return best


def _third_party(obligation, amount, rate, fees, today, *, revision) -> PaymentOption:
    send_by = latest_send_date(obligation["due_date"], fees.third_party_business_days)
    option = PaymentOption(obligation["id"], "third_party", fees.third_party_provider, True,
                           arrival_business_days=fees.third_party_business_days,
                           latest_send_date=send_by, as_of=rate.get("as_of"), revision=revision,
                           rate_source=rate.get("source"))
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
    existing_fx: Mapping[str, Any] | None = None,
    card_rate: Mapping[str, Any] | None = None,
    card_products: Mapping[str, Mapping[str, Any]] | None = None,
) -> OptionsResult:
    """比較一筆款項的所有付法。

    allocation：整體資金分配結果（allocate_funds），用來知道這筆款項分到多少既有外幣，
    避免同一筆外幣在兩筆款項重複使用；沒給時只對這一筆單獨分配。
    wire_fees：依 rate 的 provider 指定該銀行的電匯收費（bank_rates.wire_fee_schedule）；沒指定的用 fees。
    existing_fx：既有外幣的統一估值 {"rate", "basis": "replacement"|"sell_back", "source"}（見模組說明）。
    card_rate：信用卡與第三方支付用的估算匯率 {"mid", "source", "as_of", "is_mock"}；沒給就用第一筆報價。
    card_products：參考卡片資料（id → 卡片），用來判斷回饋是否適用線上、活動期限。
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
    usable_by = latest_send_date(obligation["due_date"],
                                 int(rules.get("wire_business_days", fees.wire_business_days)))
    profile = _funding_profile(accounts, currency, usable_by)
    bank_of = {str(a["id"]): a.get("bank_id") for a in accounts}
    taken_by_others: dict[str | None, Decimal] = {}
    for item in allocation.allocations:
        if str(item.obligation_id) != str(obligation["id"]):
            key = bank_of.get(str(item.account_id))
            taken_by_others[key] = taken_by_others.get(key, ZERO) + item.amount

    def fx_for(bank_id):
        """從這家銀行匯出能用的既有外幣：同一家銀行的外幣（扣掉已分給其他款項的），上限是這筆分到的額度。

        沒有銀行代號的報價（示範匯率）沿用整體分配。"""
        if not bank_id:
            return fx_used, ZERO
        free = profile["fx_by_bank"].get(bank_id, ZERO) - taken_by_others.get(bank_id, ZERO)
        here = min(fx_used, max(free, ZERO))
        return here, fx_used - here

    def has_account(bank_id):
        return not bank_id or bank_id == PARTNER_BANK_ID or bank_id in profile["banks"]
    existing_rate = dec(existing_fx["rate"]) if existing_fx and existing_fx.get("rate") else None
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
        if not has_account(rate.get("bank_id")):
            continue  # 只在使用者有帳戶的銀行之間比較
        provider = str(rate.get("provider", "bank"))
        bank_fees = (wire_fees or {}).get(provider)
        if bank_fees is not None:
            bank_fees = replace(bank_fees, wire_business_days=fees.wire_business_days)
        fx_here, fx_elsewhere = fx_for(rate.get("bank_id"))
        options.append(_wire(obligation, amount, fx_here, rate, bank_fees or fees, today,
                             provider=provider, revision=revision, existing_rate=existing_rate,
                             profile=profile, bank_id=rate.get("bank_id"), fx_elsewhere=fx_elsewhere))
    if fx_rates:
        primary = fx_rates[0]
        if card_rate and card_rate.get("mid"):
            primary = {"currency": currency, "bid": card_rate["mid"], "ask": card_rate["mid"],
                       "as_of": card_rate.get("as_of"), "source": card_rate.get("source"),
                       "is_mock": card_rate.get("is_mock", False)}
        pay_on = max(usable_by, today) if today is not None else usable_by
        options.append(_card(obligation, amount, primary, fees, today, accounts, connections,
                             merchant_rate, revision=revision, card_products=card_products,
                             profile=profile, pay_on=pay_on))
        options.append(_third_party(obligation, amount, primary, fees, today, revision=revision))
        for offer in offers or ():
            if today is not None and offer.get("valid_until") and to_date(offer["valid_until"]) < today:
                continue
            base = next((r for r in fx_rates if r.get("provider") == offer.get("base_provider")),
                        primary)
            fx_here, fx_elsewhere = fx_for(base.get("bank_id"))
            options.append(_wire(obligation, amount, fx_here, base, fees, today,
                                 provider=str(offer.get("provider", "offer")), revision=revision,
                                 fx_discount=dec(offer.get("fx_discount") or 0),
                                 fee_discount=dec(offer.get("fee_discount") or 0), offer=True,
                                 existing_rate=existing_rate, profile=profile,
                                 bank_id=base.get("bank_id"), bank_name=base.get("provider"),
                                 fx_elsewhere=fx_elsewhere,
                                 pay_by=to_date(offer["valid_until"]) if offer.get("valid_until") else None))
    skipped = [r for r in fx_rates if not has_account(r.get("bank_id"))]
    if fx_rates and len(skipped) == len(fx_rates):
        options.append(PaymentOption(obligation["id"], "wire", "電匯", False, revision=revision,
                                     reason="你在有官網牌告的銀行都沒有帳戶；可在資金頁新增帳戶並選擇銀行"))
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
    return OptionsResult(eligible, ineligible,
                         existing_fx=_existing_fx_summary(obligation, fx_used, allocation, accounts,
                                                          existing_fx, existing_rate, profile),
                         locked_fx=_locked_fx(obligation, accounts, today, existing_rate,
                                              spread=_avg_spread(rates, currency), twd_rate=profile["twd_rate"]))


def _existing_fx_summary(obligation, fx_used, allocation, accounts, existing_fx, rate,
                         profile=None) -> dict | None:
    """這筆款項會動用哪些既有外幣、怎麼估值，以及相對平均成本的匯差（只供參考，不影響排名）。"""
    if fx_used <= 0:
        return None
    by_id = {str(a["id"]): a for a in accounts}
    sources, cost_known, cost_twd = [], ZERO, ZERO
    for item in allocation.allocations:
        if str(item.obligation_id) != str(obligation["id"]):
            continue
        account = by_id.get(str(item.account_id), {})
        avg = dec(account["avg_cost_rate"]) if account.get("avg_cost_rate") else None
        sources.append({"account_id": str(item.account_id),
                        "name": account.get("nickname") or account.get("bank_code"),
                        "amount": fmt(item.amount), "avg_cost_rate": fmt(avg) if avg else None})
        if avg:
            cost_known += item.amount
            cost_twd += item.amount * avg
    summary = {"currency": obligation["currency"], "amount": fmt(fx_used), "sources": sources,
               "value_rate": fmt(rate) if rate is not None else None,
               "basis": (existing_fx or {}).get("basis"), "basis_source": (existing_fx or {}).get("source"),
               "avg_cost_rate": None, "gain_vs_cost_twd": None}
    if cost_known > 0:
        avg_rate = cost_twd / cost_known
        summary["avg_cost_rate"] = fmt(avg_rate.quantize(Decimal("0.0001")))
        if rate is not None:
            summary["gain_vs_cost_twd"] = fmt(round_twd((rate - avg_rate) * cost_known))
    summary["hold_vs_spend"] = _hold_vs_spend(fx_used, existing_fx, profile)
    return summary


def _hold_vs_spend(fx_used, existing_fx, profile) -> dict | None:
    """機會成本：改用台幣付、把外幣留著生息，每年多領多少利息，對比多付的買賣價差（只供參考）。

    改用台幣付要用賣出價多買一次外幣；留下的外幣將來用不到時只能以買入價賣回，差價就是換的成本。
    """
    if not profile or not existing_fx or not existing_fx.get("spread"):
        return None
    fx_rate, twd_rate = profile.get("fx_rate"), profile.get("twd_rate")
    if fx_rate is None or twd_rate is None:
        return None
    value = dec(existing_fx["rate"])
    annual = fx_used * value * (fx_rate - twd_rate)
    spread = fx_used * dec(existing_fx["spread"])
    out = {"fx_interest_rate": fmt(fx_rate.quantize(Decimal("0.0001"))),
           "twd_interest_rate": fmt(twd_rate.quantize(Decimal("0.0001"))),
           "annual_extra_interest_twd": fmt(round_twd(annual)),
           "spread_cost_twd": fmt(round_twd(spread)), "breakeven_months": None}
    if annual > 0:
        months = (spread / (annual / 12)).quantize(Decimal("0.1"))
        out["breakeven_months"] = fmt(months)
        out["verdict"] = (f"若改用台幣付、留著外幣：每年多領約 TWD {_twd(annual)} 利息，但多付價差約 TWD {_twd(spread)}，"
                          f"約 {fmt(months)} 個月才回本。近期還會用到外幣就直接用掉。")
    else:
        out["verdict"] = "外幣利率沒有比台幣高，直接用掉已有外幣較划算。"
    return out


def _avg_spread(rates: Sequence[Mapping[str, Any]], currency: str) -> Decimal | None:
    """各報價的買賣價差平均（買外幣再賣回台幣要付的價差，每 1 單位外幣）。"""
    spreads = [dec(r["ask"]) - dec(r["bid"]) for r in rates
               if r.get("currency") == currency and r.get("bid") and r.get("ask")]
    return sum(spreads, ZERO) / len(spreads) if spreads else None


def _locked_fx(obligation, accounts, today, rate, *, spread: Decimal | None = None,
               twd_rate: Decimal | None = None) -> list[dict]:
    """同幣別、付款前還沒到期的外幣定存：提前解約來付，還是留著、另外用台幣買外幣付？（估算，以銀行規定為準）

    多數銀行規定：存滿一個月以上中途解約，按實際存期的利率八折計息；未滿一個月不計息。
    - 解約的代價：已累積利息被打折的部分（penalty）＋到期前本來還會賺的外幣利息（forgone）。
    - 留著的代價：這次要用的外幣改用台幣買，台幣到定存到期前少賺的活存利息；
      定存到期後多出來的外幣若換回台幣，還要付一次買賣價差（假設之後用不到這筆外幣）。
    兩者比較，`verdict` 給出哪個比較省；排名本身不含解約方案。
    """
    if today is None:
        return []
    send_by = latest_send_date(obligation["due_date"], 5)
    need = dec(obligation.get("gross_amount") or 0)
    out = []
    for a in accounts:
        if a.get("type") != "savings" or a.get("currency") != obligation["currency"] or a.get("status") not in (None, "active"):
            continue
        maturity = to_date(a["maturity_date"]) if a.get("maturity_date") else None
        if maturity is None or maturity <= send_by:
            continue
        principal = dec(a.get("balance"))
        annual = dec(a.get("interest_rate") or 0)
        start = to_date(a["start_date"]) if a.get("start_date") else today
        elapsed = max((today - start).days, 0)
        remaining = max((maturity - today).days, 0)
        accrued = principal * annual * elapsed / 365
        penalty = accrued if elapsed < 30 else accrued * Decimal("0.2")
        forgone = principal * annual * remaining / 365
        item = {"account_id": str(a["id"]), "name": a.get("nickname") or a.get("bank_code"),
                "amount": fmt(principal), "maturity_date": maturity.isoformat(),
                "interest_rate": a.get("interest_rate"), "elapsed_days": elapsed,
                "penalty_fx": fmt(penalty.quantize(Decimal("0.01"))),
                "forgone_interest_fx": fmt(forgone.quantize(Decimal("0.01"))),
                "penalty_twd": fmt(round_twd(penalty * rate)) if rate is not None else None,
                "forgone_interest_twd": fmt(round_twd(forgone * rate)) if rate is not None else None,
                "break_cost_twd": None, "keep_cost_twd": None, "verdict": None}
        if rate is not None:
            used = min(principal, need) if need > 0 else principal
            break_cost = (penalty + forgone) * rate
            keep_cost = used * rate * (twd_rate or ZERO) * remaining / 365 + used * (spread or ZERO)
            item["break_cost_twd"] = fmt(round_twd(break_cost))
            item["keep_cost_twd"] = fmt(round_twd(keep_cost))
            if break_cost < keep_cost:
                item["verdict"] = (f"提前解約較划算：解約少拿的利息約 TWD {_twd(break_cost)}，"
                                   f"比留著（另買外幣、到期後多出的外幣換回台幣的價差與台幣少賺的利息）約 TWD {_twd(keep_cost)} 少。")
            else:
                item["verdict"] = (f"留著到期較划算：解約會少拿利息約 TWD {_twd(break_cost)}，"
                                   f"留著另買外幣的代價約 TWD {_twd(keep_cost)}。若到期後這筆外幣還會用到（例如下一期學費），留著更有利。")
        out.append(item)
    return out
