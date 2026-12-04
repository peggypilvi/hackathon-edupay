# 開發進度

每位 owner 於同一個修改中更新自己的任務 checklist 及下表對應功能。記錄 PR 或提交、驗證命令與結果，並寫明下一個待整合的依賴。實作狀態可用「待做／骨架／開發中／可獨立驗證／已整合」。只有實際串接並通過驗收才標「已整合」。

| 功能 | Owner | 實作狀態 | Mock 狀態 | API 完成度 | 待整合 |
|---|---|---|---|---|---|
| 共用骨架 | D | 可執行 | Dashboard 唯讀合成資料 | `/health`、`/dashboard`、`/demo/status`、`/session`、`/demo/link-huanan` 可用 | 華南 UI 已接 session；A/B 已透過 `attach_session_user` 接上 session |
| F1 文件匯入與確認 | A | 可獨立驗證 | 預設 Mock；AWS 模式下只有 D 白名單（manifest 中 B 的 `b_student_exchange` 01–06 與 A 的 `a_demo` 11–16）的 PDF 送 Bedrock，其他上傳走人工輸入；一鍵切換見 `scripts/aws-demo/` | import/confirm API 已實作；確認後自動請 C 重規劃（`document_confirmed`）；確認時鎖款項列；抽取清理規則 17 條；2026-12-03 AWS PDF 實測（最新一版）：`a_demo` 6/6 通過，B 的 01–06 為 4/6（01、02、04、05；最初 2/6，舊 prompt 0/6） | B 的 03（多建 500 抵扣）與 06（補助通知自建學費）用 prompt 修不掉，需決定是否換較強模型或在確認頁提醒；待 D 事後審查 `a_demo` 白名單代改；待 C 事後審查 `test_fx_agent_api.py` fixture 修改；D 回覆 A 對白名單的三點意見 |
| F2 繳款總覽 | A | 已整合 | 合成款項可人工輸入 | obligations/incomes/status API 已實作；已使用 B 選定方案到帳工作日計算最晚匯出日；未選／取消／revision 過期會回退；新增 `PATCH /obligations/{id}` 編輯款項（待審查） | 編輯款項待 D 審查（B、C 已同意；編輯後送 `obligation_edited` 已實作）；新增 `DELETE /obligations/{id}` 刪除待繳款項，以及單筆抵扣與收入的編輯、刪除（皆待 B／C／D 審查） |
| F3 跨行資金 | B | P0 可驗收：API＋「資金與現金流」頁；帳戶可編輯、卡片與定存細節、保留金額；資金版本與給 D 的快照 | 華南模擬帳戶 API（HNCB）＋合成 Mock 銀行 A/B | `/accounts`、`/connections`、`/funding/summary` 可用；帳戶變更送 C `funding_changed`（回應 `plan_update`） | D H2 接 `funding_snapshot` |
| F4 現金流與缺口 | B | P0 可驗收：外幣分配／待換金額、12 個月現金流表（缺口、預期收入情境、C 的換匯步驟）已上畫面 | 匯率用 C `get_rates`（fixture＋示範事件）與 C 歷史區間 | `/funding/allocate`、`/cashflow`（含 `fx_plan`、`rates`）可用 | 已接 C 匯率、區間、換匯步驟 |
| F5 付款比較 | B | P0 可驗收：「付款方案」頁排名、費用明細、不可行原因、華南誘因卡片；可選定方案；各銀行官網牌告與收費表 | 元大、玉山牌告自動更新（真實）；收費與卡片附來源與核對等級；信用卡／第三方仍用 C 的示範匯率 | `/obligations/{id}/options`、`PUT/DELETE /obligations/{id}/selected-option` 可用 | D H2 用選定快照；正式費率表（C 匯率已接） |
| F6 換匯策略 | C | 可獨立驗證：「智慧換匯」頁（報價、合成歷史 P10–P90、三種風險偏好試算／儲存、示範匯率事件） | 基準改為 B 的各行官網牌告平均（抓不到退回 fixture）＋使用者示範匯率事件；歷史改用央行銀行間收盤匯率（收盤＋目前價差的一半，每 6 小時重抓、離線用快照；B 代改，待 C 審查） | `/fx/rates`、`/fx/history`、`/fx/plans`、`/demo/fx-event` 可用；換匯步驟標示 B `exchange_bank` 指定的銀行，刷卡款項不排批次 | B 已改用 C `get_rates`、歷史區間與 `get_fx_steps`；C 已用 B `market_rate`、`exchange_bank` |
| F7 重規劃與通知 | C | 可獨立驗證：「AI 通知」頁（舊值→新值、建議行動、Agent 工具紀錄）；文件補助與匯率變動兩情境 SQLite 端到端測試通過 | 預設 deterministic；開啟後以 D Gateway 跑 Bedrock 純文字工具迴圈（模型選工具、看工具結果寫說明，金額仍由工具計算），腳本 Gateway 已驗證正常與退回結果。真實 AWS 驗收待 D 協調、資料範圍待 D 審查（`C_AGENT_LLM` 預設關閉） | `/agent/replan`、`/agent/replan/pending`、`/agent/runs`、`/notifications` 可用；去重、STALE_REVISION、失敗重試 | Postgres migration `0006_fx_agent` 待 D 確認順序；B 帳戶變更已送 `funding_changed`；B 已接上 `selection_changed`；`obligation_edited` 待 A 接上 |
| F8 付款追蹤 | A | 可獨立驗證 | 合成款項 | 手動狀態 API 已實作、revision 檢查；繳費總覽依狀態分為待繳、已匯出待收款確認、已繳清（匯出不代表收款） | 與 D 的 H3 模擬交易同步做整合驗收（H3 以 A 的已收款狀態為準）；A 已同意 H2 確認後狀態維持原值；文件確認已加列鎖（PostgreSQL 驗證），D 在 H2 確認已使用 `lock_obligation`，在隔離 PostgreSQL 驗證抵扣與確認的先後順序 |
| H1 華南報價 | D | 可獨立驗證 | USD 模擬優惠、資格與費用明細 | `/huanan/quotes/{obligation_id}` | 已用 B 成本引擎；H2 草稿與比較頁優惠串接待整合 |
| H2 模擬換匯／匯款 | D | 開發中：已有 A/B/C 草稿快照、確認交易內使用 B 資金鎖、PostgreSQL 儲存原型與離線畫面 | 合成案例及記憶體測試替身 | A–D HTTP 與 Chrome 在隔離 PostgreSQL 通過；共用前端預設離線示範 | 候選遷移與同款項防重複通過，待審查；A 的款項鎖已接入並驗證；確認 C 計畫及 B 選定方案併發一致性、啟用共用路由與前端後複驗 |
| H3 交易同步 | D | P1 可獨立驗證：華南頁自動讀取匯出與收款狀態 | 比對 A 款項與 H2 模擬紀錄 | `GET /huanan/transactions` 隨 H2 隔離路由啟用，僅限已連結帳戶 | 隨 H2 共用環境驗收與啟用 |
| H4 資金專區 | D | P1 華南頁顯示逐筆應繳、可配置資金與缺口 | 使用已授權華南模擬存款，沿用 B 同幣別配置 | `GET /huanan/funding-zone`，僅限已連結的模擬華南帳戶 | 共用環境發佈 |

