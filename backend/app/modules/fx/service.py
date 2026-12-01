"""F6 換匯計畫（DB 存取與跨模組讀取）。計算交給 strategy.py 與 B 的純函式。

讀 A 的款項（payments.service）、B 的資金分配與現金流（funding），不寫入 A/B 的資料。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.funding.money import dec, fmt
from app.modules.fx import rates as fx_rates
from app.modules.fx.models import ExchangeRate, FxPlan
from app.modules.fx.strategy import (
    DEFAULT_RISK_PROFILE, build_fx_plan, fx_steps_for_cashflow, volatility_range,
)


def ranges_for(rates: list[dict]) -> dict[str, dict]:
    return {r["currency"]: volatility_range(fx_rates.get_history(r["currency"])["points"], r["ask"])
            for r in rates}


def plan_context(session: Session, user_id: UUID) -> dict:
    """重規劃需要的全部輸入（一次讀取，之後的計算都是純函式）。"""
    from app.modules.funding.allocation import allocate_funds
    from app.modules.funding.service import _today, funding_revision, get_selections, plan_inputs

    inputs = plan_inputs(session, user_id)
    currencies = {o["currency"] for o in inputs["obligations"]} | \
        {i["currency"] for i in inputs["incomes"]} | {a["currency"] for a in inputs["accounts"]}
    currencies.discard("TWD")
    rates = fx_rates.get_rates(currencies, session=session, user_id=user_id)
    allocation = allocate_funds(inputs["obligations"], inputs["accounts"], rates,
                                connections=inputs["connections"], revision=inputs["revision"])
    selections = get_selections(session, user_id)
    return {**inputs, "rates": rates, "ranges": ranges_for(rates), "allocation": allocation,
            "selections": selections, "today": _today(),
            "funding_revision": funding_revision(session, user_id)}


def _funding_check(ctx: dict, plans: list[dict]) -> dict:
    """用 B 的現金流檢查：照換匯步驟的日期付出台幣，未來 12 個月會不會不夠。"""
    from app.modules.funding.cashflow import calculate_cashflow

    snapshot = {**ctx, "fx_steps": fx_steps_for_cashflow(plans),
                "chosen_methods": {oid: s["method"] for oid, s in ctx["selections"].items()},
                "wire_business_days": ctx["rules"].get("wire_business_days", 5)}
    fx_ranges = {c: {"low": r["low"], "high": r["high"]}
                 for c, r in ctx["ranges"].items() if r.get("low") and r.get("high")}
    try:
        result = calculate_cashflow(snapshot, fx_ranges, months=12)
    except ValueError as error:  # 例如某個幣別完全沒有匯率
        return {"feasible": None, "gaps": [], "error": str(error)}
    return {"feasible": result.feasible, "gaps": result.gaps,
            "opening_balance_twd": fmt(result.opening_balance_twd)}


def inputs_summary(ctx: dict, plans: list[dict], funding: dict, risk_profile: str) -> dict:
    allocation = ctx["allocation"]
    return {
        "obligations": {o["id"]: {"name": o["name"], "currency": o["currency"],
                                  "net_amount": fmt(allocation.net_amounts.get(o["id"], dec(o["net_amount"]))),
                                  "gap": fmt(allocation.gap_for(o["id"]))}
                        for o in ctx["obligations"]},
        "required": {p["currency"]: p["required_amount"] for p in plans},
        "asks": {r["currency"]: r["ask"] for r in ctx["rates"]},
        "funding_gaps": funding.get("gaps", []),
        "risk_profile": risk_profile,
        "revision": ctx["revision"],
    }


def compute_plans(session: Session, user_id: UUID, risk_profile: str = DEFAULT_RISK_PROFILE,
                  ctx: dict | None = None) -> dict:
    ctx = ctx or plan_context(session, user_id)
    send_dates = {oid: s["latest_send_date"] for oid, s in ctx["selections"].items()
                  if s.get("latest_send_date")}
    plans = build_fx_plan({
        "obligations": ctx["obligations"],
        "gaps": [g.to_dict() for g in ctx["allocation"].gaps],
        "rates": ctx["rates"], "ranges": ctx["ranges"], "send_dates": send_dates,
        "today": ctx["today"], "revision": ctx["revision"],
    }, risk_profile)
    funding = _funding_check(ctx, plans)
    if funding.get("feasible") is False:
        months = "、".join(g["month"] for g in funding["gaps"])
        for plan in plans:
            plan["warnings"].append({
                "code": "FUNDING_GAP",
                "message": f"依此換匯時程，台幣在 {months} 可能不足（以匯率區間上限估算），"
                           "請補資金、調整付款方式或與學校協商。",
                "gaps": funding["gaps"],
            })
    return {"plans": plans, "funding_check": funding, "rates": ctx["rates"],
            "ranges": ctx["ranges"], "revision": ctx["revision"],
            "funding_revision": ctx["funding_revision"],
            "summary": inputs_summary(ctx, plans, funding, risk_profile)}


# ------------------------------------------------------------------ 儲存與查詢

def serialize_plan(row: FxPlan) -> dict:
    return {"id": str(row.id), "currency": row.currency, "required_amount": fmt(row.required_amount),
            "steps": row.steps, "risk_profile": row.risk_profile, "revision": row.revision,
            "as_of": row.as_of.isoformat() if row.as_of else None, "rate": row.rate,
            "range": row.range, "warnings": row.warnings,
            "agent_run_id": str(row.agent_run_id) if row.agent_run_id else None,
            "created_at": row.created_at.isoformat() if row.created_at else None}


def save_plans(session: Session, user_id: UUID, run_id: UUID | None, computed: dict) -> list[FxPlan]:
    """寫入（不 commit）。沒有待換外幣時也存一列 summary，下次重規劃才有舊值可比。"""
    now = datetime.now(timezone.utc)
    rows = []
    plans = computed["plans"] or [{"currency": "TWD", "required_amount": "0", "steps": [],
                                   "risk_profile": computed["summary"]["risk_profile"],
                                   "revision": computed["revision"], "as_of": None, "rate": None,
                                   "range": {}, "warnings": []}]
    for plan in plans:
        row = FxPlan(id=uuid4(), user_id=user_id, agent_run_id=run_id, currency=plan["currency"],
                     required_amount=Decimal(plan["required_amount"]), steps=plan["steps"],
                     risk_profile=plan["risk_profile"], revision=plan["revision"],
                     as_of=_parse_time(plan.get("as_of")) or now, rate=plan.get("rate") or {},
                     range=plan.get("range") or {}, warnings=plan.get("warnings") or [],
                     inputs_summary=computed["summary"], created_at=now)
        session.add(row)
        rows.append(row)
    return rows


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def latest_plan_rows(session: Session, user_id: UUID) -> list[FxPlan]:
    newest = session.scalars(select(FxPlan).where(FxPlan.user_id == user_id)
                             .order_by(FxPlan.created_at.desc(), FxPlan.id).limit(1)).first()
    if newest is None:
        return []
    rows = session.scalars(select(FxPlan).where(FxPlan.user_id == user_id,
                                                FxPlan.agent_run_id == newest.agent_run_id,
                                                FxPlan.created_at == newest.created_at)).all()
    return [r for r in rows if r.currency != "TWD"] if rows else []


def latest_summary(session: Session, user_id: UUID) -> dict | None:
    newest = session.scalars(select(FxPlan).where(FxPlan.user_id == user_id)
                             .order_by(FxPlan.created_at.desc(), FxPlan.id).limit(1)).first()
    return newest.inputs_summary if newest else None


def get_fx_steps(session: Session, user_id: UUID) -> list[dict]:
    """給 B：目前已存換匯計畫的步驟（calculate_cashflow 的 fx_steps 格式）。"""
    return fx_steps_for_cashflow([serialize_plan(r) for r in latest_plan_rows(session, user_id)])


def create_demo_fx_event(session: Session, user_id: UUID, currency: str, ask: Decimal) -> ExchangeRate:
    """示範匯率事件：記一筆該使用者專屬的模擬報價（bid 以 fixture 價差推算）。呼叫端 commit。"""
    row = ExchangeRate(id=uuid4(), user_id=user_id, event_id=uuid4(), provider="fixture",
                       source="demo_event", currency=currency,
                       bid=ask - fx_rates.fixture_spread(currency), ask=ask,
                       as_of=datetime.now(timezone.utc), is_mock=True)
    session.add(row)
    return row


def find_fx_event(session: Session, user_id: UUID, event_id: UUID) -> ExchangeRate | None:
    return session.scalars(select(ExchangeRate).where(ExchangeRate.user_id == user_id,
                                                      ExchangeRate.event_id == event_id)).first()


def previous_rate(session: Session, user_id: UUID, row: ExchangeRate) -> dict | None:
    """事件發生前的報價（上一筆事件，或 fixture）。"""
    earlier = session.scalars(select(ExchangeRate).where(
        ExchangeRate.user_id == user_id, ExchangeRate.currency == row.currency,
        ExchangeRate.id != row.id, ExchangeRate.as_of <= row.as_of,
    ).order_by(ExchangeRate.as_of.desc(), ExchangeRate.created_at.desc()).limit(1)).first()
    if earlier is not None:
        return fx_rates.serialize_rate(earlier)
    return next((r for r in fx_rates.fixture_rates() if r["currency"] == row.currency), None)
