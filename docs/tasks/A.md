# A｜AI 文件理解與繳費管理
Owner: A · branch `feat/document-payment`（A 實際使用 `Tina`）· F1 F2 F8
## P0 工作順序
1. 定義 extraction schema，PDF/圖片輸入及手動表單；文件抽取預設使用 Bedrock adapter，開發環境為 Mock；真實文件只可在有可信合成來源的核准路徑送出。
2. 多文件關係：估計 vs 帳單、重複、訂金抵扣、補助、收入；來源頁碼與原文片段；日期/幣別正規化。
3. 確認頁：使用者可修正、推翻 excluded，確認後才寫 DB；同文件重傳不重複建立款項。
4. CRUD/讀取 API、淨額、時間軸、手動狀態；付款方案選定後用 B 到帳日重算。
5. 文件確認後發出 event_id/revision 給 C；準備虛構 demo 文件及測試。
## 交付
`documents`、`payments` backend 與前端 features；documents/obligations/deductions/incomes tables；提供 C/B/D 所需只讀 service。驗收：fixture 學費 16830−500−2000=14330；新補助前 16330；保險若已包含不得再建；收入與抵扣不重複；無效 LLM output 顯示待修正。P1 水單；P2 Email。01–06 文件與 22430 總額由 B 製作，位於 `origin/backup-before-replace`（commit `dc92d07`），已原樣複製到 `fixtures/documents/sample_set/`，不修改、不捏造；驗收見 `tests/integration/test_sample_set_acceptance.py`。

## 開發 Checklist

- [x] F1 實作 PDF／圖片選擇、上傳與手動輸入，測試不支援的格式與重複檔案。
- [x] F1 驗證抽取結果、來源及抵扣／收入分類，讓使用者修正並確認後才寫入。
- [x] F1 停用 Gemini provider，改以 Bedrock adapter 為預設；本機預設 Mock，未接可信合成來源前 AWS 模式維持手動輸入。
- [x] F2 串接款項與收入 API，驗證學費 16330 → 14330。
- [x] F2 在款項總覽依 B 已選方案的到帳工作日計算最晚匯出日；未選、取消或款項／資金版本過期時回到原本計算，並有整合測試。
- [x] F2 新增編輯已確認款項（`PATCH /obligations/{id}`，不可改幣別、已匯出／已收款鎖定、版本衝突 409），前端繳費總覽可編輯；待 B、C、D 審查，見 DECISIONS。
- [x] F2 刪除待繳款項（`DELETE /obligations/{id}`，硬刪除款項與其抵扣，先經 B 的 `clear_selection` 移除選定方案，已匯出／已收款不可刪）；待 B、C、D 審查，見 DECISIONS。
- [x] F2 編輯與刪除單筆抵扣與收入（`GET/PATCH/DELETE /deductions`、`PATCH/DELETE /incomes`；抵扣以所屬款項 revision、收入以使用者 revision 檢查版本，不需 migration）；待 B、C、D 審查，見 DECISIONS。
- [x] F8 完成手動狀態更新，驗證過期 revision 與匯出／收款狀態分離。
- [x] 建立確認事件 outbox，驗證確認重試與事件失敗後可重試。
- [x] 由 C 消費文件確認事件並執行重規劃，完成端到端整合（API／後端層）。C 的 `process_pending_documents` 與 `/agent/replan/pending` 讀取 A 的 `get_pending_document_events`；`tests/integration/test_fx_agent_api.py` 涵蓋確認→重規劃（16330→14330）、事件去重、過期 revision 409、失敗後重試與使用者隔離。確認後自動重規劃已於 2026-12-03 實作（A 確認 commit 後同步呼叫 C 的 `replan`，見進度紀錄）。

先用 [離線 Mock](../../contracts/README.md) 的 A `document_import`、`obligations`、`confirm_stale` 驗證介面。B 到帳日及 C 重規劃未完成時，在測試注入固定回應。逐項更新 [進度](../PROGRESS.md) 的 F1、F2、F8。

## 實作狀態

目前已加入 A 專屬 SQLAlchemy models/migration、文件匯入與確認 API、
obligations/incomes/status API，以及繳費工作區 UI。上傳只檢查 PDF/JPEG/PNG
並在記憶體處理；文件抽取預設使用 Bedrock adapter，透過 D 的共用 Gateway。
本機 `BEDROCK_MODE=mock` 不呼叫外部模型，未抽出項目時使用者可手動輸入。
AWS 模式的通用上傳仍停用，因 HTTP 上傳沒有可信的合成資料來源標記；需由 D
審查並接好伺服器端受控合成 fixture 路徑後，才能用 Bedrock 做文件推論。
抽取使用 JSON 而非 agent，並由 Pydantic 與使用者 review 把關；無效抽取會標示需修正。
D 的 demo session 已透過 `attach_session_user` 接入 A/B router，將已驗證 cookie
對應的 UUID 放入 `request.state.user_id`；沒有有效 session 時仍拒絕存取。
文件確認會建立待處理 `event_id`；C 的 `process_pending_documents`／`/agent/replan/pending` 已會消費這些事件（見下方 checklist）。確認文件與編輯款項後會自動呼叫 C 重規劃（2026-12-03 實作）。

