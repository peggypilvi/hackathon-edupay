# 架構決策與待確認事項

## Starter

- 採 React／TypeScript／Vite、FastAPI 與 PostgreSQL。Docker Compose 統一啟動，Alembic 由 D 管理遷移順序。
- 初版 migration 建立共用 `users` 表。各模組依 DATA.md 在相關 owner 審查後加入自己的表及服務。
- Starter 的 dashboard 與 demo status 為唯讀合成資料。模組 endpoint 保留現行 API Contract，實際路由的 OpenAPI 由 FastAPI 產生。
- 付款方案、通知與華南頁先保留導覽入口。文件抽取、金融計算、重規劃及模擬交易由各模組接續實作。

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

## D｜模擬 Session 接線

沿用 `GET /api/v1/session`、`POST /api/v1/demo/link-huanan` 及現有 `users` 表。首次讀取時建立獨立的模擬身分，後續以 HttpOnly cookie 對應伺服器儲存的身分。A、B、C 日後可共用 session lookup，且可繼續使用現有 fixture 開發。此接線沿用既有回應欄位，無 schema migration 或金融規則變更。整合前測試未授權、不同瀏覽器隔離與重複連結。
