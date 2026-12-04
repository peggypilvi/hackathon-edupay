"""B F3 API：帳戶 CRUD、模擬連結、撤銷、使用者隔離（SQLite + 合成資料）。"""

from decimal import Decimal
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


def _session_for(planned_fixture):
    gen = app.dependency_overrides[database_session]()
    return gen, next(gen)


def test_cashflow_uses_saved_fx_plan_steps(planned):
    """帳戶變更觸發 C 重規劃並存計畫；現金流改在換匯步驟日期付出台幣，總額仍是缺口 USD 11,330。"""
    client, obligation_id, _, _ = planned
    data = client.get("/api/v1/cashflow?months=24").json()["data"]
    assert data["fx_plan"]["used"] is True and data["fx_plan"]["stale"] is False
    steps = [o for m in data["months"] for o in m["outflows"] if o.get("source") == "fx_step"]
    assert steps and sum(Decimal(o["amount"]) for o in steps) == Decimal("11330")
    assert not [o for m in data["months"] for o in m["outflows"] if o.get("obligation_id") == obligation_id]
    assert any("換匯計畫" in a for a in data["assumptions"])
    assert data["rates"][0]["currency"] == "USD" and data["rates"][0]["is_mock"] is True
    # 匯率區間來自 C 的歷史波動（上下限不同），不是單一報價
    assert any(Decimal(o["twd_low"]) < Decimal(o["twd_high"]) for o in steps)


def test_cashflow_without_fx_plan_pays_in_send_month(planned):
    from app.modules.fx.models import FxPlan
    client, obligation_id, _, _ = planned
    gen, session = _session_for(planned)
    session.query(FxPlan).delete()
    session.commit()
    gen.close()
    data = client.get("/api/v1/cashflow?months=24").json()["data"]
    assert data["fx_plan"]["used"] is False
    out = [o for m in data["months"] for o in m["outflows"] if o.get("obligation_id") == obligation_id]
    assert out and out[0]["amount"] == "11330" and out[0]["date"] == "2027-07-08"


def test_stale_fx_plan_is_not_used(planned):
    from app.modules.payments.service import current_user_revision
    from app.modules.fx.models import FxPlan
    client, obligation_id, users, _ = planned
    gen, session = _session_for(planned)
    for row in session.query(FxPlan).all():  # 模擬款項更新後、尚未重規劃的計畫
        row.revision = current_user_revision(session, users[0]) - 1
    session.commit()
    gen.close()
    data = client.get("/api/v1/cashflow?months=24").json()["data"]
    assert data["fx_plan"]["stale"] is True and data["fx_plan"]["used"] is False
    assert any("過期" in a for a in data["assumptions"])
    assert [o for m in data["months"] for o in m["outflows"] if o.get("obligation_id") == obligation_id]


def test_account_changes_send_funding_changed_to_c(planned):
    from app.modules.agent.models import AgentRun
    client, _, users, _ = planned
    created = client.post("/api/v1/accounts", json={"bank_code": "N", "currency": "USD", "balance": "1000"})
    update = created.json()["data"]["plan_update"]
    assert created.status_code == 201 and update["status"] == "updated"
    patched = client.patch(f"/api/v1/accounts/{created.json()['data']['id']}", json={"balance": "2000"})
    assert patched.json()["data"]["plan_update"]["status"] == "updated"
    removed = client.delete(f"/api/v1/accounts/{created.json()['data']['id']}").json()["data"]
    assert removed["removed"] and removed["plan_update"]["status"] == "updated"
    conn = client.post("/api/v1/connections/mock", json={"bank_code": "MOCK_BANK_A", "consent": True}).json()
    assert conn["data"]["plan_update"]["status"] == "updated"
    revoked = client.delete(f"/api/v1/connections/{conn['data']['connection']['id']}").json()["data"]
    assert revoked["plan_update"]["status"] == "updated"
    gen, session = _session_for(planned)
    runs = session.query(AgentRun).filter(AgentRun.user_id == users[0],
                                          AgentRun.event_type == "funding_changed").all()
    gen.close()
    assert len(runs) == 7 and {r.status for r in runs} == {"completed"}  # 含 fixture 的 2 筆帳戶


