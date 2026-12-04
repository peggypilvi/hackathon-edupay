"""C｜F6/F7 API 端到端：D session → A 文件確認 → B 帳戶 → C 重規劃與通知（SQLite + 合成資料）。

兩個驗收情境：文件補助（學費淨額 USD 16,330 → 14,330）與匯率變動（USD 32.0 → 31.7）。
另驗證去重、過期 revision、失敗重試、使用者隔離。
"""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, database_session
from app.main import app
from app.modules.agent import orchestrator
from app.modules.documents.service import get_pending_document_events


@pytest.fixture
def env(monkeypatch):
    # A 確認文件後會自動重規劃（DECISIONS「A→C 文件確認後重規劃」）；這裡關掉，讓測試自己驅動 replan
    from app.modules.documents import router as documents_router
    monkeypatch.setattr(documents_router, "replan_after_document_confirmed",
                        lambda *_args: {"status": "skipped", "reason": "DISABLED_IN_TEST"})
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def database():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[database_session] = database
    try:
        with TestClient(app) as first, TestClient(app) as second:
            for client in (first, second):
                assert client.get("/api/v1/session").status_code == 200
            yield first, second, engine
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def _confirm(client, form) -> dict:
    imported = client.post("/api/v1/documents/import", data={"manual": json.dumps(form)})
    assert imported.status_code == 200, imported.text
    draft = imported.json()["data"]
    body = {"expected_revision": imported.json()["revision"],
            **{k: draft[k] for k in ("proposed_obligations", "deductions", "incomes", "excluded", "evidence")}}
    for item in body["deductions"]:
        item["effective_status"] = "confirmed"
    confirmed = client.post(f"/api/v1/documents/{draft['extraction_id']}/confirm", json=body)
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def _seed(client) -> tuple[str, dict]:
    for account in ({"bank_code": "DEMO_A", "type": "deposit", "currency": "TWD", "balance": "500000"},
                    {"bank_code": "DEMO_B", "type": "fx_deposit", "currency": "USD", "balance": "5000"}):
        assert client.post("/api/v1/accounts", json=account).status_code == 201
    tuition, housing = str(uuid4()), str(uuid4())
    confirmed = _confirm(client, {
        "proposed_obligations": [
            {"id": tuition, "name": "學費", "payee": "虛構大學", "currency": "USD", "gross_amount": "16830",
             "due_date": "2027-07-15", "allowed_methods": ["wire"]},
            {"id": housing, "name": "住宿", "payee": "虛構宿舍", "currency": "USD", "gross_amount": "4000",
             "due_date": "2027-08-15", "allowed_methods": ["wire"]},
        ],
        "deductions": [{"id": str(uuid4()), "obligation_id": tuition, "amount": "500", "currency": "USD",
                        "effective_status": "confirmed"}],
    })
    tuition_id = next(o["id"] for o in confirmed["data"]["obligations"] if o["name"] == "學費")
    return tuition_id, confirmed


def _replan(client, event_id, kind, revision, **extra):
    return client.post("/api/v1/agent/replan", json={"event_id": event_id, "type": kind,
                                                     "expected_revision": revision, **extra})


def test_requires_session():
    with TestClient(app) as client:
        for path in ("/api/v1/fx/rates", "/api/v1/fx/plans", "/api/v1/notifications"):
            assert client.get(path).status_code == 401


