# 共用契約與離線 Mock

[API](../docs/API.md) 和 [資料格式](../docs/DATA.md) 是共用契約。`examples.json` 與 `mock_cases.json` 是可執行的代表案例，完整路由及欄位以共用契約為準。合成資料共用 [demo fixture](../fixtures/demo.json)。

| Owner | 模組 | 可用案例 |
|---|---|---|
| A | documents、payments | `document_import`、`obligations`、`confirm_stale` |
| B | funding、optimizer | `accounts`、`allocation`、`options`、`option_missing` |
| C | fx、agent | `rates`、`replan`、`replan_stale` |
| D | huanan | `session`、`quote`、`draft`、`confirm_stale` |

從根目錄執行 `make test-mocks`。只需 Python 3.12+ 和 Make。四組均可在其他服務未啟動時讀取案例，注入本組的 service double 或 HTTP 測試替身。

```sh
PYTHONPATH=backend python3 - <<'PYTHON'
from app.shared.mock_cases import load_mock_case

case = load_mock_case("B", "allocation")
print(case.method, case.path, case.status)
print(case.body)
PYTHON
```

`load_mock_case(owner, name)` 回傳新的 `MockCase(method, path, status, body)`。同一 endpoint 的成功與失敗以名稱切換。測試可修改回傳值來驗證自己的 UI、service 或錯誤處理，其他測試仍取得原始 fixture。前端測試可在根目錄以同一 loader 取得 JSON body，再餵給 fetch stub。

這些案例固定回傳資料，無須真實文件、憑證、資料庫或外部連線。案例不做請求驗證、計算、狀態寫入或交易提交，也沒有註冊進 FastAPI。實際可呼叫的路由見 [進度](../docs/PROGRESS.md)。跨組案例若有相容性或金額語義變更，先依 AGENTS.md 記錄影響並取得審查。
