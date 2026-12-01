# AWS 競賽限制

以下依本專案收到的「2026 臺大 X 華南金融科技黑客松」AWS 使用說明整理。主辦方最新公告、競賽 Sandbox 實際權限及額度優先。

- **全隊 Bedrock 上限為每秒 1 個請求**，含重試。真實推論只走同一支 Gateway 程序，每次嘗試至少間隔 1.1 秒。部署多 worker、多 replica 或在不同電腦啟用 AWS 模式會各有自己的佇列，需避免。共用程序就緒前，平行開發使用 Mock，真實測試由 D 協調單一時段與執行者。
- 只申請專案所需模型，依實際 IAM、Region、模型存取與額度開通。模型可列出不等同於可執行推論。遵守主辦方其他 token／費用上限。
- 競賽版只使用完全虛構的 Synthetic Demo Data。個人資料、財務資訊、付款處理資料與主辦方禁止的資料不得送 AWS。合成金融情境及文件是否可送 AWS，須先向主辦方確認；在確認前，AWS 測試只用受控的非金融合成文字。禁止使用真實學生文件、銀行帳戶或實際付款資料。
- AWS Credentials、Access Keys、Session Tokens、API Tokens、密碼不可寫入程式、文件、測試資料、日誌或 GitHub。待主辦方核准的 Sandbox 認證方式確認後使用 SDK Credential Provider Chain。
- P0 優先使用 Bedrock；本階段維持本機 Docker Compose。S3、EC2、CloudWatch、RDS、Textract 依必要性與實際核准決定。本階段不自行建立額外付費資源。
- 未來若獲准使用 S3，須啟用 Block Public Access；EC2 的 Security Group 不得完全對外開放；RDS 不得開啟公開存取。

實際設定與最小測試見 [AWS_SETUP.md](AWS_SETUP.md)。