def test_document_award_and_fx_change_end_to_end(env):
    client, other, _ = env
    tuition_id, first = _seed(client)

    # 第一份文件：建立計畫
    run1 = _replan(client, first["data"]["event_id"], "document_confirmed", first["revision"])
    assert run1.status_code == 200, run1.text
    data = run1.json()["data"]
    assert data["status"] == "completed" and data["deduplicated"] is False
    [plan] = data["plans"]
    assert plan["currency"] == "USD" and plan["required_amount"] == "15330"  # 16330 − 5000 + 4000
    assert {"read_payment_obligations", "read_funding_allocation", "build_fx_plan",
            "check_cashflow", "read_huanan_quote"} <= {t["name"] for t in data["tool_calls"]}
    assert data["notifications"][0]["old_summary"] == "尚無先前的換匯計畫"
    assert data["funding_check"]["feasible"] is True

    # 同一事件重送：去重，不重算
    again = _replan(client, first["data"]["event_id"], "document_confirmed", first["revision"])
    assert again.json()["data"]["run_id"] == data["run_id"] and again.json()["data"]["deduplicated"]

    # 第二份文件：新補助 USD 2,000
    award = _confirm(client, {"proposed_obligations": [], "deductions": [{
        "id": str(uuid4()), "obligation_id": tuition_id, "amount": "2000", "currency": "USD",
        "effective_status": "confirmed"}]})
    stale = _replan(client, award["data"]["event_id"], "document_confirmed", award["revision"] - 1)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"
    run2 = _replan(client, award["data"]["event_id"], "document_confirmed", award["revision"]).json()["data"]
    assert run2["changed_fields"] == ["net_amount", "fx_plan"]
    assert run2["plans"][0]["required_amount"] == "13330"
    note = run2["notifications"][0]
    assert note["type"] == "document_confirmed"
    assert "學費淨額 USD 16,330" in note["old_summary"] and "學費淨額 USD 14,330" in note["new_summary"]
    assert "待換外幣 USD 15,330" in note["old_summary"] and "待換外幣 USD 13,330" in note["new_summary"]
    assert note["action"].startswith("下一步") and "不會自動下單" in note["action"]
    assert client.post("/api/v1/agent/replan/pending", json={}).json()["data"] == []

    # 匯率事件：只影響這位使用者
    event = client.post("/api/v1/demo/fx-event", json={"currency": "USD", "ask": "31.7"})
    assert event.status_code == 201
    ev = event.json()["data"]
    assert ev["rate"]["ask"] == "31.7" and ev["rate"]["source"] == "demo_event" and ev["rate"]["is_mock"]
    assert client.get("/api/v1/fx/rates?currency=USD").json()["data"][0]["ask"] == "31.7"
    assert other.get("/api/v1/fx/rates?currency=USD").json()["data"][0]["ask"] == "32.0"
    run3 = _replan(client, ev["event_id"], "fx_changed", ev["revision"]).json()["data"]
    assert "rate" in run3["changed_fields"] and run3["plans"][0]["required_amount"] == "13330"
    fx_note = run3["notifications"][0]
    assert "USD/TWD 賣出價 32.0" in fx_note["old_summary"] and "31.7" in fx_note["new_summary"]
    assert "32.0" in fx_note["explanation"] and "不是預測" in fx_note["explanation"]
    assert any(c["label"].startswith("以目前報價估算") for c in fx_note["changes"])

    # 計畫與通知查詢
    stored = client.get("/api/v1/fx/plans").json()["data"]
    assert stored[0]["stored"] is True and stored[0]["required_amount"] == "13330"
    preview = client.get("/api/v1/fx/plans?risk_profile=aggressive").json()["data"]
    assert preview[0]["stored"] is False and preview[0]["risk_profile"] == "aggressive"
    notes = client.get("/api/v1/notifications").json()["data"]
    assert [n["type"] for n in notes][:1] == ["fx_changed"] and len(notes) >= 3
    read = client.post(f"/api/v1/notifications/{notes[0]['id']}/read").json()["data"]
    assert read["read_at"] is not None
    runs = client.get("/api/v1/agent/runs").json()["data"]
    assert {r["status"] for r in runs} == {"completed"} and len(runs) == 3
    history = client.get("/api/v1/fx/history?currency=USD&days=30").json()["data"]
    assert len(history["points"]) == 30 and history["is_mock"] and history["range"]["available"]

    # 使用者隔離：別人看不到、也不能用別人的事件
    assert other.get("/api/v1/notifications").json()["data"] == []
    assert other.post(f"/api/v1/notifications/{notes[0]['id']}/read").status_code == 404
    assert _replan(other, ev["event_id"], "fx_changed", 1).status_code == 404
    assert other.get("/api/v1/fx/plans").json()["data"] == []


