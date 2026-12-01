# 共用資料規格（v0.1）
金額在 JSON 為十進位字串，DB NUMERIC(20,6)，Python Decimal；不得用 float 作權威金額。幣別 ISO 4217（TWD/USD/CAD 等）；匯率定義 TWD per 1 FX；日期 YYYY-MM-DD；時間 RFC3339 含時區；ID 字串 UUID（fixture 可用可讀 ID）。所有使用者資料附 user_id；API 不信任 client 自填 user_id。共同 revision 避免舊計畫覆蓋新計畫。

| Entity / table | Owner | 欄位（除 id、user_id、created_at、updated_at） |
|---|---|---|
| users | D | customer_status: guest/huanan_linked；demo flag |
| documents | A | filename, mime_type, storage_ref, extraction_status, content_hash |
| payment_obligations | A | name,payee,currency,gross_amount,due_date,allowed_methods,reference_no,source_document_ids,recurrence,status,revision,recipient_details |
| deductions | A | obligation_id,amount,currency,condition,effective_status,source_document_id |
| incomes | A | name,currency,amount,expected_date,condition,status,source_document_id |
| bank_connections | B | bank_code,scope,status,expires_at,last_synced_at |
| financial_accounts | B | bank_code,type,currency,balance,available_amount,connection_id,source,as_of,card_fee_rate,card_reward_rate |
| funding_allocations | B | obligation_id,account_id,amount,currency,plan_revision |
| payment_options | B | obligation_id,method,provider,cost_twd,new_cash_twd,fee_breakdown,arrival_business_days,latest_send_date,eligible,reason,as_of,revision |
| exchange_rates | C | provider,currency,bid,ask,as_of,is_mock |
| fx_plans | C | currency,required_amount,steps:[date,amount,reason],risk_profile,revision,as_of |
| notifications | C | event_id,type,old_summary,new_summary,action,read_at,revision |
| agent_runs | C | event_id,revision,status,tool_names,error_code |
| bank_offers | D | eligibility,fee_discount,fx_discount,valid_until,is_mock |
| transactions | D | obligation_id,option_id,plan_revision,kind,status,amount,currency,confirmation_ref,idempotency_key |

FK：deductions→obligations；allocations→accounts/obligations；options→obligations；transactions→obligations/options；connection_id nullable；來源文件需保留定位（page / quote / field）。每項抵扣只計一次，未確認的條件式補助不計已生效抵扣；收入不重複當抵扣。淨額=max(0,gross−有效抵扣)。

A implementation also uses an internal `document_extractions` review record plus
per-user revision and retryable event-outbox records. These are implementation
details, not additional client-owned identities. `documents.storage_ref` currently
holds a content-hash reference only; upload bytes are not persisted. Document
`extraction_status` may be `needs_correction` when structured extraction is
invalid or no extraction provider is configured. Evidence stores optional
`document_id`, `page_number`, `quote`, and `field_path`.

## 狀態
文件 pending_review/confirmed/rejected；款項 funding_pending/funding_partial/ready/sent/received；付款風險及逾期另以旗標表示，不能僅以匯出推定收到。銀行連結 manual 或 mock，授權 active/revoked/expired。交易 draft/confirmed_mock/sent_mock/failed_mock；不代表真實交易。信用卡額度不列存款資產；跨行帳戶以 connection+external id 去重，手動重複由使用者確認。

## 計算規則
- 截止日是對方應收日期；最晚匯出日＝扣到帳營業日，電匯預設 5；MVP 僅週末排除，明示未涵蓋各國假日及 cut-off。
- 付款成本＝外幣經濟價值（既有外幣亦計價，採一致估值基準）＋新增換匯成本差額及各項費用−適用回饋；實作時可直接把既有外幣估值與新增換匯成本分開相加，避免重複。另顯示新增台幣支出。不可行方案保留原因但不排名。
- 資金分配不得超過可用餘額；依期限檢查未來收入可用日期；未確定收入以情境呈現；不得把同一美元餘額同時用於學費及住宿。
- 現金流按月以原幣計算，再換台幣區間；信用卡在還款月計支出；保守缺口用支出上限。
- 換匯步驟總量等於該幣別未備足金額，日期不晚於最晚安全換匯日；若已有缺口／無可行方案，須顯示而非假裝可完成。
