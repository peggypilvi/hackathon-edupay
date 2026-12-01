# frontend/src/features/optimizer（B｜F5）

`ComparisonPage`（路由 `/comparison`「付款方案」）：選一筆待付款項，呼叫 `GET /obligations/{id}/options`。

- 可行方案依台幣總成本排名，顯示新增台幣支出、到帳營業日、最晚付出日、費用明細，以及與最低成本的差額。
- 不可行方案列出原因（例如 ACH 只限美國帳戶、信用卡額度不足），不排名。
- 費率與匯率目前為模擬值，畫面已標示。D 的華南優惠會透過同一個 API 的 `offers` 進來，與一般方案一起排名、不置頂。
