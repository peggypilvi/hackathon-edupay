from collections.abc import Callable
from math import isfinite
from time import monotonic, sleep

from .schemas import BedrockGatewayError


class RequestPacer:
    """Used by the queue's single worker, including on every retry."""

    def __init__(self, interval: float, *, clock: Callable[[], float] = monotonic,
                 pause: Callable[[float], None] = sleep):
        if not isfinite(interval) or interval < 1.1:
            raise ValueError("Bedrock request interval must be at least 1.1 seconds.")
        self.interval = interval
        self.clock = clock
        self.pause = pause
        self.next_start = 0.0

    def wait(self, deadline: float, backoff: float = 0) -> None:
        start = max(self.next_start, self.clock() + backoff)
        while (remaining := start - self.clock()) > 0:
            if start >= deadline:
                raise BedrockGatewayError("Bedrock request timed out in the queue.")
            self.pause(remaining)
        now = self.clock()
        if now >= deadline:
            raise BedrockGatewayError("Bedrock request timed out in the queue.")
        self.next_start = now + self.interval

    def complete(self) -> None:
        # Space attempts conservatively, including transport setup time.
        self.next_start = self.clock() + self.interval
