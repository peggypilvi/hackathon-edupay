"""C｜F6 換匯策略與 F7 差異／LLM 防護的純函式測試（不需資料庫）。"""

from datetime import date
from decimal import Decimal

import pytest

from app.modules.agent.orchestrator import changed_fields, diff_summaries, next_action
from app.integrations.bedrock.client import BedrockGateway
from app.integrations.bedrock.schemas import BedrockResponse
from app.modules.agent.reasoner import (
    MAX_ROUNDS, DeterministicReasoner, GatewayReasoner, configured_reasoner, numbers_grounded,
    planned_tools,
)
from app.modules.agent.tools import REQUIRED_TOOLS, TOOLS
from app.modules.fx.rates import get_history, get_rates
from app.modules.fx.strategy import (
    RISK_PROFILES, StrategyError, build_fx_plan, fx_steps_for_cashflow, safe_conversion_date,
    triggered_steps, volatility_range,
)

OBLIGATIONS = [
    {"id": "tuition", "name": "學費", "currency": "USD", "due_date": "2027-07-15",
     "latest_send_date": "2027-07-08"},
    {"id": "housing", "name": "住宿", "currency": "USD", "due_date": "2027-08-15",
     "latest_send_date": "2027-08-09"},
]
GAPS = [{"obligation_id": "tuition", "currency": "USD", "amount": "9330"},
        {"obligation_id": "housing", "currency": "USD", "amount": "4000"}]
RATE = {"currency": "USD", "bid": "31.8", "ask": "32.0", "provider": "fixture",
        "as_of": "2026-12-02T10:00:00+08:00", "is_mock": True}


def snapshot(**overrides):
    base = {"obligations": OBLIGATIONS, "gaps": GAPS, "rates": [RATE],
            "ranges": {"USD": volatility_range(get_history("USD")["points"], "32.0")},
            "today": "2026-12-02", "revision": 2}
    return base | overrides


def test_fixture_rates_are_labelled_mock_with_source_and_time():
    rates = get_rates(["USD"])
    assert rates == [{**RATE, "source": "fixture"}]
    assert get_rates(["XYZ"]) == []  # 沒有來源時不捏造


def test_volatility_range_contains_current_and_is_not_a_prediction():
    rng = volatility_range(get_history("USD")["points"], "32.0")
    assert rng["available"] and rng["window_days"] == 60
    assert Decimal(rng["low"]) <= Decimal("32.0") <= Decimal(rng["high"])
    assert Decimal(rng["min"]) <= Decimal(rng["p10"]) <= Decimal(rng["p25"]) <= Decimal(rng["p90"])
    assert "不是匯率預測" in rng["disclaimer"]


def test_volatility_range_without_history_falls_back_to_current_quote():
    rng = volatility_range([], "32.0")
    assert rng["available"] is False and rng["low"] == rng["high"] == "32"


def test_safe_conversion_date_matches_contract_example():
    assert safe_conversion_date("2027-07-08") == date(2027, 7, 7)
    assert safe_conversion_date("2027-08-09") == date(2027, 8, 6)  # 週一往前跳過週末


@pytest.mark.parametrize("profile", list(RISK_PROFILES))
def test_steps_sum_to_gap_and_finish_before_safe_date(profile):
    [plan] = build_fx_plan(snapshot(), profile)
    assert plan["required_amount"] == "13330" and plan["risk_profile"] == profile
    for oid, gap, safe in (("tuition", "9330", "2027-07-07"), ("housing", "4000", "2027-08-06")):
        steps = [s for s in plan["steps"] if s["obligation_id"] == oid]
        assert sum(Decimal(s["amount"]) for s in steps) == Decimal(gap)
        assert all("2026-12-02" <= s["date"] <= safe for s in steps)
        assert all(date.fromisoformat(s["date"]).weekday() < 5 for s in steps)
    assert plan["steps"] == sorted(plan["steps"], key=lambda s: (s["date"], s["obligation_id"]))
    assert plan["warnings"] == []


