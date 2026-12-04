"""F6 匯率資料：可替換的 provider，B/D 用同一個 get_rates。

- 計算用匯率（get_rates）：fixtures/demo.json 的示範報價；若使用者觸發過示範匯率事件，
  以該使用者最新一筆事件報價覆蓋（provider 名稱不變，B 的付款比較與 D 的華南優惠才對得上）。
- 參考匯率（reference_quote）：FX_MODE=public 時嘗試抓公開中間價，只顯示、不進任何計算；
  失敗或未開啟就回 None。
- 歷史匯率：模組內的合成序列（history_*.json，is_mock），不是真實行情。

每筆報價都標 provider、source、as_of、is_mock，缺資料時明確回傳 fixture 來源。
"""

from __future__ import annotations

import json
import logging
import os
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import FIXTURE_PATH
from app.modules.fx.models import ExchangeRate

logger = logging.getLogger("edupay.fx")
HISTORY_DIR = Path(__file__).resolve().parent
PUBLIC_URL = "https://open.er-api.com/v6/latest/{currency}"


def _fmt(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text


@lru_cache(maxsize=1)
def _fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def fixture_rates() -> list[dict]:
    """示範基準報價（is_mock）。"""
    return [{**r, "source": "fixture", "is_mock": True} for r in _fixture().get("rates", [])]


def _override_rows(session: Session, user_id: UUID, currencies: Iterable[str]) -> dict[str, ExchangeRate]:
    rows = session.scalars(
        select(ExchangeRate)
        .where(ExchangeRate.user_id == user_id, ExchangeRate.currency.in_(list(currencies)))
        .order_by(ExchangeRate.as_of, ExchangeRate.created_at)
    ).all()
    latest: dict[str, ExchangeRate] = {}
    for row in rows:
        latest[row.currency] = row  # 依時間排序，後面的覆蓋前面
    return latest


def serialize_rate(row: ExchangeRate) -> dict:
    as_of = row.as_of if row.as_of.tzinfo else row.as_of.replace(tzinfo=timezone.utc)  # SQLite 不存時區
    return {"currency": row.currency, "bid": _fmt(row.bid), "ask": _fmt(row.ask),
            "provider": row.provider, "source": row.source,
            "as_of": as_of.isoformat(), "is_mock": True,
            "event_id": str(row.event_id) if row.event_id else None}


def market_base(session: Session, currency: str, *, refresh: bool = False) -> dict | None:
    """B 的 market_rate（各行官網即期牌告平均）轉成 get_rates 格式；抓不到回 None。

    refresh=False 時只讀已存的牌告：get_rates 常在重規劃或 D 的確認交易中被呼叫，
    B 的自動更新會 commit，不能在別人的交易中途發生。只在唯讀的 GET 端點開 refresh。
    """
    from app.modules.optimizer.bank_rates import market_rate
    try:
        market = market_rate(session, currency, auto_refresh=refresh)
    except Exception:  # noqa: BLE001 牌告表不存在或讀取失敗：退回示範匯率
        return None
    if not market:
        return None
    return {"currency": currency, "bid": market["bid"], "ask": market["ask"], "mid": market["mid"],
            "provider": market["provider"], "source": market["source"], "as_of": market["as_of"],
            "is_mock": False, "bank_count": len(market.get("banks", []))}


def get_rates(currencies: Iterable[str] | None = None, *, session: Session | None = None,
              user_id: UUID | None = None, refresh: bool = False) -> list[dict]:
    """Service contract：C get_rates(currencies)。

    基準（DECISIONS「換匯分工」第 1 點）：有 session 時用 B 的各行官網牌告平均；
    沒有牌告（離線、測試、還沒抓過）就退回 fixture 示範匯率，source="fixture"、is_mock=True。
    有 user_id 時，使用者的示範匯率事件再覆蓋在上面。
    請求的幣別若沒有任何來源，不捏造數字，該幣別就不會出現在結果中（呼叫端應顯示「無匯率」）。
    """
    base = fixture_rates()
    wanted = set(currencies) if currencies else {r["currency"] for r in base}
    rates = {r["currency"]: r for r in base if r["currency"] in wanted}
    if session is not None:
        for currency in sorted(wanted):
            market = market_base(session, currency, refresh=refresh)
            if market is not None:
                rates[currency] = market
    if session is not None and user_id is not None:
        for currency, row in _override_rows(session, user_id, wanted).items():
            base_rate = rates.get(currency)
            rates[currency] = serialize_rate(row) | {
                "base_ask": base_rate["ask"] if base_rate else None,
                "base_source": base_rate["source"] if base_rate else None}
    return [rates[c] for c in sorted(rates)]


def history_anchor(rate: dict | None) -> str | None:
    """歷史序列要平移到哪個價位：牌告平均本身，或示範事件發生前的基準。fixture 不平移。"""
    if not rate:
        return None
    if rate.get("source") == "demo_event":
        return rate.get("base_ask") if rate.get("base_source") == "bank_board_average" else None
    return rate.get("ask") if rate.get("source") == "bank_board_average" else None


def spread_for(rate: dict | None, currency: str) -> Decimal:
    """示範事件推算 bid 用的價差：優先用目前基準的價差。"""
    if rate and rate.get("bid") and rate.get("ask"):
        return Decimal(rate["ask"]) - Decimal(rate["bid"])
    return fixture_spread(currency)


def fixture_spread(currency: str) -> Decimal:
    rate = next((r for r in fixture_rates() if r["currency"] == currency), None)
    if rate is None:
        return Decimal("0.2")
    return Decimal(rate["ask"]) - Decimal(rate["bid"])


@lru_cache(maxsize=8)
def _history_file(currency: str) -> dict | None:
    path = HISTORY_DIR / f"history_{currency.lower()}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


_HISTORY_REFRESH_SECONDS = 6 * 3600
_live_history: dict[str, tuple[float, dict]] = {}  # 執行中重抓到的央行資料（不寫回 repo 快照）


def _real_history(currency: str) -> dict | None:
    """真實歷史：央行銀行間收盤匯率（cbc.py）。執行中重抓過就用新的，否則用 repo 快照。

    FX_HISTORY_SOURCE=synthetic 時不用（測試預設如此，讓既有數字固定），改用合成序列。
    """
    if os.getenv("FX_HISTORY_SOURCE", "cbc").strip().lower() == "synthetic":
        return None
    if currency in _live_history:
        return _live_history[currency][1]
    return _load_snapshot(currency)


@lru_cache(maxsize=8)
def _load_snapshot(currency: str) -> dict | None:
    from app.modules.fx.cbc import snapshot_path
    path = snapshot_path(currency)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def refresh_history(currency: str, *, fetch=None, now: float | None = None) -> bool:
    """每 6 小時最多向央行重抓一次；失敗就沿用快照。只在唯讀的 GET /fx/history 呼叫（不在別人的交易中）。"""
    import time
    from app.modules.fx import cbc
    if currency not in cbc.SUPPORTED or os.getenv("FX_HISTORY_REFRESH", "on").strip().lower() == "off" \
            or os.getenv("FX_HISTORY_SOURCE", "cbc").strip().lower() == "synthetic":
        return False
    now = time.time() if now is None else now
    last = _live_history.get(currency)
    if last and now - last[0] < _HISTORY_REFRESH_SECONDS:
        return False
    try:
        data = (fetch or cbc.fetch)(currency, timeout=5.0)
    except Exception as error:  # noqa: BLE001 抓不到就用快照，畫面照常
        logger.warning("cbc history refresh failed currency=%s error=%s", currency, type(error).__name__)
        _live_history[currency] = (now, last[1] if last else _load_snapshot(currency) or {})
        return False
    _live_history[currency] = (now, data)
    return True


def history_half_spread(rate: dict | None, currency: str) -> Decimal:
    """把央行收盤價換成銀行賣出價估計用：目前基準（牌告平均或示範事件）買賣價差的一半。"""
    return spread_for(rate, currency) / 2


def get_history(currency: str, days: int = 90, *, anchor_ask: str | None = None,
                half_spread: Decimal | None = None) -> dict:
    """歷史每日匯率。有央行收盤匯率就用真實資料，否則用合成序列。沒有資料時 points 為空並說明原因。

    央行（真實）：銀行間收盤價接近市場中價，不平移；ask = 收盤＋half_spread、bid = 收盤－half_spread，
    half_spread 取目前基準買賣價差的一半（見 history_half_spread），換算成「銀行賣出價」的估計。
    合成（示範）：anchor_ask 給了就把整段平移到該價位，只保留波動形狀，仍標示為合成資料。
    """
    real = _real_history(currency)
    if real and real.get("points"):
        half = half_spread if half_spread is not None else fixture_spread(currency) / 2
        rows = real["points"][-days:] if days > 0 else real["points"]
        q = Decimal("0.0001")  # 與牌告平均同樣到小數第 4 位
        points = [{"date": p["date"], "bid": _fmt((Decimal(p["mid"]) - half).quantize(q)),
                   "ask": _fmt((Decimal(p["mid"]) + half).quantize(q)), "mid": p["mid"]} for p in rows]
        last = real["points"][-1]["date"]
        note = (f"{real['provider']}，每個營業日一筆，加上目前銀行買賣價差的一半（約 {_fmt(half.quantize(q))}）"
                f"換算成銀行賣出價估計；資料至 {last}。")
        return {"currency": currency, "points": points, "provider": real["provider"], "is_mock": False,
                "source": "cbc", "series": real["series"], "source_url": real["source_url"],
                "data_until": last, "downloaded_at": real["downloaded_at"], "note": note,
                "anchored_to": None}
    data = _history_file(currency)
    if data is None:
        return {"currency": currency, "points": [], "provider": None, "is_mock": True, "source": None,
                "note": "沒有這個幣別的歷史匯率資料。"}
    points = data["points"][-days:] if days > 0 else data["points"]
    note = "合成示範序列，不是真實行情。"
    if anchor_ask and points:
        offset = Decimal(str(anchor_ask)) - Decimal(data["points"][-1]["ask"])
        points = [{**p, "bid": _fmt(Decimal(p["bid"]) + offset), "ask": _fmt(Decimal(p["ask"]) + offset)}
                  for p in points]
        note = (f"合成示範序列，已整段平移到目前銀行牌告平均（{_fmt(Decimal(str(anchor_ask)))}），"
                "只示意波動幅度，不是真實歷史行情。")
    return {"currency": currency, "points": points, "provider": data["provider"],
            "is_mock": data["is_mock"], "source": "synthetic", "note": note, "anchored_to": anchor_ask}


def history_for(rate: dict | None, currency: str, days: int = 90) -> dict:
    """依目前基準取歷史：央行收盤價用基準價差換算，合成序列用基準價位平移。router 與重規劃共用。"""
    return get_history(currency, days, anchor_ask=history_anchor(rate),
                       half_spread=history_half_spread(rate, currency))


def reference_quote(currency: str, *, timeout: float = 3.0) -> dict | None:
    """FX_MODE=public 時取公開中間價。只供畫面參考；任何計算都不使用它。"""
    if os.getenv("FX_MODE", "fixture").strip().lower() != "public":
        return None
    try:
        request = urllib.request.Request(PUBLIC_URL.format(currency=currency),
                                         headers={"User-Agent": "edupay-demo"})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 固定 https
            payload = json.loads(response.read().decode("utf-8"))
        mid = Decimal(str(payload["rates"]["TWD"]))
        updated = payload.get("time_last_update_utc")
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation):
        return None
    return {"currency": currency, "mid": _fmt(mid), "provider": "open.er-api.com",
            "source": "public", "as_of": updated or datetime.now(timezone.utc).isoformat(),
            "is_mock": False, "used_for_calculation": False}
