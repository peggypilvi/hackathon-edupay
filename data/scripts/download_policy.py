"""下載央行與 Fed 的政策資料。

輸出：
  raw/cbc/fx_daily_BP01D01.json      台灣央行：各通貨對美元日匯率（1993 起，銀行間 16:00）
  raw/cbc/fx_daily.csv               同上轉 CSV
  raw/cbc/press_releases.xml         台灣央行新聞稿 RSS（含全文，含理監事會決議）
  raw/fed/fomc_calendar.csv          FOMC 會議日程（2021 起，含未來會議）
  raw/fed/statements/*.html          FOMC 會後聲明原文
  raw/fed/press_monetary.xml         Fed 貨幣政策新聞 RSS
"""
import csv
import json
import re
import time
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "raw"
UA = {"User-Agent": "Mozilla/5.0 (research script)"}


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def cbc() -> None:
    out = RAW / "cbc"
    out.mkdir(parents=True, exist_ok=True)
    body = get("https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=BP01D01")
    (out / "fx_daily_BP01D01.json").write_bytes(body)
    d = json.loads(body)
    cols = [c["data"].strip() for c in d["data"]["structure"]["Table1"]]
    with open(out / "fx_daily.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date"] + cols)
        for row in d["data"]["dataSets"]:
            date = f"{row[0][:4]}-{row[0][4:6]}-{row[0][6:]}"
            w.writerow([date] + ["" if v == "-" else v for v in row[1:]])
    print(f"OK   cbc fx_daily      {len(d['data']['dataSets'])} rows, last {d['data']['dataSets'][-1][0]}")

    rss = get("https://www.cbc.gov.tw/tw/rss-302-1.xml")
    (out / "press_releases.xml").write_bytes(rss)
    print(f"OK   cbc press RSS     {rss.count(b'<item>')} items")


def fed() -> None:
    out = RAW / "fed"
    (out / "statements").mkdir(parents=True, exist_ok=True)
    (out / "press_monetary.xml").write_bytes(get("https://www.federalreserve.gov/feeds/press_monetary.xml"))

    html = get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm").decode("utf-8", "replace")
    # 依年度區塊切開，抓每場會議月份與日期
    rows = []
    for ym in re.finditer(r"(\d{4}) FOMC Meetings(.*?)(?=\d{4} FOMC Meetings|$)", html, re.S):
        year, block = ym.group(1), ym.group(2)
        for m in re.finditer(
            r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)<(.*?)(?=fomc-meeting__month|$)',
            block, re.S):
            month, days, rest = m.group(1).strip(), m.group(2).strip(), m.group(3)
            stmt = re.search(r"monetary(\d{8})a\.htm", rest)
            rows.append({
                "year": year,
                "month": month,
                "days": days.rstrip("*"),
                "has_sep": "yes" if days.endswith("*") else "no",  # * = 有經濟預測摘要（點陣圖）
                "statement_date": stmt.group(1) if stmt else "",
            })
    with open(out / "fomc_calendar.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["year", "month", "days", "has_sep", "statement_date"])
        w.writeheader()
        w.writerows(rows)
    print(f"OK   fomc calendar     {len(rows)} meetings")

    n = 0
    for r in rows:
        d = r["statement_date"]
        if not d:
            continue
        p = out / "statements" / f"{d}.html"
        if p.exists():
            continue
        p.write_bytes(get(f"https://www.federalreserve.gov/newsevents/pressreleases/monetary{d}a.htm"))
        n += 1
        time.sleep(0.5)
    print(f"OK   fomc statements   {n} downloaded")


if __name__ == "__main__":
    cbc()
    fed()
