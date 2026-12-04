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

## 開發 Checklist

- [x] F3 完成帳戶 CRUD 及單一模擬連結／撤銷，驗證信用卡額度與存款分開。
- [x] F4 完成資金分配服務，向 C 提供各款項的幣別、已分配資金及缺口，沿用同一 revision；付款方案附最晚匯出日。（服務與 API 完成；B 有自己的 `funding_revision`，計算端點同時回 A 的 revision）
- [x] F4 完成 12 個月現金流，驗證分批換匯與未確認收入對缺口的影響。
- [x] F5 完成付款方案比較，驗證費用、回饋、到帳日、ACH 不可用及華南非最低成本的情境（費率為模擬值）。
- [x] 串接 A 款項／收入、C 匯率與換匯步驟、D 優惠，驗證帳戶變更觸發 C。

先用 [離線 Mock](../../contracts/README.md) 的 A `obligations`、C `rates`、D `quote` 模擬輸入，再用 B `allocation`、`options`、`option_missing` 驗證消費端。逐項更新 [進度](../PROGRESS.md) 的 F3–F5。

## 進度紀錄

- 2026-11-29 計算引擎（純函式，`peggy` 分支，尚未開 PR）
  - `funding/allocation.py`：`allocate_funds`、`summarize_funding`。信用卡、撤銷授權、未選用帳戶不分配；同一筆外幣不重複使用。
  - `optimizer/costs.py`：`compare_options`。電匯、信用卡、第三方（模擬）、ACH；不可行附原因；依台幣總成本排名，`offers` 參數讓 D 帶優惠且不置頂。費率在 `optimizer/fees.py`，目前是模擬值。
  - `funding/cashflow.py`：`calculate_cashflow`。12 個月、匯率區間、信用卡次月還款、換匯步驟、未確認收入另列情境。
  - 驗證：`cd backend && python -m pytest ../tests/unit/test_b_engine.py`，22 項通過（全部 27 項通過）；`make test-mocks` 通過。
  - 未做：持有成本與延後扣款利息（P1）、帳戶 CRUD／Mock 連結 API、DB 表、前端畫面、正式費率表。
- 2026-11-30 F3 API 與 DB（`peggy` 分支）
  - `funding/models.py`＋migration `0003_funding`：`bank_connections`、`financial_accounts`。
  - `funding/router.py`、`service.py`：帳戶 CRUD（手動帳戶可改／刪，連結帳戶唯讀）、模擬連結（重複連結不重複建帳戶）、撤銷、資金總覽。
  - `calculate_cashflow`：A 允許收入沒有日期，這類收入改列 `unscheduled_incomes`，不放進任何月份。
  - 驗證：全部 34 項通過；Docker PostgreSQL `alembic upgrade head` 成功。
  - 待整合：A 的 obligations 合進 main 後再做 `/funding/allocate`、`/cashflow`、`/obligations/{id}/options`；D session 接上 `request.state.user_id`；前端頁面。
- 2026-11-30 合併 A（Tina）、D（Annie）到 `peggy`，接上計算 API
  - migration 改為 `0003_funding`，接在 A 的 `0002_document_payment` 後（單一 head）。
  - `POST /funding/allocate`、`GET /cashflow`、`GET /obligations/{id}/options`：款項與收入讀 A 的 `get_obligations`／`get_incomes`（排除 sent/received），帳戶讀 B 表；request 不接受 client 傳款項。
  - 匯率與付款規則暫用 `fixtures/demo.json`（`funding.service.market_inputs`），C 的 `get_rates` 完成後替換。
  - 驗證：全部 57 項通過；Docker PostgreSQL 0001→0002→0003 upgrade 成功。
  - 仍待：D 的 cookie session 寫入 `request.state.user_id`（A、B API 都靠它）；前端頁面。
- 2026-12-01 合併 Tina 新進度（Gemini 抽取），代 D 接上 session
  - `attach_session_user`：cookie → `request.state.user_id`，套在 A/B 路由；前端 AppShell 先取 session。
  - 驗證：全部 67 項通過、前端 build 成功；Docker 實測 A/B API 經 cookie 可用、無 cookie 401。
  - 待辦：B 前端頁面（資金、現金流、付款比較）；B 回應的 revision 目前固定 1，需與 A 的 user revision 協調。
