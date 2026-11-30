"""B 計算引擎（F3 資金分配、F4 現金流、F5 付款比較）單元測試。

以 fixtures/demo.json 為輸入，對應 docs/ACCEPTANCE.md 的 B 與整合驗收。
"""

import copy
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.funding import allocate_funds, calculate_cashflow, summarize_funding
from app.modules.funding.money import dec, latest_send_date, net_amount
from app.modules.optimizer import compare_options

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "fixtures/demo.json").read_text(encoding="utf-8"))
TODAY = date(2026, 12, 2)


@pytest.fixture
def demo():
    return copy.deepcopy(FIXTURE)


def by_id(items, key):
    return next(i for i in items if i["id"] == key)


# ---------- 共用規則 ----------

def test_float_amounts_are_rejected():
    with pytest.raises(TypeError):
        dec(1.5)


def test_latest_send_date_skips_weekends():
    # 2027-07-15 是週四，往前 5 個營業日 = 2027-07-08（週四）
    assert latest_send_date("2027-07-15") == date(2027, 7, 8)
    # 2027-01-18 是週一，往前 1 個營業日 = 2027-01-15（週五）
    assert latest_send_date("2027-01-18", 1) == date(2027, 1, 15)


def test_each_deduction_counts_once_and_only_when_confirmed(demo):
    tuition = by_id(demo["obligations"], "tuition")
    deductions = demo["deductions"] + demo["deductions"]  # 同一筆重傳
    assert net_amount(tuition, deductions) == Decimal("16330")
    pending = {**demo["new_document_event"]["deduction"], "effective_status": "pending"}
    assert net_amount(tuition, demo["deductions"] + [pending]) == Decimal("16330")
    award = demo["new_document_event"]["deduction"]
    assert net_amount(tuition, demo["deductions"] + [award]) == Decimal("14330")


# ---------- F3 資金分配 ----------

def test_allocation_matches_contract_mock(demo):
    result = allocate_funds(demo["obligations"], demo["accounts"], demo["rates"],
                            deductions=demo["deductions"])
    assert result.to_dict() == {
        "allocations": [{"obligation_id": "tuition", "account_id": "a2", "currency": "USD",
                         "amount": "5000", "plan_revision": 1}],
        "gaps": [{"obligation_id": "tuition", "currency": "USD", "amount": "11330"},
                 {"obligation_id": "housing", "currency": "USD", "amount": "4000"}],
    }


def test_award_reduces_tuition_gap_to_9330_and_usd_not_reused(demo):
    deductions = demo["deductions"] + [demo["new_document_event"]["deduction"]]
    result = allocate_funds(demo["obligations"], demo["accounts"], deductions=deductions)
    assert result.gap_for("tuition") == Decimal("9330")
    assert result.gap_for("housing") == Decimal("4000")
    used = sum(a.amount for a in result.allocations if a.account_id == "a2")
    assert used == Decimal("5000")


def test_without_usd_account_gap_is_full_net(demo):
    result = allocate_funds(demo["obligations"], demo["accounts"],
                            deductions=demo["deductions"], selected_account_ids=["a1"])
    assert result.gap_for("tuition") == Decimal("16330")


def test_usd_split_across_obligations_never_exceeds_balance(demo):
    accounts = [*demo["accounts"],
                {"id": "a3", "type": "deposit", "currency": "USD", "balance": "18000",
                 "available_amount": "18000"}]
    result = allocate_funds(demo["obligations"], accounts, deductions=demo["deductions"])
    assert result.gaps == ()
    per_account = {}
    for a in result.allocations:
        per_account[a.account_id] = per_account.get(a.account_id, Decimal(0)) + a.amount
    # 學費先由較大的 a3 付 16,330；住宿再從剩餘較多的 a2 付 4,000
    assert per_account == {"a3": Decimal("16330"), "a2": Decimal("4000")}
    assert per_account["a3"] <= Decimal("18000") and per_account["a2"] <= Decimal("5000")


