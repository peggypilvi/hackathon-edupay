"""Shared Bedrock Gateway: mock mode, rate limiting, retries, cache, metrics. No AWS calls."""

import threading

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

from app.integrations.bedrock import (
    MOCK_TEXT,
    BedrockGateway,
    ConverseRequest,
    GatewayBusyError,
    GatewayConfigError,
    GatewayMode,
    GatewayRequestError,
    GatewaySettings,
    GatewayThrottledError,
    MockProvider,
    build_gateway,
    reset_gateway,
    settings_from_env,
)
from app.integrations.bedrock.rate_limiter import FileRateLimiter, InProcessRateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []
        self.lock = threading.Lock()

    def time(self) -> float:
        with self.lock:
            return self.now

    def sleep(self, seconds: float) -> None:
        with self.lock:
            self.sleeps.append(seconds)
            self.now += seconds


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, "Converse")


class ScriptedProvider:
    """Raises the scripted errors in order, then succeeds."""

    name = "bedrock"
    is_mock = False

    def __init__(self, errors: list[Exception] | None = None) -> None:
        self.errors = list(errors or [])
        self.payloads: list[dict] = []

    def converse(self, payload, *, purpose=""):
        self.payloads.append(payload)
        if self.errors:
            raise self.errors.pop(0)
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": "ok"}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 5, "outputTokens": 1},
        }


def _aws_gateway(provider, clock, **overrides) -> BedrockGateway:
    settings = GatewaySettings(mode=GatewayMode.AWS, model_id="test-model", **overrides)
    limiter = InProcessRateLimiter(
        settings.request_interval_seconds,
        max_wait_seconds=settings.max_queue_wait_seconds,
        clock=clock.time,
        sleep=clock.sleep,
    )
    return BedrockGateway(settings, provider=provider, limiter=limiter, clock=clock.time, sleep=clock.sleep)


def _req(text="hi", **kwargs) -> ConverseRequest:
    return ConverseRequest(purpose="T.test", messages=[{"role": "user", "content": [{"text": text}]}], **kwargs)


def test_mock_mode_needs_no_aws_and_is_labelled(monkeypatch):
    monkeypatch.delenv("BEDROCK_MODE", raising=False)
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    gateway = build_gateway(settings_from_env())
    result = gateway.converse(_req())
    assert gateway.mode is GatewayMode.MOCK
    assert result.is_mock and result.provider == "mock"
    assert result.text == MOCK_TEXT


def test_mock_responders_per_purpose_and_tool_use():
    gateway = build_gateway(GatewaySettings())
    gateway.mock.register("C.agent", lambda payload: {"tool_use": {"toolUseId": "t1", "name": "replan", "input": {}}})
    result = gateway.converse(ConverseRequest(purpose="C.agent", messages=[], cache=False))
    assert result.stop_reason == "tool_use"
    assert result.tool_uses()[0]["name"] == "replan"
    assert gateway.converse(_req()).text == MOCK_TEXT


def test_max_tokens_default_is_always_sent():
    clock = FakeClock()
    provider = ScriptedProvider()
    _aws_gateway(provider, clock).converse(_req())
    assert provider.payloads[0]["inferenceConfig"]["maxTokens"] == 1024
    assert provider.payloads[0]["modelId"] == "test-model"


def test_requests_are_spaced_by_interval():
    clock = FakeClock()
    gateway = _aws_gateway(ScriptedProvider(), clock)
    for index in range(3):
        gateway.converse(_req(f"q{index}", cache=False))
    # First call goes immediately; each later call waits the full interval.
    assert clock.sleeps == pytest.approx([1.1, 1.1])


