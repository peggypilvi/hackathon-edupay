"""F7 Agent 的「規劃與說明」層。

預設 deterministic：依事件類型選工具、用模板寫說明，測試與 demo 都不需要金鑰。
AGENT_REASONER=gemini 或 bedrock 時改由 LLM：
- 選工具：只能從 TOOLS 裡挑；REQUIRED_TOOLS 一定會執行，未知名稱直接忽略。
- 寫說明：只拿到工具結果的摘要；說明裡出現任何不在事實中的數字就丟棄、改用模板。
LLM 失敗一律退回 deterministic，不影響計算結果。LLM 不能改任何數值，也拿不到交易工具。
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

from app.modules.agent.tools import REQUIRED_TOOLS, TOOLS

EVENT_TOOLS = {
    "document_confirmed": REQUIRED_TOOLS + ("read_huanan_quote",),
    "fx_changed": REQUIRED_TOOLS + ("read_huanan_quote",),
    "funding_changed": REQUIRED_TOOLS,
    "manual_refresh": REQUIRED_TOOLS + ("read_huanan_quote",),
}
MAX_EXPLANATION = 600
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


class Reasoner(Protocol):
    name: str

    def select_tools(self, event: dict) -> list[str]: ...

    def explain(self, facts: dict) -> str | None: ...


def ordered_tools(selected: list[str], event_type: str) -> list[str]:
    """補上必要工具、去掉未知名稱，並依 TOOLS 定義順序執行（資料先讀、再計算）。"""
    wanted = set(REQUIRED_TOOLS) | {name for name in selected if name in TOOLS}
    del event_type
    return [name for name in TOOLS if name in wanted]


class DeterministicReasoner:
    name = "deterministic"

    def select_tools(self, event: dict) -> list[str]:
        return list(EVENT_TOOLS.get(event["type"], REQUIRED_TOOLS))

    def explain(self, facts: dict) -> str | None:
        return None  # 由 orchestrator 用模板產生


def numbers_grounded(text: str, facts: dict) -> bool:
    """說明中的每個數字都必須在事實 JSON 裡出現過（去掉千分位後比對）。"""
    source = json.dumps(facts, ensure_ascii=False).replace(",", "")
    return all(n.replace(",", "") in source for n in _NUMBER.findall(text))


_SELECT_PROMPT = """你是留學繳費規劃助理的排程器。根據事件決定要呼叫哪些唯讀工具。
只回 JSON：{{"tools": ["tool_name", ...]}}。不能發明工具，也沒有任何交易工具。
事件：{event}
可用工具：{tools}"""

_EXPLAIN_PROMPT = """用繁體中文寫 2–3 句話，向使用者說明這次重新規劃改了什麼、建議下一步。
只能使用下方事實中的數字，不得自行計算、預測匯率或保證省錢；提醒這是模擬資料。
只回 JSON：{{"explanation": "..."}}
事實：{facts}"""


class LLMReasoner:
    """共用的 LLM 邏輯；子類別只實作 _complete(prompt) -> str。"""

    name = "llm"

    def _complete(self, prompt: str) -> str:  # pragma: no cover - 由子類別實作
        raise NotImplementedError

    def _json(self, prompt: str) -> dict:
        text = self._complete(prompt).strip()
        if text.startswith("```"):
            text = text.strip("`").removeprefix("json").strip()
        payload = json.loads(text)
        if not isinstance(payload, dict):
            raise ValueError("LLM output is not an object")
        return payload

    def select_tools(self, event: dict) -> list[str]:
        tools = [{"name": t.name, "description": t.description} for t in TOOLS.values()]
        payload = self._json(_SELECT_PROMPT.format(
            event=json.dumps({"type": event["type"]}, ensure_ascii=False),
            tools=json.dumps(tools, ensure_ascii=False)))
        names = payload.get("tools")
        if not isinstance(names, list):
            raise ValueError("tools must be a list")
        return [n for n in names if isinstance(n, str)]

    def explain(self, facts: dict) -> str | None:
        payload = self._json(_EXPLAIN_PROMPT.format(facts=json.dumps(facts, ensure_ascii=False)))
        text = payload.get("explanation")
        if not isinstance(text, str) or not text.strip():
            return None
        text = text.strip()[:MAX_EXPLANATION]
        return text if numbers_grounded(text, facts) else None


class GeminiReasoner(LLMReasoner):
    name = "gemini"

    def __init__(self, client: Any, model_id: str) -> None:
        self._client = client
        self._model_id = model_id

    def _complete(self, prompt: str) -> str:
        from google.genai import types
        response = self._client.models.generate_content(
            model=self._model_id, contents=[prompt],
            config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=512,
                                               response_mime_type="application/json"))
        return response.text or ""


class BedrockReasoner(LLMReasoner):
    name = "bedrock"

    def __init__(self, client: Any, model_id: str) -> None:
        self._client = client
        self._model_id = model_id

    def _complete(self, prompt: str) -> str:
        response = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"temperature": 0.0, "maxTokens": 512})
        parts = response["output"]["message"]["content"]
        return "".join(p.get("text", "") for p in parts)


def configured_reasoner() -> Reasoner:
    provider = os.getenv("AGENT_REASONER", "deterministic").strip().lower()
    try:
        if provider == "gemini":
            key = os.getenv("GEMINI_API_KEY", "").strip()
            if key and not key.startswith("REPLACE_WITH_"):
                from google import genai
                model = os.getenv("GEMINI_MODEL_ID", "").strip() or "gemini-3.1-flash-lite"
                return GeminiReasoner(genai.Client(api_key=key), model)
        if provider == "bedrock":
            model = os.getenv("BEDROCK_MODEL_ID", "").strip()
            if model and not model.startswith("REPLACE_WITH_"):
                import boto3
                from botocore.config import Config
                region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
                client = boto3.client("bedrock-runtime", region_name=region or None,
                                      config=Config(connect_timeout=5, read_timeout=30,
                                                    retries={"max_attempts": 1}))
                return BedrockReasoner(client, model)
    except Exception:  # noqa: BLE001 設定錯誤時退回 deterministic，不擋重規劃
        pass
    return DeterministicReasoner()