**舊 AWS 帳戶紀錄（Nova Lite）：**Bedrock adapter 的 request/output 與失敗路徑以假 client 測試。當時建議模型為
`amazon.nova-lite-v1:0`（ap-southeast-2 on-demand；可處理 PDF/圖片，但不支援
Bedrock 原生 structured outputs，仍由 Pydantic 與使用者確認把關）。AWS CLI 可列出
該區域模型，但 Boto3 直接讀取 `aws login` profile 缺少 `botocore[crt]`。
一次合成 PDF 線上 smoke test 收到 `ThrottlingException: Too many tokens per day`；
帳戶方案為 FREE；Cross-Model Max Tokens Per Day 套用值為 150,000,000，
但 Nova Lite on-demand tokens/minute 為 0，且未查到其他正的 per-model
tokens/minute 配額。兩種限制都會影響 bedrock-runtime，線上抽取尚未驗收。
未使用真實文件；釐清 per-model quota 或 AWS throttle 原因前不重試。

**Demo provider（2026-11-30）：**暫時改用 Gemini Developer API 的
`gemini-3.1-flash-lite`，因 AWS 帳戶的 Nova Lite on-demand TPM 為 0，合成
PDF live test 曾收到 throttling。此為 demo 替代方案，不代表正式環境選型。
Gemini adapter 已接入，並以合成 PDF 完成 live smoke test：成功抽取
`USD 125.00`、到期日及收款方，回應通過 `ImportDraft` 驗證；測試期間曾遇
一次暫時性 `503 UNAVAILABLE`，稍後重試成功。這只驗證 provider 呼叫及抽取，
不代表完整匯入 API 的線上路徑已驗收；D demo session 現已接入。只送合成／去識別文件；Google
條款允許將免費層輸入與回覆用於改善產品，且可能由人工檢視，所以禁止送入
真實財務、個資或機密文件。
Gemini API key 經 `GEMINI_API_KEY` 環境變數傳入，不可提交到版本庫。

`fixtures/documents/demo_import.json` 是合成抽取樣本，不是從 01–06 PDF 抽出的結果；01–06 見 `fixtures/documents/sample_set/`。
Gemini adapter 初次整合時 Docker 後端 28 項測試通過（fake Bedrock/Gemini
client），並另以合成 PDF 完成 live smoke test；合併 B/D 後的最新整體驗證見下方紀錄。
先前前端 TypeScript check、Vite production build 與 SQLite migration upgrade 成功。
D demo session 已接入；C 事件消費及完整端到端驗收仍未完成。

**2026-12-01 切回 Bedrock：**A 確認主辦方明確允許使用完全虛構的合成財務文件開發／測試，Region 為 `us-west-2`。已停用 Gemini provider 與其 runtime dependency，文件抽取改以 Bedrock 為預設；模型及新 Sandbox profile 尚待本機驗證。這項許可不代表可將任意使用者上傳送往 AWS：通用上傳仍走手動輸入，待 D 審查可信 fixture provenance 與共用 Gateway 支援後再做文件推論。

## 進度紀錄
- 2026-12-03 確認頁依檔案分組
  - 匯入回應新增 `documents`（id、本次上傳的檔名，只新增欄位）。同時上傳多份文件時，確認頁每份文件一個區塊，標題是檔名與「n 筆待確認、n 筆不列入」；合併自多份文件的款項註明也出現在哪些檔案；文件來源每一條都標上檔名。只有一個來源時維持原本的排版，但來源仍標檔名。
  - 繳費總覽的已確認款項與收入，文件來源也標上檔名：新增唯讀 `GET /api/v1/documents`（只回 id 與檔名，限本人）。
  - 驗證：新增 `test_import_lists_the_uploaded_files_in_order`；Chrome 以 AWS 對 11、12 號的實際抽取結果模擬兩份檔案的匯入，確認兩個區塊各自列出 11 號 2 筆款項加 1 筆抵扣、12 號 1 筆款項加 1 筆不列入，來源顯示檔名。
- 2026-12-03 編輯與刪除單筆抵扣與收入；修正 B 的 01–06 抽取
  - 功能：新增抵扣列表與編輯／刪除、收入編輯／刪除 API，繳費總覽每筆款項下列出抵扣並可編輯、刪除，收入也可編輯、刪除；刪除共用確認對話框。本機那筆錯誤的 Enrollment Deposit 500 抵扣現在可以從畫面刪除。
  - 抽取：prompt 新增第 14–16 條（只有帳單建立款項、付款時程表的押金是其中一期、寫出扣除後應繳就用應繳金額），程式新增第 17 條（會把整筆款項扣到 0 的抵扣移到 excluded）；`expected/sample_02` 依 B 的原始 Typst 檔補上收款資料。AWS 重跑：B 從 2/6 → 4/6，`a_demo` 維持 6/6；03、06 用 prompt 修不掉（見 DECISIONS）。
  - 驗證：Docker 全套 373 passed、10 skipped；PostgreSQL 全套 383 passed；`tsc` 通過；Chrome 自動操作實際畫面確認抵扣確認、刪除與收入編輯、刪除都正確。
  - A 決定：編輯或刪除收入只檢查、不遞增使用者 revision，B 的選定方案不會因此過期，B 不需改（假設不會兩個分頁同時改同一筆收入）。新增測試確認編輯與刪除收入後選定方案仍有效；Docker 378 passed、10 skipped；PostgreSQL 388 passed。
