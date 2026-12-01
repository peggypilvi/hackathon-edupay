"""測試不連外網：B 的銀行牌告抓取在測試中關閉（個別測試以假 fetcher 驗證）。"""

import os

os.environ["BANK_RATES_MODE"] = "off"
