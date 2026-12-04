"""C｜F6 API：匯率、歷史區間、換匯計畫、示範匯率事件。"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.modules.fx import rates as fx_rates
from app.modules.fx import service
from app.modules.fx.auth import require_user_id
from app.modules.fx.schemas import FxEventRequest, RiskProfile
from app.modules.fx.strategy import volatility_range
from app.shared.contracts import Envelope

router = APIRouter(prefix="/api/v1", tags=["fx"])


def _revision(session: Session, user_id: UUID) -> int:
    from app.modules.payments.service import current_user_revision
    return current_user_revision(session, user_id)


def _currencies(currency: str | None) -> list[str] | None:
    if not currency:
        return None
    items = [c.strip().upper() for c in currency.split(",") if c.strip()]
    if not items or any(len(c) != 3 or not c.isalpha() for c in items):
        raise HTTPException(422, {"code": "VALIDATION_ERROR", "message": "幣別必須是 ISO 4217 三碼。"})
    return items


@router.get("/fx/rates")
def get_rates(currency: str | None = Query(None, max_length=40),
              user_id: UUID = Depends(require_user_id),
              session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    rates = fx_rates.get_rates(_currencies(currency), session=session, user_id=user_id, refresh=True)
    for rate in rates:
        rate["reference"] = fx_rates.reference_quote(rate["currency"])
    return Envelope(data=rates, revision=_revision(session, user_id))


@router.get("/fx/history")
def get_history(currency: str = Query("USD", min_length=3, max_length=3),
                days: int = Query(90, ge=5, le=1500),
                user_id: UUID = Depends(require_user_id),
                session: Session = Depends(database_session)) -> Envelope[dict]:
    code = _currencies(currency)[0]
    current = next(iter(fx_rates.get_rates([code], session=session, user_id=user_id, refresh=True)), None)
    fx_rates.refresh_history(code)  # 央行收盤匯率：每 6 小時最多重抓一次，失敗用快照
    history = fx_rates.history_for(current, code, days)
    history["current"] = current
    history["range"] = volatility_range(history["points"], current["ask"] if current else None)
    return Envelope(data=history, revision=_revision(session, user_id))


@router.get("/fx/forecast")
def get_forecast(currency: str = Query("USD", min_length=3, max_length=3),
                 days: int = Query(126, ge=1, le=260),
                 user_id: UUID = Depends(require_user_id),
                 session: Session = Depends(database_session)) -> Envelope[dict]:
    """美元兌台幣預測區間（玉山每日＋ING／MUFG 季度＋歷史波動）。只供顯示，不影響換匯策略。"""
    from app.modules.fx import forecast as fx_forecast
    code = _currencies(currency)[0]
    current = next(iter(fx_rates.get_rates([code], session=session, user_id=user_id)), None)
    fx_rates.refresh_history(code)
    history = fx_rates.history_for(current, code, 1500)
    data = fx_forecast.forecast_for(code, history, half_spread=fx_rates.history_half_spread(current, code),
                                    days=days)
    return Envelope(data=data, revision=_revision(session, user_id))


@router.get("/fx/plans")
def get_plans(risk_profile: RiskProfile | None = None,
              user_id: UUID = Depends(require_user_id),
              session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    """沒指定 risk_profile 時回傳最近一次重規劃存下的計畫；沒有存過，或指定其他偏好時回傳即時試算（不儲存）。"""
    revision = _revision(session, user_id)
    if risk_profile is None:
        rows = service.latest_plan_rows(session, user_id)
        if rows:
            return Envelope(data=[service.serialize_plan(r) | {"stored": True} for r in rows],
                            revision=revision)
        stored = service.latest_summary(session, user_id)
        if stored is not None:  # 上次重規劃後已沒有待換外幣
            return Envelope(data=[], revision=revision)
    computed = service.compute_plans(session, user_id, risk_profile or "balanced")
    return Envelope(data=[p | {"stored": False, "funding_check": computed["funding_check"]}
                          for p in computed["plans"]], revision=computed["revision"])


@router.post("/demo/fx-event", status_code=201)
def post_fx_event(payload: FxEventRequest, user_id: UUID = Depends(require_user_id),
                  session: Session = Depends(database_session)) -> Envelope[dict]:
    """示範用：模擬某幣別報價變動。只影響這位使用者，標示為模擬；之後呼叫 POST /agent/replan。"""
    if not fx_rates.get_rates([payload.currency]):
        raise HTTPException(422, {"code": "UNSUPPORTED_CURRENCY", "message": "這個幣別沒有示範匯率。"})
    row = service.create_demo_fx_event(session, user_id, payload.currency, payload.ask)
    session.commit()
    return Envelope(data={"event_id": str(row.event_id), "type": "fx_changed",
                          "revision": _revision(session, user_id), "rate": fx_rates.serialize_rate(row)},
                    revision=_revision(session, user_id))
