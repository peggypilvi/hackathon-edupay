# API Contract v0.1
共用前綴 `/api/v1`。成功回 `{ "data": ..., "revision": 1 }`；失敗回 `{ "error": {"code":"...","message":"..."} }`。HTTP 400/401/403/404/409/413/415/422/503；409 表示 revision 衝突。欄位型別見 DATA.md，金額一律字串。

目前可呼叫的 starter 端點由 D 維護：

| Method / path | Response | 使用方 |
|---|---|---|
| GET /health | `{"status":"ok"}` | Compose 健康檢查 |
| GET /api/v1/demo/status | `{"data":{"is_mock":true},"revision":1}` | 前端示範身分標示 |
| GET /api/v1/dashboard | `fixtures/demo.json` 與其 revision，以共用 envelope 回傳 | 工作區唯讀示範畫面 |

實際路由的 OpenAPI 由 FastAPI 在 `/openapi.json` 產生，也可用 `make openapi` 匯出。新增使用者資料端點前，先接上伺服器端 session 和使用者隔離。

A endpoints 已加入 FastAPI，但需經驗證的 session 將 UUID 寫入 server-side
`request.state.user_id` 才能使用。匯入的 multipart 可含多個 `files`（PDF/JPEG/PNG）
及可選 `manual` JSON 字串；單檔上限 15 MiB、單次 30 MiB、最多 10 個檔案。
僅上傳檔案且沒有可用抽取器時回傳 `extraction_status: "needs_correction"`，不會捏造抽取結果；也可只提交 `manual` JSON 草稿。
確認 request 帶 `expected_revision` 及修正後的 `proposed_obligations[]`、
`deductions[]`、`incomes[]`、`excluded[]`、`evidence[]`；只有確認後才寫入
obligations/deductions/incomes。文件與付款回應保留來源頁碼、原文片段；金額為十進位字串。

| Owner | Method / path | Request | Response data |
|---|---|---|---|
| A | POST /documents/import | multipart files[]? and/or manual? | extraction_id, extraction_status, document_ids[], documents[]（id, filename：本次上傳的檔名，依上傳順序、重複檔案只列一次；確認頁依檔案分組用）, proposed_obligations[], deductions[], incomes[], excluded[], evidence[] |
| A | POST /documents/{id}/confirm | edited extraction, expected_revision | obligations[], deductions[], incomes[], event_id, plan_update |
| A | GET /obligations | — | obligations[] 含 net_amount/latest_send_date |
| A | GET /documents | — | documents[]（id, filename；只有使用者自己上傳過的檔名，不含內容、雜湊或儲存位置；用來把來源的 document_id 顯示成檔名） |
| A | GET /incomes | — | incomes[]；envelope 的 revision 是使用者 revision，編輯或刪除收入時當 expected_revision |
| A | GET /deductions | — | deductions[]（id,obligation_id,amount,currency,condition,effective_status,來源） |
| A | PATCH /deductions/{id} | expected_revision（所屬款項的 revision）＋ amount／condition／effective_status；不可改幣別與所屬款項 | deduction,obligation,plan_update（A 提案，待 B/C/D 審查，見 DECISIONS） |
| A | DELETE /deductions/{id} | expected_revision（query，所屬款項的 revision） | id,removed,obligation,plan_update |
| A | PATCH /incomes/{id} | expected_revision（使用者 revision，只檢查不遞增，B 的選定方案不會因此過期）＋ name／amount／expected_date／condition／status；不可改幣別 | income,plan_update |
| A | DELETE /incomes/{id} | expected_revision（query，使用者 revision） | id,removed,plan_update |
| A | PATCH /obligations/{id}/status | status, expected_revision | obligation |
| A | DELETE /obligations/{id} | expected_revision（query）；只限待繳款項，`sent`／`received` 回 409 `OBLIGATION_LOCKED` | id,removed,removed_deductions,selection_cleared,plan_update（A 提案，待 B/C/D 審查，見 DECISIONS） |
| A | PATCH /obligations/{id} | expected_revision＋要改的欄位（name、payee、gross_amount、due_date、allowed_methods、reference_no、recipient_details；不可改 currency；allowed_methods 只接受 wire／card／third_party／ach） | obligation＋plan_update（A 提案，B/C 已同意，待 D 審查，見 DECISIONS） |
| B | GET /accounts | — | accounts[]（含 status：active/revoked/expired） |
| B | POST /accounts | bank_code,type,currency,balance,available_amount（金額字串，拒絕 number） | account＋plan_update |
| B | PATCH /accounts/{id} | editable fields（僅手動帳戶，連結帳戶 409） | account＋plan_update |
| B | DELETE /accounts/{id} | —（僅手動帳戶） | id,removed,plan_update |
| B | GET /accounts/{id}/transactions | — | transactions[]（華南模擬 API；手動帳戶為空）,is_mock,source |
| B | GET /obligations/{id}/exchange-bank | — | needs_fx,method,bank_id,name,source(selected/cheapest),ask,bid,markup_vs_mid,market_mid,as_of（給 C：外幣在哪家換） |
| B | GET /reference/market-rate?currency=USD | — | currency,bid,ask,mid,best_ask,best_bid,banks[](bank_id,name,bid,ask,markup_vs_mid,as_of),provider,source,as_of,is_mock；抓不到為 null |
| B | GET /connections | — | connections[] |
| B | POST /connections/mock | bank_code,consent | connection,accounts[],plan_update |
| B | DELETE /connections/{id} | — | connection（revoked）＋plan_update |
| B | GET /funding/summary | — | balances_by_currency,credit_limits,accounts[],connections[],excluded_account_ids,funding_revision |
| B | POST /funding/allocate | selected_account_ids?（款項與帳戶由伺服器讀，不收 client 款項） | allocations[],gaps[],net_amounts,revision,funding_revision |
| B | GET /cashflow | months? | months[],gaps[],feasible,beyond_window[],unscheduled_incomes[],assumptions[],fx_plan,rates[],funding_revision |
| B | GET /obligations/{id}/options | — | eligible_options[],ineligible_options[],huanan_linked,partner_offer,selection,funding_revision |
| B | GET /reference/banks | — | banks[]（rates[], wire, verification, source_url）,rates_fetched_at,disclaimer |
| B | GET /reference/cards | — | cards[]（overseas_fee_rate, reward_rate, reward_note, verification, source_urls） |
| B | POST /reference/refresh | — | status,banks{} |
| B | PUT /obligations/{id}/selected-option | option_id,expected_revision | selection,plan_update |
| B | DELETE /obligations/{id}/selected-option | — | obligation_id,removed,plan_update |

