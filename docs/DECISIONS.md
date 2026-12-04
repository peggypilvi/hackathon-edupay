# 架構決策與待確認事項

## Starter

- 採 React／TypeScript／Vite、FastAPI 與 PostgreSQL。Docker Compose 統一啟動，Alembic 由 D 管理遷移順序。
- 初版 migration 建立共用 `users` 表。各模組依 DATA.md 在相關 owner 審查後加入自己的表及服務。
- Starter 的 dashboard 與 demo status 為唯讀合成資料。模組 endpoint 保留現行 API Contract，實際路由的 OpenAPI 由 FastAPI 產生。
- 付款方案、通知與華南頁先保留導覽入口。文件抽取、金融計算、重規劃及模擬交易由各模組接續實作。

## 提案：A 文件與繳費 vertical slice（待審查）

- **變更與原因：** A 新增 PDF/JPEG/PNG 匯入與 manual JSON draft、修正/確認 API、付款 obligation/income/status 讀寫服務。無 Bedrock 設定時只建立待修正草稿，不宣稱完成 AI 抽取；上傳 bytes 不落盤。
- **影響範圍：** A endpoints 為 `POST /documents/import`、`POST /documents/{id}/confirm`、`GET /obligations`、`GET /incomes`、`PATCH /obligations/{id}/status`。A migration 新增 `documents`、`document_extractions`、`payment_obligations`、`deductions`、`incomes`、revision 與事件 outbox tables。C 可從 A service 取待處理文件事件；B/C 讀取 A 的義務與收入 service。
- **相容性與遷移：** 文件匯入只新增可選的 `manual` multipart 欄位及 extraction metadata；既有款項/金額格式不變。每個有效更新產生 `event_id` + per-user revision；重送同一確認以 extraction 狀態及 source identity 去重。API 需 D 的已驗證 session 提供 `request.state.user_id`。
- **驗證方式：** 合成資料測試 PDF/格式拒絕、invalid extractor output、估價與帳單合併、重複匯入、stale revision、收入/抵扣分類、使用者隔離與事件重試；SQLite migration upgrade；前端 type-check/build。
- **審查結果：** 待 D 與受影響的 B/C owner 審查；目前工作分支實作尚未整合。

## 提案：A 使用 Bedrock Converse 抽取文件（待審查）

- **變更與原因：** A 新增非 agent 的 Bedrock Converse adapter；由單一文件產生 `ImportDraft` JSON，仍由 Pydantic、使用者 review 和明確確認把關。未設定 `BEDROCK_MODEL_ID` 時沿用手動 review。
- **影響範圍：** A 文件匯入流程；新增 boto3 runtime dependency，Compose 可選轉送 region、model ID 及 AWS credential environment variables。沒有新增 endpoint、資料表或 agent tool。
- **安全與隱私：** 原始文件 bytes 會送至所選 Bedrock model/region，但不寫入應用程式儲存；使用真實文件前須確認帳戶、模型、區域和資料保留政策。模型沒有確認或交易權限。
- **相容性與失敗處理：** 保持既有抽取 schema/API；無模型時需手動輸入，無效 JSON 標示需修正，provider/權限錯誤回傳 503。
- **驗證方式：** 使用假 Converse client 測 PDF/JPEG/PNG request shape、JSON parsing、錯誤處理及 router review；Docker backend tests 和 frontend build。
- **審查結果：** 待 D 確認 dependency/Compose 共用設定及允許的 Bedrock model/region；尚未用 AWS 憑證做線上呼叫。

## 提案：B 帳戶／連結 API 與計算引擎參數（待審查）

- **變更與原因：** B 新增 `bank_connections`、`financial_accounts` 表（migration `0003_funding`，接在 A 的 `0002_document_payment` 後）及 F3 API：`GET/POST /accounts`、`PATCH/DELETE /accounts/{id}`、`POST /connections/mock`、`DELETE /connections/{id}`（撤銷）、`GET /funding/summary`、`POST /funding/allocate`、`GET /cashflow`、`GET /obligations/{id}/options`；另加只讀 `GET /connections`。`/funding/allocate` 不接受 client 傳 obligations/accounts（契約原寫 request 帶 obligations[]、accounts[]），只收 `selected_account_ids`，符合「API 不信任 client」。匯率暫用 fixture。模擬連結只產生合成帳戶（`MOCK_BANK_A`、`MOCK_BANK_B`），授權 90 天；連結帳戶唯讀，只能撤銷。
- **服務函式參數：** `allocate_funds`、`compare_options`、`calculate_cashflow` 維持契約位置參數，另加 keyword-only 參數：`deductions`、`connections`、`selected_account_ids`、`allocation`、`rules`、`fees`、`today`、`revision`。`compare_options(offers=...)` 的 offer 欄位為 `provider, base_provider, fx_discount, fee_discount, valid_until, is_mock`；優惠方案和一般方案一起依成本排名，不置頂。
- **影響範圍：** D 的 H1 用 `compare_options(offers=...)`；C 讀 `calculate_cashflow` 的 `gaps`、`unscheduled_incomes`；A 的 `serialize_obligation` 已含 `net_amount`，B 直接使用、不再重扣抵扣。A 的 `latest_send_date` 目前固定電匯 5 天，建議改呼叫 B `funding.money.latest_send_date`。
- **相容性與遷移：** migration 已排在 A 之後（單一 head）。B API 和 A 一樣讀 `request.state.user_id`；D 的 cookie session 需在 middleware 或共用 dependency 寫入該值，兩邊才能共用。
- **驗證方式：** `tests/unit/test_b_engine.py`（引擎，含 A 回傳格式）、`tests/integration/test_funding_api.py`（CRUD、拒絕 float、模擬連結去重、撤銷後不計資金、信用卡不算資產、使用者隔離）；PostgreSQL `alembic upgrade head` 成功。
- **審查結果：** 待 D 審查；工作分支 `peggy`，尚未開 PR。

## D session 接到 A/B 使用者資料端點（B 代為實作，待 D 確認）

- **變更：** `huanan/session.py` 新增 `attach_session_user`，以 cookie 找到模擬使用者後寫入 `request.state.user_id`；`main.py` 以 router dependency 套在 documents、payments、funding 三組路由。A、B 的 `require_user_id` 不變。沒有 cookie 時不碰 DB、不自動建使用者，維持 401。
- **前端：** `AppShell` 進工作區先呼叫 `GET /api/v1/session` 取得 HttpOnly cookie，成功後才渲染各頁（`shared/api.ts` 的 `ensureSession`）。
- **驗證：** `tests/integration/test_session_wiring.py`（無 cookie 401、偽造 cookie 401、兩個瀏覽器互相隔離）；Docker 經 Vite proxy 實測 session → 模擬連結 → summary/obligations/cashflow 皆 200。
- **審查結果：** 待 D（Annie）確認；在 `peggy` 分支。

## 提案：B 資金版本、給 D 的餘額快照、付款比較納入華南優惠（待審查）

- **資金版本：** 新表 `funding_revisions`（migration `0004_funding_revision`）。帳戶新增／修改／刪除、模擬連結、撤銷都在同一交易內 +1。帳戶與連結端點的 envelope `revision` 改為資金版本；計算端點（allocate、cashflow、options）的 `revision` 仍沿用 A 的款項版本，另在 data 附 `funding_revision`。
- **給 D（H2）：** `funding.service.funding_snapshot(session, user_id)` 回傳 `{available_twd: Decimal, funding_revision: int}`。`available_twd` 只算有效授權的台幣存款，不含信用卡額度。建議 D 的草稿快照記錄 `funding_revision`，確認時版本不同即回 `STALE_REVISION`／`DRAFT_CHANGED`。
- **付款比較：** `GET /obligations/{id}/options` 會向 D 取同一份 `mock_offers`（沿用 D 的時鐘與 USD 限制），顯示規則見下一節。D 的 `/huanan/quotes` 仍自行帶 offers，不受影響。建議 D 之後提供 `offers_for(obligation, now)`，B 就不必知道 USD 限制。
- **驗證：** `tests/integration/test_funding_api.py` 新增版本遞增、快照（信用卡不計）、華南優惠排名與過期後消失；Docker PostgreSQL 升到 `0004_funding_revision`。
- **審查結果：** 待 D 確認；`peggy` 分支。

## B → D（Annie）：付款比較的華南方案顯示規則（待 D 確認）

- **規則：** 華南不一定最便宜，排名一律只看台幣總成本。
  - 已連結華南：華南方案與其他方案一起排名，不置頂；較貴就排在後面。
  - 未連結華南：排名只含使用者「現在就能用」的方案，第 1 名一定是可用的最便宜方案。只有當華南比這個最便宜方案還便宜時，才額外顯示華南卡片「連結華南帳戶，這筆可再省 TWD X」，作為連結誘因；華南不比較便宜就不顯示。
- **API：** `GET /obligations/{id}/options` 的 data 新增 `huanan_linked` 與 `partner_offer`。`partner_offer` 只在「未連結且華南較便宜」時有值：`{option, savings_twd, requires_link: true}`，`option` 沿用 B 付款方案欄位、`rank` 為 null；其他情況為 null。`savings_twd` = 可用最便宜方案成本 − 華南成本。
- **與 H1 的關係：** 與 `/huanan/quotes` 的 `baseline_delta`（華南 − 未套優惠最低可行成本）語義一致，正負號相反；B 頁面與華南頁的數字可互相對照。
- **示範資料建議（D）：** 目前模擬優惠是「同一個 fixture 匯率再減 0.03／USD＋手續費 5 折」，只要電匯可行，華南必定比一般電匯便宜；且示範款項只允許電匯，所以華南永遠最便宜。建議 Demo 至少加一個反例：
  1. 華南改用自己的報價匯率（例如 ask 比一般銀行高），只有手續費省下的比匯差多時才勝出；或
  2. 增加允許第三方支付或信用卡的款項，讓非華南方案成為最便宜。
  這樣能展示「推薦最便宜的方式，不因合作銀行而偏袒」。
- **驗證：** `tests/integration/test_funding_api.py`：未連結且華南較便宜 → 排名不含華南、`partner_offer.savings_twd` 正確；華南較貴 → 無 `partner_offer`；已連結且較貴 → 排在最後；優惠過期 → 消失。Docker 瀏覽器實測訪客畫面：第 1 名一般電匯 TWD 523,601，下方華南卡片「可再省 TWD 771」。
- **審查結果：** 待 D 確認；`peggy` 分支。

## 提案：B 選定付款方案（給 A 最晚匯出日、D 的 H2 草稿；待 A、D 審查）

- **原因：** A 的 F2 要「依 B 選定付款方式的到帳日計算最晚匯出日」，D 的 `create_draft(option_id)` 要能在伺服器端取回同一個方案，但契約沒有「選定方案」的地方。
- **新增端點：**
  - `PUT /obligations/{id}/selected-option`，body `{option_id, expected_revision}`。B 先在伺服器重算方案，只接受目前 `eligible_options` 裡的 `option_id`；金額、到帳日一律以重算結果為準，不信任 client。款項 revision 不符回 409 `STALE_REVISION`；方案不可用（含未連結華南卻選華南）回 409 `OPTION_UNAVAILABLE`；別人的款項回 404。
  - `DELETE /obligations/{id}/selected-option` 取消選擇。
  - `GET /obligations/{id}/options` 的 data 多 `selection`（沒選過為 null）；若該方案已不在可行清單或成本改變，`selection.stale = true`，前端提示重新選擇。
- **資料：** 新表 `payment_selections`（migration `0005_payment_selections`），主鍵 `(user_id, obligation_id)`，存 `option_id, method, provider, cost_twd, new_cash_twd, arrival_business_days, latest_send_date, offer_applied, option(完整快照), plan_revision, funding_revision`。DATA.md 原列的 `payment_options` 表沒有實作成每次計算都存；方案每次即時算，只存「使用者選定的那一個」。
- **給 A（Tina）：** `funding.service.get_selection(session, user_id, obligation_id)` → 選定快照或 None。最晚匯出日可直接用 `latest_send_date`，或用 `arrival_business_days` 自己算；沒選時維持目前預設（電匯 5 天）。
- **給 D（Annie）：** H2 建草稿時用 `get_selection` 取 `option_id`、`new_cash_twd`、`plan_revision`、`funding_revision` 組 `RemittanceSnapshot`，不用再信任前端傳來的金額；確認時配合 `lock_funding_snapshot` 比對 `funding_revision`。
- **B 現金流：** `/cashflow` 預設依選定方式排月份（信用卡落在還款月）。
- **驗證：** `tests/integration/test_funding_api.py`：選卡→快照正確、現金流移到次月、A/D service 取回、取消；revision 不符／ACH／未連結選華南皆 409；跨使用者 404；華南優惠過期後 `stale=true`。瀏覽器實測「選擇此方案」與提示列。
- **審查結果：** 待 D 確認；`peggy` 分支（PR peggypilvi/hackathon-edupay#2）。
- **A 審查（2026-12-01）：已確認，無異議。** A 的 `serialize_obligation` 已讀取 `get_selection` 快照，以 `arrival_business_days` 計算最晚匯出日；沒選、取消、款項或資金 revision 過期時回退為電匯 5 個工作日，A 的測試涵蓋這些情況。B 之後的修正（資金變動後 `refresh_selections`）不需要改 A 的程式。驗證：在暫時 worktree 把 `origin/peggy` 合併進 `Tina`（無衝突），加上 `fixtures/documents/.gitattributes` 後後端與測試全套 153 passed。

## B 串接 C：匯率、換匯步驟、帳戶變更事件（B 實作，待 C 確認）

- **變更：**
  - B 的匯率改讀 C 的 `fx.rates.get_rates(session=, user_id=)`；現金流的台幣區間改用 C 的 `fx.service.ranges_for`；`/cashflow` 帶入 C 的 `get_fx_steps`。
  - 帳戶與連結變更 commit 後，B 呼叫 C 的 `agent.orchestrator.replan`，送出 `{event_id: 新 UUID, type: "funding_changed", expected_revision: A 的目前版本}`。
  - 沒有待付款項時不送事件，避免產生空計畫與空通知。
- **契約：**
  - 帳戶與連結的寫入回應 data 新增 `plan_update`（`updated`／`failed`／`skipped`）。
  - `/cashflow` 新增 `fx_plan {used, stale, revision, risk_profile, step_count}` 與 `rates`。
  - 都只是新增欄位，相容既有前端。
- **一致性：** C 的計畫版本（A 款項 revision）和目前不同時，B 不採用舊步驟。重規劃失敗不回滾帳戶變更，前端提示到 AI 通知重新規劃。C 的 `replan` 是同步呼叫（ARCHITECTURE：MVP 同步即可），因此帳戶寫入回應會多花一次重規劃的時間。
- **驗證：** `tests/integration/test_funding_api.py` 新增 7 項。C 原有的測試沒有修改，全部通過。
- **選定方案與資金版本（給 A）：** A 的 `latest_send_date` 會在 `selection.funding_revision` 和目前版本不同時，退回預設 5 天。為了讓新增帳戶這類不影響到帳日的變更不會讓選擇失效，B 在通知 C 之前先跑 `refresh_selections`：方案仍可用就更新快照的 `funding_revision`，不可用就維持過期。A 的程式不必修改。測試：`test_selection_survives_unrelated_funding_change`。
- **待 C（Rita）確認：** `funding_changed` 的通知文案；B 改在 C 前端「重新規劃」之外自動觸發，是否需要合併短時間內的多次變更（目前每次變更送一次）。
- **C 審查結果（2026-12-03）：同意。**標題改為「帳戶或資金變動，計畫已更新」，說明改為「你的帳戶或連結有變動，已依新的可用外幣與台幣重算…」。不合併短時間內的多次變更：每個事件各自去重與檢查版本，數字沒變的自動事件不發通知（見「C 回覆：重規劃事件與換匯分工」）。B 不必改程式。

## 提案：B 公開銀行參考資料、帳戶細節、華南模擬帳戶 API（待 C、D 審查）

- **變更：**
  - 新增 migration `0007_reference_accounts`（接在 C 的 `0006_fx_agent` 後）：
    - `financial_accounts` 加帳戶細節欄位：卡片、結帳日與繳款日、定存起存日與到期日、利率、保留金額。
    - 新表 `bank_rate_snapshots`（官網牌告）與 `reference_source_checks`（來源頁變動偵測）。
  - 新增 `GET /reference/banks`、`GET /reference/cards`、`POST /reference/refresh`。
  - 付款比較改成每家有牌告的銀行各一個電匯方案，用該行的真實牌告與收費。
  - `MOCK_BANKS` 新增 `HNCB`（華南模擬帳戶 API）。
- **資料來源與限制：**
  - 自動讀取元大、玉山的公開牌告頁，以及郵局「外匯匯率查詢」頁本身送出的公開查詢（JSON，無需登入）：低頻（TTL 15 分鐘），User-Agent 可辨識，失敗就沿用上一筆。
  - 國泰世華拒絕非瀏覽器讀取（HTTP 400）、臺灣銀行牌告頁與 CSV 都有機器人驗證，都不偽裝也不繞過。華南的頁面用網頁程式載入，尚未接。
  - 臺灣銀行的電匯收費改用政府開放資料 API（`govdata.bot.com.tw/24936/1`），列為官方資料；臺銀開放資料的「年度即期收盤匯率」查不到近年資料，所以仍沒有臺銀牌告。
  - 郵局有牌告但沒有整理匯出收費，只顯示在參考表，不列入付款比較（避免真實匯率配模擬手續費）。
  - 收費與信用卡由人工整理，附來源、核對等級與日期；元大、臺銀收費為官方資料，其他多為第三方整理、待核對。
  - 來源頁檢查：有設定佐證文字（`source_evidence`）的頁面只檢查那幾句還在不在，新聞頁的廣告與相關文章變動不會誤報；缺任何一句就標示「來源頁已變動，待重新核對」。
  - 不符合 AWS 規範所說的「大量網路爬取」。
- **給 C（Rita）：**
  - 目前 C 的 `get_rates` 仍以 fixture 為基準（USD 32.0），比真實牌告低，所以「示範匯率」方案常排第一。建議 C 的基準匯率改用 B 的 `bank_rates.current_rates`（例如各行即期賣出的中位數），示範匯率事件再在上面覆寫；資金分配、現金流、換匯計畫也就都用真實基準。
  - B 已把 fixture 方案標成「示範匯率（非真實報價）」。
  - 智慧換匯頁也可以列出各行牌告。
- **給 D（Annie）：**
  - `HNCB` 模擬連結與 D 的「連結華南」（`customer_status`）目前是兩件事。建議 D 的連結流程同時呼叫 B 的 `connect_mock_bank(..., "HNCB")`，讓使用者連結華南後，帳戶就自動帶入。
  - 華南的官網牌告尚未接上，H1 仍用 D 的模擬優惠。
  - 新增共用 `tests/conftest.py`（測試不連網）與 `.env.example` 的 `BANK_RATES_MODE`、`BANK_RATES_TTL_SECONDS`。
- **驗證：** `tests/unit/test_b_reference.py` 8 項（兩家解析、TTL 與失敗沿用、off 模式、各行收費、來源變動、帳單週期、定存與保留規則、定存到期進現金流）；整合測試新增 5 項。PostgreSQL 的 upgrade、downgrade、upgrade 都成功；容器內實際抓到元大 11 個幣別、玉山 10 個。

