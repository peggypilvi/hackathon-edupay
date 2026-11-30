# A｜AI 文件理解與繳費管理
Owner: A · branch `feat/document-payment` · F1 F2 F8
## P0 工作順序
1. 定義 extraction schema，PDF/圖片輸入及手動表單；Bedrock structured output（模型權限待確認）。
2. 多文件關係：估計 vs 帳單、重複、訂金抵扣、補助、收入；來源頁碼與原文片段；日期/幣別正規化。
3. 確認頁：使用者可修正、推翻 excluded，確認後才寫 DB；同文件重傳不重複建立款項。
4. CRUD/讀取 API、淨額、時間軸、手動狀態；付款方案選定後用 B 到帳日重算。
5. 文件確認後發出 event_id/revision 給 C；準備虛構 demo 文件及測試。
## 交付
`documents`、`payments` backend 與前端 features；documents/obligations/deductions/incomes tables；提供 C/B/D 所需只讀 service。驗收：fixture 學費 16830−500−2000=14330；新補助前 16330；保險若已包含不得再建；收入與抵扣不重複；無效 LLM output 顯示待修正。P1 水單；P2 Email。原先 01–06 文件與 22430 總額尚未提供，拿到後追加正式驗收，不捏造原文件。

## 開發 Checklist

- [x] F1 實作 PDF／圖片選擇、上傳與手動輸入，測試不支援的格式與重複檔案。
- [x] F1 驗證抽取結果、來源及抵扣／收入分類，讓使用者修正並確認後才寫入。
- [x] F2 串接款項與收入 API，驗證學費 16330 → 14330。
- [ ] F2 改用 B 選定付款方式的到帳日計算最晚匯出日；目前僅用固定五個工作日。
- [x] F8 完成手動狀態更新，驗證過期 revision 與匯出／收款狀態分離。
- [x] 建立確認事件 outbox，驗證確認重試與事件失敗後可重試。
- [ ] 由 C 消費文件確認事件並執行重規劃，完成端到端整合。

先用 [離線 Mock](../../contracts/README.md) 的 A `document_import`、`obligations`、`confirm_stale` 驗證介面。B 到帳日及 C 重規劃未完成時，在測試注入固定回應。逐項更新 [進度](../PROGRESS.md) 的 F1、F2、F8。

## 實作狀態

目前已加入 A 專屬 SQLAlchemy models/migration、文件匯入與確認 API、
obligations/incomes/status API，以及繳費工作區 UI。上傳只檢查 PDF/JPEG/PNG
並在記憶體處理；已提供可選 Bedrock Converse adapter，使用 JSON 抽取而非 agent，
並由 Pydantic 與使用者 review 把關。未設定 model ID 時仍可手動輸入，無效抽取會標示需修正。
新 API 需 D 將已驗證使用者 UUID 放入 `request.state.user_id` 後才能使用；
文件確認會建立待處理 `event_id`，尚未串接 C 的重規劃 service。

Bedrock adapter 的 request/output 與失敗路徑以假 client 測試。建議模型已選為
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
不代表完整匯入 API 已整合；仍需 D session。只送合成／去識別文件；Google
條款允許將免費層輸入與回覆用於改善產品，且可能由人工檢視，所以禁止送入
真實財務、個資或機密文件。
Gemini API key 經 `GEMINI_API_KEY` 環境變數傳入，不可提交到版本庫。

`fixtures/documents/demo_import.json` 是合成抽取樣本，不代表原始 01–06 文件。
Docker 後端全測試 28 passed（fake Bedrock/Gemini client）；Gemini live smoke
test 另以合成 PDF 完成。
先前前端 TypeScript check、Vite production build 與 SQLite migration upgrade 成功。
新 API 仍需 D session 與 C 事件消費整合，所以不可標示為已整合。
