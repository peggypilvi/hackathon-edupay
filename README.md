# EduPay AI
華南銀行提案｜AI Banking Agents × Open Finance

海外繳費智慧代理：所有人皆可規劃，華南客戶另享銀行原生交易整合。目前提供可啟動的開發骨架與合成示範資料。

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

共用畫面透過 Vite 代理讀取 `fixtures/demo.json`。示範 API 每次讀取相同初始資料，現階段沒有可重置的交易或使用者狀態。Compose 自帶本機設定。自行啟動時，後端可透過 `DATABASE_URL` 設定 PostgreSQL 連線，前端可透過 `API_PROXY_TARGET` 指向 API。預設使用模擬資料，無須 AWS 或銀行憑證。

若只需個別啟動，在 `backend/` 的 Python 虛擬環境內執行 `pip install -e '.[test]'` 和 `uvicorn app.main:app --reload`。唯讀示範 API 不需資料庫。另在 `frontend/` 執行 `npm ci` 和 `npm run dev`。

## 開發入口
1. 全員先讀 [產品範圍](docs/PRODUCT.md)、[架構](docs/ARCHITECTURE.md)、[共用資料規格](docs/DATA.md)、[API Contract](docs/API.md)。
2. D 維護共用 app、DB migration 和 UI layout。A/B/C 可依 fixtures 與 contract 平行開發。
3. 各自讀任務：[A 文件](docs/tasks/A.md)｜[B 資金](docs/tasks/B.md)｜[C Agent](docs/tasks/C.md)｜[D 華南與整合](docs/tasks/D.md)。
4. 依 [協作規則](docs/WORKFLOW.md) 開 branch，依 [驗收](docs/ACCEPTANCE.md) 測試；[Demo](docs/DEMO.md) 為共同目標。

## 建議技術（待團隊確認）
骨架採 React + TypeScript + Vite、FastAPI + Pydantic、PostgreSQL + SQLAlchemy/Alembic。AWS Bedrock 的模型與區域待確認。MVP 採單一 backend 和單一 DB。

## Repository
- `frontend/src/features/`：各模組頁面及 API client
- `backend/app/modules/`：各模組 service / router / schema
- `backend/app/shared/`：共用 DB、型別、事件、錯誤
- `contracts/`：共用 API / 資料樣本規約
- `fixtures/`：純虛構 demo 資料
- `tests/`：Starter smoke tests 與各模組整合驗收規格
- `AGENTS.md` / `CLAUDE.md`：Coding Agent 開發約束

## 首次上 GitHub
解壓縮，建立空的 GitHub repo（不要先建立 README），在此目錄執行：
```sh
git init -b main
git add .
git commit -m "docs: initialize EduPay architecture and team contracts"
git remote add origin https://github.com/YOUR-ORG/edupay-ai.git
git push -u origin main
git switch -c develop
git push -u origin develop
```
請替換 repo URL；邀請組員為 collaborator。依競賽規則確認允許事前建立規格，實作在開發窗口開始後進行。建議 private repo。
