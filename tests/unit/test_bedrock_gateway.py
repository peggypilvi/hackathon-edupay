import os
import unittest
from threading import Event
from time import monotonic
from unittest.mock import patch

from app.integrations.bedrock.client import BedrockGateway, _configured_gateway
from app.integrations.bedrock.mock_provider import MockBedrockProvider
from app.integrations.bedrock.rate_limiter import RequestPacer
from app.integrations.bedrock.schemas import (
    BedrockGatewayError, BedrockRequest, BedrockResponse, RetryableBedrockError,
)

REQUEST = BedrockRequest(
    [{"role": "user", "content": [{"text": "Synthetic test"}]}], {},
    synthetic=True, cache=True,
)


class GatewayTests(unittest.TestCase):
    def test_mock_cache_returns_independent_results(self):
        gateway = BedrockGateway(MockBedrockProvider())
        first = gateway.invoke(REQUEST)
        first.output.clear()
        second = gateway.invoke(REQUEST)
        self.assertEqual(second.mode, "mock")
        self.assertIn("output", second.output)
        self.assertEqual(gateway.metrics()["attempts"], 1)
        self.assertEqual(gateway.metrics()["cache_hits"], 1)

    def test_retry_obeys_spacing_backoff_and_budget(self):
        clock = [monotonic()]
        starts = []
        attempts = []

        def advance(seconds):
            clock[0] += seconds

        class Provider:
            def invoke(self, request):
                starts.append(clock[0])
                if len(attempts) < 2:
                    attempts.append(request)
                    raise RetryableBedrockError("throttled")
                return BedrockResponse({}, "aws")

        gateway = BedrockGateway(
            Provider(), RequestPacer(1.1, clock=lambda: clock[0], pause=advance),
        )
        self.assertEqual(gateway.invoke(REQUEST).mode, "aws")
        self.assertEqual(len(starts), 3)
        self.assertAlmostEqual(starts[1] - starts[0], 1.1)
        self.assertAlmostEqual(starts[2] - starts[1], 2.0)
        self.assertEqual(gateway.metrics()["retries"], 2)

    def test_timeout_does_not_retry_in_flight_call(self):
        started, release = Event(), Event()

        class Provider:
            def invoke(self, request):
                started.set()
                release.wait(2)
                raise RetryableBedrockError("temporary")

        gateway = BedrockGateway(Provider(), RequestPacer(1.1))
        try:
            with self.assertRaisesRegex(BedrockGatewayError, "timed out"):
                gateway.invoke(REQUEST, timeout=.1)
            self.assertTrue(started.is_set())
        finally:
            release.set()
        gateway.queue.join()
        self.assertEqual(gateway.metrics()["attempts"], 1)

    def test_aws_mode_requires_team_gateway_opt_in(self):
        with patch.dict(os.environ, {"BEDROCK_MODE": "aws", "BEDROCK_SINGLE_GATEWAY_OWNER": "false"}):
            _configured_gateway.cache_clear()
            with self.assertRaisesRegex(BedrockGatewayError, "coordinated team gateway"):
                _configured_gateway()

    def test_interval_cannot_be_lower_than_team_safety_margin(self):
        with self.assertRaises(ValueError):
            RequestPacer(1)
