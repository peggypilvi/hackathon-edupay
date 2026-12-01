---
inclusion: always
---

# 模組權責

| 成員 | 功能與可修改模組 | 任務 |
|---|---|---|
| A | F1/F2/F8，documents、payments、fixtures/documents | [A](../../docs/tasks/A.md) |
| B | F3–F5，funding、optimizer | [B](../../docs/tasks/B.md) |
| C | F6/F7，fx、agent | [C](../../docs/tasks/C.md) |
| D | H1–H4，huanan、共用 app/UI/資料庫遷移/Compose/CI、Bedrock Gateway | [D](../../docs/tasks/D.md) |

模組位於 `frontend/src/features/` 及 `backend/app/modules/`。依 [AGENTS](../../AGENTS.md)、[CLAUDE](../../CLAUDE.md) 和 [WORKFLOW](../../docs/WORKFLOW.md) 檢查分支及修改範圍。共用契約變更先記錄影響並取得受影響 owner 審查。Gateway 位於 `backend/app/integrations/bedrock/`，A/C 使用同一入口。
