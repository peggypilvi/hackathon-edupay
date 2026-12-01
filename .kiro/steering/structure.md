---
inclusion: always
---
# EduPay AI 專案結構（Kiro steering）

```
backend/app/
  main.py                    共用 app 與 router 註冊（D）
  core/                      設定、DB（D）
  integrations/bedrock/      共用 Bedrock Gateway（D 維護，A、C 使用）
  modules/<module>/          各模組 router / service / schemas / models
    documents, payments      A
    funding, optimizer       B
    fx, agent                C
    huanan                   D（含 session）
  shared/                    共用契約與 Mock（D）
backend/migrations/versions/ Alembic，單一鏈
frontend/src/features/<module>/  各模組頁面與 API client
frontend/src/layouts, shared/    共用 UI（D）
contracts/, fixtures/        共用樣本與合成 demo 資料
tests/unit, integration, contract
docs/                        PRODUCT, ARCHITECTURE, DATA, API, DECISIONS, PROGRESS, WORKFLOW,
                             AWS_SETUP, AWS_CONSTRAINTS, AGENT_DESIGN, tasks/{A,B,C,D}.md
```

## 慣例

- 跨模組只呼叫對方公開的 service 函式，不直接改別人的資料表。
- 每個模組的 README 都要說明 API、給其他模組的介面，以及如何驗證。
- 每完成一項，就更新 docs/tasks/<成員>.md 的 checklist 和 docs/PROGRESS.md 對應的那一列。
- Commit 訊息簡短。分支依 AGENTS.md；PR 至少一名 reviewer，不直接 push main。
- 新增 LLM 呼叫時，`purpose` 寫成 `成員.用途`（例如 `A.document_extraction`）。
