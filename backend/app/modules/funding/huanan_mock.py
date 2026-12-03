"""華南銀行帳戶 API（模擬）：假設華南導入 EduPay 後，使用者同意授權就能取得的資料。

全部是合成資料（is_mock），不連任何真實銀行。欄位比手動輸入完整，示範「連結華南就不用自己填」：
- 帳戶：台幣活存、美元活存（含平均買入成本）、美元定存（未到期，示範提前解約估算）、台幣定存、信用卡
  （已開啟國外交易、結帳日／繳款日）。
- 交易明細：每個帳戶近幾個月的合成交易；美元活存的平均成本由換匯紀錄算出。
- 匯率：華南官網牌告是真實公開資料，由 optimizer.bank_rates 抓取（不在這裡）。
"""

from __future__ import annotations

from decimal import Decimal

BANK_CODE = "HNCB"
PROVIDER = "華南銀行帳戶 API（模擬）"
SCOPES = ["accounts:read", "balances:read", "transactions:read", "cards:read", "deposits:read"]

# 美元活存的換匯紀錄（平均成本由此計算）
USD_PURCHASES = [
    {"date": "2026-03-10", "amount": "1000", "rate": "31.20"},
    {"date": "2026-07-08", "amount": "1000", "rate": "32.40"},
    {"date": "2026-10-20", "amount": "500", "rate": "32.80"},
]


def average_cost(purchases: list[dict]) -> Decimal:
    """加權平均買入成本（台幣／每單位外幣）。"""
    units = sum(Decimal(p["amount"]) for p in purchases)
    cost = sum(Decimal(p["amount"]) * Decimal(p["rate"]) for p in purchases)
    return (cost / units).quantize(Decimal("0.0001")) if units else Decimal("0")


ACCOUNTS: list[dict] = [
    {"external_id": "HN-TWD-01", "type": "deposit", "currency": "TWD", "balance": "280000",
     "nickname": "華南 活期儲蓄", "reserved_amount": "30000",
     "interest_rate": "0.0060"},
    {"external_id": "HN-USD-01", "type": "fx_deposit", "currency": "USD", "balance": "2500",
     "nickname": "華南 外幣活存（美元）", "avg_cost_rate": str(average_cost(USD_PURCHASES)),
     "interest_rate": "0.0150"},
    {"external_id": "HN-USDTD-01", "type": "savings", "currency": "USD", "balance": "5000",
     "nickname": "華南 美元一年期定存", "start_date": "2026-06-15", "maturity_date": "2027-06-15",
     "interest_rate": "0.04", "auto_renew": False, "avg_cost_rate": "32.10"},
    {"external_id": "HN-TD-01", "type": "savings", "currency": "TWD", "balance": "200000",
     "nickname": "華南 一年期定存", "start_date": "2026-03-15", "maturity_date": "2027-03-15",
     "interest_rate": "0.017", "auto_renew": False},
    {"external_id": "HN-CARD-01", "type": "credit_card", "currency": "TWD", "balance": "0",
     "available_amount": "200000", "nickname": "華南 信用卡（模擬）", "card_fee_rate": "0.015",
     "card_reward_rate": "0.01", "statement_day": 5, "payment_due_day": 20, "foreign_txn_enabled": True},
]

TRANSACTIONS: dict[str, list[dict]] = {
    "HN-TWD-01": [
        {"date": "2026-11-28", "description": "家長轉入（生活費）", "amount": "30000", "currency": "TWD"},
        {"date": "2026-11-20", "description": "信用卡自動扣繳", "amount": "-12850", "currency": "TWD"},
        {"date": "2026-11-05", "description": "獎學金入帳（模擬）", "amount": "50000", "currency": "TWD"},
        {"date": "2026-10-20", "description": "台幣轉美元（換匯 500 美元）", "amount": "-16400", "currency": "TWD"},
        {"date": "2026-10-01", "description": "打工薪資", "amount": "18000", "currency": "TWD"},
    ],
    "HN-USD-01": [
        {"date": "2026-10-20", "description": "台幣換入美元 @32.80", "amount": "500", "currency": "USD"},
        {"date": "2026-07-08", "description": "台幣換入美元 @32.40", "amount": "1000", "currency": "USD"},
        {"date": "2026-03-10", "description": "台幣換入美元 @31.20", "amount": "1000", "currency": "USD"},
    ],
    "HN-USDTD-01": [
        {"date": "2026-06-15", "description": "美元定存起存（一年期 4.00%）", "amount": "5000", "currency": "USD"},
    ],
    "HN-TD-01": [
        {"date": "2026-03-15", "description": "台幣定存起存（一年期 1.70%）", "amount": "200000", "currency": "TWD"},
    ],
    "HN-CARD-01": [
        {"date": "2026-11-26", "description": "海外網購（USD 120.00）", "amount": "-3990", "currency": "TWD"},
        {"date": "2026-11-12", "description": "機票（國外航空公司，USD 260.00）", "amount": "-8630", "currency": "TWD"},
        {"date": "2026-11-05", "description": "本期帳單結帳", "amount": "0", "currency": "TWD"},
    ],
}


def profile() -> dict:
    """連結後回給前端的「這次從華南拿到什麼」說明。"""
    return {"provider": PROVIDER, "scopes": SCOPES, "is_mock": True,
            "items": ["台幣活存（含保留金額、活存利率）", "美元活存與換匯紀錄（平均成本、活存利率）",
                      "美元定存（起存日、到期日、利率）", "台幣定存", "信用卡（額度、結帳日、繳款日、國外交易設定）",
                      "各帳戶近期交易明細"],
            "note": "華南的即期牌告是官網公開資料，由系統每 15 分鐘自動更新；帳戶、利率與交易明細為模擬資料。"}


def transactions(external_id: str | None) -> list[dict]:
    return [dict(t) for t in TRANSACTIONS.get(external_id or "", [])]