- 2026-12-01 B 前端頁面
  - `frontend/src/features/funding/`：`FundingPage`（可用資金、帳戶、手動新增／刪除、模擬連結／撤銷、外幣分配與待換金額、12 個月現金流）；`api.ts` 共用型別與 client。
  - `frontend/src/features/optimizer/ComparisonPage.tsx`：選款項 → 可行方案排名（總成本、新增台幣支出、到帳日、最晚付出日、費用明細）＋不可行原因。
  - 皆有 loading／error（重試）／empty 狀態；金額字串只做千分位顯示、不轉 float。
  - 後端計算日期改用台灣日期（容器為 UTC）。
  - 驗證：前端 type check＋build 成功；後端 67 項通過；Docker 瀏覽器實測：A 確認款項 → 新增台幣帳戶 → 連結模擬銀行 A（USD 3000 先分給學費、住宿不重複使用）→ 撤銷後資金與待換金額恢復 → 付款比較（電匯可行、信用卡額度不足、第三方與 ACH 不可行附原因）。
  - 未做：前端自動化測試（專案尚無前端測試框架）；帳戶變更通知 C。
- 2026-12-01 接 D 的 H1／H2 進度
  - `funding_revisions` 表（migration `0004_funding_revision`），帳戶與連結變動即 +1；`funding_snapshot` 提供 D 的 H2 可用台幣與資金版本。
  - 付款比較納入 D 的華南模擬優惠，依成本排名不置頂；前端未連結時顯示「連結華南帳戶後才能使用」。
  - 驗證：後端 79 項通過、前端 build 成功；Docker 瀏覽器實測訪客看到華南方案與連結提示，連結後 `huanan_linked` 為 true。
- 2026-12-01 華南方案顯示規則：已連結一起排名；未連結時排名只含可用方案，華南較便宜才另列「連結可再省」卡片（`partner_offer`）。後端 82 項通過、前端 build 成功、瀏覽器實測。
- 2026-12-01 合併 Annie H2 離線示範；回覆 D 的 H2 儲存提案：新增 `lock_funding_snapshot`（FOR UPDATE 鎖資金版本列）。Docker PostgreSQL 實測 D 持鎖時 B 寫入被擋、commit 後恢復。`make test`（CI 同指令）83 項通過、前端 build 成功。
- 2026-12-01 合併 Annie（H1 報價明細、草稿頁）與 Tina（obligations 回傳 recipient_details）；新增「選定付款方案」：`payment_selections`（migration `0005`）、`PUT/DELETE /obligations/{id}/selected-option`、`get_selection` 給 A/D、現金流依選定方式排月份、前端「選擇此方案」。後端 87 項、前端 node test 4 項通過，build 成功，瀏覽器實測。
- 2026-12-01 串接 C（Rita 的 F6／F7）
  - **匯率：** `market_inputs` 改用 C 的 `get_rates`（含使用者的示範匯率事件），資金分配、付款比較、現金流與 C 的頁面一致。現金流的台幣區間改用 C 的歷史波動區間。
  - **換匯步驟：** `/cashflow` 帶入 C 已儲存計畫的換匯步驟。計畫的款項版本過期時不採用，並在畫面提示。回應新增 `fx_plan`、`rates`。
  - **帳戶變更通知：** 帳戶與連結變更 commit 後，送 `funding_changed` 給 C 的 `replan`。重規劃失敗不回滾帳戶；沒有待付款項時略過。回應新增 `plan_update`，前端顯示「已重新規劃」或「計畫待更新」。
  - **驗證：** 後端 132 項通過（新增 7 項 B 整合測試：換匯步驟總額等於缺口、無計畫或計畫過期時回到匯出月、五種帳戶變更都觸發 C、略過與失敗不影響帳戶、示範匯率事件改變付款成本）。前端 type check 與 build 成功。瀏覽器實測：新增帳戶後出現「已重新規劃」，現金流出現 3 筆換匯，合計 USD 11,330；示範匯率改成 31.5 後，電匯成本 TWD 523,601 → 515,425。
- 2026-12-01 合併 Tina（A 依選定方案算最晚匯出日、改用 Bedrock adapter）。發現新增帳戶會讓 A 判定選擇過期、退回 5 天；B 新增 `refresh_selections`，在資金變動後重新驗證並更新快照。後端 134 項通過。
- 2026-12-02 公開參考資料與帳戶細節
  - **自動抓牌告：** 元大、玉山的官網牌告自動抓取（TTL 15 分鐘，也可排程），存入 `bank_rate_snapshots`；付款比較每家銀行各一個電匯方案，用真實牌告與收費。國泰世華、臺灣銀行、華南、郵局無法程式化讀取，都不繞過，畫面說明原因。
  - **人工整理資料：** 收費與信用卡（國泰世華 CUBE、玉山 Unicard）附來源、核對等級與日期；來源頁變動時標示待核對。
  - **帳戶細節：** 可編輯；選銀行與卡片會自動帶入費率；信用卡有結帳日與繳款日；定存有起存日、到期日、利率與續存；可設保留金額。另修正定存未到期仍被當成可用資金的問題。
  - **華南模擬帳戶 API：** `HNCB` 回傳活存、外幣、定存、信用卡。
  - **驗證：** 後端 147 項通過、前端 build 成功；PostgreSQL migration 0007 升降級成功；瀏覽器實測新增 CUBE 卡自動帶入 1.5%／1.2%、華南定存顯示「到期前不可用」並在 2027-03 列為收入、付款方案出現元大與玉山的官網牌告與收費。
