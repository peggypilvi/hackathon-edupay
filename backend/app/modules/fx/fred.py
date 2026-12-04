"""FRED 美元兌台幣歷史序列（DEXTAUS）的快照與更新腳本。

DEXTAUS：聯準會 H.10，每個美國營業日紐約中午的買入匯率（台幣／每美元），屬市場中價，
約落後一到兩週公布。不需帳號或 API key（DECISIONS「C 回覆：重規劃事件與換匯分工」第 3 點）。

快照放在 repo（`history_usd_fred.json`），demo 不依賴現場網路。更新（在 backend/ 下）：

    python -m app.modules.fx.fred
"""

from __future__ import annotations

import csv
import io
import json
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

SERIES = {"USD": "DEXTAUS"}
CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={start}"
PAGE_URL = "https://fred.stlouisfed.org/series/{series}"
SNAPSHOT_DIR = Path(__file__).parent
START = date(2021, 11, 1)  # 約五年，夠畫「5 年」區間


def snapshot_path(currency: str) -> Path:
    return SNAPSHOT_DIR / f"history_{currency.lower()}_fred.json"


def parse_csv(text: str) -> list[dict]:
    """FRED CSV 的缺值是 "."（美國假日），直接略過，不補值。"""
    points = []
    for row in csv.DictReader(io.StringIO(text)):
        day = row.get("observation_date") or row.get("DATE")
        value = next((v for k, v in row.items() if k not in ("observation_date", "DATE")), "")
        if day and value and value != ".":
            points.append({"date": day, "mid": value})
    return points


def fetch(currency: str = "USD", *, start: date = START, timeout: float = 20.0) -> dict:
    series = SERIES[currency]
    request = urllib.request.Request(CSV_URL.format(series=series, start=start.isoformat()),
                                     headers={"User-Agent": "edupay-hackathon-demo"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 固定 https
        points = parse_csv(response.read().decode("utf-8"))
    if not points:
        raise ValueError("FRED 回傳沒有資料")
    return {"currency": currency, "series": series, "provider": "FRED（St. Louis Fed）",
            "source_url": PAGE_URL.format(series=series),
            "description": "紐約中午買入匯率（市場中價），台幣／每美元",
            "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "points": points}


def main() -> int:
    for currency in SERIES:
        data = fetch(currency)
        snapshot_path(currency).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                                           encoding="utf-8")
        print(f"{currency}: {len(data['points'])} 筆，{data['points'][0]['date']} – {data['points'][-1]['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