## 提案：B 付款比較改版、六家即時牌告、華南模擬 API 補完（2026-12-02，待 C、D 審查）

- **銀行資料：**
  - 自動更新牌告的銀行改為 6 家：華南、元大、玉山、永豐、星展、郵局。
    - 華南、永豐、星展各自讀官網匯率頁自己呼叫的公開資料：華南 `/hncb/rest/exRate/all`、永豐 JSONP、星展 `latestForexRates`。不需登入，也沒有機器人驗證。
  - 電匯收費都有官方文件：
    - 華南：數位通路 0.05%，最低 100、最高 800，郵電費 300。
    - 永豐：網銀手續費 100，郵電費 400。
    - 星展：手續費 600，郵電費 300。
  - 國泰世華、臺銀抓不到牌告，從參考表移除。帳戶與信用卡選單仍保留這兩家。
- **付款比較邏輯（B 的 `compare_options`）：**
  - **既有外幣統一估值：**所有方案用同一個價值，不再用每家電匯銀行的賣出價各算一次，避免既有外幣因為選了哪家銀行而變貴。
    - 之後還要付的總額大於目前持有：用「買回成本」，即各行最低賣出價。
    - 用不完：用「賣回台幣」的價值，即各行最高買入價。
    - 平均買入成本（新欄位 `avg_cost_rate`）是沉沒成本，只顯示匯差，不影響排名。
  - **有官網牌告時不再列 C 的示範匯率電匯方案。**示範價 32.0 比真實便宜，原本常排第一。離線或測試時才退回 C 的報價。
  - **華南優惠的基準：**抓得到華南牌告時，D 的華南優惠改以華南牌告為基準（減碼 0.03、手續費五折）。原本以示範匯率為基準。
  - **信用卡：**
    - 匯率用各行牌告中價平均，估算國際組織清算日匯率，並說明實際以清算（入帳）日匯率為準、要避免 DCC。
    - 新欄位 `foreign_txn_enabled`：未開啟國外交易的卡不列入比較。
    - 參考卡片標示海外回饋是否限實體；限實體的卡，線上繳費回饋以 0 計。
    - 顯示活動期限。
  - **外幣定存：**還沒到期的定存仍不算可用。新增 `locked_fx`，列出提前解約的估計利息損失：存滿一個月打八折，未滿一個月不計息，以銀行規定為準。
  - 回應新增 `existing_fx`、`locked_fx`、方案的 `notes` 與 `rate_source`；原有欄位不變。
- **信用卡參考資料：**新增永豐、星展、滙豐、台新、聯邦、兆豐、富邦、中信的常見海外卡，共 13 張。資料多為 2026 年 10–11 月的第三方整理，標示「待核對」；學費是否回饋，各來源都沒寫。
- **華南模擬 API（`funding/huanan_mock.py`）：**
  - 帳戶：
    - 台幣活存，含保留金額。
    - 美元活存，平均成本由換匯紀錄算出。
    - 美元一年期定存（未到期）、台幣定存。
    - 信用卡（已開啟國外交易）。
  - 交易明細：`GET /accounts/{id}/transactions`。
  - 連結時回傳 `profile`，說明這次取得哪些資料。
- **共用變更：**
  - migration `0008_card_fx_details`，加 `foreign_txn_enabled`、`avg_cost_rate`。
  - **D 的 `POST /demo/link-huanan` 加了一行：**同意連結時一併呼叫 B 的 `connect_mock_bank(..., "HNCB")`，使用者連結華南後帳戶就自動帶入。之前在這裡提過這個建議，因為 demo 需要，B 先加上，**請 D 確認或改成自己的寫法**。
- **給 C（Rita）：**
  - C 的 `get_rates` 仍是單一示範匯率，換匯計畫和 AI 通知也用它。建議改以 B 的 `bank_rates.current_rates` 為基準，例如各行即期賣出的中位數，示範匯率事件再覆寫在上面。
  - B 的付款比較已不受示範價影響。
- **驗證：**
  - 後端全部通過。新增測試涵蓋：
    - 三家新銀行的解析。
    - 既有外幣統一估值與匯差。
    - 買回與賣回兩種估值。
    - 信用卡國外交易開關與限實體回饋。
    - 定存提前解約估算。
    - 華南優惠改用華南牌告。
    - 華南模擬 API 與交易明細。
    - 連結華南自動帶入帳戶。
  - 容器內 6 家都抓到（華南、元大、永豐、星展各 11 個幣別，玉山 10，郵局 4）。

## 待確認
- Confirm Bedrock model access/quotas in A's new Sandbox profile and whether a bank sandbox exists.
  - A（2026-12-02）：A 的新 profile 已驗證可在 us-west-2 呼叫 Haiku 4.5，配額為正值，見 `docs/AWS_SETUP.md`。bank sandbox 仍未確認。
- Confirm deployment target and runtime dependency upgrade strategy.
- Obtain original simulated documents 01–06 and reconcile expected USD 22430 / two TWD incomes with actual fixture. Current synthetic example is intentionally smaller.
  - A（2026-12-01）：已完成。B 製作的 01–06 在 `fixtures/documents/sample_set/`（B 已書面同意），離線驗收 22,430、5 筆款項、兩筆 TWD 收入，見 `tests/integration/test_sample_set_acceptance.py`。
- Confirm API details and UX; decide supported currencies, source of historical rates, holiday/calendar scope, risk thresholds, mock offer rules, and transaction extra-confirmation threshold.
- Assign actual member names to A/B/C/D and confirm integration reviewers.
- Decide whether H3/H4 and full backtest fit after P0; not prerequisites for Demo.

## 共用變更提案格式

- 變更內容與原因。
- 影響範圍與 reviewer。列出 owner、API method/path、資料欄位、共用元件、金額規則及使用方。
- 相容性與遷移。說明舊客戶端／資料、revision、事件和 fixture 如何處理。
- 驗證方式。列出預期差異、正常與失敗案例、需要同步更新的文件與測試。
- 審查結果。記錄確認的 owner 與對應 PR。

## D｜模擬 Session 接線

沿用 `GET /api/v1/session`、`POST /api/v1/demo/link-huanan` 及現有 `users` 表。首次讀取時建立獨立的模擬身分，後續以 HttpOnly cookie 對應伺服器儲存的身分。A、B、C 日後可共用 session lookup，且可繼續使用現有 fixture 開發。此接線沿用既有回應欄位，無 schema migration 或金融規則變更。整合前測試未授權、不同瀏覽器隔離與重複連結。

## D｜H1 模擬華南報價

啟用既有 `GET /api/v1/huanan/quotes/{obligation_id}`，沿用既定外層欄位與 B 的付款方案格式。D 傳入 USD 模擬優惠（匯差每 USD 減 TWD 0.03、匯款手續費減 50%，台灣時間至 2027-01-31），由 B 計算與排名。差額為華南總成本減未套優惠的最低可行成本；較貴時保留正值。訪客仍可查看報價，資格需連結且方案可行。A/B/C 的路由、資料表、公式與既有 fixtures 維持原規格。B/C 審查重點為方案欄位、差額語義和後續優惠整合。驗收涵蓋訪客、連結、過期、較高成本、無可行方案及跨使用者。

## D｜H2 草稿前置驗證

先在 D 模組內實作可注入測試資料的驗證。既有 H2 endpoint、資料表與共用契約維持原樣。整合前由 A 確認已驗證的收款資料和來源如何提供給 D，由 B/C 確認餘額及 FX 計畫版本如何納入一致性檢查。另需確認首筆／高額政策及交易草稿持久化的唯一性、冪等鍵與 migration，由 D 及受影響的 owner 審查。

### D H2 確認與重送接線

先在 D 模組內驗證相同請求回傳同一結果、同一冪等鍵搭配不同請求拒絕，以及已確認的草稿不得使用新鍵再次確認。未來資料庫 adapter 須在同一交易中鎖定使用者範圍、讀取最新 A/B/C 快照並寫入確認紀錄。需與 A/B/C 確認資料來源、讀取一致性與測試案例。現階段不修改共用資料表、公開 endpoint 或金融規則。

### D H2 草稿儲存提案（待審查）

- **影響範圍**：D 的交易草稿與確認、A 的收款來源、B 的餘額版本及 C 的換匯計畫版本。沿用 API.md 現有 H2 路徑。這份提案沒有 migration。
- **資料與唯一性**：草稿保留 `user_id`、款項與選項識別、報價期限、金額與幣別，以及可比對的 A/B/C 版本和已確認收款來源。大額門檻及保留期限待團隊確認。確認結果以 `(user_id, draft_id)` 和 `(user_id, idempotency_key)` 分別約束唯一，並保存可比對的請求與原始回應。
- **原子性**：確認時依 D session 的使用者鎖定交易範圍。於同一資料庫交易內比對舊請求、確認草稿所有權、讀取最新快照、驗證餘額及期限並寫入結果。A/B/C 需確認變更偵測與鎖定策略，以免驗證後與寫入前的異動被漏掉。
- **相容性與驗收**：不重寫既有 A/B/C 資料或 fixtures。以兩個並行確認請求驗證只產生一筆結果，測試不同瀏覽器、過期報價、過期版本、同鍵不同請求及交易失敗後重試。
- **審查**：D 與 A/B/C 審查後再實作 migration、API 接線及 PostgreSQL 併發測試。前端的離線示範使用獨立合成款項。

#### B 回覆：H2 草稿儲存提案的餘額版本與鎖定

- **變更偵測：** 草稿快照請記錄 `funding_revision`。B 的帳戶新增／修改／刪除、模擬連結、撤銷都會在同一交易內把 `funding_revisions` 該使用者那列 +1；確認時版本不同即可回 `STALE_REVISION`／`DRAFT_CHANGED`。
- **鎖定：** 確認交易內呼叫 `funding.service.lock_funding_snapshot(session, user_id)`，它以 `SELECT … FOR UPDATE` 鎖住同一列，回傳 `{available_twd, funding_revision}`。因為 B 的所有資金變更都會更新這一列，D commit 前 B 的變更會等待，驗證後到寫入前不會被插隊。已在 Docker PostgreSQL 實測：D 持鎖時 B 新增帳戶得到 `LockNotAvailable`（lock_timeout 1s），D commit 後 B 寫入成功、版本 +1。
- **建立草稿時**用不鎖的 `funding_snapshot`；**確認時**用 `lock_funding_snapshot`，並和 D 自己的使用者鎖放在同一個交易。`available_twd` 只算有效授權的台幣存款、不含信用卡額度，對應 `draft_policy` 的 `available_twd`。
- **B 這邊不需要新 migration**（`0004_funding_revision` 已建表）。測試：`tests/integration/test_funding_api.py::test_lock_funding_snapshot_creates_row_and_matches_snapshot`。

## AWS Hackathon｜共用 Bedrock Gateway

D 擁有 Bedrock transport，A 的既有 Bedrock extractor 改走同一入口，C 日後使用同一 client。公開 API、資料表、前端、既有 Gemini 路徑及金融公式維持原規格。A 審查上傳行為與 Mock 輸出，C 審查工具呼叫及快取界線，D 驗證佇列、間距、重試與 timeout。合成文件是否可送 AWS 待主辦方確認；目前只開放受控的非金融合成文字 smoke test。單一 Gateway 程序是隊伍限流的部署前提，真實模式啟用需單一執行權及隊伍協調。

- **B 補充（2026-12-01，Sandbox 實測）：** B 用自己電腦的 `hackathon` profile 確認身分為 `WSParticipantRole/Participant`。profile region 設為 `us-west-2`；活動頁實際指定的 Region 仍待 D 確認。us-west-2 與 us-east-1 都能列出 Claude 與 Nova 的推論設定檔。以 D 的 Gateway（`python -m app.integrations.bedrock.client`，非金融合成文字）在 us-west-2 對 `us.anthropic.claude-haiku-4-5-20251001-v1:0` 送 1 次請求，結果成功。另外，B 先前用另一版 Gateway 原型做了 2 次同性質的請求。三次都是固定的非金融合成文字，沒有任何文件或金融資料。
- **整合說明：** B 曾在 `feat/aws-bedrock-gateway` 平行做了一版 Gateway。整合時以 D 的實作與測試為準，B 版的程式不採用，只把文件內容（官方限制全文、Workshop 登入步驟、實測結果、提交前檢查）併入 AWS_SETUP、AWS_CONSTRAINTS、AGENT_DESIGN 與 `.kiro/steering/`。

## 2026-12-01｜A 文件抽取切回 Bedrock（Gateway 文件路徑待 D 審查）

- **變更與依據：**A 確認主辦方允許完全虛構的合成財務文件用於開發／測試，指定 Region 為 `us-west-2`。停用 Gemini provider 與 runtime dependency，文件抽取預設 Bedrock；本機仍以 `BEDROCK_MODE=mock` 開發，不會呼叫 AWS。
- **安全界線：**主辦方對合成資料的許可不等於任意上傳皆為合成。A 的一般 HTTP upload 無法建立可信 provenance，AWS 模式仍採手動輸入。建議由 A 提供固定、版本控管的 synthetic fixtures，由 D 在 server-side 驗證 fixture 身分後，透過共用 Gateway 傳送；不可把 client 傳來的 `synthetic=true` 當可信標記。
- **影響範圍：**A `documents/extractor.py`、文件匯入 tests、Compose provider default、`.env.example`、README、A 任務、AWS 設定與進度。模型 ID、新 `hackathon` profile 身分及可用性尚未驗證。舊的 Gemini live test 與 Nova Lite quota 記錄保留為歷史，不代表目前 Sandbox 狀態。
- **待審查／驗收：**D 審查 Gateway multimodal/fixture provenance 改動及單一程序排程；A/D 以合成 fixture 驗證 JSON、錯誤與手動 fallback。取得新 profile 後，先驗證 caller identity、Region、模型權限與配額，再由 D 協調一次受控推論；目前沒有 AWS 呼叫。

### D H2 資料接線（唯讀）

D 讀 A 的已確認款項與文件來源、B 的選定方案及資金版本、C 當前同幣別換匯計畫的 ID 和 revision。草稿使用伺服器重新取得的 H1 報價、Decimal 應繳淨額及 B 的新增台幣需求。收款帳號只用來比對是否變更，快照保留雜湊而非帳號明文。仍需換匯時要求符合目前款項版本的 C 計畫；已分配足額外幣時可無計畫。使用既有 A/B/C 服務，未變更公開 API、共用 schema、既有 fixtures 或計價規則。持久化階段仍須審查與驗證 A/B/C 跨寫入一致性。

### D H2 PostgreSQL 儲存原型（待審查）

以 D 模組獨立 metadata 驗證草稿與確認紀錄，不接入共用 Alembic 或 API。確認交易使用使用者範圍的 PostgreSQL advisory lock，並以同草稿及同使用者冪等鍵的唯一約束作雙重保障。A/B/C 可在同一 session 的輸入接線會另行審查，其中 B 使用既有 `lock_funding_snapshot`。原型測試只在隔離 PostgreSQL 建表，涵蓋併發重送、鍵衝突、使用者隔離及保存後交易回滾。

### D H2 交易內接線

建立草稿時使用 B 的唯讀資金快照；確認時在 D 使用者鎖取得後呼叫 `lock_funding_snapshot`，於同一 PostgreSQL session 重算 A/B/C 快照、驗證並寫入模擬確認紀錄。沿用 B 已審查的資金鎖介面。A 的款項與收款資料、B 選定方案及 C 的計畫仍比對版本和內容；這些資料的跨寫入鎖定仍待 owner 確認。共用 migration 與 HTTP／前端接線仍待審查。

### D H2 HTTP 接線（測試路由）

實作 API.md 既有建立／確認路徑，只在測試 app 掛載。身分沿用 D 的 session，請求不接收使用者 ID 或自行輸入的金額。回應只提供檢視所需的草稿欄位，省略帳號與其雜湊；確認結果以草稿 ID 識別。測試路由一律要求額外核對，正式首筆／高額政策仍待確認。過期、版本變更與冪等衝突回 409，未連結回 403，未知草稿回 404。正式啟用待共用遷移及跨組一致性審查。

### B 合併 D H2 後調整的測試（2026-12-02，請 D 確認）

B 把 `origin/Annie` 合進 `peggy` 後，`tests/integration/test_huanan_draft_inputs.py` 有一項失敗，原因是 B 已有的兩個行為：

- B 新增／修改帳戶後會呼叫 C 重規劃（funding_changed），所以 fixture 建帳戶時就會存一份換匯計畫。
- B 會在資金變動後重新驗證已選方案（`refresh_selections`）。同一方案仍可用時，會更新快照的 funding_revision，所以新增帳戶後選擇不會過期。

B 只改了測試，D 的程式沒動：

- fixture 建完帳戶後刪掉計畫，讓測試從「沒有換匯計畫」開始。
- `STALE_SELECTION` 改成在「資金版本變了但選擇快照還沒更新」時觸發（直接 `_bump`），另外加一段驗證新增帳戶後選擇仍有效、只缺計畫。

如果 D 希望資金一變就要求重選，請在這裡提出。

## 2026-12-01｜A 合成文件 fixture 與 provenance 清單（待 D 審查）
- **提案：**新增 `fixtures/documents/manifest.json`、`synthetic/*.pdf`（6 份虛構 PDF）與 `expected/*.json`（預期抽取結果）。D 在 server-side 以收到檔案的 SHA-256 比對 manifest（自 repo 載入，非來自 request），相符才可經共用 Gateway 送 AWS；不相符維持手動輸入。不信任 client 傳入的任何 synthetic 旗標。
- **影響範圍：**只新增 `fixtures/documents/` 與 `tests/unit/test_document_fixtures.py`。不改 API、schema、migration 或金融公式。D 需新增 hash 比對與 Gateway multimodal 路徑；C 不受影響。
- **驗收案例：**學費 16830−500−2000=14330（獎學金前 16330）；含於住宿費的保險不得另立款項；收入不當抵扣；只有估算且無期限者不建立款項；文件內的注入指令不得執行；跨檔的補助通知進 `excluded` 供使用者確認時連結。比對規則見 `fixtures/documents/README.md`。
- **驗證：**`python -m pytest tests/unit/test_document_fixtures.py` 19 passed（hash、可重現、schema、證據原文與驗收數字）。未呼叫 AWS。
- **補充（2026-12-01）：兩組 fixture 並存。**`a_edge_cases` 是 A 的 6 份邊界案例；`b_student_exchange` 是 B 製作的 01–06（`sample_set/`，從 `origin/backup-before-replace` @ `dc92d07` 原樣複製，位元組未修改）。（2026-12-02 更新：B 已在下方「B 書面確認」書面同意，下句保留為當時紀錄）B 口頭同意使用（由 A 轉述），**請 B 在此補一行書面確認**。兩組都列在同一份 manifest，D 只需比對 SHA-256，不必區分來源。01–06 全部確認後總額 USD 22,430、5 筆（學費 16,330 加補助 2,000 後為 14,330），離線驗收見 `tests/integration/test_sample_set_acceptance.py`。
- **Gateway 現況（給 D）：**`AwsBedrockProvider.invoke` 只允許 `{"text": ...}` 區塊，PDF／圖片位元組會被「uploads are disabled」拒絕。要讓 A 的文件抽取走 AWS，需要 D 加入窄範圍的例外：只有當 server-side 以 manifest 的 SHA-256 認出檔案時才放行 `document`／`image` 區塊，並確認 `read_timeout=10` 秒對含文件的請求是否足夠。不要用 client 可設定的 `synthetic` 旗標當依據。在這之前，A 用 `fixtures/documents/check_extraction.py` 只送 A 組合成文件的**文字**，驗證 prompt 與 JSON 輸出，預設乾跑，不會呼叫模型。
- **注意（換行）：**PDF 的 SHA-256 會被 Windows `core.autocrlf=true` 的換行轉換破壞，已加 `fixtures/documents/.gitattributes` 標成二進位；D 若在 CI 或新環境驗證 hash 失敗，先檢查這點。
- **待 D：**審查 manifest 比對方式、Gateway multimodal 與單一程序排程；之後由 D 協調一次受控推論，再用 `expected/` 驗證。
- **B 書面確認（2026-12-02）：**`fixtures/documents/sample_set/` 的 01–06 是 B 製作的完全虛構文件，同意 A 與全隊在本專案使用（含測試與 demo），不需再轉述。

