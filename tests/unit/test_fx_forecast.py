"""美元兌台幣預測區間：玉山每日＋ING／MUFG 季度＋歷史波動（fx-forecast 分支，見 DECISIONS）。"""

import math
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app
from app.modules.fx import forecast, rates

ESUN_TEXT = """財務金融事業總處 Financial Market Group
外匯市場每日評析 12/4/2026
今日匯率預測
 預測方向 預測區間 短評
USD/TWD  ▼ 32.880-32.960
外資昨買超台股
EUR/USD  ▼ 1.0750-1.0840
"""


def _history(n=300, start=32.0, step=0.001):
    """每個營業日一筆的合成中價，最後一天 2026-12-03（週四）。"""
    days = list(reversed(forecast.business_days(date(2025, 1, 1), 2000)))
    days = [d for d in days if d <= date(2026, 12, 3)][:n][::-1]
    return [{"date": d.isoformat(), "mid": f"{start + (i % 7 - 3) * step:.4f}"} for i, d in enumerate(days)]


INST = [
    {"name": "A", "label": "A", "published": "2026-12-01", "source_url": "u",
     "ref": {"date": "2026-11-30", "spot": "33.00"}, "points": [["2027-03-31", "32.00"]]},
    {"name": "B", "label": "B", "published": "2026-12-01", "source_url": "u",
     "ref": {"date": "2026-11-30", "spot": "33.00"}, "points": [["2026-12-31", "33.00"], ["2027-12-31", "33.00"]]},
]
ESUN = {"date": "2026-12-04", "low": "32.880", "high": "32.960", "direction": "down"}


def test_parse_esun_reads_usd_twd_row():
    assert forecast.parse_esun(ESUN_TEXT) == {"date": "2026-12-04", "low": "32.880", "high": "32.960",
                                              "direction": "down"}
    assert forecast.parse_esun("沒有表格") is None
    assert forecast.parse_esun("外匯市場每日評析 12/4/2026 USD/TWD ▲ 1.0750-1.0840") is None  # 不是台幣價位


def test_today_point_is_esun_range_and_path_starts_there():
    result = forecast.build_forecast(_history(), esun=ESUN, institutions=INST, days=60,
                                     half_spread=Decimal("0.05"))
    first, second = result["points"][:2]
    assert result["base"] == {"date": "2026-12-04", "mid": "32.9200", "source": "esun"}
    assert (first["date"], first["low"], first["high"]) == ("2026-12-04", "32.8800", "32.9600")
    assert first["ask"] == "32.9700"   # 中價＋半價差
    assert second["date"] == "2026-12-07" and abs(float(second["mid"]) - 32.92) < 0.02   # 接在今天，不跳


def test_center_uses_relative_change_and_width_is_max_of_stat_and_disagreement():
    history = _history()
    result = forecast.build_forecast(history, esun=ESUN, institutions=INST, days=90)
    sigma = float(result["daily_sigma"])
    for h, p in enumerate(result["points"]):
        if h == 0 or p["date"] > "2027-03-31":
            continue
        mid, low, high = (float(p[k]) for k in ("mid", "low", "high"))
        assert p["institutions"] == ["A", "B"]
        assert high - mid == pytest.approx(mid - low, abs=2e-4)
        assert high - mid >= forecast.Z_50 * sigma * math.sqrt(h) * mid - 2e-4
    # A 預期 3 個月跌約 3%、B 持平 → 中心約跌 1.5%，分歧主導寬度
    end = next(p for p in result["points"] if p["date"] == "2027-03-31")
    assert float(end["mid"]) == pytest.approx(32.92 * (1 - 0.0303 / 2), abs=0.03)
    assert float(end["high"]) - float(end["mid"]) == pytest.approx(32.92 * 0.0303 / 2, abs=0.03)


def test_without_esun_starts_from_last_close_and_stops_using_expired_institution():
    history = _history()
    result = forecast.build_forecast(history, esun=None, institutions=INST, days=200)
    assert result["base"]["source"] == "cbc_close" and result["points"][0]["date"] == "2026-12-04"
    late = result["points"][-1]
    assert late["date"] > "2027-03-31" and late["institutions"] == ["B"]   # A 只到 3 月底，不外推


def test_stale_esun_older_than_close_is_ignored():
    old = {**ESUN, "date": "2026-12-03"}
    result = forecast.build_forecast(_history(), esun=old, institutions=INST, days=5)
    assert result["base"]["source"] == "cbc_close"


def test_latest_esun_walks_back_over_weekend():
    seen = []

    def fake(day):
        seen.append(day)
        return {**ESUN, "date": day.isoformat()} if day == date(2026, 12, 4) else None

    assert forecast.latest_esun(date(2026, 12, 6), fetch=fake)["date"] == "2026-12-04"
    assert date(2026, 12, 6) not in seen and date(2026, 12, 5) not in seen   # 週末不抓


def test_refresh_falls_back_to_snapshot(monkeypatch):
    monkeypatch.setenv("FX_FORECAST_REFRESH", "on")
    monkeypatch.setattr(forecast, "_live_esun", None)

    def boom(day):
        raise TimeoutError

    snap = forecast.load_sources()["esun"]
    assert forecast.refresh_esun(fetch=boom, now=1.0, today=date(2026, 12, 4)) == snap
    monkeypatch.setattr(forecast, "_live_esun", None)
    newer = {**ESUN, "date": "2026-12-07"}
    got = forecast.refresh_esun(fetch=lambda d: newer if d == date(2026, 12, 7) else None, now=2.0,
                                today=date(2026, 12, 7))
    assert got["date"] == "2026-12-07" and got["page_url"] == forecast.ESUN_PAGE


def test_snapshot_sources_are_real_and_dated():
    sources = forecast.load_sources()
    names = {i["name"] for i in sources["institutions"]}
    assert names == {"ING", "MUFG"}
    for inst in sources["institutions"]:
        assert inst["source_url"].startswith("https://") and inst["published"] <= "2026-12-04"


def test_real_snapshot_forecast_is_narrow_enough(monkeypatch):
    monkeypatch.setenv("FX_HISTORY_SOURCE", "cbc")
    monkeypatch.setattr(rates, "_live_history", {})
    history = rates.get_history("USD", 1500, half_spread=Decimal("0.05"))
    result = forecast.forecast_for("USD", history, half_spread=Decimal("0.05"), days=126, refresh=False)
    assert result["available"] and result["base"]["source"] == "esun"
    three_months = result["points"][63]
    assert float(three_months["high"]) - float(three_months["low"]) < 1.0   # 3 個月區間小於 1 元


@pytest.fixture
def client():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def database():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[database_session] = database
    try:
        with TestClient(app) as c:
            assert c.get("/api/v1/session").status_code == 200
            yield c
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_forecast_api(client, monkeypatch):
    assert client.get("/api/v1/fx/forecast").json()["data"]["available"] is False   # 測試預設合成序列
    monkeypatch.setenv("FX_HISTORY_SOURCE", "cbc")
    monkeypatch.setenv("FX_HISTORY_REFRESH", "off")
    monkeypatch.setattr(rates, "_live_history", {})
    data = client.get("/api/v1/fx/forecast?days=20").json()["data"]
    assert data["available"] and len(data["points"]) == 21 and data["confidence"] == "50%"
    assert {s["kind"] for s in data["sources"]} == {"daily", "quarterly", "statistics"}
