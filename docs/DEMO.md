# 一分鐘 Demo 與共同 fixture
主角：未開華南帳戶的交換學生。展示 AI 能理解變更、跨行資金能用、華南有合理交易入口。
| 秒 | 畫面 | Owner |
|---|---|---|
| 0–12 | 上傳帳單及訂金，AI 建立學費 16330 USD | A |
| 12–23 | 已有他行 USD 5000 與台幣資金；展示待換額及付款比較 | B |
| 23–38 | 新補助 USD 2000 → 學費 14330；Agent 更新資金、方案、換匯計畫；可加匯率事件 | C/A/B |
| 38–52 | 華南專屬報價（明示模擬）及與其他方案差額；選擇模擬連結 | D |
| 52–60 | 預填匯款草稿並確認模擬送出；顯示雙方價值 | D |

備用：預先匯入資料，若 LLM latency 高，用已確認的抽取 fixture 重放，明示非即時推論。仍需現場展示至少一個真實重算事件。不要把預估節省說成實際收益。Demo reset 應可回到固定 revision。此小型 fixture 非原規格 01–06 文件組；原檔待團隊補充。

## 本機彩排與重置

Demo 環境使用獨立的 Docker 網路和臨時 PostgreSQL。從 repo 根目錄啟動：

```sh
bash tests/e2e/run_h2_review.sh --serve
```

開啟命令輸出的網址。這個工作區以訪客起步，與平時 `make up` 的資料庫分開。按 **Ctrl-C** 結束，重新執行即取得乾淨工作區。候選 H2 遷移只在這套環境啟用。平時 Compose 資料庫保留原有資料。

若本機已安裝 Python Playwright 與 Chromium，可自動重放 A–D 流程：

```sh
bash tests/e2e/run_h2_review.sh --browser
```

若採用本機 Chrome，以 `EDUPAY_CHROME` 指定執行檔。若 Playwright 裝在其他 Python 環境，以 `EDUPAY_BROWSER_PYTHON` 指定 Python。自動驗收使用 Mock，不需要 AWS 憑證，結束後清理臨時環境。
