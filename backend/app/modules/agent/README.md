# backend/app/modules/agent（C：F7）

`replan(session, user_id, event)`：事件 → 依序呼叫工具 → 重建換匯計畫 → 比較舊／新 → 寫通知與 `agent_runs`。

- 工具（`tools.py`）都是只讀或純計算：A 款項、B 分配與現金流、C 匯率／區間／計畫、D 華南報價（與一般最低方案並列，不置頂）。**沒有交易建立或確認工具。**
- 去重：`agent_runs` 以 (user_id, event_id) 唯一；已完成的事件再送回傳上次結果（`deduplicated: true`），失敗的可重試（`attempts` +1）。
- 過期：`expected_revision` 必須等於 A 目前的款項版本，否則 409 `STALE_REVISION`。
- 文件事件：從 A 的 outbox（`get_pending_document_events`）驗證，完成後 `mark_document_event_processed`；失敗標 failed 可重試。
- 通知類型：事件本身（`document_confirmed`／`fx_changed`／`funding_changed`／`manual_refresh`），另外在新出現台幣缺口時發 `funding_gap`、報價低於參考價時發 `rate_trigger`。
- 規劃器（`reasoner.py`）：預設使用規則式說明。`BEDROCK_MODE=aws` 且 `C_AGENT_LLM=enabled` 時用 `TextToolReasoner`：透過 D 的共用 Gateway 跑純文字 tool-calling loop。模型以 JSON 選擇唯讀工具，伺服器執行後把結果（Demo 合成資料）以文字回傳，模型再寫 2–3 句說明。每個事件最多 3 輪。金額仍全由工具計算，必要工具一定補跑；說明含工具結果以外的數字、格式錯誤或推論失敗時，改用規則式說明。D 的 provider 只收 text 區塊，所以不用 Converse 原生 toolUse（`GatewayReasoner` 保留給離線測試）。見 DECISIONS「C｜Agent 改用 Bedrock 純文字工具迴圈」。

## 本機 AWS 示範

由 D 依 [AWS 設定](../../../../docs/AWS_SETUP.md) 協調單一 Gateway 時段，沿用已驗證的推論設定檔與憑證。在同一個 API 程序的環境加上 `C_AGENT_LLM=enabled`。使用 Compose 時，把以下設定加入 D 現有的本機忽略 override 的 `api.environment`，並依 AWS 設定重建 API 容器。

```yaml
services:
  api:
    environment:
      C_AGENT_LLM: enabled
```

到「智慧換匯」輸入示範匯率並按「送出並重新規劃」，或觸發其他事件。成功時顯示「AI 說明（Bedrock）」，通知也會儲存同一段文字；「AI 通知」頁的 Agent 執行紀錄會列出模型選的工具。驗收可查看該次 API 回應的 `reasoner` 是否為 `bedrock`。重送同一事件會沿用已儲存的結果，驗收時使用新事件。

| Method / path | 說明 |
|---|---|
| `POST /api/v1/agent/replan` | `{event_id, type, expected_revision, risk_profile?}` → `run_id, status, changed_fields, plans[], notifications[], tool_calls[], quotes[], funding_check` |
| `POST /api/v1/agent/replan/pending` | 處理／重試 A 尚未處理的文件事件 |
| `GET /api/v1/agent/runs` | 最近 20 次執行（工具、狀態、錯誤碼、次數） |
| `GET /api/v1/notifications` | 通知（舊值、新值、changes[]、建議行動） |
| `POST /api/v1/notifications/{id}/read` | 標為已讀 |
