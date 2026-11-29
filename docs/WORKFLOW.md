# 四人協作
| 成員 | branch | 專責路徑 |
|---|---|---|
| A | feat/document-payment | backend/app/modules/documents,payments；frontend/src/features/documents,payments |
| B | feat/open-finance | backend/app/modules/funding,optimizer；frontend/src/features/funding,optimizer |
| C | feat/fx-agent | backend/app/modules/fx,agent；frontend/src/features/fx,agent |
| D | feat/huanan-integration | backend/app/modules/huanan；frontend/src/features/huanan；共用架構 |

D 維護可啟動的共用骨架。成員從團隊確認的整合分支開始，透過 [離線 Mock](../contracts/README.md) 測試相依服務，並更新 [進度表](PROGRESS.md)。首次 clone 或整合分支尚未建立時，按 [README](../README.md) 選擇基準。

```sh
git switch develop
git pull --ff-only origin develop
git switch -c feat/YOUR-MODULE
# 修改自己的模組後
git add <your-files>
git commit -m "feat: describe change"
git push -u origin feat/YOUR-MODULE
```
開 PR → develop，至少一名 reviewer；不要直接 push main/develop。每天兩次同步；衝突找 owner；禁止 force push 共用分支、提交 secrets 或改別人的模組未通知。DB migration 由各 owner 撰寫，D 確認順序與唯一 revision（必要時 merge heads）。共用 registry / types / lockfile 由 D 管理，其他人提需求或 PR。

## 時程（依已知競賽窗口，待核對規則）
- 12/1 21:00：確認技術及 contract、建立 scaffold、分配 issue。
- 12/2 中午：各模組 fixture/API contract 可用；晚上：P0 模組獨立驗收。
- 12/3 上午：完整資料流第一次串接；晚上：feature freeze，P1 未完成就放棄。
- 12/4 上午：錯誤處理、部署、整合驗收；下午彩排及備份，17:30 前提交（建議 16:30 完成）。

## Definition of Done
API contract 一致、前端有 loading/error/empty、至少 happy path + failure test、沒有秘密、所有模擬明示、README 說明如何驗收。PR 包含畫面/測試結果/未完成事項。D 負責整合但每人修自己的 bug；C 負責重規劃整合、A 負責 demo 文件、B 負責計算驗證、D 負責部署；講稿與彩排全員共同確認。

## Starter Project 執行與驗收

競賽允許實作後，D 從團隊確認的整合基準建立 `feat/project-bootstrap`。Starter PR 由 A、B、C 審查涉及各自模組的共用契約，再進入整合分支。

1. **共用啟動環境**。建立 React／TypeScript／Vite、FastAPI／Pydantic、PostgreSQL／Alembic，鎖定依賴。以 `make up` 啟動 Compose，提供健康檢查、資料庫遷移、示範資料載入及重置，並在 README 記錄實際命令與連接埠。以 Python 3.12 容器為執行基準。
2. **共用契約與示範資料**。以 [API.md](API.md)、[DATA.md](DATA.md)、`contracts/examples.json` 和 `fixtures/demo.json` 為現行基準。新版指南提出 `/payments`、`/documents/upload`、`/transactions/drafts`，現行規格分別使用 `/obligations`、`/documents/import`、`/huanan/drafts`。由相關 owner 在同一 PR 核對路徑、欄位、狀態與事件名稱，再同步更新 router、OpenAPI、fixture 及前端型別。
3. **可操作的介面與 Mock API**。D 建立 Landing、Dashboard、共用導航及華南頁面。A 接上繳費管理與文件確認，B 接上資金、現金流和付款比較，C 接上換匯及通知。各頁面共用一份可重置的示範狀態，並涵蓋載入、空資料與錯誤。各 owner 以 fixture 和 service interface 平行開發，待各組正式服務可用後替換 Mock。
4. **啟動與整合驗收**。依序驗證前端安裝、型別檢查及 build，後端啟動與健康檢查，空資料庫 migration、seed、reset，以及 pytest。再走一次非華南使用者的文件確認、付款比較、換匯、補助／匯率事件重規劃、華南連結、草稿與人工確認。另驗證跨使用者存取、過期 revision、過期報價、重複事件及重複提交。

### 示範資料待確認

- 現有 fixture 已包含學費 USD 16,830、訂金 USD 500、新補助 USD 2,000、USD 5,000 存款與 USD/TWD 32.0。學費淨額驗收為 USD 16,330 降至 USD 14,330，已有外幣若全數分配給學費，待換金額由 USD 11,330 降至 USD 9,330。
- 現有 fixture 將 TWD 500,000 放在一個帳戶，住宿為 USD 4,000，且只有匯率下降事件。新版示範需確認拆成兩個台幣帳戶、補上獎學金收入與匯率上升事件的資料來源，再同步更新圖表、API 範例和驗收。獎學金收入與學費補助分開建模。
- 本機的 `origin/backup-before-replace` 紀錄含舊版 `data/`。A 先核對文件來源、是否為合成資料及使用權，通過檢查的文件才納入示範，且需與現有情境逐筆對照。
