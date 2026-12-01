# EduPay AI
華南銀行提案｜AI Banking Agents × Open Finance

海外繳費智慧代理：所有人皆可規劃，華南客戶另享銀行原生交易整合。目前提供可啟動的開發骨架與合成示範資料。

## 新組員從這裡開始

1. 安裝 Git、Docker Desktop 和 Make。啟動 Docker Desktop 後，從 GitHub clone：

   ```sh
   git clone https://github.com/peggypilvi/hackathon-edupay.git
   cd hackathon-edupay
   git branch -avv
   ```

2. 從團隊確認的整合基準建立個人工作分支。若已有 `origin/develop`，使用下例；若尚未建立，先依團隊確認使用 `origin/feat/project-bootstrap`。分支名稱依 [AGENTS.md](AGENTS.md) 選擇。已有個人遠端分支時，改為追蹤該分支。

   ```sh
   git fetch origin
   git switch -c feat/document-payment origin/develop
   ```

3. 照下方步驟啟動專案。在 repository 根目錄開啟 Codex 或 Claude Code，輸入「我是成員 A，請依 AGENTS.md 檢查 Git 與進度，開始我的下一個 P0 任務」，把 A 換成自己的成員代號。
4. 依 [進度表](docs/PROGRESS.md) 選工作，使用 [離線 Mock](contracts/README.md) 注入尚未完成的相依功能。安裝 Python 3.12+ 後可直接執行 `make test-mocks`。完成後更新個人 Checklist 及進度表，依 [協作流程](docs/WORKFLOW.md) 開 PR。

## 本機啟動

啟動 Docker Desktop，在專案根目錄執行：

```sh
make up
```

- 前端 `http://127.0.0.1:15173`。首頁可進入工作區，包含七個模組導覽入口。
- 後端 `http://127.0.0.1:18180/docs`。健康檢查在 `/health`，資料接口見 [API](docs/API.md)。
- PostgreSQL 僅供 Compose 內部連線。API 啟動時執行 `alembic upgrade head`。
- `make test` 執行後端 smoke tests 和前端型別檢查及 build。 `make down` 停止容器並保留 DB volume。

若連接埠已被使用，可執行 `EDUPAY_API_PORT=18181 EDUPAY_WEB_PORT=15174 make up`。前端代理會繼續透過 Docker 內部網路連線。

共用畫面透過 Vite 代理讀取 `fixtures/demo.json`。示範 API 每次讀取相同初始資料，現階段沒有可重置的交易或使用者狀態。Compose 自帶本機設定。自行啟動時，後端可透過 `DATABASE_URL` 設定 PostgreSQL 連線，前端可透過 `API_PROXY_TARGET` 指向 API。一般示範使用模擬資料，無須 AWS 或銀行憑證；文件 AI 線上抽取的暫用 demo provider 是 Gemini Developer API，需另外設定 `GEMINI_API_KEY`。Bedrock adapter 保留作為可選替代，並非目前 demo 預設。

若只需個別啟動，在 `backend/` 的 Python 虛擬環境內執行 `pip install -e '.[test]'` 和 `uvicorn app.main:app --reload`。唯讀示範 API 不需資料庫。另在 `frontend/` 執行 `npm ci` 和 `npm run dev`。

## AWS 競賽環境

主辦方提供全隊共用的 AWS 帳號（2026/12/1 21:00 至 12/4 21:00）。Bedrock 全隊合計每秒最多 1 個請求，所有呼叫都經過 [共用 Bedrock Gateway](backend/app/integrations/bedrock/README.md)。預設 `BEDROCK_MODE=mock`，不需要 AWS 憑證就能開發。要開 AWS 模式、做 smoke test 與檢查敏感資訊，見 [AWS_SETUP](docs/AWS_SETUP.md)；資料與資源限制見 [AWS_CONSTRAINTS](docs/AWS_CONSTRAINTS.md)；LLM 分工見 [AGENT_DESIGN](docs/AGENT_DESIGN.md)。同一時間只有一台機器開 AWS 模式。

## 開發入口
1. 全員先讀 [產品範圍](docs/PRODUCT.md)、[架構](docs/ARCHITECTURE.md)、[共用資料規格](docs/DATA.md)、[API Contract](docs/API.md)。
2. D 維護共用 app、DB migration 和 UI layout。A/B/C 可依 fixtures 與 contract 平行開發。
3. 各自讀任務：[A 文件](docs/tasks/A.md)｜[B 資金](docs/tasks/B.md)｜[C Agent](docs/tasks/C.md)｜[D 華南與整合](docs/tasks/D.md)。
4. 依 [協作規則](docs/WORKFLOW.md) 開 branch，依 [驗收](docs/ACCEPTANCE.md) 測試；[Demo](docs/DEMO.md) 為共同目標。

## 建議技術（待團隊確認）
骨架採 React + TypeScript + Vite、FastAPI + Pydantic、PostgreSQL + SQLAlchemy/Alembic。文件 AI demo 暫用 Gemini Developer API；AWS Bedrock 因 Nova Lite 配額不可用而保留為可選 adapter，正式環境 provider 尚待確認。MVP 採單一 backend 和單一 DB。

## Repository
- `frontend/src/features/`：各模組頁面及 API client
- `backend/app/modules/`：各模組 service / router / schema
- `backend/app/shared/`：共用 DB、型別、事件、錯誤
- `contracts/`：共用 API / 資料樣本規約
- `fixtures/`：純虛構 demo 資料
- `tests/`：Starter smoke tests 與各模組整合驗收規格
- `AGENTS.md` / `CLAUDE.md`：Coding Agent 開發約束
