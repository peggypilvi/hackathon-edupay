# A｜文件與繳費的 AWS 開發入口

任務與 checklist 以 [A.md](A.md) 為準。文件理解、跨文件關係抽取由 A 負責。與 D 的 [Gateway](../../backend/app/integrations/bedrock/README.md) 共用請求介面，使用 Mock 測試格式與人工覆核。A 已確認主辦方允許完全虛構的合成財務文件用於開發／測試。D 已完成伺服器端白名單（`backend/app/integrations/bedrock/approved_documents.py`）：只有大小與 SHA-256 對得上 `fixtures/documents/manifest.json` 中 `b_student_exchange` 集合的 PDF 才會送到 AWS，其他上傳一律走人工輸入。金額和抵扣依確定性程式及 [資料契約](../DATA.md)。

## 用 AWS 模式執行 Docker

D 的原始說明在 [AWS_SETUP](../AWS_SETUP.md) 的「本機合成 PDF 示範」。D 的做法是把 SDK profile 唯讀掛進容器，但用 `aws login` 建立的 profile（`~/.aws/config` 內有 `login_session`）需要 `awscrt` 才能讀取，而 API 映像檔沒有安裝，所以這裡改用 AWS CLI 匯出的**短期憑證**，透過環境變數傳進容器。`docker-compose.yml` 本來就會把 `AWS_ACCESS_KEY_ID`、`AWS_SECRET_ACCESS_KEY`、`AWS_SESSION_TOKEN` 傳給 api。

### 一鍵腳本（建議）

`scripts/aws-demo/` 把下面的手動步驟包成腳本。預設仍是 Mock，只有明確執行 `up` 才會進入 AWS 模式。

| 平台 | 啟動 AWS 模式 | 只檢查登入與憑證 | 切回 Mock |
|---|---|---|---|
| macOS／Linux | `bash scripts/aws-demo/up.sh <profile>` | `bash scripts/aws-demo/up.sh <profile> --check` | `bash scripts/aws-demo/down.sh` |
| Windows | `powershell -ExecutionPolicy Bypass -File scripts\aws-demo\up.ps1 -AwsProfile <profile>` | 加上 `-Check` | `powershell -ExecutionPolicy Bypass -File scripts\aws-demo\down.ps1` |

`up` 會依序：沒有 `docker-compose.aws-demo.local` 就建立它（不含秘密）→ 詢問是否已取得 D 同意的時段 → 登入失效就開瀏覽器 `aws login` → 匯出短期憑證，剩不到 5 分鐘就重新登入 → 啟動資料庫、用 `--no-deps` 只重建 API（含 `--build`）→ 確認容器真的是 AWS 模式才結束。憑證只存在腳本執行期間：bash 版隨程序結束消失，PowerShell 版在結束前明確刪除。`down` 會在沒有憑證的情況下把 API 重建回 Mock，並確認容器裡沒有 AWS 憑證。憑證約 15 分鐘過期，過期後重新執行 `up`。

腳本驗證：在 A 的 Windows 上，`up.ps1 -Check`、`down.ps1`、以 Git bash 執行 `up.sh --check` 與 `down.sh` 都成功；`up.sh` 在 macOS 上會走 BSD `date -j` 計算剩餘時間，這條路尚未在 Mac 上實測。完整的 `up`（實際進入 AWS 模式）需要 D 的時段，尚未用腳本執行過。

### 手動步驟

不用腳本時照下面做。先寫 macOS（zsh），Windows（PowerShell）在後面。兩者步驟相同，只有指令寫法不同。

### 開始前

- **先取得 D 同意的時段，並確認沒有其他人在用 Bedrock**（包含 AWS Console playground）。全隊同一時間只能有一個 Bedrock 程序，合計每秒最多 1 個請求，重試也算在內。開啟 AWS 模式的容器就是全隊唯一的 Bedrock 程序。
- 只會送出 `fixtures/documents/sample_set/` 的 B 01–06。A 的 `synthetic/` 邊界案例不在白名單內，AWS 模式下會走人工輸入。
- 憑證只放在當下這個終端機視窗的環境變數裡。**不要寫進 `.env`、compose 檔或任何檔案，也不要貼到聊天或 commit。**載入憑證後，分享螢幕時不要執行 `env` 或 `printenv`。
- 以下 `<profile>` 換成你自己 `aws login` 建立的 profile 名稱。

### 一次性設定（macOS 與 Windows 相同）

1. profile 要設定 region，否則 `aws login` 更新憑證時會出現 `NoRegionError`：
   ```sh
   aws configure set region us-west-2 --profile <profile>
   ```
