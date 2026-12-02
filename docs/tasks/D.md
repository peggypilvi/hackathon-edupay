# D｜華南金融服務、共用架構與整合

Owner D · 個人分支 `Annie` · H1、H2 為 P0；H3、H4 為 P1。

D 維護華南模擬服務、共用 App、Docker Compose、Alembic、CI 與 Bedrock Gateway。模組範圍見 [AGENTS.md](../../AGENTS.md)，跨組資料及 API 依 [契約](../API.md) 與 [資料規格](../DATA.md)。

## P0 已完成

- [x] 共用前後端、Docker Compose、資料庫基礎遷移、Demo session 與使用者隔離。
- [x] H1 模擬連結、訪客可查看的模擬報價、優惠資格與期限、費用明細、與最低可行方案的差額。金額使用 B 的成本引擎。
- [x] H2 草稿、確認服務、PostgreSQL 儲存、HTTP 與前端。已在隔離環境啟用候選遷移並驗證。檢查收款來源、付款方案、資金與計畫版本、報價期限、兩次核對及同款項防重複。確認僅寫入模擬結果。
- [x] 可重跑的 A–D Chrome 驗收與可重置的隔離 Demo。新增 CI 的隔離 PostgreSQL 與華南前端測試步驟。[Demo 操作](../DEMO.md)
- [x] 共用 Bedrock Gateway、Mock 及 AWS adapter、單程序限流與最小單次文字推論測試。[AWS 維運](D_HUANAN_INTEGRATION.md)

## 共用環境啟用前

- [ ] **跨組審查**。A 確認收款證據及確認期間的款項更新策略。B 的資金鎖已接上，仍需確認選定付款方案的更新策略。C 確認計畫更新的同步方式及計畫如何攜帶資金版本。相關 owner 審查候選 `0009_huanan_mock_drafts`、回退範圍與同款項只能全額確認一次的規則，並確認實際 Alembic head。[決策紀錄](../DECISIONS.md)
- [ ] **共用驗收**。審查後註冊 H2 路由、啟用前端、跑 GitHub Actions 並用合成資料複驗。與組員完成 60 秒人工彩排及離線備案。現行共用環境預設保留離線草稿示範。
- [ ] **AWS 競賽確認**。Claude Haiku 4.5 的非金融文字推論曾在 Sandbox 通過。真實文件／策略工具流程仍需主辦方確認可用模型、額度與合成金融資料規則，再協調唯一的 AWS 時段。

## 驗收紀錄

- `bash tests/e2e/run_h2_review.sh --backend`：既有 Alembic 遷移到 `0008_card_fx_details`，隔離 PostgreSQL **305 項測試通過**。含候選遷移升級／回退、併發唯一性、鎖定、跨使用者與交易回滾。
- `bash tests/e2e/run_h2_review.sh --browser`：A–D Chrome 驗收通過。合成補助讓學費由 USD 16,330 降至 14,330、待換由 11,330 降至 9,330。驗證換匯計畫、華南報價、同鍵重試、資金異動回 409、同款項防重複與新工作階段。
- 於 `frontend/` 執行 `node --experimental-strip-types --test tests/huanan*.test.mjs`。前端 build 與華南測試在本機驗證，GitHub Actions 尚待本次變更推送後執行。

## P1 保留

H3 以參考編號、金額及幣別比對模擬交易，匯出與收款狀態分開。H4 為虛擬資金分區，沿用 B 的資金配置。待 P0 共用驗收後再排程。自動換匯與真實交易不在競賽範圍內。
