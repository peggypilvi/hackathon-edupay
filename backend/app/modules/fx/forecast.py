"""美元兌台幣預測區間（fx-forecast 分支，B 提案，待 C 審查）。

三種來源組合，數字都由程式計算，不用 LLM：

1. 玉山銀行「外匯市場每日評析」：今天的 USD/TWD 預測區間（每營業日早上約 9 點發布 PDF）。
2. 機構季度預測：ING、MUFG 公開的季末 USD/TWD 預測（手動整理在 `forecast_usd_sources.json`，附來源與日期）。
3. 統計：央行收盤匯率近 250 營業日的日報酬波動，補上區間寬度。

做法（以銀行間中價計算，最後與走勢圖一樣加上目前買賣價差的一半換成銀行賣出價估計）：

- 起點 S0：今天有玉山預測就用玉山區間中點，否則用最新央行收盤價。
- 中心線：每家機構的預測路徑（從它的參考現價線性內插到各季末）只取「相對今天的變動比例」，套在 S0 上，
  再把有涵蓋該日的機構平均。這樣起點一定接在今天，不會因為機構發布時的現價不同而跳一段。
- 區間：取兩者較寬的那個——(a) 統計 50% 區間 ±0.674·σ·√h（h＝距起點的營業日數），
  (b) 機構之間的分歧（最高與最低中心值差的一半）。今天這一點直接用玉山的區間。
- 用 50%（約四分位）而不是 80%，是為了區間不要大到沒有意義；5 年回測命中率約 43%–63%（見 DECISIONS）。

這是「預測區間」不是保證：只用於顯示與說明，不改換匯策略的分批規則，也不用於付款比較的排名。
"""

from __future__ import annotations

import io
import json
import logging
import math
import os
import re
import statistics
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

logger = logging.getLogger(__name__)

SUPPORTED = {"USD"}
TAIPEI = timezone(timedelta(hours=8))
Z_50 = 0.674  # 常態分布 25%–75% 的 z 值
VOL_WINDOW = 250
MAX_DAYS = 260
ESUN_PDF = "https://www.esunbank.com/zh-tw/-/media/New-ESUNBANK/Deposit/Foreignservice/Forex-Daily/esunfxdaily{ymd}.pdf"
ESUN_PAGE = "https://www.esunbank.com/zh-tw/article?id=forex/daily/esunfxdaily"
_REFRESH_SECONDS = 3 * 3600
_live_esun: tuple[float, dict | None] | None = None
_DIRECTION = {"▲": "up", "▼": "down", "►": "flat"}
_Q = Decimal("0.0001")


def sources_path() -> Path:
    return Path(__file__).parent / "forecast_usd_sources.json"


def load_sources() -> dict:
    return json.loads(sources_path().read_text(encoding="utf-8"))


