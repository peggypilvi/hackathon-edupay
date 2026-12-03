import asyncio
import json
from uuid import UUID, uuid4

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

    # everything is passed through except the id, which the extractor issues itself
    [returned] = result["proposed_obligations"]
    [sent] = payload["proposed_obligations"]
    assert returned["id"] != sent["id"] and UUID(returned["id"])
    assert {k: v for k, v in returned.items() if k != "id"} == {k: v for k, v in sent.items() if k != "id"}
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


def _model_obligation(**extra) -> dict:
    return {
        "id": "550e8400-e29b-41d4-a716-446655440000",  # the example UUID models like to copy
        "name": "Fee",
        "currency": "USD",
        "gross_amount": "80.00",
        "due_date": "2027-06-30",
        **extra,
    }


def test_clean_payload_treats_empty_allowed_methods_as_not_stated() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    draft = {"proposed_obligations": [_model_obligation(allowed_methods=[])]}
    with pytest.raises(Exception):
        ImportDraft.model_validate(draft)  # the original failure seen with Haiku 4.5
    parsed = ImportDraft.model_validate(_clean_model_payload(draft))
    assert parsed.proposed_obligations[0].allowed_methods == ["wire"]


@pytest.mark.parametrize(
    ("stated", "codes"),
    [
        (["international wire transfer", "credit card"], ["wire", "card"]),  # the real bad row
        (["Wire transfer via CRU payment portal"], ["wire"]),
        (["bank_transfer"], ["wire"]),
        (["Credit or debit card via the housing portal"], ["card"]),
        (["Visa, Mastercard, AMEX via portal"], ["card"]),
        (["ACH / e-check"], ["ach"]),
        (["third_party"], ["third_party"]),
        (["Flywire"], ["third_party"]),
        (["國際電匯", "信用卡"], ["wire", "card"]),
        (["wire", "wire", "card"], ["wire", "card"]),
        (["card", "wire"], ["wire", "card"]),
    ],
)
def test_clean_payload_maps_method_wording_to_codes(stated, codes) -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    parsed = ImportDraft.model_validate(_clean_model_payload(
        {"proposed_obligations": [_model_obligation(allowed_methods=stated)]}
    ))
    assert parsed.proposed_obligations[0].allowed_methods == codes


@pytest.mark.parametrize("stated", [["Please check the portal"], ["cash"], ["U.S. bank accounts only"], [42]])
def test_clean_payload_drops_unrecognised_methods(stated) -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    cleaned = _clean_model_payload({"proposed_obligations": [_model_obligation(allowed_methods=stated)]})
    assert "allowed_methods" not in cleaned["proposed_obligations"][0]  # treated as not stated
    assert ImportDraft.model_validate(cleaned).proposed_obligations[0].allowed_methods == ["wire"]


def test_schema_rejects_method_wording_that_was_not_normalised() -> None:
    from pydantic import ValidationError

    from app.modules.documents.schemas import ImportDraft

    with pytest.raises(ValidationError):
        ImportDraft.model_validate({"proposed_obligations": [
            _model_obligation(allowed_methods=["international wire transfer"])]})


def test_clean_payload_keeps_stated_methods() -> None:
    from app.modules.documents.extractor import _clean_model_payload

    cleaned = _clean_model_payload(
        {"proposed_obligations": [_model_obligation(allowed_methods=["wire", "card"])]}
    )
    assert cleaned["proposed_obligations"][0]["allowed_methods"] == ["wire", "card"]


def test_clean_payload_issues_new_ids_and_remaps_deduction_links() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    old = "550e8400-e29b-41d4-a716-446655440000"
    payload = {
        "proposed_obligations": [_model_obligation()],
        "deductions": [{"id": old, "obligation_id": old, "amount": "5", "currency": "USD"}],
        "incomes": [{"id": old, "name": "Pay", "currency": "TWD", "amount": "1"}],
    }
    first = ImportDraft.model_validate(_clean_model_payload(payload))
    second = ImportDraft.model_validate(_clean_model_payload(payload))
    assert first.proposed_obligations[0].id != UUID(old)
    assert first.deductions[0].obligation_id == first.proposed_obligations[0].id
    # two documents that both used the example id no longer collide when merged
    merged = ImportDraft(
        proposed_obligations=[*first.proposed_obligations, *second.proposed_obligations]
    )
    assert len(merged.proposed_obligations) == 2


