# 開發進度

每位 owner 於同一個修改中更新自己的任務 checklist 及下表對應功能。記錄 PR 或提交、驗證命令與結果，並寫明下一個待整合的依賴。實作狀態可用「待做／骨架／開發中／可獨立驗證／已整合」。只有實際串接並通過驗收才標「已整合」。

| 功能 | Owner | 實作狀態 | Mock 狀態 | API 完成度 | 待整合 |
|---|---|---|---|---|---|
| 共用骨架 | D | 可執行 | Dashboard 唯讀合成資料 | `/health`、`/dashboard`、`/demo/status`、`/session`、`/demo/link-huanan` 可用 | 華南 UI；A/B 端點已透過 `attach_session_user` 接上 session（`peggy`，待 D 確認） |
| F1 文件匯入與確認 | A | 可獨立驗證 | Gemini `gemini-3.1-flash-lite` 合成 PDF live test 通過並驗證 `ImportDraft`；AWS Nova Lite on-demand TPM 為 0 | import/confirm API 已實作；需 D session | C 事件消費、D session 串接與正式文件驗收 |
| F2 繳款總覽 | A | 開發中 | 合成款項可人工輸入 | obligations/incomes/status API 已實作；需 D session | 接 B 到帳日與整合驗收 |
| F3 跨行資金 | B | 開發中：DB 表、帳戶 CRUD、Mock 連結／撤銷、資金總覽 API 已實作 | 合成 Mock 銀行 A/B | `/accounts`、`/connections/mock`、`DELETE /connections/{id}`、`/funding/summary` 可用（session 已接） | D session 寫入 `request.state.user_id`；前端頁面 |
| F4 現金流與缺口 | B | 開發中：`GET /cashflow` 已接 A 款項與收入 | 匯率暫用 fixture | `/cashflow`、`/funding/allocate` 可用（session 已接） | C 匯率區間與換匯步驟；前端頁面 |
| F5 付款比較 | B | 開發中：`GET /obligations/{id}/options` 已接 A 款項（費率為模擬值） | 匯率暫用 fixture | 可用（session 已接） | C 匯率、D 優惠（`offers`）；正式費率表；前端頁面 |
| F6 換匯策略 | C | 頁面骨架 | Dashboard 匯率與離線計畫 | 契約 | 使用 B 缺口與期限 |
| F7 重規劃與通知 | C | 頁面骨架 | 離線重規劃及過期版本案例 | 契約 | A/B/D 事件與服務 |
| F8 付款追蹤 | A | 開發中 | 合成款項 | 手動狀態 API 已實作、revision 檢查 | D session、狀態整合驗收；匯出不代表收款 |
| H1 華南報價 | D | 頁面骨架 | 離線報價案例 | 契約 | 使用 B 成本引擎 |
| H2 模擬換匯／匯款 | D | 待做 | 離線草稿及拒絕案例 | 契約 | 接 A/B/C 資料、人工確認與防重送 |
| H3 交易同步 | D | 待做（P1） | 待補 | 契約 | 對照 A 款項與 D 模擬交易 |
| H4 資金專區 | D | 待做（P1） | 待補 | 待定 | 接 B 資金配置 |

離線介面的案例與驗證方式見 [contracts/README.md](../contracts/README.md)。各業務路徑的規格見 [API.md](API.md)，都使用 `/api/v1` 前綴。
