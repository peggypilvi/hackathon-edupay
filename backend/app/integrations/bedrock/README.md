# Shared Bedrock Gateway

D 維護，A/C 共用。透過 `get_bedrock_gateway().invoke(BedrockRequest(...))` 呼叫，非同步路由請用 `asyncio.to_thread`。Provider 回應包含 Converse 格式的 `output` 以及 `mode`，兩種模式沿用相同型別。上層仍需驗證模型輸出。AWS 模式接受受信任服務標記的合成文字；本機核准 PDF Demo 另允許伺服器能按雜湊查證的 sample_set。不要將 HTTP 參數映射成 `synthetic=True`。其他文件走人工輸入。

- 單一程序內有一條有界 FIFO（16 筆）和一個 worker。請求滿額失敗，AWS 每次嘗試起始至少間隔 1.1 秒。SDK 只發一次，暫時性失敗最多重試兩次，退避 1、2 秒，並與間距共同作用。
- 呼叫者預設最多等 30 秒，含排隊與重試。進行中的 SDK 呼叫依連線／讀取逾時結束；呼叫者逾時後不啟動重試。AWS 失敗透過 Gateway 例外回傳。
- 僅對明確開啟 cache 的合成請求使用程序內快取（64 筆、5 分鐘）。核准 PDF 僅送推論且不啟用快取，也不記錄 prompt、模型輸出或憑證。內部計數可用 `metrics()` 讀取。
- 全隊限流條件是只有一個 AWS Gateway 程序、一個 ASGI worker、無其他直接推論。設定 `BEDROCK_SINGLE_GATEWAY_OWNER=true` 是操作確認，不是跨主機鎖。多程序部署須另做集中式 Gateway 或分散式協調，現階段不部署。

詳見 [AWS 設定](../../../../docs/AWS_SETUP.md) 與 [Agent 介面](../../../../docs/AGENT_DESIGN.md)。