2. 在 repo 根目錄建立 `docker-compose.aws-demo.local`。這個檔名符合 `.gitignore` 的 `*.local`，不會進 git。內容不含任何秘密：
   ```yaml
   services:
     api:
       environment:
         BEDROCK_MODE: aws
         BEDROCK_APPROVED_PDF_DEMO: "true"
         BEDROCK_SINGLE_GATEWAY_OWNER: "true"
         AWS_REGION: us-west-2
         AWS_DEFAULT_REGION: us-west-2
         BEDROCK_MODEL_ID: us.anthropic.claude-haiku-4-5-20251001-v1:0
   ```
   設定檔直接寫死 region 與模型，因為 `.env` 範本裡的 `AWS_REGION=REPLACE_WITH_ALLOWED_REGION` 會被帶進一般的 compose 設定。
3. 確認設定合併正確（不會呼叫 AWS）：
   ```sh
   docker compose -f docker-compose.yml -f docker-compose.aws-demo.local config | grep -E "BEDROCK_|AWS_REGION"
   ```
   Windows 把 `grep -E` 換成 `Select-String`。

### macOS（zsh）每次使用

在 repo 根目錄、同一個終端機視窗執行。

1. **登入：**
   ```sh
   aws login --profile <profile>
   aws sts get-caller-identity --profile <profile> --region us-west-2
   ```
   第二行要印出 `WSParticipantRole/Participant`。
2. **匯出短期憑證並檢查到期時間：**
   ```sh
   eval "$(aws configure export-credentials --profile <profile> --region us-west-2 --format env)"
   exp=$(date -j -u -f "%Y-%m-%dT%H:%M:%S" "${AWS_CREDENTIAL_EXPIRATION:0:19}" +%s)
   echo "到期 $AWS_CREDENTIAL_EXPIRATION，剩餘 $(( (exp - $(date -u +%s)) / 60 )) 分鐘"
   ```
   `eval` 會把四個變數（含 `AWS_CREDENTIAL_EXPIRATION`）載入目前的視窗，不會印出值。**剩餘分鐘數必須是正數。**匯出可能拿到已過期的舊憑證，這時回到第 1 步重新登入。
3. **只重建 API：**
   ```sh
   docker compose -f docker-compose.yml -f docker-compose.aws-demo.local up -d --build --no-deps --force-recreate api
   ```
   一定要加 `--no-deps`。資料庫若沒有在跑，先執行 `docker compose up -d db`，再重做這一步。
4. **確認真的是 AWS 模式，再上傳：**
   ```sh
   docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$(docker compose ps -q api)" | grep -E "BEDROCK_MODE|BEDROCK_APPROVED|AWS_REGION"
   ```
   要看到 `BEDROCK_MODE=aws`、`BEDROCK_APPROVED_PDF_DEMO=true`、`AWS_REGION=us-west-2`。看到 `mock` 或 `REPLACE_WITH_ALLOWED_REGION` 就不要上傳。
5. **測試：**開 `http://127.0.0.1:15173`，**一次只選一份** `fixtures/documents/sample_set/` 的 PDF，**手動表單全部留空**，送出。每次送出就是一次 Bedrock 請求。
6. **測完切回 Mock，並清掉憑證（順序不能反）：**
   ```sh
   unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_CREDENTIAL_EXPIRATION
   docker compose up -d --no-deps --force-recreate api
   ```
   先清環境變數再重建，否則一般設定也會把憑證傳進 Mock 容器。直接關掉這個終端機視窗也會清掉變數，但容器仍要用上面第二行切回 Mock。

### Windows（PowerShell）每次使用

1. **登入：**
   ```powershell
   aws login --profile <profile>
   aws sts get-caller-identity --profile <profile> --region us-west-2
   ```
2. **匯出短期憑證並檢查到期時間：**
   ```powershell
   $c = aws configure export-credentials --profile <profile> --region us-west-2 --format process | ConvertFrom-Json
   $left = ([datetime]$c.Expiration).ToUniversalTime() - (Get-Date).ToUniversalTime()
   "剩餘 {0:N0} 分鐘" -f $left.TotalMinutes
   ```
3. **放進環境變數，只重建 API：**
   ```powershell
   $env:AWS_ACCESS_KEY_ID = $c.AccessKeyId
   $env:AWS_SECRET_ACCESS_KEY = $c.SecretAccessKey
   $env:AWS_SESSION_TOKEN = $c.SessionToken
   docker compose -f docker-compose.yml -f docker-compose.aws-demo.local up -d --build --no-deps --force-recreate api
   ```
4. **確認是 AWS 模式：**
   ```powershell
   docker inspect -f "{{range .Config.Env}}{{println .}}{{end}}" (docker compose ps -q api) | Select-String "BEDROCK_MODE|BEDROCK_APPROVED|AWS_REGION"
   ```
