# D｜華南金融服務、共用架構與整合
Owner: D · branch `feat/huanan-integration` · H1 H2；H3 H4 P1
## P0 工作順序
1. 最先提交 React/Vite、FastAPI、DB baseline、Compose 或等效啟動方式、env、router、UI shell、共用 components；更新 README 實際啟動命令。整合 branch 由 D 管理，其他人修自己模組。
2. H1：模擬優惠規則（資格、有效期、減免），呼叫 B 共用成本引擎；所有人可看，客觀顯示相對 baseline 差額，無優惠不得硬排第一。開戶按鈕是模擬，不收真實個資。
3. H2：已模擬連結華南帳戶才可建立交易草稿；讀取最新款項、選項、FX plan，預填收款方/SWIFT/reference；人工檢查與確認、首筆或高額額外確認、idempotency 防重送；保存來源與 revision。只送 mock endpoint，無真實交易。
4. 共用 UI、session demo、合併 PR、整合測試及部署；確保沒有 secrets、mock 明示、Demo 可重置。
## 交付
huanan 模組、users/bank_offers/transactions；共用 UI/DB/registry、部署指引。P1 H3 以參考編號/金額/幣別比對，未確認不標收到；H4 虛擬分區，不強制轉入資金。P2 自動換匯需正式授權及法遵，不實作。時間不足先取消 H3/H4 及 Landing 美化。

## 開發 Checklist

- [x] 建立前後端、Compose、`users` migration、共用 UI 和唯讀示範 API。
- [x] 接上伺服器端模擬 session、華南連結及使用者隔離測試。
- [x] H1 提供結構化模擬優惠，使用 B 成本引擎驗證資格、期限及非最低成本報價。
- [x] H1 報價頁顯示費用、已有美元、新增台幣需求及最晚匯出日。
- [x] H2 草稿與確認前置驗證，涵蓋過期報價、版本不符、收款資訊缺漏、未確認或餘額不足。
- [x] H2 確認服務使用儲存測試替身，驗證同鍵重送、鍵衝突及同草稿防重複確認。
- [x] H2 華南頁面離線草稿預覽、兩次人工核對及版本失效示範。
- [x] H2 草稿持久化、唯一約束及併發驗收提案記入 DECISIONS.md，待 A/B/C 審查。
- [ ] H2 接上 A/B/C 快照、持久化草稿與冪等紀錄，驗證資料庫併發後接確認端點及前端。
- [ ] 跑 A–D 整合 Demo 與 GitHub Actions，記錄測試結果及待整合項目。
- [ ] P0 通過後再評估 H3 交易同步與 H4 虛擬資金專區。

先用 [離線 Mock](../../contracts/README.md) 的 A `obligations`、B `options`、C `replan` 注入相依資料，以 D `session`、`quote`、`draft`、`confirm_stale` 驗證消費端。逐項更新 [進度](../PROGRESS.md) 的共用骨架及 H1–H4。

目前個人工作分支為 `Annie`。華南頁面已串接 session 與 H1 報價。H2 的交易草稿仍需確認 B 的餘額版本與 C 的換匯計畫介面。

H1 驗證：Docker 內掛載目前原始碼執行 `python -m pytest -p no:cacheprovider`，69 項通過；前端 `npm --prefix frontend run build` 通過。本機 Compose 已遷移至 `0003_funding`，透過前端代理以合成款項驗證訪客報價、模擬連結和跨使用者隔離。

H2 前置驗證：`PYTHONPATH=backend python3 -m unittest discover -s tests/unit -p test_huanan_draft_policy.py`，3 項通過。尚未啟用 H2 路由或交易寫入。

H2 確認服務驗證：`PYTHONPATH=backend python3 -m unittest discover -s tests/unit -p 'test_huanan*.py'` 共 7 項通過，`make test-mocks` 共 3 項通過。資料庫 adapter、併發測試及 H2 API 尚待接線。

H2 前端離線示範：`node --experimental-strip-types --test frontend/tests/huanan-draft-demo.test.mjs` 2 項通過。示範使用固定合成款項，僅保留頁面狀態。

H1 報價明細驗證：於 frontend 執行 `node --test tests/huanan-quote-details.test.mjs`，驗證新增台幣、零費用與不可用報價。

## AWS 競賽環境（2026-12-01 補充）

- D 維護共用 Bedrock Gateway：`backend/app/integrations/bedrock/`。B 已先完成第一版，請審查後接手，見 DECISIONS 的「AWS 競賽環境與共用 Bedrock Gateway」。
- 負責協調「同一時間只有一台機器開 AWS 模式」。確認活動頁指定的 Region、主要模型與服務配額。評估是否部署共用 Gateway 服務。
- 部署前先讀 [AWS_CONSTRAINTS](../AWS_CONSTRAINTS.md)：不建公開 S3／RDS，EC2 的 Security Group 不完全對外開放。目前維持本機 Compose。
