import asyncio
import json
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from app.modules.documents.extractor import (
    BedrockDocumentExtractor,
    DocumentExtractionOutputError,
    DocumentExtractionProviderError,
    configured_document_extractor,
)


class FakeBedrockClient:
    def __init__(self, response_text: str) -> None:
        self.response_text = response_text
        self.request: dict[str, object] | None = None

    def converse(self, **request: object) -> dict[str, object]:
        self.request = request
        return {
            "output": {
                "message": {
                    "content": [{"text": self.response_text}],
                }
            }
        }


@pytest.mark.parametrize(
    ("mime_type", "content_kind", "expected_format"),
    [
        ("application/pdf", "document", "pdf"),
        ("image/jpeg", "image", "jpeg"),
        ("image/png", "image", "png"),
    ],
)
def test_bedrock_extractor_sends_supported_file_and_parses_json(
    mime_type: str, content_kind: str, expected_format: str
) -> None:
    payload = {
        "proposed_obligations": [
            {
                "id": str(uuid4()),
                "name": "Tuition",
                "currency": "USD",
                "gross_amount": "16830",
                "due_date": "2027-07-15",
            }
        ]
    }
    client = FakeBedrockClient(json.dumps(payload))
    extractor = BedrockDocumentExtractor(client=client, model_id="test-model")

    result = asyncio.run(extractor.extract(content=b"synthetic file bytes", mime_type=mime_type))

    assert result == payload
    assert client.request is not None
    assert client.request["modelId"] == "test-model"
    messages = client.request["messages"]
    assert isinstance(messages, list)
    content = messages[0]["content"]
    assert isinstance(content, list)
    file_block = content[1]
    assert content_kind in file_block
    file_data = file_block[content_kind]
    assert isinstance(file_data, dict)
    assert file_data["format"] == expected_format
    assert file_data["source"]["bytes"] == b"synthetic file bytes"
    assert client.request["inferenceConfig"] == {"temperature": 0.0, "maxTokens": 4096}


def test_bedrock_extractor_rejects_non_json_output() -> None:
    extractor = BedrockDocumentExtractor(
        client=FakeBedrockClient("not JSON"), model_id="test-model"
    )

    with pytest.raises(DocumentExtractionOutputError, match="invalid JSON"):
        asyncio.run(extractor.extract(content=b"synthetic", mime_type="image/png"))


@pytest.mark.parametrize(
    "text",
    [
        '```json\n{"proposed_obligations": []}\n```',
        '```\n{"proposed_obligations": []}\n```',
        'Here is the result:\n{"proposed_obligations": []}\nLet me know if you need more.',
        '  {"proposed_obligations": []}  ',
    ],
)
def test_json_parser_accepts_code_fence_and_surrounding_prose(text: str) -> None:
    from app.modules.documents.extractor import _parse_json_payload

    assert _parse_json_payload(text) == {"proposed_obligations": []}


@pytest.mark.parametrize("text", ["no json here", '{"a": ', "[1, 2]", "```json\n[1]\n```", ""])
def test_json_parser_still_rejects_non_objects_and_broken_json(text: str) -> None:
    from app.modules.documents.extractor import _parse_json_payload

    with pytest.raises(DocumentExtractionOutputError):
        _parse_json_payload(text)


def test_bedrock_extractor_surfaces_provider_errors() -> None:
    class FailingClient:
        def converse(self, **request: object) -> dict[str, object]:
            assert request
            raise ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "denied"}},
                "Converse",
            )

    extractor = BedrockDocumentExtractor(client=FailingClient(), model_id="test-model")

    with pytest.raises(DocumentExtractionProviderError, match="service is unavailable"):
        asyncio.run(extractor.extract(content=b"synthetic", mime_type="image/png"))


def test_configured_bedrock_extractor_uses_mock_without_credentials(monkeypatch):
    monkeypatch.setenv("DOCUMENT_EXTRACTION_PROVIDER", "bedrock")
    monkeypatch.setenv("BEDROCK_MODE", "mock")
    configured_document_extractor.cache_clear()
    try:
        extractor = configured_document_extractor()
        assert extractor is not None
        assert asyncio.run(extractor.extract(content=b"synthetic", mime_type="image/png")) == {}
    finally:
        configured_document_extractor.cache_clear()


def test_configured_bedrock_extractor_does_not_forward_uploads_to_aws(monkeypatch):
    monkeypatch.setenv("DOCUMENT_EXTRACTION_PROVIDER", "bedrock")
    monkeypatch.setenv("BEDROCK_MODE", "aws")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "approved-model")
    configured_document_extractor.cache_clear()
    try:
        assert configured_document_extractor() is None
    finally:
        configured_document_extractor.cache_clear()


def test_aws_adapter_blocks_uploads_and_maps_throttling(monkeypatch):
    import boto3
    from app.integrations.bedrock.provider import AwsBedrockProvider
    from app.integrations.bedrock.schemas import BedrockGatewayError, BedrockRequest, RetryableBedrockError

    calls = []

    class FakeSession:
        def __init__(self, profile_name):
            assert profile_name == "sandbox-test"

        def client(self, service, *, region_name, config):
            assert service == "bedrock-runtime"
            assert region_name == "example-region"
            assert config.retries["total_max_attempts"] == 1
            return self

        def converse(self, **kwargs):
            calls.append(kwargs)
            raise ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse")

    monkeypatch.setattr(boto3, "Session", FakeSession)
    provider = AwsBedrockProvider(region="example-region", model_id="mock-model", profile="sandbox-test")
    with pytest.raises(BedrockGatewayError, match="uploads are disabled"):
        provider.invoke(BedrockRequest([{"content": [{"document": {}}]}], {}, synthetic=True))
    assert not calls

    with pytest.raises(RetryableBedrockError):
        provider.invoke(BedrockRequest(
            [{"role": "user", "content": [{"text": "Synthetic test"}]}], {}, synthetic=True,
        ))
    assert len(calls) == 1