- **2026-12-02 合併 A、D 新進度＋補郵局／臺銀：**
  - 合併 `origin/Annie`（H2 草稿與確認 API）與 `origin/Tina`（合成文件 fixture）。D 的一項測試因 B 的 funding_changed 與 `refresh_selections` 失敗，只調整測試並寫進 DECISIONS，請 D 確認。
  - 郵局牌告：網路郵局「外匯匯率查詢」頁自己送出的公開查詢（無登入、無機器人驗證），每 15 分鐘更新，提供美元、港幣、歐元、人民幣。沒有收費資料，不列入付款比較。
  - 臺銀收費改讀政府開放資料 API，標為官方。臺銀牌告頁與 CSV 都有機器人驗證，不繞過。
  - 國泰世華仍不抓：官網會拒絕非瀏覽器讀取，也找不到官方 API，不偽裝瀏覽器。
  - 來源頁檢查改用佐證文字比對，修正新聞頁每次都誤報「已變動」。
  - 在 DECISIONS 書面確認 A 可使用 B 製作的 `sample_set/` 01–06。
  - **驗證：** 後端 207 項通過，前端 build 成功，前端 node 測試 4 項通過；容器內實抓元大 11、玉山 10、郵局 4 個幣別，來源頁連續兩次檢查皆為 unchanged。
- **2026-12-02 付款比較改版＋六家牌告＋華南模擬 API 補完：**
  - 即時牌告改為 6 家：新增華南、永豐、星展，三家都有官方收費文件。國泰、臺銀抓不到，從參考表移除。
  - 既有外幣統一估值（買回成本或賣回價值），平均成本只顯示匯差；有官網牌告時不列示範匯率。華南優惠改以華南牌告為基準。
  - 信用卡：
    - 牌告中價估清算匯率。
    - 國外交易開關。
    - 海外回饋限實體時，線上繳費不計回饋。
    - 活動期限。
    - 新增 13 張常見卡。
  - 外幣定存提前解約估算（`locked_fx`）。migration `0008_card_fx_details`。
  - 華南模擬 API：5 個帳戶與交易明細。D 的「連結華南」會一併帶入帳戶（D 的檔案，已請 D 確認）。
  - **驗證：**
    - 後端全部通過，前端 build 與型別檢查通過。
    - 容器內 6 家都抓到。
    - 瀏覽器實測：連結華南後 5 個帳戶自動帶入；付款比較有 6 個電匯方案、既有外幣說明（平均成本 32、匯差）與美元定存解約估算。


- **2026-12-02 付款比較：錢放在哪、機會成本**
  - 電匯檢查台幣在不在該行：不夠加計跨行轉帳 NT$15、提醒非約定轉帳上限；沒有該行帳戶標「需先開戶」；既有外幣在別家時提醒。
  - 活存可填年利率；信用卡到繳款日才扣款的利息算進成本；既有外幣算「留著外幣多領利息」對比買賣價差的回本月數。
  - 華南模擬帳戶加上活存利率（台幣 0.6%、美元 1.5%，模擬值）。
  - 華南官網 12/02 17:00–21:00 維護時回維護公告頁：解析器明確回報維護中，沿用上次牌告。
  - 合併 `Tina`（含 `Annie`）；在 DECISIONS 回覆 A 的三項：sample_set 書面確認、款項編輯後不自動重驗、付款方式代碼同意。
  - 驗證：後端 298 passed、6 skipped；前端 build、node 測試 8 passed；容器內以實際資料確認各方案的說明與費用。
- **2026-12-02 付款比較只在使用者擁有的帳戶之間**
  - 電匯只列使用者有帳戶的銀行（依 `bank_id`）；華南是合作銀行，沒有帳戶也列出並標「需先開戶」。都沒有帳戶時顯示不可行原因。
  - 不考慮外幣跨行轉帳：每家方案只用存在同一家銀行的外幣（扣掉已分給其他款項的），其他方案全額換匯、外幣保留不動。
  - 驗證：後端 299 passed、6 skipped；前端 build 通過；容器內實際資料只列華南、元大，華南用到華南的美元。
