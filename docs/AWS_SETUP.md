# AWS Hackathon 環境設定

先讀 [競賽限制](AWS_CONSTRAINTS.md)。安裝與啟動專案仍依根目錄 [README](../README.md)。平常開發不需要 AWS。

## 登入主辦方 Sandbox（Workshop Studio）

1. 開啟主辦方信件的活動連結（`catalog.us-east-1.prod.workshops.aws/join`）。選 **Email one-time password (OTP)**，填報名信箱，再輸入寄來的 9 位數驗證碼。
2. 輸入本組的活動 Access Code（只在主辦方信件中，不要寫進 repo），同意條款後 **Join event**。每組只有一個帳號，由報名信箱的擁有者登入。
3. 活動頁有兩個入口：**Open AWS console**（網頁管理介面），以及 **Get AWS CLI credentials**（短期憑證）。介面以主辦方頁面為準。[AWS Workshop Studio](https://catalog.workshops.aws/)

## 設定本機憑證（只存在自己電腦）

從 **Get AWS CLI credentials** 複製憑證，在 repo 以外的 SDK profile 設定，要包含 session token：

```sh
aws configure --profile hackathon            # Access Key、Secret；region 依活動頁
aws configure set aws_session_token <token> --profile hackathon
aws sts get-caller-identity --profile hackathon
```

SDK 透過 Credential Provider Chain 讀取憑證，專案不需要寫死金鑰。[Boto3 credentials](https://boto3.amazonaws.com/v1/documentation/api/latest/guide/credentials.html) 短期憑證幾小時後過期，到時重新複製即可。不要把金鑰貼進聊天、issue、CI log 或任何檔案。

## 確認 Region 與模型

在主辦方允許的 Region 確認三件事：模型或推論設定檔支援 Converse、IAM 允許呼叫、符合活動額度。只申請專案要用的模型。[模型發現](https://docs.aws.amazon.com/bedrock/latest/userguide/models-get-info.html) [模型存取](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html)

```sh
aws bedrock list-inference-profiles --profile hackathon --region "$AWS_REGION" \
  --query 'inferenceProfileSummaries[].inferenceProfileId' --output text | tr '\t' '\n'
```

Anthropic 等較新的模型要用推論設定檔 ID（`us.`／`global.` 開頭）。

**2026-12-01 實測（B，`hackathon` profile）：**

- 身分為 `assumed-role/WSParticipantRole/Participant`。profile region 設為 `us-west-2`；活動頁實際指定的 Region 待 D 確認。
- us-west-2 與 us-east-1 都能列出 Claude（Haiku 4.5、Sonnet、Opus）與 Amazon Nova 的推論設定檔。
- 在 us-west-2 對 `us.anthropic.claude-haiku-4-5-20251001-v1:0` 送了固定的非金融合成文字，共 3 次：其中 1 次經由 D 的 Gateway smoke test，其餘 2 次是整合前的原型測試。三次都成功。其他模型與服務配額都還沒測。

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

收到拒絕時，依序檢查活動 Region、角色、模型存取、額度與憑證時效。不要改用未核准的 Region、模型或帳號。合成金融情境在獲得許可前維持 Mock。

## 提交前檢查

```sh
git status --short
git diff --cached | grep -nE 'AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|aws_secret_access_key|aws_session_token|BEGIN (RSA |EC )?PRIVATE KEY' || echo 'no credentials found'
git check-ignore -v .env .aws/credentials local.pem credentials.json
git ls-files | grep -iE 'credential|\.pem$|\.env$'
```

- ignore 不會取消已追蹤的檔案，所以要用 `git ls-files` 檢查。另外確認 diff 裡沒有活動 Access Code、Kiro 兌換碼、OTP 或真實 Email。
- 若憑證曾被提交，依團隊流程立即撤銷或輪替，並處理歷史紀錄。不要把範例變數換成實值後提交。