def test_clean_payload_forces_pending_review_on_model_output() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    old = "550e8400-e29b-41d4-a716-446655440000"
    parsed = ImportDraft.model_validate(_clean_model_payload({
        "proposed_obligations": [_model_obligation()],
        "deductions": [{"obligation_id": old, "amount": "5", "currency": "USD",
                        "effective_status": "confirmed"}],
        "incomes": [{"name": "Pay", "currency": "TWD", "amount": "1", "status": "confirmed"}],
    }))
    assert parsed.deductions[0].effective_status == "pending_review"
    assert parsed.incomes[0].status == "pending_review"


def test_clean_payload_moves_deduction_without_target_to_excluded() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    cleaned = _clean_model_payload({
        "proposed_obligations": [],
        "deductions": [
            {"obligation_id": str(uuid4()), "amount": "2000", "currency": "USD", "condition": "Award",
             "evidence": [{"page_number": 1, "quote": "Scholarship award: USD 2,000.00"}]},
            {"amount": "7", "currency": "USD"},  # model gave no obligation_id at all
        ],
        "excluded": [{"reason": "kept", "item_type": "obligation"}],
    })
    parsed = ImportDraft.model_validate(cleaned)
    assert parsed.deductions == []
    assert [e.reason for e in parsed.excluded][0] == "kept" and len(parsed.excluded) == 3
    moved = parsed.excluded[1]
    assert moved.item_type == "deduction" and moved.candidate_data["amount"] == "2000"
    assert moved.evidence[0].quote == "Scholarship award: USD 2,000.00"


def test_clean_payload_keeps_deduction_that_points_at_an_obligation_in_the_document() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    old = "550e8400-e29b-41d4-a716-446655440000"
    parsed = ImportDraft.model_validate(_clean_model_payload({
        "proposed_obligations": [_model_obligation()],  # gross 80
        "deductions": [{"obligation_id": old, "amount": "50", "currency": "USD"}],
    }))
    assert len(parsed.deductions) == 1 and parsed.excluded == []


@pytest.mark.parametrize("amount", ["500", "500.00", "600"])
def test_clean_payload_excludes_a_deduction_that_cancels_its_whole_obligation(amount) -> None:
    """AWS run 2026-12-03 on B's 01: the 500 deposit "credited toward tuition" was linked to the
    deposit itself, so confirming it made the deposit 0."""
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    old = "550e8400-e29b-41d4-a716-446655440000"
    deposit = {**_model_obligation(), "name": "Enrollment Deposit", "gross_amount": "500"}
    parsed = ImportDraft.model_validate(_clean_model_payload({
        "proposed_obligations": [deposit],
        "deductions": [{"obligation_id": old, "amount": amount, "currency": "USD",
                        "condition": "credited toward tuition"}],
    }))
    assert parsed.deductions == []
    [excluded] = parsed.excluded
    assert excluded.item_type == "deduction" and excluded.candidate_data["amount"] == amount
    assert "扣到 0" in excluded.reason


def test_clean_payload_keeps_a_partial_deduction_of_an_obligation() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    old = "550e8400-e29b-41d4-a716-446655440000"
    bill = {**_model_obligation(), "gross_amount": "500"}
    parsed = ImportDraft.model_validate(_clean_model_payload({
        "proposed_obligations": [bill],
        "deductions": [{"obligation_id": old, "amount": "499.99", "currency": "USD"}],
    }))
    assert len(parsed.deductions) == 1 and parsed.excluded == []


def test_clean_payload_keeps_only_the_recipient_keys_h2_reads() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    stated = {
        "recipient_name": "  Synthetic University Bursar ",
        "recipient_bank_code": "SYNTHUS00",
        "account_number": "0000-1234-5678",
        "payee": "copy of the payee",      # not a key H2 reads
        "swift": "SYNTHUS00",              # a model's own naming
    }
    parsed = ImportDraft.model_validate(_clean_model_payload({
        "proposed_obligations": [_model_obligation(recipient_details=stated)],
    }))
    assert parsed.proposed_obligations[0].recipient_details == {
        "recipient_name": "Synthetic University Bursar",
        "recipient_bank_code": "SYNTHUS00",
        "account_number": "0000-1234-5678",
    }