def test_failed_run_is_recorded_and_retryable(env, monkeypatch):
    client, _, engine = env
    _, first = _seed(client)
    event_id = first["data"]["event_id"]

    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(orchestrator.fx_service, "compute_plans", boom)
    failed = _replan(client, event_id, "document_confirmed", first["revision"])
    assert failed.status_code == 503 and failed.json()["error"]["code"] == "AGENT_RUN_FAILED"
    [run] = client.get("/api/v1/agent/runs").json()["data"]
    assert run["status"] == "failed" and run["error_code"] == "RuntimeError"
    with Session(engine) as session:
        from uuid import UUID
        user_id = UUID(str(session.execute(__import__("sqlalchemy").text(
            "select user_id from agent_runs")).scalar()))
        assert [e["event_id"] for e in get_pending_document_events(user_id, session)] == [event_id]

    monkeypatch.undo()
    retried = client.post("/api/v1/agent/replan/pending", json={"risk_profile": "conservative"})
    assert retried.json()["data"][0]["status"] == "completed"
    [run] = client.get("/api/v1/agent/runs").json()["data"]
    assert run["status"] == "completed" and run["attempts"] == 2
    assert client.get("/api/v1/fx/plans").json()["data"][0]["risk_profile"] == "conservative"


def test_invalid_requests(env):
    client, _, _ = env
    assert client.post("/api/v1/demo/fx-event", json={"currency": "USD", "ask": 31.7}).status_code == 422
    assert client.post("/api/v1/demo/fx-event", json={"currency": "USD", "ask": "-1"}).status_code == 422
    assert client.post("/api/v1/demo/fx-event", json={"currency": "JPY", "ask": "0.2"}).status_code == 422
    assert _replan(client, "x", "something_else", 1).status_code == 422
    assert _replan(client, str(uuid4()), "document_confirmed", 1).status_code == 404
    assert _replan(client, "not-a-uuid", "fx_changed", 1).status_code == 404
    assert client.get("/api/v1/fx/rates?currency=US").status_code == 422
    # 沒有款項時：計畫為空，手動重規劃仍會成功並說明
    assert client.get("/api/v1/fx/plans").json()["data"] == []
    empty = _replan(client, "manual-1", "manual_refresh", 1).json()["data"]
    assert empty["plans"] == [] and "既有外幣已足夠" in empty["notifications"][0]["action"]


def test_twd_shortfall_is_warned_not_hidden(env):
    client, _, _ = env
    assert client.post("/api/v1/accounts", json={"bank_code": "DEMO_A", "type": "deposit",
                                                 "currency": "TWD", "balance": "100000"}).status_code == 201
    tuition = str(uuid4())
    confirmed = _confirm(client, {"proposed_obligations": [{
        "id": tuition, "name": "學費", "payee": "虛構大學", "currency": "USD", "gross_amount": "16830",
        "due_date": "2027-07-15", "allowed_methods": ["wire"]}]})
    data = _replan(client, confirmed["data"]["event_id"], "document_confirmed",
                   confirmed["revision"]).json()["data"]
    assert data["funding_check"]["feasible"] is False and data["funding_check"]["gaps"]
    [plan] = data["plans"]
    assert plan["required_amount"] == "16830"
    assert "FUNDING_GAP" in {w["code"] for w in plan["warnings"]}
    types = [n["type"] for n in data["notifications"]]
    assert types[:2] == ["document_confirmed", "funding_gap"]
    assert "台幣可能不足" in data["notifications"][0]["action"]


def _gateway_with(replies):
    from app.integrations.bedrock.client import BedrockGateway
    from app.integrations.bedrock.schemas import BedrockResponse
    queue = list(replies)

    class Scripted:
        def invoke(self, request):
            return BedrockResponse(queue.pop(0), "mock")

    return BedrockGateway(Scripted(), max_retries=0)


def _reply(tools=None, text=""):
    content = [{"toolUse": {"toolUseId": f"t{i}", "name": n, "input": {}}} for i, n in enumerate(tools or [])] \
        or [{"text": text}]
    return {"output": {"message": {"role": "assistant", "content": content}},
            "stopReason": "tool_use" if tools else "end_turn", "usage": {}}