def test_revoked_connection_and_credit_card_are_not_assets(demo):
    accounts = [{**by_id(demo["accounts"], "a2"), "connection_id": "c1"},
                by_id(demo["accounts"], "a1"),
                {"id": "card1", "type": "credit_card", "currency": "TWD",
                 "balance": "0", "available_amount": "300000"}]
    connections = [{"id": "c1", "status": "revoked"}]
    result = allocate_funds(demo["obligations"], accounts, deductions=demo["deductions"],
                            connections=connections)
    assert result.allocations == ()
    summary = summarize_funding(accounts, connections)
    assert summary["balances_by_currency"] == {"TWD": "500000"}
    assert summary["credit_limits"] == [{"account_id": "card1", "currency": "TWD",
                                         "available_amount": "300000"}]


# ---------- F5 付款比較 ----------

def card_account(limit="2000000", fee="0.015", reward="0.01"):
    return {"id": "card1", "bank_code": "CARD_X", "type": "credit_card", "currency": "TWD",
            "balance": "0", "available_amount": limit, "card_fee_rate": fee,
            "card_reward_rate": reward}


def test_ach_is_ineligible_with_reason(demo):
    tuition = by_id(demo["obligations"], "tuition")
    result = compare_options(tuition, demo["accounts"], demo["rates"],
                             deductions=demo["deductions"], rules=demo["payment_rules"],
                             today=TODAY)
    ach = next(o for o in result.ineligible_options if o.method == "ach")
    assert not ach.eligible and "美國" in ach.reason
    assert all(o.method != "ach" for o in result.eligible_options)


def test_card_adds_285_percent_merchant_fee(demo):
    tuition = by_id(demo["obligations"], "tuition")
    accounts = [*demo["accounts"], card_account(reward="0")]
    result = compare_options(tuition, accounts, demo["rates"], deductions=demo["deductions"],
                             rules=demo["payment_rules"], today=TODAY)
    card = next(o for o in result.eligible_options if o.method == "card")
    # 16330 × 32.0 × 2.85% = 14,892.96 → 14,893
    assert card.fee_breakdown["merchant_fee_twd"] == Decimal("14893")
    charged = Decimal("16330") * Decimal("32.0") * Decimal("1.0285")
    assert card.cost_twd == (charged * Decimal("1.015")).quantize(Decimal("1"))


def test_card_reward_lowers_cost_and_limit_is_checked(demo):
    tuition = by_id(demo["obligations"], "tuition")
    with_reward = compare_options(tuition, [card_account(reward="0.02")], demo["rates"],
                                  deductions=demo["deductions"], rules=demo["payment_rules"])
    without = compare_options(tuition, [card_account(reward="0")], demo["rates"],
                              deductions=demo["deductions"], rules=demo["payment_rules"])
    card_a = next(o for o in with_reward.eligible_options if o.method == "card")
    card_b = next(o for o in without.eligible_options if o.method == "card")
    assert card_a.cost_twd < card_b.cost_twd
    low_limit = compare_options(tuition, [card_account(limit="100000")], demo["rates"],
                                deductions=demo["deductions"], rules=demo["payment_rules"])
    card = next(o for o in low_limit.ineligible_options if o.method == "card")
    assert card.reason == "信用卡可用額度不足"


def test_existing_usd_reduces_new_cash_but_not_economic_cost(demo):
    tuition = by_id(demo["obligations"], "tuition")
    with_usd = compare_options(tuition, demo["accounts"], demo["rates"],
                               deductions=demo["deductions"], rules=demo["payment_rules"])
    no_usd = compare_options(tuition, [by_id(demo["accounts"], "a1")], demo["rates"],
                             deductions=demo["deductions"], rules=demo["payment_rules"])
    wire_a = next(o for o in with_usd.eligible_options if o.method == "wire")
    wire_b = next(o for o in no_usd.eligible_options if o.method == "wire")
    assert wire_a.cost_twd == wire_b.cost_twd
    assert wire_b.new_cash_twd - wire_a.new_cash_twd == Decimal("5000") * Decimal("32.0")


