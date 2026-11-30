# frontend/src/features/funding（B｜F3、F4）

`FundingPage`（路由 `/funding`「資金與現金流」）：

- 可用資金：各幣別存款合計；信用卡額度另列、不算資產。
- 帳戶：手動新增／刪除；模擬銀行連結（需勾選同意）與撤銷，撤銷後帳戶保留但不計入資金。
- 既有外幣分配與待換金額：可勾選要動用的外幣帳戶，`POST /funding/allocate` 重算。
- 未來 12 個月台幣現金流：支出區間、已確認收入、含預期收入的情境、缺口月份標紅。

`api.ts` 是 B 頁面共用的型別、fetch client（帶 session cookie、錯誤訊息轉中文）與金額格式化（字串加千分位，不轉 number）。

驗收：`make up` 後到「繳費管理」確認款項 → 本頁新增帳戶、連結 `MOCK_BANK_A`，待換金額應減少 USD 3000；撤銷後恢復。
