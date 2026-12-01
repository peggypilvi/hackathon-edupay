# backend/app/modules/funding（B：F3、F4）

純計算函式，不碰 DB，可直接 import 使用。金額輸入用字串或 Decimal，輸出 `to_dict()` 為契約格式（金額字串）。

| 函式 | 用途 |
| --- | --- |
| `allocate_funds(obligations, accounts, rates=None, *, deductions, connections, selected_account_ids, revision)` | 既有同幣別存款分配給款項，回傳 allocations 與 gaps（POST /funding/allocate） |
| `summarize_funding(accounts, connections)` | 各幣別存款合計與信用卡額度（GET /funding/summary） |
| `calculate_cashflow(snapshot, fx_ranges, *, start, months=12)` | 12 個月現金流、缺口、含預期收入情境（GET /cashflow） |
| `money.latest_send_date(due_date, business_days=5)` | 最晚匯出日，只排除週末 |

測試：`tests/unit/test_b_engine.py`（引擎）、`tests/integration/test_funding_api.py`（API、與 C 的串接）。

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
| `GET /api/v1/cashflow?months=12` | 未來 N 個月現金流與缺口；附 `fx_plan`（是否採用 C 的換匯步驟、是否過期）與 `rates`（實際使用的報價） |
| `GET /api/v1/obligations/{id}/options` | 付款方式比較（排名＋不可行原因＋`selection`） |
| `PUT /api/v1/obligations/{id}/selected-option` | `{option_id, expected_revision}`；伺服器重算後存選定快照 |
| `DELETE /api/v1/obligations/{id}/selected-option` | 取消選擇 |

匯率用 C 的 `fx.rates.get_rates(session=, user_id=)`（含該使用者的示範匯率事件），付款規則仍讀 `fixtures/demo.json`。使用者由 `request.state.user_id` 決定（見 `auth.py`），由 D 的 session 寫入。

## 與 C 的串接

- **匯率：** 資金分配、付款比較、現金流都用 C 的 `get_rates`，和「智慧換匯」「AI 通知」看到的是同一份報價。
- **現金流台幣區間：** 用 C 的 `fx.service.ranges_for`（合成歷史波動 P10–P90，含目前報價）。這和 C 自己做資金檢查用的區間相同。
- **換匯步驟：** `/cashflow` 讀 C 已儲存的計畫（`get_fx_steps`），在各換匯日付出台幣；沒有排進步驟的部分仍在匯出月換。計畫的款項版本若和目前不同（`fx_plan.stale`），就不採用，改以匯出月一次換匯估算。
- **帳戶變更通知：** 帳戶新增、修改、刪除，以及模擬連結、撤銷，在 commit 之後會呼叫 C 的 `agent.orchestrator.replan`，送出 `{type: "funding_changed"}`。回應的 data 附上 `plan_update`：
  - `updated`：已重規劃。
  - `failed`：帳戶變更照常保留，畫面顯示計畫待更新，可到 AI 通知重新規劃。
  - `skipped`：還沒有待付款項，不送事件。

## 給其他模組

- `funding_snapshot(session, user_id)` → `{available_twd, funding_revision}`：D 的 H2 建草稿時檢查餘額與版本。
- `lock_funding_snapshot(session, user_id)`：同上但先鎖住資金版本列（確認交易用，呼叫端 commit）。
- 帳戶／連結任何變動，`funding_revision` 都會 +1；計算端點的 data 也帶 `funding_revision`。
- `/obligations/{id}/options` 會帶入 D 的華南模擬優惠（`huanan.quotes.mock_offers`），回應附 `huanan_linked`、`partner_offer`；規則見 DECISIONS「付款比較的華南方案顯示規則」。
- `get_selection(session, user_id, obligation_id)`：A 算最晚匯出日、D 建 H2 草稿用的選定方案快照（沒選為 None）。帳戶或連結變動後，B 會用 `refresh_selections` 重新驗證：同一方案仍可用、款項版本沒變，就更新快照的成本與 `funding_revision`，A 比對 revision 時仍會採用；方案不可用或款項已變，則保留舊快照，A 和 B 都會視為過期。
