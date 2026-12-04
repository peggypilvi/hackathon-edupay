from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import database_session
from app.main import app
from app.modules.huanan import draft_router
from app.modules.huanan.confirmation import ConfirmedMockTransaction
from app.modules.huanan.draft_policy import DraftRejected, MockDraft, RemittanceSnapshot
from app.modules.huanan.session import COOKIE, user_key
from app.shared.models import User

BASE = "/api/v1/huanan/drafts"


@pytest.fixture
def client():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    User.__table__.create(engine)
    with Session(engine) as db:
        db.add_all([
            User(id=user_key("a" * 43), is_mock=True, customer_status="huanan_linked"),
            User(id=user_key("b" * 43), is_mock=True, customer_status="guest"),
        ])
        db.commit()

    def database():
        with Session(engine) as db:
            yield db

    isolated = FastAPI(exception_handlers=app.exception_handlers)
    isolated.include_router(draft_router.router, prefix="/api/v1")
    isolated.dependency_overrides[database_session] = database
    isolated.dependency_overrides[draft_router.get_draft_store] = lambda: object()
    try:
        with TestClient(isolated) as browser:
            yield browser
    finally:
        engine.dispose()


def _draft_request():
    return {"obligation_id": str(uuid4()), "option_id": "mock-wire", "expected_revision": 2}


def _confirmation_request():
    return {"reviewed": True, "extra_confirmed": True, "idempotency_key": "mock-key", "expected_revision": 2}


def test_draft_routes_require_authenticated_linked_user_and_validate_input(client, monkeypatch):
    def unexpectedly_called(*args, **kwargs):
        pytest.fail("Rejected request reached the store service")

    monkeypatch.setattr(draft_router, "create_huanan_draft", unexpectedly_called)
    monkeypatch.setattr(draft_router, "confirm_huanan_draft", unexpectedly_called)
    path = f"{BASE}/{uuid4()}/confirm"
    assert client.post(BASE, json=_draft_request()).status_code == 401
    assert client.post(path, json=_confirmation_request()).status_code == 401
    client.cookies.set(COOKIE, "b" * 43)
    assert client.post(BASE, json=_draft_request()).json()["error"]["code"] == "HUANAN_NOT_LINKED"
    assert client.post(path, json=_confirmation_request()).status_code == 403
    client.cookies.set(COOKIE, "a" * 43)
    assert client.post(BASE, json={**_draft_request(), "amount": "2"}).status_code == 422
    assert client.post(path, json={**_confirmation_request(), "reviewed": "true"}).status_code == 422


def test_draft_and_confirmation_use_server_amounts_and_hide_account_digest(client, monkeypatch):
    payload = _draft_request()
    draft_id = uuid4()
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    snapshot = RemittanceSnapshot(
        payload["obligation_id"], payload["option_id"], 2, "USD", Decimal("1000.25"),
        Decimal("32650"), now, "Synthetic school", "DEMO", "TUITION",
        ("demo-document",), True, recipient_account_digest="sensitive-server-only-value",
    )

    def create(store, user_id, obligation_id, option_id, **kwargs):
        assert user_id == user_key("a" * 43)
        assert str(obligation_id) == payload["obligation_id"]
        assert option_id == payload["option_id"]
        assert kwargs == {"expected_revision": 2, "requires_extra_confirmation": True}
        return draft_id, MockDraft(snapshot, True)

    def confirm(store, user_id, request):
        assert user_id == user_key("a" * 43)
        assert request.draft_id == draft_id and request.idempotency_key == "mock-key"
        return ConfirmedMockTransaction(request, snapshot, now)

    monkeypatch.setattr(draft_router, "create_huanan_draft", create)
    monkeypatch.setattr(draft_router, "confirm_huanan_draft", confirm)
    client.cookies.set(COOKIE, "a" * 43)
    created = client.post(BASE, json=payload)
    assert created.status_code == 200
    assert created.headers["Cache-Control"] == "no-store"
    draft = created.json()["data"]["draft"]
    assert (draft["id"], draft["amount"], draft["status"]) == (str(draft_id), "1000.25", "draft")
    assert created.json()["data"]["requires_extra_confirmation"] is True

    confirmed = client.post(f"{BASE}/{draft_id}/confirm", json=_confirmation_request())
    assert confirmed.status_code == 200
    data = confirmed.json()["data"]
    assert data["transaction"]["id"] == str(draft_id)
    assert data["status"] == "confirmed_mock" and data["is_mock"] is True
    assert "sensitive-server-only-value" not in created.text + confirmed.text


@pytest.mark.parametrize(("code", "status"), [
    ("QUOTE_EXPIRED", 409), ("STALE_SELECTION", 409), ("IDEMPOTENCY_CONFLICT", 409),
    ("REVIEW_REQUIRED", 400), ("DRAFT_NOT_FOUND", 404),
])
def test_confirmation_errors_keep_the_domain_code(client, monkeypatch, code, status):
    def reject(*args, **kwargs):
        raise DraftRejected(code)

    monkeypatch.setattr(draft_router, "confirm_huanan_draft", reject)
    client.cookies.set(COOKIE, "a" * 43)
    response = client.post(f"{BASE}/{uuid4()}/confirm", json=_confirmation_request())
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_production_router_is_mounted():
    # 2026-12-04 B 代改：主程式掛上 H2 草稿路由（見 DECISIONS「B 代改：串接華南匯款草稿」）
    assert BASE in app.openapi()["paths"]
