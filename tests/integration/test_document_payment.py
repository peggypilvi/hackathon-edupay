import asyncio
import json
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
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
    BedrockDocumentExtractor,
    DocumentExtractionOutputError,
    DocumentExtractionProviderError,
)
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


@pytest.fixture
def no_auto_replan(monkeypatch):
    """Keep the outbox event pending so the outbox contract itself can be checked."""
    monkeypatch.setattr(
        documents_router,
        "replan_after_document_confirmed",
        lambda *_args: {"status": "skipped", "reason": "DISABLED_IN_TEST"},
    )


def test_confirmed_deductions_net_income_and_duplicate_upload(api, no_auto_replan):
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


def _first_obligation(client) -> dict:
    return client.get("/api/v1/obligations").json()["data"][0]


def test_edit_obligation_updates_fields_and_bumps_revisions(api):
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    before = _first_obligation(client)
    user_revision = client.get("/api/v1/obligations").json()["revision"]

    edited = client.patch(f"/api/v1/obligations/{before['id']}", json={
        "expected_revision": before["revision"],
        "gross_amount": "16800",
        "due_date": "2027-07-20",
        "reference_no": "SA-FIXED",
        "recipient_details": {"recipient_name": " Synthetic University ", "account_number": ""},
    })
    assert edited.status_code == 200, edited.text
    after = edited.json()["data"]
    assert after["gross_amount"] == "16800" and after["net_amount"] == "16300"  # 500 deposit still applies
    assert after["due_date"] == "2027-07-20" and after["reference_no"] == "SA-FIXED"
    assert after["recipient_details"] == {"recipient_name": "Synthetic University"}
    assert after["revision"] == before["revision"] + 1
    assert after["name"] == before["name"] and after["currency"] == "USD"  # untouched
    assert after["source_evidence"] == before["source_evidence"]
    assert client.get("/api/v1/obligations").json()["revision"] == user_revision + 1

    with Session(engine) as session:
        assert session.scalar(
            select(func.count()).select_from(PaymentObligation).where(PaymentObligation.user_id == user_id)
        ) == 1


def test_edit_obligation_fixes_payment_methods(api):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    edited = client.patch(f"/api/v1/obligations/{item['id']}", json={
        "expected_revision": item["revision"], "allowed_methods": ["wire", "card"]})
    assert edited.status_code == 200 and edited.json()["data"]["allowed_methods"] == ["wire", "card"]


def test_manual_draft_with_method_wording_is_rejected(api):
    client, _, _ = api
    form = {"proposed_obligations": [{
        "name": "Fee", "currency": "USD", "gross_amount": "10", "due_date": "2027-07-15",
        "allowed_methods": ["international wire transfer"]}]}
    response = client.post("/api/v1/documents/import", data={"manual": json.dumps(form)})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_MANUAL_DRAFT"


def test_edit_obligation_without_changes_keeps_revision(api):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    before = _first_obligation(client)
    same = client.patch(f"/api/v1/obligations/{before['id']}", json={
        "expected_revision": before["revision"], "name": before["name"],
    })
    assert same.status_code == 200 and same.json()["data"]["revision"] == before["revision"]


def test_edit_obligation_invalidates_selected_payment_option(api):
    client, engine, user_id = api
    imported = _manual_import(client, allowed_methods=["wire", "card"])
    assert _confirm(client, imported).status_code == 200
    item = _first_obligation(client)
    _save_payment_selection(engine, user_id, UUID(item["id"]))
    assert _first_obligation(client)["latest_send_date"] == "2027-07-14"

    edited = client.patch(f"/api/v1/obligations/{item['id']}", json={
        "expected_revision": item["revision"], "gross_amount": "16000",
    })
    assert edited.status_code == 200
    # The selection was priced for the old amount, so it no longer applies; back to wire 5 days.
    assert edited.json()["data"]["latest_send_date"] == "2027-07-08"