def today_taipei(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(TAIPEI).date()


# ---------------------------------------------------------------- 玉山每日評析

def parse_esun(text: str) -> dict | None:
    """從 PDF 文字抓日期與 USD/TWD 預測區間；格式不符回 None。"""
    day = re.search(r"外匯市場每日評析\s*(\d{1,2})/(\d{1,2})/(\d{4})", text)
    row = re.search(r"USD/TWD\s*([▲▼►])?\s*(\d+\.\d+)\s*[-–~]\s*(\d+\.\d+)", text)
    if not day or not row:
        return None
    low, high = sorted((Decimal(row.group(2)), Decimal(row.group(3))))
    if not (Decimal("20") < low < Decimal("50")) or high - low > Decimal("1"):
        return None  # 防止抓錯欄位
    month, dom, year = (int(g) for g in day.groups())
    return {"date": date(year, month, dom).isoformat(), "low": str(low), "high": str(high),
            "direction": _DIRECTION.get(row.group(1) or "", None)}


def _pdf_text(raw: bytes) -> str:
    from pypdf import PdfReader
    return PdfReader(io.BytesIO(raw)).pages[0].extract_text() or ""


def fetch_esun(day: date, *, timeout: float = 5.0) -> dict | None:
    """抓某一天的評析；不存在（玉山 404 會回 HTML）或解析不到回 None。"""
    url = ESUN_PDF.format(ymd=day.strftime("%Y%m%d"))
    request = urllib.request.Request(url, headers={"User-Agent": "edupay-hackathon-demo"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 固定 https
        if "pdf" not in (response.headers.get("Content-Type") or "").lower():
            return None
        raw = response.read(5_000_000)
    parsed = parse_esun(_pdf_text(raw))
    if parsed:
        parsed["source_url"] = url
    return parsed


def latest_esun(today: date, *, fetch=None, lookback: int = 4) -> dict | None:
    """從今天往回找最近一份（週末、假日或早上 9 點前還沒發布）。"""
    for back in range(lookback + 1):
        day = today - timedelta(days=back)
        if day.weekday() >= 5:
            continue
        found = (fetch or fetch_esun)(day)
        if found:
            return found
    return None


def refresh_esun(*, fetch=None, now: float | None = None, today: date | None = None) -> dict | None:
    """每 3 小時最多抓一次玉山；失敗或關閉時用 repo 快照。只在唯讀的 GET /fx/forecast 呼叫。"""
    global _live_esun
    snapshot = load_sources().get("esun")
    if os.getenv("FX_FORECAST_REFRESH", "on").strip().lower() == "off":
        return snapshot
    now = time.time() if now is None else now
    if _live_esun and now - _live_esun[0] < _REFRESH_SECONDS:
        return _live_esun[1] or snapshot
    try:
        found = latest_esun(today or today_taipei(), fetch=fetch)
    except Exception as error:  # noqa: BLE001 抓不到就用快照
        logger.warning("esun forecast refresh failed error=%s", type(error).__name__)
        found = None
    if found and snapshot and found["date"] < snapshot.get("date", ""):
        found = None  # 不要用比快照還舊的
    if found:
        found = {**found, "page_url": ESUN_PAGE}
    _live_esun = (now, found)
    return found or snapshot


# ---------------------------------------------------------------- 機構季度預測

def _interp(points: list[tuple[date, float]], day: date) -> float | None:
    """線性內插；超出最後一個預測點回 None（不外推）。"""
    if day < points[0][0] or day > points[-1][0]:
        return None
    for (d0, v0), (d1, v1) in zip(points, points[1:]):
        if d0 <= day <= d1:
            span = (d1 - d0).days or 1
            return v0 + (v1 - v0) * (day - d0).days / span
    return points[-1][1]


def institution_path(inst: dict) -> list[tuple[date, float]]:
    ref = (date.fromisoformat(inst["ref"]["date"]), float(inst["ref"]["spot"]))
    return [ref] + [(date.fromisoformat(d), float(v)) for d, v in inst["points"]]


def business_days(start: date, count: int) -> list[date]:
    days, day = [], start
    while len(days) < count:
        day += timedelta(days=1)
        if day.weekday() < 5:
            days.append(day)
    return days


def daily_sigma(mids: list[float], window: int = VOL_WINDOW) -> float:
    rows = mids[-(window + 1):]
    returns = [math.log(b / a) for a, b in zip(rows, rows[1:]) if a > 0 and b > 0]
    return statistics.pstdev(returns) if len(returns) > 1 else 0.0


def _fmt(value: float) -> str:
    return str(Decimal(str(value)).quantize(_Q))


def build_forecast(history: list[dict], *, esun: dict | None, institutions: list[dict],
                   days: int = 126, half_spread: Decimal = Decimal("0")) -> dict:
    """history：央行收盤（{"date","mid"}，由舊到新）。回傳每個營業日的中心與 50% 區間。"""
    days = max(1, min(int(days), MAX_DAYS))
    mids = [float(p["mid"]) for p in history if p.get("mid")]
    if len(mids) < 30:
        return {"available": False, "reason": "歷史資料不足，無法估計波動。", "points": []}
    last_close_date = date.fromisoformat(history[-1]["date"])
    sigma = daily_sigma(mids)
    use_esun = bool(esun) and date.fromisoformat(esun["date"]) > last_close_date
    if use_esun:
        base_date = date.fromisoformat(esun["date"])
        low0, high0 = float(esun["low"]), float(esun["high"])
        s0 = (low0 + high0) / 2
        base = {"date": esun["date"], "mid": _fmt(s0), "source": "esun"}
    else:
        base_date, s0 = last_close_date, mids[-1]
        base = {"date": history[-1]["date"], "mid": _fmt(s0), "source": "cbc_close"}

    paths = [(inst["name"], institution_path(inst)) for inst in institutions]
    anchors = {name: _interp(path, base_date) for name, path in paths}
    half = float(half_spread)

    def point(day: date, center: float, low: float, high: float, used: list[str]) -> dict:
        return {"date": day.isoformat(), "mid": _fmt(center), "low": _fmt(low), "high": _fmt(high),
                "ask": _fmt(center + half), "ask_low": _fmt(low + half), "ask_high": _fmt(high + half),
                "institutions": used}

    points = [point(base_date, s0, low0, high0, [])] if use_esun else []
    for h, day in enumerate(business_days(base_date, days), start=1):
        centers, used = [], []
        for name, path in paths:
            value, anchor = _interp(path, day), anchors[name]
            if value is not None and anchor:
                centers.append(s0 * value / anchor)
                used.append(name)
        center = sum(centers) / len(centers) if centers else s0
        stat = Z_50 * sigma * math.sqrt(h) * center
        spread = (max(centers) - min(centers)) / 2 if len(centers) > 1 else 0.0
        width = max(stat, spread)
        points.append(point(day, center, center - width, center + width, used))

    sources = []
    if use_esun:
        sources.append({"name": "玉山銀行 外匯市場每日評析", "kind": "daily", "published": esun["date"],
                        "detail": f"今日 USD/TWD {esun['low']}–{esun['high']}",
                        "url": esun.get("source_url") or esun.get("page_url")})
    for inst in institutions:
        sources.append({"name": inst["label"], "kind": "quarterly", "published": inst["published"],
                        "detail": "季末預測 " + "、".join(f"{d[:7]} {v}" for d, v in inst["points"][:4]),
                        "url": inst["source_url"]})
    sources.append({"name": "中央銀行 銀行間收盤匯率", "kind": "statistics", "published": history[-1]["date"],
                    "detail": f"近 {VOL_WINDOW} 營業日日波動 {sigma * 100:.3f}%",
                    "url": "https://data.gov.tw/dataset/7232"})
    return {
        "available": True, "confidence": "50%", "base": base, "points": points,
        "daily_sigma": f"{sigma:.6f}", "half_spread": _fmt(half),
        "sources": sources,
        "method": ("今天用玉山預測區間；之後的中心線取 ING、MUFG 季度預測相對今天的變動比例，"
                   "區間取「近一年波動的 50% 區間」與「機構預測分歧」較寬者。"),
        "disclaimer": "預測區間不是保證：實際匯率約有一半機會落在區間外。換匯計畫的分批規則不依這個預測。",
    }


def forecast_for(currency: str, history: dict, *, half_spread: Decimal, days: int = 126,
                 refresh: bool = True) -> dict:
    """router 用：history 是 rates.get_history 的結果（需有央行 mid）。"""
    if currency not in SUPPORTED or history.get("source") != "cbc":
        return {"currency": currency, "available": False, "points": [],
                "reason": "目前只有美元兌台幣、且需要央行真實歷史資料才提供預測區間。"}
    sources = load_sources()
    esun = refresh_esun() if refresh else sources.get("esun")
    result = build_forecast(history["points"], esun=esun, institutions=sources["institutions"],
                            days=days, half_spread=half_spread)
    return {"currency": currency, **result}
