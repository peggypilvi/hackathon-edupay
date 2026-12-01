"""C｜F6 換匯策略與 F7 差異／LLM 防護的純函式測試（不需資料庫）。"""

from datetime import date
from decimal import Decimal

import pytest

from app.modules.agent.orchestrator import changed_fields, diff_summaries, next_action
from app.modules.agent.reasoner import (
    DeterministicReasoner, LLMReasoner, numbers_grounded, ordered_tools,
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

class FakeLLM(LLMReasoner):
    name = "fake"

    def __init__(self, replies):
        self.replies = list(replies)

    def _complete(self, prompt: str) -> str:
        return self.replies.pop(0)


def test_llm_tool_selection_cannot_drop_required_or_invent_tools():
    llm = FakeLLM(['{"tools": ["read_huanan_quote", "confirm_transaction", "rm_rf"]}'])
    tools = ordered_tools(llm.select_tools({"type": "fx_changed"}), "fx_changed")
    assert set(REQUIRED_TOOLS) <= set(tools) and "read_huanan_quote" in tools
    assert "confirm_transaction" not in tools and set(tools) <= set(TOOLS)
    assert not any("confirm" in name or "draft" in name for name in TOOLS)


def test_llm_explanation_with_invented_numbers_is_dropped():
    facts = {"changes": [{"old": "USD 16,330", "new": "USD 14,330"}]}
    assert numbers_grounded("學費由 USD 16,330 降為 USD 14,330。", facts)
    assert not numbers_grounded("下個月匯率會到 30.5，可省 5000 元。", facts)
    good = FakeLLM(['```json\n{"explanation": "學費降為 USD 14,330。"}\n```'])
    assert good.explain(facts) == "學費降為 USD 14,330。"
    assert FakeLLM(['{"explanation": "保證省下 9999 元"}']).explain(facts) is None


def test_deterministic_reasoner_selects_by_event_type():
    reasoner = DeterministicReasoner()
    assert "read_huanan_quote" in reasoner.select_tools({"type": "document_confirmed"})
    assert "read_huanan_quote" not in reasoner.select_tools({"type": "funding_changed"})