def test_no_open_obligations_skips_replan(api):
    client, _, _ = api
    created = client.post("/api/v1/accounts", json={"bank_code": "X", "currency": "TWD", "balance": "1"})
    update = created.json()["data"]["plan_update"]
    assert update["status"] == "skipped" and update["reason"] == "NO_OPEN_OBLIGATIONS"


def test_replan_failure_keeps_account_change(planned, monkeypatch):
    from app.modules.agent import orchestrator
    client, _, _, _ = planned

    def boom(*args, **kwargs):
        raise RuntimeError("simulated")

    monkeypatch.setattr(orchestrator.fx_service, "compute_plans", boom)
    created = client.post("/api/v1/accounts", json={"bank_code": "F", "currency": "TWD", "balance": "10"})
    assert created.status_code == 201
    update = created.json()["data"]["plan_update"]
    assert update["status"] == "failed" and update["error_code"] == "AGENT_RUN_FAILED"
    ids = {a["id"] for a in client.get("/api/v1/accounts").json()["data"]}
    assert created.json()["data"]["id"] in ids


def test_b_uses_c_demo_fx_event(planned):
    from app.modules.fx import service as fx_service
    client, obligation_id, users, _ = planned
    before = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    gen, session = _session_for(planned)
    fx_service.create_demo_fx_event(session, users[0], "USD", Decimal("31.7"))
    session.commit()
    gen.close()
    after = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    cost = lambda d: next(o["cost_twd"] for o in d["eligible_options"] if o["method"] == "wire")  # noqa: E731
    assert Decimal(cost(after)) < Decimal(cost(before))
    assert client.get("/api/v1/cashflow").json()["data"]["rates"][0]["ask"] == "31.7"


def test_options_endpoint_and_isolation(planned):
    client, obligation_id, users, current = planned
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert data["eligible_options"] and data["eligible_options"][0]["rank"] == 1
    assert any(o["method"] == "ach" for o in data["ineligible_options"])
    current["user"] = users[1]
    assert client.get(f"/api/v1/obligations/{obligation_id}/options").status_code == 404


# --- 資金版本與給 D 的快照 -----------------------------------------------------

def test_funding_revision_bumps_on_every_change(api):
    client, _, _ = api
    assert client.get("/api/v1/accounts").json()["revision"] == 1
    account = client.post("/api/v1/accounts", json={
        "bank_code": "X", "currency": "TWD", "balance": "100"}).json()
    assert account["revision"] == 2
    client.patch(f"/api/v1/accounts/{account['data']['id']}", json={"balance": "200"})
    conn = client.post("/api/v1/connections/mock",
                       json={"bank_code": "MOCK_BANK_B", "consent": True}).json()["data"]["connection"]
    client.delete(f"/api/v1/connections/{conn['id']}")
    summary = client.get("/api/v1/funding/summary").json()
    assert summary["revision"] == summary["data"]["funding_revision"] == 5


def test_funding_snapshot_for_huanan(api):
    from decimal import Decimal

    from app.modules.funding.service import funding_snapshot
    client, users, _ = api
    client.post("/api/v1/accounts", json={"bank_code": "X", "currency": "TWD", "balance": "1000"})
    client.post("/api/v1/connections/mock", json={"bank_code": "MOCK_BANK_B", "consent": True})
    gen = app.dependency_overrides[database_session]()
    session = next(gen)
    snap = funding_snapshot(session, users[0])
    gen.close()
    # 1000 手動＋180000 模擬存款；信用卡額度 150000 不算
    assert snap == {"available_twd": Decimal("181000"), "funding_revision": 3}


def _clock(monkeypatch, year, month, day):
    from datetime import datetime

    from app.modules.huanan import quotes

    class DemoClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(year, month, day, tzinfo=tz)

    monkeypatch.setattr(quotes, "datetime", DemoClock)
    return quotes