def test_gateway_agent_explanation_is_grounded(env, monkeypatch):
    from app.modules.agent.reasoner import GatewayReasoner
    client, _, _ = env
    _, first = _seed(client)
    gateway = _gateway_with([
        _reply(["read_payment_obligations", "build_fx_plan", "compare_with_previous_plan"]),
        _reply(text="已建立第一份換匯計畫，待換外幣 USD 15,330。"),
    ])
    monkeypatch.setattr(orchestrator, "configured_reasoner", lambda: GatewayReasoner(gateway))
    data = _replan(client, first["data"]["event_id"], "document_confirmed", first["revision"]).json()["data"]
    assert data["reasoner"] == "gateway-mock"
    assert data["explanation"] == "（模擬 AI 說明）已建立第一份換匯計畫，待換外幣 USD 15,330。"
    names = [t["name"] for t in data["tool_calls"]]
    assert names[:3] == ["read_payment_obligations", "build_fx_plan", "compare_with_previous_plan"]
    assert {"read_funding_allocation", "check_cashflow"} <= set(names)  # 必要工具仍補跑
    assert data["plans"][0]["required_amount"] == "15330"


def test_gateway_agent_invented_numbers_or_failure_fall_back(env, monkeypatch):
    from app.integrations.bedrock.schemas import BedrockGatewayError
    from app.modules.agent.reasoner import GatewayReasoner
    client, _, _ = env
    _, first = _seed(client)
    gateway = _gateway_with([_reply(text="下個月匯率會到 30.1，保證省 8888 元。")])
    monkeypatch.setattr(orchestrator, "configured_reasoner", lambda: GatewayReasoner(gateway))
    data = _replan(client, first["data"]["event_id"], "document_confirmed", first["revision"]).json()["data"]
    assert "8888" not in data["explanation"] and "已改用模板" in data["reasoner"]

    class Broken:
        def invoke(self, request, timeout=30):
            raise BedrockGatewayError("AWS mode requires approved synthetic text; uploads are disabled.")

    monkeypatch.setattr(orchestrator, "configured_reasoner", lambda: GatewayReasoner(Broken()))
    data = _replan(client, "manual-1", "manual_refresh", first["revision"]).json()["data"]
    assert data["status"] == "completed" and data["reasoner"] == "bedrock→deterministic"
    assert data["explanation"].startswith("AI 說明暫時無法產生。")


def _text(payload) -> dict:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return {"output": {"message": {"role": "assistant", "content": [{"text": text}]}},
            "stopReason": "end_turn", "usage": {}}


def _aws_agent(monkeypatch, replies):
    from app.integrations.bedrock import client as bedrock_client
    from app.integrations.bedrock.schemas import BedrockResponse

    requests, queue = [], list(replies)

    class ScriptedGateway:
        def invoke(self, request, *, timeout):
            requests.append(request)
            return BedrockResponse(_text(queue.pop(0)), "aws")

    monkeypatch.setenv("BEDROCK_MODE", "aws")
    monkeypatch.setenv("C_AGENT_LLM", "enabled")
    monkeypatch.setattr(bedrock_client, "get_bedrock_gateway", ScriptedGateway)
    return requests


def test_aws_text_tool_loop_calls_tools_and_grounds_explanation(env, monkeypatch):
    requests = _aws_agent(monkeypatch, [
        "```json\n" + json.dumps({"call": ["read_payment_obligations", "build_fx_plan",
                                            "confirm_huanan_draft"]}) + "\n```",
        {"explanation": "已建立第一份換匯計畫，待換外幣 USD 15330。系統不會自動下單。"},
    ])
    client, _, _ = env
    _, first = _seed(client)
    data = _replan(client, first["data"]["event_id"], "document_confirmed", first["revision"]).json()["data"]
    assert data["reasoner"] == "bedrock"
    assert data["explanation"] == "已建立第一份換匯計畫，待換外幣 USD 15330。系統不會自動下單。"
    names = [t["name"] for t in data["tool_calls"]]
    assert names[:2] == ["read_payment_obligations", "build_fx_plan"]
    assert "confirm_huanan_draft" not in names and {"check_cashflow", "read_funding_allocation"} <= set(names)
    assert len(requests) == 2 and all(r.synthetic and r.tool_config is None for r in requests)
    assert all(set(b) == {"text"} for r in requests for m in r.messages for b in m["content"])
    tool_turn = requests[1].messages[-1]["content"][0]["text"]
    assert "[read_payment_obligations]" in tool_turn and "unknown tool" in tool_turn
    assert data["plans"][0]["required_amount"] == "15330"