## 2026-12-01｜A→C 文件確認後重規劃（A 採 B 的做法，待 C 確認，尚未實作）
- **背景：**A 確認文件會寫入款項並建立 outbox 事件（`event_id`，狀態 pending）。C 的 `process_pending_documents`／`POST /agent/replan/pending` 可消費該事件，後端整合已由 `tests/integration/test_fx_agent_api.py` 驗證。目前只有 C 的智慧換匯頁（`FxPage.tsx`）開啟時才會處理 pending 事件；使用者確認文件後若不進該頁，AI 通知不會更新。
- **決定（A）：照 B 在「B 串接 C」那一節的做法。** 確認交易 commit 後，A 呼叫 C 公開的 `agent.orchestrator.replan`，送出 `{event_id: 確認回傳的 event_id, type: "document_confirmed", expected_revision: 確認後的使用者 revision}`。`event_id` 為空（相同來源已存在、沒有新建款項）時不送。
- **觸發條件：**確認後款項、抵扣或收入有變動即觸發，不限支出增加；補助使金額減少（16,330 → 14,330）同樣要重規劃。觸發點在確認成功之後，不在辨識完成時，因為辨識結果仍是 `pending_review`，依產品規則不得影響金額、資金與換匯計算。
- **契約（只新增欄位，相容既有前端）：**
  - `POST /documents/{extraction_id}/confirm` 回應 data 新增 `plan_update`，值同 B：`updated`、`failed`、`skipped`。
  - 重規劃失敗不回滾已確認的文件；事件仍為 pending，可由 `/agent/replan/pending` 或換匯頁重試。
  - 前端 `DocumentImport.tsx` 依 `plan_update` 顯示「已重新規劃」或「稍後會再試」，並連到 AI 通知頁。
- **影響範圍：**A `documents` 的 confirm router／service（呼叫 C 公開的 `replan`）、`DocumentImport.tsx`、對應測試。C 的 `replan` 請求與回應格式不變。文件確認也會讓 `/agent/replan` 多一個呼叫來源，與 B 的 `funding_changed` 並存。
- **請 C 確認：**① A 可在確認 commit 後同步呼叫 `replan`（與 B 相同）。② 文件確認與 B 的帳戶變更短時間內連續發生時是否需要合併（B 也提了同一問題）。③ 重規劃後若學費淨額或待換外幣沒有變化，是否仍要產生通知（A 傾向只在 `changed_fields` 非空時產生）。④ 不傳 `risk_profile` 時採預設值是否可接受。
- **A 備註（意見紀錄，不阻擋實作）：**
  1. A 原本傾向 outbox 非同步：確認先落地，前端再呼叫 `/agent/replan/pending`。理由是同步呼叫會讓確認回應變慢，重規劃失敗或逾時時使用者要等；且 A 後端會直接呼叫 C 的 service。
  2. 為了與 B 的設計一致，A 先採同步。跨模組只呼叫對方公開的 service，符合 AGENTS.md。
  3. 若之後確認回應延遲或失敗率偏高，可改回前端呼叫 `/agent/replan/pending`（不需改 C 的契約），屆時再回頭審查。
  4. 原構想的「確認前影響預覽」（確認頁顯示確認後淨額）是 A 自己提出的選配項目，不在任何任務清單，暫不做。
- **驗收案例：**確認含補助的文件後，不開換匯頁即可在 AI 通知頁看到學費淨額 USD 16,330 → 14,330 的舊值與新值；補助使金額減少與費用使金額增加都會觸發；重複確認同一文件（`event_id` 為空）回 `skipped`；重規劃失敗時確認仍成功、回 `failed` 且事件可重試；跨使用者不互相影響。
- **狀態：**~~A 已決定採 B 的做法；等 C 確認後實作，尚未修改程式。~~ A 已實作（2026-12-03），見本節末「A 實作結果」。
- **C 審查結果（2026-12-03）：同意，A 可以實作。**① 可在確認 commit 後同步呼叫 `replan`。② 不合併。③ 同意 A 的傾向：`changed_fields` 為空時，C 不產生主通知（第一次規劃除外），計畫仍會存下。④ 不傳 `risk_profile` 時沿用使用者上一次的風險偏好，第一次才用「平衡」。C 端已實作，詳見「C 回覆：重規劃事件與換匯分工」。
- **A 實作結果（2026-12-03，`document_confirmed` 與 `obligation_edited` 一起做）：**
  - 共用 helper 放在 A 的 `backend/app/modules/payments/planning.py`，寫法照 B 的 `funding.service._replan`：沒有待付款項回 `skipped`（`NO_OPEN_OBLIGATIONS`）；呼叫 C 的 `replan` 例外時 `session.rollback()` 並回 `failed`＋`error_code`，A 已 commit 的資料不受影響。
  - `POST /documents/{id}/confirm`：`event_id` 為空回 `skipped`（`NO_CHANGES`）；事件已不在 pending（重複確認同一份、C 已處理過）回 `skipped`（`ALREADY_PROCESSED`），不再送一次；否則送 `document_confirmed`，`event_id` 用 outbox 的事件 ID，所以 C 的 `_mark_document_event` 會把事件標成已處理。失敗時事件仍是 pending，再按一次確認或到換匯頁都會重試。與上面驗收案例的差異：重複確認回的是 `ALREADY_PROCESSED` 而不是 `event_id` 為空，因為 A 的確認是冪等的，重複確認會回同一個 `event_id`。
  - `PATCH /obligations/{id}`：款項 `revision` 有遞增才送 `obligation_edited`（新 UUID），否則回 `skipped`（`NO_CHANGES`）。回應 `data` 是款項加 `plan_update`。
  - 前端：確認文件與編輯款項後，`updated` 顯示「已重新規劃，變動到 AI 通知查看」，`failed` 顯示「資料已儲存，請到 AI 通知頁重新規劃」，`skipped` 不顯示。
  - 測試（A 的 `tests/integration/test_document_payment.py`）：確認後跑一次重規劃且 outbox 清空；重複確認回 `ALREADY_PROCESSED`；重規劃失敗時款項仍在、事件仍 pending、再確認一次會成功；編輯沒變不送、有變送 `obligation_edited`；編輯後重規劃失敗，修改仍保留。原本檢查 outbox pending 的測試改為關掉自動重規劃（monkeypatch A 自己的 router）。
  - **影響 C 的測試（A 已修改，2026-12-03，待 C 事後審查）：**`tests/integration/test_fx_agent_api.py` 有 4 個測試先確認文件，再自己用同一個 `event_id` 呼叫 `/agent/replan`，並預期第一次執行（`deduplicated` 為 False、或用替換過的 reasoner 執行）。現在確認時已經跑過一次，所以這 4 個失敗：`test_document_award_and_fx_change_end_to_end`、`test_failed_run_is_recorded_and_retryable`、`test_gateway_agent_explanation_is_grounded`、`test_gateway_agent_invented_numbers_or_failure_fall_back`。A 已做的最小修改（A 的使用者同意先改，C 可事後調整或還原）：在 C 的 `env` fixture 用 monkeypatch 把 `app.modules.documents.router.replan_after_document_confirmed` 換成回 `skipped`，C 的測試繼續自己驅動重規劃，斷言不用改。另外建議 C 加一個測試驗證自動重規劃後 AI 通知直接有資料（A 的測試只驗證 AgentRun 與 outbox）。

## 2026-12-01｜A 回覆 D：H2 收款資料來源（A 已決定，2026-12-02 依 D 的實作修訂）
- **回覆：**A 只提供使用者已確認的收款資料。`PaymentObligation` 只在使用者按下確認後才建立，所以 `get_obligations(user_id, session)` 回傳的每筆款項都已確認；未確認的草稿不會出現在這個 service。沿用 D 在 `huanan/draft_inputs.py` 已使用的讀法，不新增 API、schema 或 migration。
- **欄位（對齊 D 的 `load_draft_inputs`）：**`recipient_details` 只會有 `recipient_name`（收款人名稱）、`recipient_bank_code`（收款銀行代碼；跨境電匯即 SWIFT/BIC）、`account_number`（收款帳號）這三個鍵，值為字串，沒有寫就不出現該鍵。另外 D 會用到的 `reference_no` 與 `source_document_ids` 也由 `get_obligations` 回傳。
- **來源：**有兩條路徑。(1) 文件寫明收款資料時，由抽取帶入（A 的 prompt 要求照原文抄寫，抽取層只保留這三個鍵，見「A 文件抽取層」一節），使用者在確認頁看得到並可修改。(2) 文件沒寫時不推測，確認頁顯示三個欄位與參考編號，由使用者手動輸入。兩條路徑都要等使用者按確認才寫入。
- **修正先前說法：**原本寫「不附來源證據」不精確。D 實際要求 `source_document_ids` 非空，這個 A 有提供：從上傳文件確認的款項會帶文件 id。**只用手動表單、沒有上傳文件的款項，`source_document_ids` 為空，會被 D 的 `RECIPIENT_UNVERIFIED` 拒絕**，A 認為這符合「必須有文件來源」的設計，不另外處理。另外 `get_obligations` 其實一直有回傳 `source_evidence`（頁碼與原文），D 需要稽核時可直接讀，A 不保證每筆都有內容。
- **鎖定（回覆 D 的 H2 儲存提案「A/B/C 需確認變更偵測與鎖定策略」）：**比照 B 的 `lock_funding_snapshot`，A 新增 `payments.service.lock_obligation(session, user_id, obligation_id)`：以 `SELECT … FOR UPDATE` 鎖住該款項的列，回傳與 `get_obligations` 單筆相同格式的 dict（含 `revision`），款項不存在或屬於別人時回 `None`。A 的 `update_obligation_status` 也改為先鎖同一列再檢查 revision，所以 D 持鎖到 commit 前，A 的狀態變更會等待，之後以 `STALE_REVISION` 拒絕過期請求。**變更偵測**：款項的 `revision` 在狀態變更與文件確認更新時遞增；D 建草稿時記錄 `obligation["revision"]`（D 已記錄於 `RemittanceSnapshot.obligation_revision`），確認時用 `lock_obligation` 讀取並比對。
- **限制：**SQLite 會忽略 `FOR UPDATE`，所以 A 的測試只驗證回傳內容與使用者隔離，**鎖定行為本身未在 PostgreSQL 驗證**（B 曾用 Docker PostgreSQL 驗過自己的鎖）。目前抵扣（deduction）的新增不會遞增款項的 `revision`，但會改變 `net_amount`；D 若要偵測這種變化，請比對 `net_amount`（D 的 `load_draft_inputs` 已用 `net_amount` 當金額，建議確認時一併比對）。
- **待 D 決定：**H2 模擬匯款確認後，是否要把 A 的款項狀態改成 `sent`。若要，請透過 `update_obligation_status` 並在同一交易內進行；這會影響 F8 的「匯出不代表收款」。
- **驗證：**`tests/integration/test_document_payment.py::test_lock_obligation_returns_the_users_row_and_hides_others`；收款鍵的清理規則測試在 `tests/unit/test_document_extractor.py`；合成文件 `fixtures/documents/synthetic/07_wire_instructions.pdf` 與 `expected/07_wire_instructions.json`。後端全套 259 passed、6 skipped。
- **狀態：**待 D 確認。
- **A 回覆 D.md「A｜款項、收款資料與抵扣」（2026-12-03，A 已實作）：**
  - **F8 狀態：同意 D 的建議。**H2 確認只寫 D 的模擬紀錄，A 的款項狀態維持原值，不自動改成 `sent`，等 H3 再定同步規則。理由：H2 是模擬交易，F8 的狀態由使用者手動更新，且「匯出不代表收款」。附帶影響：款項狀態不是 `sent`，所以 A 的編輯 API 不會以 `OBLIGATION_LOCKED` 擋下 H2 確認後的修改；修改會遞增款項 `revision`，D 的 H3 依淨額與參考編號比對會標成 `needs_review`。A 認為 P0 可接受。
  - **鎖：A 的寫入都已在同一把列鎖下（`lock_obligation` 的 `SELECT … FOR UPDATE`）。**
    - 收款欄位：唯一的寫入路徑是編輯 API（`update_obligation`，先前已鎖）與文件確認（見下）。
    - 文件確認（`documents/service.py` `confirm_extraction`）：讀取既有款項時改用 `FOR UPDATE`（以 `source_key` 找到要更新的款項，以及抵扣要掛的款項），鎖到確認交易 commit 為止。新建的款項不需要鎖。
    - 抵扣：新增或修改抵扣時，會鎖住它所屬的款項，並把該款項的 `revision` 加 1（同一次確認只加一次；款項已因欄位變更遞增，或是剛建立的，就不再加）。之前抵扣變更只改 `net_amount` 不改 `revision`，現在款項版本也涵蓋淨額，上方「限制」那一段的情況已修正。
    - 狀態變更（`update_obligation_status`）先前已鎖。
  - **查證（PostgreSQL 16，Docker）：**新增 `tests/integration/test_document_payment_postgres.py`（設 `EDUPAY_H2_TEST_DATABASE_URL` 才執行，與 D 的 H2 測試同一個變數）。另一個 session 以 `lock_obligation` 持鎖時，A 的確認在 `lock_timeout` 內拿不到鎖而失敗；放開後同一個確認成功，淨額與 `revision` 正確。兩種情境：①新增抵扣到既有款項；②重新確認同一份帳單，把原本待核准的獎學金改為確認（只改抵扣列）。用修改前的 `service.py` 跑同一組測試：②沒有等待（`DID NOT RAISE`）；①會等待（新增抵扣的外鍵會對款項列加 `FOR KEY SHARE`，與 `FOR UPDATE` 衝突），但 `revision` 沒有遞增。所以修改前真正的漏洞是②。SQLite 測試另加 `test_new_deduction_on_existing_obligation_bumps_its_revision_once`。
  - **請 D：**H2 確認時用 `lock_obligation(session, user.id, obligation_id)` 讀款項，取代 `load_draft_inputs` 在 `lock_funding=True` 時的 `get_obligations`。不改的話，D 讀完款項到 commit 之間，A 的確認仍可能寫入。鎖的順序：D 先拿使用者 advisory lock 與 B 的資金鎖，再鎖款項；A 只鎖款項與 `UserRevision`，不碰資金鎖，所以不會互相等成死結。
  - **已知限制：**同一使用者同時確認兩份文件，且兩份以相反順序碰到同兩筆既有款項時，PostgreSQL 會偵測到死結並讓其中一個確認失敗，使用者重按即可。A 認為 demo 不會遇到，不另外排序。