def test_unlinked_sees_huanan_only_as_extra_when_cheaper(planned, monkeypatch):
    quotes = _clock(monkeypatch, 2026, 12, 1)
    client, obligation_id, _, _ = planned
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert data["huanan_linked"] is False
    # 排名只含目前能用的方案；第一名是一般電匯
    assert not any(o["offer_applied"] for o in data["eligible_options"])
    best = data["eligible_options"][0]
    upsell = data["partner_offer"]
    assert upsell["option"]["provider"] == quotes.OFFER["provider"]
    assert upsell["option"]["rank"] is None and upsell["requires_link"] is True
    assert Decimal(upsell["savings_twd"]) == Decimal(best["cost_twd"]) - Decimal(upsell["option"]["cost_twd"]) > 0


def test_unlinked_no_upsell_when_huanan_not_cheapest(planned, monkeypatch):
    quotes = _clock(monkeypatch, 2026, 12, 1)
    # 華南匯率比一般銀行差（每 USD 多 0.5）：不是最便宜就不額外顯示
    monkeypatch.setattr(quotes, "mock_offers", lambda now: [
        {**quotes.OFFER, "fx_discount": "-0.5", "fee_discount": "0"}])
    client, obligation_id, _, _ = planned
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert data["partner_offer"] is None
    assert not any(o["offer_applied"] for o in data["eligible_options"])


def test_linked_ranks_huanan_with_others(planned, monkeypatch):
    quotes = _clock(monkeypatch, 2026, 12, 1)
    monkeypatch.setattr(quotes, "mock_offers", lambda now: [
        {**quotes.OFFER, "fx_discount": "-0.5", "fee_discount": "0"}])
    client, obligation_id, _, _ = planned
    from app.shared.models import User
    gen = app.dependency_overrides[database_session]()
    session = next(gen)
    for user in session.query(User).all():
        user.customer_status = "huanan_linked"
    session.commit()
    gen.close()
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert data["huanan_linked"] is True and data["partner_offer"] is None
    providers = [o["provider"] for o in data["eligible_options"]]
    assert providers[-1] == quotes.OFFER["provider"]  # 較貴就排後面，不置頂


def test_expired_offer_disappears(planned, monkeypatch):
    _clock(monkeypatch, 2027, 2, 1)
    client, obligation_id, _, _ = planned
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert data["partner_offer"] is None
    assert not any(o["offer_applied"] for o in data["eligible_options"])


def test_lock_funding_snapshot_creates_row_and_matches_snapshot(api):
    from decimal import Decimal

    from app.modules.funding.service import funding_snapshot, lock_funding_snapshot
    client, users, _ = api
    gen = app.dependency_overrides[database_session]()
    session = next(gen)
    # 還沒有任何帳戶變動：建立版本列，版本為 1
    assert lock_funding_snapshot(session, users[0]) == {"available_twd": Decimal("0"), "funding_revision": 1}
    session.commit()
    client.post("/api/v1/accounts", json={"bank_code": "X", "currency": "TWD", "balance": "500"})
    session.expire_all()
    locked = lock_funding_snapshot(session, users[0])
    assert locked == funding_snapshot(session, users[0]) == {
        "available_twd": Decimal("500"), "funding_revision": 2}
    session.rollback()
    gen.close()


# --- 選定付款方案 ----------------------------------------------------------------

def _options(client, obligation_id):
    body = client.get(f"/api/v1/obligations/{obligation_id}/options").json()
    return body["data"], body["revision"]


