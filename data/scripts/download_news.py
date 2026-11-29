"""下載匯率相關新聞。

1. GDELT DOC API：歷史新聞標題（給回測用的事件訊號），每月一個區間，遵守每 5 秒 1 次的限制。
2. GDELT timelinetone：每日新聞情緒分數。
3. Google News RSS：最近新聞（給 Demo 即時畫面用）。

輸出：raw/news/gdelt/<query>_<YYYYMM>.json、raw/news/gdelt_tone/<query>.json、raw/news/google/<query>.xml
用法：python3 download_news.py   （約 10 分鐘，可重跑，已下載的會跳過）
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "raw" / "news"
UA = {"User-Agent": "Mozilla/5.0 (research script)"}
START = (2024, 1)
GAP = 12  # 秒；GDELT 要求每 5 秒最多 1 次，留餘裕
TODAY = date.today()

GDELT_QUERIES = {
    "twd_en": '"Taiwan dollar"',
    "twd_zh": "新台幣 匯率",
    "fed_rate": '"Federal Reserve" (rate cut OR rate hike OR interest rate)',
    "usd_dollar": '"US dollar" (forex OR currency)',
}
GOOGLE_QUERIES = {
    "twd_rate": "新台幣 匯率",
    "fed": "聯準會 利率",
    "cbc": "央行 理監事會",
    "usd": "美元 走勢",
    "jpy": "日圓 匯率",
    "eur": "歐元 匯率",
}


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def months():
    y, m = START
    while (y, m) <= (TODAY.year, TODAY.month):
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        yield f"{y}{m:02d}", f"{y}{m:02d}01000000", f"{ny}{nm:02d}01000000"
        y, m = ny, nm


def gdelt_call(params: dict) -> bytes:
    url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        try:
            body = get(url)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            body = b"Please limit"
        time.sleep(GAP)
        if not body.startswith(b"Please limit"):
            return body
        time.sleep(30 * (attempt + 1))
    raise RuntimeError("rate limited")


def gdelt() -> None:
    out = RAW / "gdelt"
    out.mkdir(parents=True, exist_ok=True)
    for key, q in GDELT_QUERIES.items():
        for ym, s, e in months():
            p = out / f"{key}_{ym}.json"
            if p.exists() and p.stat().st_size > 0:
                continue
            try:
                body = gdelt_call({"query": q, "mode": "artlist", "format": "json",
                                   "maxrecords": 250, "sort": "datedesc",
                                   "startdatetime": s, "enddatetime": e})
                p.write_bytes(body)
                try:
                    n = len(json.loads(body).get("articles", []))
                except json.JSONDecodeError:
                    n = -1
                print(f"OK   gdelt {key} {ym}: {n} articles", flush=True)
            except Exception as ex:  # noqa: BLE001
                print(f"FAIL gdelt {key} {ym}: {ex}", flush=True)


def gdelt_tone() -> None:
    out = RAW / "gdelt_tone"
    out.mkdir(parents=True, exist_ok=True)
    s = f"{START[0]}{START[1]:02d}01000000"
    e = TODAY.strftime("%Y%m%d") + "000000"
    for key, q in GDELT_QUERIES.items():
        p = out / f"{key}.json"
        if p.exists() and p.stat().st_size > 0:
            continue
        try:
            p.write_bytes(gdelt_call({"query": q, "mode": "timelinetone", "format": "json",
                                      "startdatetime": s, "enddatetime": e}))
            print(f"OK   tone {key}", flush=True)
        except Exception as ex:  # noqa: BLE001
            print(f"FAIL tone {key}: {ex}", flush=True)


def google() -> None:
    out = RAW / "google"
    out.mkdir(parents=True, exist_ok=True)
    for key, q in GOOGLE_QUERIES.items():
        url = ("https://news.google.com/rss/search?"
               + urllib.parse.urlencode({"q": q, "hl": "zh-TW", "gl": "TW", "ceid": "TW:zh-Hant"}))
        body = get(url)
        (out / f"{key}.xml").write_bytes(body)
        print(f"OK   google {key}: {body.count(b'<item>')} items", flush=True)
        time.sleep(1)


if __name__ == "__main__":
    google()
    gdelt_tone()
    gdelt()
