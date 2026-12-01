# AWS 競賽限制

依主辦方「2026 臺大 X 華南金融科技黑客松」的 AWS 使用說明整理。規則以競賽期間的最新公告與實際環境限制為準；公告更新時同步修改本檔。

## 官方限制

1. **Bedrock 速率**：全隊合計每秒最多 1 個請求（RPS/TPS），重試也算在內。
2. **模型存取**：只開專案需要的模型，不要無目的地啟用所有模型。定期檢查使用狀況，撤銷不再使用的模型存取。
3. **資源**：只建立必要的資源，數量限於工作所需。不用的資源要立即關閉或刪除。不得挖礦、壓力測試、大量爬取，或做其他與競賽無關的事。
4. **S3**：不得建立公開的 bucket。必須開啟 Block Public Access，或用 bucket policy 限制存取。
5. **EC2**：Security Group 不得完全對外開放（例如 `0.0.0.0/0` 開所有 port）。
6. **RDS／EMR**：不得開啟公開存取。
7. **資料**：不得匯入或輸入以下資料：個人資料、受管制資料、財務資訊、種族或民族、政治觀點、宗教或哲學觀點、工會會員資格、基因、生物識別、性取向或性生活、健康資料、付款處理資料，以及惡意程式碼。
8. **憑證**：AWS Access Key、Secret、Session Token、API Token、資料庫密碼不得提交到 GitHub 或任何公開儲存庫。
9. **期限**：環境開放時間為 2026/12/1 21:00 至 12/4 21:00（臺灣時間），結束後程式碼與資料全部刪除，要自行備份。
10. 活動 Access Code 與 Kiro 兌換碼只限本組參賽者使用，不得寫進 repo、PR 或文件。

## EduPay 的對應做法

| 限制 | 做法 |
|---|---|
| 全隊 1 RPS | 所有 Bedrock 呼叫只能經過 [共用 Gateway](../backend/app/integrations/bedrock/README.md)：間隔 1.1 秒、FIFO 排隊、重試也要排隊、排太久直接拒絕。**同一時間只有一台機器開 `BEDROCK_MODE=aws`**，誰在用要先在團隊群組講好；其他人用 Mock。 |
| 本機限流不等於隊伍限流 | 各自電腦上的限流器互相看不到。尚未部署共用 Gateway 服務前，以「單一 AWS 模式機器」或「約好的真實模型測試時段」達成隊伍層級限制。不可以只靠各自的本機限流，就宣稱已符合隊伍限制。 |
| 模型最少化 | 先只用一個主要模型（見 [AWS_SETUP](AWS_SETUP.md) 的實測結果）。要換或加模型，先記在 DECISIONS。 |
| 資料 | 只用完全虛構的合成資料（`fixtures/`、合成 PDF）。不送真實學生文件、銀行帳號、付款資料。合成的金融情境資料是否符合第 7 點，**仍待向主辦方確認**；確認前只送已經在 repo 裡、標明合成的樣本。 |
| 憑證 | 以 AWS SDK 的預設 credential provider chain 讀本機 `~/.aws` profile，repo 只放 profile 名稱。`.gitignore` 已排除 `.env`、`.aws/`、金鑰檔。 |
| 其他服務 | 本階段只用 Bedrock，不建 S3、EC2、RDS、Textract 等資源。維持本機 Docker Compose，確認部署要求後再評估。 |
| AI 角色 | LLM 只做文件理解、事件理解、工具選擇與說明文字。金額、抵扣、費用、現金流、匯率統計、資金分配、華南優惠一律由確定性程式計算。見 [AGENT_DESIGN](AGENT_DESIGN.md)。 |

## 提交前檢查

```sh
git diff --cached | grep -nE 'AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|aws_secret_access_key|aws_session_token|BEGIN (RSA |EC )?PRIVATE KEY' && echo '請移除憑證' || echo 'OK'
git status --short --ignored | grep -E '\.env$|\.aws|\.pem'
```