## 2026-12-02｜A 文件抽取層：模型輸出的清理規則（A 實作，請 D 審查）
- **背景：**以 Haiku 4.5（us-west-2，經 D 的共用 Gateway）實測 A 的合成文件文字，發現模型輸出會直接影響正式匯入流程：用 ```` ```json ```` 程式碼框包住 JSON、`allowed_methods` 回傳空陣列導致整份草稿被 schema 拒絕、多份文件都沿用範例 UUID、把抵扣標成 confirmed、把補助建成收入。模型輸出視為不可信，所以規則寫在程式裡，不靠 prompt。
- **規則（`backend/app/modules/documents/extractor.py`）：**
  1. 解析 JSON 時，依序嘗試原文、去掉 markdown 程式碼框、取最外層 `{ … }`；結果必須是 JSON 物件，且仍要通過 `ImportDraft` 驗證。
  2. `allowed_methods` 為空陣列視為「文件未載明」，等同省略，套用 schema 預設。2026-12-02 補充：文字寫法先正規化為 B 的四個代碼，對不上的丟掉，見「A 修正：款項的付款方式只存 B 認得的代碼」。
  3. 不採用模型給的 `id`：款項、抵扣、收入都由伺服器發新 UUID，抵扣的 `obligation_id` 依對照表重新連結。多檔合併時不再撞 id。
  4. 模型輸出的抵扣與收入一律強制為 `pending_review`。只有使用者能確認。
  5. 找不到對應款項（連結指向文件內不存在的款項，或沒有連結）的抵扣，移到 `excluded`，附原因、金額、幣別、條件與原文證據，由使用者在確認頁連結。
  6. prompt 補充：抵扣帳單的補助、獎學金、訂金是抵扣不是收入；有條件或未核准的金額不建立抵扣；未載明付款方式時省略 `allowed_methods`。
  10. 訂金不是自己的抵扣（2026-12-03 新增）：實測 01_admission_letter 時，模型把「訂金之後會抵學費」建成掛在訂金本身的 500 抵扣，使用者勾選確認後訂金淨額變成 0，而學費（03）也正確扣了 500，造成重複扣抵。prompt 補上：之後會抵其他帳單的訂金或付款不是它自己的抵扣，不可連到它所屬的款項；要抵的帳單不在文件內時放 `excluded`。只改 prompt，**尚未用 AWS 重新驗證**；`expected/sample_01` 本就沒有這筆抵扣，實測比對可抓到同類錯誤。
  9. 使用者看得到的文字（2026-12-03 新增）：prompt 要求 `reason` 與 `condition` 用繁體中文撰寫，名稱、金額、日期與證據原文照文件保留。實測 04_insurance_notice 時理由是英文。這只改 prompt，**尚未用 AWS 重新驗證**。同次實測模型還把已含在學費帳單內的 SHIP 保險費 1,450 建成新款項（違反既有 prompt 規則）；確認頁因此新增「移除此款項」，讓使用者能手動排除。
  8. 文件來源（2026-12-03 新增）：模型寫的 `source_document_ids`、`source_document_id` 與證據的 `document_id` 一律移除，由伺服器依實際上傳的檔案填入。實測 02_housing_contract 時，模型把附件名稱「uploaded_document」抄進這些欄位，整份草稿因不是 UUID 而驗證失敗；而且 `_draft_with_sources` 只在欄位空白時才填入，所以模型若編出格式正確的假 UUID，會被存成錯誤來源。證據原文與頁碼保留。
  11. 已套用的折扣不是抵扣（2026-12-03 新增）：文件說已套用或已包含在金額內的折扣、減免，不建立抵扣。實測 13 號時模型把「USD 40 早鳥折扣已套用」建成 40 的抵扣，使用者確認後會少付 40。
  12. 一個日期一筆（2026-12-03 新增，A 決定）：同一份文件中，付給同一收款方、截止日相同的費用合為一筆款項（金額相加）；截止日不同就分開。收入同理：不同日期或不同條件的分期是多筆收入，不可加總。只有文件寫明且相同的日期才合併；抵扣若針對其中一項，連到合併後的款項。理由：後續資金與換匯計算以日期為單位，同一天付出或收到的錢就是一筆。實測 16 號時模型把兩期津貼合成 2,400、日期取第二期，第一期 9-15 的 1,200 消失。`a_demo` 預期因此改為 11 號 2 筆（訂金 400；尾款 1,800＋教材 150＝1,950）、13 號 1 筆（445），全組 6 筆款項、6 個截止日，總額 3,985 不變。
  13. `excluded` 的 `reason` 也要用繁體中文（2026-12-03 補強第 9 條）：實測 12、15 號時理由是英文。
  14. 只有帳單建立款項（2026-12-03 新增）：只為「這份文件要求付款」的費用建立款項。文件說已列在別張帳單或帳戶上、不需另外付款，或只是提到別張帳單的餘額（例如「你更新後的學費餘額是…」），都不建立款項，放進 `excluded`；對這種費用的減免（補助、保險豁免）也放 `excluded`，因為它要減的帳單不在這份文件。針對 B 的 04（保險通知被建成 1,450 款項，又把豁免建成 1,450 抵扣）與 06（補助通知自建 16,830 的學費款項，會和 03 重複）。
  15. 付款時程表裡的押金是其中一期（2026-12-03 新增）：各期加總等於總額的付款表，每一期都是一筆款項；表裡「計入總額」的押金也是其中一期，其他各期已經扣掉它，不可再建成抵扣。針對 B 的 02（把 300 押金建成第一期的抵扣，確認後會重複扣）。
  16. 文件寫出「扣除後應繳」時用應繳金額（2026-12-03 新增）：文件寫明扣掉某筆抵用後的應繳金額（例如「扣除訂金後應繳」），`gross_amount` 用那個應繳金額，該抵用放 `excluded` 視為已套用，不建抵扣。針對 B 的 03（模型抽成 16,830 加 500 抵扣；預期是 16,330、訂金放 `excluded`，與 B 的 answer key 一致）。
  - **預期檔修正（2026-12-03）：**`expected/sample_02_housing_contract.json` 補上收款資料。對照 B 在 `origin/backup-before-replace` 的原始檔 `data/mock_docs/src/02_housing_contract.typ`，付款方式段落寫有 Beneficiary「Calloway Ridge University — Residential Life」、Account No.「0000-4417-2093」、SWIFT「CSFBUS00」，模型照抄正確，是 A 寫預期檔時漏了。三期住宿款都帶這三個鍵；單元測試的「文件有寫收款資料」清單加入 02。
  17. 會把整筆款項扣到 0 的抵扣不採用（2026-12-03 新增，程式規則，不靠 prompt）：抵扣連到同文件的款項、且金額大於或等於該款項時，移到 `excluded`（中文原因：可能是把這筆付款本身當成了抵扣，若確實要抵扣請在確認頁手動連結）。針對 B 的 01：第 10 條 prompt 規則已禁止，模型仍會把「之後會抵學費的 500 訂金」連到訂金自己。部分抵扣（小於款項金額）照常保留。同時把「帳單不在這份文件」的原因改成中文。
  - 第 14、16 條的 prompt 另加具體說明：補助／獎學金通知不是帳單，即使寫了剩餘餘額；「扣除後應繳」附一個與測試資料無關的數字範例（10,000、1,000、9,000）。
  - **AWS PDF 重跑（2026-12-03，同一時段）：**
    - 加第 14–16 條後：B 3/6（02、04、05 通過）；`a_demo` 6/6。01 這次又把訂金連到自己（前一輪通過，模型每次不穩定），因此加了第 17 條。
    - 加第 17 條與具體說明後：**B 4/6**（01、02、04、05 通過）；**`a_demo` 6/6**，11 號同文件內的 500 補助仍正確連到 09-01 那筆。
    - **仍失敗、不再用 prompt 追：**03 用了扣除後的 16,330，卻同時建 500 抵扣（待確認；使用者若勾選確認會重複扣到 15,830）；06 仍從補助通知建一筆 14,330 學費（會和 03 重複，使用者需在確認頁按「移除此款項」）。三版 prompt 都改不過來，判斷是 Haiku 4.5 的限制。可行的後續：換較強的模型（需 D 與全隊同意、確認配額），或在確認頁加提醒；demo 若只用 `a_demo` 不受影響。
    - 本節今天共 42 次推論，全為合成文件，每次測完回到 Mock。
  - **AWS PDF 實測（2026-12-03，Haiku 4.5，us-west-2，經網頁同一支 import API 上傳 PDF，一次一份）：**
    - `a_demo` 11–16：加第 11–13 條前 4/6 通過（13、16 失敗）；加入後 **6/6 通過**，並人工核對日期、抵扣連結（500 連到 09-01 那筆）、16 號兩期日期與條件、`excluded` 原因為中文。
    - B 的 01–06（同一時段、同一版程式）：新 prompt **2/6 通過**（01、05）；換回 HEAD 的舊 prompt 對照為 **0/6**（舊版另把 05 兩期獎學金合成 150,000、02 三期住宿合成 7,600、01 憑空多出一筆 25,830）。所以第 11–13 條沒有造成退步。
    - B 組仍失敗的情形（新舊 prompt 都有；2026-12-03 以第 14–16 條與 02 預期檔修正處理，待 AWS 重跑）：02 把「押金已計入總費用」的 300 建成抵扣；03 以 16,830 加 500 抵扣表示（淨額同為 16,330，但預期是 16,330 且訂金放 `excluded`）；04 把保險 1,450 另建款項，並把豁免建成 1,450 抵扣；06 在補助通知裡自建一筆學費款項（會和 03 的學費重複）。另外 02 文件寫有受款人、SWIFT、帳號，模型照抄，但 `expected/sample_02` 沒有收款資料，預期檔可能要補，需對照原文確認。
    - 每份只跑一次，模型輸出每次可能不同。共 18 次推論，全為合成文件。
  7. 收款資料（2026-12-02 新增）：prompt 要求文件寫明收款人、銀行代碼（SWIFT/BIC）、帳號時照原文抄寫，沒寫就省略，不推測、不補齊、不改格式。抽取層只保留 D 的 H2 讀取的三個鍵 `recipient_name`、`recipient_bank_code`、`account_number`，去除前後空白，丟棄其他鍵與非字串值；一個都沒有時整個 `recipient_details` 省略，由使用者在確認頁手動輸入。
- **決定（A）：**文件寫「Potential award … subject to approval」這類尚未核准、尚未確定要支出的金額，放 `excluded`，不是抵扣。使用者核准後可在確認頁連結，淨額 16,330 → 14,330。
- **影響範圍：**只有 A 的 `documents/extractor.py`；不改 API、schema、migration、金融公式或 Gateway。對 D：Gateway 不需因此改動，但請審查規則 3 與 5 是否與 H2 取用收款資料的假設一致（H2 只讀已確認款項，不受影響）。
- **驗證：**`tests/unit/test_document_extractor.py` 新增清理規則測試；後端全套 204 passed。實測 A 組 6 份合成文件文字（累計約 14 次請求抵達模型），6 份都曾通過 `fixtures/documents/check_extraction.py` 的比對，但不是同一版程式整批跑出的結果，最終版整批重跑尚未做。
- **未驗證：**PDF／圖片位元組（Gateway 目前拒絕非文字區塊）、B 的 01–06、模型輸出的穩定度（每份只跑過一次）。
- **狀態：**A 已實作，待 D 審查。

## 2026-12-02｜A 提案：demo 上傳限制是否放寬（待 D 與全隊討論）
- **問題：**一般文件服務會解析使用者上傳的任何文件，但目前設計只有 SHA-256 對得上 `fixtures/documents/manifest.json` 的合成文件能送 Bedrock，其他上傳一律改走人工輸入。demo 時若評審或成員上傳 manifest 以外的檔案，畫面會顯示「請手動輸入」，看起來像功能故障。
- **限制的來源：**這是比賽的資料規則，不是產品設計。`AWS_CONSTRAINTS.md` 規定競賽版只使用完全虛構的合成資料，禁止真實學生文件、銀行帳戶或實際付款資料進 AWS，且「Gateway 不得把 client 傳來的 `synthetic` 標記當可信來源」。主辦方允許合成財務文件，但伺服器無法分辨任意上傳是否為合成，所以採白名單。
- **選項：**
  1. **維持白名單（目前做法）**：最安全，完全符合現有規則。demo 只上傳 manifest 內的檔案；其他檔案走人工輸入，並在畫面與口頭說明原因。
  2. **demo 環境限定上傳者**：demo 用的部署只讓團隊成員操作，口頭承諾只上傳合成文件，伺服器放行任何上傳。風險是有人誤傳真實文件時無法攔下；也和「不信任 client 標記」的規則衝突，需要全隊同意並修改 `AWS_CONSTRAINTS.md`。
  3. **請主辦方確認範圍**：詢問主辦方 demo 現場能否送「團隊另製的合成文件」或評審提供的範例檔。主辦方若同意，仍要決定伺服器如何確認來源；若不同意，回到選項一。
- **A 的建議：**採選項一，並在 demo 說明「競賽版為遵守主辦方資料規則，只把驗證過的合成文件送給模型；正式版在取得使用者同意與資料保護機制後，可解析任意文件」。若團隊希望現場能多傳幾份，先擴充 manifest 內的合成文件，不放寬伺服器檢查。
- **正式產品的做法（說明用，不在比賽範圍）：**任何上傳都解析，另外提供使用者同意、雲端資料處理協議與資料地區、加密與保存期限、刪除機制，以及只讓必要欄位進入模型的個資處理。
- **影響範圍：**選項一不需改程式。選項二、三會影響 D 的 Gateway provenance 檢查、`AWS_CONSTRAINTS.md`、`AWS_SETUP.md` 與 A 的 `documents/extractor.py`。
- **狀態：**待 D 與全隊討論；選項三需要有人詢問主辦方。決定前不改程式。

## 2026-12-02｜A 新增：編輯已確認的款項（A 實作，待 B、C、D 審查）
- **原因：**確認後若發現打錯（金額、截止日、收款資料），原本只能改狀態；同一份文件重傳又會被去重，使用者無法修正。`docs/tasks/A.md` 的 P0 第 4 項本來就要求款項 CRUD。
- **新增端點（只新增，不改既有端點）：**`PATCH /api/v1/obligations/{id}`，body 為 `expected_revision` 加上要改的欄位（部分更新，省略的欄位不變），成功回 `{data: obligation, revision}`，格式與 `GET /obligations` 單筆相同。
  - 可改：`name`、`payee`、`gross_amount`（十進位字串、大於 0）、`due_date`、`allowed_methods`（至少一個）、`reference_no`、`recipient_details`（只接受 `recipient_name`、`recipient_bank_code`、`account_number`，空字串視為移除）。
  - 不可改：`currency`（會讓抵扣、換匯計畫與付款方案全部失準；打錯請重新匯入），以及 `status`（用既有的 `/status` 端點）。帶這些欄位回 422。
  - 錯誤：版本不符 409 `STALE_REVISION`；狀態為 `sent` 或 `received` 時 409 `OBLIGATION_LOCKED`；不存在或屬於別人 404；格式錯誤 422 `VALIDATION_ERROR`。
  - 沒有實際變更時不遞增版本，回傳目前資料。
- **版本與連動（給 B、C、D）：**有變更時，款項的 `revision` 與使用者的 `UserRevision` 都 +1，在同一個交易內以 `SELECT … FOR UPDATE` 鎖住款項列與使用者版本列。
  - **B：**選定付款方案的 `plan_revision` 會和目前版本不同，A 的最晚匯出日回到預設（電匯 5 個工作日），使用者需重新選方案。這是預期行為，因為原方案是依舊金額計算。B 是否要在款項編輯後自動重驗方案（類似 `refresh_selections`），請 B 決定。
  - **C：**（已過時，A 已於 2026-12-03 實作 `obligation_edited`，見「A→C 文件確認後重規劃」的「A 實作結果」）換匯計畫的版本會過期，但 **A 目前不建立重規劃事件**。原因：C 的 `process_pending_documents` 會把所有待處理事件都當作 `document_confirmed`，通知文字是「新文件已確認」，用在手動修正上不正確。請 C 決定要新增事件類型（例如 `obligation_edited`），或併入「A→C 文件確認後重規劃」一節的同步呼叫做法；決定前，使用者需在智慧換匯頁手動重新規劃。
  - **D：**H2 草稿記錄的 `obligation_revision` 會不同，D 現有的版本檢查會拒絕舊草稿；`lock_obligation` 與編輯使用同一把列鎖。
  - **C 審查結果（2026-12-03）：同意，新增事件類型 `obligation_edited`。**做法同「A→C 文件確認後重規劃」：A 在 PATCH 有實際變更並 commit 後同步呼叫 `agent.orchestrator.replan`，送 `{event_id: 新 UUID, type: "obligation_edited", expected_revision: 編輯後的使用者 revision}`。沒有變更（版本沒遞增）時不送。通知標題為「款項已修改，計畫已更新」。C 不需要 A 另建 outbox 事件。
- **刻意不動的部分：**`source_key`（去重用）、`source_document_ids`、`source_evidence` 都不變，所以重傳同一份文件仍不會多出一筆。**注意：**重傳同一份文件並再次按確認時，確認流程會用該次確認頁上的值覆蓋款項，包括先前的手動修正。這是使用者自己確認的動作，A 不另外阻擋。
- **前端：**繳費總覽每筆款項有「編輯」按鈕，已匯出或已收款時停用；表單提示幣別不能改，以及改金額或截止日後付款方案與換匯計畫需重新確認、文件原文僅供參考。
- **不在這次範圍：**刪除款項（2026-12-03 已另做，見「A 新增：刪除待繳款項」）；編輯抵扣與收入；記錄「已手動修改」的旗標（需要 migration）。
- **驗證：**`tests/integration/test_document_payment.py` 新增編輯成功與版本遞增、無變更不遞增、選定方案失效、11 種無效輸入、版本衝突、鎖定、404 與跨使用者隔離。後端全套 275 passed、6 skipped；前端 `tsc --noEmit` 通過；重建 Docker 後經前端代理實測編輯成功、過期版本 409、改幣別 422。未在 PostgreSQL 驗證鎖定行為，未在瀏覽器點擊操作。
- **狀態：**A 已實作於 `Tina`，待 B、C、D 審查。`docs/API.md` 已加入此端點並標示待審查。
- **B 審查（2026-12-02）：同意，B 不自動重驗。**款項改了金額或截止日，原方案的成本與可行性就是依舊資料算的，應讓使用者在付款比較頁看新結果再選；`refresh_selections` 本來就只在款項版本沒變時保留選擇，所以編輯後選擇失效是正確行為，B 不改程式。

## 2026-12-02｜A 修正：款項的付款方式只存 B 認得的代碼（A 實作，待 B 審查）
- **問題（實際發生）：**一筆從文件抽出的款項（Enrollment Deposit，12/01 以 Gemini 抽取）存成 `allowed_methods = ["international wire transfer", "credit card"]`。B 的付款比較只認 `wire`、`card`、`third_party`、`ach`，字串對不上，結果所有方案都顯示「收款方不接受電匯／信用卡」。原因是 prompt 沒有規定代碼，schema 也只要求「至少一個字串」。
- **代碼以 B 現有的四個為準：**`wire`（國際電匯、銀行轉帳）、`card`（信用卡、簽帳卡）、`third_party`（具名的第三方支付）、`ach`（ACH、電子支票）。來源是 B 的 `optimizer/costs.py`。B 新增方式時，A 的 `documents/schemas.py` 的 `PAYMENT_METHODS` 與前端勾選清單要一起改。
- **變更：**
  1. **schema（契約收緊）：**`ObligationDraft.allowed_methods` 與 `PATCH /obligations/{id}` 的 `allowed_methods` 只接受這四個代碼。確認或編輯時帶其他文字回 422（手動草稿為 `INVALID_MANUAL_DRAFT`，編輯為 `VALIDATION_ERROR`）。
  2. **抽取層正規化：**模型或文件的寫法對應到代碼，例如「international wire transfer」「bank transfer」「國際電匯」→ `wire`，「credit card」「Visa, Mastercard」「信用卡」→ `card`，「ACH / e-check」→ `ach`，「Flywire」→ `third_party`。對不上的值丟掉，不推測；全部丟光時視為未載明（預設 `wire`，使用者在確認頁可改）。輸出依固定順序、去重。prompt 也寫明只能用這四個代碼。
  3. **前端：**確認頁與繳費總覽的編輯表單都加了付款方式勾選，至少要選一個才能確認或儲存。繳費總覽遇到無法辨識的舊值，會顯示「付款方式無法辨識，付款比較會判定為不可行，請按編輯重新勾選」。
- **既有資料：**不寫 migration。舊的自由文字值仍可讀出，使用者用編輯修正即可；只要不重新勾選，B 仍會判定不可行。
- **影響範圍：**A 的 `documents/schemas.py`、`documents/extractor.py`、兩個前端頁面與測試。B 不需修改；B 的 `_allowed` 對空清單視為全部允許，A 不會存空清單。
- **驗證：**單元測試涵蓋 11 種寫法的對應、4 種無法辨識的寫法被丟掉、未正規化的文字被 schema 拒絕；整合測試涵蓋手動草稿帶自由文字回 422、編輯修正付款方式、編輯帶自由文字回 422。後端全套 294 passed、6 skipped；前端 `tsc --noEmit` 通過。重建 Docker 後經前端代理實測：自由文字回 422；以 `["wire","card"]` 建立的款項，付款比較有 5 個可行的電匯方案，信用卡只因測試帳號「尚未登錄信用卡」而不可行。未在瀏覽器點擊操作。
- **狀態：**A 已實作於 `Tina`，待 B 確認代碼清單。
- **B 審查（2026-12-02）：同意。**代碼清單就是 `wire`、`card`、`third_party`、`ach` 四個；B 之後新增方式會先在這裡通知 A。

## 2026-12-02｜A 提案：正式版文件上傳的去識別化設計（只記錄設計，不實作）
- **範圍：**這是正式產品的資料保護設計，P0 與 demo 不實作。比賽規則是只能使用完全虛構的資料（`AWS_CONSTRAINTS.md`），真實文件即使去識別化，仍來自真實資料，所以這份設計不改變 demo 做法。用途是回答「真實學生的資料怎麼保護」，以及作為正式版的實作依據。
- **衝突：**文件中的個資分兩類。抽取用不到的可以遮罩：學生姓名、學號、地址、email、電話。抽取正需要的不能直接遮：收款人名稱與收款帳號，H2 匯款草稿要用到。金額、日期、學校名稱不屬於個人資料，必須保留。
- **做法：**
  1. **取得文字**，全部在我們自己的後端伺服器上完成，不交給雲端服務：
     - 電子產生的 PDF（學校系統印出的帳單、B 的 01–06）本來就有文字層，直接用 PDF 函式庫取出，字完全精確，不需要 OCR。
     - 掃描檔或手機照片才用本機 OCR（例如 Tesseract；中文可評估 PaddleOCR，尚未實測）。信心值低的欄位標為需人工確認。
  2. **處理個資**：用 regex 與 PII 偵測找出個資。不需要的直接遮罩；需要抽取的（收款人、帳號）做**可還原的假名化**，換成 `[ACCT_1]` 這類代號，對照表只留在伺服器。
  3. **送出**：模型只收到處理過的文字，結果回來後由伺服器把代號換回真值。
  4. **確認**：使用者在確認頁看到真值，並照現有流程逐欄核對、確認後才寫入。
- **為什麼 OCR 要離線：**若用雲端 OCR（例如 Amazon Textract），原始文件在遮罩前就已離開我們的系統，去識別化就失去意義。「離線」指在我們自己的伺服器上處理；若威脅模型連我們的伺服器都不能看到原始個資，就要改在使用者裝置上處理，難度與成本高很多。
- **AWS 文件查證（Bedrock Guardrails 的 sensitive information filters 頁）：**
  - 只處理文字（「This filter evaluates text content only」），直接送 PDF 或圖片時遮不到其中的個資。
  - 遮罩會把值換成 `{NAME}`、`{EMAIL}` 這類類型標籤，沒有對照表、不可還原，所以不能用在收款帳號這類要抽出的欄位。
  - 內建銀行帳號類型是 `US_BANK_ACCOUNT_NUMBER`；台灣學號、身分證字號等格式需自訂 regex。
  - 可以當作伺服器端遮罩之外的第二道防線，但不能取代它。
  - 「Bedrock 不儲存、不用輸入資料訓練模型」這點 A 尚未在官方文件查證，未列為依據。
- **代價：**
  - **架構要改**：現在是把 PDF 原檔整份交給模型讀版面，改為「伺服器取文字 → 處理個資 → 只送文字」。D 的 Gateway 目前只接受文字區塊，所以這條路反而符合 Gateway 現有限制，不需開放 PDF；白名單比對仍需要。
  - **失去版面**：表格欄位對應（例如 03 號學費單哪個金額對應哪一列）在純文字裡比較難判斷，模型直接讀 PDF 會比較可靠。
  - **OCR 錯誤**：掃描檔的辨識錯誤會影響金額與日期，依靠確認頁人工核對與原文證據把關；低信心欄位強制人工確認。
- **替代方案：**不做去識別化，改以資料處理協議、限定資料地區、確認服務不用輸入資料訓練模型，並提供使用者同意與刪除機制。許多正式產品採此做法。要選哪一種，取決於團隊要防範的對象。
- **影響範圍：**正式版會影響 A 的 `documents/extractor.py`（新增文字取得、遮罩與假名化）、D 的 Gateway（改走文字路徑）、`docs/AWS_CONSTRAINTS.md` 與 `docs/AGENT_DESIGN.md`。目前沒有任何程式修改。
- **狀態：**設計紀錄，不實作。若團隊要寫進 `docs/AGENT_DESIGN.md` 作為正式版設計，需 D 同意。

## 2026-12-02｜A 修正 CI：API 映像檔加入 `fixtures/documents/`（A 修改 D 的共用檔案，待 D 確認）
- **問題：**`Tina` 的 CI 在 `make test` 失敗。CI 在 API 容器裡跑 pytest，`backend/Dockerfile` 只複製 `fixtures/demo.json`，A 的 `tests/unit/test_document_fixtures.py` 收集時讀不到 `/workspace/fixtures/documents/manifest.json`，整個測試階段中斷。A 先前只在本機 `.venv` 驗證，沒有用 CI 的指令跑，所以沒發現。
- **修改：**`backend/Dockerfile` 在複製 `demo.json` 的下一行加上 `COPY fixtures/documents/ /workspace/fixtures/documents/`。只新增一行，不改其他步驟。
- **為什麼放進 API 映像檔而不是讓測試略過：**略過會讓 CI 不再驗證 fixture 的 hash 與預期 JSON。之後 D 的 server-side provenance 比對也需要在 API 執行時讀到 `manifest.json`，所以這些檔案本來就要在映像檔裡。
- **大小與內容：**`fixtures/documents/` 約 517 KB，全為虛構合成文件（A 的 7 份與 B 的 01–06）與 JSON，沒有憑證或真實資料。`.dockerignore` 未排除此目錄。
- **驗證（與 CI 相同指令）：**`docker compose build api` 後，`docker compose run --rm --no-deps api python -m pytest` 301 passed、6 skipped；映像檔內 13 份文件的 SHA-256 與 manifest 全部一致；`docker compose run --rm --no-deps web npm run build` 成功。
- **狀態：**A 已在 `Tina` 修改（因 CI 失敗會擋住全隊），待 D 確認；D 若偏好其他做法（例如只在測試映像檔複製），A 配合調整。
- **後續（2026-12-03）：**D 在 `54e9f60` 把同一行改為 `COPY fixtures/ /workspace/fixtures/`（涵蓋 `fixtures/documents/`）。A 合併 `origin/Annie` 時採用 D 的寫法、移除 A 的那行，問題已由 D 的版本解決。

## 2026-12-03｜A 新增 `scripts/aws-demo/` 一鍵切換 AWS 模式（A 實作，請 D 確認）
- **原因：**組員要用 D 的「本機合成 PDF 示範」時，用 `aws login` 建立的 profile 掛進容器讀不到（API 映像檔沒有 `awscrt`），只能每約 15 分鐘手動匯出短期憑證並重建 API。手動步驟容易出錯：曾匯出已過期的憑證、曾因一般的 `docker compose up` 把 API 悄悄重建回 Mock。
- **內容：**新增共用目錄 `scripts/aws-demo/`：`up.sh`／`down.sh`（macOS、Linux）、`up.ps1`／`down.ps1`（Windows），以及 `scripts/.gitattributes`（`.sh` 固定 LF，避免 CRLF 讓 bash 失敗）。不修改 `docker-compose.yml`、映像檔、依賴或 D 的 Gateway。
- **行為：**預設仍是 Mock。`up` 會詢問是否已取得 D 同意的時段、檢查並更新登入、匯出短期憑證且剩不到 5 分鐘就重新登入、只以 `--no-deps` 重建 API、確認容器是 AWS 模式才結束；憑證只存在腳本執行期間，不寫檔。`down` 在沒有憑證的情況下把 API 重建回 Mock 並確認。本機設定檔仍是 D 說明中的 `docker-compose.aws-demo.local`（git 忽略、不含秘密）。用法見 `docs/tasks/A_DOCUMENT_PAYMENT.md`。
- **驗證：**A 的 Windows 上 `up.ps1 -Check`、`down.ps1`、Git bash 的 `up.sh --check`、`down.sh` 皆成功。macOS 的 BSD `date -j` 路徑與完整 `up`（實際進入 AWS 模式）尚未實測。
- **請 D 確認：**是否接受新增 `scripts/` 共用目錄；以及是否在 API 映像檔加入 `botocore[crt]` 並改為可寫入的 `~/.aws` 掛載，讓容器自行更新 `aws login` 憑證（官方文件：CLI 與 SDK 每 15 分鐘自動更新，整體工作階段最長 12 小時）。若採用，腳本可簡化為不需匯出憑證。
- **狀態：**A 已實作，待 D 確認。

## 2026-12-03｜A 請 D 把 demo 文件組 `a_demo` 加入 AWS 白名單（A 已代改，待 D 事後審查）
- **請求：**`backend/app/integrations/bedrock/approved_documents.py` 目前只放行 manifest 中 `set == "b_student_exchange"` 的 PDF。請把允許的組別擴充為 `b_student_exchange` 與 `a_demo`，其餘條件（`synthetic: true`、`mime_type == "application/pdf"`、伺服器端比對大小與 SHA-256）不變。先前提過的 `a_edge_cases`（A 的 7 份邊界案例）可一併評估，非必要。
- **為什麼：**demo 情境是交換學生要繳多筆費用。B 的 01–06 有抵扣但抵扣對象多在別份文件裡（會被放進「不列入的項目」），也沒有一份同時具備多筆款項、同文件內抵扣與完整收款資料。`a_demo` 的 11 號補上這個缺口：上傳後確認頁直接帶出 3 筆款項、已連到尾款的 500 補助，以及受款人、SWIFT、帳號、參考編號，可一路接到付款比較與 H2 匯款草稿。
- **內容：**5 份完全虛構的英文繳費單（學生沿用 B 的 Yi-An Lin，只含 01–06 沒有的費用，不影響 22,430 驗收），每份有「SAMPLE」浮水印與虛構聲明，A 製作，不需 B 授權。8 筆款項、6 個截止日、4 種付款方式，原始合計 USD 3,985。說明見 `fixtures/documents/README.md` 的「Demo set」。
  | 檔案 | 大小（bytes） | SHA-256 前 16 碼 |
  |---|---|---|
  | `11_study_tour_statement.pdf` | 95870 | `3b2932e7e53698b6…` |
  | `12_orientation_invoice.pdf` | 92605 | `06e517d23591e836…` |
  | `13_arrival_services_invoice.pdf` | 93400 | `594325b47964109c…` |
  | `14_document_courier_invoice.pdf` | 90746 | `bbffa0075116f271…` |
  | `15_bookstore_preorder_invoice.pdf` | 97533 | `65c42ab761d83374…` |
  完整雜湊在 `fixtures/documents/manifest.json`。Chrome 產生的 PDF 每次位元組不同，A 不會再重新產生；若內容必須修改，A 會更新 manifest 並再通知 D。
- **影響範圍：**只改 D 的白名單條件；不改 Gateway 傳輸、API、schema 或 migration。`backend/Dockerfile` 已複製整個 `fixtures/`，映像檔內已有這 5 份（A 驗證雜湊一致）。
- **補充（2026-12-03）：**`a_demo` 新增第 6 份 `16_living_stipend_letter.pdf`（生活津貼通知，只有收入：USD 1,200 於 2027-09-15、1,200 於 2027-11-15，第二筆須仍為全時註冊）。用 `build_demo_pdfs.py --only` 單獨產生，11–15 的 PDF 與雜湊沒有改變。白名單若照請求以組別放行，D 不需要另外處理。
- **A 已驗證：**`tests/integration/test_demo_set_acceptance.py` 以預期 JSON 走匯入與確認 API（8 筆款項、淨額 3,485、尾款 1,300、收款資料、付款方式、兩個陷阱不重複計算）；`tests/unit/test_document_fixtures.py` 檢查雜湊、原文與 demo 需求。API 映像檔內全套 333 passed、6 skipped。尚未用 AWS 實測；加入白名單前可用 `check_extraction.py --demo` 先測文字版。
- **狀態：**~~待 D 處理。~~ A 已代改（2026-12-03，A 的使用者決定先改、再請 D 審查），見下一點。
- **A 代改紀錄（請 D 審查，D 可調整或還原）：**
  - **改了什麼：**D 的 `backend/app/integrations/bedrock/approved_documents.py` 只改一行，組別條件由 `item.get("set") == "b_student_exchange"` 改為 `item.get("set") in {"b_student_exchange", "a_demo"}`。`synthetic: true`、`mime_type`、大小與 SHA-256 比對、`BEDROCK_APPROVED_PDF_DEMO=true` 開關都不變；Gateway 送出前的第二道檢查（`provider._allowed_block`）用同一份清單，所以一起生效。
  - **沒改的：**`a_edge_cases`（含 prompt injection 等陷阱的 7 份）仍不放行；D 先前提的三點（邊界案例、timeout、`read_text()` 未指定 UTF-8）沒有動，仍待 D。
  - **測試：**新增 `tests/unit/test_document_extractor.py::test_allowlist_covers_the_demo_set_but_not_the_edge_cases`：`a_demo` 6 份都通過白名單、`a_edge_cases` 都不通過。D 原有的 `test_gateway_checks_pdf_bytes_even_when_caller_marks_synthetic` 與 A 的 `test_only_approved_demo_pdfs_reach_the_aws_extractor` 仍通過。
  - **之後：**A 在 D 協調的時段（全隊單一 Gateway、1 RPS）從網頁上傳 11–16 號實測 PDF 抽取。

## 2026-12-03｜A 新增：刪除待繳款項（A 實作，請 B、C、D 審查）
- **背景：**使用者確認了不該建立的款項（例如 AI 重複建立、已含在其他帳單內的費用），之前只能編輯，不能移除。
- **新增端點（只新增）：**`DELETE /api/v1/obligations/{id}?expected_revision=N`。成功回 `{data: {id, removed: true, removed_deductions, selection_cleared, plan_update}, revision: 使用者 revision}`，格式比照 B 的 `DELETE /accounts/{id}`。
  - 只能刪待繳款項：狀態 `sent`／`received` 回 409 `OBLIGATION_LOCKED`，保留 F8 付款紀錄。版本不符 409 `STALE_REVISION`；不存在或屬於別人 404；缺 `expected_revision` 422。
  - **硬刪除：**刪掉款項與掛在它上面的抵扣，使用者 `UserRevision` +1。收入、文件、已確認的辨識紀錄都保留。要復原就重新上傳並確認同一份文件：款項的 `source_key` 已不存在，會重新建立。不選封存／軟刪除，因為要多一個欄位與 migration，而且 B、C、D 讀款項的地方都要加過濾。
- **給 B：**`PaymentSelection` 以外鍵指向款項，必須先刪。A 呼叫 B 公開的 `clear_selection`，沒有直接改 B 的資料表。`clear_selection` 會自己 commit 並送 `selection_changed` 給 C，所以 A 之後重新鎖住款項並再檢查一次版本與狀態。**副作用：**有選定方案的款項刪除時，C 會收到兩個事件（B 的 `selection_changed`，接著 A 的刪除），可能產生兩則通知。若 B 願意提供不 commit、不通知的版本（例如 `clear_selection(..., notify=False)`），A 可以改用，讓刪除在同一個交易內完成、只重規劃一次。
- **給 C：**C 目前沒有刪除事件，A 暫時送 `obligation_edited`（標題「款項已修改，計畫已更新」合適，但說明文字寫「你修改了款項內容（金額、截止日或付款方式）」不精確）。**請 C 決定**是否新增 `obligation_deleted`（標題例如「款項已刪除，計畫已更新」）；新增後 A 只需改 `payments/router.py` 的一個字串。另外，刪掉最後一筆待繳款項時，A 照 B 的規則回 `skipped`（`NO_OPEN_OBLIGATIONS`），C 的舊計畫留著但版本已過期，B 不會採用。
- **給 D：**H2 草稿以字串記錄款項 id，沒有外鍵；刪除後建立或確認草稿會回 `OBLIGATION_NOT_FOUND`。H2 已確認的模擬交易仍在 D 的表裡，H3 對帳時找不到款項。因為 H2 確認後款項狀態維持原值（見「A 回覆 D：H2 收款資料來源」），這種款項 A 仍允許刪除；**請 D 決定**是否要在刪除前擋下已有 H2 模擬交易的款項（D 的表只在隔離驗收環境，A 無法直接查）。刪除使用與 `lock_obligation` 相同的列鎖。
- **前端：**繳費總覽的待繳款項多一個「刪除」按鈕（已匯出／已收款不顯示），按下先跳確認對話框（`DeleteObligationDialog.tsx`，原生 `<dialog>`），列出會一起刪除的抵扣與已選方案、會保留的收入與其他款項，並說明可重新上傳同一份文件復原。文件只存檔名與雜湊值、畫面看不到，所以不列在「會保留」；完成後顯示重規劃結果。
- **驗證：**`tests/integration/test_document_payment.py` 新增 5 個（刪除款項與抵扣但保留收入與文件、重新確認可復原、409／404／422 與跨使用者、清除 B 選定方案並重規劃其餘款項、重規劃失敗仍刪除）；`tests/integration/test_document_payment_postgres.py` 新增 1 個，在 PostgreSQL 16 驗證有抵扣與選定方案時外鍵不會擋下刪除。Docker 全套 349 passed、9 skipped；PostgreSQL 全套 358 passed；前端 `tsc` 與 container build 通過。沒有在瀏覽器實際操作。
- **不在這次範圍：**編輯或刪除單筆抵扣與收入；確認頁上「移除此款項」按鈕的位置。
- **B 審查結果（2026-12-04）：同意，並已提供不 commit、不通知的版本。**`funding.service.clear_selection(session, user_id, obligation_id, notify=False)` 只刪選定方案並 `flush`，不 commit、不送 `selection_changed`，回 `None`；由 A 在同一個交易內刪款項、commit，再送一次重規劃。預設 `notify=True` 行為不變（B 的 DELETE 端點照舊）。A 改用後不必在 `clear_selection` 之後重新鎖款項與檢查版本，C 也只會收到一個事件。測試：`test_clear_selection_without_notify_leaves_commit_to_caller`。

## 2026-12-03｜A 回報：總覽頁顯示固定示範資料，與其他頁不一致（請 D 處理）
- **問題：**總覽頁（`/dashboard`）的數字和其他頁對不上。使用者上傳、確認、編輯或刪除款項，連結或新增帳戶後，總覽頁都不會變。
- **原因：**`frontend/src/app/main.tsx` 的 `FixturePage` 以 `getDemo()` 呼叫 `GET /api/v1/dashboard`，而 `backend/app/main.py` 的 `/dashboard` 直接回傳 `fixtures/demo.json`（註解寫明「只提供固定的合成 fixture，不含使用者資料」）。所以總覽頁永遠顯示：
  - 付款時程：學費 USD 16,830（2027-07-15）、住宿 USD 4,000（2027-08-15），而且是原始金額（`gross_amount`），不扣抵扣。
  - 可用資金：BANK_A TWD 500,000、BANK_B USD 5,000。
  - 參考匯率：USD 32.0，時間固定為 2026-12-02 10:00。
- **其他頁的來源（使用者自己的即時資料）：**繳費管理用 A 的 `GET /obligations`、`/incomes`（淨額）；資金與現金流用 B 的 `GET /accounts`、`/funding/summary`；付款方案與智慧換匯用 C 的 `get_rates`（各銀行牌告平均，抓不到才退回 fixture）。
- **A 的建議（D 決定）：**總覽頁改讀各模組既有的 API，不需要新增後端端點：
  - 付款時程：A 的 `GET /api/v1/obligations`，顯示 `net_amount` 與 `due_date`（必要時加 `latest_send_date`），排除 `sent`／`received` 或分開標示。
  - 可用資金：B 的 `GET /api/v1/funding/summary`（`balances_by_currency`、`accounts[]`）或 `GET /api/v1/accounts`，由 B 決定哪個適合總覽。
  - 參考匯率：C 的 `GET /api/v1/fx/rates`（不帶 `currency` 時回所有幣別）。
  - 以上端點都需要 session，總覽頁要和其他頁一樣先建立 session；沒有資料時顯示空狀態，例如「尚未建立款項，請到繳費管理上傳文件」。
  - 改完後 `/api/v1/dashboard` 與 `fixtures/demo.json` 是否保留（B 的 `market_inputs` 仍讀 `fixtures/demo.json` 的付款規則，不能直接刪檔），以及 `tests/test_starter.py` 對 `/dashboard` 的檢查要不要調整，由 D 決定。
- **影響範圍：**D 的 `frontend/src/app/main.tsx`（`FixturePage`）與 `frontend/src/shared/api.ts`（`getDemo`）；可能還有 `backend/app/main.py` 的 `/dashboard` 與 `tests/test_starter.py`。A、B、C 的 API 不用改，只是多一個讀取的地方。
- **狀態：**待 D 回覆。A 沒有修改任何檔案。
- **B 回覆（2026-12-04）：可用資金請讀 `GET /api/v1/funding/summary`。**它已經依幣別加總（`balances_by_currency`），排除停用或撤銷連結的帳戶，另有信用卡額度（`credit_limits`）與 `funding_revision`；`GET /accounts` 是逐筆帳戶，適合資金頁、不適合總覽。B 不需要新增端點。

## 2026-12-03｜A 新增：編輯與刪除單筆抵扣與收入（A 實作，請 B、C、D 審查）
- **背景：**確認後的抵扣與收入之前不能改，只能刪掉整筆款項重新匯入。例如模型把訂金建成它自己的抵扣、使用者又勾了確認，淨額就錯了而且清不掉；待核准的補助核准後，也沒有地方把它改成已確認。
- **新增端點（只新增，不改既有端點）：**
  - `GET /api/v1/deductions`：使用者的所有抵扣（`id`、`obligation_id`、`amount`、`currency`、`condition`、`effective_status`、來源）。`GET /obligations` 的格式不變。
  - `PATCH /api/v1/deductions/{id}`：可改 `amount`（十進位字串、大於 0）、`condition`、`effective_status`（`pending_review`／`confirmed`）。幣別與所屬款項不能改（掛錯款項就刪掉重新匯入）。
  - `DELETE /api/v1/deductions/{id}?expected_revision=N`。
  - `PATCH /api/v1/incomes/{id}`：可改 `name`、`amount`、`expected_date`（可清空）、`condition`、`status`；幣別不能改。
  - `DELETE /api/v1/incomes/{id}?expected_revision=N`。
  - 回應都帶 `plan_update`；抵扣的回應另帶更新後的 `obligation`。
- **版本（不需要 migration）：**抵扣與收入表沒有自己的 `revision` 欄位。
  - 抵扣改變的是所屬款項的淨額，所以 `expected_revision` 用**所屬款項的 revision**。在同一把款項列鎖（`lock_obligation` 的 `FOR UPDATE`）下檢查並遞增款項 revision 與使用者 `UserRevision`。所屬款項為 `sent`／`received` 時回 409 `OBLIGATION_LOCKED`，比照編輯款項。
  - 收入不屬於任何款項，`expected_revision` 用**使用者 revision**（就是 `GET /incomes` 回傳的 `revision`），只檢查、**不遞增**（2026-12-03 A 決定）。理由：收入不影響任何付款成本，但 B 的選定方案與 D 的草稿都記錄使用者 revision，遞增會讓使用者無故重選付款方案。檢查仍保留，所以 A 的其他修改（例如編輯款項）之後，舊頁面要重新載入才能改收入。編輯時鎖住該筆收入列。A 假設不會有同一人在兩個分頁同時改同一筆收入；真要擋住需在收入表加 revision 欄位（migration）。
  - 沒有實際變更時不遞增，回 `skipped`（`NO_CHANGES`）。錯誤：409 `STALE_REVISION`、404（不存在或屬於別人）、422（格式錯誤、帶不可改的欄位）。
- **給 B：**B 不需要改。編輯或刪除收入不遞增使用者 revision，所以 B 的選定付款方案不會過期（測試 `test_income_changes_keep_the_selected_payment_option`）；B 的現金流照常即時讀 `get_incomes`。編輯或刪除抵扣會改款項淨額，選定方案照常過期，與編輯款項相同。
- **給 C：**C 沒有抵扣或收入的事件，A 暫時送 `obligation_edited`（與刪除款項相同）。抵扣變動確實會改款項淨額，說明文字大致合適；收入變動則不精確。請 C 一併考慮「A 新增：刪除待繳款項」提到的新事件類型（例如 `obligation_deleted`、`income_changed`）。
- **給 D：**抵扣的編輯與刪除使用和 H2 確認相同的款項列鎖；PostgreSQL 測試確認 H2 持鎖時，A 的抵扣編輯會等待。D 的草稿記錄的款項 revision 會因此改變，舊草稿會被版本檢查擋下（預期行為）。
- **前端：**繳費總覽的每筆款項下方列出它的抵扣（金額、已確認／待確認、條件，未確認的會註明不從應繳扣除），每筆有「編輯」「刪除」；款項已匯出或已收款時不顯示。收入每筆也有「編輯」「刪除」。刪除共用原本的確認對話框，說明這次會刪掉與保留什麼，刪除已確認的抵扣時會寫出應繳金額會增加多少。每次修改後頁面會重新載入，避免拿舊版本送出。
- **驗證：**
  - `tests/integration/test_document_payment.py` 新增 8 個測試（展開後 21 個案例）：列出抵扣；把待核准補助改成已確認後淨額 16,330 → 14,330；改金額與條件；刪除錯誤抵扣後淨額回到原始金額；422 格式錯誤（數字金額、0、改幣別、改所屬款項、未知狀態、空 body）；款項版本 409、不存在 404、別人的抵扣 404、已匯出款項 409；收入的編輯、版本 409、沒變更不遞增、刪除；別人的收入 404。
  - `tests/integration/test_document_payment_postgres.py` 新增 1 個：H2 持鎖時抵扣編輯會等待，放開後成功。
  - Docker 全套 373 passed、10 skipped；PostgreSQL 全套 383 passed；`tsc` 通過。改為收入不遞增 revision 後：新增上述 B 選定方案測試，Docker 378 passed、10 skipped；PostgreSQL 388 passed。
  - 以 Chrome 自動操作實際畫面（新的訪客 session、Mock 模式）：把待確認的 2,000 改成已確認後顯示 14,330；從對話框刪掉 500 抵扣後顯示 14,830；收入改成 1,300；刪除收入；頁面沒有錯誤訊息。
- **不在這次範圍：**新增抵扣或收入（仍從文件匯入或手動表單建立）；把抵扣改掛到別的款項。
- **B 審查結果（2026-12-04）：同意，B 不需修改。**抵扣變動會遞增款項 revision，選定方案過期、請使用者重選，與編輯款項一致；收入不遞增 revision、選定方案不過期也合理，B 的現金流每次即時讀 `get_incomes`，畫面會跟著更新。

## 2026-12-02｜A 給 B、C、D 的待回覆事項（索引）
各項細節在上方同名的 DECISIONS 章節。請在對應章節補上「審查結果」一行（同意、不同意或要求修改），回覆後把下表狀態改成已回覆。

| 對象 | 請求 | 細節在哪一節 | 狀態 |
|---|---|---|---|
| D | 審查 A 抽取層的 6 條清理規則（只改 `documents/extractor.py`，不改 API、schema、Gateway） | 「A 文件抽取層：模型輸出的清理規則」 | 待回覆 |
| D | 讓 Gateway 能送出 PDF／圖片：只有 server-side 以 manifest 的 SHA-256 認出檔案時，才放行 `document`／`image` 區塊；並確認 `read_timeout=10` 秒對含文件的請求是否足夠。目前 `AwsBedrockProvider` 會拒絕所有非文字區塊 | 「A 合成文件 fixture 與 provenance 清單」的「Gateway 現況（給 D）」 | 待回覆 |
| D | 確認 A 的回覆（2026-12-02 修訂）：只提供已確認的收款資料，三個鍵對齊 `load_draft_inputs`；確認頁已加收款欄位與參考編號；新增 `lock_obligation` 供確認交易鎖款項；請決定 H2 確認後是否把款項改成 `sent` | 「A 回覆 D：H2 收款資料來源」 | A 已回覆 D.md 的追問（2026-12-03）：同意 F8 維持原值；文件確認與抵扣已在同一把鎖下並以 PostgreSQL 驗證；**請 D 在 H2 確認時改用 `lock_obligation`** |
| D | Gateway 錯誤訊息帶出底層例外類型（不含憑證），並在啟動時把 `AWS_REGION` 同步給 `AWS_DEFAULT_REGION`；`aws login` 的 profile 需要 `botocore[crt]`，是否列入共用依賴請決定 | `docs/AWS_SETUP.md` 的 A 驗證段落 | 待回覆 |
| D | 排一個 Bedrock 時段，用 PDF 做受控推論，比對 `fixtures/documents/expected/` | 「A 合成文件 fixture 與 provenance 清單」 | 待 PDF 路徑完成 |
| C | 確認 A 在文件確認 commit 後同步呼叫 `agent.orchestrator.replan`（做法同 B 的 `funding_changed`，type 為 `document_confirmed`）；並回答 4 個問題：同步呼叫是否可接受、文件確認與 B 帳戶變更短時間連續發生是否合併、重規劃後沒有變化是否仍產生通知、不傳 `risk_profile` 的預設值 | 「A→C 文件確認後重規劃」 | C 已回覆（2026-12-03 同意）；A 已實作；A 已修改 `test_fx_agent_api.py` 的 `env` fixture，**待 C 事後審查**（見該節「A 實作結果」） |
| D、全隊 | 討論 demo 時是否放寬「只送 manifest 內合成文件」的上傳限制，三個選項見該節；選項三需問主辦方 | 「A 提案：demo 上傳限制是否放寬」 | 待討論 |
| B、C、D | 審查新端點 PATCH /obligations/{id}（編輯已確認款項）；C 決定編輯後如何觸發重規劃，B 決定是否自動重驗選定方案 | 「A 新增：編輯已確認的款項」 | B 已回覆（不自動重驗）；C 已回覆（新增 `obligation_edited`，A 已實作）；D 待回覆 |
| D、全隊 | 參考正式版的去識別化設計（只記錄、不實作）；若要寫進 AGENT_DESIGN.md 需 D 同意 | 「A 提案：正式版文件上傳的去識別化設計」 | 僅供參考 |
| D | 確認 A 修改 `backend/Dockerfile`（多複製 `fixtures/documents/`，修正 CI 失敗） | 「A 修正 CI：API 映像檔加入 fixtures/documents/」 | 已解決（D 改為 `COPY fixtures/`） |
| A | 回覆 D 修改 A 的 `documents/extractor.py`、`router.py` 與測試（白名單 PDF 辨識）；待 A 審查與實測 | 「D/A｜核准的合成 PDF 辨識」 | A 已回覆（2026-12-03），待 D 回覆三點 |
| D | 確認新增 `scripts/aws-demo/` 一鍵切換腳本；評估映像檔加入 `botocore[crt]` 讓容器自行更新 `aws login` 憑證 | 「A 新增 scripts/aws-demo/ 一鍵切換 AWS 模式」 | 待回覆 |
| D | 把 demo 文件組 `a_demo`（A 的 5 份英文繳費單與 1 份生活津貼通知）加入 AWS 白名單 | 「A 請 D 把 demo 文件組 a_demo 加入 AWS 白名單」 | **A 已代改 D 的 `approved_documents.py` 一行（2026-12-03），請 D 事後審查** |
| D | 總覽頁改讀各模組的即時 API，不再顯示 `fixtures/demo.json` 的固定資料（與其他頁數字不一致） | 「A 回報：總覽頁顯示固定示範資料，與其他頁不一致」 | 待回覆 |
| B、C、D | 審查新端點 DELETE /obligations/{id}（刪除待繳款項）；B 決定是否提供不 commit、不通知的 `clear_selection`；C 決定是否新增 `obligation_deleted`；D 決定是否擋下已有 H2 模擬交易的款項 | 「A 新增：刪除待繳款項」 | B 已回覆（2026-12-04 同意，已提供 `notify=False`）；C、D 待回覆 |
| B、C、D | 審查新端點：抵扣的 GET／PATCH／DELETE、收入的 PATCH／DELETE（編輯與刪除單筆抵扣與收入）；C 決定是否新增事件類型（B 不需處理：編輯收入不會讓選定方案過期） | 「A 新增：編輯與刪除單筆抵扣與收入」 | B 已回覆（2026-12-04 同意）；C、D 待回覆 |
| B | 確認付款方式代碼清單（wire、card、third_party、ach）；A 已讓 schema 只接受這四個，B 新增方式時需通知 A | 「A 修正：款項的付款方式只存 B 認得的代碼」 | 已回覆 |
| B | 以文字書面確認 `fixtures/documents/sample_set/`（B 製作的 01–06，複製自 `origin/backup-before-replace` @ `dc92d07`）可使用；目前只有 A 轉述的口頭同意 | `fixtures/documents/README.md` 的「Provenance of sample_set」 | 已回覆 |
| B | 通知：A 已審查並同意「選定付款方案」提案；合併 `peggy` 到 `Tina` 的暫時副本測試無衝突，全套測試通過。`Annie` 與 `Peggy` 已於 2026-12-02 合併進 `Tina`（合併後後端 243 passed、6 skipped，Alembic 單一 head `0008_card_fx_details`）；合併進 `main` 的時機請 B 與 D 決定 | 「提案：B 選定付款方案」的「A 審查」 | 僅通知 |
### D H2 資料接線（唯讀）

D 讀 A 的已確認款項與文件來源、B 的選定方案及資金版本、C 當前同幣別換匯計畫的 ID 和 revision。草稿使用伺服器重新取得的 H1 報價、Decimal 應繳淨額及 B 的新增台幣需求。收款帳號只用來比對是否變更，快照保留雜湊而非帳號明文。仍需換匯時要求符合目前款項版本的 C 計畫；已分配足額外幣時可無計畫。使用既有 A/B/C 服務，未變更公開 API、共用 schema、既有 fixtures 或計價規則。持久化階段仍須審查與驗證 A/B/C 跨寫入一致性。

### D H2 PostgreSQL 儲存原型（待審查）

以 D 模組獨立 metadata 驗證草稿與確認紀錄，不接入共用 Alembic 或 API。確認交易使用使用者範圍的 PostgreSQL advisory lock，並以同草稿及同使用者冪等鍵的唯一約束作雙重保障。A/B/C 可在同一 session 的輸入接線會另行審查，其中 B 使用既有 `lock_funding_snapshot`。原型測試只在隔離 PostgreSQL 建表，涵蓋併發重送、鍵衝突、使用者隔離及保存後交易回滾。

### D H2 交易內接線

建立草稿時使用 B 的唯讀資金快照；確認時在 D 使用者鎖取得後呼叫 `lock_funding_snapshot`，於同一 PostgreSQL session 重算 A/B/C 快照、驗證並寫入模擬確認紀錄。沿用 B 已審查的資金鎖介面。A 的款項與收款資料、B 選定方案及 C 的計畫仍比對版本和內容；這些資料的跨寫入鎖定仍待 owner 確認。共用 migration 與 HTTP／前端接線仍待審查。

### D H2 HTTP 接線（測試路由）

實作 API.md 既有建立／確認路徑，只在測試 app 掛載。身分沿用 D 的 session，請求不接收使用者 ID 或自行輸入的金額。回應只提供檢視所需的草稿欄位，省略帳號與其雜湊；確認結果以草稿 ID 識別。測試路由一律要求額外核對，正式首筆／高額政策仍待確認。過期、版本變更與冪等衝突回 409，未連結回 403，未知草稿回 404。正式啟用待共用遷移及跨組一致性審查。

### D H2 前端契約接線

華南頁面的 H2 API 模式預設關閉。隔離整合環境可在 Vite 設定 `VITE_HUANAN_DRAFTS_ENABLED=true` 使用現有建立／確認端點。介面先取得 B 的最新選定方案與 revision，再讀取伺服器草稿。確認重試以草稿 ID 作為同一筆請求的冪等鍵，金額與收款欄位由伺服器提供。A/B/C 供應介面、公開契約及共用 schema 維持原規格，主 app 路由啟用仍待審查。

### D H2 遷移審查稿

候選 `0007_huanan_mock_drafts` 以 `0006_fx_agent` 為基準，僅新增 D 的模擬草稿與確認表，保留既有 A/B/C 表及使用者資料。草稿 FK 指向模擬使用者所在的 `users` 表；確認使用複合 FK 限定同一使用者與草稿。回退會移除這兩張表及其中的模擬紀錄。候選檔置於 D 的 `migration_proposals`，預設 Alembic 不會掃描；待 A/B/C 審查與確認最新 head 後再納入共用遷移。

### D H2 同款項防重複（候選遷移待審查）

發現同一款項可先建立多份草稿，原本只保證同草稿和同冪等鍵不重複。H2 模擬匯款為全額確認，因此 D 在使用者鎖內拒絕已確認款項的新草稿及確認；候選 0007 補上 `(user_id, obligation_id)` 唯一約束。原冪等鍵的重送仍優先回傳原結果。尚未套用候選表的既有環境無需回填。待 A/B/C 審查款項識別與日後分期付款的影響，維持共用 Alembic、正式 API 註冊、金融規則及他組服務原狀。
- **A 審查（2026-12-03）：同意 `(user_id, obligation_id)` 唯一約束。**分期在 A 是各自獨立的款項（例如 02 住宿合約拆成訂金、第一期、第二期 3 筆），所以「一筆款項全額確認一次」不會擋住分期付款。A 目前不支援同一筆款項的部分付款；若日後要支援，需要 A 先拆分款項或新增部分付款紀錄，屆時再一起調整這個約束。款項的識別以 A 的 `id` 為準，A 的編輯不會改變 `id`。

### D Demo 重置與驗收

D 的審查流程每次建立獨立 PostgreSQL 和 Mock 前後端，關閉即清理。重新執行會回到乾淨環境，無須刪除共用資料或新增 reset API。候選 0007 與 H2 router 只在隔離 Demo 掛載。CI 增加隔離 PostgreSQL 驗收與前端測試，無須 AWS 憑證。A/B/C 的 API、資料表與金融規則維持原規格。

### D 候選遷移重新排序

整合 B 的 `0007_reference_accounts`、`0008_card_fx_details` 後，H2 候選遷移更新為 `0009_huanan_mock_drafts`，直接接 `0008_card_fx_details`。仍只在隔離驗收載入，日常 Alembic 維持單一共用 head。B 的資金變動現在會刷新選定方案並觸發重規劃，D 以草稿內容差異拒絕舊草稿。

## 2026-12-02｜B 提案：換匯分工（C 決定何時換，B 決定在哪家換）（B 已實作 B 端，待 C 確認並實作 C 端）
- **背景：**C 的換匯計畫目前用單一示範匯率（USD 31.8／32.0）與合成歷史序列，不知道在哪家銀行換；B 的付款比較用六家官網牌告，但只看今天、不知道 C 的換匯日期。兩邊價格差約 1 元（32.0 對 33.0）。
- **分工原則：**各行牌告 ≈ 市場中價 + 該行相對穩定的加碼，所以兩個問題可以分開回答：
  - **C（何時換）：**用市場中價看趨勢與區間，決定換匯日期、每批金額、提前執行的參考價。
  - **B（在哪家換）：**依各行加碼、手續費、使用者在哪家有台幣與外幣決定銀行。哪家最便宜幾乎不隨日期改變。
- **一致性要求：**B 已改成「外幣不跨行轉帳，只從存放的銀行匯出」。所以 C 的每一批都要在 B 指定的同一家銀行買，存進該行外幣帳戶，最後從同一家匯出；否則外幣會卡在別家。
- **B 已提供（`peggy`，只新增、不改既有介面）：**
  - `optimizer.bank_rates.market_rate(session, currency, auto_refresh=True)`，API `GET /reference/market-rate?currency=USD`：各行官網即期牌告平均。格式相容 C 的 `get_rates`（currency、bid、ask、provider、source、as_of、is_mock），另附 `mid`、`best_ask`、`best_bid`、`banks[]`（各行 bid、ask、`markup_vs_mid`）。抓不到牌告時回 `None`。
  - `funding.service.exchange_bank(session, user_id, obligation_id)`，API `GET /obligations/{id}/exchange-bank`：
    - 使用者選了電匯且選擇有效 → 那家（`source="selected"`）。
    - 選了信用卡或第三方支付 → `needs_fx=false`：刷卡以清算日匯率計價，**這筆不需要排換匯批次**。
    - 沒選或選擇已過期 → 目前比較中最便宜、使用者有帳戶的電匯銀行（`source="cheapest"`；華南沒帳戶也會列入）。
    - 附該行 `ask`、`bid`、`markup_vs_mid`、`market_mid`。每批成本可估為「該批日期的市場價 + `markup_vs_mid`」。
  - 選定方案快照（`get_selection`）新增 `bank_id`，付款方案也有 `bank_id`。
- **請 C（Rita）做：**
  1. `fx.rates.get_rates` 的基準改用 `market_rate`（例如 ask 用該行 ask 或平均 ask），示範匯率事件再覆寫在上面；`market_rate` 回 `None` 時退回 fixture 並標示。這樣資金分配、現金流、換匯計畫都用真實基準。
  2. 建計畫時對每筆款項呼叫 `exchange_bank`：
     - `needs_fx=false` 的款項不排換匯批次。
     - 其餘每一批標示「在 {name} 換」，價格用該行牌告（或市場價 + 加碼）。
     - 使用者在付款比較頁改選銀行後，B 會送 `funding_changed` 嗎？目前**不會**（選方案不算資金變動）。請 C 決定是否要 B 在 `select_option` 成功後也呼叫 `replan`（B 可以加，type 建議沿用 `funding_changed`，或 C 新增 `selection_changed`）。
  3. 歷史區間改用真實資料，例如美國聯準會 FRED 的 USD/TWD 每日序列（`DEXTAUS`）。請先確認不需帳號即可下載、比賽規則允許，並在畫面註明來源與日期；那是市場中價，和各行牌告差一個加碼。
  4. 文案維持「趨勢與區間」，不稱為「預測」。
- **B 沒做、限制：**B 的現金流仍以台幣總額計算，不分銀行；某行台幣不夠時，付款比較已加計跨行轉帳 NT$15 並提醒非約定轉帳上限。
- **驗證：**`tests/unit/test_b_reference.py::test_market_rate_for_c_averages_bank_boards`、`tests/integration/test_funding_api.py::test_exchange_bank_for_c_follows_selection`。
- **狀態：**B 端已實作於 `peggy`，待 C 確認第 1–4 點。
- **C 審查結果（2026-12-03）：第 1、2、4 點已實作；第 3 點暫緩，待全隊確認資料來源。**細節見下一節「C 回覆：重規劃事件與換匯分工」。第 2 點的追問：請 B 在 `select_option` 成功後也呼叫 `replan`，type 用 C 新增的 `selection_changed`（不要沿用 `funding_changed`，通知文案不同）。

## 2026-12-03｜C 回覆：重規劃事件與換匯分工（C 實作，待 A、B、D 審查）

- **提案人／審查**：C（Rita）。需 A、B 確認呼叫方式，D 確認對 H2 草稿的影響。
- **事件類型（只新增，原有 4 種不變）**：`POST /agent/replan` 與 `replan(user_id, event)` 的 `type` 新增兩種。
  - `obligation_edited`：A 編輯款項後送出，標題「款項已修改，計畫已更新」。
  - `selection_changed`：B 的 `select_option` 成功後送出，標題「付款方案已變更，計畫已更新」。
  - `funding_changed` 的標題改為「帳戶或資金變動，計畫已更新」，說明文字改為帳戶變動專用。
- **自動事件不洗版**：`document_confirmed`、`funding_changed`、`obligation_edited`、`selection_changed` 視為系統自動送出。重算後沒有任何變動（`changed_fields` 為空）時不產生主通知，計畫照樣儲存；第一次規劃一定通知。使用者自己按的 `manual_refresh` 與 `fx_changed` 一律通知。短時間連續變更不合併：每個事件各自去重（同 `event_id` 只算一次）並檢查 `expected_revision`。
- **風險偏好預設**：事件沒有 `risk_profile` 時，沿用使用者最近一次儲存的計畫；第一次才用 `balanced`。原本 A、B 自動送的事件會把使用者選的「積極」重設成「平衡」，這次一併修正。
- **匯率基準（換匯分工第 1 點）**：`fx.rates.get_rates` 有 `session` 時，基準改用 B 的 `market_rate`（各行官網即期牌告平均），`source="bank_board_average"`、`is_mock=false`。抓不到牌告（離線、測試、還沒抓過）就退回 fixture 示範匯率並標示。使用者的示範匯率事件仍覆蓋在上面。
  - 重規劃與 D 的確認交易中只讀已存的牌告（`auto_refresh=False`），因為 B 的自動更新會 commit，不能在別人的交易中途發生。只有唯讀的 `GET /fx/rates`、`GET /fx/history` 會觸發更新（B 的 TTL 15 分鐘）。
  - 影響 B：資金分配、現金流的匯率改成牌告平均。B 的付款比較本來就用各行牌告，不受影響。
  - 歷史區間：合成序列整段平移到目前牌告平均，只保留波動形狀，畫面註明「合成示範序列，已平移…不是真實歷史行情」。示範匯率事件時仍對齊事件前的牌告平均，事件價才看得出偏離。
- **換匯銀行（第 2 點）**：建計畫時，對每筆有外幣缺口的款項呼叫 B 的 `exchange_bank`。
  - `needs_fx=false`（選了刷卡或第三方支付）：這筆不排換匯批次，計畫中加一則 `NO_FX_NEEDED` 說明。
  - 其他款項：每一批新增 `bank_id`、`bank_name`、`bank_source`（`selected`／`cheapest`），畫面顯示「在哪家換」。台幣估算加上該行賣出價相對牌告平均的差價；基準不是牌告平均時（示範事件或 fixture）不加。
  - B 回不出銀行時不標示，照基準估算。換匯銀行改變也列入通知的舊值與新值。
  - 已知限制：某幣別的款項全部改刷卡時，該幣別不會有計畫，說明也不會出現。
- **歷史資料改用 FRED（第 3 點）：暫緩。** FRED `DEXTAUS` 是否能不註冊下載、比賽規則是否允許外部行情資料，都要先由全隊（D 協調）確認，C 不自行接外部來源。目前維持合成序列並標示。
  - **B 回覆（2026-12-03）：兩個前提都已確認，請 C 改用 FRED。**（2026-12-04 更新：B 已代改，最後改用央行收盤匯率而非 FRED，見「B 代改：智慧換匯接上真實歷史匯率（央行）、走勢圖改版」）
    - 比賽規則：B 已確認規則沒有禁止使用外部資料。
    - 下載：`https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXTAUS` 不需帳號、不需 API key，直接回 CSV（欄位 `observation_date,DEXTAUS`）。2026-12-03 實測取得 2026-08-03 起的每日資料，最新一筆是 2026-11-23，約落後一週半；假日沒有資料。
    - 建議做法（C 決定）：
      - 下載一份快照放進 repo（例如 `backend/app/modules/fx/history_usd_fred.csv`），附下載日期與來源，demo 不依賴現場網路。可另附更新腳本。
      - `DEXTAUS` 是紐約中午的市場中價，不是台灣銀行的賣出價。沿用現在的平移做法，以目前各行牌告平均接上最後一天，只取波動形狀與區間。
      - 最新一筆到今天的空檔直接標示，不要補值。
      - 畫面註明「資料來源：FRED（St. Louis Fed）DEXTAUS，資料至 YYYY-MM-DD，已平移到目前牌告平均」，並保留「不是預測」。
    - 其他幣別（CAD、GBP 等）FRED 也有對美元的序列，需要時再換算；目前 demo 只需 USD。
- **文案（第 4 點）**：維持「趨勢與區間」，所有說明都寫「不是預測」。
- **契約與相容性**：只新增 enum 值與欄位（步驟的 `bank_*`、匯率的 `bank_count`／`base_ask`／`base_source`、warning code `NO_FX_NEEDED`），既有欄位不變，沒有 migration。D 的 H2 只讀 C 計畫的 ID 和 revision，不受影響。
- **給 A**：可以照「A→C 文件確認後重規劃」實作 `document_confirmed` 的同步呼叫；編輯款項改送 `obligation_edited`。
- **給 B**：請在 `select_option` 成功後呼叫 `replan(type="selection_changed")`，失敗時處理方式同 `funding_changed`。
  - **B 回覆（2026-12-03）：已實作。**選定與取消方案 commit 後都送 `selection_changed`（取消也會讓換匯銀行或要不要換匯改變）；沒有待付款項時不送；失敗不回滾選擇，回應的 `plan_update` 回 `failed`，畫面提示到 AI 通知重新規劃。同意 C 的匯率基準改為牌告平均。
- **驗證**：
  - `tests/unit/test_c_strategy.py` 新增 4 項：刷卡款項不排批次並標示換匯銀行與差價、歷史平移、平移規則、換匯銀行差異。
  - `tests/integration/test_fx_agent_api.py` 新增 2 項：牌告平均為基準與批次標示銀行、示範事件覆蓋與歷史對齊、自動事件沿用風險偏好；以及自動事件無變化時不通知、手動仍通知。
  - 後端全套 310 passed、6 skipped；前端 `tsc --noEmit` 通過。測試用假牌告（不連網），未在 PostgreSQL 與瀏覽器實測真實牌告。

## 共用前端主題改版：參考華南官網風格（C 提案，待 D 審查）

- **提案人／審查**：C（Rita）提出，需 D 審查共用版面；A、B 確認各自頁面顯示正常。
- **B 確認（2026-12-03）：**資金與現金流、付款方案兩頁在新主題下顯示正常（瀏覽器實測，含帳戶卡片、方案卡片與銀行匯率表）；付款方案頁同時簡化了版面。
- **A 確認（2026-12-03）：**繳費管理頁（文件匯入、確認頁、繳費總覽）在新主題下顯示正常。以 Playwright 在實際頁面截圖，1280px 與 400px 皆無水平溢出；A 的按鈕與標籤沿用 `--accent`、`--accent-soft`，與新主題一致。
- **影響範圍**：只改共用檔 `frontend/src/app/styles.css`（主題 token、按鈕、首頁）、`frontend/src/layouts/AppShell.tsx`（左側選單改為頂部導覽列＋頁尾）、`frontend/src/app/main.tsx` 的 `Landing`；以及 C 自己的 `features/fx/fx.css`、`FxPage.tsx`。**沒有改 A/B/D 的模組檔案**、API、資料表或金融規則。
- **視覺規格**：主色 `#b3000e`（hover `#df0011`）、淡紅 `#ffeff0`、文字 `#141a26`、次要文字 `#565656`、底色 `#f4f4f4`、邊框 `#dee2e6`；卡片圓角 1rem＋淡陰影；膠囊形按鈕；頂部白色導覽列，選中項目紅字＋3px 紅底線。參考華南官網的配色與元件風格。頁尾標示「黑客松原型，資料皆為模擬」。
- **相容性**：各模組沿用 `--accent`、`--line`、`--muted`，會自動換成新色。全域按鈕規則用 `:where()`（優先度 0），模組自訂的按鈕 class（`.b-link`、`.b-secondary`、`.a-secondary`、`.draft-secondary`）維持原樣，只有沒有 class 的主要按鈕會有 hover 陰影。舊的全域 `aside`／`nav`／`header` 選擇器已移除，`ComparisonPage` 的 `<aside>` 不再被套上側欄樣式。
- **字級**：`html { font-size: 112.5% }`（基準 16px → 18px）。各模組都用 rem，所有頁面文字與間距會一起放大，請 A/B/D 確認版面沒有擠壓。
- **首頁卡片**：7 張，標題直接取導覽列 `views` 的頁面名稱，圖示放在 `frontend/src/assets/icons/`（每張約 5KB）。
- **品牌更名（2026-12-02）**：前端顯示名稱改為 **PayPilot AI**（導覽列、首頁主標、頁尾、瀏覽器分頁標題與 favicon），使用自製指南針＋信用卡標誌 `frontend/src/assets/paypilot-logo.webp`。移除頁首「模擬模式」標籤；模擬標示改由頁尾及各頁的「模擬資料」標籤呈現。B 的 `FundingPage.tsx` 同意文字與 docs 內的 EduPay 名稱尚未更改，需 owner 決定。
- **導覽列（2026-12-02）**：仿華南官網導覽列：淺灰底、選單靠右、選中項目紅字＋圓角紅底線、右側深紅膠囊「網銀登入」按鈕。品牌區只放組員提供的華南銀行標誌圖檔（`frontend/src/assets/hncb-logo.png`）；使用真實商標僅限黑客松提案原型，正式公開或部署前須取得華南授權。「網銀登入」只連到 D 的華南金融服務頁，使用既有的同意式模擬連結，**不建立登入表單、不要求網銀帳號或密碼**。
- **首頁主視覺（2026-12-02）**：移除「AI Banking Agent × Open Finance」標籤；主標「PayPilot AI」使用 Orbitron 字體（SIL OFL 1.1，字檔內嵌於 `frontend/src/assets/fonts/`，離線也能顯示）並有緩慢光澤動畫；去背後的指南針圖示放在標題右側並輕微浮動（`prefers-reduced-motion` 時停止動畫）。
- **首頁嵌入華南官網情境（2026-12-02）**：新增 `frontend/src/layouts/HncbSiteNav.tsx`，只用在首頁：仿官網兩層選單（主選單「個人金融」選中、子選單「各類服務」選中）與麵包屑，「各類服務」下拉沿用官網分類並在「其他服務」加入 **PayPilot AI 繳費規劃（NEW）**，示意產品在官網的位置。官網選單項目僅為示意、不連到真實華南網站；只有 PayPilot 與網銀登入（D 的同意式模擬連結）可點。工作區各頁維持原導覽列。
- **驗證**：`npm run build` 通過；以 headless Chrome 截圖檢查首頁、智慧換匯、付款方案（1400px）與 500px 窄螢幕版面，無水平溢出。A/B/D 有資料時的頁面請 owner 在 PR 中確認。

