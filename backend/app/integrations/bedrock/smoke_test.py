"""Minimal Bedrock smoke test through the shared gateway: one synthetic prompt, one request.

    cd backend && BEDROCK_MODE=aws AWS_PROFILE=hackathon AWS_REGION=us-west-2 \
        BEDROCK_MODEL_ID=<inference profile id> python -m app.integrations.bedrock.smoke_test

Sends no personal or financial data. Exit code 0 on success.
"""

from __future__ import annotations

import json
import sys

from app.integrations.bedrock import BedrockGatewayError, ConverseRequest, get_gateway


def main() -> int:
    try:
        gateway = get_gateway()
        result = gateway.converse(
            ConverseRequest(
                purpose="D.smoke_test",
                messages=[{"role": "user", "content": [{"text": "Reply with exactly: EDUPAY_OK"}]}],
                inference_config={"maxTokens": 16, "temperature": 0},
                cache=False,
            )
        )
    except BedrockGatewayError as error:
        print(f"FAILED {error.code}: {error}", file=sys.stderr)
        if error.__cause__ is not None:
            print(f"  cause: {type(error.__cause__).__name__}: {error.__cause__}", file=sys.stderr)
        return 1
    print(json.dumps({
        "mode": gateway.mode.value,
        "provider": result.provider,
        "is_mock": result.is_mock,
        "model_id": result.model_id,
        "text": result.text,
        "usage": result.usage,
        "latency_ms": result.latency_ms,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