@pytest.mark.parametrize("details", [{}, {"payee": "x"}, {"account_number": "  "}, None, "oops", ["a"]])
def test_clean_payload_omits_recipient_details_that_are_not_stated(details) -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    parsed = ImportDraft.model_validate(_clean_model_payload({
        "proposed_obligations": [_model_obligation(recipient_details=details)],
    }))
    assert parsed.proposed_obligations[0].recipient_details == {}  # user enters them by hand


def test_clean_payload_drops_non_string_recipient_values() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    parsed = ImportDraft.model_validate(_clean_model_payload({
        "proposed_obligations": [_model_obligation(recipient_details={"account_number": 12345, "recipient_name": "N"})],
    }))
    assert parsed.proposed_obligations[0].recipient_details == {"recipient_name": "N"}


def test_clean_payload_removes_every_model_document_reference() -> None:
    from app.modules.documents.extractor import _clean_model_payload
    from app.modules.documents.schemas import ImportDraft

    name = "uploaded_document"
    old = "550e8400-e29b-41d4-a716-446655440000"
    cleaned = _clean_model_payload({
        "proposed_obligations": [_model_obligation(
            source_document_ids=[name], evidence=[{"document_id": name, "quote": "q"}])],
        "deductions": [{"obligation_id": old, "amount": "5", "currency": "USD",
                        "source_document_id": name, "evidence": [{"document_id": name}]}],
        "incomes": [{"name": "Pay", "currency": "TWD", "amount": "1", "source_document_id": str(uuid4())}],
        "excluded": [{"reason": "r", "source_document_id": name, "evidence": [{"document_id": name}]}],
        "evidence": [{"document_id": name, "quote": "top"}],
    })
    text = json.dumps(cleaned)
    assert name not in text and "source_document_id" not in text and '"document_id"' not in text
    assert cleaned["proposed_obligations"][0]["evidence"] == [{"quote": "q"}]  # quote kept
    ImportDraft.model_validate(cleaned)  # previously failed: "uploaded_document" is not a UUID


def test_clean_payload_leaves_malformed_items_for_validation() -> None:
    from app.modules.documents.extractor import _clean_model_payload

    cleaned = _clean_model_payload({"proposed_obligations": ["oops"], "deductions": None})
    assert cleaned["proposed_obligations"] == ["oops"] and cleaned["deductions"] is None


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


def test_gateway_checks_pdf_bytes_even_when_caller_marks_synthetic(monkeypatch):
    from app.core.config import FIXTURE_PATH
    from app.integrations.bedrock.provider import _allowed_block

    path = FIXTURE_PATH.parent / "documents/sample_set/03_tuition_statement.pdf"
    pdf = path.read_bytes()
    block = {"document": {"format": "pdf", "source": {"bytes": pdf}}}
    monkeypatch.delenv("BEDROCK_APPROVED_PDF_DEMO", raising=False)
    assert not _allowed_block(block)
    monkeypatch.setenv("BEDROCK_APPROVED_PDF_DEMO", "true")
    assert _allowed_block(block)
    block["document"]["source"]["bytes"] += b"changed"
    assert not _allowed_block(block)


def test_allowlist_covers_the_demo_set_but_not_the_edge_cases():
    """DECISIONS「A 請 D 把 demo 文件組 a_demo 加入 AWS 白名單」: a_demo PDFs may go to AWS;
    A's a_edge_cases PDFs (prompt injection and other traps) still may not."""
    import json

    from app.core.config import FIXTURE_PATH
    from app.integrations.bedrock.approved_documents import is_approved_demo_pdf

    docs = FIXTURE_PATH.parent / "documents"
    entries = json.loads((docs / "manifest.json").read_text(encoding="utf-8"))["documents"]
    demo = [e for e in entries if e["set"] == "a_demo"]
    edge = [e for e in entries if e["set"] == "a_edge_cases"]
    assert len(demo) == 6 and edge
    assert all(is_approved_demo_pdf((docs / e["path"]).read_bytes(), "application/pdf") for e in demo)
    assert not any(is_approved_demo_pdf((docs / e["path"]).read_bytes(), "application/pdf") for e in edge)
