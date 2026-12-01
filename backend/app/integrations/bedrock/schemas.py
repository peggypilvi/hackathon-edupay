"""Shared Bedrock Gateway request / result types.

Messages, system prompts and tool configs use the Bedrock Converse API shape
unchanged, so code written against ``bedrock-runtime.converse`` ports directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class GatewayMode(str, Enum):
    MOCK = "mock"
    AWS = "aws"


@dataclass(frozen=True)
class GatewaySettings:
    mode: GatewayMode = GatewayMode.MOCK
    region: str | None = None
    profile: str | None = None
    model_id: str | None = None
    # Team limit is 1 request/second; 1.1s keeps a safety margin.
    request_interval_seconds: float = 1.1
    max_retries: int = 2
    timeout_seconds: float = 60.0
    # Callers waiting longer than this for a slot get GatewayBusyError instead of queueing forever.
    max_queue_wait_seconds: float = 30.0
    cache_ttl_seconds: float = 600.0
    cache_max_entries: int = 256
    # Optional file shared by every process on one host so they use one rate limit.
    rate_limit_file: str | None = None
    # Default cap on output tokens; Bedrock reserves quota for the max when unset.
    default_max_tokens: int = 1024


@dataclass
class ConverseRequest:
    """One model call.

    ``purpose`` names the caller (e.g. ``"A.document_extraction"``) for metrics and logs.
    """

    purpose: str
    messages: list[dict[str, Any]]
    system: list[dict[str, Any]] | None = None
    inference_config: dict[str, Any] = field(default_factory=dict)
    tool_config: dict[str, Any] | None = None
    model_id: str | None = None
    # Caching is only safe for deterministic calls; callers opt out for anything non-idempotent.
    cache: bool = True


@dataclass(frozen=True)
class ConverseResult:
    text: str
    content: list[dict[str, Any]]
    stop_reason: str | None
    usage: dict[str, Any]
    model_id: str
    provider: str  # "bedrock" or "mock"
    is_mock: bool
    cached: bool
    latency_ms: int
    attempts: int
    raw: dict[str, Any]

    def tool_uses(self) -> list[dict[str, Any]]:
        return [block["toolUse"] for block in self.content if "toolUse" in block]


class BedrockGatewayError(Exception):
    """Base class; ``code`` is stable for API error mapping."""

    code = "AI_GATEWAY_ERROR"


class GatewayConfigError(BedrockGatewayError):
    code = "AI_GATEWAY_CONFIG"


class GatewayBusyError(BedrockGatewayError):
    """The shared queue is too long; try again later instead of piling up requests."""

    code = "AI_GATEWAY_BUSY"


class GatewayThrottledError(BedrockGatewayError):
    code = "AI_THROTTLED"


class GatewayUnavailableError(BedrockGatewayError):
    code = "AI_UNAVAILABLE"


class GatewayRequestError(BedrockGatewayError):
    """Non-retryable request problem (validation, access denied, missing model)."""

    code = "AI_REQUEST_REJECTED"
