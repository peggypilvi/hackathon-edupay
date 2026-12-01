# AWS 競賽限制

以下依本專案收到的「2026 臺大 X 華南金融科技黑客松」AWS 使用說明整理。主辦方的最新公告，以及競賽 Sandbox 的實際權限與額度優先。

## 官方規範

1. **Bedrock 速率：全隊合計每秒最多 1 個請求（RPS/TPS），重試也算在內。**
2. **模型：** 只申請專案需要的模型，不要無目的地啟用所有模型。定期檢查使用狀況，撤銷不再使用的模型存取。
3. **資源：** 只建立必要資源，限於工作所需。不用的資源要立即關閉或刪除。不得挖礦、壓力測試、大量爬取，也不得用於競賽以外的用途。
4. **S3：** 不得建立公開 bucket，須以 Block Public Access 或 bucket policy 限制。
5. **EC2：** Security Group 不得完全對外開放。
6. **RDS／EMR：** 不得開啟公開存取。
7. **資料：** 不得使用、匯入或輸入以下資料：個人資料、受管制資料、財務資訊、種族或民族、政治觀點、宗教或哲學觀點、工會會員資格、基因、生物識別、性取向或性生活、健康資料、付款處理資料，以及惡意程式。
8. **憑證：** AWS Access Key、Session Token、API Token、資料庫密碼不得進入 GitHub 或任何公開儲存庫。
9. **期限：** 環境開放時間為 2026/12/1 21:00 至 12/4 21:00（臺灣時間）。結束後程式碼與資料全部刪除，要自行備份。
10. **代碼：** 活動 Access Code 與 Kiro 兌換碼只限本組使用，不得寫進 repo、PR、issue 或文件。

## EduPay 的做法

- **單一 Gateway 程序：** 真實推論只走 D 的 [共用 Gateway](../backend/app/integrations/bedrock/README.md) 同一個程序，每次嘗試至少間隔 1.1 秒，重試也一樣。多個 worker、多個 replica，或在不同電腦開 AWS 模式，都會各有一條佇列，必須避免。共用程序就緒前，平行開發一律用 Mock，真實測試由 D 協調單一時段與執行者。`BEDROCK_SINGLE_GATEWAY_OWNER=true` 只是操作確認，不是跨主機鎖。
- **模型：** 依實際 IAM、Region、模型存取與額度開通。「列得出來」不等於「能推論」，要實際測過才算。遵守主辦方其他 token／費用上限。
- **資料：** 競賽版只使用完全虛構的 Synthetic Demo Data。A 已確認主辦方允許合成財務文件用於開發／測試；在 D 完成 server-side fixture provenance 與 Gateway 審查前，AWS 仍只送受控的非金融合成文字，一般文件上傳在 AWS 模式下改走人工輸入。Gateway 不得把 client 傳來的 `synthetic` 標記當可信來源。禁止使用真實學生文件、銀行帳戶或實際付款資料。
- **憑證：** 用 SDK Credential Provider Chain 讀取本機 `~/.aws` profile；repo 只記 profile 名稱。憑證不寫進程式、文件、測試資料、日誌或 GitHub。`.gitignore` 與 `.dockerignore` 已排除常見的憑證檔名。
- **其他服務：** P0 優先用 Bedrock，本階段維持本機 Docker Compose。S3、EC2、CloudWatch、RDS、Textract 依必要性與核准再決定，本階段不自行建立額外付費資源。日後若用 S3，須開 Block Public Access；EC2 的 Security Group 不完全對外；RDS 不公開。
- **AI 角色：** 金額、抵扣、費用、現金流、匯率統計、資金分配、華南優惠都由確定性程式計算。見 [AGENT_DESIGN](AGENT_DESIGN.md)。

實際設定、最小測試與提交前檢查見 [AWS_SETUP.md](AWS_SETUP.md)。
