# Shared Bedrock Gateway

這是 EduPay 呼叫 Amazon Bedrock 的唯一入口。D 維護這個模組，A、C 共用。其他模組不要自己建 `boto3.client("bedrock-runtime")`。

| 檔案 | 用途 |
|---|---|
| `client.py` | `BedrockGateway`：cache → 共用限流 → provider → 有上限的重試 → metrics；`get_gateway()`、`runtime_client()` |
| `provider.py` | 實際的 Bedrock Converse provider。關掉 botocore 內建重試，讓每次重試都經過限流 |
| `mock_provider.py` | 離線 Mock，回應格式與 Converse 相同，並標示 `is_mock` |
| `rate_limiter.py` | 依到達順序排隊，相鄰請求至少間隔 1.1 秒；可選檔案鎖讓同一台機器的多個 process 共用 |
| `schemas.py` | `ConverseRequest`、`ConverseResult`、設定與錯誤類別 |
| `smoke_test.py` | 最小線上測試：送一句合成 prompt，只發一個請求 |

## 用法

```python
from app.integrations.bedrock import ConverseRequest, get_gateway, BedrockGatewayError

result = get_gateway().converse(ConverseRequest(
    purpose="C.replan_explainer",          # 「成員.用途」，會寫進 metrics 與 log
    messages=[{"role": "user", "content": [{"text": "..."}]}],
    system=[{"text": "..."}],
    inference_config={"maxTokens": 512, "temperature": 0},
    tool_config=None,                      # C 的 tool calling 用 Converse 的 toolConfig 格式
))
result.text, result.tool_uses(), result.is_mock, result.cached
```

async 程式用 `await get_gateway().aconverse(...)`。

已經寫成 `client.converse(modelId=..., messages=..., inferenceConfig=...)` 的程式碼（例如 A 的 `BedrockDocumentExtractor`），可以直接換成：

```python
client = get_gateway().runtime_client("A.document_extraction")
```

注意：這個 client 丟出的是 `BedrockGatewayError` 子類別，不是 botocore 的 `ClientError`，呼叫端的 except 要跟著改。

## Mock 模式（預設）

`BEDROCK_MODE=mock` 不需要 AWS 憑證。沒有註冊回應時，Mock 回傳固定文字 `[MOCK] ...`。各模組可以依 `purpose` 註冊合成回應：

```python
get_gateway().mock.register("A.document_extraction", lambda payload: {"text": json.dumps(draft)})
get_gateway().mock.register("C.agent", lambda payload: {"tool_use": {"toolUseId": "t1", "name": "get_plan", "input": {}}})
```

Mock 結果的 `is_mock=True`、`provider="mock"`。畫面與文件不可以把它說成 Bedrock 推論結果。

## 限流、重試與快取

- 相鄰請求至少間隔 `BEDROCK_REQUEST_INTERVAL_SECONDS`，預設 1.1 秒，設定值不可小於 1.0。排隊預估超過 `BEDROCK_MAX_QUEUE_WAIT_SECONDS`（預設 30 秒）時，直接回 `GatewayBusyError`，不會無限排隊。
- 只重試 Throttling、ServiceUnavailable、ModelTimeout、InternalServer 與逾時，最多 `BEDROCK_MAX_RETRIES` 次（上限 3）。退避時間是指數加隨機，而且每次重試都要重新排隊。Validation 和 AccessDenied 不重試。
- 呼叫端沒有指定 `maxTokens` 時，自動設為 1024，避免 Bedrock 依模型上限預留配額。
- 相同請求在 TTL（預設 600 秒）內直接回傳快取，不呼叫 Bedrock。快取鍵對文件 bytes 只取 hash。結果不是決定性、或請求會造成副作用時，設 `cache=False`。
- `get_gateway().metrics()` 回傳請求數、實際呼叫數、快取命中、重試、throttle、錯誤、排隊時間、延遲與 token 數，也有依 `purpose` 分的統計。

## 限流的適用範圍（重要）

限流只在同一個 process 內有效。設定 `BEDROCK_RATE_LIMIT_FILE` 後，同一台機器的多個 process 也會共用。**不同組員的電腦無法互相限流。** 因此全隊同一時間只能有一台機器開 `BEDROCK_MODE=aws`，其他人一律用 Mock。規則見 [AWS_CONSTRAINTS](../../../../docs/AWS_CONSTRAINTS.md)。

## 驗證

```sh
cd backend && .venv/bin/python -m pytest ../tests/unit/test_bedrock_gateway.py -q
```

線上 smoke test 的方法見 [AWS_SETUP](../../../../docs/AWS_SETUP.md)。