def test_profiles_differ_only_in_timing():
    conservative = build_fx_plan(snapshot(), "conservative")[0]["steps"]
    balanced = build_fx_plan(snapshot(), "balanced")[0]["steps"]
    aggressive = build_fx_plan(snapshot(), "aggressive")[0]["steps"]
    first = lambda steps: next(s for s in steps if s["obligation_id"] == "tuition")  # noqa: E731
    assert first(conservative)["date"] == "2026-12-02" and first(conservative)["amount"] == "5598"
    assert balanced[-1]["date"] == "2027-08-06"  # 平衡的最後一批落在安全日
    assert first(aggressive)["date"] > "2026-12-02"
    assert all(s["trigger_ask"] is None for s in conservative + balanced)
    tuition = [s for s in aggressive if s["obligation_id"] == "tuition"]
    assert tuition[-1]["trigger_ask"] is None and tuition[0]["trigger_ask"] is not None


def test_twd_estimates_use_range_bounds():
    [plan] = build_fx_plan(snapshot(), "balanced")
    assert Decimal(plan["twd_estimate_low"]) <= Decimal(plan["twd_estimate_high"])
    assert all(s["twd_low"] and s["twd_high"] for s in plan["steps"])


def test_deadline_passed_is_flagged_not_hidden():
    [plan] = build_fx_plan(snapshot(today="2027-07-12"), "balanced")
    tuition = [s for s in plan["steps"] if s["obligation_id"] == "tuition"]
    assert len(tuition) == 1 and tuition[0]["urgent"] and tuition[0]["amount"] == "9330"
    assert [w["code"] for w in plan["warnings"]] == ["DEADLINE_AT_RISK"]


def test_short_window_merges_steps_on_same_day():
    [plan] = build_fx_plan(snapshot(today="2027-07-06"), "aggressive")
    tuition = [s for s in plan["steps"] if s["obligation_id"] == "tuition"]
    assert len({s["date"] for s in tuition}) == len(tuition)
    assert sum(Decimal(s["amount"]) for s in tuition) == Decimal("9330")


def test_missing_rate_is_warned_and_no_twd_estimate():
    [plan] = build_fx_plan(snapshot(rates=[], ranges={}), "balanced")
    assert [w["code"] for w in plan["warnings"]] == ["NO_RATE"]
    assert plan["twd_estimate_high"] is None


def test_no_gap_means_no_plan_and_twd_gaps_are_ignored():
    assert build_fx_plan(snapshot(gaps=[{"obligation_id": "x", "currency": "TWD", "amount": "9"}])) == []
    assert build_fx_plan(snapshot(gaps=[])) == []


def test_unknown_profile_is_rejected():
    with pytest.raises(StrategyError):
        build_fx_plan(snapshot(), "yolo")


def test_selected_option_send_date_overrides_obligation():
    [plan] = build_fx_plan(snapshot(send_dates={"tuition": "2027-06-01"}), "balanced")
    tuition = [s for s in plan["steps"] if s["obligation_id"] == "tuition"]
    assert tuition[-1]["date"] == "2027-05-31"


def test_trigger_and_cashflow_step_format():
    plans = build_fx_plan(snapshot(), "aggressive")
    trigger = Decimal(plans[0]["steps"][0]["trigger_ask"])
    assert triggered_steps(plans, [{"currency": "USD", "ask": str(trigger + 1)}]) == []
    assert triggered_steps(plans, [{"currency": "USD", "ask": str(trigger)}])
    steps = fx_steps_for_cashflow(plans)
    assert {s["currency"] for s in steps} == {"USD"}
    assert sum(Decimal(s["amount"]) for s in steps) == Decimal("13330")


# ------------------------------------------------------------------ F7 差異與通知

OLD = {"obligations": {"t": {"name": "學費", "currency": "USD", "net_amount": "16330", "gap": "11330"}},
       "required": {"USD": "11330"}, "asks": {"USD": "32.0"}, "funding_gaps": [],
       "risk_profile": "balanced"}


