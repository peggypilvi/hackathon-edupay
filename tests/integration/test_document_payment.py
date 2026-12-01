import asyncio
import json
import weakref
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from google.genai import types
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app
from app.modules.funding.models import FundingRevision, PaymentSelection
from app.modules.documents import router as documents_router
from app.modules.documents.auth import require_user_id
from app.modules.documents import extractor as documents_extractor
from app.modules.documents.extractor import (
    DocumentExtractionOutputError,
    DocumentExtractionProviderError,
    GeminiDocumentExtractor,
)
from app.modules.documents.schemas import ImportDraft
from app.modules.documents.models import (
    Deduction,
    Document,
    Income,
    PaymentObligation,
    UserRevision,
)
from app.modules.documents.service import (
    get_pending_document_events,
    mark_document_event_processed,
)
from app.modules.documents.schemas import ImportDraft
from app.shared.models import User


@pytest.fixture
def api():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    user_id = uuid4()
    with Session(engine) as session:
        session.add(User(id=user_id, customer_status="guest", is_mock=True))
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[require_user_id] = lambda: user_id
    app.dependency_overrides[database_session] = override_session
    with TestClient(app) as client:
        yield client, engine, user_id
    app.dependency_overrides.clear()
    if hasattr(app.state, "document_extractor"):
        del app.state.document_extractor
    Base.metadata.drop_all(engine)
    engine.dispose()


