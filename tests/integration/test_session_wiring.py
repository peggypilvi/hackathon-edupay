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


def test_mock_quote_visible_to_guest_and_private_to_owner(clients, monkeypatch):
    import json
    from datetime import datetime

    from app.modules.huanan import quotes

    class DemoClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, tzinfo=tz)

    monkeypatch.setattr(quotes, "datetime", DemoClock)
    first, second = clients
    first.get("/api/v1/session")
    second.get("/api/v1/session")
    imported = first.post("/api/v1/documents/import", data={"manual": json.dumps({
        "proposed_obligations": [{
            "name": "Synthetic tuition", "currency": "USD", "gross_amount": "1000",
            "due_date": "2099-07-15", "allowed_methods": ["wire"],
        }],
    })})
    assert imported.status_code == 200, imported.json()
    draft = imported.json()["data"]
    confirmed = first.post(f"/api/v1/documents/{draft['extraction_id']}/confirm", json={
        "expected_revision": imported.json()["revision"],
        **{key: draft[key] for key in ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")},
    })
    assert confirmed.status_code == 200, confirmed.json()
    obligation_id = confirmed.json()["data"]["obligations"][0]["id"]
    path = f"/api/v1/huanan/quotes/{obligation_id}"
    guest = first.get(path)
    assert guest.status_code == 200, guest.json()
    assert guest.json()["data"]["quote"]["is_mock"] is True
    assert guest.json()["data"]["eligibility"] is False
    assert second.get(path).status_code == 404
    assert first.post("/api/v1/demo/link-huanan", json={"consent": True}).status_code == 200
    assert first.get(path).json()["data"]["eligibility"] is True
    # 連結華南時一併取得 B 的華南模擬帳戶；另一位使用者看不到
    accounts = first.get("/api/v1/accounts").json()["data"]
    assert {a["bank_code"] for a in accounts} == {"HNCB"} and len(accounts) == 5
    assert second.get("/api/v1/accounts").json()["data"] == []


def test_huanan_offer_expiry_and_higher_cost():
    from datetime import timedelta

    from app.modules.huanan.quotes import OFFER, OFFER_END, mock_offers, quote_summary

    active = OFFER_END - timedelta(seconds=1)
    assert mock_offers(active) == [OFFER]
    assert mock_offers(OFFER_END) == []
    baseline = {"provider": "fixture", "offer_applied": False, "cost_twd": "100"}
    offer = {
        "provider": OFFER["provider"], "offer_applied": True, "eligible": True,
        "cost_twd": "101.50",
    }
    comparison = {"eligible_options": [baseline, offer], "ineligible_options": []}
    assert quote_summary(comparison, True, active)["baseline_delta"] == "1.50"
    assert quote_summary(
        {"eligible_options": [], "ineligible_options": []}, True, OFFER_END
    ) == {"quote": None, "baseline_delta": None, "eligibility": False, "valid_until": None}