def test_diff_reports_old_and_new_values():
    new = {**OLD, "obligations": {"t": {**OLD["obligations"]["t"], "net_amount": "14330"}},
           "required": {"USD": "9330"}}
    changes = diff_summaries(OLD, new)
    assert {"field": "net_amount", "label": "學費淨額", "old": "USD 16,330", "new": "USD 14,330"} in changes
    assert {"field": "fx_plan", "label": "待換外幣", "old": "USD 11,330", "new": "USD 9,330"} in changes
    assert changed_fields(changes) == ["net_amount", "fx_plan"]


def test_diff_rate_change_and_first_run():
    assert changed_fields(diff_summaries(OLD, {**OLD, "asks": {"USD": "31.7"}})) == ["rate"]
    assert diff_summaries(OLD, OLD) == []
    first = diff_summaries(None, OLD)
    assert [c["field"] for c in first] == ["fx_plan"] and first[0]["old"] is None


def test_next_action_prioritises_warnings():
    plans = build_fx_plan(snapshot(), "balanced")
    assert next_action(plans, {"feasible": True}).startswith("下一步：2026-12-02")
    assert "台幣可能不足" in next_action(plans, {"feasible": False})
    assert "既有外幣已足夠" in next_action([], {"feasible": True})


# ------------------------------------------------------------------ LLM 防護

def _converse_reply(tool_names=None, text=""):
    content = [{"toolUse": {"toolUseId": f"t{i}", "name": n, "input": {}}} for i, n in enumerate(tool_names or [])]
    if not content:
        content = [{"text": text}]
    return {"output": {"message": {"role": "assistant", "content": content}},
            "stopReason": "tool_use" if tool_names else "end_turn",
            "usage": {"inputTokens": 0, "outputTokens": 0}}


class ScriptedProvider:
    """依序回傳預先寫好的 Converse 回應（mode=mock），並記錄收到的請求。"""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def invoke(self, request):
        self.calls.append(request)
        return BedrockResponse(self.replies.pop(0), "mock")


def _scripted_gateway(replies):
    """D 的共用 Gateway，換上腳本 provider。"""
    provider = ScriptedProvider(replies)
    gateway = BedrockGateway(provider, max_retries=0)
    gateway.calls = provider.calls
    return gateway


def test_gateway_loop_runs_requested_tools_and_rejects_unknown(monkeypatch):
    gateway = _scripted_gateway([
        _converse_reply(["read_payment_obligations", "confirm_transaction"]),
        _converse_reply(text="學費淨額降為 USD 14,330。"),
    ])
    calls = []
    result = GatewayReasoner(gateway).run({"type": "document_confirmed"},
                                          lambda name: calls.append(name) or {"ok": True})
    assert calls == ["read_payment_obligations"]  # 交易類工具不存在，不會被執行
    assert result.explanation == "學費淨額降為 USD 14,330。"
    assert result.rounds == 2 and result.is_mock and result.reasoner == "gateway-mock"
    second = gateway.calls[1].messages[-1]["content"]
    assert second[1]["toolResult"]["status"] == "error"
    assert second[0]["toolResult"]["content"][0]["json"] == {"ok": True}
    assert gateway.calls[0].inference_config["maxTokens"] == 512
    assert gateway.calls[0].synthetic is False  # 不自行標成已核准合成資料


def test_gateway_loop_stops_after_three_rounds():
    gateway = _scripted_gateway([_converse_reply(["read_exchange_rates"])] * 5)
    result = GatewayReasoner(gateway).run({"type": "fx_changed"}, lambda name: {"r": 1})
    assert result.explanation is None and result.rounds == MAX_ROUNDS
    assert len(gateway.calls) == MAX_ROUNDS


def test_no_transaction_tools_and_required_tools_always_planned():
    assert not any("confirm" in n or "draft" in n or "transfer" in n for n in TOOLS)
    for event_type in ("document_confirmed", "fx_changed", "funding_changed", "manual_refresh", "x"):
        assert set(REQUIRED_TOOLS) <= set(planned_tools(event_type))
    assert "read_huanan_quote" not in planned_tools("funding_changed")


def test_explanation_with_invented_numbers_is_not_grounded():
    facts = {"changes": [{"old": "USD 16,330", "new": "USD 14,330"}]}
    assert numbers_grounded("學費由 USD 16,330 降為 USD 14,330。", facts)
    assert not numbers_grounded("下個月匯率會到 30.5，可省 5000 元。", facts)


