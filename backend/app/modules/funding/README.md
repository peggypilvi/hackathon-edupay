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

## 帳戶細節（手動輸入）

- **共用欄位：** `nickname`、`bank_id`（參考資料的銀行代號）、`reserved_amount`（保留不動用）、`note`。
- **信用卡：** `card_product_id`（參考資料卡片，選了會自動帶入海外手續費與回饋）、`card_fee_rate`、`card_reward_rate`、`statement_day`、`payment_due_day`。現金流依結帳日與繳款日，把刷卡款排在實際繳款月。
- **定存：** `start_date`、`maturity_date`、`interest_rate`、`auto_renew`。未到期的定存不算現在可用：只分配給最晚匯出日在到期日之後的款項；台幣定存在到期月列為現金流收入。
- 不屬於該類型的欄位會自動清掉。`PATCH /accounts/{id}` 可修改上述欄位，只限手動帳戶。
- `/funding/summary` 另回 `locked_deposits`（未到期定存）與 `reserved_by_currency`。

## 華南模擬帳戶 API

`POST /connections/mock {bank_code: "HNCB"}` 模擬「華南導入 EduPay 後，提供帳戶 API」的情境。它會回傳活存、美元外幣活存、一年期定存（含起存日、到期日、利率）、信用卡（含結帳日、繳款日、費率），全部標示 `is_mock`。其他銀行受法規限制無法連結，改用手動輸入。

## 公開參考資料（`optimizer/bank_rates.py`、`optimizer/reference_data.json`）

| Method / path | 說明 |
|---|---|
| `GET /api/v1/reference/banks` | 銀行清單、最新官網牌告（即期與現鈔）、掛牌時間、電匯收費、核對等級（官網資料、第三方整理、模擬值）、來源連結與來源頁變動狀態 |
| `GET /api/v1/reference/cards` | 信用卡參考資料（海外手續費、回饋、條件說明、來源） |
| `POST /api/v1/reference/refresh` | 手動更新牌告；仍受 TTL 限制 |

- **自動更新匯率：** 元大、玉山、郵局三家（郵局用「外匯匯率查詢」頁本身送出的公開查詢，只有美元、港幣、歐元、人民幣），讀取時若最新一筆超過 `BANK_RATES_TTL_SECONDS`（預設 900 秒）就重新抓取。也可以排程執行 `python -m app.modules.optimizer.bank_rates`（加上 `--sources` 會一併檢查收費與卡片的來源頁）。抓取失敗就沿用上一筆，並顯示掛牌時間。
- **沒有自動抓取的銀行：** 國泰世華會拒絕非瀏覽器讀取；臺灣銀行的牌告頁和 CSV 都有機器人驗證；華南的頁面用網頁程式載入。這些都不偽裝、不繞過，畫面上會說明原因。
- **臺銀收費：** 讀自臺灣銀行政府開放資料 API（資料集 24936），標為官方資料；臺銀沒有牌告，所以不會出現在付款比較。
- **郵局：** 只有牌告、沒有整理匯出收費，只出現在參考表，不列入付款比較。
- **來源頁檢查：** `reference_data.json` 的 `source_evidence` 列出每個來源頁要出現的關鍵句；句子不見才標示待核對，廣告或相關文章變動不會誤報。
- **收費與卡片：** 由人工整理，附來源與核對日期，不會自動改數字。來源頁內容若變動，就標成「待重新核對」。
- **付款比較：** 每家有牌告的銀行各產生一個電匯方案，使用該行的牌告與收費（`compare_options(wire_fees=...)`）；C 的報價（示範匯率）保留在第一個，信用卡與第三方用它估值。
- 測試時 `tests/conftest.py` 設 `BANK_RATES_MODE=off`，不連網。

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

## 付款比較怎麼算（2026-12-02 改版）

- **電匯：**有官網牌告和收費資料的銀行（華南、元大、玉山、永豐、星展）中，使用者有帳戶的各列一個方案，華南一律列出。用該行即期賣出價與公告收費計算。有官網牌告時不列示範匯率。
- **既有外幣：**所有方案用同一個價值。之後還要再買就用各行最低賣出價（買回成本），用不完就用最高買入價（賣回價值）。平均買入成本（`avg_cost_rate`）只用來顯示匯差。
- **信用卡：**
  - 匯率用各行牌告中價估國際組織清算日匯率。
  - `foreign_txn_enabled=false` 的卡不列入比較。
  - 參考卡片的海外回饋限實體時，線上繳費回饋以 0 計。
  - 卡片的活動期限會顯示在方案說明裡。
- **外幣定存：**未到期不算可用；`locked_fx` 列出提前解約的估計利息損失（存滿一個月打八折）。
- **華南優惠：**以華南官網牌告為基準計算 D 的減碼與手續費折扣。
- **錢放在哪：**電匯要從該行帳戶扣台幣（依帳戶的 `bank_id`）。
  - 該行台幣（扣掉保留金額）夠：直接扣款。
  - 不夠：加計跨行轉入手續費 NT$15（`transfer_in_twd`）；差額超過 5 萬時提醒非約定轉帳上限（每筆 5 萬、每日 10 萬），要先設定約定帳戶。
  - 只比較使用者有帳戶的銀行（依帳戶 `bank_id`）。華南例外：沒有帳戶也列出，`needs_new_account=true`，畫面標「需先開戶」。
  - 既有外幣只在從持有它的銀行匯出時使用；外幣跨行轉帳實務上麻煩，不考慮，其他銀行的方案全額換匯、外幣保留不動。
- **機會成本（活存利率，`interest_rate` 現在也可填在活存與外幣活存）：**
  - 信用卡：今天刷卡、入帳約 2 天，到結帳後的繳款日才扣款，這段期間台幣的活存利息算進成本（`float_interest_twd`，負值）。
  - 電匯：提醒最晚匯出日與晚匯可多領的利息，匯率風險交給 C 的換匯時機。
  - 既有外幣：`existing_fx.hold_vs_spend` 比較「改用台幣付、留著外幣」每年多領的利息與多付的買賣價差，算出幾個月回本（只供參考，不影響排名）。

## 華南模擬 API

`huanan_mock.py` 定義連結華南後取得的合成資料，連結 `HNCB` 或在華南頁同意連結時寫入：
- 帳戶：台幣活存（含保留金額）、美元活存（含平均成本）、美元定存、台幣定存、信用卡。
- 交易明細：`GET /accounts/{id}/transactions`。

