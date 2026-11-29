# backend/app/modules/funding（B：F3、F4）

純計算函式，不碰 DB，可直接 import 使用。金額輸入用字串或 Decimal，輸出 `to_dict()` 為契約格式（金額字串）。

| 函式 | 用途 |
| --- | --- |
| `allocate_funds(obligations, accounts, rates=None, *, deductions, connections, selected_account_ids, revision)` | 既有同幣別存款分配給款項，回傳 allocations 與 gaps（POST /funding/allocate） |
| `summarize_funding(accounts, connections)` | 各幣別存款合計與信用卡額度（GET /funding/summary） |
| `calculate_cashflow(snapshot, fx_ranges, *, start, months=12)` | 12 個月現金流、缺口、含預期收入情境（GET /cashflow） |
| `money.latest_send_date(due_date, business_days=5)` | 最晚匯出日，只排除週末 |

測試：`tests/unit/test_b_engine.py`。API router、DB 表尚未實作。