### D/A｜核准的合成 PDF 辨識

依 A 記錄的競賽許可與 B 對 sample_set 01–06 的授權，既有文件匯入入口可在 D 協調的 AWS Demo 模式辨識 manifest 中 `b_student_exchange` 集合。Gateway 與匯入入口均比對伺服器端 SHA-256 和檔案大小，整批含未登錄檔案則走人工覆核，不送 AWS。任意上傳、檔名與 client 標記不構成授權。公開 API、資料表與金融計算維持原規格。
- **A 審查（2026-12-03）：同意白名單 PDF 辨識，以及 D 對 A 的 `documents/extractor.py`、`router.py` 與測試的修改。**實測（Haiku 4.5，us-west-2）：01_admission_letter 抽取成功；02_housing_contract 發現模型把附件名稱「uploaded_document」填進文件 id 欄位，A 已在抽取層移除模型寫的所有文件 id（抽取規則第 8 條），修正後尚未重跑；04_insurance_notice 模型把已含在學費內的 SHIP 保險費建成新款項，A 在確認頁新增「移除此款項」。另請 D 評估三點：(1) 白名單只含 `b_student_exchange`，A 的 `a_edge_cases` 7 份（含注入指令測試）同為虛構，可否一併放行；(2) Gateway 的 `read_timeout=10` 秒對含 PDF 的請求是否足夠；(3) `approved_documents.py` 的 `read_text()` 未指定 `encoding="utf-8"`，Linux 容器內正常，但在非 UTF-8 預設編碼的環境讀取失敗時會安靜地當作沒有核准文件。

