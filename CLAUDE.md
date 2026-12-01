# Claude Code

@AGENTS.md

從 repository 根目錄開始。組員提供 A、B、C 或 D 後，依共用指南讀取所屬任務、進度、契約與 Mock 使用方式。

## AWS 競賽環境

本專案使用主辦方 Workshop Studio 提供的臨時 AWS 帳號，不是個人 AWS 專案。請依 [AWS_CONSTRAINTS](docs/AWS_CONSTRAINTS.md) 和 [AWS_SETUP](docs/AWS_SETUP.md) 操作：

- Bedrock 只能經過共用 Gateway（`backend/app/integrations/bedrock/`），預設 Mock。
- 不擅自建立 AWS 資源或啟用模型。
- 不把憑證、Access Code 或兌換碼寫進任何檔案。