def test_select_option_snapshot_and_cashflow_month(planned, monkeypatch):
    from app.modules.funding.service import get_selection
    _clock(monkeypatch, 2026, 12, 1)
    client, obligation_id, users, _ = planned
    client.post("/api/v1/accounts", json={"bank_code": "CARD", "type": "credit_card",
                                          "currency": "TWD", "balance": "0",
                                          "available_amount": "2000000"})
    data, revision = _options(client, obligation_id)
    assert data["selection"] is None
    card = next(o for o in data["eligible_options"] if o["method"] == "card")

    chosen = client.put(f"/api/v1/obligations/{obligation_id}/selected-option",
                        json={"option_id": card["id"], "expected_revision": revision})
    assert chosen.status_code == 200
    sel = chosen.json()["data"]
    assert sel["method"] == "card" and sel["cost_twd"] == card["cost_twd"]
    assert sel["arrival_business_days"] == card["arrival_business_days"]
    # 選定後通知 C 重新規劃（selection_changed）；刷卡不需事先換匯
    assert sel["plan_update"]["status"] == "updated", sel["plan_update"]

    data, _ = _options(client, obligation_id)
    assert data["selection"]["option_id"] == card["id"] and data["selection"]["stale"] is False

    # 現金流：信用卡在還款月（截止月的下個月）付出
    flow = client.get("/api/v1/cashflow?months=12").json()["data"]
    months = {o.get("obligation_id"): m["month"] for m in flow["months"] for o in m["outflows"]}
    assert months[obligation_id] == "2027-08"

    # A／D 可用 service 取回同一份快照
    gen = app.dependency_overrides[database_session]()
    session = next(gen)
    assert get_selection(session, users[0], obligation_id)["option_id"] == card["id"]
    gen.close()

    removed = client.delete(f"/api/v1/obligations/{obligation_id}/selected-option")
    assert removed.status_code == 200 and removed.json()["data"]["plan_update"]["status"] == "updated"
    assert _options(client, obligation_id)[0]["selection"] is None


def test_clear_selection_without_notify_leaves_commit_to_caller(planned, monkeypatch):
    """A 刪除款項時用 notify=False：B 只刪選定方案，不 commit、不送 selection_changed。"""
    from app.modules.agent import orchestrator
    from app.modules.funding.service import clear_selection, get_selection
    _clock(monkeypatch, 2026, 12, 1)
    client, obligation_id, users, _ = planned
    data, revision = _options(client, obligation_id)
    option = data["eligible_options"][0]
    assert client.put(f"/api/v1/obligations/{obligation_id}/selected-option",
                      json={"option_id": option["id"], "expected_revision": revision}).status_code == 200
    calls = []
    monkeypatch.setattr(orchestrator, "replan", lambda *a, **k: calls.append(a) or {})
    gen = app.dependency_overrides[database_session]()
    session = next(gen)
    assert clear_selection(session, users[0], obligation_id, notify=False) is None
    assert get_selection(session, users[0], obligation_id) is None      # 同一交易內已看不到
    session.rollback()                                                   # 呼叫端沒 commit → 還原
    assert get_selection(session, users[0], obligation_id) is not None
    assert calls == []
    gen.close()


def test_select_rejects_stale_revision_and_unavailable_option(planned, monkeypatch):
    _clock(monkeypatch, 2026, 12, 1)
    client, obligation_id, users, current = planned
    data, revision = _options(client, obligation_id)
    wire = data["eligible_options"][0]
    path = f"/api/v1/obligations/{obligation_id}/selected-option"
    assert client.put(path, json={"option_id": wire["id"], "expected_revision": revision + 1}).status_code == 409
    ach = next(o for o in data["ineligible_options"] if o["method"] == "ach")
    assert client.put(path, json={"option_id": ach["id"], "expected_revision": revision}).status_code == 409
    # 未連結華南不能選華南方案
    partner_id = data["partner_offer"]["option"]["id"]
    rejected = client.put(path, json={"option_id": partner_id, "expected_revision": revision})
    assert rejected.status_code == 409 and rejected.json()["error"]["code"] == "OPTION_UNAVAILABLE"
    current["user"] = users[1]
    assert client.put(path, json={"option_id": wire["id"], "expected_revision": revision}).status_code == 404