5. **測試：**同 macOS 第 5 步。
6. **切回 Mock 並清掉憑證：**
   ```powershell
   Remove-Item Env:AWS_ACCESS_KEY_ID, Env:AWS_SECRET_ACCESS_KEY, Env:AWS_SESSION_TOKEN
   Remove-Variable c
   docker compose up -d --no-deps --force-recreate api
   ```

### AWS 模式期間的注意事項

- **不要執行沒有 `--no-deps` 的 `docker compose up`**，也不要重啟 Docker。前端依賴 API，一般的 `up` 會用一般設定把 API 重建成 Mock 模式，而且不會有任何提示。
- 只更新前端時用 `docker compose up -d --no-deps --build web`，不會動到 API。
- 修改後端程式後，映像檔重建了但容器不會自動更新，要重做第 3 步（含 `--build`）。
- 憑證過期後，只重新登入沒有用，因為容器裡存的是舊憑證，要從第 2 步重做。

### 常見狀況

| 畫面或錯誤訊息 | 原因與處理 |
|---|---|
| 此批含未核准的示範檔案，未送 AWS | 檔案不是 `sample_set/` 的原檔、被修改過，或同一批混了其他檔案 |
| AWS 示範辨識暫時無法使用 | Bedrock 呼叫失敗：憑證過期、權限、或讀取逾時（Gateway 目前 `read_timeout=10` 秒）。重做第 1–3 步；仍失敗就看 `docker compose logs --tail 50 api` |
| No structured items were extracted | 多半是容器其實是 Mock 模式（Mock 一律回傳空結果），用第 4 步檢查 |
| `Input should be a valid UUID` | 模型把文件名稱填進 id 欄位。抽取層已改為移除模型寫的文件 id；仍出現代表容器還是舊程式，重做第 3 步 |
| `NoRegionError` | profile 沒設 region，做一次性設定第 1 步 |
| `Provided region_name 'REPLACE_WITH_ALLOWED_REGION'` | 終端機或容器吃到 `.env` 範本的值；指令加 `--region us-west-2`，容器用 AWS 設定檔 |
| `LoginRefreshRequired` | 登入過期，重新 `aws login` |
| macOS 的 `date: illegal option` | 指令是 macOS 內建的 BSD `date`；若裝了 GNU coreutils 並蓋過它，改用 `/bin/date` |
| `tests/e2e/run_h2_review.sh` 在 Windows 以結束碼 49 停止 | 腳本呼叫的 `python3` 是 Microsoft Store 捷徑，與測試無關；macOS 與 CI（Linux）不受影響 |

### 怎麼確認請求真的有送到 Bedrock

D 的 Gateway 不記錄 prompt 與模型輸出，API 日誌也看不出來。可以用 CloudWatch 唯讀查詢，不會觸發推論；指標可能延遲幾分鐘。

macOS：

```sh
aws cloudwatch get-metric-statistics --namespace AWS/Bedrock --metric-name Invocations \
  --dimensions "Name=ModelId,Value=us.anthropic.claude-haiku-4-5-20251001-v1:0" \
  --start-time "$(date -u -v-30M +%Y-%m-%dT%H:%M:%SZ)" --end-time "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --period 60 --statistics Sum --profile <profile> --region us-west-2
```

Windows：

```powershell
$start = (Get-Date).ToUniversalTime().AddMinutes(-30).ToString("yyyy-MM-ddTHH:mm:ssZ")
$end = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
aws cloudwatch get-metric-statistics --namespace AWS/Bedrock --metric-name Invocations `
  --dimensions "Name=ModelId,Value=us.anthropic.claude-haiku-4-5-20251001-v1:0" `
  --start-time $start --end-time $end --period 60 --statistics Sum `
  --profile <profile> --region us-west-2
```

### 不經 Docker 的文字版測試

`fixtures/documents/check_extraction.py` 在本機虛擬環境執行，送 A 組合成文件的**文字**（不是 PDF）比對 `expected/`。虛擬環境需要 `pip install "botocore[crt]"` 才能讀 `aws login` 的 profile。用法見腳本開頭的說明；不設 `BEDROCK_MODE=aws` 時只做乾跑，不會呼叫 AWS。同樣需要 D 同意的時段。

### 驗證狀態

Windows 版的每一步都在 A 的電腦上實際執行過。macOS 版依 AWS CLI v2 與 macOS 內建 BSD `date` 的語法撰寫：`--format env` 會輸出 `AWS_ACCESS_KEY_ID`、`AWS_SECRET_ACCESS_KEY`、`AWS_SESSION_TOKEN`、`AWS_CREDENTIAL_EXPIRATION` 四個變數，這點已用同版 CLI 確認；但 macOS 上的 `date -j`、`date -v` 指令尚未在 Mac 上實際執行，第一次使用時請回報結果。
