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