def test_selection_marked_stale_when_option_disappears(planned, monkeypatch):
    from app.shared.models import User
    _clock(monkeypatch, 2026, 12, 1)
    client, obligation_id, users, _ = planned
    gen = app.dependency_overrides[database_session]()
    session = next(gen)
    session.get(User, users[0]).customer_status = "huanan_linked"
    session.commit()
    gen.close()
    data, revision = _options(client, obligation_id)
    huanan = next(o for o in data["eligible_options"] if o["offer_applied"])
    client.put(f"/api/v1/obligations/{obligation_id}/selected-option",
               json={"option_id": huanan["id"], "expected_revision": revision})
    _clock(monkeypatch, 2027, 2, 1)  # 優惠過期
    data, _ = _options(client, obligation_id)
    assert data["selection"]["stale"] is True


def test_selection_survives_unrelated_funding_change(planned):
    """新增帳戶不改到帳日：已選方案自動更新 funding_revision，A 的最晚匯出日繼續用選定方式。"""
    client, obligation_id, users, _ = planned
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    card = next((o for o in data["eligible_options"] if o["method"] == "card"), None)
    wire = next(o for o in data["eligible_options"] if o["method"] == "wire")
    chosen = card or wire
    client.put(f"/api/v1/obligations/{obligation_id}/selected-option",
               json={"option_id": chosen["id"], "expected_revision": data["revision"]})
    expected = chosen["latest_send_date"]
    added = client.post("/api/v1/accounts", json={"bank_code": "Z", "currency": "TWD", "balance": "1000"})
    assert added.json()["data"]["plan_update"]["selections"] == {"kept": 1, "expired": 0}
    after = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert after["selection"]["stale"] is False
    assert after["selection"]["funding_revision"] == after["funding_revision"]
    from app.modules.payments.service import get_obligations
    gen, session = _session_for(planned)
    from uuid import UUID

    from app.modules.documents.models import PaymentObligation
    from app.modules.payments.service import _selected_arrival_business_days
    [obligation] = [o for o in get_obligations(users[0], session) if o["id"] == obligation_id]
    # A 確實採用選定方案（不是退回預設 5 天）
    row = session.get(PaymentObligation, UUID(obligation_id))
    assert _selected_arrival_business_days(session, row) == chosen["arrival_business_days"]
    gen.close()
    assert obligation["latest_send_date"] == expected


# --- 帳戶細節、參考資料、華南模擬 API ---------------------------------------------

def test_card_from_reference_fills_terms_and_edit(api):
    client, _, _ = api
    cards = client.get("/api/v1/reference/cards").json()["data"]
    cube = next(c for c in cards if c["id"] == "cathay-cube")
    created = client.post("/api/v1/accounts", json={
        "bank_code": "國泰世華", "type": "credit_card", "currency": "TWD", "balance": "0",
        "available_amount": "100000", "card_product_id": "cathay-cube", "nickname": "我的 CUBE",
        "statement_day": 5, "payment_due_day": 20,
        "maturity_date": "2027-01-01"})  # 非定存的欄位會被清掉
    assert created.status_code == 201, created.text
    account = created.json()["data"]
    assert account["card_fee_rate"] == cube["overseas_fee_rate"] and account["card_reward_rate"] == "0.012"
    assert account["bank_id"] == "cathay" and account["maturity_date"] is None
    edited = client.patch(f"/api/v1/accounts/{account['id']}", json={
        "nickname": "CUBE（主卡）", "available_amount": "80000", "statement_day": 10}).json()["data"]
    assert edited["nickname"] == "CUBE（主卡）" and edited["available_amount"] == "80000"
    assert edited["statement_day"] == 10 and edited["card_fee_rate"] == "0.015"  # 沒換卡：費率不變
    switched = client.patch(f"/api/v1/accounts/{account['id']}",
                            json={"card_product_id": "esun-unicard"}).json()["data"]
    assert switched["card_reward_rate"] is None and switched["bank_id"] == "cathay"