def _manual_import(
    client,
    recipient_details: dict[str, str] | None = None,
    allowed_methods: list[str] | None = None,
):
    obligation_id = uuid4()
    form = {
        "proposed_obligations": [
            {
                "id": str(obligation_id),
                "name": "Tuition",
                "payee": "Synthetic University",
                "currency": "USD",
                "gross_amount": "16830",
                "due_date": "2027-07-15",
                "allowed_methods": allowed_methods if allowed_methods is not None else ["wire"],
                "recipient_details": recipient_details or {},
            }
        ],
        "deductions": [
            {
                "id": str(uuid4()),
                "obligation_id": str(obligation_id),
                "amount": "500",
                "currency": "USD",
                "effective_status": "pending_review",
            },
            {
                "id": str(uuid4()),
                "obligation_id": str(obligation_id),
                "amount": "2000",
                "currency": "USD",
                "effective_status": "pending_review",
            },
        ],
        "incomes": [
            {
                "name": "Scholarship income",
                "currency": "TWD",
                "amount": "10000",
                "expected_date": "2027-06-01",
                "status": "confirmed",
            }
        ],
    }
    return client.post(
        "/api/v1/documents/import",
        files={"files": ("synthetic-bill.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
        data={"manual": json.dumps(form)},
    )


def test_obligations_include_recipient_details_for_remittance(api):
    client, _, _ = api
    recipient_details = {
        "recipient_name": "Synthetic University",
        "recipient_bank_code": "DEMO-BANK",
        "account_number": "0000000000",
    }

    imported = _manual_import(client, recipient_details=recipient_details)
    assert imported.status_code == 200
    confirmed = _confirm(client, imported)
    assert confirmed.status_code == 200

    obligations = client.get("/api/v1/obligations").json()["data"]
    assert obligations[0]["recipient_details"] == recipient_details


def _confirm(client, response, *, confirm_award=False):
    imported = response.json()["data"]
    deductions = imported["deductions"]
    if deductions:
        deductions[0]["effective_status"] = "confirmed"
    if confirm_award and len(deductions) > 1:
        deductions[1]["effective_status"] = "confirmed"
    incomes = imported["incomes"]
    for income in incomes:
        income["status"] = "confirmed"
    body = {
        "expected_revision": response.json()["revision"],
        "proposed_obligations": imported["proposed_obligations"],
        "deductions": deductions,
        "incomes": incomes,
        "excluded": imported["excluded"],
        "evidence": imported["evidence"],
    }
    return client.post(
        f"/api/v1/documents/{imported['extraction_id']}/confirm",
        json=body,
    )


def _save_payment_selection(
    engine, user_id: UUID, obligation_id: UUID, *, stale_scope: str | None = None
) -> None:
    with Session(engine) as session:
        plan_revision = session.get(UserRevision, user_id).revision
        funding_row = session.get(FundingRevision, user_id)
        funding_version = funding_row.revision if funding_row else 1
        if stale_scope == "plan":
            plan_revision -= 1
        elif stale_scope == "funding":
            funding_version -= 1
        session.add(
            PaymentSelection(
                user_id=user_id,
                obligation_id=obligation_id,
                option_id="card:synthetic",
                method="card",
                provider="synthetic-card",
                cost_twd=Decimal("500"),
                new_cash_twd=Decimal("500"),
                arrival_business_days=1,
                latest_send_date="2027-07-14",
                offer_applied=False,
                option={},
                plan_revision=plan_revision,
                funding_revision=funding_version,
            )
        )
        session.commit()


def test_confirmed_deductions_net_income_and_duplicate_upload(api):
    client, engine, user_id = api
    first_import = _manual_import(client)
    assert first_import.status_code == 200
    first_confirmation = _confirm(client, first_import)
    assert first_confirmation.status_code == 200
    first_result = first_confirmation.json()["data"]
    assert first_result["event_id"]
    with Session(engine) as session:
        pending_events = get_pending_document_events(user_id, session)
        assert pending_events == [{
            "event_id": first_result["event_id"],
            "type": "document_confirmed",
            "revision": 1,
        }]
        mark_document_event_processed(
            user_id,
            UUID(first_result["event_id"]),
            succeeded=False,
            session=session,
        )
        assert get_pending_document_events(user_id, session) == pending_events
        mark_document_event_processed(
            user_id,
            UUID(first_result["event_id"]),
            succeeded=True,
            session=session,
        )
        assert get_pending_document_events(user_id, session) == []

    obligations = client.get("/api/v1/obligations").json()["data"]
    assert obligations[0]["gross_amount"] == "16830"
    assert obligations[0]["net_amount"] == "16330"
    assert obligations[0]["latest_send_date"] == "2027-07-08"
    assert client.get("/api/v1/incomes").json()["data"][0]["amount"] == "10000"

    duplicate_import = _manual_import(client)
    assert duplicate_import.status_code == 200
    second_confirmation = _confirm(client, duplicate_import, confirm_award=True)
    assert second_confirmation.status_code == 200
    assert client.get("/api/v1/obligations").json()["data"][0]["net_amount"] == "14330"
    with Session(engine) as session:
        assert session.scalar(
            select(func.count()).select_from(PaymentObligation).where(
                PaymentObligation.user_id == user_id
            )
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(Deduction).where(Deduction.user_id == user_id)
        ) == 2
        assert session.scalar(
            select(func.count()).select_from(Income).where(Income.user_id == user_id)
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(Document).where(Document.user_id == user_id)
        ) == 1


def test_obligations_use_selected_arrival_days_and_fall_back_after_clear(api):
    client, engine, user_id = api
    imported = _manual_import(client, allowed_methods=["wire", "card"])
    assert _confirm(client, imported).status_code == 200
    obligation_id = UUID(client.get("/api/v1/obligations").json()["data"][0]["id"])

    _save_payment_selection(engine, user_id, obligation_id)
    obligations = client.get("/api/v1/obligations").json()["data"]
    assert obligations[0]["latest_send_date"] == "2027-07-14"

    with Session(engine) as session:
        selection = session.get(PaymentSelection, (user_id, obligation_id))
        assert selection is not None
        session.delete(selection)
        session.commit()
    obligations = client.get("/api/v1/obligations").json()["data"]
    assert obligations[0]["latest_send_date"] == "2027-07-08"


@pytest.mark.parametrize("stale_scope", ["plan", "funding"])
def test_obligations_ignore_selections_with_stale_revisions(api, stale_scope):
    client, engine, user_id = api
    imported = _manual_import(client, allowed_methods=["wire", "card"])
    assert _confirm(client, imported).status_code == 200
    obligation_id = UUID(client.get("/api/v1/obligations").json()["data"][0]["id"])
    _save_payment_selection(engine, user_id, obligation_id, stale_scope=stale_scope)

    obligations = client.get("/api/v1/obligations").json()["data"]
    assert obligations[0]["latest_send_date"] == "2027-07-08"


def test_import_confirmation_is_idempotent_and_rejects_stale_revision(api):
    client, _, _ = api
    imported = _manual_import(client)
    review = imported.json()["data"]
    body = {
        "expected_revision": imported.json()["revision"],
        "proposed_obligations": review["proposed_obligations"],
        "deductions": review["deductions"],
        "incomes": review["incomes"],
        "excluded": review["excluded"],
        "evidence": review["evidence"],
    }
    stale = dict(body, expected_revision=2)
    assert client.post(
        f"/api/v1/documents/{review['extraction_id']}/confirm", json=stale
    ).status_code == 409
    route = f"/api/v1/documents/{review['extraction_id']}/confirm"
    first = client.post(route, json=body)
    repeated = client.post(route, json=body)
    assert first.status_code == repeated.status_code == 200
    assert first.json() == repeated.json()


def test_status_revision_and_upload_validation(api):
    client, _, _ = api
    imported = _manual_import(client)
    _confirm(client, imported)
    obligation = client.get("/api/v1/obligations").json()["data"][0]
    changed = client.patch(
        f"/api/v1/obligations/{obligation['id']}/status",
        json={"status": "sent", "expected_revision": obligation["revision"]},
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["status"] == "sent"
    assert changed.json()["data"]["revision"] == obligation["revision"] + 1
    stale = client.patch(
        f"/api/v1/obligations/{obligation['id']}/status",
        json={"status": "received", "expected_revision": obligation["revision"]},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "STALE_REVISION"
    assert client.get("/api/v1/obligations").json()["data"][0]["status"] == "sent"
    received = client.patch(
        f"/api/v1/obligations/{obligation['id']}/status",
        json={"status": "received", "expected_revision": changed.json()["data"]["revision"]},
    )
    assert received.status_code == 200
    assert received.json()["data"]["status"] == "received"
    unsupported = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.txt", b"not a supported document", "text/plain")},
    )
    assert unsupported.status_code == 415
    numeric_amount = client.post(
        "/api/v1/documents/import",
        data={"manual": json.dumps({"proposed_obligations": [{
            "name": "Tuition",
            "currency": "USD",
            "gross_amount": 16830,
            "due_date": "2027-07-15",
        }]})},
    )
    assert numeric_amount.status_code == 422


def test_invalid_extractor_output_is_marked_for_correction(api):
    class InvalidExtractor:
        async def extract(self, *, content: bytes, mime_type: str) -> dict:
            return {"proposed_obligations": [{"gross_amount": "not-money"}]}

    client, _, _ = api
    app.state.document_extractor = InvalidExtractor()
    response = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["extraction_status"] == "needs_correction"
    assert data["validation_errors"]
    assert data["proposed_obligations"] == []


def test_empty_manual_form_does_not_skip_uploaded_document_extraction(api):
    class Extractor:
        def __init__(self):
            self.calls: list[tuple[bytes, str]] = []

        async def extract(self, *, content: bytes, mime_type: str) -> dict:
            self.calls.append((content, mime_type))
            return {
                "proposed_obligations": [{
                    "name": "Tuition",
                    "payee": "Synthetic University",
                    "currency": "USD",
                    "gross_amount": "1200",
                    "due_date": "2027-07-15",
                }]
            }

    client, _, _ = api
    extractor = Extractor()
    app.state.document_extractor = extractor
    content = b"%PDF-1.7 synthetic"
    empty_manual = {
        "proposed_obligations": [],
        "deductions": [],
        "incomes": [],
        "excluded": [],
        "evidence": [],
    }

    response = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.pdf", content, "application/pdf")},
        data={"manual": json.dumps(empty_manual)},
    )

    assert response.status_code == 200
    assert extractor.calls == [(content, "application/pdf")]
    data = response.json()["data"]
    assert data["proposed_obligations"][0]["name"] == "Tuition"
    assert data["extraction_status"] == "pending_review"
    assert data["validation_errors"] == []


def test_malformed_bedrock_output_is_marked_for_correction(api):
    class MalformedExtractor:
        async def extract(self, *, content: bytes, mime_type: str) -> dict:
            raise DocumentExtractionOutputError("Model did not return JSON.")

    client, _, _ = api
    app.state.document_extractor = MalformedExtractor()
    response = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["extraction_status"] == "needs_correction"
    assert data["validation_errors"]


def test_bedrock_provider_failure_is_reported_as_unavailable(api):
    class FailingExtractor:
        async def extract(self, *, content: bytes, mime_type: str) -> dict:
            raise DocumentExtractionProviderError("Provider unavailable.")

    client, _, _ = api
    app.state.document_extractor = FailingExtractor()
    response = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DOCUMENT_EXTRACTION_UNAVAILABLE"


def test_upload_without_extraction_provider_configuration_stays_in_manual_review(
    api, monkeypatch
):
    client, _, _ = api
    monkeypatch.setattr(documents_router, "configured_document_extractor", lambda: None)
    response = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["extraction_status"] == "needs_correction"
    assert data["proposed_obligations"] == []


def test_gemini_extractor_sends_pdf_and_requests_schema_json():
    class FakeResponse:
        text = '{"proposed_obligations": []}'

    class FakeModelsClient:
        request: dict[str, object] | None = None

        def generate_content(
            self,
            *,
            model: str,
            contents: list[object],
            config: types.GenerateContentConfig,
        ):
            kwargs = {"model": model, "contents": contents, "config": config}
            self.request = kwargs
            return FakeResponse()

    class FakeGeminiClient:
        def __init__(self, models: FakeModelsClient):
            self.models = models

    client = FakeGeminiClient(FakeModelsClient())
    extractor = GeminiDocumentExtractor(client=client, model_id="gemini-test")
    payload = asyncio.run(
        extractor.extract(content=b"synthetic pdf bytes", mime_type="application/pdf")
    )

    assert payload == {"proposed_obligations": []}
    assert client.models.request is not None
    assert client.models.request["model"] == "gemini-test"
    contents = cast(list[object], client.models.request["contents"])
    part = cast(types.Part, contents[0])
    assert part.inline_data is not None
    assert part.inline_data.mime_type == "application/pdf"
    assert part.inline_data.data == b"synthetic pdf bytes"
    config = cast(types.GenerateContentConfig, client.models.request["config"])
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == ImportDraft.model_json_schema()


def test_configured_gemini_extractor_uses_demo_model(monkeypatch):
    class FakeResponse:
        text = '{"proposed_obligations": []}'

    class FakeModelsClient:
        request: dict[str, object] | None = None

        def generate_content(
            self,
            *,
            model: str,
            contents: list[object],
            config: types.GenerateContentConfig,
        ):
            self.request = {"model": model, "contents": contents, "config": config}
            return FakeResponse()

    created_api_keys = []
    created_client_refs = []
    created_models = []

    class FakeClient:
        def __init__(self, *, api_key: str):
            created_api_keys.append(api_key)
            self.models = FakeModelsClient()
            created_client_refs.append(weakref.ref(self))
            created_models.append(self.models)

    monkeypatch.setenv("DOCUMENT_EXTRACTION_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-api-key")
    monkeypatch.setenv("GEMINI_MODEL_ID", "gemini-test")
    monkeypatch.setattr(
        documents_extractor.genai,
        "Client",
        lambda *, api_key: FakeClient(api_key=api_key),
    )
    documents_extractor.configured_document_extractor.cache_clear()
    try:
        extractor = documents_extractor.configured_document_extractor()
        assert isinstance(extractor, GeminiDocumentExtractor)
        assert created_client_refs[0]() is not None
        asyncio.run(
            extractor.extract(content=b"synthetic pdf", mime_type="application/pdf")
        )
        assert created_api_keys == ["synthetic-api-key"]
        request = created_models[0].request
        assert request is not None
        assert request["model"] == "gemini-test"
    finally:
        documents_extractor.configured_document_extractor.cache_clear()


@pytest.mark.parametrize("api_key", ["", "REPLACE_WITH_GEMINI_API_KEY"])
def test_gemini_provider_without_real_api_key_stays_unconfigured(
    monkeypatch, api_key
):
    monkeypatch.setenv("DOCUMENT_EXTRACTION_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", api_key)
    monkeypatch.setenv("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0")
    documents_extractor.configured_document_extractor.cache_clear()
    try:
        assert documents_extractor.configured_document_extractor() is None
    finally:
        documents_extractor.configured_document_extractor.cache_clear()


def test_insurance_included_in_tuition_total_is_not_a_second_obligation(api):
    class IncludedInsuranceExtractor:
        async def extract(self, *, content: bytes, mime_type: str) -> dict:
            return {
                "proposed_obligations": [{
                    "name": "Tuition",
                    "payee": "Synthetic University",
                    "currency": "USD",
                    "gross_amount": "16830",
                    "due_date": "2027-07-15",
                    "evidence": [{
                        "page_number": 1,
                        "quote": "Total due USD 16,830, including insurance USD 350.",
                        "field_path": "gross_amount",
                    }],
                }],
                "excluded": [{
                    "item_type": "obligation",
                    "reason": "Insurance is explicitly included in the tuition total.",
                    "candidate_data": {
                        "name": "Insurance",
                        "amount": "350",
                        "currency": "USD",
                    },
                    "evidence": [{
                        "page_number": 1,
                        "quote": "including insurance USD 350",
                    }],
                }],
            }

    client, engine, user_id = api
    app.state.document_extractor = IncludedInsuranceExtractor()
    imported = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
    )

    assert imported.status_code == 200
    review = imported.json()["data"]
    assert len(review["proposed_obligations"]) == 1
    assert review["excluded"][0]["candidate_data"]["name"] == "Insurance"
    assert _confirm(client, imported).status_code == 200

    with Session(engine) as session:
        obligations = session.scalars(
            select(PaymentObligation).where(PaymentObligation.user_id == user_id)
        ).all()
        assert len(obligations) == 1
        assert obligations[0].name == "Tuition"


def test_extractor_cannot_confirm_deductions_or_incomes(api):
    class OverconfidentExtractor:
        async def extract(self, *, content: bytes, mime_type: str) -> dict:
            obligation_id = uuid4()
            return {
                "proposed_obligations": [{
                    "id": str(obligation_id),
                    "name": "Tuition",
                    "currency": "USD",
                    "gross_amount": "16830",
                    "due_date": "2027-07-15",
                }],
                "deductions": [{
                    "obligation_id": str(obligation_id),
                    "amount": "500",
                    "currency": "USD",
                    "effective_status": "confirmed",
                }],
                "incomes": [{
                    "name": "Award",
                    "currency": "USD",
                    "amount": "2000",
                    "status": "confirmed",
                }],
            }

    client, _, _ = api
    app.state.document_extractor = OverconfidentExtractor()
    response = client.post(
        "/api/v1/documents/import",
        files={"files": ("bill.pdf", b"%PDF-1.7 synthetic", "application/pdf")},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["deductions"][0]["effective_status"] == "pending_review"
    assert data["incomes"][0]["status"] == "pending_review"


def test_estimate_and_bill_merge_into_one_obligation_with_both_sources(api):
    class EstimateAndBillExtractor:
        async def extract(self, *, content: bytes, mime_type: str) -> dict:
            is_estimate = b"estimate" in content
            amount = "16000" if is_estimate else "16830"
            label = "Estimate" if is_estimate else "Final bill"
            return {
                "proposed_obligations": [{
                    "name": "Tuition",
                    "payee": "Synthetic University",
                    "currency": "USD",
                    "gross_amount": amount,
                    "due_date": "2027-07-15",
                    "allowed_methods": ["wire"],
                    "evidence": [{
                        "page_number": 1,
                        "quote": f"{label}: USD {amount}",
                    }],
                }]
            }

    client, engine, user_id = api
    app.state.document_extractor = EstimateAndBillExtractor()
    imported = client.post(
        "/api/v1/documents/import",
        files=[
            ("files", ("estimate.pdf", b"%PDF-1.7 estimate", "application/pdf")),
            ("files", ("bill.pdf", b"%PDF-1.7 final bill", "application/pdf")),
        ],
    )
    assert imported.status_code == 200
    confirmed = _confirm(client, imported)
    assert confirmed.status_code == 200
    obligation = client.get("/api/v1/obligations").json()["data"][0]
    assert obligation["gross_amount"] == "16830"
    assert len(obligation["source_document_ids"]) == 2
    assert {item["quote"] for item in obligation["source_evidence"]} == {
        "Estimate: USD 16000",
        "Final bill: USD 16830",
    }
    with Session(engine) as session:
        assert session.scalar(
            select(func.count()).select_from(PaymentObligation).where(
                PaymentObligation.user_id == user_id
            )
        ) == 1


def test_read_services_are_scoped_to_the_verified_user(api):
    client, engine, _ = api
    imported = _manual_import(client)
    _confirm(client, imported)
    other_user_id = uuid4()
    with Session(engine) as session:
        session.add(User(id=other_user_id, customer_status="guest", is_mock=True))
        session.commit()
    app.dependency_overrides[require_user_id] = lambda: other_user_id
    assert client.get("/api/v1/obligations").json()["data"] == []
    assert client.get("/api/v1/incomes").json()["data"] == []


def test_a_endpoints_require_a_verified_server_side_user():
    response = TestClient(app).get("/api/v1/obligations")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
