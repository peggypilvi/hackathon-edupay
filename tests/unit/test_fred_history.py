"""C 的歷史匯率改用 FRED DEXTAUS 快照（B 代改，見 DECISIONS「B 代改：智慧換匯接上 FRED」）。"""

from decimal import Decimal

from app.modules.fx import fred, rates
from app.modules.fx.strategy import volatility_range


def test_parse_csv_skips_holidays():
    text = "observation_date,DEXTAUS\n2026-11-20,32.9700\n2026-11-21,.\n2026-11-23,32.8700\n"
    assert fred.parse_csv(text) == [{"date": "2026-11-20", "mid": "32.9700"},
                                    {"date": "2026-11-23", "mid": "32.8700"}]


def test_snapshot_is_real_and_long_enough():
    data = fred.snapshot_path("USD")
    assert data.is_file()
    snap = rates._load_fred("USD")
    assert snap["series"] == "DEXTAUS" and len(snap["points"]) > 1000   # 約五年，夠畫「5 年」


def test_history_uses_fred_mid_plus_half_bank_spread(monkeypatch):
    monkeypatch.setenv("FX_HISTORY_SOURCE", "fred")
    board = {"currency": "USD", "bid": "32.90", "ask": "33.10", "source": "bank_board_average"}
    history = rates.history_for(board, "USD", days=60)
    last = history["points"][-1]
    assert history["is_mock"] is False and history["source"] == "fred"
    assert len(history["points"]) == 60
    # 不平移：賣出價估計 = FRED 中價 + 價差的一半（0.1）
    assert Decimal(last["ask"]) == Decimal(last["mid"]) + Decimal("0.1")
    assert Decimal(last["bid"]) == Decimal(last["mid"]) - Decimal("0.1")
    assert history["data_until"] == last["date"] and "FRED" in history["note"]
    assert volatility_range(history["points"], board["ask"])["available"] is True


def test_synthetic_switch_keeps_old_behaviour(monkeypatch):
    monkeypatch.setenv("FX_HISTORY_SOURCE", "synthetic")
    history = rates.get_history("USD", 90)
    assert history["is_mock"] is True and history["source"] == "synthetic"