def test_time_deposit_fields_and_validation(api):
    client, _, _ = api
    bad = client.post("/api/v1/accounts", json={
        "bank_code": "X", "type": "savings", "currency": "TWD", "balance": "1",
        "start_date": "2027-01-01", "maturity_date": "2026-01-01"})
    assert bad.status_code == 422
    unknown = client.post("/api/v1/accounts", json={
        "bank_code": "X", "currency": "TWD", "balance": "1", "bank_id": "nope"})
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "UNKNOWN_BANK"
    created = client.post("/api/v1/accounts", json={
        "bank_code": "郵局", "bank_id": "post", "type": "savings", "currency": "TWD", "balance": "300000",
        "start_date": "2026-06-01", "maturity_date": "2027-06-01", "interest_rate": "0.0165",
        "auto_renew": True}).json()["data"]
    assert created["maturity_date"] == "2027-06-01" and created["interest_rate"] == "0.0165"
    summary = client.get("/api/v1/funding/summary").json()["data"]
    assert summary["balances_by_currency"] == {}  # 未到期定存不算現在可用
    assert summary["locked_deposits"][0]["amount"] == "300000"


def test_huanan_mock_api_returns_detailed_accounts(api):
    client, _, _ = api
    data = client.post("/api/v1/connections/mock", json={"bank_code": "HNCB", "consent": True}).json()["data"]
    by_type = {a["type"]: a for a in data["accounts"]}
    assert set(by_type) == {"deposit", "fx_deposit", "savings", "credit_card"} and len(data["accounts"]) == 5
    deposits = {a["currency"]: a for a in data["accounts"] if a["type"] == "savings"}
    assert deposits["TWD"]["maturity_date"] == "2027-03-15" and deposits["TWD"]["bank_id"] == "hncb"
    assert deposits["USD"]["maturity_date"] == "2027-06-15" and deposits["USD"]["interest_rate"] == "0.04"
    assert by_type["fx_deposit"]["avg_cost_rate"] == "32"  # (1000×31.2＋1000×32.4＋500×32.8)/2500
    assert by_type["deposit"]["reserved_amount"] == "30000"
    card = by_type["credit_card"]
    assert card["statement_day"] == 5 and card["payment_due_day"] == 20 and card["foreign_txn_enabled"] is True
    assert all(a["is_mock"] and a["source"] == "mock" for a in data["accounts"])
    assert "transactions:read" in data["connection"]["scope"] and data["profile"]["is_mock"]
    tx = client.get(f"/api/v1/accounts/{by_type['fx_deposit']['id']}/transactions").json()["data"]
    assert len(tx["transactions"]) == 3 and tx["is_mock"]
    # 連結帳戶唯讀
    assert client.patch(f"/api/v1/accounts/{by_type['deposit']['id']}", json={"balance": "1"}).status_code == 409


def test_reference_banks_endpoint_lists_sources(api):
    client, _, _ = api
    data = client.get("/api/v1/reference/banks").json()["data"]
    by = {b["id"]: b for b in data["banks"]}
    assert by["yuanta"]["rate_auto_update"] and by["yuanta"]["wire"]["verification"] == "official"
    assert not by["cathay"]["rate_auto_update"] and by["cathay"]["rate_unavailable_reason"]
    assert {"hncb", "sinopac", "dbs"} <= {b["id"] for b in data["banks"] if b["rate_auto_update"]}
    assert by["hncb"]["wire"]["verification"] == "official"
    assert by["bot"]["wire"]["verification"] == "official" and data["rates_mode"] == "off"
    assert by["post"]["rate_auto_update"] and by["post"]["wire"] is None and by["post"]["wire_unavailable_reason"]


