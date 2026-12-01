from .schemas import BedrockRequest, BedrockResponse


class MockBedrockProvider:
    def invoke(self, request: BedrockRequest) -> BedrockResponse:
        # Empty structured result avoids inventing obligations for arbitrary uploads.
        return BedrockResponse({
            "output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}},
            "stopReason": "end_turn",
        }, "mock")
