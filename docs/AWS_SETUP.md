# AWS Hackathon 環境設定

先閱讀 [競賽限制](AWS_CONSTRAINTS.md)。安裝與啟動專案仍使用根目錄 [README](../README.md)。

## 登入主辦方 Sandbox

1. 從主辦方公告取得活動連結與報名信箱的登入方式。若提供 Workshop Studio access code，在 Workshop Studio 選 **Join event**，用報名信箱完成驗證，輸入活動代碼並同意條款。活動介面及登入方式以主辦方頁面為準。[AWS Workshop Studio](https://catalog.workshops.aws/) [AWS Workshop Studio 登入示例](https://catalog.workshops.aws/containers/en-US/setup/workshop-studio/setup)
2. 在活動頁使用提供的 AWS Console／帳號或憑證入口。若活動提供短期憑證，依畫面指示於本機 shell 或 repo 外的 SDK profile 設定，包含所需的 session token。若活動給 SSO 或角色，依主辦方指示登入。SDK 透過 Credential Provider Chain 讀取認證，專案不需要硬編碼金鑰。[Boto3 credentials](https://boto3.amazonaws.com/v1/documentation/api/latest/guide/credentials.html)
3. 在主辦方允許的 Region 確認模型或 inference profile 支援 Converse、IAM 可呼叫，且符合活動額度。若 CLI 有權限，可用 `aws sts get-caller-identity` 核對身分，並用 `aws bedrock list-foundation-models --region "$AWS_REGION"` 檢視該區域模型。有需要且獲准時查 `list-inference-profiles`。只申請專案要用的模型。[AWS 模型發現](https://docs.aws.amazon.com/bedrock/latest/userguide/models-get-info.html) [模型存取](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html)

## Mock 與 AWS 模式

一般開發使用 `BEDROCK_MODE=mock`，無須 AWS 憑證。在 repo 根目錄可直接跑：

```sh
PYTHONPATH=backend BEDROCK_MODE=mock python3 -m app.integrations.bedrock.client
PYTHONPATH=backend python3 -m unittest discover -s tests/unit -p test_bedrock_gateway.py
```

AWS smoke test 只由持有團隊時段的成員執行。先確認其他程序、組員與 AWS Console playground 都沒有同時呼叫 Bedrock，且本機 Python 已安裝 backend 專案依賴。使用活動核准的 `AWS_REGION`、`BEDROCK_MODEL_ID` 及憑證，可選擇以 `AWS_PROFILE` 使用本機 SDK profile。只在該次程序啟用 AWS：

```sh
PYTHONPATH=backend BEDROCK_MODE=aws BEDROCK_SINGLE_GATEWAY_OWNER=true \
  python3 -m app.integrations.bedrock.client
```

CLI 只送固定非金融合成文字，僅印出模式與完成狀態。真實測試前需有主辦方許可、有效憑證及團隊時段。此命令會啟動另一個程序，所以只在共用 Gateway 未使用 AWS 模式時執行，勿與其他推論並跑。正式整合時 A/C 位於同一個後端程序並使用相同 Gateway。Compose 中的臨時環境憑證沿用既有傳遞方式；本機 profile 的 smoke test 直接於主機執行，Compose 未掛載主機的 AWS 憑證目錄。

`FILE_STORAGE_MODE=local` 與 `S3_BUCKET_NAME` 為部署設定預留項。本次沒有實作 S3 adapter 或建立 Bucket。

收到拒絕時先檢查活動 Region、角色、模型存取、額度及憑證時效。不要改用未核准 Region、模型或帳號。合成金融情境未獲許可前維持 Mock。

## 提交前檢查

- 用 `git status --short`、`git diff --cached --name-only` 及本機檢視暫存差異。不要把憑證內容貼到 issue、聊天或 CI log。
- 用 `git check-ignore .env .aws/credentials local.pem credentials.json` 確認常見名稱。用 `git ls-files` 檢查已追蹤的檔案，因為 ignore 不會取消追蹤。
- 若憑證曾被提交，依團隊流程立即撤銷或輪替，並處理歷史紀錄。不要把範例變數換成實值提交。
