---
inclusion: always
---

# 技術與共用契約

沿用 React、FastAPI、PostgreSQL、Alembic、Docker Compose。以 [API](../../docs/API.md) 為公開契約，[DATA](../../docs/DATA.md) 規範資料表、版本、Decimal 與金融公式。模型只協助文件與事件理解；計價及交易確認由既有程式與使用者控制。Bedrock 預設 Mock，真實推論集中於 D 的單一 Gateway，所有嘗試至少間隔 1.1 秒。依 [AWS 設定](../../docs/AWS_SETUP.md) 使用競賽 Sandbox，依 [Agent 設計](../../docs/AGENT_DESIGN.md) 使用 Gateway。