B 帳戶／連結寫入回應的 `plan_update`：`updated`（已送 `funding_changed` 給 C 並重規劃）／`failed`（帳戶已儲存，計畫待更新）／`skipped`（尚無待付款項）。`/cashflow` 的 `fx_plan` 標示是否採用 C 已儲存的換匯步驟及是否過期；`rates` 為實際使用的報價（C `get_rates`）。細節見 `backend/app/modules/funding/README.md`。

| C | GET /fx/rates | currency | rates[] |
| C | GET /fx/plans | — | plans[] |
| C | POST /agent/replan | event_id,type,expected_revision,risk_profile? | run_id,status,changed_fields,plans[],notifications[] |
| C | GET /notifications | — | notifications[] |
| C | POST /demo/fx-event | currency,ask | event_id,revision |
| C | GET /fx/history | currency,days | points[],current,range（合成資料） |
| C | POST /agent/replan/pending | risk_profile? | 處理／重試 A 待處理文件事件的結果[] |
| C | GET /agent/runs | — | runs[]（tool_names、status、attempts） |
| C | POST /notifications/{id}/read | — | notification |
| D | GET /session | — | customer_status,is_mock |
| D | POST /demo/link-huanan | consent | customer_status,is_mock |
| D | GET /huanan/quotes/{obligation_id} | — | quote,eligibility,baseline_delta,valid_until |
| D | POST /huanan/drafts | obligation_id,option_id,expected_revision | draft,requires_extra_confirmation |
| D | POST /huanan/drafts/{id}/confirm | reviewed,extra_confirmed,idempotency_key,expected_revision | transaction,status,is_mock |
| D | GET /huanan/transactions | — | transactions[] (P1 sync) |
| D | GET /huanan/funding-zone | — | connection_active,payments[],is_mock (P1) |

H4 僅允許已連結的模擬華南客戶查閱本人款項，訪客回 403。每筆 `payments` 包含 `obligation_id`、`name`、`currency` 與十進位字串 `required`、`allocated`、`gap`。以有效授權的模擬華南存款和未匯出的款項試算；授權失效時 `connection_active` 為 false、配置金額為零。端點不寫入帳戶或配置。