@pytest.mark.parametrize("replies", [
    [{"explanation": "下個月匯率會到 30.1，保證省 8888 元。"}],
    ["這不是 JSON"],
    [{"call": ["read_exchange_rates"]}, {"call": ["compute_fx_range"]}, {"call": ["build_fx_plan"]}],
])
def test_aws_text_tool_loop_falls_back(env, monkeypatch, replies):
    requests = _aws_agent(monkeypatch, replies)
    client, _, _ = env
    _, first = _seed(client)
    data = _replan(client, first["data"]["event_id"], "document_confirmed", first["revision"]).json()["data"]
    assert data["status"] == "completed" and "8888" not in data["explanation"]
    assert len(requests) == len(replies) <= 3
    if "explanation" in replies[0]:
        assert "已改用模板" in data["reasoner"]
    else:
        assert data["explanation"].startswith("AI 說明暫時無法產生。")
    assert data["plans"][0]["required_amount"] == "15330"


HNCB_BOARD = ('[{"DATE":"2026-12-02","BUY_AMT_BOARD":"32.965","SELL_AMT_BOARD":"33.065","TIME":"15:34:30",'
              '"DESC_ENG":"USD","TYPE":""}]')


def _seed_board(engine) -> None:
    """模擬抓到華南官網牌告，並把使用者的帳戶放在華南（B 只在有帳戶的銀行排電匯）。"""
    from app.modules.funding.models import FinancialAccount
    from app.modules.optimizer import bank_rates
    with Session(engine) as session:
        bank_rates.refresh(session, fetch=lambda url, body=None: HNCB_BOARD if "hncb" in url else "[]",
                           force=True)
        for row in session.query(FinancialAccount):
            row.bank_id = "hncb"
        session.commit()


def test_bank_board_is_the_base_and_batches_name_the_exchange_bank(env):
    client, other, engine = env
    _seed(client)
    _seed_board(engine)

    rate = client.get("/api/v1/fx/rates?currency=USD").json()["data"][0]
    assert rate["source"] == "bank_board_average" and rate["ask"] == "33.065" and rate["is_mock"] is False
    history = client.get("/api/v1/fx/history?currency=USD").json()["data"]
    assert history["points"][-1]["ask"] == "33.065" and history["is_mock"] is True
    assert history["range"]["current_ask"] == "33.065"

    revision = client.get("/api/v1/fx/rates").json()["revision"]
    run = _replan(client, str(uuid4()), "manual_refresh", revision, risk_profile="aggressive").json()["data"]
    [plan] = run["plans"]
    assert plan["rate"]["source"] == "bank_board_average"
    assert {s["bank_name"] for s in plan["steps"]} == {"華南"}
    assert {s["bank_source"] for s in plan["steps"]} == {"cheapest"}

    # 示範匯率事件仍覆蓋在牌告上；歷史序列維持對齊事件前的牌告平均
    ev = client.post("/api/v1/demo/fx-event", json={"currency": "USD", "ask": "32.5"}).json()["data"]
    assert ev["rate"]["bid"] == "32.4"  # 用牌告價差 0.1 推算
    history = client.get("/api/v1/fx/history?currency=USD").json()["data"]
    assert history["current"]["ask"] == "32.5" and history["points"][-1]["ask"] == "33.065"

    # A、B 自動送的事件不帶 risk_profile：沿用使用者上次選的「積極」
    edited = _replan(client, str(uuid4()), "obligation_edited", revision).json()["data"]
    assert edited["plans"][0]["risk_profile"] == "aggressive"


def test_automatic_events_without_changes_do_not_notify(env):
    client, _, _ = env
    _, first = _seed(client)
    revision = first["revision"]
    assert _replan(client, first["data"]["event_id"], "document_confirmed", revision).status_code == 200
    before = len(client.get("/api/v1/notifications").json()["data"])

    for kind in ("funding_changed", "selection_changed", "obligation_edited"):
        quiet = _replan(client, str(uuid4()), kind, revision)
        assert quiet.status_code == 200, quiet.text
        assert quiet.json()["data"]["changed_fields"] == [] and quiet.json()["data"]["notifications"] == []
    assert len(client.get("/api/v1/notifications").json()["data"]) == before

    manual = _replan(client, str(uuid4()), "manual_refresh", revision).json()["data"]
    assert manual["notifications"][0]["type"] == "manual_refresh"   # 使用者自己按的仍回報「無變化」
    assert manual["notifications"][0]["new_summary"] == "無變化"
