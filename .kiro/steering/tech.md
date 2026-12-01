---
inclusion: always
---
# 技術與共用契約

- **技術：** React／TypeScript／Vite、FastAPI／Pydantic、PostgreSQL 16、SQLAlchemy／Alembic、Docker Compose、Python 3.12。
- **啟動與測試：** `make up` 啟動（web 127.0.0.1:15173，api 127.0.0.1:18180）；`make test` 跑 pytest 加前端 build，CI 執行相同指令。
- **API：** 以 [API](../../docs/API.md) 為公開契約，前綴 `/api/v1`。成功回 `{data, revision}`，失敗回 `{error: {code, message}}`；409 表示 revision 衝突。使用者身分由伺服器端 session 寫入 `request.state.user_id`，不信任 client 傳來的 user_id。
- **資料與 migration：** [DATA](../../docs/DATA.md) 規範資料表、版本、Decimal 與金融公式。Alembic 保持單一鏈，新的 migration 接在目前的 head 之後。

## AWS 與 Bedrock

- 依 [AWS 設定](../../docs/AWS_SETUP.md) 使用競賽 Sandbox，依 [AWS 限制](../../docs/AWS_CONSTRAINTS.md) 守規則，依 [Agent 設計](../../docs/AGENT_DESIGN.md) 使用 Gateway。
- Bedrock 全隊合計每秒最多 1 個請求，重試也算在內。真實推論只透過 D 的單一 Gateway：`get_bedrock_gateway().invoke(BedrockRequest(...))`，位於 `backend/app/integrations/bedrock/`。每次嘗試至少間隔 1.1 秒。不要自己建立 `bedrock-runtime` client。
- 預設 `BEDROCK_MODE=mock`。AWS 模式需要 `BEDROCK_SINGLE_GATEWAY_OWNER=true`，全隊同一時間只能有一個程序開啟，由 D 協調。目前只有非金融合成文字路徑可用。A 已確認合成財務文件測試獲主辦方允許；D 完成可信 fixture provenance 與 Gateway 審查前，A 的 AWS 文件上傳仍採手動輸入。
- 模型只協助文件與事件理解；計價與交易確認由既有程式和使用者控制。Agent 迴圈要設步驟與逾時上限，不做平行請求，也不做多 agent。
- 不擅自建立 AWS 資源或啟用模型。S3 不公開，EC2 的 Security Group 不完全開放，RDS 不公開存取。
- 憑證只走 SDK Credential Provider Chain。Access Key、Session Token、密碼、活動 Access Code、Kiro 兌換碼都不得寫進任何檔案或 commit。
