# A｜文件與繳費的 AWS 開發入口

任務與 checklist 以 [A.md](A.md) 為準。文件理解、跨文件關係抽取由 A 負責。與 D 的 [Gateway](../../backend/app/integrations/bedrock/README.md) 共用請求介面，使用 Mock 測試格式與人工覆核。A 已確認主辦方允許完全虛構的合成財務文件用於開發／測試；一般上傳仍不可流向 AWS，待 D 審查伺服器端可信 fixture provenance 及 Gateway 支援後才做受控整合。金額和抵扣依確定性程式及 [資料契約](../DATA.md)。
