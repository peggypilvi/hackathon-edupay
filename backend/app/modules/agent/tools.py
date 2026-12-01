"""F7 Agent 工具：只讀或純計算，每個工具只回傳結構化結果。

- 所有金額都由 A/B/C/D 的 deterministic 函式算出；LLM（若有開啟）只能「選要呼叫哪些工具」和「寫說明」。
- 交易確認（D 的 /huanan/drafts/{id}/confirm）刻意不在這裡，Agent 不能送出任何交易。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.funding.money import fmt
from app.modules.fx import service as fx_service


@dataclass
class ToolState:
    session: Session
    user_id: UUID
    risk_profile: str
    event_type: str = "manual_refresh"
    ctx: dict | None = None
    computed: dict | None = None
    quotes: list[dict] | None = None

    def context(self) -> dict:
        if self.ctx is None:
            self.ctx = fx_service.plan_context(self.session, self.user_id)
        return self.ctx


@dataclass(frozen=True)
class Tool:
    name: str
    owner: str
    description: str
    run: Callable[[ToolState], Any]


def _obligations(state: ToolState) -> list[dict]:
    return [{"id": o["id"], "name": o["name"], "currency": o["currency"], "net_amount": o["net_amount"],
             "due_date": o["due_date"], "status": o["status"]} for o in state.context()["obligations"]]


def _funding(state: ToolState) -> dict:
    allocation = state.context()["allocation"]
    return {"gaps": [g.to_dict() for g in allocation.gaps],
            "allocations": [a.to_dict() for a in allocation.allocations],
            "funding_revision": state.context()["funding_revision"]}


def _rates(state: ToolState) -> list[dict]:
    return state.context()["rates"]


def _ranges(state: ToolState) -> dict:
    return state.context()["ranges"]


def _plan(state: ToolState) -> dict:
    if state.computed is None:
        state.computed = fx_service.compute_plans(state.session, state.user_id, state.risk_profile,
                                                  ctx=state.context())
    return {"plans": [{k: p[k] for k in ("currency", "required_amount", "steps", "warnings")}
                      for p in state.computed["plans"]]}


def _cashflow(state: ToolState) -> dict:
    _plan(state)
    return state.computed["funding_check"]


def _compare(state: ToolState) -> dict:
    """與上一次儲存的計畫比較（舊值 → 新值）。"""
    from app.modules.agent.orchestrator import compute_changes
    _plan(state)
    old = fx_service.latest_summary(state.session, state.user_id)
    return {"first_plan": old is None,
            "changes": compute_changes(old, state.computed["summary"], state.event_type)}


def _quotes(state: ToolState) -> list[dict]:
    """D 的華南報價與 B 的最低可行方案並列，只作比較，不置頂。用與換匯計畫相同的匯率。"""
    from app.modules.huanan import quotes as huanan
    from app.modules.optimizer import compare_options
    from app.shared.models import User

    ctx = state.context()
    user = state.session.get(User, state.user_id)
    linked = bool(user and user.customer_status == "huanan_linked")
    now = datetime.now(huanan.TAIPEI)
    out = []
    for obligation in ctx["obligations"]:
        if ctx["allocation"].gap_for(obligation["id"]) <= 0:
            continue
        offers = huanan.mock_offers(now) if obligation["currency"] == "USD" else []
        try:
            comparison = compare_options(obligation, ctx["accounts"], ctx["rates"], offers or None,
                                         allocation=ctx["allocation"], connections=ctx["connections"],
                                         rules=ctx["rules"], today=ctx["today"],
                                         revision=ctx["revision"]).to_dict()
        except (ValueError, KeyError):
            continue
        best = next((o for o in comparison["eligible_options"] if not o["offer_applied"]), None)
        summary = huanan.quote_summary(comparison, linked, now)
        out.append({
            "obligation_id": obligation["id"], "name": obligation["name"],
            "baseline": {"provider": best["provider"], "method": best["method"],
                         "cost_twd": best["cost_twd"]} if best else None,
            "huanan_cost_twd": summary["quote"]["cost_twd"] if summary["quote"] else None,
            "baseline_delta": summary["baseline_delta"], "eligibility": summary["eligibility"],
            "is_mock": True,
        })
    state.quotes = out
    return out


TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("read_payment_obligations", "A", "讀取使用者未完成款項的淨額與期限。", _obligations),
    Tool("read_funding_allocation", "B", "讀取既有外幣分配後，各款項還缺多少外幣。", _funding),
    Tool("read_exchange_rates", "C", "讀取目前計算用匯率（示範資料或示範事件）。", _rates),
    Tool("compute_fx_range", "C", "以歷史匯率計算統計區間（不是預測）。", _ranges),
    Tool("build_fx_plan", "C", "依風險偏好與最晚安全換匯日產生換匯步驟。", _plan),
    Tool("check_cashflow", "B", "依換匯步驟檢查未來 12 個月台幣是否足夠。", _cashflow),
    Tool("compare_with_previous_plan", "C", "與上一次儲存的計畫比較，列出舊值與新值。", _compare),
    Tool("read_huanan_quote", "D", "取得華南模擬報價與一般最低方案的差額（只比較，不下單）。", _quotes),
)}

# 不論誰規劃，重算換匯計畫都必須跑這些工具（金額來源）
REQUIRED_TOOLS = ("read_payment_obligations", "read_funding_allocation", "read_exchange_rates",
                  "compute_fx_range", "build_fx_plan", "check_cashflow")


def money_text(amount: Any, currency: str | None = None) -> str:
    text = fmt(amount) if not isinstance(amount, str) else amount
    negative = text.startswith("-")
    whole, _, frac = text.lstrip("-").partition(".")
    grouped = f"{int(whole):,}" if whole.isdigit() else whole
    out = ("-" if negative else "") + grouped + (f".{frac}" if frac else "")
    return f"{currency} {out}" if currency else out
