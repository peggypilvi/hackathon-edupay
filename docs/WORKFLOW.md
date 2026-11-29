# 四人協作
| 成員 | branch | 專責路徑 |
|---|---|---|
| A | feat/document-payment | backend/app/modules/documents,payments；frontend/src/features/documents,payments |
| B | feat/open-finance | backend/app/modules/funding,optimizer；frontend/src/features/funding,optimizer |
| C | feat/fx-agent | backend/app/modules/fx,agent；frontend/src/features/fx,agent |
| D | feat/huanan-integration | backend/app/modules/huanan；frontend/src/features/huanan；共用架構 |

D 開始時先提交可跑空 app、依賴鎖定、router registry、DB baseline、共用 UI、環境設定及啟動 README；所有人從 develop 最新版建立分支。D 未完成前可用獨立 fixtures 寫純函式／規格測試，不需等待。

```sh
git switch develop
git pull --ff-only origin develop
git switch -c feat/YOUR-MODULE
# 修改自己的模組後
git add <your-files>
git commit -m "feat: describe change"
git push -u origin feat/YOUR-MODULE
```
開 PR → develop，至少一名 reviewer；不要直接 push main/develop。每天兩次同步；衝突找 owner；禁止 force push 共用分支、提交 secrets 或改別人的模組未通知。DB migration 由各 owner 撰寫，D 確認順序與唯一 revision（必要時 merge heads）。共用 registry / types / lockfile 由 D 管理，其他人提需求或 PR。

## 時程（依已知競賽窗口，待核對規則）
- 12/1 21:00：確認技術及 contract、建立 scaffold、分配 issue。
- 12/2 中午：各模組 fixture/API contract 可用；晚上：P0 模組獨立驗收。
- 12/3 上午：完整資料流第一次串接；晚上：feature freeze，P1 未完成就放棄。
- 12/4 上午：錯誤處理、部署、整合驗收；下午彩排及備份，17:30 前提交（建議 16:30 完成）。

## Definition of Done
API contract 一致、前端有 loading/error/empty、至少 happy path + failure test、沒有秘密、所有模擬明示、README 說明如何驗收。PR 包含畫面/測試結果/未完成事項。D 負責整合但每人修自己的 bug；C 負責重規劃整合、A 負責 demo 文件、B 負責計算驗證、D 負責部署；講稿與彩排全員共同確認。