def test_gateway_loop_respects_time_budget(monkeypatch):
    from app.modules.agent import reasoner
    monkeypatch.setattr(reasoner, "TIME_BUDGET_SECONDS", 0.5)
    gateway = _scripted_gateway([])
    result = GatewayReasoner(gateway).run({"type": "fx_changed"}, lambda name: {})
    assert result.explanation is None and gateway.calls == []


def test_llm_is_off_unless_explicitly_enabled_in_aws_mode(monkeypatch):
    monkeypatch.delenv("C_AGENT_LLM", raising=False)
    monkeypatch.setenv("BEDROCK_MODE", "aws")
    assert isinstance(configured_reasoner(), DeterministicReasoner)
    monkeypatch.setenv("C_AGENT_LLM", "enabled")
    monkeypatch.setenv("BEDROCK_MODE", "mock")
    assert isinstance(configured_reasoner(), DeterministicReasoner)
    calls = []
    DeterministicReasoner().run({"type": "funding_changed"}, calls.append)
    assert calls == planned_tools("funding_changed")


# ------------------------------------------------------------------ 換匯分工（DECISIONS：C 決定何時換、B 決定在哪家換）

def test_card_paid_obligation_gets_no_batches_and_bank_is_labelled():
    banks = {"tuition": {"needs_fx": False, "method": "card", "reason": "刷卡以清算日匯率計價"},
             "housing": {"needs_fx": True, "bank_id": "hncb", "bank_name": "華南", "source": "selected",
                         "adjust": "0.05"}}
    [plan] = build_fx_plan(snapshot(exchange_banks=banks), "balanced")
    assert plan["required_amount"] == "4000"
    assert {s["obligation_id"] for s in plan["steps"]} == {"housing"}
    assert all(s["bank_name"] == "華南" and s["bank_source"] == "selected" for s in plan["steps"])
    assert any(w["code"] == "NO_FX_NEEDED" and w["obligation_id"] == "tuition" for w in plan["warnings"])
    [plain] = build_fx_plan(snapshot(gaps=[GAPS[1]]), "balanced")
    # 華南賣出價比基準高 0.05：每一批的台幣估算都多 amount × 0.05
    for with_bank, without in zip(plan["steps"], plain["steps"]):
        extra = Decimal(with_bank["amount"]) * Decimal("0.05")
        assert abs(Decimal(with_bank["twd_high"]) - Decimal(without["twd_high"]) - extra) <= 1
        assert without["bank_name"] is None


def test_history_is_anchored_to_bank_board_and_stays_mock():
    raw = get_history("USD", 30)
    anchored = get_history("USD", 30, anchor_ask="33.065")
    assert anchored["points"][-1]["ask"] == "33.065" and anchored["is_mock"] is True
    assert "平移" in anchored["note"] and "不是真實" in anchored["note"]
    offset = Decimal("33.065") - Decimal(raw["points"][-1]["ask"])
    assert all(Decimal(a["ask"]) - Decimal(r["ask"]) == offset for a, r in zip(anchored["points"], raw["points"]))


def test_history_anchor_rules():
    from app.modules.fx.rates import history_anchor
    board = {"currency": "USD", "ask": "33.1", "source": "bank_board_average"}
    assert history_anchor(board) == "33.1"
    assert history_anchor(RATE | {"source": "fixture"}) is None
    event = {"ask": "31.7", "source": "demo_event", "base_ask": "33.1", "base_source": "bank_board_average"}
    assert history_anchor(event) == "33.1"   # 示範事件仍以事件前的牌告平均為準，事件價才看得出偏離
    assert history_anchor(event | {"base_source": "fixture"}) is None


def test_diff_reports_exchange_bank_change():
    old = {**OLD, "exchange_banks": {"t": "華南"}}
    new = {**OLD, "exchange_banks": {"t": "不需事先換匯"}}
    assert {"field": "fx_plan", "label": "學費換匯銀行", "old": "華南", "new": "不需事先換匯"} \
        in diff_summaries(old, new)