離線介面的案例與驗證方式見 [contracts/README.md](../contracts/README.md)。各業務路徑的規格見 [API.md](API.md)，都使用 `/api/v1` 前綴。

AWS 共用基礎設施由 D 維護。Gateway Mock、佇列、重試及快取已有離線驗證；舊的 `hackathon` profile 曾以非金融合成文字在 us-west-2 測試 Claude Haiku 4.5 成功（見 AWS_SETUP），不能代表 A 新 profile 已驗證。A 確認新 Sandbox Region 為 us-west-2，合成財務文件開發／測試已獲主辦方允許；A 的新 profile、模型可用性與可信 fixture 文件推論路徑仍待驗證／D 整合。A/C 使用 [Agent 設計](AGENT_DESIGN.md) 接入。
AWS 共用基礎設施由 D 維護。Gateway Mock、佇列、重試及快取已有離線驗證。AWS adapter 已以非金融合成文字在 Sandbox 實測 1 次成功（us-west-2，Claude Haiku 4.5；見 AWS_SETUP），Region／主要模型與合成金融資料規則待確認；A/C 使用 [Agent 設計](AGENT_DESIGN.md) 接入。

D 可用 [Demo 操作](DEMO.md) 重建乾淨環境並自動驗收。隔離 PostgreSQL 305 項通過，Chrome 已驗證補助重算、匯款草稿及異常情境。CI 步驟已更新，遠端執行與共用 H2 啟用仍待團隊。

隔離 Demo 已接合成 PDF 固定結果重放。Chrome 驗證 01–06 批次匯入、07 建立 USD 3,000 草稿，以及補助重算與華南付款。詳見 [Demo 操作](DEMO.md)。
