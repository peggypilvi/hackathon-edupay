"""中央銀行「銀行間市場新臺幣對美元收盤匯率」：智慧換匯的歷史走勢與統計區間（B 代改，2026-12-04）。

來源：政府資料開放平臺 data.gov.tw/dataset/7232，央行 Open Data API（不需帳號或 key）。
每一營業日 16:00–17:00 公布當天收盤價（台北外匯經紀公司），只落後一天以內。
銀行間收盤價接近市場中價，畫圖與算區間時加上目前銀行牌告買賣價差的一半，換成「銀行賣出價估計」。

repo 內有快照（`history_usd_cbc.json`），沒網路也能 demo；API 執行時每 6 小時最多重抓一次
（`rates.refresh_history`，只在唯讀的 GET /fx/history 觸發）。手動更新（在 backend/ 下）：

    python -m app.modules.fx.cbc
"""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API_URL = "https://cpx.cbc.gov.tw/api/OpenData/FTDOpenData_Day"
PAGE_URL = "https://data.gov.tw/dataset/7232"
PROVIDER = "中央銀行（銀行間收盤匯率）"
SUPPORTED = {"USD"}  # 央行這份資料只有新臺幣對美元
START = "2021-11-01"  # 約五年，夠畫「5 年」


def snapshot_path(currency: str) -> Path:
    return Path(__file__).parent / f"history_{currency.lower()}_cbc.json"


def parse(payload: list[dict], start: str = START) -> list[dict]:
    """[{"日期": "20261203", "NTD_USD": "32.946"}] → [{"date": "2026-12-03", "mid": "32.946"}]；空值略過。"""
    points = []
    for row in payload:
        raw, value = str(row.get("日期", "")), str(row.get("NTD_USD", "")).strip()
        if len(raw) != 8 or not value or value in ("-", "."):
            continue
        day = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        if day >= start:
            points.append({"date": day, "mid": value})
    return sorted(points, key=lambda p: p["date"])


def fetch(currency: str = "USD", *, timeout: float = 20.0) -> dict:
    if currency not in SUPPORTED:
        raise ValueError(f"央行收盤匯率沒有 {currency}")
    request = urllib.request.Request(API_URL, headers={"User-Agent": "edupay-hackathon-demo"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 固定 https
        points = parse(json.loads(response.read().decode("utf-8")))
    if not points:
        raise ValueError("央行 API 沒有回傳資料")
    return {"currency": currency, "series": "NTD_USD", "provider": PROVIDER, "source_url": PAGE_URL,
            "description": "銀行間市場新臺幣對美元收盤匯率（台幣／每美元）",
            "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "points": points}


def save(data: dict) -> None:
    snapshot_path(data["currency"]).write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    for currency in sorted(SUPPORTED):
        data = fetch(currency)
        save(data)
        print(f"{currency}: {len(data['points'])} 筆，{data['points'][0]['date']} – {data['points'][-1]['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
