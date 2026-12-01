from dataclasses import dataclass
from typing import Any, Literal


class BedrockGatewayError(RuntimeError):
    """An inference request failed or was rejected."""


class RetryableBedrockError(BedrockGatewayError):
    """The transport classified this failure as transient."""


@dataclass(frozen=True)
class BedrockRequest:
    messages: list[dict[str, Any]]
    inference_config: dict[str, Any]
    tool_config: dict[str, Any] | None = None
    synthetic: bool = False
    cache: bool = False

    def parameters(self) -> dict[str, Any]:
        parameters = {"messages": self.messages, "inferenceConfig": self.inference_config}
        if self.tool_config is not None:
            parameters["toolConfig"] = self.tool_config
        return parameters


@dataclass(frozen=True)
class BedrockResponse:
    output: dict[str, Any]
    mode: Literal["mock", "aws"]