H3 的 `data` 是交易陣列，每筆含 `id`（H2 草稿 ID）、`obligation_id`、`payment_reference`、`amount`（十進位字串）、`currency`、`confirmed_at`、`transfer_status: sent_mock`、`receipt_status` 與 `is_mock: true`。依原款項 ID、參考編號、淨額、幣別比對；相符且款項已標為 `received` 時回 `received`，相符但尚未收款回 `pending`，其餘回 `needs_review`。僅本人已確認交易列入，訪客回 403。此唯讀路由隨 H2 掛載於隔離驗收環境。

A 確認文件與編輯款項回應的 `plan_update` 值同 B：`updated`／`failed`（資料已儲存，計畫待更新）／`skipped`（`NO_OPEN_OBLIGATIONS`、`NO_CHANGES`，或確認重複送出時 `ALREADY_PROCESSED`）。見 DECISIONS「A→C 文件確認後重規劃」。

C `replan` 的 `type`：`document_confirmed`（A 確認文件）、`obligation_edited`（A 編輯款項，2026-12-03 新增）、`funding_changed`（B 帳戶變更）、`selection_changed`（B 選定付款方案，2026-12-03 新增）、`fx_changed`（示範匯率事件）、`manual_refresh`。未帶 `risk_profile` 時沿用使用者上次的偏好。自動事件沒有變動時 `notifications` 為空。`get_rates` 基準為 B 的各行牌告平均（`source=bank_board_average`），抓不到時退回 fixture；換匯步驟附 `bank_id`、`bank_name`、`bank_source`。見 DECISIONS「C 回覆：重規劃事件與換匯分工」。

A status 值為 `funding_pending`、`funding_partial`、`ready`、`sent`、`received`；
PATCH request 為 `{status, expected_revision}`。`sent` 不代表 `received`。
收入的 `status` 為 `pending_review` 或 `confirmed`；只有明確確認的 deductions
會影響 net amount，incomes 不會被當作抵扣。

### D 模擬 session

`GET /api/v1/session` 首次呼叫時取得 HttpOnly session cookie，初始狀態為 `guest`。沿用該 cookie，送 JSON `{"consent":true}` 至 `POST /api/v1/demo/link-huanan` 後取得 `huanan_linked`。缺少有效 session 回 401，拒絕同意回 400，非布林欄位回 422。重複連結維持相同狀態。這兩個端點的 revision 只表示模擬身分狀態，款項及交易計畫仍依各自的 revision 驗證。此流程需要已遷移的 PostgreSQL。

`GET /api/v1/huanan/quotes/{obligation_id}` 以目前 session 的未結清款項報價。訪客可查看，已連結且方案可行時 `eligibility` 為 true。`quote` 使用 B 的付款方案欄位；無適用方案則為 null。`baseline_delta` 為華南預估成本減未套華南優惠的最低可行成本，無法比較回 null。 `valid_until` 標示優惠停止適用的時間。報價為模擬，未產生交易草稿。

## Service contracts（同一 backend 內 Python 函式，不必 HTTP 自呼叫）
A `get_obligations(user_id)` / `get_incomes(user_id)`，並以 `get_pending_document_events(user_id)` / `mark_document_event_processed(...)` 交接可重試事件；B `allocate_funds(obligations,accounts,rates)` / `compare_options(obligation,accounts,rates,offers=None)` / `calculate_cashflow(snapshot,fx_ranges)`；C `get_rates(currencies)` / `build_fx_plan(snapshot,risk_profile)` / `replan(user_id,event)`；D `get_quote(obligation,snapshot)` / `create_draft(user_id,option_id,revision)`。
所有 service 回傳結構化結果或 domain error；A/B 更新後觸發 C；C 取得 D quote 後加入 baseline 比較，不因華南而置頂。H1 差額基準為未套華南專屬優惠的最便宜可行方案，若無可行方案顯示 N/A。C 可將只讀工具及計算工具包裝成 Bedrock tool calling；確認交易不暴露給 LLM。

## 共同例子
`fixtures/demo.json` 為完整小型情境；`contracts/examples.json` 為 response 形狀。規格有變更先 PR 修改文件與 fixture，再通知依賴方。