@pytest.mark.parametrize(
    "body",
    [
        {"currency": "EUR"},                                   # currency is not editable
        {"gross_amount": 16800},                               # amounts are decimal strings
        {"gross_amount": "0"},
        {"gross_amount": "-1"},
        {"name": ""},
        {"name": None},
        {"due_date": None},
        {"allowed_methods": []},
        {"allowed_methods": ["credit card"]},                  # only B's method codes
        {"recipient_details": {"swift": "X"}},                 # only the keys H2 reads
        {"status": "sent"},                                    # status has its own endpoint
        {},                                                    # nothing to change
    ],
)
def test_edit_obligation_rejects_invalid_changes(api, body):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    response = client.patch(
        f"/api/v1/obligations/{item['id']}", json={"expected_revision": item["revision"], **body}
    )
    assert response.status_code == 422, body
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert _first_obligation(client)["revision"] == item["revision"]


def test_edit_obligation_conflicts_and_locks(api):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    route = f"/api/v1/obligations/{item['id']}"

    stale = client.patch(route, json={"expected_revision": item["revision"] + 5, "name": "X"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"
    assert client.patch(f"/api/v1/obligations/{uuid4()}", json={
        "expected_revision": 1, "name": "X"}).status_code == 404
    assert client.patch("/api/v1/obligations/not-a-uuid", json={
        "expected_revision": 1, "name": "X"}).status_code == 422

    sent = client.patch(f"{route}/status", json={"status": "sent", "expected_revision": item["revision"]})
    assert sent.status_code == 200
    locked = client.patch(route, json={"expected_revision": sent.json()["data"]["revision"], "name": "X"})
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "OBLIGATION_LOCKED"


def test_edit_obligation_is_scoped_to_the_verified_user(api):
    client, engine, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    other_user = uuid4()
    with Session(engine) as session:
        session.add(User(id=other_user, customer_status="guest", is_mock=True))
        session.commit()
    app.dependency_overrides[require_user_id] = lambda: other_user
    response = client.patch(f"/api/v1/obligations/{item['id']}", json={
        "expected_revision": item["revision"], "gross_amount": "1"})
    assert response.status_code == 404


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
    first_data, repeated_data = first.json()["data"], repeated.json()["data"]
    assert first_data.pop("plan_update")["status"] == "updated"
    assert repeated_data.pop("plan_update") == {
        "status": "skipped", "reason": "ALREADY_PROCESSED", "event_id": first_data["event_id"]}
    assert first_data == repeated_data
    assert first.json()["revision"] == repeated.json()["revision"]


def _agent_runs(engine, user_id: UUID) -> list:
    from app.modules.agent.models import AgentRun

    with Session(engine) as session:
        return [(run.event_type, run.status, run.event_id)
                for run in session.scalars(select(AgentRun).where(AgentRun.user_id == user_id))]


def test_confirm_replans_once_and_clears_the_outbox_event(api):
    client, engine, user_id = api
    imported = _manual_import(client)
    # Extraction alone is still pending review: no plan run before the user confirms.
    assert _agent_runs(engine, user_id) == []
    confirmed = _confirm(client, imported)
    assert confirmed.status_code == 200
    data = confirmed.json()["data"]
    assert data["plan_update"]["status"] == "updated"
    assert data["plan_update"]["event_id"] == data["event_id"] and data["plan_update"]["run_id"]
    assert _agent_runs(engine, user_id) == [("document_confirmed", "completed", data["event_id"])]
    with Session(engine) as session:
        assert get_pending_document_events(user_id, session) == []


def test_confirm_keeps_the_data_when_replan_fails_and_retries_on_repeat(api, monkeypatch):
    from app.modules.agent import orchestrator

    client, engine, user_id = api
    imported = _manual_import(client)

    def broken(*_args, **_kwargs):
        raise RuntimeError("planner down")

    monkeypatch.setattr(orchestrator, "replan", broken)
    failed = _confirm(client, imported)
    assert failed.status_code == 200
    plan_update = failed.json()["data"]["plan_update"]
    assert plan_update == {"status": "failed", "event_id": failed.json()["data"]["event_id"],
                           "error_code": "RuntimeError"}
    assert len(client.get("/api/v1/obligations").json()["data"]) == 1
    with Session(engine) as session:
        assert len(get_pending_document_events(user_id, session)) == 1

    monkeypatch.undo()
    retried = _confirm(client, imported)
    assert retried.json()["data"]["plan_update"]["status"] == "updated"


def _import_deduction_for(client, obligation_id: str, amount: str = "300"):
    """A later document that only adds a deduction to an already confirmed obligation."""
    form = {"deductions": [{"id": str(uuid4()), "obligation_id": obligation_id, "amount": amount,
                            "currency": "USD", "effective_status": "confirmed"}]}
    return client.post("/api/v1/documents/import", data={"manual": json.dumps(form)})


def _confirm_as_reviewed(client, imported):
    review = imported.json()["data"]
    deductions = [dict(item, effective_status="confirmed") for item in review["deductions"]]
    return client.post(f"/api/v1/documents/{review['extraction_id']}/confirm", json={
        "expected_revision": imported.json()["revision"],
        "proposed_obligations": review["proposed_obligations"],
        "deductions": deductions,
        "incomes": review["incomes"],
        "excluded": review["excluded"],
        "evidence": review["evidence"],
    })


def test_new_deduction_on_existing_obligation_bumps_its_revision_once(api, no_auto_replan):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    before = _first_obligation(client)

    imported = _import_deduction_for(client, before["id"])
    assert imported.status_code == 200
    assert _confirm_as_reviewed(client, imported).status_code == 200
    after = _first_obligation(client)
    assert after["revision"] == before["revision"] + 1
    assert Decimal(after["net_amount"]) == Decimal(before["net_amount"]) - Decimal("300")

    # Confirming the same import again changes nothing, so the revision stays.
    assert _confirm_as_reviewed(client, imported).status_code == 200
    assert _first_obligation(client)["revision"] == after["revision"]


def test_edit_replans_only_when_something_changed(api, no_auto_replan):
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    route = f"/api/v1/obligations/{item['id']}"

    unchanged = client.patch(route, json={"expected_revision": item["revision"], "name": item["name"]})
    assert unchanged.json()["data"]["plan_update"] == {"status": "skipped", "reason": "NO_CHANGES"}
    assert _agent_runs(engine, user_id) == []

    edited = client.patch(route, json={"expected_revision": item["revision"], "gross_amount": "17000"})
    assert edited.status_code == 200
    plan_update = edited.json()["data"]["plan_update"]
    assert plan_update["status"] == "updated" and plan_update["run_id"]
    assert [run[:2] for run in _agent_runs(engine, user_id)] == [("obligation_edited", "completed")]


def test_edit_is_kept_when_replan_fails(api, no_auto_replan, monkeypatch):
    from app.modules.agent import orchestrator

    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)

    def broken(*_args, **_kwargs):
        raise RuntimeError("planner down")

    monkeypatch.setattr(orchestrator, "replan", broken)
    edited = client.patch(f"/api/v1/obligations/{item['id']}",
                          json={"expected_revision": item["revision"], "gross_amount": "17000"})
    assert edited.status_code == 200
    assert edited.json()["data"]["plan_update"]["status"] == "failed"
    assert _first_obligation(client)["gross_amount"] == "17000"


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


def test_model_document_ids_are_replaced_by_the_uploaded_document(api):
    """Reproduces the 02_housing_contract failure: the model copied the attachment name
    ("uploaded_document") into document id fields, and could also invent a valid-looking UUID."""
    invented = str(uuid4())
    model_output = {
        "proposed_obligations": [{
            "id": str(uuid4()), "name": "Housing deposit", "currency": "USD", "gross_amount": "300",
            "due_date": "2027-02-26", "allowed_methods": ["wire"],
            "source_document_ids": ["uploaded_document"],
            "evidence": [{"document_id": "uploaded_document", "page_number": 1, "quote": "Housing deposit"},
                         {"document_id": invented, "page_number": 1, "quote": "USD 300.00"}],
        }],
        "deductions": [],
        "excluded": [{"item_type": "obligation", "reason": "Estimate", "source_document_id": "uploaded_document",
                      "evidence": [{"document_id": "uploaded_document", "quote": "estimate"}]}],
        "evidence": [{"document_id": invented}],
    }

    class ModelClient:
        def converse(self, **_):
            text = "```json\n" + json.dumps(model_output) + "\n```"
            return {"output": {"message": {"content": [{"text": text}]}}}

    client, _, _ = api
    app.state.document_extractor = BedrockDocumentExtractor(client=ModelClient(), model_id="test")
    response = client.post(
        "/api/v1/documents/import",
        files={"files": ("02_housing_contract.pdf", b"%PDF-1.7 synthetic housing", "application/pdf")},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["validation_errors"] == []
    [document_id] = data["document_ids"]
    [obligation] = data["proposed_obligations"]
    assert obligation["source_document_ids"] == [document_id]
    assert {e["document_id"] for e in obligation["evidence"]} == {document_id}
    assert invented not in json.dumps(data)  # an invented id is never kept as a source
    assert data["excluded"][0]["evidence"][0]["document_id"] == document_id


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


def test_document_extractor_defaults_to_bedrock_mock(monkeypatch):
    monkeypatch.delenv("DOCUMENT_EXTRACTION_PROVIDER", raising=False)
    monkeypatch.setenv("BEDROCK_MODE", "mock")
    documents_extractor.configured_document_extractor.cache_clear()
    try:
        assert isinstance(
            documents_extractor.configured_document_extractor(),
            BedrockDocumentExtractor,
        )
    finally:
        documents_extractor.configured_document_extractor.cache_clear()


def test_gemini_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("DOCUMENT_EXTRACTION_PROVIDER", "gemini")
    documents_extractor.configured_document_extractor.cache_clear()
    try:
        with pytest.raises(DocumentExtractionProviderError, match="unsupported"):
            documents_extractor.configured_document_extractor()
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


def test_lock_obligation_returns_the_users_row_and_hides_others(api):
    from app.modules.payments.service import get_obligations, lock_obligation

    client, engine, user_id = api
    imported = _manual_import(client, recipient_details={"recipient_name": "Synthetic University"})
    assert _confirm(client, imported).status_code == 200
    with Session(engine) as session:
        listed = get_obligations(user_id, session)[0]
        locked = lock_obligation(session, user_id, UUID(listed["id"]))
        assert locked == listed and locked["revision"] == 1
        assert lock_obligation(session, user_id, uuid4()) is None
        assert lock_obligation(session, uuid4(), UUID(listed["id"])) is None  # someone else's id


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
    assert TestClient(app).get("/api/v1/documents").status_code == 401


def test_only_approved_demo_pdfs_reach_the_aws_extractor(api, monkeypatch):
    from app.core.config import FIXTURE_PATH

    client, _, _ = api
    approved = (FIXTURE_PATH.parent / "documents/sample_set/03_tuition_statement.pdf").read_bytes()
    calls = []

    class Extractor:
        async def extract(self, *, content, mime_type):
            calls.append((content, mime_type))
            return {}

    monkeypatch.setenv("BEDROCK_MODE", "aws")
    monkeypatch.setenv("BEDROCK_APPROVED_PDF_DEMO", "true")
    app.state.document_extractor = Extractor()
    forged = ("03_tuition_statement.pdf", b"%PDF-1.7 unapproved", "application/pdf")
    genuine = ("renamed.pdf", approved, "application/pdf")
    mixed = client.post("/api/v1/documents/import", files=[("files", genuine), ("files", forged)])
    assert mixed.status_code == 200
    assert calls == []
    assert "未送 AWS" in mixed.text
    allowed = client.post("/api/v1/documents/import", files={"files": genuine})
    assert allowed.status_code == 200
    assert calls == [(approved, "application/pdf")]


def test_approved_pdf_falls_back_to_review_when_aws_is_unavailable(api, monkeypatch):
    from app.core.config import FIXTURE_PATH

    client, _, _ = api
    approved = (FIXTURE_PATH.parent / "documents/sample_set/03_tuition_statement.pdf").read_bytes()

    class Unavailable:
        async def extract(self, *, content, mime_type):
            raise DocumentExtractionProviderError("AWS is unavailable.")

    monkeypatch.setenv("BEDROCK_MODE", "aws")
    monkeypatch.setenv("BEDROCK_APPROVED_PDF_DEMO", "true")
    app.state.document_extractor = Unavailable()
    result = client.post("/api/v1/documents/import", files={
        "files": ("approved.pdf", approved, "application/pdf"),
    })
    assert result.status_code == 200
    assert result.json()["data"]["extraction_status"] == "needs_correction"
    assert "AWS 示範辨識暫時無法使用" in result.text


# --- Deleting an open obligation (DECISIONS「A 新增：刪除待繳款項」) ---------------------------


def _count(engine, model, user_id: UUID) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model).where(model.user_id == user_id))