def test_options_include_bank_board_rates(planned):
    from app.modules.optimizer import bank_rates
    pages = {  # 與官網結構相同的最小片段（測試值）
        "https://www.yuantabank.com.tw/bank/exchangeRate/hostccy.do":
            "掛牌日期： 115/12/1 更新時間： 23:55:04 美 元 (USD) 32.8750 33.0110 32.6250 33.2390",
        "https://www.esunbank.com/zh-tw/personal/deposit/rate/forex/foreign-exchange-rates":
            "資料日期： 2026年12月02日 00:01:20 美元 USD 銀行買入 銀行賣出 32.91 33.01 - - 32.66 33.21",
    }
    client, obligation_id, _, _ = planned
    gen, session = _session_for(planned)
    bank_rates.refresh(session, fetch=lambda url, body=None: pages.get(url, "[]"), force=True)
    gen.close()
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    assert not [o for o in data["eligible_options"] if o["method"] == "wire"]  # 在這兩家都沒有帳戶
    assert any(o["method"] == "wire" and "沒有帳戶" in (o["reason"] or "") for o in data["ineligible_options"])
    for bank_id in ("yuanta", "esun"):
        client.post("/api/v1/accounts", json={"type": "deposit", "currency": "TWD", "balance": "1000000",
                                              "bank_code": bank_id, "bank_id": bank_id})
    data = client.get(f"/api/v1/obligations/{obligation_id}/options").json()["data"]
    providers = {o["provider"] for o in data["eligible_options"] if o["method"] == "wire"}
    assert providers == {"元大", "玉山"}  # 有官網牌告時不再列示範匯率
    yuanta = next(o for o in data["eligible_options"] if o["provider"] == "元大")
    assert yuanta["is_mock"] is False and yuanta["fee_breakdown"]["cable_fee_twd"] == "400"


def test_huanan_offer_rebased_on_huanan_board_and_existing_fx_summary(planned):
    """抓得到華南官網牌告時，華南優惠以華南牌告減碼計價；既有外幣的估值方式也一併回傳。"""
    from app.modules.funding.service import options
    from app.modules.huanan.quotes import OFFER
    from app.modules.optimizer import bank_rates
    hncb = ('[{"DATE":"2026-12-02","BUY_AMT_BOARD":"32.965","SELL_AMT_BOARD":"33.065","TIME":"15:34:30",'
            '"DESC_ENG":"USD","TYPE":""}]')
    _, obligation_id, users, _ = planned
    gen, session = _session_for(planned)
    bank_rates.refresh(session, fetch=lambda url, body=None: hncb if "hncb" in url else "[]", force=True)
    from app.modules.funding.models import FinancialAccount
    for row in session.query(FinancialAccount).filter(FinancialAccount.currency == "USD"):
        row.bank_id = "hncb"  # 既有美元在華南：從華南匯出才會用到
    session.commit()
    data = options(session, users[0], obligation_id, offers=[dict(OFFER)])
    gen.close()
    offer = next(o for o in data["eligible_options"] if o["offer_applied"])
    plain = next(o for o in data["eligible_options"] if o["provider"] == "華南")
    # 減碼 0.03 → 33.035；手續費五折
    assert Decimal(offer["fee_breakdown"]["converted_twd"]) < Decimal(plain["fee_breakdown"]["converted_twd"])
    assert Decimal(offer["fee_breakdown"]["converted_twd"]) == round(Decimal("11330") * Decimal("33.035"))
    assert data["existing_fx"]["basis"] == "replacement" and data["existing_fx"]["amount"] == "5000"
    assert "fixture" not in {o["provider"] for o in data["eligible_options"]}


