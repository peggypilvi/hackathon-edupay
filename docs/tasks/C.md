# C｜FX Strategy 與 AI Agent
Owner: C · branch `feat/fx-agent` · F6 F7
## P0 工作順序
1. 匯率 provider interface：公開來源／fixture fallback，標 bid/ask、時間、是否模擬；提供 B/D 同一介面。
2. 歷史波動區間與期限導向規則，保守/平衡/積極；不得宣稱預測或保證省錢。換匯步驟要在安全日前完成；資金缺口應告警。
3. Agent orchestrator：收到新文件或 FX event，讀 A/B、重算 B 成本與資金、取 D quote、重建 FX plan 和現金流、產生通知。工具呼叫/理由可用 Bedrock，金融計算為 deterministic。
4. 通知顯示變化、舊/新計畫、建議行動；換匯圖及策略 UI。事件可重試、去重，拒絕過期 revision。
## 交付
fx/agent 模組、exchange_rates/fx_plans/notifications/agent_runs；至少兩種事件端到端驗收。P1 回測（無未來資料洩漏、三基準同一安全日、報平均與最差值）、新聞事件解釋（不讓 LLM 任意調整數值）、更多通知觸發。不得把交易 confirm 當 Agent tool。
