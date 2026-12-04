# backend/app/modules/optimizer（B：F5 付款方案比較）

入口：`costs.compare_options(obligation, accounts, rates, offers=None, *, deductions, allocation, connections, rules, fees, today, revision, card_rate)`。
API 由 funding 模組包裝：`GET /obligations/{id}/options`。

## 排名怎麼算

一律用**今天**的匯率與費率估算，不預測匯率；可行方案依「台幣總成本」由低到高排名，並給 `delta_vs_best_twd`。
`new_cash_twd` 是扣掉已用外幣後，這次實際要拿出的台幣。

**台幣總成本 = 外幣金額換成台幣 ＋ 各項費用 − 回饋 − 晚扣款多領的利息**

| 因素 | 怎麼算 | 程式 |
|---|---|---|
| 匯率 | 電匯：該銀行官網即期**賣出**牌告（6 家，15 分鐘更新）；信用卡與第三方：各行牌告平均中價估算（實際以 Visa／Mastercard 清算日為準）。抓不到牌告時用 fixture 示範匯率並標「模擬費率」。 | `bank_rates.py`、`card_rate` |
| 手續費 | 電匯：各行官網手續費（比率＋上下限）＋郵電費＋中轉行估計；信用卡：海外交易手續費＋收款方刷卡加收；第三方：模擬報價加碼。 | `fees.py` |
| 信用卡回饋 | 從成本扣掉；只限實體商店的回饋，線上繳費算 0。 | `costs.py` |
| 既有外幣 | 只有從**存外幣的那家銀行**電匯才用得上（不考慮外幣跨行轉帳），扣掉已分配給其他款項的部分；以現值估，原本買進成本不影響排名。外幣定存要在最晚匯出日前到期才算；之後才到期的不算進方案，在 `locked_fx` 比較「提前解約少拿的利息」與「留著、另用台幣買外幣的代價」，給出哪個划算。 | `fx_for()`、`_funding_profile()` |
| 台幣在哪 | 該行台幣不夠、但其他銀行有：加跨行轉帳 NT$15（`transfer_in_twd`），超過 5 萬提醒非約定轉帳限額；完全不夠：註明要先存入。 | `_wire_funding()` |
| 刷卡晚扣款 | 入帳 2 天 → 結帳日 → 繳款截止日才扣台幣，期間活存利息從成本扣掉（`float_interest_twd`）。 | `_card_debit_date()` |
| 華南優惠 | D 的報價（`offers`）套在華南牌告上，和其他方案一起排名，不置頂。不要複製公式。 | `huanan` 模組 |

**只比較使用者有帳戶的銀行**：電匯只列 `accounts` 裡有 `bank_id` 的銀行，再加上合作銀行華南（沒有帳戶時標 `needs_new_account`「需先開戶」）。

**不可行**（列在 `ineligible_options` 附 `reason`，不排名）：收款方不收這種方式、信用卡額度不夠或沒開國外交易、最晚付款日已過、在有牌告的銀行都沒有帳戶。

**只是提示、不影響排名**：
- 電匯「不急著付」：離最晚匯出日還很久時，台幣多放在活存能多領的利息（≥ 50 元才顯示）。各電匯方案幾乎一樣，所以不影響排名；**何時換匯由 C 的智慧換匯決定**。
- `existing_fx.hold_vs_spend`：留著外幣多領的利息 vs 買賣價差，約幾個月回本。

## 給其他模組

- `bank_rates.market_rate(session, currency)`：各行牌告平均（C 的匯率基準）。
- `funding.service.exchange_bank(session, user_id, obligation_id)`：這筆款項的外幣在哪家換（C 標示批次用）；選了刷卡／第三方回 `needs_fx=false`。
- 選定或取消方案（已 commit）後，B 送 `selection_changed` 給 C 重規劃（`notify_selection_changed`），結果放在回應的 `plan_update`。

費率預設值在 `fees.py`；銀行電匯收費與官網來源在 `bank_rates.py`。

測試：`tests/unit/test_b_engine.py`、`tests/unit/test_b_reference.py`、`tests/integration/test_funding_api.py`。
