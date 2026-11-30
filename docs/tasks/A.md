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
- [ ] F2 串接款項與收入 API，驗證學費 16330 → 14330 及 B 提供到帳日後的最晚匯出日。
- [x] F8 完成手動狀態更新，驗證過期 revision 與匯出／收款狀態分離。
- [ ] 交付確認後事件給 C，驗證重試不重複寫入，再記錄整合結果。

先用 [離線 Mock](../../contracts/README.md) 的 A `document_import`、`obligations`、`confirm_stale` 驗證介面。B 到帳日及 C 重規劃未完成時，在測試注入固定回應。逐項更新 [進度](../PROGRESS.md) 的 F1、F2、F8。

## 實作狀態

目前已加入 A 專屬 SQLAlchemy models/migration、文件匯入與確認 API、
obligations/incomes/status API，以及繳費工作區 UI。上傳只檢查 PDF/JPEG/PNG
並在記憶體處理；已提供可選 Bedrock Converse adapter，使用 JSON 抽取而非 agent，
並由 Pydantic 與使用者 review 把關。未設定 model ID 時仍可手動輸入，無效抽取會標示需修正。
新 API 需 D 將已驗證使用者 UUID 放入 `request.state.user_id` 後才能使用；
文件確認會建立待處理 `event_id`，尚未串接 C 的重規劃 service。

Bedrock adapter 的 request/output 與失敗路徑以假 client 測試；尚未設定真實 AWS
憑證、核准 model/region 或呼叫線上模型。使用真實文件前須確認帳戶、模型、區域和資料保留政策。

`fixtures/documents/demo_import.json` 是合成抽取樣本，不代表原始 01–06 文件。
Docker 後端測試 23 passed（含 fake Bedrock client），前端 TypeScript check 與 Vite
production build 成功；SQLite migration upgrade 成功。這些測試不代表已連線實際
Bedrock model，且新 API 仍需 D session，所以不可標示為已整合。
