"""D 的 session cookie → request.state.user_id → A/B API（不覆寫 require_user_id）。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app
from app.modules.documents import models as _a  # noqa: F401
from app.modules.funding import models as _b  # noqa: F401


@pytest.fixture
def clients():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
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


@pytest.mark.parametrize("path", ["/api/v1/accounts", "/api/v1/obligations", "/api/v1/cashflow"])
def test_without_session_is_401(clients, path):
    first, _ = clients
    assert first.get(path).status_code == 401


def test_session_cookie_reaches_a_and_b(clients):
    first, second = clients
    first.get("/api/v1/session")
    second.get("/api/v1/session")

    assert first.get("/api/v1/obligations").status_code == 200
    created = first.post("/api/v1/accounts", json={
        "bank_code": "X", "currency": "TWD", "balance": "1000"})
    assert created.status_code == 201
    assert first.get("/api/v1/funding/summary").json()["data"]["balances_by_currency"] == {"TWD": "1000"}
    assert first.get("/api/v1/cashflow").status_code == 200

    # 另一個瀏覽器看不到第一位使用者的帳戶
    assert second.get("/api/v1/accounts").json()["data"] == []
    account_id = created.json()["data"]["id"]
    assert second.delete(f"/api/v1/accounts/{account_id}").status_code == 404


def test_forged_cookie_is_rejected(clients):
    first, _ = clients
    first.cookies.set("edupay_demo_session", "x" * 43)
    assert first.get("/api/v1/accounts").status_code == 401
