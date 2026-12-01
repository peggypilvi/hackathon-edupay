# AWS 環境設定

限制規則見 [AWS_CONSTRAINTS](AWS_CONSTRAINTS.md)。平常開發不需要 AWS，用預設的 Mock 模式即可。

## 1. 進入主辦方 Workshop Studio

1. 開啟主辦方信件裡的活動連結（`catalog.us-east-1.prod.workshops.aws/join`）。
2. 選 **Email one-time password (OTP)**，填報名時登記的 Email，輸入收到的 9 位數驗證碼。
3. 輸入本組的活動 Access Code（只在信裡，不要寫進 repo），同意條款後 Join event。
4. 進入活動頁後有兩個入口：
   - **Open AWS console**：網頁版管理介面。
   - **Get AWS CLI credentials**：給終端機用的臨時金鑰。

每組只有一個帳號，由報名 Email 的擁有者登入。其他組員需要真實 Bedrock 時，先跟目前的 AWS 模式負責人協調，不要轉傳金鑰。

## 2. 設定本機憑證（只存在自己電腦）

從 **Get AWS CLI credentials** 複製金鑰，自己在終端機存成 profile：

```sh
aws configure --profile hackathon            # 貼 Access Key、Secret；region 依活動頁顯示
aws configure set aws_session_token <token> --profile hackathon
aws sts get-caller-identity --profile hackathon
```

成功時 Arn 會是 `assumed-role/WSParticipantRole/Participant`。臨時金鑰幾小時後會過期，過期就重複上述步驟。**金鑰不要貼進聊天、文件、`.env.example` 或程式碼。**

## 3. 確認 Region 與 Bedrock 模型

```sh
aws configure get region --profile hackathon
aws bedrock list-inference-profiles --profile hackathon --region <region> \
  --query 'inferenceProfileSummaries[].inferenceProfileId' --output text | tr '\t' '\n'
```

Anthropic 等較新的模型要用推論設定檔 ID（`us.` 或 `global.` 開頭），不能直接用基礎模型 ID。

**2026-12-01 實測**（B 用 `hackathon` profile 執行）：

- 身分為 `WSParticipantRole/Participant`。profile region 設為 `us-west-2`，活動頁實際指定的 Region 仍待負責人確認。
- us-west-2 與 us-east-1 都可以列出 Claude（Haiku 4.5、Sonnet 4/5/5.5、Opus 等）與 Amazon Nova 的推論設定檔。
- 經 Gateway 送 1 次 smoke test：`us.anthropic.claude-haiku-4-5-20251001-v1:0`（us-west-2）回傳 `EDUPAY_OK`，輸入 17、輸出 9 tokens，約 2 秒。這證明這個帳號可以實際呼叫該模型。之後又用 `docker-compose.aws.yml` 在 api 容器內跑同一個 smoke test，也成功，表示容器能讀到唯讀掛載的 profile。兩次加起來共 2 個請求。
- 其他模型沒有測試，服務配額也還沒查。A 的文件抽取要用哪個模型（需支援 PDF／圖片），由 A 測試後記在 DECISIONS。

## 4. 最小 Smoke Test

送一句合成 prompt，只發一個請求，經過 Gateway 限流：

```sh
cd backend
BEDROCK_MODE=aws AWS_PROFILE=hackathon AWS_REGION=us-west-2 \
BEDROCK_MODEL_ID=us.anthropic.claude-haiku-4-5-20251001-v1:0 \
.venv/bin/python -m app.integrations.bedrock.smoke_test
```

成功時輸出 `"provider": "bedrock"`、`"is_mock": false` 和模型回覆。失敗時印出錯誤代碼：

- `AI_GATEWAY_CONFIG`：沒有憑證、region 或 model ID。
- `AI_REQUEST_REJECTED`：模型沒開或沒有權限。
- `AI_THROTTLED`：超過配額。

## 5. 切換 Mock／AWS 模式

| 設定 | Mock（預設） | AWS |
|---|---|---|
| `BEDROCK_MODE` | `mock` | `aws` |
| 憑證 | 不需要 | `AWS_PROFILE=hackathon` |
| `BEDROCK_MODEL_ID` | 可空 | 必填 |
| 結果標示 | `is_mock=true`、`provider=mock` | `is_mock=false`、`provider=bedrock` |

Docker Compose 的 AWS 模式要加上 override，把主機的 `~/.aws` 以唯讀方式掛進 api 容器：

```sh
BEDROCK_MODE=aws AWS_PROFILE=hackathon AWS_REGION=us-west-2 BEDROCK_MODEL_ID=<id> \
  docker compose -f docker-compose.yml -f docker-compose.aws.yml up --build
```

本機直接跑 uvicorn 時，把同樣的環境變數放進自己的 `.env`。`.env` 已被 git 忽略。

## 6. 不要超過隊伍請求限制

- 全隊同一時間只有一台機器開 AWS 模式，其他人用 Mock。要切換前，先在群組說「我要開 AWS 模式」。
- 同一台機器跑多個 process 時，設 `BEDROCK_RATE_LIMIT_FILE=/tmp/edupay-bedrock.slot`，讓它們共用排隊。
- 不要寫迴圈測試真實模型。不要平行送請求。每個使用者操作最多觸發一次 LLM，相同輸入會用快取。
- 用 `get_gateway().metrics()` 檢查實際呼叫次數與 throttle 次數。

## 7. 檢查沒有提交敏感資訊

```sh
git status --short
git diff --cached | grep -nE 'AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|aws_secret_access_key|aws_session_token|BEGIN (RSA |EC )?PRIVATE KEY' || echo 'no credentials found'
git check-ignore -v .env ~/.aws/credentials
```

也要確認 diff 裡沒有活動 Access Code、Kiro 兌換碼、OTP 或真實 Email。