- 2026-12-03 AWS 實測 demo set PDF，新增抽取規則第 11–13 條
  - 經網頁同一支 import API 上傳 PDF（白名單已含 `a_demo`）。第一次 4/6 通過：13 號把已套用的 40 折扣建成抵扣、16 號兩期津貼被合成一筆。prompt 加上「已套用的折扣不是抵扣」「一個日期一筆」「excluded 原因用中文」後 **6/6 通過**。
  - A 決定同一收款方、同一截止日的費用算一筆款項（後續計算以日期為單位），`a_demo` 預期與測試改為 6 筆款項。
  - 同時段重跑 B 的 01–06：新 prompt 2/6、舊 prompt 0/6，沒有退步；02–04、06 仍有抵扣與保險的判斷錯誤，尚未處理，細節見 DECISIONS「A 文件抽取層」的 AWS PDF 實測。
  - 驗證：本機全套 356 passed、9 skipped。共 18 次推論，測完已回到 Mock。
- 2026-12-03 代 D 把 `a_demo` 加入 AWS 白名單（A 的使用者決定先改）
  - D 的 `integrations/bedrock/approved_documents.py` 改一行：放行的組別加上 `a_demo`。`a_edge_cases` 仍不放行。新增單元測試確認 6 份 demo PDF 通過、邊界案例不通過。已記在 DECISIONS「A 請 D 把 demo 文件組 a_demo 加入 AWS 白名單」並在索引標示待 D 事後審查。
- 2026-12-03 demo 文件組新增收入文件 `16_living_stipend_letter.pdf`
  - 內容：同一位學生的生活津貼通知，只有收入（USD 1,200 於 2027-09-15；1,200 於 2027-11-15，須在 11-01 仍為全時註冊），文件明寫不抵扣任何帳單。用來示範「直接給學生的錢是收入，不是抵扣」，對照 11 號的 travel award（抵扣尾款）。
  - 檔案：`build_demo_pdfs.py` 新增這份與 `--only` 參數（只產生指定文件，其他 PDF 與 manifest 項目不動；11–15 的雜湊確認未變）；`expected/demo_16_living_stipend_letter.json`；manifest 與 README。
  - 驗證：`test_document_fixtures.py`、`test_demo_set_acceptance.py`、`test_sample_set_acceptance.py` 共 100 passed（新增「只有收入」的單元測試，以及確認後款項不變、收入 2 筆合計 2,400 的整合測試）。PDF 為 1 頁。**未用 AWS 測試**；待 D 把 `a_demo` 加入白名單。
- 2026-12-03 刪除待繳款項
  - 後端：`payments.service.delete_obligation` 與 `DELETE /obligations/{id}?expected_revision=N`。鎖住款項列並檢查版本與狀態；有 B 選定方案時先呼叫 B 的 `clear_selection`（會 commit 並送 `selection_changed`），再鎖一次重查；刪掉抵扣與款項、使用者版本 +1；之後送 `obligation_edited` 給 C（C 尚無刪除事件）。
  - 前端：繳費總覽待繳款項加「刪除」與確認對話框。
  - 驗證：SQLite 新增 5 個、PostgreSQL 新增 1 個測試（外鍵）。Docker 全套 349 passed、9 skipped；PostgreSQL 全套 358 passed；`tsc` 與前端 container build 通過。未在瀏覽器操作。
  - 待決定：B 是否提供不通知的 `clear_selection`（避免兩次重規劃）；C 是否新增 `obligation_deleted`；D 是否擋下已有 H2 模擬交易的款項。見 DECISIONS「A 新增：刪除待繳款項」。
- 2026-12-03 回覆 D.md「A｜款項、收款資料與抵扣」並補上文件確認的列鎖
  - 決定：同意 D 的建議，H2 確認後 F8 款項狀態維持原值，待 H3 再定同步規則。
  - 程式：`confirm_extraction` 讀取要更新的既有款項與抵扣所屬款項時改用 `FOR UPDATE`（與 `lock_obligation` 同一把鎖）；新增或修改抵扣時，所屬款項 `revision` 加 1（每次確認最多一次）。
  - 查證：新增 `tests/integration/test_document_payment_postgres.py`（需 `EDUPAY_H2_TEST_DATABASE_URL`），在 PostgreSQL 16 確認 H2 持鎖時 A 的確認會等待。用修改前的程式跑同一組測試會失敗（「確認既有的待核准抵扣」完全不等待），證明測試抓得到原本的漏洞。Docker 全套 344 passed、8 skipped（兩個 PostgreSQL 測試在 SQLite 下略過）；PostgreSQL 全套 352 passed。
  - 待 D：H2 確認時改用 `lock_obligation` 讀款項，否則 D 那一側仍沒有鎖。細節見 DECISIONS「A 回覆 D：H2 收款資料來源」。
- 2026-12-03 確認文件與編輯款項後自動重規劃（C 已同意）
  - 新增 `payments/planning.py`（照 B 的 `_replan`）。確認文件送 `document_confirmed`（用 outbox 的 `event_id`，重複確認回 `ALREADY_PROCESSED`）；編輯有實際變更才送 `obligation_edited`。回應多 `plan_update`；重規劃失敗不回滾 A 的資料。前端在確認頁與繳費總覽顯示結果，失敗時引導到 AI 通知頁。
  - 驗證：A 的 `test_document_payment.py` 46 passed（新增 4 個重規劃測試）。Docker 映像檔內全套 339 passed、6 skipped、**4 failed**；PostgreSQL 345 passed、**4 failed**；前端 container build 通過。失敗的 4 個都在 C 的 `test_fx_agent_api.py`，原因是確認時已自動重規劃；以暫時的 pytest plugin 關掉 A 的自動重規劃後，該檔 9 passed。之後 A 已在 C 的 `env` fixture 加上同樣的 monkeypatch（待 C 事後審查）：Docker 全套 343 passed、6 skipped；PostgreSQL 349 passed。見 DECISIONS「A→C 文件確認後重規劃」的「A 實作結果」。
  - 未驗證：沒有在瀏覽器實際操作；沒有用 AWS 模式跑過（預設 Mock reasoner）。
