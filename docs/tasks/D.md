# D｜華南金融服務、共用架構與整合
Owner: D · branch `feat/huanan-integration` · H1 H2；H3 H4 P1
## P0 工作順序
1. 最先提交 React/Vite、FastAPI、DB baseline、Compose 或等效啟動方式、env、router、UI shell、共用 components；更新 README 實際啟動命令。整合 branch 由 D 管理，其他人修自己模組。
2. H1：模擬優惠規則（資格、有效期、減免），呼叫 B 共用成本引擎；所有人可看，客觀顯示相對 baseline 差額，無優惠不得硬排第一。開戶按鈕是模擬，不收真實個資。
3. H2：已模擬連結華南帳戶才可建立交易草稿；讀取最新款項、選項、FX plan，預填收款方/SWIFT/reference；人工檢查與確認、首筆或高額額外確認、idempotency 防重送；保存來源與 revision。只送 mock endpoint，無真實交易。
4. 共用 UI、session demo、合併 PR、整合測試及部署；確保沒有 secrets、mock 明示、Demo 可重置。
## 交付
huanan 模組、users/bank_offers/transactions；共用 UI/DB/registry、部署指引。P1 H3 以參考編號/金額/幣別比對，未確認不標收到；H4 虛擬分區，不強制轉入資金。P2 自動換匯需正式授權及法遵，不實作。時間不足先取消 H3/H4 及 Landing 美化。
