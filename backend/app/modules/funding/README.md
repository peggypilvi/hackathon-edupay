# backend/app/modules/funding（B：F3、F4）

純計算函式，不碰 DB，可直接 import 使用。金額輸入用字串或 Decimal，輸出 `to_dict()` 為契約格式（金額字串）。

| 函式 | 用途 |
| --- | --- |
| `allocate_funds(obligations, accounts, rates=None, *, deductions, connections, selected_account_ids, revision)` | 既有同幣別存款分配給款項，回傳 allocations 與 gaps（POST /funding/allocate） |
| `summarize_funding(accounts, connections)` | 各幣別存款合計與信用卡額度（GET /funding/summary） |
| `calculate_cashflow(snapshot, fx_ranges, *, start, months=12)` | 12 個月現金流、缺口、含預期收入情境（GET /cashflow） |
| `money.latest_send_date(due_date, business_days=5)` | 最晚匯出日，只排除週末 |

測試：`tests/unit/test_b_engine.py`。API router、DB 表尚未實作。

## API（F3）

| Method / path | 說明 |
|---|---|
| `GET /api/v1/accounts` | 目前使用者的所有帳戶，含 `status`（連結撤銷／過期時非 active） |
| `POST /api/v1/accounts` | 新增手動帳戶；金額用字串，拒絕 JSON number |
| `PATCH/DELETE /api/v1/accounts/{id}` | 只限手動帳戶；連結帳戶回 409 |
| `GET /api/v1/connections` | 連結清單 |
| `POST /api/v1/connections/mock` | `{bank_code: "MOCK_BANK_A"\|"MOCK_BANK_B", consent: true}`，產生合成帳戶 |
| `DELETE /api/v1/connections/{id}` | 撤銷授權；帳戶保留但不再計入可用資金 |
| `GET /api/v1/funding/summary` | 各幣別可用存款、信用卡額度（不算資產）、排除的帳戶 |

| `POST /api/v1/funding/allocate` | `{selected_account_ids?}`；款項與帳戶從伺服器讀 |
| `GET /api/v1/cashflow?months=12` | 未來 N 個月現金流與缺口 |
| `GET /api/v1/obligations/{id}/options` | 付款方式比較（排名＋不可行原因＋`selection`） |
| `PUT /api/v1/obligations/{id}/selected-option` | `{option_id, expected_revision}`；伺服器重算後存選定快照 |
| `DELETE /api/v1/obligations/{id}/selected-option` | 取消選擇 |

匯率／付款規則暫用 `fixtures/demo.json`，等 C 的 `get_rates`。使用者由 `request.state.user_id` 決定（見 `auth.py`），需要 D 的 session 寫入。

## 給其他模組

- `funding_snapshot(session, user_id)` → `{available_twd, funding_revision}`：D 的 H2 建草稿時檢查餘額與版本。
- `lock_funding_snapshot(session, user_id)`：同上但先鎖住資金版本列（確認交易用，呼叫端 commit）。
- 帳戶／連結任何變動，`funding_revision` 都會 +1；計算端點的 data 也帶 `funding_revision`。
- `/obligations/{id}/options` 會帶入 D 的華南模擬優惠（`huanan.quotes.mock_offers`），回應附 `huanan_linked`、`partner_offer`；規則見 DECISIONS「付款比較的華南方案顯示規則」。
- `get_selection(session, user_id, obligation_id)`：A 算最晚匯出日、D 建 H2 草稿用的選定方案快照（沒選為 None）。
