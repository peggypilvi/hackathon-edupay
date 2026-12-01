import hashlib
import json
import os
from collections import Counter, OrderedDict
from concurrent.futures import Future, TimeoutError
from copy import deepcopy
from functools import lru_cache
from math import isfinite
from queue import Full, Queue
from threading import Lock, Thread
from time import monotonic

from .mock_provider import MockBedrockProvider
from .provider import AwsBedrockProvider, BedrockProvider
from .rate_limiter import RequestPacer
from .schemas import BedrockGatewayError, BedrockRequest, BedrockResponse, RetryableBedrockError


class BedrockGateway:
    def __init__(self, provider: BedrockProvider, pacer: RequestPacer | None = None,
                 *, max_retries: int = 2, queue_size: int = 16):
        if not 0 <= max_retries <= 2 or queue_size < 1:
            raise ValueError("Bedrock supports 0–2 retries and requires a bounded queue.")
        self.provider = provider
        self.pacer = pacer
        self.max_retries = max_retries
        self.queue: Queue[tuple[BedrockRequest, float, Future[BedrockResponse]]] = Queue(queue_size)
        self.cache: OrderedDict[str, tuple[float, BedrockResponse]] = OrderedDict()
        self._metrics: Counter[str] = Counter()
        self._lock = Lock()
        Thread(target=self._work, name="bedrock-gateway", daemon=True).start()

    def _count(self, key: str) -> None:
        with self._lock:
            self._metrics[key] += 1

    def metrics(self) -> dict[str, int]:
        with self._lock:
            return dict(self._metrics, queued=self.queue.qsize())

    def invoke(self, request: BedrockRequest, *, timeout: float = 30) -> BedrockResponse:
        if not isfinite(timeout) or timeout <= 0:
            raise ValueError("Bedrock timeout must be positive and finite.")
        future: Future[BedrockResponse] = Future()
        self._count("requests")
        try:
            self.queue.put_nowait((deepcopy(request), monotonic() + timeout, future))
        except Full:
            self._count("queue_full")
            raise BedrockGatewayError("Bedrock request queue is full.") from None
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()
            self._count("caller_timeouts")
            raise BedrockGatewayError("Bedrock request timed out.") from None

    def _work(self) -> None:
        while True:
            request, deadline, future = self.queue.get()
            try:
                if future.set_running_or_notify_cancel():
                    try:
                        future.set_result(self._invoke(request, deadline))
                    except Exception as error:
                        self._count("failures")
                        future.set_exception(error)
            finally:
                self.queue.task_done()

    def _invoke(self, request: BedrockRequest, deadline: float) -> BedrockResponse:
        if monotonic() >= deadline:
            raise BedrockGatewayError("Bedrock request timed out in the queue.")
        key = None
        if request.synthetic and request.cache:
            serialized = json.dumps(request.parameters(), sort_keys=True, separators=(",", ":"))
            key = hashlib.sha256(serialized.encode()).hexdigest()
            cached = self.cache.get(key)
            if cached is not None and cached[0] > monotonic():
                self._count("cache_hits")
                self.cache.move_to_end(key)
                return deepcopy(cached[1])

        for attempt in range(self.max_retries + 1):
            if self.pacer is not None:
                self.pacer.wait(deadline, backoff=0 if attempt == 0 else 2 ** (attempt - 1))
            if monotonic() >= deadline:
                raise BedrockGatewayError("Bedrock request timed out.")
            self._count("attempts")
            if attempt:
                self._count("retries")
            try:
                result = self.provider.invoke(request)
            except RetryableBedrockError:
                self._count("transient_errors")
                if attempt == self.max_retries:
                    raise
                continue
            finally:
                if self.pacer is not None:
                    self.pacer.complete()
            if monotonic() >= deadline:
                raise BedrockGatewayError("Bedrock request timed out.")
            if key is not None:
                self.cache[key] = (monotonic() + 300, deepcopy(result))
                self.cache.move_to_end(key)
                if len(self.cache) > 64:
                    self.cache.popitem(last=False)
            return result
        raise AssertionError("Retry loop exhausted without a result.")


_creation_lock = Lock()


@lru_cache(maxsize=1)
def _configured_gateway() -> BedrockGateway:
    mode = os.getenv("BEDROCK_MODE", "mock").strip().lower()
    if mode == "mock":
        return BedrockGateway(MockBedrockProvider(), max_retries=0)
    if mode != "aws":
        raise BedrockGatewayError("BEDROCK_MODE must be mock or aws.")
    if os.getenv("BEDROCK_SINGLE_GATEWAY_OWNER") != "true":
        raise BedrockGatewayError("AWS mode requires one coordinated team gateway.")
    model = os.getenv("BEDROCK_MODEL_ID", "").strip()
    region = (os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "").strip()
    if not model or not region:
        raise BedrockGatewayError("AWS mode requires the approved Bedrock model and Region.")
    try:
        pacer = RequestPacer(float(os.getenv("BEDROCK_REQUEST_INTERVAL_SECONDS", "1.1")))
        retries = int(os.getenv("BEDROCK_MAX_RETRIES", "2"))
        provider = AwsBedrockProvider(
            region=region, model_id=model, profile=os.getenv("AWS_PROFILE") or None,
        )
        return BedrockGateway(provider, pacer, max_retries=retries)
    except Exception:
        raise BedrockGatewayError("Bedrock AWS configuration could not be initialized.") from None


def get_bedrock_gateway() -> BedrockGateway:
    with _creation_lock:
        return _configured_gateway()


def smoke_test() -> None:
    result = get_bedrock_gateway().invoke(BedrockRequest(
        messages=[{"role": "user", "content": [{"text": "Reply with the word READY."}]}],
        inference_config={"maxTokens": 16, "temperature": 0},
    synthetic=True))
    message = result.output.get("output", {}).get("message", {})
    if not any(block.get("text", "").strip() for block in message.get("content", [])):
        raise SystemExit("Bedrock smoke test did not return text.")
    print(f"Bedrock smoke test completed in {result.mode} mode.")


if __name__ == "__main__":
    smoke_test()
