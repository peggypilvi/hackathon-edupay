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

- [ ] F1 實作 PDF／圖片選擇、上傳與手動輸入，測試不支援的格式與重複檔案。
- [ ] F1 驗證抽取結果、來源及抵扣／收入分類，讓使用者修正並確認後才寫入。
- [ ] F2 串接款項與收入 API，驗證學費 16330 → 14330 及 B 提供到帳日後的最晚匯出日。
- [ ] F8 完成手動狀態更新，驗證過期 revision 與匯出／收款狀態分離。
- [ ] 交付確認後事件給 C，驗證重試不重複寫入，再記錄整合結果。

先用 [離線 Mock](../../contracts/README.md) 的 A `document_import`、`obligations`、`confirm_stale` 驗證介面。B 到帳日及 C 重規劃未完成時，在測試注入固定回應。逐項更新 [進度](../PROGRESS.md) 的 F1、F2、F8。
