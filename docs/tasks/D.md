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
- [x] H2 讀取 A 的收款欄位、B 的選定方案與資金版本、C 的計畫 ID／revision，組成可測試的唯讀草稿快照。
- [x] H2 PostgreSQL 儲存原型驗證同時重送、唯一性、隔離與交易回滾。
- [x] H2 建立與確認服務接 PostgreSQL 原型；確認在同一交易內鎖住 B 的資金快照再寫入。
- [x] H2 建立／確認 HTTP 路由在隔離 app 通過契約測試，涵蓋 session、錯誤碼、Decimal 字串及敏感欄位排除。
- [x] H2 前端完成選定方案、草稿預覽、核對及同鍵重試的 API 接線，預設維持離線示範。
- [x] H2 以隔離 PostgreSQL 完成 A–D HTTP 整合，驗證合成文件、方案、換匯計畫、草稿、確認及重送。
- [x] H2 候選 migration 已放在 D 模組，隔離 PostgreSQL 升級、儲存與回退通過。
- [x] H2 在隔離環境啟動候選遷移及前端，以 Chrome 驗證選方案、草稿核對、確認重送與資金版本失效。
- [x] H2 防止同款項以不同草稿／冪等鍵重複確認，並區分既有確認與草稿過期提示。
- [ ] H2 審查候選 migration、確認跨組併發一致性，於共用環境註冊路由並複驗。
- [ ] 跑 A–D 整合 Demo 與 GitHub Actions，記錄測試結果及待整合項目。
- [ ] P0 通過後再評估 H3 交易同步與 H4 虛擬資金專區。

先用 [離線 Mock](../../contracts/README.md) 的 A `obligations`、B `options`、C `replan` 注入相依資料，以 D `session`、`quote`、`draft`、`confirm_stale` 驗證消費端。逐項更新 [進度](../PROGRESS.md) 的共用骨架及 H1–H4。

目前個人工作分支為 `Annie`。華南頁面已串接 session 與 H1 報價。H2 已讀取 B 的資金版本與 C 的換匯計畫；確認服務已使用 B 的資金鎖，A/C 和選定方案的寫入一致性及共用遷移仍待確認。C 的已儲存計畫目前沒有獨立的資金版本可核對。

H1 驗證：Docker 內掛載目前原始碼執行 `python -m pytest -p no:cacheprovider`，69 項通過；前端 `npm --prefix frontend run build` 通過。本機 Compose 已遷移至 `0003_funding`，透過前端代理以合成款項驗證訪客報價、模擬連結和跨使用者隔離。

H2 前置驗證：`PYTHONPATH=backend python3 -m unittest discover -s tests/unit -p test_huanan_draft_policy.py`，3 項通過。尚未啟用 H2 路由或交易寫入。

H2 確認服務驗證：`PYTHONPATH=backend python3 -m unittest discover -s tests/unit -p 'test_huanan*.py'` 共 7 項通過，`make test-mocks` 共 3 項通過。資料庫 adapter、併發測試及 H2 API 尚待接線。

H2 前端離線示範：`node --experimental-strip-types --test frontend/tests/huanan-draft-demo.test.mjs` 2 項通過。示範使用固定合成款項，僅保留頁面狀態。

H1 報價明細驗證：於 frontend 執行 `node --test tests/huanan-quote-details.test.mjs`，驗證新增台幣、零費用與不可用報價。

- [x] 建立共用 Bedrock Gateway、Mock／AWS adapter、單程序佇列及離線 smoke test。
- [ ] 依 [AWS 維運入口](D_HUANAN_INTEGRATION.md) 確認競賽 Sandbox、模型、權限、額度和合成資料規則後，協調唯一的 AWS smoke test 時段。

AWS Gateway 驗證：Mock smoke test、Docker 離線 pytest（82 通過）、`make test-mocks` 及 Compose 配置檢查通過。AWS adapter 使用 SDK 測試替身，未連線至 Sandbox。

H2 資料接線驗證：Docker Mock 模式下 `python -m pytest -p no:cacheprovider` 128 項通過，含兩項新整合測試。
`alembic heads` 為單一 `0006_fx_agent`，`alembic upgrade head --sql` 通過；未在 PostgreSQL 執行遷移或寫入草稿。

H2 儲存原型驗證：隔離 PostgreSQL 16 以 `alembic upgrade head` 遷移至 `0006_fx_agent`，使用 `EDUPAY_H2_TEST_DATABASE_URL` 開啟 opt-in 測試，後端 130 項通過。原型表單獨建立於測試 schema，未加入共用 Alembic。

H2 交易接線驗證：隔離 PostgreSQL 16 跑完整後端測試，131 項通過。整合案例用第二個連線驗證 B 資金列在確認交易期間確實被鎖住，也驗證確認前變更餘額會拒絕舊草稿。

H2 HTTP 驗證：隔離 PostgreSQL 16 跑完整後端測試，139 項通過，其中 8 項驗證 H2 HTTP 契約與主 app 仍未掛載路由。HTTP 測試以服務替身驗證回應；PostgreSQL 測試另外驗證實際草稿與確認服務。

H2 前端接線驗證：於 frontend 執行 `node --experimental-strip-types --test tests/huanan*.test.mjs`，7 項通過。前端預設與 `VITE_HUANAN_DRAFTS_ENABLED=true` 兩種 build 均通過；瀏覽器至已遷移後端的整合尚未驗收。

H2 HTTP 到 PostgreSQL 驗證：隔離容器執行完整後端測試，140 項通過。新案例未替換 A/B/C/D 服務，僅注入隔離資料庫與固定報價時鐘，並以 Mock 模式執行。涵蓋訪客限制、跨使用者拒絕、缺少計畫、額外核對、再次提交回同一結果及資金異動後回 409。共用路由及瀏覽器尚未啟用驗收。

H2 migration 審查稿驗證：隔離 PostgreSQL 16 的後端測試共 141 項通過。測試以臨時 Alembic 設定升級 `0006_fx_agent → 0007_huanan_mock_drafts`、寫入模擬草稿與確認、回退至 `0006_fx_agent` 並確認既有使用者及資料表仍在。平常啟動的 Alembic 不掃描候選目錄。

H2 瀏覽器驗證：以臨時 PostgreSQL 16 套用候選 `0007`、掛載 `tests/e2e/huanan_review_app.py`、Vite 啟用 `VITE_HUANAN_DRAFTS_ENABLED=true`。用 `tests/e2e/huanan_draft_browser.py` 在 Chrome 驗證正常確認、確認回應遺失後沿用同鍵重送，以及資金異動後顯示 409。測試環境以合成資料和 Mock 模式執行，未啟用共用路由。

H2 同款項防重複：隔離 PostgreSQL 後端 142 項、前端 8 項測試通過，預設及啟用草稿的前端 build 皆通過。Chrome 驗證確認回應遺失後同鍵重送、資金異動需重新選定、已確認款項無法再建立草稿。