- 2026-12-03 勾選 ACCEPTANCE 的 A 驗收列（只限 A 的範圍，整合列與安全列仍待全隊）
  - 訂金及補助各抵扣一次：`test_confirmed_deductions_net_income_and_duplicate_upload`（16830 − 500 = 16330，補助確認後 14330，抵扣共 2 筆）、`test_documents_01_to_06_total_22430_in_five_payments`（03 已扣訂金，訂金抵扣放 `excluded` 不再扣）。
  - 新文件確認前不改計畫：`test_extractor_cannot_confirm_deductions_or_incomes`、`test_unconfirmed_award_leaves_the_balance_unchanged`，以及這次在 `test_confirm_replans_once_and_clears_the_outbox_event` 加的斷言（辨識完、確認前沒有任何重規劃）。
  - 重傳不重複：同一測試中重傳同一份後款項 1 筆、文件 1 筆；`test_import_confirmation_is_idempotent_and_rejects_stale_revision`。
  - 來源可追溯：`test_estimate_and_bill_merge_into_one_obligation_with_both_sources`、`test_model_document_ids_are_replaced_by_the_uploaded_document`。
  - 驗證：上述三個測試檔 52 passed（本機 `.venv`）。

- 2026-11-30 合併 B 計算 API 至 `Tina`（merge `659d638`；B 整合 commit `6e50b2a`）
  - B 的 `plan_inputs` 使用 A 的 `get_obligations`／`get_incomes` 與同一 DB session；資金計畫排除 `sent`／`received` 款項。`/funding/allocate` 不接受 client 傳入款項，`/cashflow` 和 `/obligations/{id}/options` 也從 server-side 資料組裝。
  - migration 為單一鏈：`0001_users` → `0002_document_payment` → `0003_funding`；`alembic heads` 顯示唯一 head `0003_funding`。
  - 驗證：Docker 後端測試 62 passed；未發現未解 merge conflict markers；工作樹在本次文件更新前乾淨。
  - 待處理：D 的 cookie session API 尚未將已驗證 user UUID 寫入 `request.state.user_id`，A/B API 目前仍會要求此值；由 D 統一並接上共用 auth dependency。（已解決：D 以 `attach_session_user` 接入，見實作狀態）
  - 跨模組待整合：C 的匯率／換匯服務完成前，B 仍從 `fixtures/demo.json` 讀取 mock market inputs；B 帳戶 CRUD 目前回傳固定 `REVISION = 1`，需與 A 的共同 user revision 協調。
  - A 待完成：接 C 消費文件確認 outbox event 並重規劃；F2 依 B 選定付款方式的到帳日計算最晚匯出日，目前仍使用固定五個工作日。
- 2026-12-01 合併 Annie 的 D 整合至 `Tina`（merge `3298434`）
  - `attach_session_user` 已由 `main.py` 套用於 A/B routers；以 cookie 建立的 session 可取得 `request.state.user_id`。整合測試覆蓋無 session 401、A/B API 存取與跨使用者隔離。
  - H1 華南報價已從 A 的 `get_obligations` 取款項，再呼叫 B 的付款比較；H2 目前只有純函式前置驗證，尚無草稿 API、持久化或確認流程。
  - 發現 A 的 `get_obligations` 序列化漏掉已儲存的 `recipient_details`，會阻礙 D 組裝 H2 匯款資料；已補回唯讀欄位並新增 API 整合測試。
  - 驗證：Docker 後端全測試 73 passed；前端 TypeScript check 與 Vite production build 通過；diff check 通過且無 unmerged entries。
  - 下一步：C 消費確認事件並重規劃；D 完成 H2 server-side 快照、持久化草稿、確認與冪等；A 依 B 選定方式的到帳日計算 F2 最晚匯出日。B 帳戶 revision 與 C mock market inputs 仍待跨模組整合。
- 2026-12-01 修正文件匯入空白手動表單跳過抽取
  - 根因：前端即使沒有手動填寫欄位也會送出 `manual` JSON；後端原本只檢查欄位是否存在，因此將空草稿當作有效手動輸入，未呼叫文件抽取器。
  - 修正：只有手動草稿包含款項、抵扣、收入或排除項目時才覆蓋抽取結果；上傳文件搭配空白手動表單時會正常執行設定的抽取 provider。
  - 驗證：Docker 後端全測試 74 passed；以記憶體 SQLite、合成 PDF 和空白 `manual` JSON 呼叫匯入 API，Gemini 回傳 `pending_review`，抽出 1 筆 USD 125.00 學費及到期日、收款方。常駐 Compose API 已重建，API 與 web healthcheck 均通過，`/health` 回傳 `{"status":"ok"}`。未使用或傳送使用者文件。
