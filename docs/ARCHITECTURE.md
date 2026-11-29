# 系統架構
```mermaid
flowchart TD
 UI[React Web] --> API[FastAPI]
 API --> A[A 文件與款項]
 API --> B[B 資金與成本]
 API --> C[C FX 與 Agent]
 API --> D[D 華南服務]
 A --> DB[(PostgreSQL)]
 B --> DB
 C --> DB
 D --> DB
 A --> LLM[Bedrock]
 C --> LLM
 C --> B
 C --> A
 C --> D
 B --> FX[匯率 provider]
 C --> FX
 D --> B
```
## 邊界
- A 擁有已確認款項、抵扣及收入；未確認抽取不進計算。
- B 擁有資金、付款選項、現金流及純計算引擎；提供不含華南優惠的 baseline，亦可接受已驗證優惠參數重算；不呼叫 D，避免循環。
- C 擁有匯率 provider、換匯計畫、通知、重規劃 orchestrator；B/D 只讀共用匯率介面，不呼叫 C 的重規劃。
- D 擁有使用者身分、優惠、交易草稿、共用 UI、部署及 integration；H1 呼叫 B 純成本函式，H2 讀 A/B/C 最新資料。
- 共用模組由 D 維護，變更須相關 owner review。模組內 router/service/repository/schema；跨模組只透過公開 service contract，不直接修改別人的表。

## 事件與一致性
A 確認文件或 B 修改帳戶後提交 DB，再呼叫 C 的 `replan`；C 匯率更新也走同一入口。MVP 同步函式即可，不需 Kafka/Celery。失敗要顯示計畫待更新並可重試，不回滾已確認文件。以 user_id + input_revision + event_id 去重；計畫附 revision、as_of，禁止用過期草稿提交模擬交易。重規劃順序：讀 A/B → 取匯率 → B 計算基礎方案與資金 → D 報價 → C 確定策略 → B 更新現金流 → 儲存計畫與通知。換匯區間先算再給 B 現金流，避免互相遞迴。

## 安全
所有 endpoint 在 server 依 session user_id 過濾；demo 身分切換為明確標示的模擬，不是正式驗證。文件資料不得視為指令；只允許 schema 輸出、人工確認，不執行文件中的 prompt。LLM 不計算權威金額、不取得銀行密碼、不提交交易。實際匯款帳號需銀行及使用者驗證；禁止上傳真實敏感文件到公開 repo 或 log。秘密用環境變數；AWS 權限最小化。資料用途及授權可撤銷，取消連結應清除或停用對應快照。
