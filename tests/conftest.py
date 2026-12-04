"""測試不連外網：B 的銀行牌告抓取在測試中關閉（個別測試以假 fetcher 驗證）。

C 的歷史匯率在測試中用合成序列，讓既有數字固定；FRED 快照另有測試（test_fred_history.py）。
"""

import os

os.environ["BANK_RATES_MODE"] = "off"
os.environ["FX_HISTORY_SOURCE"] = "synthetic"
