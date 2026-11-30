# 架構決策與待確認事項

## Starter

- 採 React／TypeScript／Vite、FastAPI 與 PostgreSQL。Docker Compose 統一啟動，Alembic 由 D 管理遷移順序。
- 初版 migration 建立共用 `users` 表。各模組依 DATA.md 在相關 owner 審查後加入自己的表及服務。
- Starter 的 dashboard 與 demo status 為唯讀合成資料。模組 endpoint 保留現行 API Contract，實際路由的 OpenAPI 由 FastAPI 產生。
- 付款方案、通知與華南頁先保留導覽入口。文件抽取、金融計算、重規劃及模擬交易由各模組接續實作。

## 提案：B 帳戶／連結 API 與計算引擎參數（待審查）

- **變更與原因：** B 新增 `bank_connections`、`financial_accounts` 表（migration `0002_funding`）及 F3 API：`GET/POST /accounts`、`PATCH/DELETE /accounts/{id}`、`POST /connections/mock`、`DELETE /connections/{id}`（撤銷）、`GET /funding/summary`；另加只讀 `GET /connections`。模擬連結只產生合成帳戶（`MOCK_BANK_A`、`MOCK_BANK_B`），授權 90 天；連結帳戶唯讀，只能撤銷。
- **服務函式參數：** `allocate_funds`、`compare_options`、`calculate_cashflow` 維持契約位置參數，另加 keyword-only 參數：`deductions`、`connections`、`selected_account_ids`、`allocation`、`rules`、`fees`、`today`、`revision`。`compare_options(offers=...)` 的 offer 欄位為 `provider, base_provider, fx_discount, fee_discount, valid_until, is_mock`；優惠方案和一般方案一起依成本排名，不置頂。
- **影響範圍：** D 的 H1 用 `compare_options(offers=...)`；C 讀 `calculate_cashflow` 的 `gaps`、`unscheduled_incomes`；A 的 `serialize_obligation` 已含 `net_amount`，B 直接使用、不再重扣抵扣。A 的 `latest_send_date` 目前固定電匯 5 天，建議改呼叫 B `funding.money.latest_send_date`。
- **相容性與遷移：** 與 A 的 `0002_document_payment` 同樣接在 `0001_users` 後；後合進 main 的一方把 `down_revision` 改成另一方，保持單一 head。B API 和 A 一樣讀 `request.state.user_id`；D 的 cookie session 需在 middleware 或共用 dependency 寫入該值，兩邊才能共用。
- **驗證方式：** `tests/unit/test_b_engine.py`（引擎，含 A 回傳格式）、`tests/integration/test_funding_api.py`（CRUD、拒絕 float、模擬連結去重、撤銷後不計資金、信用卡不算資產、使用者隔離）；PostgreSQL `alembic upgrade head` 成功。
- **審查結果：** 待 D 審查；工作分支 `peggy`，尚未開 PR。

## 待確認
- Confirm allowed AWS services, Bedrock model/region, competition rules and whether bank sandbox exists.
- Confirm deployment target and runtime dependency upgrade strategy.
- Obtain original simulated documents 01–06 and reconcile expected USD 22430 / two TWD incomes with actual fixture. Current synthetic example is intentionally smaller.
- Confirm API details and UX; decide supported currencies, source of historical rates, holiday/calendar scope, risk thresholds, mock offer rules, and transaction extra-confirmation threshold.
- Assign actual member names to A/B/C/D and confirm integration reviewers.
- Decide whether H3/H4 and full backtest fit after P0; not prerequisites for Demo.

## 共用變更提案格式

- 變更內容與原因。
- 影響範圍與 reviewer。列出 owner、API method/path、資料欄位、共用元件、金額規則及使用方。
- 相容性與遷移。說明舊客戶端／資料、revision、事件和 fixture 如何處理。
- 驗證方式。列出預期差異、正常與失敗案例、需要同步更新的文件與測試。
- 審查結果。記錄確認的 owner 與對應 PR。