def _import_housing(client):
    form = {"proposed_obligations": [{
        "id": str(uuid4()), "name": "Housing", "payee": "Synthetic Residence", "currency": "USD",
        "gross_amount": "4000", "due_date": "2027-08-15", "allowed_methods": ["wire"]}]}
    return client.post("/api/v1/documents/import", data={"manual": json.dumps(form)})


def _delete(client, item: dict, revision: int | None = None):
    revision = item["revision"] if revision is None else revision
    return client.delete(f"/api/v1/obligations/{item['id']}?expected_revision={revision}")


def test_delete_removes_the_obligation_and_its_deductions_only(api):
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    before_revision = client.get("/api/v1/obligations").json()["revision"]
    assert _count(engine, Deduction, user_id) == 2

    deleted = _delete(client, item)
    assert deleted.status_code == 200, deleted.text
    data = deleted.json()["data"]
    assert data["id"] == item["id"] and data["removed"] is True
    assert data["removed_deductions"] == 2 and data["selection_cleared"] is False
    # No open obligation is left, so there is nothing to re-plan (same rule as B).
    assert data["plan_update"] == {"status": "skipped", "reason": "NO_OPEN_OBLIGATIONS"}
    assert deleted.json()["revision"] == before_revision + 1

    assert client.get("/api/v1/obligations").json()["data"] == []
    assert _count(engine, Deduction, user_id) == 0
    assert _count(engine, Income, user_id) == 1  # incomes are not tied to one obligation
    assert _count(engine, Document, user_id) == 1


