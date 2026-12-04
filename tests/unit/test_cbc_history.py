"""C 的歷史匯率改用央行銀行間收盤匯率（B 代改，見 DECISIONS「B 代改：智慧換匯接上真實歷史匯率」）。"""

from decimal import Decimal

from app.modules.fx import cbc, rates
from app.modules.fx.strategy import volatility_range

BOARD = {"currency": "USD", "bid": "32.90", "ask": "33.10", "source": "bank_board_average"}


def test_parse_converts_dates_and_skips_blank():
    payload = [{"日期": "20211029", "NTD_USD": "27.9"}, {"日期": "20261202", "NTD_USD": "32.991"},
               {"日期": "20261203", "NTD_USD": ""}, {"日期": "20261201", "NTD_USD": "32.943"}]
    assert cbc.parse(payload) == [{"date": "2026-12-01", "mid": "32.943"},
                                  {"date": "2026-12-02", "mid": "32.991"}]


def test_snapshot_is_real_and_long_enough():
    snap = rates._load_snapshot("USD")
    assert snap["series"] == "NTD_USD" and len(snap["points"]) > 1000   # 約五年，夠畫「5 年」


def test_history_uses_close_plus_half_bank_spread(monkeypatch):
    monkeypatch.setenv("FX_HISTORY_SOURCE", "cbc")
    monkeypatch.setattr(rates, "_live_history", {})
    history = rates.history_for(BOARD, "USD", days=60)
    last = history["points"][-1]
    assert history["is_mock"] is False and history["source"] == "cbc" and len(history["points"]) == 60
    assert Decimal(last["ask"]) == (Decimal(last["mid"]) + Decimal("0.1")).quantize(Decimal("0.0001"))   # 不平移
    assert history["data_until"] == last["date"] and "中央銀行" in history["note"]
    assert volatility_range(history["points"], BOARD["ask"])["available"] is True


def test_refresh_uses_new_data_and_throttles(monkeypatch):
    monkeypatch.setenv("FX_HISTORY_SOURCE", "cbc")
    monkeypatch.setenv("FX_HISTORY_REFRESH", "on")
    monkeypatch.setattr(rates, "_live_history", {})
    calls = []

    def fake(currency, timeout):
        calls.append(currency)
        return {"currency": "USD", "series": "NTD_USD", "provider": cbc.PROVIDER, "source_url": cbc.PAGE_URL,
                "downloaded_at": "x", "points": [{"date": "2026-12-04", "mid": "33.000"},
                                                 {"date": "2026-12-05", "mid": "33.100"}]}
    assert rates.refresh_history("USD", fetch=fake, now=1000.0) is True
    assert rates.history_for(BOARD, "USD")["data_until"] == "2026-12-05"
    assert rates.refresh_history("USD", fetch=fake, now=1000.0 + 3600) is False   # 6 小時內不重抓
    assert calls == ["USD"]


def test_refresh_failure_keeps_snapshot(monkeypatch):
    monkeypatch.setenv("FX_HISTORY_SOURCE", "cbc")
    monkeypatch.setenv("FX_HISTORY_REFRESH", "on")
    monkeypatch.setattr(rates, "_live_history", {})

    def broken(currency, timeout):
        raise OSError("offline")
    assert rates.refresh_history("USD", fetch=broken, now=1.0) is False
    assert rates.history_for(BOARD, "USD")["data_until"] == rates._load_snapshot("USD")["points"][-1]["date"]


def test_synthetic_switch_keeps_old_behaviour(monkeypatch):
    monkeypatch.setenv("FX_HISTORY_SOURCE", "synthetic")
    assert rates.get_history("USD", 90)["source"] == "synthetic"
