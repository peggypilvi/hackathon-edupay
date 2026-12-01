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


def get_rates(currencies: Iterable[str] | None = None, *, session: Session | None = None,
              user_id: UUID | None = None) -> list[dict]:
    """Service contract：C get_rates(currencies)。

    有 session + user_id 時套用該使用者的示範匯率事件；否則只回 fixture。
    請求的幣別若沒有任何來源，不捏造數字，該幣別就不會出現在結果中（呼叫端應顯示「無匯率」）。
    """
    base = fixture_rates()
    wanted = set(currencies) if currencies else {r["currency"] for r in base}
    rates = {r["currency"]: r for r in base if r["currency"] in wanted}
    if session is not None and user_id is not None:
        for currency, row in _override_rows(session, user_id, wanted).items():
            rates[currency] = serialize_rate(row)
    return [rates[c] for c in sorted(rates)]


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


def get_history(currency: str, days: int = 90) -> dict:
    """歷史收盤（合成資料）。沒有資料時 points 為空並說明原因。"""
    data = _history_file(currency)
    if data is None:
        return {"currency": currency, "points": [], "provider": None, "is_mock": True,
                "note": "沒有這個幣別的歷史匯率資料。"}
    points = data["points"][-days:] if days > 0 else data["points"]
    return {"currency": currency, "points": points, "provider": data["provider"],
            "is_mock": data["is_mock"], "note": data["note"]}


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