- 2026-12-01 確認錄取通知的預估支出處理方式
  - 產品規則：只把文件明確列出付款期限的款項建立為待付款項；預算／簽證用途的估算、申請期限及尚待正式帳單確認的費用，不推測成已到期款項。
  - 以本機文字檢視確認測試文件有明確的訂金付款期限，但其他費用是估算，且文件說明正式費用稍後才會列於帳單；訂金會抵扣學費，避免重複計入。未將原始文件再次傳送給 Gemini，亦未記錄文件中的個人資訊。
- 2026-12-01 合併 `origin/Annie` 與 `origin/Peggy` 至 `Tina`（merge `3298434`、`c04d4ff`；HEAD `c04d4ff`）
  - Annie：H1 報價明細與 H2 離線草稿示範已合併；H2 持久化 API、A/B/C 快照接線及端到端確認仍是 D 的待辦。
  - Peggy：新增資金版本與選定付款方案，`get_selection(session, user_id, obligation_id)` 及選定／取消 API 已可供 A 使用；目前 A 的 `payments/service.py` 仍固定以電匯五個工作日算最晚匯出日，尚未讀取選定方案。
  - 驗證：後端 88 passed；Alembic 唯一 head 為 `0005_payment_selections`；前端 TypeScript check、production build 與 Annie 的 4 項 Huanan Node tests 通過（build 有既有 React Router `use client` bundle warning）。
  - 當時 A 待辦：串接 B 選定方案及測試過期回退；已由下方 F2 進度完成。C 消費文件確認事件仍待整合。
- 2026-12-01 F2 接入 B 選定付款方案
  - A 的 `serialize_obligation` 現在讀取 B `get_selection` 快照，以 `arrival_business_days` 和共用日期 helper 計算最晚匯出日；選定快照的款項或資金 revision 過期時不沿用。
  - 沒有選定方案或方案已取消時，保留原本按 allowed methods 計算的結果；新增測試涵蓋有效方案、取消，以及 plan/funding revision 過期回退。
  - 驗證：後端全測試 91 passed；Alembic 唯一 head 仍是 `0005_payment_selections`。僅有既有 Starlette TestClient deprecation warning。
- 2026-12-01 文件抽取切回 Bedrock
  - 移除 Gemini provider 與 `google-genai` runtime dependency；A extractor、Compose 與 `.env.example` 預設 Bedrock，開發環境仍為 Mock。
  - 主辦方已允許完全虛構的合成財務文件用於開發／測試；一般上傳仍不送 AWS，待 D 審查可信 fixture provenance 及 Gateway 支援。A 的 `hackathon` profile 與模型尚未驗證，未執行 AWS 呼叫。
  - 驗證：後端全測試 127 passed；Docker Compose 重建後 API `/health` 成功，web proxy `/api/v1/demo/status` 回 `is_mock=true`。`git diff --check` 通過。

- 2026-12-01 確認 A→C 端到端整合
  - 檢視 C 的 `process_pending_documents`、`/agent/replan/pending` 與 `test_fx_agent_api.py`，確認 A 的確認事件已由 C 消費並重規劃；未新增程式。
  - 驗證：`python -m pytest tests/integration/test_fx_agent_api.py tests/integration/test_document_payment.py -q` 26 passed；先前全測試 127 passed。未手動操作前端，也未呼叫 AWS。
  - 已完成：6 份虛構 PDF、預期 JSON 與 SHA-256 manifest（`fixtures/documents/`），提案記於 DECISIONS.md，等 D 審查 provenance 比對；`tests/unit/test_document_fixtures.py` 19 passed，全測試 146 passed，無 AWS 呼叫。
  - 待辦：~~確認後前端自動觸發重規劃（已決定照 B 的做法，確認 commit 後同步呼叫 C 的 `replan`，見 DECISIONS.md「A→C 文件確認後重規劃」，待 C 確認後實作；~~（2026-12-03 已實作）確認前影響預覽暫不做；~~請 B 以文字確認 sample_set 可使用~~（B 已於 2026-12-02 在 DECISIONS 書面確認）；模型實際抽取 01–06 的結果待 D 的 provenance 與受控推論後比對 `expected/sample_*.json`。
- 2026-12-02 修正 CI：API 映像檔缺少 `fixtures/documents/`
  - CI 的 `make test` 在 API 容器裡跑 pytest，但 `backend/Dockerfile` 只複製 `fixtures/demo.json`，`test_document_fixtures.py` 收集時就找不到 `manifest.json`。A 先前只在本機 `.venv` 跑測試（讀得到整個 repo），沒有用 CI 的指令驗證，所以沒發現。
  - 修正：`backend/Dockerfile` 加一行 `COPY fixtures/documents/ /workspace/fixtures/documents/`。這是 D 的共用檔案，已記入 DECISIONS；D 已改為 `COPY fixtures/`，已解決。
  - 驗證（與 CI 相同指令）：`docker compose run --rm --no-deps api python -m pytest` 301 passed、6 skipped；映像檔內 13 份文件的 SHA-256 與 manifest 全部一致；`docker compose run --rm --no-deps web npm run build` 成功。先前記錄的「Vite build 在 Windows 本機崩潰」只是本機環境問題，Linux 容器內正常。
  - 之後 A 驗證時改用 CI 的指令，不只跑本機 `.venv`。