def test_rate_limiter_serialises_threads():
    clock = FakeClock()
    limiter = InProcessRateLimiter(1.1, max_wait_seconds=60, clock=clock.time, sleep=lambda s: None)
    waits: list[float] = []
    threads = [threading.Thread(target=lambda: waits.append(limiter.acquire())) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(waits) == pytest.approx([0, 1.1, 2.2, 3.3, 4.4])


def test_queue_too_long_is_rejected_not_queued():
    clock = FakeClock()
    limiter = InProcessRateLimiter(1.1, max_wait_seconds=2.0, clock=clock.time, sleep=lambda s: None)
    assert limiter.acquire() == 0
    assert limiter.acquire() == pytest.approx(1.1)
    # The next slot is 2.2s away, beyond the 2.0s cap.
    with pytest.raises(GatewayBusyError):
        limiter.acquire()
    # A rejected caller does not consume a slot.
    clock.now += 1.1
    assert limiter.acquire() == pytest.approx(1.1)


def test_file_limiter_shares_slots_across_instances(tmp_path):
    clock = FakeClock()
    path = str(tmp_path / "bedrock.slot")
    first = FileRateLimiter(path, 1.1, max_wait_seconds=60, clock=clock.time, sleep=lambda s: None)
    second = FileRateLimiter(path, 1.1, max_wait_seconds=60, clock=clock.time, sleep=lambda s: None)
    assert first.acquire() == 0
    assert second.acquire() == pytest.approx(1.1)
    assert first.acquire() == pytest.approx(2.2)


def test_throttling_retries_through_limiter_then_succeeds():
    clock = FakeClock()
    provider = ScriptedProvider([_client_error("ThrottlingException")])
    gateway = _aws_gateway(provider, clock)
    result = gateway.converse(_req())
    assert result.text == "ok" and result.attempts == 2
    assert len(provider.payloads) == 2
    metrics = gateway.metrics()
    assert metrics["retries"] == 1 and metrics["throttled"] == 1


def test_retries_are_bounded():
    clock = FakeClock()
    provider = ScriptedProvider([_client_error("ThrottlingException")] * 5)
    gateway = _aws_gateway(provider, clock, max_retries=2)
    with pytest.raises(GatewayThrottledError):
        gateway.converse(_req())
    assert len(provider.payloads) == 3
    assert gateway.metrics()["errors"] == 1


def test_timeouts_are_retried():
    clock = FakeClock()
    provider = ScriptedProvider([ReadTimeoutError(endpoint_url="https://bedrock")])
    assert _aws_gateway(provider, clock).converse(_req()).attempts == 2


def test_validation_and_access_errors_are_not_retried():
    for code in ("ValidationException", "AccessDeniedException"):
        provider = ScriptedProvider([_client_error(code)])
        with pytest.raises(GatewayRequestError):
            _aws_gateway(provider, FakeClock()).converse(_req())
        assert len(provider.payloads) == 1


def test_cache_hits_skip_provider_and_limiter():
    clock = FakeClock()
    provider = ScriptedProvider()
    gateway = _aws_gateway(provider, clock)
    gateway.converse(_req("same"))
    second = gateway.converse(_req("same"))
    assert second.cached and len(provider.payloads) == 1
    assert clock.sleeps == []
    gateway.converse(_req("same", cache=False))
    assert len(provider.payloads) == 2


def test_cache_key_hashes_document_bytes():
    clock = FakeClock()
    provider = ScriptedProvider()
    gateway = _aws_gateway(provider, clock)
    doc = lambda data: [{"role": "user", "content": [{"document": {"format": "pdf", "name": "d", "source": {"bytes": data}}}]}]
    gateway.converse(ConverseRequest(purpose="A.doc", messages=doc(b"one")))
    gateway.converse(ConverseRequest(purpose="A.doc", messages=doc(b"two")))
    assert len(provider.payloads) == 2


def test_runtime_client_is_drop_in_for_converse():
    gateway = build_gateway(GatewaySettings())
    raw = gateway.runtime_client("A.document_extraction").converse(
        modelId="ignored-in-mock",
        messages=[{"role": "user", "content": [{"text": "x"}]}],
        inferenceConfig={"temperature": 0.0, "maxTokens": 10},
    )
    assert raw["output"]["message"]["content"][0]["text"] == MOCK_TEXT
    assert raw["edupay"]["is_mock"] is True


def test_env_rejects_unsafe_or_incomplete_aws_config(monkeypatch):
    monkeypatch.setenv("BEDROCK_MODE", "aws")
    monkeypatch.setenv("BEDROCK_REQUEST_INTERVAL_SECONDS", "0.5")
    with pytest.raises(GatewayConfigError):
        settings_from_env()
    monkeypatch.setenv("BEDROCK_REQUEST_INTERVAL_SECONDS", "1.1")
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    with pytest.raises(GatewayConfigError):
        build_gateway(settings_from_env())
    monkeypatch.setenv("BEDROCK_MODE", "gpt")
    with pytest.raises(GatewayConfigError):
        settings_from_env()
    reset_gateway()


def test_mock_property_refuses_in_aws_mode():
    gateway = _aws_gateway(ScriptedProvider(), FakeClock())
    with pytest.raises(GatewayConfigError):
        _ = gateway.mock


def test_mock_provider_records_calls():
    provider = MockProvider()
    provider.converse({"modelId": "m"}, purpose="A.x")
    assert provider.calls[0]["purpose"] == "A.x"
