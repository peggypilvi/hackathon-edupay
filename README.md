# EduPay AI
華南銀行提案｜AI Banking Agents × Open Finance

海外繳費智慧代理：所有人皆可規劃，華南客戶另享銀行原生交易整合。此 repo 為規格與空架構，**尚無可執行產品、真實銀行串接或已驗證模型**。

## 開發入口
1. 全員先讀 [產品範圍](docs/PRODUCT.md)、[架構](docs/ARCHITECTURE.md)、[共用資料規格](docs/DATA.md)、[API Contract](docs/API.md)。
2. D 先提交共用 app scaffold、DB migration baseline、UI layout；A/B/C 可依 fixtures 與 contract 平行開發。
3. 各自讀任務：[A 文件](docs/tasks/A.md)｜[B 資金](docs/tasks/B.md)｜[C Agent](docs/tasks/C.md)｜[D 華南與整合](docs/tasks/D.md)。
4. 依 [協作規則](docs/WORKFLOW.md) 開 branch，依 [驗收](docs/ACCEPTANCE.md) 測試；[Demo](docs/DEMO.md) 為共同目標。

## 建議技術（待團隊確認）
React + TypeScript + Vite；Python FastAPI + Pydantic；PostgreSQL + SQLAlchemy/Alembic；AWS Bedrock（模型及區域以競賽權限為準）。MVP 單一 backend、單一 DB，不做微服務。公開匯率 provider 可替換，無資料則用標明日期的 fixture。Docker Compose 由 D 初始化後才可啟動。

## Repository
- `frontend/src/features/`：各模組頁面及 API client
- `backend/app/modules/`：各模組 service / router / schema
- `backend/app/shared/`：共用 DB、型別、事件、錯誤
- `contracts/`：共用 API / 資料樣本規約
- `fixtures/`：純虛構 demo 資料
- `tests/`：整合驗收規格及未來測試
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
