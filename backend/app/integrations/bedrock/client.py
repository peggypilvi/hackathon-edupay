"""Shared Bedrock Gateway: the single path from EduPay code to Amazon Bedrock.

Every call goes through: cache lookup -> shared rate limiter -> provider ->
limited retries with backoff (each retry re-enters the rate limiter) -> metrics.

Use:
    from app.integrations.bedrock import ConverseRequest, get_gateway

    result = get_gateway().converse(ConverseRequest(
        purpose="C.replan_explainer",
        messages=[{"role": "user", "content": [{"text": "..."}]}],
        inference_config={"maxTokens": 512, "temperature": 0},
    ))
    result.text, result.is_mock

Code that already calls ``bedrock-runtime.converse(modelId=..., messages=...)``
can use ``get_gateway().runtime_client("A.document_extraction")`` as a drop-in client.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    NoCredentialsError,
    NoRegionError,
    ProfileNotFound,
    ReadTimeoutError,
)

from app.integrations.bedrock.mock_provider import MockProvider
from app.integrations.bedrock.provider import BedrockProvider, ConverseProvider
from app.integrations.bedrock.rate_limiter import (
    FileRateLimiter,
    InProcessRateLimiter,
    NoopRateLimiter,
    RateLimiter,
)
from app.integrations.bedrock.schemas import (
    BedrockGatewayError,
    ConverseRequest,
    ConverseResult,
    GatewayConfigError,
    GatewayMode,
    GatewayRequestError,
    GatewaySettings,
    GatewayThrottledError,
    GatewayUnavailableError,
)

logger = logging.getLogger("edupay.bedrock")

_THROTTLE_CODES = {"ThrottlingException", "TooManyRequestsException"}
_TRANSIENT_CODES = {
    "ServiceUnavailableException",
    "ModelTimeoutException",
    "InternalServerException",
    "ModelNotReadyException",
}
_BACKOFF_BASE_SECONDS = 2.0
_BACKOFF_CAP_SECONDS = 20.0


class _Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {
            "requests": 0,
            "provider_calls": 0,
            "cache_hits": 0,
            "retries": 0,
            "throttled": 0,
            "errors": 0,
            "queue_wait_ms_total": 0,
            "latency_ms_total": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "by_purpose": {},
            "last_error": None,
        }

    def add(self, purpose: str, **values: Any) -> None:
        with self._lock:
            bucket = self._data["by_purpose"].setdefault(
                purpose, {"requests": 0, "provider_calls": 0, "cache_hits": 0, "errors": 0}
            )
            for key, value in values.items():
                if key == "last_error":
                    self._data["last_error"] = value
                    continue
                self._data[key] += value
                if key in bucket:
                    bucket[key] += value

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            data = json.loads(json.dumps(self._data))
        calls = data["provider_calls"] or 1
        data["avg_latency_ms"] = round(data["latency_ms_total"] / calls)
        return data


class _ResponseCache:
    def __init__(self, *, ttl_seconds: float, max_entries: int, clock: Callable[[], float]) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._clock = clock
        self._lock = threading.Lock()
        self._items: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()

    def get(self, key: str) -> dict[str, Any] | None:
        if self._ttl <= 0:
            return None
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            expires, value = item
            if expires < self._clock():
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return value

    def put(self, key: str, value: dict[str, Any]) -> None:
        if self._ttl <= 0 or self._max <= 0:
            return
        with self._lock:
            self._items[key] = (self._clock() + self._ttl, value)
            self._items.move_to_end(key)
            while len(self._items) > self._max:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


def _json_default(value: object) -> str:
    # Document / image bytes are hashed so the key stays small and holds no content.
    if isinstance(value, (bytes, bytearray)):
        return "sha256:" + hashlib.sha256(value).hexdigest()
    return repr(value)


def _cache_key(payload: dict[str, Any]) -> str:
    blob = json.dumps(payload, sort_keys=True, default=_json_default, ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _text_of(content: list[dict[str, Any]]) -> str:
    return "\n".join(block["text"] for block in content if isinstance(block.get("text"), str))


class BedrockGateway:
    def __init__(
        self,
        settings: GatewaySettings,
        *,
        provider: ConverseProvider,
        limiter: RateLimiter,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self._limiter = limiter
        self._clock = clock
        self._sleep = sleep
        self._metrics = _Metrics()
        self._cache = _ResponseCache(
            ttl_seconds=settings.cache_ttl_seconds,
            max_entries=settings.cache_max_entries,
            clock=clock,
        )

    @property
    def mode(self) -> GatewayMode:
        return self.settings.mode

    @property
    def mock(self) -> MockProvider:
        """The mock provider, for registering canned responses. Only valid in mock mode."""
        if not isinstance(self.provider, MockProvider):
            raise GatewayConfigError("Gateway is not in mock mode.")
        return self.provider

    def metrics(self) -> dict[str, Any]:
        data = self._metrics.snapshot()
        data.update(
            mode=self.settings.mode.value,
            model_id=self.settings.model_id,
            region=self.settings.region,
            request_interval_seconds=self.settings.request_interval_seconds,
        )
        return data

    def clear_cache(self) -> None:
        self._cache.clear()

    def _payload(self, request: ConverseRequest) -> dict[str, Any]:
        model_id = request.model_id or self.settings.model_id
        if not model_id:
            if self.settings.mode is GatewayMode.AWS:
                raise GatewayConfigError("BEDROCK_MODEL_ID 未設定，無法呼叫 Bedrock。")
            model_id = "mock-model"
        inference = dict(request.inference_config)
        # Unset maxTokens makes Bedrock reserve quota for the model maximum.
        inference.setdefault("maxTokens", self.settings.default_max_tokens)
        payload: dict[str, Any] = {
            "modelId": model_id,
            "messages": request.messages,
            "inferenceConfig": inference,
        }
        if request.system:
            payload["system"] = request.system
        if request.tool_config:
            payload["toolConfig"] = request.tool_config
        return payload

    def converse(self, request: ConverseRequest) -> ConverseResult:
        purpose = request.purpose or "unspecified"
        payload = self._payload(request)
        self._metrics.add(purpose, requests=1)

        key = _cache_key(payload) if request.cache else None
        if key is not None:
            cached = self._cache.get(key)
            if cached is not None:
                self._metrics.add(purpose, cache_hits=1)
                return self._result(cached, payload, latency_ms=0, attempts=0, cached=True)

        attempts = 0
        while True:
            attempts += 1
            waited = self._limiter.acquire()
            started = self._clock()
            try:
                raw = self.provider.converse(payload, purpose=purpose)
            except Exception as error:  # classified below; unknown errors re-raise
                gateway_error, retryable = self._classify(error)
                if gateway_error is None:
                    raise
                if retryable and attempts <= self.settings.max_retries:
                    self._metrics.add(purpose, retries=1)
                    delay = min(
                        _BACKOFF_CAP_SECONDS, _BACKOFF_BASE_SECONDS * 2 ** (attempts - 1)
                    ) * (0.5 + random.random() / 2)
                    logger.warning(
                        "bedrock retry purpose=%s attempt=%d error=%s backoff=%.1fs",
                        purpose, attempts, type(gateway_error).__name__, delay,
                    )
                    self._sleep(delay)
                    continue
                self._metrics.add(
                    purpose,
                    errors=1,
                    last_error={"purpose": purpose, "code": gateway_error.code, "attempts": attempts},
                )
                logger.error(
                    "bedrock failed purpose=%s attempts=%d code=%s",
                    purpose, attempts, gateway_error.code,
                )
                raise gateway_error from error

            latency_ms = int((self._clock() - started) * 1000)
            usage = raw.get("usage") or {}
            self._metrics.add(
                purpose,
                provider_calls=1,
                latency_ms_total=latency_ms,
                queue_wait_ms_total=int(waited * 1000),
                input_tokens=int(usage.get("inputTokens") or 0),
                output_tokens=int(usage.get("outputTokens") or 0),
            )
            logger.info(
                "bedrock ok purpose=%s provider=%s attempts=%d latency_ms=%d",
                purpose, self.provider.name, attempts, latency_ms,
            )
            if key is not None:
                self._cache.put(key, raw)
            return self._result(raw, payload, latency_ms=latency_ms, attempts=attempts, cached=False)

    async def aconverse(self, request: ConverseRequest) -> ConverseResult:
        import asyncio

        return await asyncio.to_thread(self.converse, request)

    def runtime_client(self, purpose: str, *, cache: bool = True) -> "GatewayRuntimeClient":
        return GatewayRuntimeClient(self, purpose=purpose, cache=cache)

    def _result(
        self, raw: dict[str, Any], payload: dict[str, Any], *, latency_ms: int, attempts: int, cached: bool
    ) -> ConverseResult:
        message = (raw.get("output") or {}).get("message") or {}
        content = list(message.get("content") or [])
        return ConverseResult(
            text=_text_of(content),
            content=content,
            stop_reason=raw.get("stopReason"),
            usage=dict(raw.get("usage") or {}),
            model_id=payload["modelId"],
            provider=self.provider.name,
            is_mock=self.provider.is_mock,
            cached=cached,
            latency_ms=latency_ms,
            attempts=attempts,
            raw=raw,
        )

    def _classify(self, error: Exception) -> tuple[BedrockGatewayError | None, bool]:
        if isinstance(error, BedrockGatewayError):
            return error, False
        if isinstance(error, ClientError):
            code = error.response.get("Error", {}).get("Code", "")
            if code in _THROTTLE_CODES:
                self._metrics.add("throttle", throttled=1)
                return GatewayThrottledError("Bedrock 請求過於頻繁，已達重試上限。"), True
            if code in _TRANSIENT_CODES:
                return GatewayUnavailableError(f"Bedrock 暫時無法使用（{code}）。"), True
            return GatewayRequestError(f"Bedrock 拒絕請求（{code or 'ClientError'}）。"), False
        if isinstance(error, (ReadTimeoutError, ConnectTimeoutError, EndpointConnectionError)):
            return GatewayUnavailableError("Bedrock 連線逾時或無法連線。"), True
        if isinstance(error, (NoCredentialsError, ProfileNotFound, NoRegionError)):
            return GatewayConfigError("AWS 憑證或區域未設定。"), False
        if isinstance(error, BotoCoreError):
            return GatewayUnavailableError("Bedrock 呼叫失敗。"), False
        return None, False


class GatewayRuntimeClient:
    """Drop-in for ``boto3.client("bedrock-runtime")`` limited to ``converse``.

    Errors are gateway errors (``BedrockGatewayError``), not botocore errors.
    The raw dict gets an extra ``"edupay"`` key with provider / mock / cache flags.
    """

    def __init__(self, gateway: BedrockGateway, *, purpose: str, cache: bool) -> None:
        self._gateway = gateway
        self._purpose = purpose
        self._cache = cache

    def converse(
        self,
        *,
        messages: list[dict[str, Any]],
        modelId: str | None = None,
        inferenceConfig: dict[str, Any] | None = None,
        system: list[dict[str, Any]] | None = None,
        toolConfig: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = self._gateway.converse(
            ConverseRequest(
                purpose=self._purpose,
                messages=messages,
                system=system,
                inference_config=inferenceConfig or {},
                tool_config=toolConfig,
                model_id=modelId,
                cache=self._cache,
            )
        )
        raw = dict(result.raw)
        raw["edupay"] = {
            "provider": result.provider,
            "is_mock": result.is_mock,
            "cached": result.cached,
            "attempts": result.attempts,
        }
        return raw


def _float_env(name: str, default: float) -> float:
    value = os.environ.get(name, "").strip()
    return float(value) if value else default


def _int_env(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    return int(value) if value else default


def settings_from_env() -> GatewaySettings:
    mode_raw = os.environ.get("BEDROCK_MODE", "mock").strip().lower() or "mock"
    try:
        mode = GatewayMode(mode_raw)
    except ValueError as error:
        raise GatewayConfigError("BEDROCK_MODE 只能是 mock 或 aws。") from error
    interval = _float_env("BEDROCK_REQUEST_INTERVAL_SECONDS", 1.1)
    if interval < 1.0:
        # Team limit is 1 request/second; refuse settings that would break it.
        raise GatewayConfigError("BEDROCK_REQUEST_INTERVAL_SECONDS 不可小於 1.0（隊伍上限每秒 1 次）。")
    return GatewaySettings(
        mode=mode,
        region=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or None,
        profile=os.environ.get("AWS_PROFILE") or None,
        model_id=os.environ.get("BEDROCK_MODEL_ID") or None,
        request_interval_seconds=interval,
        max_retries=max(0, min(_int_env("BEDROCK_MAX_RETRIES", 2), 3)),
        timeout_seconds=_float_env("BEDROCK_TIMEOUT_SECONDS", 60.0),
        max_queue_wait_seconds=_float_env("BEDROCK_MAX_QUEUE_WAIT_SECONDS", 30.0),
        cache_ttl_seconds=_float_env("BEDROCK_CACHE_TTL_SECONDS", 600.0),
        rate_limit_file=os.environ.get("BEDROCK_RATE_LIMIT_FILE") or None,
        default_max_tokens=_int_env("BEDROCK_DEFAULT_MAX_TOKENS", 1024),
    )


def build_gateway(settings: GatewaySettings) -> BedrockGateway:
    if settings.mode is GatewayMode.MOCK:
        return BedrockGateway(settings, provider=MockProvider(), limiter=NoopRateLimiter())
    if not settings.model_id:
        raise GatewayConfigError("BEDROCK_MODE=aws 需要設定 BEDROCK_MODEL_ID。")
    if settings.rate_limit_file:
        limiter: RateLimiter = FileRateLimiter(
            settings.rate_limit_file,
            settings.request_interval_seconds,
            max_wait_seconds=settings.max_queue_wait_seconds,
        )
    else:
        limiter = InProcessRateLimiter(
            settings.request_interval_seconds, max_wait_seconds=settings.max_queue_wait_seconds
        )
    provider = BedrockProvider(
        region=settings.region, profile=settings.profile, timeout_seconds=settings.timeout_seconds
    )
    return BedrockGateway(settings, provider=provider, limiter=limiter)


@lru_cache(maxsize=1)
def get_gateway() -> BedrockGateway:
    """Process-wide gateway built from environment variables (one limiter per process)."""
    return build_gateway(settings_from_env())


def reset_gateway() -> None:
    """For tests: drop the cached gateway so the next call re-reads the environment."""
    get_gateway.cache_clear()
