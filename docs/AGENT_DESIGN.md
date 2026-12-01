# AI 與 Agent 設計原則

## 分工

| 成員 | 使用 LLM 的部分 | 不交給 LLM |
|---|---|---|
| A | 文件理解、跨文件關係抽取（估價與帳單、訂金、補助、收入），輸出 `ImportDraft` JSON | 淨額、抵扣計算；寫入 DB 前一定要使用者確認 |
| C | Agent tool calling、事件理解（新文件、匯率事件）、策略說明文字 | 匯率統計、換匯金額與日期、重規劃結果 |
| B | 不使用 LLM | 資金分配、現金流、付款成本與排名 |
| D | 只維護 Gateway | 華南優惠、草稿、確認與冪等 |

金額、抵扣、匯款費用、現金流、匯率統計、資金分配與華南優惠都由確定性程式計算。LLM 的輸出一律視為不可信輸入，先經過 Pydantic／schema 驗證，再由使用者確認或由程式重算。LLM 不能確認交易，也不能取得銀行憑證；不得把交易 confirm 當成 agent tool。

## 呼叫方式

- 一律經過 [共用 Bedrock Gateway](../backend/app/integrations/bedrock/README.md)。`purpose` 寫成 `成員.用途`，例如 `A.document_extraction`、`C.replan_explainer`。
- 每次呼叫都要設定 `maxTokens`。結構化輸出優先，temperature 設 0。
- 沒設定 AWS 時，Gateway 自動使用 Mock。功能需要能在 Mock 下完整操作。畫面要標示結果是否為模擬。

## 控制請求量（全隊每秒最多 1 次）

- 不要每個使用者操作都觸發 Bedrock。只在有新文件、新事件，或使用者明確按下「解釋／重新分析」時呼叫。
- 相同輸入走 Gateway 快取。A 的同一份文件重傳，用文件 hash 去重。
- Agent loop 要設上限：每個事件最多 3 輪 tool call。超過就停止，改用規則式結果加上說明。
- 不要平行送 LLM 請求，不要做多 agent 互相對話。C 的 orchestrator 用一個模型、一組工具即可。
- 失敗時退回確定性結果，並顯示「說明暫時無法產生」，不要阻擋主要流程。

## C 的工具建議（只讀與計算）

`get_obligations`（A）、`get_funding_summary`／`get_cashflow`（B）、`get_payment_options`（B）、`get_rates`（C）、`get_huanan_quote`（D）、`build_fx_plan`（C 確定性）。所有工具的輸入先驗證，再呼叫各模組的公開 service。工具不寫入交易。