- 2026-12-03 新增 demo 文件組 `a_demo`（5 份英文繳費單，待 A 確認後再請 D 加入白名單）
  - 延續 B 的學生（Yi-An Lin，2027 秋季交換），只放 01–06 沒有的費用：參訪團（主力）、新生英語營、抵達服務、文件快遞、教科書預購。共 8 筆款項、6 個截止日、4 種付款方式；原始合計 3,985，確認補助後 3,485。
  - 主力文件 11 符合 demo 需求：一份文件拆成 3 筆款項；已核准的 500 補助在同一份文件內抵扣尾款；受款人、SWIFT、帳號、參考編號都在文件上。其他份各帶一個陷阱（另購加價、已含折扣）或特點（最早截止、ACH 限美國帳戶）。
  - 檔案：`fixtures/documents/build_demo_pdfs.py`（HTML 以 Chrome 印成 PDF，每份 1 頁）、`demo_set/*.pdf`、`expected/demo_*.json`、manifest 新增 `a_demo`。`check_extraction.py --demo` 可先以文字版測試模型。
  - 驗證：新增 `tests/integration/test_demo_set_acceptance.py` 與 fixture 測試；本機全套 333 passed、6 skipped；18 份文件 hash 全部一致。
  - A 已確認文件內容（2026-12-03），已在 DECISIONS 請 D 把 `a_demo` 加入白名單（「A 請 D 把 demo 文件組 a_demo 加入 AWS 白名單」）。D 完成後用 AWS 實測 11 號。
- 2026-12-03 回覆隊友與整理待辦
  - DECISIONS 回覆五節：D/A 白名單 PDF 辨識（同意，附實測結果與三點意見）、D H2 同款項防重複（同意，分期在 A 是獨立款項）、C 共用主題（A 頁面顯示正常）、D H3、D H4（知悉，A 不需修改）；索引表與「待確認」清單同步更新。PROGRESS 的 F1、F8 列更新為目前狀態。
  - 查明訂金重複扣抵：A 自己工作階段的 Enrollment Deposit 掛了一筆已確認的 500 抵扣（模型把「訂金會抵學費」誤建成抵扣訂金本身），學費另有正確的 500 抵扣，所以訂金淨額為 0。prompt 已補規則（DECISIONS 抽取規則第 10 條），未用 AWS 驗證。本機那筆錯誤資料尚未清理：A 沒有刪除或修改抵扣的 API（待辦「編輯抵扣與收入」）。
  - 驗證：API 映像檔內後端 307 passed、6 skipped。
- 2026-12-03 確認頁：重新設計「不列入的項目」並新增「移除此款項」
  - 起因：實測 04_insurance_notice，模型把已含在學費帳單的 SHIP 保險費 1,450 建成新款項（重複計算），而確認頁無法移除單筆款項；「已排除」區塊的下拉選單與「推翻排除」按鈕看不懂。
  - 前端（`DocumentImport.tsx`、`documents.css`）：排除項目集中在「不列入的項目（N）」，每筆顯示類型、名稱、金額、原因、條件與收合的文件來源；加回流程收在「判斷錯了？把這筆加回草稿」，說明加回後的結果，選單改為「要從哪一筆款項扣除？」並以幣別與千分位顯示應繳金額；資料不完整時說明無法加回的原因。每筆款項新增「移除此款項」，會連同掛在它下面的抵扣移到排除清單，可再加回（保留付款方式與參考編號）。
  - prompt：理由與條件改用繁體中文（DECISIONS 抽取規則第 9 條），未用 AWS 重新驗證。
  - 驗證：`tsc --noEmit` 通過；API 映像檔內後端 307 passed、6 skipped；Playwright 攔截匯入回應，以模擬 04 的草稿操作：選擇款項前「加回草稿」停用、選擇後可用；移除 SHIP 後款項剩 1 筆、其抵扣一併移出、排除項目 2 → 4；1280／400px 無水平溢出（修正下拉選單撐寬造成的 61px 溢出後）。
- 2026-12-03 繳費總覽依狀態分組，保留歷史款項
  - 只改前端（`PaymentsPage.tsx`、`payments.css`），API 本來就回傳所有狀態的款項，不需修改。
  - 三組：待繳款項（待備款／部分備款／可付款，截止日由近到遠，過了截止日標「已過截止日，尚未繳款」）；已匯出、等待收款確認（依 F8，匯出不等於收款）；已繳清（已收款，由新到舊，預設收合）。各組顯示筆數。
  - 刻意不在前端加總金額，避免在瀏覽器以浮點數計算金額。沒有顯示「繳清日期」，因為 API 未提供狀態變更時間，需要的話要另提 API 變更。
  - 驗證：`tsc --noEmit` 通過；重建 web 映像檔後 `npm run build` 成功。未在瀏覽器以實際資料點擊確認。
- 2026-12-03 首次以 PDF 實測 AWS 抽取（D 的白名單路徑，Haiku 4.5）
  - 01_admission_letter 抽取成功。前端確認頁版面爆框，已修 CSS（`fieldset` 可縮小、付款方式獨立一行、長原文斷行、窄螢幕一欄）；以無頭 Chrome 在 360／420／1100px 量測無水平溢出。繳費總覽的編輯表單一併修正。
  - 02_housing_contract 失敗：模型把附件名稱「uploaded_document」填進文件 id 欄位。抽取層改為移除模型寫的所有文件 id，由伺服器填入（見 DECISIONS 抽取規則第 8 條）。API 映像檔內 306 passed、6 skipped。**修正後尚未用 AWS 重跑 02。**
