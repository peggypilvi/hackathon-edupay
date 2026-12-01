"""Real Bedrock provider: a thin wrapper over ``bedrock-runtime.converse``.

botocore's own retries are disabled (``total_max_attempts=1``) so that every
attempt, including retries, goes through the gateway's shared rate limiter.
"""

from __future__ import annotations

from typing import Any, Protocol


class ConverseProvider(Protocol):
    name: str
    is_mock: bool

    def converse(self, payload: dict[str, Any], *, purpose: str = "") -> dict[str, Any]:
        """Send one Converse request (already-built kwargs) and return the raw response."""
        ...


class BedrockProvider:
    name = "bedrock"
    is_mock = False

    def __init__(
        self,
        *,
        region: str | None,
        profile: str | None,
        timeout_seconds: float,
        client: Any | None = None,
    ) -> None:
        if client is None:
            # Imported lazily so mock mode works without AWS libraries configured.
            import boto3
            from botocore.config import Config

            # Credentials come from the standard provider chain (profile, env, container role).
            session = boto3.Session(profile_name=profile or None, region_name=region or None)
            client = session.client(
                "bedrock-runtime",
                config=Config(
                    retries={"total_max_attempts": 1, "mode": "standard"},
                    connect_timeout=min(10.0, timeout_seconds),
                    read_timeout=timeout_seconds,
                ),
            )
        self._client = client

    def converse(self, payload: dict[str, Any], *, purpose: str = "") -> dict[str, Any]:
        return self._client.converse(**payload)
