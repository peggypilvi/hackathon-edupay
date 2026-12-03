# AWS Hackathon 環境設定

先讀 [競賽限制](AWS_CONSTRAINTS.md)。安裝與啟動專案仍依根目錄 [README](../README.md)。平常開發不需要 AWS。

## 登入主辦方 Sandbox（Workshop Studio）

1. 開啟主辦方信件的活動連結（`catalog.us-east-1.prod.workshops.aws/join`）。選 **Email one-time password (OTP)**，填報名信箱，再輸入寄來的 9 位數驗證碼。
2. 輸入本組的活動 Access Code（只在主辦方信件中，不要寫進 repo），同意條款後 **Join event**。每組只有一個帳號，由報名信箱的擁有者登入。
3. 活動頁有兩個入口：**Open AWS console**（網頁管理介面），以及 **Get AWS CLI credentials**（短期憑證）。介面以主辦方頁面為準。[AWS Workshop Studio](https://catalog.workshops.aws/)

## 設定本機憑證（只存在自己電腦）

從 **Get AWS CLI credentials** 複製短期憑證，在 repo 以外建立專用的 `hackathon` profile，並包含 session token。Windows PowerShell：

```powershell
aws configure --profile hackathon
aws configure set region us-west-2 --profile hackathon
notepad "$HOME\.aws\credentials"
aws sts get-caller-identity --profile hackathon
```

`aws configure` 會互動式詢問 Access Key 與 Secret。接著在 Notepad 的 `%USERPROFILE%\.aws\credentials` 內，將 `aws_session_token = <Workshop Studio 提供的 token>` 加到 `[hackathon]` 區塊，並以新一組短期憑證取代舊值。不要把 token 放進 PowerShell 命令列或聊天；此憑證檔位於 repo 外，但仍是明文短期憑證。短期憑證過期後，從活動頁取得新的一組再更新 profile。SDK 透過 Credential Provider Chain 讀取憑證；見 [Boto3 credentials](https://boto3.amazonaws.com/v1/documentation/api/latest/guide/credentials.html)。

## 確認 Region 與模型

A 已確認本次 Workshop Studio 指定 Region 為 `us-west-2`。建立新 profile 後，先確認 caller identity、模型／推論設定檔支援 Converse、IAM 允許呼叫且符合活動額度。只使用主辦方允許且專案需要的模型；B 的舊 profile 實測不代表新 session 一定有相同存取權。[模型發現](https://docs.aws.amazon.com/bedrock/latest/userguide/models-get-info.html) [模型存取](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html)

```powershell
aws bedrock list-inference-profiles --profile hackathon --region us-west-2 --query "inferenceProfileSummaries[].inferenceProfileId" --output table
```

Anthropic 等較新的模型要用推論設定檔 ID（`us.`／`global.` 開頭）。

**2026-12-01 實測（B，`hackathon` profile）：**

- 身分為 `assumed-role/WSParticipantRole/Participant`。profile region 設為 `us-west-2`；活動頁實際指定的 Region 待 D 確認。
- us-west-2 與 us-east-1 都能列出 Claude（Haiku 4.5、Sonnet、Opus）與 Amazon Nova 的推論設定檔。
- 在 us-west-2 對 `us.anthropic.claude-haiku-4-5-20251001-v1:0` 送了固定的非金融合成文字，共 3 次：其中 1 次經由 D 的 Gateway smoke test，其餘 2 次是整合前的原型測試。三次都成功。其他模型與服務配額都還沒測。

**A 新 session（2026-12-01）：**主辦方允許以完全虛構的模擬資料開發／測試，且 A 確認合成財務文件可送 Bedrock。A 已在本機建立新 profile（本機名稱 `hackthon`，未設定預設 Region，使用時加 `--region us-west-2`）。**A 只讀驗證（2026-12-02）：**`sts get-caller-identity` 成功，角色為 `WSParticipantRole/Participant`；`bedrock list-inference-profiles` 在 us-west-2 列出 Claude Haiku 4.5、Sonnet 4.5、Nova 2 Lite 等 `us.`／`global.` 設定檔；`service-quotas` 顯示 Haiku 4.5 跨區推論為每分鐘 10,000 次請求、5,000,000 tokens，Nova 2 Lite 為 2,000 次、8,000,000 tokens，皆為正值（舊帳號的 Nova Lite 每分鐘 token 為 0，這個帳號沒有）。**文字版推論已驗證（2026-12-02，經 D 的共用 Gateway）：**以 `us.anthropic.claude-haiku-4-5-20251001-v1:0` 在 us-west-2 送 A 的合成文件 `demo-04-stipend-letter` 的**文字**（`synthetic=True`），共 2 次實際抵達模型的請求：第 1 次回傳的 JSON 無法解析（原因推測為包在程式碼框，已放寬解析器，但沒有看到原始輸出所以未證實），第 2 次成功，收入 USD 1500、筆數與狀態都符合 `expected/`（模型把金額寫成 `1500.00`，比對改為依數值）。之後又分幾輪跑了 A 組 6 份文字（累計約 14 次請求抵達模型），6 份都曾通過比對，但不是同一版程式、同一次執行；其間在抽取層與 prompt 修了 5 個問題，詳見 `docs/tasks/A.md`。尚未用最終版整批重跑。PDF／圖片位元組仍無法經 Gateway 送出。帳號 ID 不記錄在文件。**用 `aws login` 建立的 profile（設定檔含 `login_session`）要讓 boto3 讀取，本機 `.venv` 須安裝 `botocore[crt]`**，否則 Gateway 只會回報籠統的「configuration could not be initialized」（A 已在本機安裝，未改專案依賴設定；是否列入共用依賴由 D 決定）。**profile 也必須設定 region**（`aws configure set region us-west-2 --profile <name>`）：`aws login` 憑證更新時 botocore 只讀 profile 或 `AWS_DEFAULT_REGION`，不讀 Gateway 使用的 `AWS_REGION`，缺少時會出現 `NoRegionError`，Gateway 同樣只回報「Bedrock transport unavailable」。建議 D 讓 Gateway 的錯誤訊息帶出底層例外類型（不含憑證），並在啟動時把 `AWS_REGION` 同步給 `AWS_DEFAULT_REGION`。文件抽取建議先試 `us.anthropic.claude-haiku-4-5-20251001-v1:0`（B 的舊 profile 曾成功呼叫過同一個模型）。**限制：**D 的 `AwsBedrockProvider` 目前拒絕非純文字的訊息區塊，所以 Gateway 現在送不出 PDF／圖片位元組；A 先用 `fixtures/documents/check_extraction.py` 以文字版驗證 prompt 與 JSON 輸出，PDF 路徑待 D。舊的 `edupay` profile 不作為新 Sandbox 身分。

## Mock 與 AWS 模式

一般開發使用 `BEDROCK_MODE=mock`，不需要 AWS 憑證。在 repo 根目錄執行：

```sh
PYTHONPATH=backend BEDROCK_MODE=mock python3 -m app.integrations.bedrock.client
PYTHONPATH=backend python3 -m unittest discover -s tests/unit -p test_bedrock_gateway.py
```

AWS smoke test 只由持有團隊時段的成員執行。執行前，先確認其他程序、組員和 AWS Console playground 都沒有同時呼叫 Bedrock，並確認本機 Python 已安裝 backend 依賴。只在該次程序開啟 AWS 模式：

```sh
PYTHONPATH=backend BEDROCK_MODE=aws BEDROCK_SINGLE_GATEWAY_OWNER=true \
  AWS_PROFILE=hackathon AWS_REGION=<活動 Region> BEDROCK_MODEL_ID=<已核准的推論設定檔> \
  python3 -m app.integrations.bedrock.client
```

這個 CLI 只送固定的非金融合成文字，成功時印出 `Bedrock smoke test completed in aws mode.`。它會另外啟動一個程序，所以只能在共用 Gateway 沒有使用 AWS 模式時執行。正式整合時，A／C 在同一個後端程序裡使用同一個 Gateway。Compose 沿用既有方式傳遞臨時環境變數憑證，不會掛載主機的 `~/.aws`；用本機 profile 的 smoke test 請直接在主機執行。

`FILE_STORAGE_MODE=local` 與 `S3_BUCKET_NAME` 是部署用的預留設定，目前沒有 S3 adapter，也沒有建立 bucket。

收到拒絕時，依序檢查活動 Region、角色、模型存取、額度與憑證時效。不要改用未核准的 Region、模型或帳號。雖已獲准使用合成財務文件，A 的一般上傳仍沒有可信資料來源；在 D 完成受控 fixture provenance 與 Gateway 審查前，AWS 文件推論維持停用。非金融文字 smoke test 仍須由 D 協調單一時段。

## 提交前檢查

```sh
git status --short
git diff --cached | grep -nE 'AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|aws_secret_access_key|aws_session_token|BEGIN (RSA |EC )?PRIVATE KEY' || echo 'no credentials found'
git check-ignore -v .env .aws/credentials local.pem credentials.json
git ls-files | grep -iE 'credential|\.pem$|\.env$'
```

- ignore 不會取消已追蹤的檔案，所以要用 `git ls-files` 檢查。另外確認 diff 裡沒有活動 Access Code、Kiro 兌換碼、OTP 或真實 Email。
- 若憑證曾被提交，依團隊流程立即撤銷或輪替，並處理歷史紀錄。不要把範例變數換成實值後提交。


## 本機合成 PDF 示範

只在 D 持有隊伍 AWS 測試時段時使用。以本機忽略檔 `docker-compose.aws-demo.local` 設定 `BEDROCK_MODE=aws`、`BEDROCK_APPROVED_PDF_DEMO=true`、`BEDROCK_SINGLE_GATEWAY_OWNER=true`，並唯讀掛載 SDK profile。上傳 `fixtures/documents/sample_set/` 的原始合成 PDF，伺服器會比對雜湊與檔案大小。憑證更新後需重新建立 API 容器以重新讀取掛載檔案。

```sh
docker compose -f docker-compose.yml -f docker-compose.aws-demo.local up -d --no-deps --force-recreate api
```

AWS 不可用或檔案未核准時，繼續使用人工確認。結束時以 `BEDROCK_MODE=mock docker compose up -d --no-deps --force-recreate api` 回到共用 Mock 設定。

用 `aws login` 建立的 profile（設定檔有 `login_session`）掛進容器後讀不到，因為 API 映像檔沒有 `awscrt`。A 改用 CLI 匯出的短期憑證，完整的 Windows／PowerShell 步驟與常見錯誤見 [A 的 AWS 入口](tasks/A_DOCUMENT_PAYMENT.md)。
