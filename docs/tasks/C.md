# C｜FX Strategy 與 AI Agent
Owner: C · branch `feat/fx-agent` · F6 F7
## P0 工作順序
1. 匯率 provider interface：公開來源／fixture fallback，標 bid/ask、時間、是否模擬；提供 B/D 同一介面。
2. 歷史波動區間與期限導向規則，保守/平衡/積極；不得宣稱預測或保證省錢。換匯步驟要在安全日前完成；資金缺口應告警。
3. Agent orchestrator：收到新文件或 FX event，讀 A/B、重算 B 成本與資金、取 D quote、重建 FX plan 和現金流、產生通知。工具呼叫/理由可用 Bedrock，金融計算為 deterministic。
4. 通知顯示變化、舊/新計畫、建議行動；換匯圖及策略 UI。事件可重試、去重，拒絕過期 revision。
## 交付
fx/agent 模組、exchange_rates/fx_plans/notifications/agent_runs；至少兩種事件端到端驗收。P1 回測（無未來資料洩漏、三基準同一安全日、報平均與最差值）、新聞事件解釋（不讓 LLM 任意調整數值）、更多通知觸發。不得把交易 confirm 當 Agent tool。

## 開發 Checklist

- [x] F6 實作可替換匯率 provider，測試缺資料時明確回傳 fixture 來源與 as_of。
- [x] F6 使用 B 的缺口與可行方案期限，驗證各風險偏好的換匯步驟總額、最晚日期及資金不足的告警。
- [x] F7 串接文件、帳戶與匯率事件，注入 A/B/D 服務，驗證去重、 stale revision 及重試。
- [x] F7 顯示通知中的舊值、新值及建議行動，完成換匯與通知畫面的正常、空白與失敗狀態。
- [x] 驗證文件補助及匯率變動兩種端到端情境。
- [x] Agent 改用 Bedrock 純文字工具迴圈（`TextToolReasoner`）：模型以 JSON 選擇唯讀工具、看工具結果後寫說明，所有事件類型都適用。腳本 Gateway 驗證正常迴圈、未知／交易工具被拒、只送 text 區塊，以及亂編數字、非 JSON、用完輪數三種退回結果。提案已記錄於 DECISIONS，待 D 審查。
- [ ] 由 D 協調共用 Gateway 時段，在實際 Sandbox 驗收「AI 說明（Bedrock）」。本次未呼叫 AWS。

驗證紀錄（2026-12-04）：`PYTHONPATH=backend BANK_RATES_MODE=off python -m pytest tests -q --ignore=tests/e2e`，314 通過、6 略過（本機 Python 3.15 暫存 venv，psycopg 未鎖版本）。先前：以既有 API 映像離線執行 `python -m pytest -q -p no:cacheprovider ../tests/unit/test_c_strategy.py ../tests/integration/test_fx_agent_api.py`，40 通過。前端 `npm run build` 通過。 `PYTHONPATH=backend python3.12 -m unittest discover -s tests/contract -p test_mock_cases.py`，3 通過。

先用 [離線 Mock](../../contracts/README.md) 的 A `obligations`、B `allocation`／`options` 與 D `quote` 開發，再用 C `rates`、`replan`、`replan_stale` 跑接收端。B 持有資金缺口及成本公式；C 使用結果並回傳換匯步驟給 B。逐項更新 [進度](../PROGRESS.md) 的 F6、F7。


## 待辦（B 提出，2026-12-01）

- [ ] F6「智慧換匯」匯率趨勢圖（`frontend/src/features/fx/FxPage.tsx` 的 `Chart`）：
  - 一直顯示橫軸（日期刻度）與縱軸（匯率刻度）。
  - 滑鼠移到線上時，出現垂直參考線與該點圓點，並顯示日期與買入／賣出價。觸控裝置也要能點選。
  - 區間切換按鈕：1 週、1 個月、3 個月、6 個月。後端 `GET /fx/history?days=` 已支援 5–260 天。
  - 合成歷史只有約 130 個交易日的日收盤，沒有日內資料，所以**不提供 1 日**。若要 1 年區間，需延長 `history_usd.json`。
  - 鍵盤可操作，圖下保留「歷史區間不是預測」的說明。

## DECISIONS 待辦（2026-12-03 處理）

- [x] 回覆 B「B 串接 C」：`funding_changed` 文案、短時間多次變更不合併。
- [x] 回覆 A「文件確認後重規劃」4 個問題；沒有變動的自動事件不發通知；未帶風險偏好時沿用上次。
- [x] 回覆 A「編輯已確認的款項」：新增 `obligation_edited` 事件。
- [x] B「換匯分工」第 1 點：`get_rates` 基準改用 B `market_rate`，抓不到退回 fixture 並標示。
- [x] 第 2 點：每批標示 B `exchange_bank` 指定的銀行並加計差價；刷卡款項不排批次；新增 `selection_changed` 給 B 呼叫。
- [ ] 第 3 點：歷史改用 FRED `DEXTAUS`，待全隊確認資料來源與比賽規則（目前合成序列已平移到牌告水準並標示）。
- [x] 第 4 點：文案維持「趨勢與區間」、不稱預測。

## 實作狀態（feat/fx-agent）

- 已完成 P0：見 `backend/app/modules/fx/README.md`、`backend/app/modules/agent/README.md`。
- 「帳戶事件」：B 帳戶變更已送 `funding_changed`；A 的 `document_confirmed`／`obligation_edited` 與 B 的 `selection_changed` 待 A、B 接上。
- 未做（P1）：回測、新聞事件解釋、更多通知觸發。


AWS 與 Mock 接線見 [C_FX_AGENT.md](C_FX_AGENT.md)。工具迴圈須有步驟與時間上限，使用 D 的共用 Gateway。
