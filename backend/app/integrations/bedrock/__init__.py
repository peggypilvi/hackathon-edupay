"""Shared Bedrock Gateway (maintained by D; used by A and C). See README.md."""

from app.integrations.bedrock.client import (
    BedrockGateway,
    GatewayRuntimeClient,
    build_gateway,
    get_gateway,
    reset_gateway,
    settings_from_env,
)
from app.integrations.bedrock.mock_provider import MOCK_TEXT, MockProvider
from app.integrations.bedrock.schemas import (
    BedrockGatewayError,
    ConverseRequest,
    ConverseResult,
    GatewayBusyError,
    GatewayConfigError,
    GatewayMode,
    GatewayRequestError,
    GatewaySettings,
    GatewayThrottledError,
    GatewayUnavailableError,
)

__all__ = [
    "MOCK_TEXT",
    "BedrockGateway",
    "BedrockGatewayError",
    "ConverseRequest",
    "ConverseResult",
    "GatewayBusyError",
    "GatewayConfigError",
    "GatewayMode",
    "GatewayRequestError",
    "GatewayRuntimeClient",
    "GatewaySettings",
    "GatewayThrottledError",
    "GatewayUnavailableError",
    "MockProvider",
    "build_gateway",
    "get_gateway",
    "reset_gateway",
    "settings_from_env",
]