def test_deleted_obligation_comes_back_when_the_document_is_confirmed_again(api):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    assert _delete(client, _first_obligation(client)).status_code == 200

    assert _confirm(client, _manual_import(client)).status_code == 200
    [again] = client.get("/api/v1/obligations").json()["data"]
    assert again["name"] == "Tuition" and again["net_amount"] == "16330"


def test_delete_rejects_stale_locked_missing_and_other_users(api):
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    route = f"/api/v1/obligations/{item['id']}"

    assert client.delete(route).status_code == 422  # expected_revision is required
    stale = _delete(client, item, revision=item["revision"] + 1)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"
    assert client.delete(f"/api/v1/obligations/{uuid4()}?expected_revision=1").status_code == 404

    other_user = uuid4()
    with Session(engine) as session:
        session.add(User(id=other_user, customer_status="guest", is_mock=True))
        session.commit()
    app.dependency_overrides[require_user_id] = lambda: other_user
    assert _delete(client, item).status_code == 404
    app.dependency_overrides[require_user_id] = lambda: user_id

    sent = client.patch(f"{route}/status", json={"status": "sent", "expected_revision": item["revision"]})
    assert sent.status_code == 200
    locked = _delete(client, sent.json()["data"])
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "OBLIGATION_LOCKED"
    assert len(client.get("/api/v1/obligations").json()["data"]) == 1