- **2026-12-02 給 C 的換匯分工介面**
  - 新增 `market_rate`（各行牌告平均、各行加碼）與 `exchange_bank`（這筆在哪家換；選刷卡則不需換匯），以及兩個唯讀 API；付款方案與選定快照新增 `bank_id`。
  - DECISIONS 新增「B 提案：換匯分工」給 Rita。合併 `Tina` 最新文件更新。
- **2026-12-03 付款方案頁簡化、合併全隊**
  - 合併 `main`（含 Rita 新 UI、Tina）與 `Annie`（H3 交易同步、H4 資金專區，只讀 B 的函式）。
  - 付款方案頁：每個方案只留總成本、要拿出的台幣、到帳時間、最晚付款日與簡短提醒；已有外幣改成條列；不能用的方式一行一個；銀行表改成「銀行／即期買入／即期賣出／電匯手續費」並標最高買入、最低賣出，移除資料來源欄。
  - 後端提醒文字縮短、金額加千分位；只有華南帳戶時改提示「還差多少要先存入」。
  - 驗證：後端 305 passed、6 skipped；前端 build 通過；瀏覽器以新示範帳號實測。
- **2026-12-03 選定方案後通知 C、排名規則寫進文件**
  - 合併 `main`（Rita：C 改用 B 的牌告平均、批次標示 `exchange_bank`）。
  - 選定或取消付款方案後送 `selection_changed` 給 C 重規劃，回應附 `plan_update`，付款方案頁顯示換匯計畫有沒有跟著更新。
  - 調整 `test_huanan_draft_inputs` 的 fixture：選定方案後才清掉換匯計畫（選定方案現在會產生計畫）。
  - `optimizer/README.md` 改寫：排名公式、各項因素、不可行條件、只是提示不影響排名的項目。
  - 驗證：後端 313 passed、6 skipped。
- **2026-12-03 B 的 demo 彩排**
  - 本機 Compose（AWS 模式、即時牌告）以新訪客跑完 B 段落：資金分配、付款比較、選定方案後 C 的批次標示元大、補助後成本重算並提醒重選。腳本與數字寫進 `docs/DEMO.md`「B 段落細節」。
  - 「保留不動」提示的外幣金額改為「USD 5,000」格式。
- **2026-12-04 合併 A、C 新功能並回覆審查**
  - 合併 `Tina`（刪除款項、編輯與刪除抵扣與收入、a_demo 16 號）與 `rita`（Agent 改用 Bedrock 純文字工具迴圈）；解決 DECISIONS、PROGRESS 衝突（兩邊都保留）。
  - `clear_selection` 新增 `notify=False`（不 commit、不通知），給 A 刪除款項時在同一交易內完成、只重規劃一次。
  - DECISIONS 回覆：刪除款項同意、抵扣與收入編輯同意、C 的 Agent 可送出 B 的工具結果、總覽頁可用資金讀 `GET /funding/summary`。
- **2026-12-04 代改 C：FRED 歷史匯率、走勢圖**
  - FRED `DEXTAUS` 快照取代合成歷史（不平移，中價＋目前價差一半）；走勢圖加期間按鈕、縱橫軸、滑鼠垂直線與提示框。DECISIONS 新增「B 代改」一節請 C 審查。
  - 驗證：後端 387 passed、10 skipped；前端 `tsc` 通過。
- **2026-12-04 外幣定存修正、畫面調整**
  - 修正：外幣定存在最晚匯出日前到期時，資金分配有算進去，但付款比較的「該行可用外幣」漏算，從該行電匯不會用到。現在兩邊規則一致（`test_fx_time_deposit_counts_at_its_bank_only_if_it_matures_in_time`）。
  - 「前往連結華南帳戶」按鈕改成白字（全域 `a { color: inherit }` 蓋過主題按鈕白字）；資金頁「可用資金」改成一列小卡。
  - 瀏覽器驗證 FRED 走勢圖：期間按鈕、縱橫軸、滑鼠垂直線與提示框正常。
- **2026-12-04 歷史匯率改用央行、定存解約試算**
  - FRED 落後一週半，改用央行銀行間收盤匯率（只落後一天，每 6 小時重抓，離線用快照）；DECISIONS「B 代改」一節同步改寫。
  - 未到期外幣定存：比較「提前解約少拿的利息」與「留著、另買外幣的代價（台幣少賺的利息＋到期後換回台幣的價差）」，給出哪個划算（`locked_fx[].verdict`）。