def test_options_ranked_by_cost_and_offer_not_pinned(demo):
    tuition = by_id(demo["obligations"], "tuition")
    tuition["allowed_methods"] = ["wire", "card", "third_party"]
    # 優惠很小，應排在第三方之後，證明不會置頂
    offers = [{"provider": "華南（模擬優惠）", "fx_discount": "0.01", "fee_discount": "0",
               "valid_until": "2027-01-31"}]
    result = compare_options(tuition, [*demo["accounts"], card_account()], demo["rates"],
                             offers, deductions=demo["deductions"],
                             rules=demo["payment_rules"], today=TODAY)
    costs = [o.cost_twd for o in result.eligible_options]
    assert costs == sorted(costs)
    assert result.eligible_options[0].rank == 1
    assert result.eligible_options[0].delta_vs_best_twd == 0
    offer = next(o for o in result.eligible_options if o.offer_applied)
    plain = next(o for o in result.eligible_options if o.method == "wire" and not o.offer_applied)
    assert offer.cost_twd < plain.cost_twd
    assert result.best.method == "third_party"


def test_expired_offer_is_ignored(demo):
    tuition = by_id(demo["obligations"], "tuition")
    offers = [{"provider": "華南（模擬優惠）", "fx_discount": "0.05", "valid_until": "2026-11-30"}]
    result = compare_options(tuition, demo["accounts"], demo["rates"], offers,
                             deductions=demo["deductions"], today=TODAY)
    assert not any(o.offer_applied for o in result.eligible_options)


def test_too_late_option_is_ineligible(demo):
    tuition = by_id(demo["obligations"], "tuition")
    result = compare_options(tuition, demo["accounts"], demo["rates"],
                             deductions=demo["deductions"], today=date(2027, 7, 14))
    wire = next(o for o in result.ineligible_options if o.method == "wire")
    assert "已來不及" in wire.reason


def test_missing_rate_reports_reason(demo):
    tuition = by_id(demo["obligations"], "tuition")
    result = compare_options(tuition, demo["accounts"], [], deductions=demo["deductions"])
    assert result.eligible_options == []
    assert "匯率" in result.ineligible_options[0].reason


def test_options_serialize_amounts_as_strings(demo):
    tuition = by_id(demo["obligations"], "tuition")
    payload = compare_options(tuition, demo["accounts"], demo["rates"],
                              deductions=demo["deductions"]).to_dict()
    wire = payload["eligible_options"][0]
    assert isinstance(wire["cost_twd"], str) and isinstance(wire["new_cash_twd"], str)
    json.dumps(payload, ensure_ascii=False)


# ---------- F4 現金流 ----------

RANGES = {"USD": {"low": "31.5", "high": "32.5"}}


def snapshot(demo, **extra):
    return {"obligations": demo["obligations"], "deductions": demo["deductions"],
            "accounts": demo["accounts"], "rates": demo["rates"], "incomes": [],
            "today": "2026-12-02", **extra}


def test_cashflow_places_wire_in_send_month_and_finds_gap(demo):
    result = calculate_cashflow(snapshot(demo), RANGES)
    assert [m.month for m in result.months][:2] == ["2026-12", "2027-01"]
    assert len(result.months) == 12
    july = next(m for m in result.months if m.month == "2027-07")
    aug = next(m for m in result.months if m.month == "2027-08")
    assert july.outflow_twd_high == Decimal("11330") * Decimal("32.5")
    assert aug.outflow_twd_high == Decimal("4000") * Decimal("32.5")
    # 500,000 − 368,225 − 130,000 = 1,775 → 沒有缺口
    assert aug.end_balance_twd == Decimal("1775")
    assert result.feasible