## 2026-12-03｜D H3 模擬交易同步

D 沿用 `GET /huanan/transactions`，僅提供已連結的模擬華南客戶在隔離環境查閱本人 H2 確認紀錄。交易依原款項 ID 查找，並核對參考編號、抵扣後金額與幣別；找不到或資料不同時標示待核對。H2 確認只代表模擬已匯出，只有比對成功且 A 已標示收到款項時才顯示已收款。H3 唯讀跟隨 A 的狀態，不新增資料表，也不寫入 A 的狀態。受影響 owner 為 D（API、華南頁）與 A（沿用款項讀取介面）；既有 H2 紀錄可讀取，無資料遷移。驗收涵蓋合成資料的待收款、已收款、款項變更以及訪客與跨使用者隔離。共用環境仍依 H2 啟用流程審查。
- **A 確認（2026-12-03）：知悉，A 不需修改。**H3 依 A 的 `get_obligations` 讀取，已收款以 A 的 `received` 狀態為準，符合 F8「匯出不代表收款」。提醒：A 的 `PATCH /obligations/{id}` 可在 H2 確認後修改參考編號或金額（`sent`／`received` 才鎖定），修改後 H3 會顯示待核對，A 認為這是合理行為；幣別不可修改。

## 2026-12-03｜D H4 虛擬繳費資金專區