- 2026-12-03 合併 `origin/Annie`（`88fc68d`）修正 H2 PostgreSQL 測試
  - CI 的 `run_h2_review.sh --backend` 有 3 個 D 的 PostgreSQL 測試失敗：migration 版本寫死 `0006`、資金變動後錯誤碼由 `STALE_SELECTION` 變 `DRAFT_CHANGED`、新增帳戶會自動重規劃所以不再缺換匯計畫。三者都是 D 的測試遇上 B 的 `0007`／`0008`、`refresh_selections` 與自動重規劃，不是 A 的修改造成；D 已在 `54e9f60` 修正。
  - 衝突：`backend/Dockerfile` 採用 D 的 `COPY fixtures/`（涵蓋 A 原本加的 `fixtures/documents/`）；`docs/DECISIONS.md` 兩處 A 側皆空白，保留 D 新增內容。
  - D 的 `88fc68d` 已實作伺服器端白名單（`integrations/bedrock/approved_documents.py`，比對 manifest 中 `b_student_exchange` 的大小與 SHA-256），並修改 A 的 `documents/extractor.py`、`router.py` 與測試；需設定 `BEDROCK_MODE=aws` 與 `BEDROCK_APPROVED_PDF_DEMO=true`。A 尚未回覆 DECISIONS 的「D/A｜核准的合成 PDF 辨識」，也尚未實測 PDF 推論。
  - 驗證（合併後的 `Tina`，與 CI 相同）：API 映像檔內 pytest 304 passed、6 skipped；web `npm run build` 成功；臨時 PostgreSQL 下全套 310 passed。`run_h2_review.sh` 在 A 的 Windows 上因 `python3` 為 Store 捷徑（結束碼 49）無法直接執行，改依腳本步驟手動執行。
- 2026-12-02 合併 B 的 `d5632fd`（快轉，無衝突）
  - B 在 DECISIONS 回覆 A 的三項請求：sample_set 書面同意（含測試與 demo）；款項編輯後選定方案失效是正確行為，B 不自動重驗；付款方式代碼同意 `wire`／`card`／`third_party`／`ach`，之後新增會先通知 A。B 也改了 `fixtures/documents/README.md` 的授權說明。
  - A 跟著更新 manifest 的 `use_approved_by`，並在 DECISIONS 原「請 B 補書面確認」處註明已完成。B 的付款比較新增機會成本等計算，未改 A 的模組。
  - 驗證：後端 298 passed、6 skipped；前端 `tsc --noEmit` 通過；Alembic 單一 head `0008_card_fx_details`。
- 2026-12-02 修正付款方式代碼不一致
  - 實際 bug：12/01 以 Gemini 抽出的 Enrollment Deposit 存成 `["international wire transfer", "credit card"]`，B 只認 `wire`／`card`／`third_party`／`ach`，付款比較全部顯示不可行。
  - 修正：schema 只接受這四個代碼；抽取層把文件寫法對應成代碼，對不上的丟掉；prompt 寫明代碼；確認頁與編輯表單加付款方式勾選；繳費總覽對無法辨識的舊值顯示提示。舊資料不 migration，由使用者用編輯修正。
  - 驗證：後端 294 passed、6 skipped；前端 `tsc --noEmit` 通過；重建 Docker 後實測自由文字回 422，標準代碼的款項付款比較有 5 個可行電匯方案。未在瀏覽器點擊。
- 2026-12-02 新增編輯已確認款項
  - 後端 `PATCH /obligations/{id}`：部分更新；可改名稱、收款方、金額、截止日、付款方式、參考編號、收款資料（只接受 H2 讀的三個鍵）；不可改幣別與狀態；`sent`／`received` 回 409 `OBLIGATION_LOCKED`；有變更才遞增款項與使用者 revision，並鎖住同一列。不動 `source_key`、來源 id 與原文。
  - 連動：B 的選定方案因版本過期而失效（預期行為）；A 不建立重規劃事件，待 C 決定事件類型（C 已新增 `obligation_edited`，A 於 2026-12-03 實作）；D 的舊草稿會被版本檢查擋下。
  - 前端：繳費總覽每筆款項加「編輯」與內嵌表單。
  - 驗證：後端全套 275 passed、6 skipped；前端 `tsc --noEmit` 通過；重建 Docker 後經前端代理實測編輯成功、過期版本 409、改幣別 422。未在瀏覽器點擊、未在 PostgreSQL 驗證鎖定。