def test_cashflow_gap_and_unconfirmed_income_scenario(demo):
    accounts = [{**by_id(demo["accounts"], "a1"), "balance": "400000",
                 "available_amount": "400000"}, by_id(demo["accounts"], "a2")]
    incomes = [{"id": "s1", "name": "獎學金第一期", "currency": "TWD", "amount": "90000",
                "expected_date": "2027-09-25", "status": "expected"}]
    result = calculate_cashflow(snapshot(demo, accounts=accounts, incomes=incomes), RANGES)
    aug = next(m for m in result.months if m.month == "2027-08")
    sep = next(m for m in result.months if m.month == "2027-09")
    assert aug.shortfall_twd == Decimal("98225")
    assert sep.shortfall_twd == Decimal("98225")  # 未確認收入不進保守餘額
    assert sep.end_balance_twd_with_expected == Decimal("-8225")
    assert not result.feasible
    assert result.to_dict()["gaps"][0] == {"month": "2027-08", "shortfall_twd": "98225"}


def test_cashflow_card_paid_next_month(demo):
    result = calculate_cashflow(snapshot(demo, chosen_methods={"tuition": "card"}), RANGES)
    july = next(m for m in result.months if m.month == "2027-07")
    aug = next(m for m in result.months if m.month == "2027-08")
    assert july.outflow_twd_high == 0
    assert aug.outflow_twd_high == (Decimal("11330") + Decimal("4000")) * Decimal("32.5")


def test_cashflow_fx_steps_move_twd_outflow_earlier(demo):
    steps = [{"date": "2027-02-10", "currency": "USD", "amount": "6000"},
             {"date": "2027-05-10", "currency": "USD", "amount": "5330"}]
    result = calculate_cashflow(snapshot(demo, fx_steps=steps), RANGES)
    months = {m.month: m for m in result.months}
    assert months["2027-02"].outflow_twd_high == Decimal("6000") * Decimal("32.5")
    assert months["2027-07"].outflow_twd_high == 0          # 學費已由步驟換足
    assert months["2027-08"].outflow_twd_high == Decimal("4000") * Decimal("32.5")


def test_cashflow_reports_items_beyond_window(demo):
    result = calculate_cashflow(snapshot(demo), RANGES, months=3)
    assert {b["obligation_id"] for b in result.beyond_window} == {"tuition", "housing"}


# --- A 實際回傳格式（payments.service.serialize_obligation / get_incomes）---

def test_engine_accepts_a_service_shapes():
    from app.modules.funding import allocate_funds, calculate_cashflow
    obligation = {"id": "7f1c0b5e-0000-0000-0000-000000000001", "name": "Tuition",
                  "currency": "USD", "gross_amount": "16830", "net_amount": "16330",
                  "due_date": "2027-07-15", "latest_send_date": "2027-07-08",
                  "allowed_methods": ["wire"], "status": "funding_pending", "revision": 1}
    accounts = [{"id": "u1", "type": "deposit", "currency": "USD", "balance": "5000",
                 "available_amount": "5000", "status": "active"},
                {"id": "t1", "type": "deposit", "currency": "TWD", "balance": "600000",
                 "available_amount": "600000", "status": "active"}]
    result = allocate_funds([obligation], accounts)
    assert result.gap_for(obligation["id"]) == Decimal("11330")  # 用 A 已算好的 net_amount

    incomes = [{"id": "i1", "name": "Scholarship", "currency": "USD", "amount": "2000",
                "expected_date": None, "status": "pending_review", "condition": "GPA"},
               {"id": "i2", "name": "Gift", "currency": "TWD", "amount": "10000",
                "expected_date": "2027-03-01", "status": "pending_review", "condition": None}]
    flow = calculate_cashflow({"obligations": [obligation], "accounts": accounts,
                               "incomes": incomes, "rates": FIXTURE["rates"], "today": "2026-12-01"})
    data = flow.to_dict()
    assert [i["income_id"] for i in data["unscheduled_incomes"]] == ["i1"]
    march = next(m for m in data["months"] if m["month"] == "2027-03")
    assert march["inflow_twd_expected"] == "10000" and march["inflow_twd_confirmed"] == "0"
