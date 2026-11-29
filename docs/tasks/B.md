# B｜Open Finance 與付款最佳化
Owner: B · branch `feat/open-finance` · F3 F4 F5
## P0 工作順序
1. 帳戶 CRUD、手動輸入、單一 Mock bank adapter 與授權/撤銷；來源及時間標示，信用卡額度不算資產。
2. 資金分配 pure function：依期限與可用餘額，評估既有外幣、費用及移轉限制；不可重複分配。
3. 付款成本 pure function：電匯、信用卡、外幣存款、第三方；不可用方式有原因；以完整台幣成本排名，另顯示新增台幣支出。
4. 12 個月現金流與缺口，收入時間/條件、外幣區間、信用卡還款月；若餘額不足仍顯示方案不可行。
5. 資金總覽、現金流及付款比較 UI；輸出供 C/D；帳戶改變通知 C。
## 交付
funding/optimizer 模組、bank_connections/financial_accounts/funding_allocations/payment_options；共享成本引擎讓 D 帶優惠參數，不複製公式。驗收：新增 USD 5000 後待換額在可用且選用的條件下減少 5000；兩筆款項不能共用同一資金；ACH 不可用；學費刷卡加 2.85% 收款方費用；信用卡回饋按條件。持有成本及延後扣款利息列 P1；若實作需用台幣等值及實際天數。
