"""F3/F4 資金總覽與資金分配（純函式）。

規則（DATA.md、tasks/B.md）：
- 只有存款帳戶算資產；信用卡額度另列，不能拿來分配。
- 授權已撤銷或過期的連結帳戶不可用。
- 同幣別的既有外幣依款項期限（早到晚）分配，不超過可用餘額，同一筆錢不能分給兩筆款項。
- 缺口 = 淨額 − 已分配，是還需要換匯或另外籌措的原幣金額。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence

from app.modules.funding.money import dec, fmt, net_amount, to_date

ASSET_TYPES = {"deposit", "fx_deposit", "savings"}
CREDIT_TYPES = {"credit_card"}
INACTIVE = {"revoked", "expired"}


@dataclass(frozen=True)
class Allocation:
    obligation_id: str
    account_id: str
    currency: str
    amount: Decimal
    plan_revision: int

    def to_dict(self) -> dict:
        return {"obligation_id": self.obligation_id, "account_id": self.account_id,
                "currency": self.currency, "amount": fmt(self.amount),
                "plan_revision": self.plan_revision}


@dataclass(frozen=True)
class Gap:
    obligation_id: str
    currency: str
    amount: Decimal

    def to_dict(self) -> dict:
        return {"obligation_id": self.obligation_id, "currency": self.currency,
                "amount": fmt(self.amount)}


@dataclass(frozen=True)
class AllocationResult:
    allocations: tuple[Allocation, ...]
    gaps: tuple[Gap, ...]
    net_amounts: dict[str, Decimal]
    revision: int

    def allocated_for(self, obligation_id: str) -> Decimal:
        return sum((a.amount for a in self.allocations if a.obligation_id == obligation_id), Decimal("0"))

    def gap_for(self, obligation_id: str) -> Decimal:
        return sum((g.amount for g in self.gaps if g.obligation_id == obligation_id), Decimal("0"))

    def to_dict(self) -> dict:
        return {"allocations": [a.to_dict() for a in self.allocations],
                "gaps": [g.to_dict() for g in self.gaps]}


def _inactive_connections(connections: Iterable[Mapping[str, Any]]) -> set[str]:
    return {str(c["id"]) for c in connections if c.get("status") in INACTIVE}


def usable_asset_accounts(
    accounts: Iterable[Mapping[str, Any]],
    connections: Iterable[Mapping[str, Any]] = (),
    selected_account_ids: Iterable[str] | None = None,
) -> list[Mapping[str, Any]]:
    """可拿來付款的存款帳戶：排除信用卡、已撤銷授權、未被使用者選用的帳戶。"""
    inactive = _inactive_connections(connections)
    selected = set(selected_account_ids) if selected_account_ids is not None else None
    usable = []
    for account in accounts:
        if account.get("type", "deposit") not in ASSET_TYPES:
            continue
        if account.get("status") in INACTIVE:
            continue
        if account.get("connection_id") and str(account["connection_id"]) in inactive:
            continue
        if selected is not None and str(account["id"]) not in selected:
            continue
        if dec(account.get("available_amount", account.get("balance"))) <= 0:
            continue
        usable.append(account)
    return usable


def summarize_funding(
    accounts: Iterable[Mapping[str, Any]],
    connections: Iterable[Mapping[str, Any]] = (),
) -> dict:
    """GET /funding/summary：各幣別存款合計；信用卡額度分開列，不算資產。"""
    accounts = list(accounts)
    inactive = _inactive_connections(connections)
    balances: dict[str, Decimal] = defaultdict(Decimal)
    for account in usable_asset_accounts(accounts, connections):
        balances[account["currency"]] += dec(account.get("available_amount", account["balance"]))
    credit = []
    for account in accounts:
        if account.get("type") not in CREDIT_TYPES:
            continue
        if account.get("status") in INACTIVE or str(account.get("connection_id")) in inactive:
            continue
        credit.append({"account_id": account["id"], "currency": account["currency"],
                       "available_amount": fmt(dec(account.get("available_amount")))})
    return {"balances_by_currency": {c: fmt(v) for c, v in sorted(balances.items())},
            "credit_limits": credit}


def allocate_funds(
    obligations: Sequence[Mapping[str, Any]],
    accounts: Sequence[Mapping[str, Any]],
    rates: Sequence[Mapping[str, Any]] | None = None,
    *,
    deductions: Sequence[Mapping[str, Any]] = (),
    connections: Sequence[Mapping[str, Any]] = (),
    selected_account_ids: Iterable[str] | None = None,
    revision: int = 1,
) -> AllocationResult:
    """把既有同幣別存款分配給款項，回傳分配與缺口。

    `rates` 保留給 service contract（allocate_funds(obligations, accounts, rates)），
    同幣別分配不需要匯率；跨幣別的台幣資金由現金流（calculate_cashflow）處理。
    """
    del rates  # 同幣別分配不換匯
    remaining = {
        str(a["id"]): dec(a.get("available_amount", a["balance"]))
        for a in usable_asset_accounts(accounts, connections, selected_account_ids)
    }
    account_by_id = {str(a["id"]): a for a in accounts}

    ordered = sorted(obligations, key=lambda o: (to_date(o["due_date"]), str(o["id"])))
    allocations: list[Allocation] = []
    gaps: list[Gap] = []
    nets: dict[str, Decimal] = {}

    for obligation in ordered:
        currency = obligation["currency"]
        need = net_amount(obligation, deductions)
        nets[str(obligation["id"])] = need
        # 同幣別帳戶依可用餘額大到小用，減少拆成多筆
        candidates = sorted(
            (aid for aid, left in remaining.items()
             if left > 0 and account_by_id[aid]["currency"] == currency),
            key=lambda aid: (-remaining[aid], aid),
        )
        for aid in candidates:
            if need <= 0:
                break
            take = min(need, remaining[aid])
            remaining[aid] -= take
            need -= take
            allocations.append(Allocation(str(obligation["id"]), aid, currency, take, revision))
        if need > 0:
            gaps.append(Gap(str(obligation["id"]), currency, need))

    return AllocationResult(tuple(allocations), tuple(gaps), nets, revision)
