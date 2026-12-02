"""F4 未來 12 個月現金流與資金缺口（純函式）。

規則（DATA.md）：
- 按月以原幣計算，再用 C 給的匯率區間換成台幣上下限；保守缺口用支出上限。
- 既有外幣先依 allocate_funds 分配，只有缺口部分需要台幣。
- 電匯在最晚匯出日那個月付出；信用卡在下個月（還款月）付出。
- 有換匯步驟（fx_steps）時，台幣在換匯日付出；步驟不夠的部分仍在匯出月換。
- 已確認收入計入；未確認收入另列「含預期收入」情境，不混進保守餘額。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Mapping

from app.modules.funding.allocation import (
    allocate_funds, matures_after, spendable_amount, usable_asset_accounts,
)
from app.modules.funding.money import (
    card_payment_date,
    DEFAULT_WIRE_BUSINESS_DAYS, dec, fmt, latest_send_date, round_twd, to_date,
)

ZERO = Decimal("0")


def _month(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _add_months(month: str, n: int) -> str:
    year, mon = int(month[:4]), int(month[5:7])
    total = year * 12 + (mon - 1) + n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _ranges(fx_ranges: Any, rates: Any) -> dict[str, tuple[Decimal, Decimal]]:
    """接受 {"USD": {"low": .., "high": ..}} 或 [{"currency", "low", "high"}]；缺的幣別用 ask 當上下限。"""
    out: dict[str, tuple[Decimal, Decimal]] = {}
    items = fx_ranges.items() if isinstance(fx_ranges, Mapping) else \
        ((r["currency"], r) for r in (fx_ranges or ()))
    for currency, r in items:
        out[currency] = (dec(r["low"]), dec(r["high"]))
    for r in rates or ():
        out.setdefault(r["currency"], (dec(r["ask"]), dec(r["ask"])))
    out["TWD"] = (Decimal("1"), Decimal("1"))
    return out


@dataclass
class MonthRow:
    month: str
    outflows: list[dict] = field(default_factory=list)
    inflows: list[dict] = field(default_factory=list)
    outflow_twd_low: Decimal = ZERO
    outflow_twd_high: Decimal = ZERO
    inflow_twd_confirmed: Decimal = ZERO
    inflow_twd_expected: Decimal = ZERO
    end_balance_twd: Decimal = ZERO
    end_balance_twd_with_expected: Decimal = ZERO
    shortfall_twd: Decimal = ZERO

    def to_dict(self) -> dict:
        return {
            "month": self.month, "outflows": self.outflows, "inflows": self.inflows,
            "outflow_twd_low": fmt(self.outflow_twd_low),
            "outflow_twd_high": fmt(self.outflow_twd_high),
            "inflow_twd_confirmed": fmt(self.inflow_twd_confirmed),
            "inflow_twd_expected": fmt(self.inflow_twd_expected),
            "end_balance_twd": fmt(self.end_balance_twd),
            "end_balance_twd_with_expected": fmt(self.end_balance_twd_with_expected),
            "shortfall_twd": fmt(self.shortfall_twd),
        }


@dataclass
class CashflowResult:
    opening_balance_twd: Decimal
    months: list[MonthRow]
    beyond_window: list[dict]
    assumptions: list[str]
    revision: int
    unscheduled_incomes: list[dict] = field(default_factory=list)

    @property
    def gaps(self) -> list[dict]:
        return [{"month": m.month, "shortfall_twd": fmt(m.shortfall_twd)}
                for m in self.months if m.shortfall_twd > 0]

    @property
    def feasible(self) -> bool:
        return not self.gaps

    def to_dict(self) -> dict:
        return {"opening_balance_twd": fmt(self.opening_balance_twd),
                "months": [m.to_dict() for m in self.months], "gaps": self.gaps,
                "feasible": self.feasible, "beyond_window": self.beyond_window,
                "unscheduled_incomes": self.unscheduled_incomes,
                "assumptions": self.assumptions, "revision": self.revision}


def calculate_cashflow(snapshot: Mapping[str, Any], fx_ranges: Any = None, *,
                       start: Any = None, months: int = 12) -> CashflowResult:
    """snapshot 欄位：obligations, deductions, incomes, accounts, connections, rates,
    chosen_methods {obligation_id: "wire"|"card"}, fx_steps [{date, currency, amount}],
    wire_business_days, today, revision。"""
    revision = int(snapshot.get("revision", 1))
    today = to_date(snapshot.get("today") or start or date.today())
    first = _month(to_date(start) if start else today)
    window = [_add_months(first, i) for i in range(months)]
    rows = {m: MonthRow(m) for m in window}
    ranges = _ranges(fx_ranges, snapshot.get("rates"))
    wire_days = int(snapshot.get("wire_business_days", DEFAULT_WIRE_BUSINESS_DAYS))
    chosen = snapshot.get("chosen_methods") or {}
    beyond: list[dict] = []
    unscheduled: list[dict] = []
    assumptions = [
        "外幣以匯率區間換算台幣，保守餘額用支出上限、收入下限",
        f"電匯在最晚匯出日（截止日前 {wire_days} 個營業日，只排除週末）所在月份付出",
        "信用卡依帳戶的結帳日／繳款日排繳款月份（未填時假設次月）；金額未含手續費與回饋（見付款比較）",
        "未到期的定存不算期初資金，台幣定存在到期月列為收入；保留金額不動用",
        "未確認收入只計入「含預期收入」餘額",
    ]

    accounts = snapshot.get("accounts", [])
    connections = snapshot.get("connections", [])
    opening = sum((spendable_amount(a)
                   for a in usable_asset_accounts(accounts, connections, on=today)
                   if a["currency"] == "TWD"), ZERO)
    maturing = [a for a in usable_asset_accounts(accounts, connections)
                if a["currency"] == "TWD" and matures_after(a, today)]

    allocation = snapshot.get("allocation") or allocate_funds(
        snapshot.get("obligations", []), accounts,
        deductions=snapshot.get("deductions", []), connections=connections, revision=revision)

    def place(month: str, kind: str, item: dict) -> None:
        if month < first:
            month = first  # 已過期的款項或收入算在第一個月
        if month not in rows:
            beyond.append({"month": month, "kind": kind, **item})
            return
        target = rows[month]
        low, high = dec(item["twd_low"]), dec(item["twd_high"])
        if kind == "out":
            target.outflows.append(item)
            target.outflow_twd_low += low
            target.outflow_twd_high += high
        else:
            target.inflows.append(item)
            if item["status"] == "confirmed":
                target.inflow_twd_confirmed += low
            else:
                target.inflow_twd_expected += low

    def twd(currency: str, amount: Decimal) -> tuple[str, str]:
        low, high = ranges.get(currency, (None, None))
        if low is None:
            raise ValueError(f"缺少 {currency} 匯率區間")
        return fmt(round_twd(amount * low)), fmt(round_twd(amount * high))

    # 換匯步驟：每個幣別要換的總量先由步驟消化
    steps_by_currency: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for step in snapshot.get("fx_steps") or ():
        steps_by_currency[step["currency"]].append(step)
    step_left = {c: sum((dec(s["amount"]) for s in ss), ZERO) for c, ss in steps_by_currency.items()}
    for currency, steps in steps_by_currency.items():
        for step in steps:
            low, high = twd(currency, dec(step["amount"]))
            place(_month(to_date(step["date"])), "out",
                  {"source": "fx_step", "currency": currency, "amount": fmt(dec(step["amount"])),
                   "twd_low": low, "twd_high": high, "date": str(step["date"])})

    for obligation in sorted(snapshot.get("obligations", []), key=lambda o: to_date(o["due_date"])):
        oid = str(obligation["id"])
        currency = obligation["currency"]
        need = allocation.gap_for(oid)
        if need <= 0:
            continue
        method = chosen.get(oid, "wire")
        if method == "card":
            charge_day = latest_send_date(obligation["due_date"], 1)
            schedule = (snapshot.get("card_schedules") or {}).get(oid) or {}
            pay_day = card_payment_date(charge_day, schedule.get("statement_day"),
                                        schedule.get("payment_due_day"))
            month = _month(pay_day)
        else:
            pay_day = latest_send_date(obligation["due_date"], wire_days)
            month = _month(pay_day)
        if method != "card" and step_left.get(currency, ZERO) > 0:
            covered = min(step_left[currency], need)
            step_left[currency] -= covered
            need -= covered
            if need <= 0:
                continue
        low, high = twd(currency, need)
        place(month, "out", {"source": "obligation", "obligation_id": oid, "method": method,
                             "currency": currency, "amount": fmt(need),
                             "twd_low": low, "twd_high": high, "date": pay_day.isoformat()})

    for account in maturing:  # 台幣定存到期：當月多一筆確定收入
        amount = spendable_amount(account)
        place(_month(to_date(account["maturity_date"])), "in",
              {"source": "deposit_maturity", "account_id": str(account["id"]),
               "name": f"{account.get('nickname') or account.get('bank_code', '定存')} 定存到期",
               "currency": "TWD", "amount": fmt(amount), "twd_low": fmt(amount), "twd_high": fmt(amount),
               "status": "confirmed", "condition": None, "date": str(account["maturity_date"])})

    for income in snapshot.get("incomes", []):
        currency = income["currency"]
        low, high = twd(currency, dec(income["amount"]))
        status = "confirmed" if income.get("status") == "confirmed" else "expected"
        item = {"income_id": str(income.get("id", "")), "name": income.get("name", ""),
                "currency": currency, "amount": fmt(dec(income["amount"])),
                "twd_low": low, "twd_high": high, "status": status,
                "condition": income.get("condition")}
        if not income.get("expected_date"):
            # A 允許收入沒有入帳日：不放進任何月份，另列待補日期
            unscheduled.append(item)
            continue
        place(_month(to_date(income["expected_date"])), "in", item)

    balance = opening
    balance_expected = opening
    for month in window:
        row = rows[month]
        balance = balance - row.outflow_twd_high + row.inflow_twd_confirmed
        balance_expected = balance_expected - row.outflow_twd_high + \
            row.inflow_twd_confirmed + row.inflow_twd_expected
        row.end_balance_twd = balance
        row.end_balance_twd_with_expected = balance_expected
        row.shortfall_twd = max(ZERO, -balance)

    if unscheduled:
        assumptions.append("沒有入帳日期的收入不計入任何月份，請補上日期")
    return CashflowResult(opening, [rows[m] for m in window], beyond, assumptions, revision,
                          unscheduled)

