"""抓華南銀行官網公開的當下牌告匯率與存款利率（官網頁面自己呼叫的公開 JSON）。

華南的「歷史匯率」查詢需要驗證碼，不抓；改成每天跑一次這支累積快照。
輸出：raw/hncb/<YYYY-MM-DD>/{fx_board,ntd_deposit_rate,fx_deposit_rate}.json
      raw/hncb/fx_board_history.csv（每次執行追加，累積成歷史）
"""
import csv
import json
import time
import urllib.request
from datetime import date
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "raw" / "hncb"
UA = {"User-Agent": "Mozilla/5.0"}
ENDPOINTS = {
    "fx_board": "/hncb/rest/exRate/all",        # 牌告匯率（即期、現金、遠期）
    "ntd_deposit_rate": "/hncb/rest/inRateTW/imm",  # 台幣存款利率
    "fx_deposit_rate": "/hncb/rest/inRate/imm",     # 外幣存款利率
}


def get(path: str) -> bytes:
    url = f"https://www.hncb.com.tw{path}"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except TimeoutError:
            if attempt == 2:
                raise
            time.sleep(5)
    raise RuntimeError("unreachable")


def main() -> None:
    day = RAW / date.today().isoformat()
    day.mkdir(parents=True, exist_ok=True)
    for name, path in ENDPOINTS.items():
        body = get(path)
        (day / f"{name}.json").write_bytes(body)
        print(f"OK   hncb {name}: {len(json.loads(body))} rows")
        time.sleep(1)

    rows = json.loads((day / "fx_board.json").read_bytes())
    hist = RAW / "fx_board_history.csv"
    new = not hist.exists()
    with open(hist, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "time", "cur_id", "desc_chi", "desc_eng", "type", "buy", "sell"])
        for r in rows:
            w.writerow([r.get("DATE"), r.get("TIME"), r.get("CUR_ID"), r.get("DESC_CHI"),
                        r.get("DESC_ENG"), r.get("TYPE"), r.get("BUY_AMT_BOARD"), r.get("SELL_AMT_BOARD")])


if __name__ == "__main__":
    main()
