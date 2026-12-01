---
inclusion: always
---
# EduPay AI 技術與 AWS 規範（Kiro steering）

## 技術棧

- 後端：FastAPI、Pydantic、SQLAlchemy／Alembic、PostgreSQL 16、Python 3.12。
- 前端：React、TypeScript、Vite。
- 啟動：`make up`（Docker Compose，web 127.0.0.1:15173、api 127.0.0.1:18180）。
- 測試：`make test`（pytest 加前端 build；CI 跑同一個指令）。
- API 前綴為 `/api/v1`。成功回 `{data, revision}`，失敗回 `{error: {code, message}}`；409 代表 revision 衝突。使用者身分由伺服器端 session 寫入 `request.state.user_id`，不信任 client 傳來的 user_id。
- Migration 是單一鏈 0001→0005，新增 migration 要接在目前的 head 後面。

## AWS（競賽 sandbox）規範

完整規則見 docs/AWS_CONSTRAINTS.md、docs/AWS_SETUP.md、docs/AGENT_DESIGN.md。

- Bedrock 全隊合計每秒最多 1 個請求。**只能透過 `backend/app/integrations/bedrock/` 的共用 Gateway** 呼叫（`get_gateway().converse(...)` 或 `runtime_client(purpose)`），不要自己建 `bedrock-runtime` client。每次呼叫都要設定 `maxTokens`。
- 預設 `BEDROCK_MODE=mock`，不需要憑證。全隊同一時間只能有一台機器開 `aws` 模式。Mock 的輸出不可以說成 Bedrock 推論結果。
- 只開需要的模型。不擅自建立 S3、EC2、RDS 等資源。若要建立：S3 必須阻擋公開存取，EC2 的 Security Group 不可完全開放，RDS 不可公開存取。
- 憑證只能從 AWS SDK 的 credential provider chain 讀取（本機 `~/.aws` profile）。不得把 Access Key、Session Token、API Token、資料庫密碼、活動 Access Code、Kiro 兌換碼寫進任何檔案或 commit。
- Agent loop 要設上限（每個事件最多 3 輪 tool call），不做平行 LLM 請求，也不做多 agent。