def test_exchange_bank_for_c_follows_selection(planned):
    """C 用：外幣在哪家換。沒選 → 最便宜且有帳戶的電匯銀行；選了信用卡 → 不需事先換匯。"""
    from app.modules.funding.models import FinancialAccount
    from app.modules.funding.service import exchange_bank, select_option, options
    from app.modules.optimizer import bank_rates
    hncb = ('[{"DATE":"2026-12-02","BUY_AMT_BOARD":"32.965","SELL_AMT_BOARD":"33.065","TIME":"15:34:30",'
            '"DESC_ENG":"USD","TYPE":""}]')
    client, obligation_id, users, _ = planned
    gen, session = _session_for(planned)
    bank_rates.refresh(session, fetch=lambda url, body=None: hncb if "hncb" in url else "[]", force=True)
    for row in session.query(FinancialAccount).filter(FinancialAccount.currency == "USD"):
        row.bank_id = "hncb"
    session.commit()
    first = exchange_bank(session, users[0], obligation_id)
    assert first["needs_fx"] and first["bank_id"] == "hncb" and first["source"] == "cheapest"
    assert first["ask"] == "33.065" and first["markup_vs_mid"] == "0.05"   # 只有一家：中價 33.015
    client.post("/api/v1/accounts", json={"type": "credit_card", "bank_code": "C", "currency": "TWD",
                                          "balance": "0", "available_amount": "2000000"})
    session.expire_all()
    data = options(session, users[0], obligation_id, partner_offers=True)
    card = next((o for o in data["eligible_options"] if o["method"] == "card"), None)
    assert card is not None, [o["reason"] for o in data["ineligible_options"]]
    select_option(session, users[0], obligation_id, card["id"], data["revision"])
    chosen = exchange_bank(session, users[0], obligation_id)
    assert chosen["needs_fx"] is False and chosen["method"] == "card"
    response = client.get(f"/api/v1/obligations/{obligation_id}/exchange-bank")
    assert response.status_code == 200
    market = client.get("/api/v1/reference/market-rate?currency=USD").json()["data"]
    assert market["mid"] == "33.015" and market["best_ask"]["bank_id"] == "hncb"
    gen.close()


# --- 使用者確認已付款：扣餘額、改狀態 -----------------------------------------------

def test_mark_paid_wire_deducts_fx_and_twd(planned, monkeypatch):
    _clock(monkeypatch, 2026, 12, 1)
    client, obligation_id, _, _ = planned
    assert client.post(f"/api/v1/obligations/{obligation_id}/paid").status_code == 409   # 還沒選方案
    data, revision = _options(client, obligation_id)
    wire = next(o for o in data["eligible_options"] if o["method"] == "wire")
    client.put(f"/api/v1/obligations/{obligation_id}/selected-option",
               json={"option_id": wire["id"], "expected_revision": revision})

    paid = client.post(f"/api/v1/obligations/{obligation_id}/paid")
    assert paid.status_code == 200, paid.json()
    body = paid.json()["data"]
    by_currency = {d["currency"]: d["amount"] for d in body["deductions"]}
    assert by_currency["USD"] == wire["fee_breakdown"]["existing_fx_used"] == "5000"
    assert by_currency["TWD"] == wire["new_cash_twd"] and body["unfunded_twd"] is None

    summary = client.get("/api/v1/funding/summary").json()["data"]["balances_by_currency"]
    assert summary.get("USD", "0") in {"0", None}
    assert Decimal(summary["TWD"]) == Decimal("600000") - Decimal(wire["new_cash_twd"])
    from uuid import UUID
    from app.modules.documents.models import PaymentObligation
    gen = app.dependency_overrides[database_session]()
    assert next(gen).get(PaymentObligation, UUID(obligation_id)).status == "sent"
    gen.close()
    assert client.post(f"/api/v1/obligations/{obligation_id}/paid").status_code == 409   # 不重複扣


def test_mark_paid_card_uses_credit_line(planned, monkeypatch):
    _clock(monkeypatch, 2026, 12, 1)
    client, obligation_id, _, _ = planned
    client.post("/api/v1/accounts", json={"bank_code": "CARD", "type": "credit_card", "currency": "TWD",
                                          "balance": "0", "available_amount": "2000000"})
    data, revision = _options(client, obligation_id)
    card = next(o for o in data["eligible_options"] if o["method"] == "card")
    client.put(f"/api/v1/obligations/{obligation_id}/selected-option",
               json={"option_id": card["id"], "expected_revision": revision})
    body = client.post(f"/api/v1/obligations/{obligation_id}/paid").json()["data"]
    assert [d["currency"] for d in body["deductions"]] == ["TWD"] and body["deductions"][0]["credit"]
    summary = client.get("/api/v1/funding/summary").json()["data"]
    assert summary["balances_by_currency"] == {"TWD": "600000", "USD": "5000"}   # 存款不動
    assert Decimal(summary["credit_limits"][0]["available_amount"]) == \
        Decimal("2000000") - Decimal(card["new_cash_twd"])
