# backend/app/modules/agent（C：F7）

`replan(session, user_id, event)`：事件 → 依序呼叫工具 → 重建換匯計畫 → 比較舊／新 → 寫通知與 `agent_runs`。

- 工具（`tools.py`）都是只讀或純計算：A 款項、B 分配與現金流、C 匯率／區間／計畫、D 華南報價（與一般最低方案並列，不置頂）。**沒有交易建立或確認工具。**
- 去重：`agent_runs` 以 (user_id, event_id) 唯一；已完成的事件再送回傳上次結果（`deduplicated: true`），失敗的可重試（`attempts` +1）。
- 過期：`expected_revision` 必須等於 A 目前的款項版本，否則 409 `STALE_REVISION`。
- 文件事件：從 A 的 outbox（`get_pending_document_events`）驗證，完成後 `mark_document_event_processed`；失敗標 failed 可重試。
- 通知類型：事件本身（`document_confirmed`／`fx_changed`／`funding_changed`／`manual_refresh`），另外在新出現台幣缺口時發 `funding_gap`、報價低於參考價時發 `rate_trigger`。
- 規劃器（`reasoner.py`）：預設 deterministic。只有 `BEDROCK_MODE=aws` 且 `C_AGENT_LLM=enabled` 時，才透過 D 的共用 Gateway（`get_bedrock_gateway().invoke`）跑 Converse tool calling：每個事件最多 3 輪、總時間 45 秒、一次一個工具、不平行。模型只選工具與寫說明；必要工具一定補跑、allowlist 外的工具回 error、說明含工具結果以外的數字就改用模板；Gateway 失敗退回規則式並顯示「AI 說明暫時無法產生」。**目前 AWS adapter 只接受已核准的純文字，C 的真實工具循環須等審查與主辦方確認，所以不要開啟。**

| Method / path | 說明 |
|---|---|
| `POST /api/v1/agent/replan` | `{event_id, type, expected_revision, risk_profile?}` → `run_id, status, changed_fields, plans[], notifications[], tool_calls[], quotes[], funding_check` |
| `POST /api/v1/agent/replan/pending` | 處理／重試 A 尚未處理的文件事件 |
| `GET /api/v1/agent/runs` | 最近 20 次執行（工具、狀態、錯誤碼、次數） |
| `GET /api/v1/notifications` | 通知（舊值、新值、changes[]、建議行動） |
| `POST /api/v1/notifications/{id}/read` | 標為已讀 |
