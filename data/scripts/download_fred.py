"""下載 FRED（美國聖路易聯準銀行）公開時間序列，不需 API key。

用法：python3 download_fred.py
輸出：data/raw/fred/<SERIES>.csv（欄位 observation_date,<SERIES>）
"""
import time
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "raw" / "fred"
START = "2010-01-01"

SERIES = {
    # 匯率（日資料，Fed H.10，紐約中午買入價）
    "DEXTAUS": "新台幣 / 美元",
    "DEXJPUS": "日圓 / 美元",
    "DEXUSEU": "美元 / 歐元",
    "DEXUSUK": "美元 / 英鎊",
    "DEXUSAL": "美元 / 澳幣",
    "DEXCAUS": "加幣 / 美元",
    "DEXCHUS": "人民幣 / 美元",
    "DEXKOUS": "韓元 / 美元",
    "DEXSZUS": "瑞士法郎 / 美元",
    "DEXSIUS": "新加坡幣 / 美元",
    "DEXHKUS": "港幣 / 美元",
    "DTWEXBGS": "美元廣義指數",
    # 美國利率
    "DFF": "聯邦資金有效利率（日）",
    "DFEDTARU": "聯邦資金目標上限",
    "DFEDTARL": "聯邦資金目標下限",
    "SOFR": "SOFR 隔夜利率",
    "DGS3MO": "美債 3 個月殖利率",
    "DGS2": "美債 2 年殖利率",
    "DGS10": "美債 10 年殖利率",
    # 市場情緒與總經（月資料為主）
    "VIXCLS": "VIX 波動率指數",
    "CPIAUCSL": "美國 CPI（月）",
    "UNRATE": "美國失業率（月）",
    "PAYEMS": "非農就業人數（月）",
    # 其他國家利率（月，OECD）
    "IR3TIB01JPM156N": "日本 3 個月銀行間利率",
    "IR3TIB01GBM156N": "英國 3 個月銀行間利率",
    "IR3TIB01EZM156N": "歐元區 3 個月銀行間利率",
    "IR3TIB01AUM156N": "澳洲 3 個月銀行間利率",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for sid, name in SERIES.items():
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={START}"
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = r.read()
            (OUT / f"{sid}.csv").write_bytes(body)
            rows = body.count(b"\n") - 1
            print(f"OK   {sid:18s} {rows:6d} rows  {name}")
        except Exception as e:  # noqa: BLE001
            print(f"FAIL {sid:18s} {e}")
        time.sleep(0.5)


if __name__ == "__main__":
    main()
