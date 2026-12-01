"""Centralised request spacing for the team's single Bedrock quota (<= 1 request/second).

Each caller reserves the next free slot (FIFO by arrival) and sleeps until it.
The lock is held only while reserving, never while sleeping, so the queue does
not block unrelated work. Retries call ``acquire`` again and are spaced the same way.

Scope:
- ``InProcessRateLimiter`` covers every thread in one process.
- ``FileRateLimiter`` covers every process on one host (several uvicorn workers,
  scripts, tests) that points at the same file.
Neither limits other machines. Team-level compliance therefore means only one
deployment runs in AWS mode at a time (see docs/AWS_CONSTRAINTS.md).
"""

from __future__ import annotations

import fcntl
import os
import threading
import time
from collections.abc import Callable
from typing import Protocol

from app.integrations.bedrock.schemas import GatewayBusyError


class RateLimiter(Protocol):
    def acquire(self) -> float:
        """Block until this caller may send one request; return seconds waited."""
        ...


class InProcessRateLimiter:
    def __init__(
        self,
        interval_seconds: float,
        *,
        max_wait_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if interval_seconds < 0:
            raise ValueError("interval_seconds must be >= 0")
        self._interval = interval_seconds
        self._max_wait = max_wait_seconds
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_slot = float("-inf")

    def acquire(self) -> float:
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot)
            wait = slot - now
            if wait > self._max_wait:
                raise GatewayBusyError(
                    f"AI 請求排隊超過 {self._max_wait:.0f} 秒，請稍後再試。"
                )
            self._next_slot = slot + self._interval
        if wait > 0:
            self._sleep(wait)
        return wait


class FileRateLimiter:
    """Same slot reservation, with the next slot stored in a file under an exclusive flock.

    Uses wall-clock time because monotonic clocks are not comparable across processes.
    """

    def __init__(
        self,
        path: str,
        interval_seconds: float,
        *,
        max_wait_seconds: float,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._path = path
        self._interval = interval_seconds
        self._max_wait = max_wait_seconds
        self._clock = clock
        self._sleep = sleep
        self._thread_lock = threading.Lock()

    def acquire(self) -> float:
        with self._thread_lock:
            fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                raw = os.read(fd, 64).decode("ascii", "ignore").strip()
                try:
                    next_slot = float(raw)
                except ValueError:
                    next_slot = float("-inf")
                now = self._clock()
                slot = max(now, next_slot)
                wait = slot - now
                if wait > self._max_wait:
                    raise GatewayBusyError(
                        f"AI 請求排隊超過 {self._max_wait:.0f} 秒，請稍後再試。"
                    )
                os.lseek(fd, 0, os.SEEK_SET)
                os.ftruncate(fd, 0)
                os.write(fd, repr(slot + self._interval).encode("ascii"))
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
        if wait > 0:
            self._sleep(wait)
        return wait


class NoopRateLimiter:
    """Used in mock mode only: mock calls never reach AWS."""

    def acquire(self) -> float:
        return 0.0
