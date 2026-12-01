# backend/app/modules/optimizer（B：F5）

`compare_options(obligation, accounts, rates, offers=None, *, deductions, allocation, connections, rules, fees, today, revision)`

- 方式：電匯（每個匯率 provider 一個）、信用卡（挑最便宜的卡，檢查額度）、第三方（模擬報價）、ACH。
- 台幣總成本 = 外幣經濟價值（既有外幣同樣以 ask 估值）＋費用 − 回饋；`new_cash_twd` 是扣掉已分配外幣後實際要拿出的台幣。
- 不可行附 `reason`，不排名；可行的依成本排名並給 `delta_vs_best_twd`。
- D 的華南優惠：傳 `offers=[{"provider", "fx_discount", "fee_discount", "valid_until", "base_provider"}]`，和其他方案一起排名，不置頂。不要複製公式。
- 費率：`fees.py` 的 `FeeSchedule`，預設是**模擬值**，正式數字整理好後覆寫。

測試：`tests/unit/test_b_engine.py`。
