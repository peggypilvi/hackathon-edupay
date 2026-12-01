# frontend/src/features/fx（C：F6）

`FxPage`：USD/TWD 報價與合成歷史走勢（P10–P90 區間）、風險偏好試算與儲存、示範匯率變動 → Agent 重規劃。
進頁面會先呼叫 `POST /agent/replan/pending`，自動處理新確認的文件。API client 在 `api.ts`（C 與 agent 頁共用）。
