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
- **審查結果：** 待 A、D 確認；`peggy` 分支（PR peggypilvi/hackathon-edupay#2）。

## 待確認
- Confirm allowed AWS services, Bedrock model/region, competition rules and whether bank sandbox exists.
- Confirm deployment target and runtime dependency upgrade strategy.
- Obtain original simulated documents 01–06 and reconcile expected USD 22430 / two TWD incomes with actual fixture. Current synthetic example is intentionally smaller.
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

## 共用前端主題改版：參考華南官網風格（C 提案，待 D 審查）

- **提案人／審查**：C（Rita）提出，需 D 審查共用版面；A、B 確認各自頁面顯示正常。
- **影響範圍**：只改共用檔 `frontend/src/app/styles.css`（主題 token、按鈕、首頁）、`frontend/src/layouts/AppShell.tsx`（左側選單改為頂部導覽列＋頁尾）、`frontend/src/app/main.tsx` 的 `Landing`；以及 C 自己的 `features/fx/fx.css`、`FxPage.tsx`。**沒有改 A/B/D 的模組檔案**、API、資料表或金融規則。
- **視覺規格**：主色 `#b3000e`（hover `#df0011`）、淡紅 `#ffeff0`、文字 `#141a26`、次要文字 `#565656`、底色 `#f4f4f4`、邊框 `#dee2e6`；卡片圓角 1rem＋淡陰影；膠囊形按鈕；頂部白色導覽列，選中項目紅字＋3px 紅底線。參考華南官網的配色與元件風格。頁尾標示「黑客松原型，資料皆為模擬」。
- **相容性**：各模組沿用 `--accent`、`--line`、`--muted`，會自動換成新色。全域按鈕規則用 `:where()`（優先度 0），模組自訂的按鈕 class（`.b-link`、`.b-secondary`、`.a-secondary`、`.draft-secondary`）維持原樣，只有沒有 class 的主要按鈕會有 hover 陰影。舊的全域 `aside`／`nav`／`header` 選擇器已移除，`ComparisonPage` 的 `<aside>` 不再被套上側欄樣式。
- **字級**：`html { font-size: 112.5% }`（基準 16px → 18px）。各模組都用 rem，所有頁面文字與間距會一起放大，請 A/B/D 確認版面沒有擠壓。
- **首頁卡片**：7 張，標題直接取導覽列 `views` 的頁面名稱，圖示放在 `frontend/src/assets/icons/`（每張約 5KB）。
- **品牌更名（2026-12-02）**：前端顯示名稱改為 **PayPilot AI**（導覽列、首頁主標、頁尾、瀏覽器分頁標題與 favicon），使用自製指南針＋信用卡標誌 `frontend/src/assets/paypilot-logo.webp`。移除頁首「模擬模式」標籤；模擬標示改由頁尾及各頁的「模擬資料」標籤呈現。B 的 `FundingPage.tsx` 同意文字與 docs 內的 EduPay 名稱尚未更改，需 owner 決定。
- **導覽列（2026-12-02）**：仿華南官網導覽列：淺灰底、選單靠右、選中項目紅字＋圓角紅底線、右側深紅膠囊「網銀登入」按鈕。品牌區只放組員提供的華南銀行標誌圖檔（`frontend/src/assets/hncb-logo.png`）；使用真實商標僅限黑客松提案原型，正式公開或部署前須取得華南授權。「網銀登入」只連到 D 的華南金融服務頁，使用既有的同意式模擬連結，**不建立登入表單、不要求網銀帳號或密碼**。
- **首頁主視覺（2026-12-02）**：移除「AI Banking Agent × Open Finance」標籤；主標「PayPilot AI」使用 Orbitron 字體（SIL OFL 1.1，字檔內嵌於 `frontend/src/assets/fonts/`，離線也能顯示）並有緩慢光澤動畫；去背後的指南針圖示放在標題右側並輕微浮動（`prefers-reduced-motion` 時停止動畫）。
- **首頁嵌入華南官網情境（2026-12-02）**：新增 `frontend/src/layouts/HncbSiteNav.tsx`，只用在首頁：仿官網兩層選單（主選單「個人金融」選中、子選單「各類服務」選中）與麵包屑，「各類服務」下拉沿用官網分類並在「其他服務」加入 **PayPilot AI 海外繳費規劃（NEW）**，示意產品在官網的位置。官網選單項目僅為示意、不連到真實華南網站；只有 PayPilot 與網銀登入（D 的同意式模擬連結）可點。工作區各頁維持原導覽列。
- **驗證**：`npm run build` 通過；以 headless Chrome 截圖檢查首頁、智慧換匯、付款方案（1400px）與 500px 窄螢幕版面，無水平溢出。A/B/D 有資料時的頁面請 owner 在 PR 中確認。