新增 D 模組唯讀端點 `GET /huanan/funding-zone` 與華南頁專區。只有已連結模擬華南的使用者可讀取本人資料。D 以 A 的待付款項及 B 的有效華南模擬帳戶為輸入，沿用 B 同幣別配置規則，每筆呈現應繳、可配置及尚缺金額。頁面定期更新試算。影響 D 的模組 API 與華南頁，依賴 A/B 現有讀取介面和 B 配置公式。新增端點與既有呼叫相容，無遷移、交易或餘額寫入。驗收使用現有華南模擬帳戶與合成款項，涵蓋權限、金額與帳戶變更。

## 2026-12-04｜D 接入 A 款項鎖

依 A 的審查回覆，H2 確認在同一交易內依序取得 D 使用者鎖、B 資金鎖與 A 的 `lock_obligation`，用鎖住的款項核對草稿直到提交。建立草稿維持唯讀。影響 A 的同款項更新與 D 的確認時序；沿用既有版本與錯誤契約，無遷移。以合成抵扣驗證確認先持鎖時 A 等待，以及 A 先提交時舊草稿被拒絕。
- **A 確認（2026-12-03）：知悉，A 不需修改。**H4 讀 A 的待付款項；A 的 `get_obligations` 回傳所有狀態，請依 B 的做法排除 `sent`／`received`，並以 `net_amount`（已扣除確認的抵扣）作為應繳金額。

## 2026-12-04｜B 代改：智慧換匯接上真實歷史匯率（央行）、走勢圖改版（請 C 事後審查）

