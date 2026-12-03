import os
from typing import Protocol

from .approved_documents import is_approved_demo_pdf

from .schemas import BedrockGatewayError, BedrockRequest, BedrockResponse, RetryableBedrockError


class BedrockProvider(Protocol):
    def invoke(self, request: BedrockRequest) -> BedrockResponse: ...


def _allowed_block(block: dict) -> bool:
    if set(block) == {"text"}:
        return isinstance(block["text"], str)
    if set(block) != {"document"} or os.getenv("BEDROCK_APPROVED_PDF_DEMO") != "true":
        return False
    document = block["document"]
    if not isinstance(document, dict) or document.get("format") != "pdf":
        return False
    source = document.get("source")
    return isinstance(source, dict) and set(source) == {"bytes"} and is_approved_demo_pdf(
        source["bytes"], "application/pdf",
    )


class AwsBedrockProvider:
    def __init__(self, *, region: str, model_id: str, profile: str | None = None):
        import boto3
        from botocore.config import Config

        self.model_id = model_id
        self.client = boto3.Session(profile_name=profile).client(
            "bedrock-runtime", region_name=region,
            config=Config(connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 1}),
        )

    def invoke(self, request: BedrockRequest) -> BedrockResponse:
        from botocore.exceptions import BotoCoreError, ClientError, ConnectionError, HTTPClientError

        if not request.synthetic or not request.messages or any(
            not message.get("content") or any(
                not _allowed_block(block)
                for block in message["content"]
            )
            for message in request.messages
        ):
            raise BedrockGatewayError("AWS mode requires approved synthetic input; unverified uploads are disabled.")

        try:
            output = self.client.converse(modelId=self.model_id, **request.parameters())
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            if code in {"ThrottlingException", "ServiceUnavailableException", "InternalServerException"}:
                raise RetryableBedrockError("Bedrock temporarily rejected the request.") from None
            raise BedrockGatewayError("Bedrock rejected the request.") from None
        except (ConnectionError, HTTPClientError):
            raise RetryableBedrockError("Bedrock transport temporarily unavailable.") from None
        except BotoCoreError:
            raise BedrockGatewayError("Bedrock transport unavailable.") from None
        return BedrockResponse(output, "aws")
