"""Offline provider with the same response shape as Bedrock Converse.

Mock output is labelled (``provider="mock"``, ``is_mock=True``) and must never be
presented as real Bedrock inference.

Modules register canned responses per ``purpose`` so their features can be
developed and tested without AWS:

    gateway.mock.register("A.document_extraction", lambda payload: {"text": json.dumps(draft)})
    gateway.mock.register("C.replan_explainer", lambda payload: {"tool_use": {...}})
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

MOCK_TEXT = "[MOCK] 這是 EduPay 模擬 AI 回應，非實際 Bedrock 推論。"

MockResponder = Callable[[dict[str, Any]], dict[str, Any]]


class MockProvider:
    name = "mock"
    is_mock = True

    def __init__(self) -> None:
        self._responders: dict[str, MockResponder] = {}
        self._lock = threading.Lock()
        self.calls: list[dict[str, Any]] = []

    def register(self, purpose: str, responder: MockResponder) -> None:
        """Responder returns ``{"text": str}``, ``{"tool_use": {...}}`` or a full raw response."""
        with self._lock:
            self._responders[purpose] = responder

    def unregister(self, purpose: str) -> None:
        with self._lock:
            self._responders.pop(purpose, None)

    def converse(self, payload: dict[str, Any], *, purpose: str = "") -> dict[str, Any]:
        with self._lock:
            self.calls.append({"purpose": purpose, "payload": payload})
            responder = self._responders.get(purpose)
        spec = responder(payload) if responder else {"text": MOCK_TEXT}
        if "output" in spec:
            return spec
        if "tool_use" in spec:
            content: list[dict[str, Any]] = [{"toolUse": spec["tool_use"]}]
            stop = "tool_use"
        else:
            content = [{"text": str(spec.get("text", MOCK_TEXT))}]
            stop = "end_turn"
        return {
            "output": {"message": {"role": "assistant", "content": content}},
            "stopReason": stop,
            "usage": {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0},
            "metrics": {"latencyMs": 0},
        }
