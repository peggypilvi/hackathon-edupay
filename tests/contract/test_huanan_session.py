import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app


@pytest.fixture
def clients():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    def database():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[database_session] = database
    try:
        with TestClient(app) as first, TestClient(app) as second:
            yield first, second
    finally:
        app.dependency_overrides.pop(database_session)
        engine.dispose()


def test_mock_link_is_idempotent_and_isolated(clients):
    first, second = clients
    session = first.get("/api/v1/session")
    assert session.json() == {"data": {"customer_status": "guest", "is_mock": True}, "revision": 1}
    assert "HttpOnly" in session.headers["set-cookie"]
    assert session.headers["cache-control"] == "no-store"
    second.get("/api/v1/session")
    linked = first.post("/api/v1/demo/link-huanan", json={"consent": True})
    assert linked.json() == {"data": {"customer_status": "huanan_linked", "is_mock": True}, "revision": 2}
    assert first.get("/api/v1/session").json() == linked.json()
    assert first.post("/api/v1/demo/link-huanan", json={"consent": True}).json() == linked.json()
    assert second.get("/api/v1/session").json() == session.json()


def test_session_and_explicit_consent_are_required(clients):
    first, _ = clients
    endpoint = "/api/v1/demo/link-huanan"
    assert first.post(endpoint, json={"consent": True}).status_code == 401
    first.cookies.set("edupay_demo_session", "a" * 43)
    assert first.post(endpoint, json={"consent": True}).status_code == 401
    first.cookies.clear()
    first.get("/api/v1/session")
    assert first.post(endpoint, json={"consent": False}).status_code == 400
    assert first.post(endpoint, json={"consent": "true"}).status_code == 422
    assert first.get("/api/v1/session").json()["data"]["customer_status"] == "guest"