- 2026-12-02 合併 Annie、Peggy 後配合 D 的 H2
  - 合併檢查：無衝突標記；後端 243 passed、6 skipped（D 的 PostgreSQL 測試需 `EDUPAY_H2_TEST_DATABASE_URL`）；Alembic 單一 head `0008_card_fx_details`；A 模組未被他人修改。
  - 缺口：D 的 `huanan/draft_inputs.py` 要求 `recipient_details` 的 `recipient_name`、`recipient_bank_code`、`account_number`，以及 `reference_no`、`source_document_ids` 都要有值，否則回 `RECIPIENT_UNVERIFIED`。A 原本的確認頁和抽取都產不出收款欄位。
  - 配合 D 現有讀法（不改 API／schema／migration）：(1) prompt 與抽取層加入收款規則，文件有寫才抽、沒寫省略、只留這三個鍵；(2) 確認頁新增三個收款欄位與參考編號，可修改，文件沒寫時由使用者手動輸入；(3) 確認頁對「找不到目標款項的抵扣」提供下拉選單，可連到本次草稿或已確認的同幣別款項；(4) 比照 B 新增 `lock_obligation`（`SELECT … FOR UPDATE`），`update_obligation_status` 也改為先鎖再比對 revision；(5) 新增合成文件 07（寫明收款資料）與預期檔。
  - 驗證：後端 259 passed、6 skipped；前端 `tsc --noEmit` 通過。**未驗證**：Vite production build 在 A 的 Windows 本機以 `0xC0000409` 崩潰，沒有這次修改的版本也一樣，屬本機環境問題、待查；前端畫面沒有在瀏覽器實際操作；鎖定行為沒有在 PostgreSQL 驗證；07 與收款 prompt 沒有用真實模型跑過。
- 2026-12-02 Bedrock 文字版抽取首次實測通過
  - `fixtures/documents/check_extraction.py` 經 D 的共用 Gateway，以 Haiku 4.5（us-west-2，A 的新 profile）處理 A 組合成文件 `demo-04-stipend-letter` 的文字：輸出能通過 `ImportDraft`，收入金額、幣別、筆數、`pending_review` 狀態符合 `expected/`。只測 1 份；其餘 5 份、B 的 01–06 與 PDF 讀取尚未測。
  - 第二輪實測（6 份全跑，Haiku 4.5，文字版）：2 份通過（04、05），4 份發現問題並已修正，**修正後尚未重跑**。(1) 03、06：模型輸出 `allowed_methods: []`，被 schema 的 `min_length=1` 整份拒絕；新增 `_clean_model_payload` 把空陣列視為「未載明」。(2) 03、06 都用了範例 UUID `550e8400-…`，多檔合併會撞 id；抽取層改為自行發放 id 並重新連結抵扣。(3) 01：漏掉「待核准的獎學金 2,000」；prompt 改為條件式／未核准的抵扣也要列出並維持 `pending_review`。(4) 02：模型把獎學金當收入；prompt 明確規定抵扣學費的補助不是收入，目標款項不在文件內時放 `excluded`。也證實模型確實用 ```` ```json ```` 包住輸出。
  - 第三輪實測：03、06 通過。01 仍漏掉待核准的獎學金 2,000，且有抵扣被模型標成 confirmed；02 仍把獎學金建成抵扣但目標款項不在文件內。改為在抽取層強制處理，不靠 prompt：模型輸出的抵扣與收入一律改為 `pending_review`；找不到對應款項的抵扣移到 `excluded`（附原因，由使用者在確認頁連結）。單元測試涵蓋；**02 修正後與 01 尚未用真實模型重跑**。**A 已決定（2026-12-02）：01 的「Potential award」尚未核准、尚未確定要支出，放 `excluded`，不是抵扣**；預期檔、測試、README 與 manifest 已同步。使用者在核准後可於確認頁連結，淨額 16,330 → 14,330。
  - 第四輪實測（2026-12-02）：01、02 修正後通過。A 組 6 份都已在某一輪 `PASS`，但**不是同一次、同一版程式跑的**：04、05 通過於 prompt 與清理邏輯修改之前，03、06 通過於強制 `pending_review` 與孤立抵扣處理之前。尚未用最終版程式整批重跑。每份只跑一次，模型輸出可能每次不同。
  - 一路遇到並處理的環境問題：缺 `botocore[crt]`、profile 缺 region、`aws login` 逾時；模型第一次回應無法解析為 JSON，已讓 `_parse_json_payload` 接受程式碼框與前後說明文字（推測原因，未看到原始輸出）。詳見 AWS_SETUP.md。
  - 驗證：後端與測試全套 197 passed。AWS 呼叫共 2 次抵達模型，皆為合成文字。
- 2026-12-01 加入 B 的 01–06 文件（`sample_set`，與 A 的 6 份邊界案例並存）
  - 來源：`origin/backup-before-replace` @ `dc92d07`，作者 B（LiPei），全為虛構並帶「SAMPLE」浮水印。PDF 位元組未修改，SHA-256 與原檔一致。B 口頭同意使用（由 A 轉述）；B 已於 2026-12-02 在 DECISIONS 書面確認。
  - 新增 `expected/sample_*.json`（依 B 的 `answer_key.json` 與文件原文）與 manifest 的 `set`、`sets` 來源欄位。處理規則：03 學費單已扣訂金，所以款項是 16330，訂金抵扣放 `excluded`；06 補助在另一個檔案，放 `excluded` 由使用者連到學費。
  - 驗收：01–05 確認後 5 筆款項、24430；06 補助連到學費後學費 16330 → 14330、總額 22430；保險不另立款項；獎學金是 TWD 收入而非抵扣。
  - 驗證：`tests/unit/test_document_fixtures.py` 與 `tests/integration/test_sample_set_acceptance.py` 共 47 passed。未呼叫 AWS；預期 JSON 沒有證據原文，因為這些 PDF 是壓縮格式，測試無法讀取文字。

AWS 與 Mock 接線見 [A_DOCUMENT_PAYMENT.md](A_DOCUMENT_PAYMENT.md)。真實 Bedrock 推論由 D 協調單一 Gateway；未完成受控合成文件路徑前，A 的 AWS 模式維持手動輸入。