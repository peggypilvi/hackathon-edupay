---
inclusion: always
---
# 模組權責與結構

| 成員 | 功能與可修改模組 | 任務 |
|---|---|---|
| A | F1/F2/F8，documents、payments、fixtures/documents | [A](../../docs/tasks/A.md)、[AWS 入口](../../docs/tasks/A_DOCUMENT_PAYMENT.md) |
| B | F3–F5，funding、optimizer | [B](../../docs/tasks/B.md) |
| C | F6/F7，fx、agent | [C](../../docs/tasks/C.md)、[AWS 入口](../../docs/tasks/C_FX_AGENT.md) |
| D | H1–H4，huanan、共用 app/UI/資料庫遷移/Compose/CI、Bedrock Gateway | [D](../../docs/tasks/D.md)、[AWS 入口](../../docs/tasks/D_HUANAN_INTEGRATION.md) |

```
backend/app/main.py, core/          共用 app、設定、DB（D）
backend/app/integrations/bedrock/   共用 Bedrock Gateway（D 維護，A/C 使用）
backend/app/modules/<module>/       各模組的 router、service、schemas、models
backend/migrations/versions/        Alembic 單一鏈
frontend/src/features/<module>/     各模組頁面與 API client
frontend/src/layouts, shared/       共用 UI（D）
contracts/, fixtures/               共用樣本與合成 demo 資料
tests/unit, integration, contract
docs/                               規格、DECISIONS、PROGRESS、AWS 文件、tasks/
```

- 依 [AGENTS](../../AGENTS.md)、[CLAUDE](../../CLAUDE.md) 和 [WORKFLOW](../../docs/WORKFLOW.md) 檢查分支與修改範圍。跨模組只呼叫對方公開的 service，不直接修改別人的資料表。
- 共用契約的變更先記在 DECISIONS.md，列出影響範圍，並取得受影響 owner 的審查。
- 每完成一項，就更新個人 checklist 和 PROGRESS 對應的那一列。PR 至少要有一位 reviewer，不直接 push main。