def test_delete_clears_the_selected_option_and_replans_the_rest(api, no_auto_replan):
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    assert _confirm_as_reviewed(client, _import_housing(client)).status_code == 200
    tuition = next(o for o in client.get("/api/v1/obligations").json()["data"] if o["name"] == "Tuition")
    _save_payment_selection(engine, user_id, UUID(tuition["id"]))

    deleted = _delete(client, tuition)
    assert deleted.status_code == 200, deleted.text
    data = deleted.json()["data"]
    assert data["selection_cleared"] is True
    assert data["plan_update"]["status"] == "updated"
    assert _count(engine, PaymentSelection, user_id) == 0
    assert [o["name"] for o in client.get("/api/v1/obligations").json()["data"]] == ["Housing"]
    # B's clear_selection sends its own event first, then A sends the deletion.
    assert [run[:2] for run in _agent_runs(engine, user_id)] == [
        ("selection_changed", "completed"), ("obligation_edited", "completed")]


def test_delete_is_kept_when_replan_fails(api, monkeypatch):
    from app.modules.agent import orchestrator

    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    assert _confirm_as_reviewed(client, _import_housing(client)).status_code == 200
    tuition = next(o for o in client.get("/api/v1/obligations").json()["data"] if o["name"] == "Tuition")

    def broken(*_args, **_kwargs):
        raise RuntimeError("planner down")

    monkeypatch.setattr(orchestrator, "replan", broken)
    deleted = _delete(client, tuition)
    assert deleted.status_code == 200
    assert deleted.json()["data"]["plan_update"]["status"] == "failed"
    assert [o["name"] for o in client.get("/api/v1/obligations").json()["data"]] == ["Housing"]


