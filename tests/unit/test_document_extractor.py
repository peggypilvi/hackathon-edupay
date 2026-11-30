import asyncio
import json
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from app.modules.documents import extractor as extractor_module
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


def test_configured_extractor_uses_bedrock_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    def create_client(service_name: str, **kwargs: object) -> FakeBedrockClient:
        calls.append((service_name, kwargs))
        return FakeBedrockClient("{}")

    monkeypatch.setenv("DOCUMENT_EXTRACTION_PROVIDER", "bedrock")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "test-model")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setattr(extractor_module.boto3, "client", create_client)
    configured_document_extractor.cache_clear()
    try:
        extractor = configured_document_extractor()
    finally:
        configured_document_extractor.cache_clear()

    assert extractor is not None
    assert calls[0][0] == "bedrock-runtime"
    assert calls[0][1]["region_name"] == "us-west-2"


def test_configured_extractor_is_disabled_without_model_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCUMENT_EXTRACTION_PROVIDER", "bedrock")
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    configured_document_extractor.cache_clear()
    try:
        assert configured_document_extractor() is None
    finally:
        configured_document_extractor.cache_clear()