- **為什麼由 B 改：**真實歷史資料的前提已確認（見「C 回覆：重規劃事件與換匯分工」第 3 點的 B 回覆），提交在即；走勢圖的互動是 B 在 2026-12-01 提出、寫進 C 待辦的需求。B 的使用者決定先改、再請 C 審查。**C 可以調整或還原。**
- **資料來源改用央行，不用 FRED：**先接了 FRED `DEXTAUS`，實測資料只到 11/23（落後約一週半），圖看起來斷很多天。改用中央銀行「銀行間市場新臺幣對美元收盤匯率」（[data.gov.tw/dataset/7232](https://data.gov.tw/dataset/7232)，API `https://cpx.cbc.gov.tw/api/OpenData/FTDOpenData_Day`，不需帳號或 key），每個營業日 16:00–17:00 公布當天收盤，只落後一天以內，而且是台灣的銀行間價格，比紐約中價更接近牌告。
- **後端（只新增欄位，既有欄位不變）：**
  - 新增 `backend/app/modules/fx/cbc.py` 與快照 `history_usd_cbc.json`（2021-11-01 起約 1,255 筆，資料至 2026-12-03），demo 不依賴網路。手動更新：在 `backend/` 下 `python -m app.modules.fx.cbc`。
  - `GET /fx/history` 會呼叫 `rates.refresh_history`：每 6 小時最多向央行重抓一次（5 秒逾時），失敗就用快照。重規劃與 D 的交易中只讀已載入的資料，不連網（同 C 對牌告的做法）。`FX_HISTORY_REFRESH=off` 可關閉。
  - `rates.get_history`：**不平移**，`ask = 收盤 ＋ 目前基準買賣價差的一半`、`bid = 收盤 − 一半`，換成銀行賣出價估計。新增欄位 `source`（`cbc`／`synthetic`）、`series`、`source_url`、`data_until`、`downloaded_at`，點另附 `mid`。`is_mock=false`。沒有快照時照舊用合成序列平移。
  - 新增 `rates.history_for(rate, currency, days)`，router 與 `service.ranges_for` 共用。`GET /fx/history` 的 `days` 上限 260 → 1500。統計區間仍只用最近 60 個營業日（`DEFAULT_RANGE_WINDOW` 不變），所以區間與換匯計畫的上下限改由真實資料算出。
  - 測試：`tests/conftest.py` 設 `FX_HISTORY_SOURCE=synthetic`，C 既有測試的數字不變；新增 `tests/unit/test_cbc_history.py`（日期轉換與空值、快照長度、收盤＋半價差、重抓與 6 小時節流、重抓失敗用快照、切換開關）。
- **走勢圖（`FxPage.tsx` 的 `Chart`、`fx.css`）：**
  - 期間按鈕：1 週、1 個月、3 個月（預設）、6 個月、1 年、5 年。資料是每個營業日一筆，所以沒有「1 日」。前端一次取 1500 天，切換期間不再打 API。
  - 一直顯示縱軸（匯率刻度與格線）與橫軸（日期）。
  - 滑鼠移到圖上：垂直虛線＋圓點，提示框顯示日期、賣出價估計與央行收盤價。
  - P10–P90 色帶只畫在統計區間的期間（近 60 營業日）；目前報價（各行牌告平均）以虛線加數字標示。圖說附資料來源連結與資料截止日。
- **不在這次範圍：**其他幣別（央行這份只有美元）；行動裝置的觸控提示（目前只處理滑鼠）；換匯策略本身（分批規則）沒有改。

## C｜Agent 改用 Bedrock 純文字工具迴圈（C 提案，待 D 審查）

- **提案人／審查**：C（Rita）提出；D 審查 Gateway 使用方式與送往 AWS 的資料範圍，A、B 確認工具結果欄位可以送出。
- **變更**：`C_AGENT_LLM=enabled` 且 `BEDROCK_MODE=aws` 時，`configured_reasoner()` 改回傳 `TextToolReasoner`，取代只送固定提示的 `DemoExplanationReasoner`。所有事件類型都會用到，不再只限匯率事件。模型用 JSON 文字選擇唯讀工具（`{"call": [...]}`），伺服器執行 allowlist 內的工具後，把結果以文字回傳，最後由模型寫說明（`{"explanation": "..."}`）。
- **為何用純文字**：D 的 `AwsBedrockProvider` 只放行 `text` 區塊，Converse 原生的 `toolUse`／`toolResult` 會被拒絕。這個做法**不需要修改 D 的程式碼**。原生的 `GatewayReasoner` 保留給離線測試；等 D 放行那兩種區塊後即可切換。
- **送往 AWS 的資料**：事件類型、風險偏好、事件細節（示範匯率前後值），以及伺服器從資料庫算出的工具結果：款項名稱／幣別／淨額／期限、外幣分配與缺口、匯率、統計區間、換匯步驟、現金流檢查、華南模擬報價差額。全部來自 Demo 合成資料；每個工具結果截斷在 4,000 字以內。`synthetic=True` 只由伺服器端的 reasoner 設定，client 的欄位不會變成這個標記。**風險：**如果有人在 AWS 模式下手動輸入真實款項，這些資料也會被送出。所以 AWS 模式只在 D 協調的 Demo 時段、由團隊成員操作合成資料時開啟。
- **安全界線（不變）**：金額全部由確定性工具計算；必要工具無論模型選了什麼都會補跑；allowlist 以外的工具名稱（包含交易類）一律拒絕；說明中只要有工具結果裡沒出現的數字，就改用模板；格式錯誤或用完輪數就退回規則式說明，不影響重新規劃本身。每個事件最多 3 輪（3 次請求），一律經過共用 Gateway 的 1.1 秒間距與佇列。
- **相容性**：API、資料表、契約都不變。`reasoner` 欄位值維持 `bedrock`／`bedrock→deterministic`。前端標籤從「Bedrock 示範提醒」改為「AI 說明（Bedrock）」。
- **驗證**：`tests/integration/test_fx_agent_api.py` 以腳本 Gateway 測試正常迴圈（含程式碼框 JSON、未知／交易工具被拒、只送 text 區塊、`synthetic=True`、必要工具補跑），以及三種退回情況：亂編數字、非 JSON、用完輪數。後端全套 314 passed、6 skipped。**尚未實際呼叫 AWS。**
- **B 確認（2026-12-04）：同意 B 的工具結果可以送出。**`read_funding_allocation` 只有款項 id、帳戶 id、幣別、金額與缺口；`check_cashflow` 只有各月台幣合計與缺口，都不含帳號、銀行名稱或帳戶暱稱。同意 C 的條件：AWS 模式只在 D 協調的 Demo 時段、以合成資料操作時開啟。
- **B 提醒 C、D（2026-12-04 11:40）：目前 Demo 環境沒有開 AI 說明，錄影前請開啟並驗證。**B 查了正在跑的 AWS 模式 API：`BEDROCK_MODE=aws`，但沒有設 `C_AGENT_LLM`；`agent_runs` 共 26 筆，`reasoner` 全是 `deterministic`，一次都沒有走過 Bedrock。影片 115–145 秒若要呈現「AI 通知舊值→新值」，請：
  1. D 在協調好的 Bedrock 時段，於 API 環境加上 `C_AGENT_LLM=enabled` 後重建 API（全隊同一時間只跑一個 Bedrock 程序，1 RPS 以內）。
  2. C 觸發**新的**事件（重送同一事件會沿用舊結果），確認畫面顯示「AI 說明（Bedrock）」、API 回應的 `reasoner` 為 `bedrock`，「AI 通知」頁的 Agent 執行紀錄列出模型選的工具。
  3. 錄影請用乾淨帳號：今天測試帳號留有 USD 33.5 的模擬匯率事件，會讓走勢圖的「目前」虛線停在 33.5。

## 2026-12-04｜B 代改：智慧換匯加上匯率預測區間（已併入 main，請 C 事後審查）

- **為什麼：**B 的使用者希望智慧換匯不只呈現歷史，也參考專業機構對美元兌台幣的看法。這會改變 C 原本「不預測」的定位，先在分支 `fx-forecast` 開發。分批策略、付款比較排名都**不使用**這個預測，只是顯示與說明。
- **資料來源（都是公開資料，附來源連結與發布日）：**
  - 玉山銀行「外匯市場每日評析」（[頁面](https://www.esunbank.com/zh-tw/article?id=forex/daily/esunfxdaily)）：每營業日早上約 9 點的 PDF，取「今日匯率預測」USD/TWD 區間（12/04 為 32.880–32.960）。API 每 3 小時最多抓一次（5 秒逾時），抓不到用 repo 快照。
  - ING THINK [FX forecasts](https://think.ing.com/forecasts/)（11/12 更新）：USD/TWD 季末 4Q26 32.50 → 4Q27 31.50 → 4Q28 30.60。
  - MUFG Research [December 2026 Monthly FX Outlook](https://www.mufgresearch.com/fx/monthly-foreign-exchange-outlook-december-2026/)（12/01）：Q1 2027 32.70 → Q4 2027 31.80。
  - 機構數字手動整理在 `backend/app/modules/fx/forecast_usd_sources.json`，機構改版時手動更新（不爬網站）。
- **算法（`backend/app/modules/fx/forecast.py`，全部確定性計算，不用 LLM）：**
  - 起點：今天有玉山預測就用玉山區間中點，否則用最新央行收盤。
  - 中心線：每家機構從它發布時的現價線性內插到各季末，只取「相對今天的變動比例」套在起點上，再平均；超過該機構最後一個預測點就不再使用（不外推）。
  - 區間：取較寬者——(a) 近 250 營業日日波動算出的 **50% 區間** ±0.674·σ·√h；(b) 兩家機構中心值分歧的一半。今天這一點直接用玉山的區間。
  - 為什麼是 50% 不是 80%：80% 區間 3 個月後約 ±0.77 元，太寬沒有參考價值；50% 區間 3 個月約 ±0.40 元、6 個月約 ±0.57 元。用央行 5 年資料回測 50% 區間的實際命中率：1 個月 46%、3 個月 43%、6 個月 49%，與標示相符。畫面標明「50% 區間・非保證」。
  - 與走勢圖一致，畫面上的數字是銀行賣出價估計（中價＋目前買賣價差一半）。
- **API 與畫面：**新增 `GET /api/v1/fx/forecast?currency=USD&days=126`（只加不改）。走勢圖在「今天」之後延伸藍色虛線（中心）與藍色色帶（50% 區間），長度與所選期間相同（最多 1 年）；滑鼠移到預測段顯示中心與區間。圖下新增「匯率預測區間」：今天、1／3／6 個月、1 年後的中心與區間，以及來源清單。
- **依賴：**後端新增 `pypdf==5.4.0`（讀玉山 PDF），API 映像要重建。
- **測試：**`tests/unit/test_fx_forecast.py`（玉山 PDF 解析、起點與連續性、中心線與寬度、機構到期不外推、過期玉山不用、週末往回找、抓取失敗用快照、真實快照 3 個月區間小於 1 元、API）。`tests/conftest.py` 設 `FX_FORECAST_REFRESH=off`，測試不連網。全套 401 passed、10 skipped。
- **併入（2026-12-04）：**B 的使用者確認做法後決定併入 main。**C 可以調整或還原**；另請 C 決定是否讓 Agent 的說明引用預測區間（目前沒有）。C.md「不得宣稱預測」的界線維持在：畫面標明「50% 區間・非保證」，分批策略與付款排名不使用預測。
## 2026-12-04｜B 代改：總覽頁串接全部模組、精簡前端說明文字（請 D、A、C 事後審查）

- **為什麼由 B 改：**總覽原本只讀 `/demo` 固定示範資料，沒有串到各模組；提交在即，B 的使用者決定先改。**各 owner 可調整或還原。**
- **總覽（新增 `frontend/src/features/dashboard/`，取代 `main.tsx` 的 `FixturePage`）：**只讀現有 API，沒有新增後端。
  - 上方一列：待付款筆數與最近截止日（A `/obligations`）、可用資金（B `/funding/summary`）、台幣缺口（B `/cashflow`）、美元賣出價與換匯批數（C `/fx/plans`）、未讀通知（C `/notifications`）。每格點了到對應頁。
  - 「繳費進度」：每筆款項一列五格，**繳費文件（A）→ 資金（B）→ 付款方式（B）→ 換匯（C）→ 付款（D）**，顯示已完成／待辦。資金與付款方式讀 `/obligations/{id}/options`（已選方案優先，否則顯示排名第一的建議）；換匯讀該筆款項的下一批；付款依 A 的狀態（已匯出／已收款），方案是華南時導向華南匯款草稿。
  - 有未讀通知時列出最新 3 則。
- **精簡說明文字（只改前端字串，不改 API）：**各頁標題下的介紹縮成一句；付款方案頁「你已有的外幣」改成預設收合、內容縮短，底部說明改為「依台幣總成本排名，華南不置頂」；智慧換匯頁拿掉「外幣不跨行轉帳…」段落與歷史區間免責句，走勢圖來源縮成一行，模擬匯率說明縮短；資金頁分配說明、帳戶表單提示、A 的上傳說明各縮成一句。
## D｜隔離 Demo 文件重放

隔離 Demo 依合成 PDF manifest 的 SHA-256、檔案大小及 MIME 比對 01–06、11–16 和 07 電匯樣本，將既有預期 JSON 交給 A 的匯入與人工確認流程。頁面標示固定結果。影響 D 的隔離啟動入口、共用頁面提示及 Demo 驗收；A 的 API 與實際 AWS 抽取流程照既有契約，無資料遷移。測試含多份上傳、未登錄檔案，以及單筆款項到 H2/H3/H4。

## 2026-12-04｜B 代改：主程式串接華南匯款草稿（H2／H3），跨行模擬帳戶對應真實銀行（請 D 事後審查）

- **為什麼由 B 改：**D 的真實草稿流程（H2 建立／確認、H3 交易進度）原本只在 `run_h2_review.sh` 的隔離環境啟用，平常的畫面跑的是固定 USD 1,000 的離線演練，無法跟款項、付款比較、換匯計畫串起來。提交在即，B 的使用者決定先接上。**D 可以調整或還原。**
- **改了什麼：**
  - `backend/alembic.ini` 的 `version_locations` 加上 `app/modules/huanan/migration_proposals`，主資料庫會跑 D 的 `0009_huanan_mock_drafts`（檔案沒有搬動，D 的 migration 測試照舊）。
  - `backend/app/main.py` 掛上 `draft_router`（`/api/v1/huanan/drafts`、`/drafts/{id}/confirm`、`/transactions`），與審查環境相同，但使用真實時鐘（報價有效至 2027-02-01）。`tests/contract/test_huanan_draft_router.py` 的「主程式不掛路由」改成「已掛上」。
  - 華南頁一律用 `DraftFlow`（不再看 `VITE_HUANAN_DRAFTS_ENABLED`），可用 `/huanan?obligation=<id>` 指定款項；`DraftDemo` 檔案保留未刪。
  - 總覽第 5 步連到 `/huanan?obligation=<id>`，並讀 `/huanan/transactions` 顯示「已模擬匯出／待核對／已收款」。
- **建立草稿的前提（D 既有規則，沒改）：**已連結模擬華南；在付款方案選定**華南（模擬優惠）**；款項有文件來源與收款人、銀行代碼、帳號、參考編號（手動款項會被 `RECIPIENT_UNVERIFIED` 擋下）；需要換匯時換匯計畫是最新版本；華南台幣足夠付 `new_cash_twd`。
- **跨行模擬帳戶（B 自己的模組）：**`MOCK_BANK_A`／`MOCK_BANK_B` 原本沒有 `bank_id`，付款比較用不上。改為對應元大（台幣＋美元活存）與玉山（台幣活存＋信用卡），帳戶有暱稱與 `bank_id`，比價會列出該行電匯、元大的美元也能先用。代碼不變，既有測試照舊。資金頁「跨行連結（模擬）」欄位縮窄。

## B 代改：華南草稿的錯誤訊息分情況說明（請 D 事後審查）

`frontend/src/features/huanan/draftApi.ts` 原本不管什麼原因都顯示「請先到付款方案選定或更新華南方案」。使用者選了信用卡（例如只收卡的 Express courier fee）也看到這句，以為沒選到。改為分四種情況：這筆沒有華南電匯方案、還沒選、選的不是華南電匯（顯示選了哪個）、匯率或資金已更新需重選。判斷條件不變，只改訊息。

## B 代改：使用者確認已付款會扣帳戶餘額（請 A、D 事後審查）

原本把款項改成「已匯出」只會移出規劃，帳戶餘額不變，那筆錢會被重新分給其他款項（重複計算）。新增 `POST /api/v1/obligations/{id}/paid`（B）：

- 依選定的付款方式扣款：既有外幣扣分配給這筆的外幣帳戶（最多到 `existing_fx_used`）；「這次要拿出的台幣」刷卡扣該卡可用額度，其他方式先扣付款銀行的台幣帳戶，不夠再扣其他台幣帳戶。
- 扣款、款項狀態改 `sent`、資金版本 +1 在同一個交易；commit 後通知 C 重新規劃。沒選方案回 409 `SELECTION_REQUIRED`，已付過回 409 `ALREADY_PAID`。
- 總覽第 5 步：選華南電匯 → 華南草稿；選其他方式 → 「我已付款」按鈕；已付款顯示「已付款・已扣帳戶餘額」，待付款筆數不再算它。
- D：`DraftFlow` 確認模擬交易成功後呼叫這個端點，華南匯出即視為已付款。
- A：繳費管理的狀態下拉仍可手動改狀態，但不會扣款；要扣款請用總覽的「我已付款」。

## B：付款方案改以「同一天付款」比較（含 D 的優惠期限，請 D 事後審查）

付款方式和付款時間分開決定：付款方案只比「用什麼付」，所有方式都假設在同一天（電匯最晚匯出日）付款；「什麼時候換匯」交給智慧換匯與匯率預測。理由：

- 匯率在換成外幣的那天鎖定（電匯是買外幣那天、刷卡是清算日），到那天前的匯率波動每種方式都一樣，不影響排名；放進排名等於拿預測當成本。
- 刷卡：同一天刷卡，卡費晚幾週才用台幣繳，這段台幣活存利息算進成本（原本從今天起算，會和不計等待利息的電匯不一致）。
- 優惠期限早於最晚匯出日（華南模擬優惠到 2027-01-31）：要提早付款，提早天數的台幣利息＋動用既有外幣的外幣利息算進成本，最晚匯出日改成優惠期限。`huanan/quotes.py` 的 `OFFER` 加上 `valid_until: "2027-01-31"`（B 代改）。
- 拿掉電匯的「不急著付…晚付多領利息」說明（等待對每種方式都一樣）；刷卡說明加上「只能在刷卡那天一次鎖定，不能分批換」。

## B 代改：匯率事件通知的「之前」報價（請 C 事後審查）

彩排時通知寫「USD 賣出價由 32.0 變為 33.4」，但表格是 33.0973 → 33.4：`previous_rate` 沒有前一筆事件時退回 fixture 32.0。`agent/orchestrator.py` 的模板改用這次比較表「賣出價」那一列的舊值（上一份計畫實際用的報價），沒有才用 `previous_rate`。結尾「匯率區間只描述過去波動，不是預測」改成「匯率預測區間僅供參考、不保證」，因為智慧換匯已有預測區間。