# --- Single deductions and incomes (DECISIONS「A 新增：編輯與刪除單筆抵扣與收入」) -------------


def _deductions(client) -> list[dict]:
    response = client.get("/api/v1/deductions")
    assert response.status_code == 200
    return response.json()["data"]


def test_deductions_are_listed_and_confirming_one_lowers_the_net(api, no_auto_replan):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    listed = _deductions(client)
    assert sorted((d["amount"], d["effective_status"]) for d in listed) == [
        ("2000", "pending_review"), ("500", "confirmed")]
    assert {d["obligation_id"] for d in listed} == {item["id"]}

    award = next(d for d in listed if d["amount"] == "2000")
    edited = client.patch(f"/api/v1/deductions/{award['id']}", json={
        "expected_revision": item["revision"], "effective_status": "confirmed"})
    assert edited.status_code == 200, edited.text
    data = edited.json()["data"]
    assert data["deduction"]["effective_status"] == "confirmed"
    assert data["obligation"]["net_amount"] == "14330"
    assert data["obligation"]["revision"] == item["revision"] + 1
    assert data["plan_update"]["status"] == "updated"

    same = client.patch(f"/api/v1/deductions/{award['id']}", json={
        "expected_revision": data["obligation"]["revision"], "effective_status": "confirmed"})
    assert same.json()["data"]["plan_update"] == {"status": "skipped", "reason": "NO_CHANGES"}
    assert same.json()["data"]["obligation"]["revision"] == data["obligation"]["revision"]


def test_editing_a_deduction_amount_and_condition(api, no_auto_replan):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    deposit = next(d for d in _deductions(client) if d["amount"] == "500")
    edited = client.patch(f"/api/v1/deductions/{deposit['id']}", json={
        "expected_revision": item["revision"], "amount": "450", "condition": "  訂金扣除匯費後  "})
    assert edited.status_code == 200, edited.text
    data = edited.json()["data"]
    assert data["deduction"]["amount"] == "450" and data["deduction"]["condition"] == "訂金扣除匯費後"
    assert data["obligation"]["net_amount"] == "16380"


