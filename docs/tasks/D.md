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

- [ ] **跨組審查**。A 的款項鎖已接入並驗證。B 的資金鎖已接上，仍需確認選定付款方案的更新策略。C 確認計畫更新的同步方式及計畫如何攜帶資金版本。相關 owner 審查候選 `0009_huanan_mock_drafts`、回退範圍與同款項只能全額確認一次的規則，並確認實際 Alembic head。[決策紀錄](../DECISIONS.md)
- [ ] **共用驗收**。審查後註冊 H2 路由、啟用前端、跑 GitHub Actions 並用合成資料複驗。與組員完成 60 秒人工彩排及離線備案。現行共用環境預設保留離線草稿示範。
- [ ] **AWS 競賽確認**。Claude Haiku 4.5 的非金融文字推論曾在 Sandbox 通過。真實文件／策略工具流程仍需主辦方確認可用模型、額度與合成金融資料規則，再協調唯一的 AWS 時段。

### H2 資料更新規則待確認

有既定規格時沿用產品與決策文件。P0 依產品範圍記錄模擬匯款，F8 狀態先維持手動更新；H3 另行定義匯出與收款的同步規則。B 若重新驗證後原方案仍有效，就保留選擇，資金版本變更時重建 H2 草稿。C 尚無明確的 H2 資金版本驗收規則，D 提議仍有美元缺口時，計畫須對應最新資金版本。以下是共用版啟用前須確認的介面及交易行為。

- [x] **A｜款項、收款資料與抵扣。** H2 確認已接入 `lock_obligation`，沿用 A 已確認的收款資料及 F8 手動狀態更新。隔離 PostgreSQL 驗證 H2 先持鎖時抵扣更新會等待，H2 提交後可重試成功；抵扣先提交時舊草稿以 `STALE_SELECTION`（409）拒絕且沒有確認紀錄。使用 `bash tests/e2e/run_h2_review.sh --backend`，402 項通過。
- [ ] **B｜資金與選定方案。** D 確認時已使用 B 的資金鎖。D 建議保留 B 現行行為，資金變動後若原選定方案仍有效，可以沿用選擇，但舊匯款草稿須重建。請 B 確認改選、取消選定與刷新方案是否也會經過同一把資金鎖，或需由 H2 使用另一個鎖定介面。
- [ ] **C｜換匯計畫與資金版本。** D 目前比對計畫 ID 與 revision。請 C 確認 H2 是否應以計畫的 `inputs_summary.funding_revision` 比對 B 的最新資金版本，以及背景重規劃和手動重規劃是否可與 H2 確認共用鎖。D 建議仍有美元缺口時，必須等符合最新資金版本的計畫產生後才開新草稿。

跨組驗收以 PostgreSQL 重現更新與確認同時發生。若輸入更新先完成，舊草稿應回 409，使用者重新核對。若確認先取得鎖，相關更新應等確認交易提交後才繼續。同一冪等鍵重送須回傳原有結果。涉及共用交易介面的變更，依 `DECISIONS.md` 流程審查。

## 驗收紀錄

- `bash tests/e2e/run_h2_review.sh --backend`：既有 Alembic 遷移到 `0008_card_fx_details`，隔離 PostgreSQL **305 項測試通過**。含候選遷移升級／回退、併發唯一性、鎖定、跨使用者與交易回滾。
- `bash tests/e2e/run_h2_review.sh --browser`：A–D Chrome 驗收通過。合成補助讓學費由 USD 16,330 降至 14,330、待換由 11,330 降至 9,330。驗證換匯計畫、華南報價、同鍵重試、資金異動回 409、同款項防重複與新工作階段。
- 於 `frontend/` 執行 `node --experimental-strip-types --test tests/huanan*.test.mjs`。前端 build 與華南測試在本機驗證，GitHub Actions 尚待本次變更推送後執行。

## P1 華南交易同步與資金專區

- [x] H3 依原款項 ID、參考編號、金額及幣別比對 H2 模擬交易，分開顯示匯出與收款狀態。
- [x] 華南頁在確認模擬匯款後更新進度，頁面可見時每 15 秒同步。共用版離線草稿示範顯示固定的待確認收款情境。
- [x] Mock 驗收通過。`bash tests/e2e/run_h2_review.sh --backend` 在隔離 PostgreSQL 測試環境通過 311 項。`bash tests/e2e/run_h2_review.sh --browser` 在 Chrome 驗證模擬匯出、A 更新收款後頁面自動同步、訪客拒絕與跨帳戶隔離。前端 build 與 8 項華南測試通過。
- [ ] 隨 H2 在共用環境啟用並複驗 H3。
- [x] H4 虛擬資金分區沿用 B 的同幣別配置，只使用有效授權的華南模擬存款，依款項顯示應繳、可配置及缺口。頁面可見時每 15 秒更新。
- [x] H4 隔離驗收。後端 311 項、前端 build 與 8 項華南測試通過。Chrome 驗證訪客限制、新帳戶隔離、合成學費配置、收款後自動移除，以及撤銷授權後配置歸零。沿用 `tests/e2e/run_h2_review.sh` 的 `--backend` 與 `--browser` 模式。
