"""B F3 API：帳戶 CRUD、模擬連結、撤銷、使用者隔離（SQLite + 合成資料）。"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app
from app.modules.funding import models  # noqa: F401  registers tables
from app.modules.funding.auth import require_user_id
from app.shared.models import User


@pytest.fixture
def api():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    users = [uuid4(), uuid4()]
    with Session(engine) as session:
        session.add_all([User(id=u, customer_status="guest", is_mock=True) for u in users])
        session.commit()
    current = {"user": users[0]}

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[require_user_id] = lambda: current["user"]
    app.dependency_overrides[database_session] = override_session
    with TestClient(app) as client:
        yield client, users, current
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_requires_session():
    with TestClient(app) as client:
        assert client.get("/api/v1/accounts").status_code == 401


def test_manual_account_crud(api):
    client, _, _ = api
    created = client.post("/api/v1/accounts", json={
        "bank_code": "MY_BANK", "type": "deposit", "currency": "TWD", "balance": "500000"})
    assert created.status_code == 201
    account = created.json()["data"]
    assert account["available_amount"] == "500000" and account["source"] == "manual"

    patched = client.patch(f"/api/v1/accounts/{account['id']}", json={"balance": "450000.50"})
    assert patched.json()["data"]["balance"] == "450000.5"

    assert client.get("/api/v1/funding/summary").json()["data"]["balances_by_currency"] == \
        {"TWD": "450000.5"}
    assert client.delete(f"/api/v1/accounts/{account['id']}").json()["data"]["removed"] is True
    assert client.get("/api/v1/accounts").json()["data"] == []


def test_rejects_float_and_negative(api):
    client, _, _ = api
    base = {"bank_code": "X", "currency": "USD"}
    assert client.post("/api/v1/accounts", json={**base, "balance": 10.5}).status_code == 422
    assert client.post("/api/v1/accounts", json={**base, "balance": "-1"}).status_code == 422
    assert client.post("/api/v1/accounts", json={**base, "balance": "1", "user_id": "x"}).status_code == 422


def test_mock_connection_and_revoke(api):
    client, _, _ = api
    assert client.post("/api/v1/connections/mock",
                       json={"bank_code": "MOCK_BANK_B", "consent": False}).status_code == 400
    linked = client.post("/api/v1/connections/mock",
                         json={"bank_code": "MOCK_BANK_B", "consent": True})
    assert linked.status_code == 201
    data = linked.json()["data"]
    assert data["connection"]["status"] == "active" and data["connection"]["is_mock"] is True
    assert {a["type"] for a in data["accounts"]} == {"deposit", "credit_card"}

    # 重複連結不會重複建立帳戶
    client.post("/api/v1/connections/mock", json={"bank_code": "MOCK_BANK_B", "consent": True})
    assert len(client.get("/api/v1/accounts").json()["data"]) == 2

    summary = client.get("/api/v1/funding/summary").json()["data"]
    assert summary["balances_by_currency"] == {"TWD": "180000"}  # 信用卡額度不算資產
    assert summary["credit_limits"][0]["available_amount"] == "150000"

    card = next(a for a in data["accounts"] if a["type"] == "credit_card")
    assert client.delete(f"/api/v1/accounts/{card['id']}").status_code == 409

    conn_id = data["connection"]["id"]
    assert client.delete(f"/api/v1/connections/{conn_id}").json()["data"]["status"] == "revoked"
    summary = client.get("/api/v1/funding/summary").json()["data"]
    assert summary["balances_by_currency"] == {} and summary["credit_limits"] == []
    assert len(summary["excluded_account_ids"]) == 2


def test_unknown_mock_bank(api):
    client, _, _ = api
    assert client.post("/api/v1/connections/mock",
                       json={"bank_code": "REAL_BANK", "consent": True}).status_code == 404


def test_user_isolation(api):
    client, users, current = api
    account = client.post("/api/v1/accounts", json={
        "bank_code": "X", "currency": "USD", "balance": "100"}).json()["data"]
    current["user"] = users[1]
    assert client.get("/api/v1/accounts").json()["data"] == []
    assert client.patch(f"/api/v1/accounts/{account['id']}", json={"balance": "1"}).status_code == 404
    assert client.delete(f"/api/v1/accounts/{account['id']}").status_code == 404


# --- 接 A 的款項：資金分配、現金流、付款比較 ---------------------------------

def _seed_tuition(engine_user):
    """直接寫 A 的表（合成資料）：學費 USD 16830，已確認抵扣 500 → 淨額 16330。"""
    from datetime import date
    from decimal import Decimal

    from app.modules.documents.models import Deduction, PaymentObligation
    session, user_id = engine_user
    ob = PaymentObligation(id=uuid4(), user_id=user_id, name="Tuition", currency="USD",
                           gross_amount=Decimal("16830"), due_date=date(2027, 7, 15),
                           allowed_methods=["wire", "card", "ach"], source_key="t1")
    session.add(ob)
    session.flush()
    session.add(Deduction(id=uuid4(), user_id=user_id, obligation_id=ob.id, amount=Decimal("500"),
                          currency="USD", effective_status="confirmed", source_key="d1"))
    session.commit()
    return str(ob.id)


@pytest.fixture
def planned(api):
    client, users, current = api
    override = app.dependency_overrides[database_session]
    gen = override()
    session = next(gen)
    obligation_id = _seed_tuition((session, users[0]))
    gen.close()
    client.post("/api/v1/accounts", json={"bank_code": "B", "currency": "USD", "balance": "5000"})
    client.post("/api/v1/accounts", json={"bank_code": "T", "currency": "TWD", "balance": "600000"})
    return client, obligation_id, users, current


def test_allocate_uses_server_obligations(planned):
    client, obligation_id, _, _ = planned
    data = client.post("/api/v1/funding/allocate", json={}).json()["data"]
    assert data["net_amounts"][obligation_id] == "16330"
    assert data["allocations"][0]["amount"] == "5000"
    assert data["gaps"] == [{"obligation_id": obligation_id, "currency": "USD", "amount": "11330"}]
    assert client.post("/api/v1/funding/allocate",
                       json={"obligations": []}).status_code == 422  # 不收 client 款項


def test_cashflow_endpoint(planned):
    client, obligation_id, _, _ = planned
    data = client.get("/api/v1/cashflow?months=24").json()["data"]
    out = [o for m in data["months"] for o in m["outflows"] if o.get("obligation_id") == obligation_id]
    assert out and out[0]["amount"] == "11330" and out[0]["date"] == "2027-07-08"


def test_options_endpoint_and_isolation(planned):
    client, obligation_id, users, current = planned
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert data["eligible_options"] and data["eligible_options"][0]["rank"] == 1
    assert any(o["method"] == "ach" for o in data["ineligible_options"])
    current["user"] = users[1]
    assert client.get(f"/api/v1/obligations/{obligation_id}/options").status_code == 404