def test_deleting_a_wrong_deduction_restores_the_net(api, no_auto_replan):
    """The case of a deposit wrongly confirmed as a deduction of itself."""
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    deposit = next(d for d in _deductions(client) if d["amount"] == "500")
    deleted = client.delete(f"/api/v1/deductions/{deposit['id']}?expected_revision={item['revision']}")
    assert deleted.status_code == 200, deleted.text
    data = deleted.json()["data"]
    assert data["removed"] is True and data["obligation"]["net_amount"] == "16830"
    assert data["plan_update"]["status"] == "updated"
    assert [d["amount"] for d in _deductions(client)] == ["2000"]


@pytest.mark.parametrize("body", [
    {"amount": 450},  # a number, not a decimal string
    {"amount": "0"},
    {"currency": "TWD"},
    {"obligation_id": str(uuid4())},
    {"effective_status": "approved"},
    {},
])
def test_deduction_edit_rejects_invalid_changes(api, body):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    deduction = _deductions(client)[0]
    response = client.patch(f"/api/v1/deductions/{deduction['id']}",
                            json={"expected_revision": item["revision"], **body})
    assert response.status_code == 422


def test_deduction_changes_check_the_obligation_version_lock_and_owner(api):
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    item = _first_obligation(client)
    deduction = _deductions(client)[0]
    route = f"/api/v1/deductions/{deduction['id']}"

    stale = client.patch(route, json={"expected_revision": item["revision"] + 1, "amount": "1"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"
    assert client.delete(f"/api/v1/deductions/{uuid4()}?expected_revision=1").status_code == 404
    assert client.delete(route).status_code == 422  # expected_revision is required

    other_user = uuid4()
    with Session(engine) as session:
        session.add(User(id=other_user, customer_status="guest", is_mock=True))
        session.commit()
    app.dependency_overrides[require_user_id] = lambda: other_user
    assert client.patch(route, json={"expected_revision": item["revision"], "amount": "1"}).status_code == 404
    assert client.get("/api/v1/deductions").json()["data"] == []
    app.dependency_overrides[require_user_id] = lambda: user_id

    sent = client.patch(f"/api/v1/obligations/{item['id']}/status",
                        json={"status": "sent", "expected_revision": item["revision"]}).json()["data"]
    locked = client.delete(f"{route}?expected_revision={sent['revision']}")
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "OBLIGATION_LOCKED"


def test_incomes_can_be_edited_and_deleted_with_the_user_revision(api, no_auto_replan):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    listed = client.get("/api/v1/incomes").json()
    [income], revision = listed["data"], listed["revision"]
    route = f"/api/v1/incomes/{income['id']}"

    edited = client.patch(route, json={"expected_revision": revision, "amount": "12000",
                                       "expected_date": "2027-07-01", "condition": "需維持成績"})
    assert edited.status_code == 200, edited.text
    data = edited.json()["data"]
    assert (data["income"]["amount"], data["income"]["expected_date"]) == ("12000", "2027-07-01")
    assert data["income"]["condition"] == "需維持成績"
    assert edited.json()["revision"] == revision  # incomes do not bump the user revision
    assert data["plan_update"]["status"] == "updated"

    same = client.patch(route, json={"expected_revision": revision, "amount": "12000"})
    assert same.json()["data"]["plan_update"] == {"status": "skipped", "reason": "NO_CHANGES"}

    # Another A change (an obligation edit) bumps the user revision, so the old page must reload.
    item = _first_obligation(client)
    assert client.patch(f"/api/v1/obligations/{item['id']}", json={
        "expected_revision": item["revision"], "name": "Tuition (edited)"}).status_code == 200
    stale = client.patch(route, json={"expected_revision": revision, "name": "X"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"

    current = client.get("/api/v1/incomes").json()["revision"]
    deleted = client.delete(f"{route}?expected_revision={current}")
    assert deleted.status_code == 200 and deleted.json()["data"]["removed"] is True
    assert deleted.json()["revision"] == current
    assert client.get("/api/v1/incomes").json()["data"] == []
    assert _first_obligation(client)["net_amount"] == "16330"  # incomes never touch obligations


def test_income_changes_keep_the_selected_payment_option(api, no_auto_replan):
    """B's selection records the user revision; an income change must not make it stale."""
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client, allowed_methods=["wire", "card"])).status_code == 200
    obligation_id = UUID(_first_obligation(client)["id"])
    _save_payment_selection(engine, user_id, obligation_id)
    assert _first_obligation(client)["latest_send_date"] == "2027-07-14"  # selection in use

    listed = client.get("/api/v1/incomes").json()
    route = f"/api/v1/incomes/{listed['data'][0]['id']}"
    assert client.patch(route, json={"expected_revision": listed["revision"], "amount": "9000"}).status_code == 200
    assert _first_obligation(client)["latest_send_date"] == "2027-07-14"
    assert client.delete(f"{route}?expected_revision={listed['revision']}").status_code == 200
    assert _first_obligation(client)["latest_send_date"] == "2027-07-14"


@pytest.mark.parametrize("body", [{"currency": "USD"}, {"amount": 1}, {"name": ""}, {"status": None}, {}])
def test_income_edit_rejects_invalid_changes(api, body):
    client, _, _ = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    listed = client.get("/api/v1/incomes").json()
    response = client.patch(f"/api/v1/incomes/{listed['data'][0]['id']}",
                            json={"expected_revision": listed["revision"], **body})
    assert response.status_code == 422


def test_incomes_of_other_users_are_not_found(api):
    client, engine, user_id = api
    assert _confirm(client, _manual_import(client)).status_code == 200
    listed = client.get("/api/v1/incomes").json()
    other_user = uuid4()
    with Session(engine) as session:
        session.add(User(id=other_user, customer_status="guest", is_mock=True))
        session.commit()
    app.dependency_overrides[require_user_id] = lambda: other_user
    route = f"/api/v1/incomes/{listed['data'][0]['id']}"
    assert client.delete(f"{route}?expected_revision=1").status_code == 404
    app.dependency_overrides[require_user_id] = lambda: user_id
    assert len(client.get("/api/v1/incomes").json()["data"]) == 1


def test_import_lists_the_uploaded_files_in_order(api):
    """The review page groups items by file and labels sources with the file name."""
    client, _, _ = api
    response = client.post("/api/v1/documents/import", files=[
        ("files", ("bill-a.pdf", b"%PDF-1.7 synthetic a", "application/pdf")),
        ("files", ("C:\\Users\\x\\bill-b.pdf", b"%PDF-1.7 synthetic b", "application/pdf")),
        ("files", ("bill-a-copy.pdf", b"%PDF-1.7 synthetic a", "application/pdf")),  # same bytes as a
    ])
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert [d["filename"] for d in data["documents"]] == ["bill-a.pdf", "bill-b.pdf"]
    assert [d["id"] for d in data["documents"]] == data["document_ids"]


def test_documents_list_file_names_for_the_verified_user_only(api):
    client, engine, user_id = api
    assert client.get("/api/v1/documents").json()["data"] == []
    imported = client.post("/api/v1/documents/import", files=[
        ("files", ("bill-a.pdf", b"%PDF-1.7 synthetic a", "application/pdf")),
        ("files", ("bill-b.pdf", b"%PDF-1.7 synthetic b", "application/pdf")),
    ]).json()["data"]
    listed = client.get("/api/v1/documents").json()["data"]
    assert sorted((d["id"], d["filename"]) for d in listed) == sorted(
        (d["id"], d["filename"]) for d in imported["documents"])
    assert set(listed[0]) == {"id", "filename"}  # no content, hash or storage reference

    other_user = uuid4()
    with Session(engine) as session:
        session.add(User(id=other_user, customer_status="guest", is_mock=True))
        session.commit()
    app.dependency_overrides[require_user_id] = lambda: other_user
    assert client.get("/api/v1/documents").json()["data"] == []
    app.dependency_overrides[require_user_id] = lambda: user_id
