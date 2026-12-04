"""B 參考資料：銀行牌告解析、更新規則、各行電匯收費、帳戶細節的計算規則（不連網）。"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.main import app  # noqa: F401  registers all tables (users, A, B, C)
from app.modules.funding.allocation import allocate_funds, summarize_funding
from app.modules.funding.cashflow import calculate_cashflow
from app.modules.funding.money import card_payment_date
from app.modules.optimizer import bank_rates, compare_options

# 與官網版面相同結構的最小片段（數字為測試值）
YUANTA_PAGE = """<div>掛牌日期： 115/12/1 更新時間： 23:55:04</div><table>
<tr><td>美 元 (USD)</td><td>32.8750</td><td>33.0110</td><td>32.6250</td><td>33.2390</td></tr>
<tr><td>日 圓 (JPY)</td><td>0.2040</td><td>0.2072</td><td>0.1998</td><td>0.2094</td></tr>
<tr><td>韓 元(KRW)</td><td>-</td><td>-</td><td>0.0233</td><td>0.0263</td></tr></table>"""
ESUN_PAGE = """<p>資料日期： 2026年12月02日 00:01:20</p><table>
<tr><td>美元 USD</td><td>銀行買入</td><td>銀行賣出</td><td>32.91</td><td>33.01</td><td>-</td><td>-</td>
<td>32.66</td><td>33.21</td></tr>
<tr><td>歐元 EUR</td><td>銀行買入</td><td>銀行賣出</td><td>35.65</td><td>36.05</td><td>-</td><td>-</td>
<td>35.36</td><td>36.36</td></tr></table>"""
# 郵局「外匯匯率查詢」頁面自己送出的公開查詢回應（欄位名稱同實際回應，數字為測試值）
POST_JSON = """[{"header":{"OutputType":"Screen"},"body":{"host_rs":{"DATE":"20261202",
"ISSUE_RATE_US":"33.0100","PAY_RATE_US":"32.9100","ISSUE_RATE_CASH_US":"33.2450","PAY_RATE_CASH_US":"32.4900",
"ISSUE_RATE_FR":"36.0100","PAY_RATE_FR":"35.6100","ISSUE_RATE_HK":"4.2360","PAY_RATE_HK":"4.1760",
"ISSUE_RATE_CN":"4.9720","PAY_RATE_CN":"4.9220","ISSUE_RATE_CASH_JP":"0.2091","PAY_RATE_CASH_JP":"0.1954"}}},
{"header":{"OutputType":"EndBracket"},"body":{"result":"success"}}]"""
# 華南、永豐、星展：官網匯率頁自己呼叫的公開資料（欄位同實際回應，數字為測試值）
HNCB_JSON = """[{"DATE":"2026-12-02","CUR_ID":"34","BUY_AMT_BOARD":"32.86","SELL_AMT_BOARD":"32.99","TIME":"15:33:01",
"DESC_CHI":"美金30天","DESC_ENG":"USD 30 DAYS","TYPE":"forward"},
{"DATE":"2026-12-02","CUR_ID":"01","BUY_AMT_BOARD":"32.965000","SELL_AMT_BOARD":"33.065000","TIME":"15:34:30",
"DESC_CHI":"美金","DESC_ENG":"USD","TYPE":""},
{"DATE":"2026-12-02","CUR_ID":"31","BUY_AMT_BOARD":"32.715000","SELL_AMT_BOARD":"33.315000","TIME":"15:34:30",
"DESC_CHI":"美金現鈔","DESC_ENG":"USD (CASH)","TYPE":""},
{"DATE":"2026-12-02","CUR_ID":"57","BUY_AMT_BOARD":"0.0231","SELL_AMT_BOARD":"0.0271","TIME":"15:34:30",
"DESC_CHI":"韓元現鈔","DESC_ENG":"KRW (CASH)","TYPE":""}]"""
SINOPAC_JSONP = """genREMITResult([{"TitleInfo":"<font>報價時間：2026-12-02 15:30:37<br></font>",
"HeadInfo":[],"SubInfo":[{"DataValue1":"美元(USD)","DataValue2":"32.9580","DataValue3":"33.0740","DataValue4":"USD"},
{"DataValue1":"日圓(JPY)","DataValue2":"0.2035","DataValue3":"0.2072","DataValue4":"JPY"}]}])"""
DBS_JSON = """{"total":"2","results":{"assets":[{"recData":[
{"currency":"USD","ttSell":"33.076","ttBuy":"32.958","cashSell":"33.271","cashBuy":"32.753"},
{"currency":"CNH","ttSell":"4.98","ttBuy":"4.93","cashSell":null,"cashBuy":null}]}]}}"""
PAGES = {"https://www.yuantabank.com.tw/bank/exchangeRate/hostccy.do": YUANTA_PAGE,
         "https://www.esunbank.com/zh-tw/personal/deposit/rate/forex/foreign-exchange-rates": ESUN_PAGE,
         "https://www.hncb.com.tw/hncb/rest/exRate/all": HNCB_JSON,
         "https://mma.sinopac.com/ws/share/rate/ws_exchange.ashx?exchangeType=REMIT&Cross=genREMITResult": SINOPAC_JSONP,
         "https://www.dbs.com.tw/tw-rates-api/v1/api/twrates/latestForexRates": DBS_JSON}
POST_URL = "https://freeipost.post.gov.tw/pstacce/EsoafDispatcher"
SENT: list = []


def fake_fetch(url, body=None):
    """GET 回固定頁面；郵局來源必須以 JSON POST 送出頁面本身的查詢。"""
    if url == POST_URL:
        assert body and body["header"]["TxnCode"] == "EB060300"
        SENT.append(body)
        return POST_JSON
    return PAGES[url]


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


def test_parse_yuanta_and_esun():
    rows, board = bank_rates.parse_yuanta(YUANTA_PAGE)
    assert board == "2026-12-01 23:55:04"
    usd = next(r for r in rows if r["currency"] == "USD")
    assert (usd["spot_buy"], usd["spot_sell"], usd["cash_sell"]) == \
        (Decimal("32.8750"), Decimal("33.0110"), Decimal("33.2390"))
    assert "KRW" not in {r["currency"] for r in rows}  # 沒有即期報價的幣別不收
    rows, board = bank_rates.parse_esun(ESUN_PAGE)
    assert board == "2026-12-02 00:01:20"
    assert {r["currency"]: str(r["spot_sell"]) for r in rows} == {"USD": "33.01", "EUR": "36.05"}


def test_parse_post_office_query():
    rows, board = bank_rates.parse_post(POST_JSON)
    assert board == "2026-12-02"
    by = {r["currency"]: r for r in rows}
    assert set(by) == {"USD", "EUR", "HKD", "CNY"}  # 日圓只有現鈔，不收
    assert (by["USD"]["spot_buy"], by["USD"]["spot_sell"]) == (Decimal("32.9100"), Decimal("33.0100"))
    assert by["EUR"]["spot_sell"] == Decimal("36.0100")
    assert bank_rates.parse_post("[]") == ([], None)


def test_parse_hncb_sinopac_dbs():
    rows, board = bank_rates.parse_hncb(HNCB_JSON)
    assert board == "2026-12-02 15:34:30"  # 用即期那一列的時間，不用遠期
    assert [(r["currency"], str(r["spot_sell"]), str(r["cash_sell"])) for r in rows] == \
        [("USD", "33.065000", "33.315000")]  # 遠期、只有現鈔的韓元都不收
    rows, board = bank_rates.parse_sinopac(SINOPAC_JSONP)
    assert board == "2026-12-02 15:30:37"
    assert {r["currency"]: str(r["spot_buy"]) for r in rows} == {"USD": "32.9580", "JPY": "0.2035"}
    rows, board = bank_rates.parse_dbs(DBS_JSON)
    assert board is None and [(r["currency"], str(r["spot_sell"])) for r in rows] == [("USD", "33.076")]


def test_refresh_ttl_and_failure_keeps_last(session, monkeypatch):
    monkeypatch.setenv("BANK_RATES_MODE", "live")
    now = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
    result = bank_rates.refresh(session, fetch=fake_fetch, now=now)
    assert result["banks"] == {"hncb": "ok:1", "yuanta": "ok:2", "esun": "ok:2", "sinopac": "ok:2",
                               "dbs": "ok:1", "post": "ok:4"}
    assert SENT
    # TTL 內不重抓
    assert bank_rates.refresh(session, fetch=fake_fetch, now=now + timedelta(minutes=5))["status"] == "fresh"

    def broken(url):
        raise OSError("down")

    later = now + timedelta(hours=1)
    assert bank_rates.refresh(session, fetch=broken, now=later)["banks"]["yuanta"] == "failed:OSError"
    rates = bank_rates.current_rates(session, auto_refresh=False)
    usd = next(r for r in rates if r["bank_id"] == "yuanta" and r["currency"] == "USD")
    assert usd["spot_sell"] == "33.011" and usd["board_time"] == "2026-12-01 23:55:04"
    assert all(not r["is_mock"] for r in rates)


def test_off_mode_never_fetches(session, monkeypatch):
    monkeypatch.setenv("BANK_RATES_MODE", "off")
    assert bank_rates.refresh(session)["status"] == "off"
    assert bank_rates.current_rates(session) == []


def test_each_bank_wire_fees_used_in_comparison(session, monkeypatch):
    monkeypatch.setenv("BANK_RATES_MODE", "live")
    bank_rates.refresh(session, fetch=fake_fetch, force=True)
    rates = bank_rates.rates_for_comparison(session, "USD")
    fees = {r["provider"]: bank_rates.wire_fee_schedule(r["bank_id"]) for r in rates}
    obligation = {"id": "t", "currency": "USD", "gross_amount": "10000", "due_date": "2027-07-15",
                  "allowed_methods": ["wire"]}
    owned = [_acct(b, "TWD", "0", bank_id=b) for b in ("yuanta", "esun", "sinopac", "dbs", "post")]
    result = compare_options(obligation, owned, rates, wire_fees=fees, today="2026-12-02")
    by = {o.provider: o for o in result.eligible_options}
    assert set(by) == {"元大", "玉山", "華南", "永豐", "星展"}  # 郵局有牌告但沒有電匯收費資料，不列入比較
    # 元大：0.05%（330,110 × 0.0005 = 165 → 最低 200）＋郵電 400；玉山網銀：固定 100＋郵電 300
    assert by["元大"].fee_breakdown["wire_fee_twd"] == Decimal("200")
    assert by["元大"].fee_breakdown["cable_fee_twd"] == Decimal("400")
    assert by["玉山"].fee_breakdown["wire_fee_twd"] == Decimal("100")
    assert by["玉山"].fee_breakdown["cable_fee_twd"] == Decimal("300")
    assert not by["元大"].is_mock and by["元大"].as_of == "2026-12-01 23:55:04"
    assert by["華南"].fee_breakdown["wire_fee_twd"] == Decimal("165")  # 330,650 × 0.05%
    assert by["永豐"].fee_breakdown["cable_fee_twd"] == Decimal("400")
    assert by["星展"].fee_breakdown["wire_fee_twd"] == Decimal("600")
    assert len({o.id for o in result.eligible_options}) == 5  # 中文名稱的方案 id 不會撞號


def test_bank_of_taiwan_fee_from_open_data():
    fees = bank_rates.wire_fee_schedule("bot")
    assert (fees.wire_fee_rate, fees.wire_fee_min_twd, fees.wire_fee_max_twd, fees.wire_cable_fee_twd) == \
        (Decimal("0.0005"), Decimal("150"), Decimal("800"), Decimal("300"))
    assert bank_rates.bank("bot")["wire"]["verification"] == "official"
    assert bank_rates.bank("bot")["rate_source"] is None and bank_rates.wire_fee_schedule("post") is None


def test_source_check_flags_changed_pages(session):
    evidence = bank_rates.reference_data()["source_evidence"]
    content = {u: " ".join(evidence.get(u, ["v1"])) for u in bank_rates.source_urls()}
    first = bank_rates.check_sources(session, fetch=content.__getitem__)
    assert set(first.values()) == {"first_seen"}
    url = next(u for u in bank_rates.source_urls() if u not in evidence)  # 沒設佐證文字：整頁比對
    content[url] = "v2"
    second = bank_rates.check_sources(session, fetch=content.__getitem__)
    assert second[url] == "changed" and list(second.values()).count("changed") == 1


def test_source_check_uses_evidence_phrases(session):
    url = "https://udn.com/news/story/7239/9654250"
    content = {u: "v1" for u in bank_rates.source_urls()}
    content[url] = "<p>廣告 A</p>享一般消費（不含保費）回饋1.2%、海外實體消費回饋2.5%。"
    assert bank_rates.check_sources(session, fetch=content.__getitem__)[url] == "first_seen"
    content[url] = "<p>廣告 B 相關文章</p>享一般消費（不含保費）回饋1.2%、海外實體消費回饋2.5%。"
    assert bank_rates.check_sources(session, fetch=content.__getitem__)[url] == "unchanged"  # 廣告變動不誤報
    content[url] = "<p>新方案</p>一般消費回饋1%"
    assert bank_rates.check_sources(session, fetch=content.__getitem__)[url] == "changed"


def test_card_payment_date_follows_statement_cycle():
    assert card_payment_date("2027-07-10", 5, 20) == date(2027, 8, 20)   # 過了 5 日結帳 → 下期
    assert card_payment_date("2027-07-03", 5, 20) == date(2027, 7, 20)   # 本期帳單當月 20 日繳
    assert card_payment_date("2027-07-03", 25, 10) == date(2027, 8, 10)  # 繳款日在結帳後次月
    assert card_payment_date("2027-01-31", None, None) == date(2027, 2, 28)


def _acct(i, currency, balance, **extra):
    return {"id": i, "type": extra.pop("type", "deposit"), "currency": currency, "balance": balance,
            "status": "active", **extra}


def test_time_deposit_and_reserved_amount_rules():
    obligation = {"id": "t", "currency": "USD", "gross_amount": "8000", "due_date": "2027-02-15"}
    accounts = [_acct("fd", "USD", "5000", type="savings", maturity_date="2027-06-30"),
                _acct("cur", "USD", "6000", reserved_amount="1000")]
    result = allocate_funds([obligation], accounts)
    # 定存 6/30 才到期，趕不上 2 月的學費；活存保留 1,000 不動用
    assert [(a.account_id, a.amount) for a in result.allocations] == [("cur", Decimal("5000"))]
    assert result.gap_for("t") == Decimal("3000")
    summary = summarize_funding(accounts, today="2026-12-02")
    assert summary["balances_by_currency"] == {"USD": "5000"}
    assert summary["locked_deposits"][0]["maturity_date"] == "2027-06-30"
    assert summary["reserved_by_currency"] == {"USD": "1000"}


def test_twd_time_deposit_matures_into_cashflow():
    snapshot = {"obligations": [], "accounts": [
        _acct("twd", "TWD", "100000"),
        _acct("fd", "TWD", "200000", type="savings", maturity_date="2027-03-15", nickname="一年期定存")],
        "rates": [], "today": "2026-12-02"}
    flow = calculate_cashflow(snapshot, months=6)
    assert flow.opening_balance_twd == Decimal("100000")
    march = next(m for m in flow.months if m.month == "2027-03")
    assert march.inflow_twd_confirmed == Decimal("200000")
    assert march.inflows[0]["source"] == "deposit_maturity"


# ---- 付款比較：既有外幣、信用卡、外幣定存 -------------------------------------------

from app.modules.funding.allocation import allocate_funds as _allocate  # noqa: E402
from app.modules.funding.service import market_context  # noqa: E402

BOARD = [{"bank_id": "a", "currency": "USD", "spot_buy": "32.90", "spot_sell": "33.00"},
         {"bank_id": "b", "currency": "USD", "spot_buy": "32.80", "spot_sell": "33.20"}]
WIRES = [{"currency": "USD", "bid": "32.90", "ask": "33.00", "provider": "甲", "source": "bank_board", "is_mock": False},
         {"currency": "USD", "bid": "32.80", "ask": "33.20", "provider": "乙", "source": "bank_board", "is_mock": False}]


def test_existing_fx_value_basis_and_card_rate():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "10000", "due_date": "2027-07-15"}
    usd = _acct("u", "USD", "3000", type="fx_deposit")
    ctx = market_context([tuition], [usd], {"t": Decimal("10000")}, "USD", WIRES, BOARD)
    assert ctx["existing_fx"]["basis"] == "replacement" and ctx["existing_fx"]["rate"] == "33"
    rich = _acct("u", "USD", "20000", type="fx_deposit")
    ctx2 = market_context([tuition], [rich], {"t": Decimal("10000")}, "USD", WIRES, BOARD)
    assert ctx2["existing_fx"]["basis"] == "sell_back" and ctx2["existing_fx"]["rate"] == "32.9"
    assert ctx["card_rate"]["mid"] == "32.975"  # (32.95 + 33.00) / 2


def test_existing_fx_valued_same_for_every_bank_and_shows_gain():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "10000", "due_date": "2027-07-15",
               "allowed_methods": ["wire"]}
    usd = _acct("u", "USD", "3000", type="fx_deposit", avg_cost_rate="31.5", nickname="美元活存")
    ctx = market_context([tuition], [usd], {"t": Decimal("10000")}, "USD", WIRES, BOARD)
    result = compare_options(tuition, [usd], WIRES, today="2026-12-02", existing_fx=ctx["existing_fx"])
    by = {o.provider: o for o in result.eligible_options}
    assert by["甲"].fee_breakdown["existing_fx_value_twd"] == by["乙"].fee_breakdown["existing_fx_value_twd"] \
        == Decimal("99000")  # 3,000 × 33.00，不因電匯銀行不同而改變
    assert by["乙"].fee_breakdown["converted_twd"] == Decimal("232400")  # 7,000 × 33.20
    fx = result.existing_fx
    assert fx["avg_cost_rate"] == "31.5" and fx["gain_vs_cost_twd"] == "4500"  # (33 − 31.5) × 3,000


def test_card_foreign_txn_and_online_reward_rules():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "1000", "due_date": "2027-07-15",
               "allowed_methods": ["card"]}
    off = _acct("c1", "TWD", "0", type="credit_card", available_amount="100000", foreign_txn_enabled=False)
    result = compare_options(tuition, [off], WIRES, today="2026-12-02")
    card = next(o for o in result.ineligible_options if o.method == "card")
    assert card.reason == "信用卡未開啟國外交易"
    line = _acct("c2", "TWD", "0", type="credit_card", available_amount="100000", card_fee_rate="0.015",
                 card_reward_rate="0.028", card_product_id="ctbc-linepay", foreign_txn_enabled=True)
    products = {c["id"]: c for c in bank_rates.cards()}
    result = compare_options(tuition, [line], WIRES, today="2026-12-02", card_products=products,
                             card_rate={"mid": "32.975", "source": "牌告中價", "is_mock": False})
    card = result.eligible_options[0]
    assert card.fee_breakdown["card_reward_twd"] == Decimal("0")  # 實體限定回饋，線上繳費不計
    assert card.fee_breakdown["fx_value_twd"] == Decimal("32975") and not card.is_mock
    assert any("只限實體" in n for n in card.notes) and any("清算日" in n for n in card.notes)


def test_locked_fx_deposit_early_break_estimate():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "8000", "due_date": "2027-02-15"}
    fd = _acct("fd", "USD", "5000", type="savings", start_date="2026-06-02", maturity_date="2027-06-02",
               interest_rate="0.04", nickname="美元一年定存")
    result = compare_options(tuition, [fd], WIRES, today="2026-12-02",
                             existing_fx={"rate": "33", "basis": "replacement"})
    locked = result.locked_fx[0]
    # 存了 183 天：應計利息 5,000×4%×183/365≈100.27；中途解約打八折 → 少拿約 20.05 美元
    assert locked["elapsed_days"] == 183 and locked["penalty_fx"] == "20.05"
    assert locked["penalty_twd"] == "662" and locked["maturity_date"] == "2027-06-02"


def test_locked_fx_deposit_break_or_keep():
    """解約代價（利息打折＋到期前的外幣利息） vs 留著的代價（台幣少賺的利息＋到期後換回台幣的價差）。"""
    tuition = {"id": "t", "currency": "USD", "gross_amount": "5000", "due_date": "2027-02-15"}
    rates = [{"currency": "USD", "bid": "32.80", "ask": "33.00", "provider": "P", "source": "x"}]
    # 4% 一年定存、還剩半年：解約要放棄約 100 美元利息，比價差 0.2×5000=1000 台幣多 → 留著
    long_fd = _acct("fd", "USD", "5000", type="savings", start_date="2026-06-02", maturity_date="2027-06-02",
                    interest_rate="0.04")
    keep = compare_options(tuition, [long_fd], rates, today="2026-12-02",
                           existing_fx={"rate": "33", "basis": "replacement"}).locked_fx[0]
    assert Decimal(keep["break_cost_twd"]) > Decimal(keep["keep_cost_twd"]) and keep["verdict"].startswith("留著")
    # 0.5% 定存、只剩一個月：解約幾乎沒損失，留著要多付一次價差 → 解約
    short_fd = _acct("fd", "USD", "5000", type="savings", start_date="2026-03-01", maturity_date="2027-03-01",
                     interest_rate="0.005")
    brk = compare_options(tuition, [short_fd], rates, today="2027-01-30",
                          existing_fx={"rate": "33", "basis": "replacement"}).locked_fx[0]
    assert Decimal(brk["break_cost_twd"]) < Decimal(brk["keep_cost_twd"]) and brk["verdict"].startswith("提前解約")


BANK_WIRES = [{"currency": "USD", "bid": "32.90", "ask": "33.00", "provider": "華南", "bank_id": "hncb",
               "source": "bank_board", "is_mock": False},
              {"currency": "USD", "bid": "32.85", "ask": "33.05", "provider": "玉山", "bank_id": "esun",
               "source": "bank_board", "is_mock": False},
              {"currency": "USD", "bid": "32.85", "ask": "33.05", "provider": "永豐", "bank_id": "sinopac",
               "source": "bank_board", "is_mock": False}]


def test_wire_checks_where_the_twd_is():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "10000", "due_date": "2027-07-15",
               "allowed_methods": ["wire"]}
    hn = _acct("h", "TWD", "100000", bank_id="hncb")
    es = _acct("e", "TWD", "500000", bank_id="esun")
    usd = _acct("u", "USD", "0", type="fx_deposit", bank_id="hncb")
    result = compare_options(tuition, [hn, es, usd], BANK_WIRES, today="2026-12-02")
    by = {o.provider: o for o in result.eligible_options}
    assert by["華南"].fee_breakdown["transfer_in_twd"] == Decimal("15")  # 華南台幣不夠，要跨行轉入
    assert any("約定轉帳" in n for n in by["華南"].notes)                 # 超過非約定轉帳 5 萬上限
    assert "transfer_in_twd" not in by["玉山"].fee_breakdown and any("直接扣款" in n for n in by["玉山"].notes)
    assert "永豐" not in by and not by["玉山"].needs_new_account  # 沒有永豐帳戶：不列入比較


def test_only_owned_banks_plus_huanan_and_fx_stays_at_its_bank():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "10000", "due_date": "2027-07-15",
               "allowed_methods": ["wire"]}
    es = _acct("e", "TWD", "500000", bank_id="esun")
    usd = _acct("u", "USD", "3000", type="fx_deposit", bank_id="esun")
    result = compare_options(tuition, [es, usd], BANK_WIRES, today="2026-12-02",
                             existing_fx={"rate": "33", "basis": "replacement"})
    by = {o.provider: o for o in result.eligible_options}
    assert set(by) == {"華南", "玉山"}                     # 沒有華南帳戶也列出（合作銀行），永豐不列
    assert by["華南"].needs_new_account
    assert by["玉山"].fee_breakdown["existing_fx_used"] == Decimal("3000")  # 外幣在玉山，從玉山匯才用得到
    assert by["華南"].fee_breakdown["existing_fx_used"] == Decimal("0")     # 不考慮外幣跨行轉帳，全額換匯
    assert by["華南"].fee_breakdown["converted_twd"] == Decimal("330000")
    assert any("在其他銀行，這筆全部用台幣換匯" in n for n in by["華南"].notes)


def test_fx_time_deposit_counts_at_its_bank_only_if_it_matures_in_time():
    """外幣定存：最晚匯出日前到期 → 從該行匯出時可用；之後才到期 → 不算進方案，只列在 locked_fx。"""
    tuition = {"id": "t", "currency": "USD", "gross_amount": "10000", "due_date": "2027-07-15",
               "allowed_methods": ["wire"]}
    es = _acct("e", "TWD", "500000", bank_id="esun")
    early = _acct("fd1", "USD", "4000", type="savings", bank_id="esun", maturity_date="2027-03-01")
    late = _acct("fd2", "USD", "2000", type="savings", bank_id="esun", maturity_date="2027-12-01",
                 interest_rate="0.04", start_date="2026-12-01")
    result = compare_options(tuition, [es, early, late], BANK_WIRES, today="2026-12-02",
                             existing_fx={"rate": "33", "basis": "replacement"})
    by = {o.provider: o for o in result.eligible_options}
    assert by["玉山"].fee_breakdown["existing_fx_used"] == Decimal("4000")   # 只有 3 月到期那筆
    assert by["華南"].fee_breakdown["existing_fx_used"] == Decimal("0")
    assert [x["maturity_date"] for x in result.locked_fx] == ["2027-12-01"]


def test_card_float_interest_until_due_date():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "1000", "due_date": "2027-07-15",
               "allowed_methods": ["card"]}
    twd = _acct("d", "TWD", "1000000", interest_rate="0.006")
    card = _acct("c", "TWD", "0", type="credit_card", available_amount="100000", card_fee_rate="0.015",
                 statement_day=5, payment_due_day=20, foreign_txn_enabled=True)
    result = compare_options(tuition, [twd, card], WIRES, today="2026-12-02",
                             card_rate={"mid": "32.975", "source": "牌告中價", "is_mock": False})
    option = result.eligible_options[0]
    # 和電匯同一天（最晚匯出日 2027-07-08）刷卡、07-10 入帳、08-05 結帳、08-20 扣款：
    # 43 天 × 0.6%，33,469.6 × 0.006 × 43/365 ≈ 23.7
    assert option.fee_breakdown["float_interest_twd"] == Decimal("-24")
    assert option.cost_twd == Decimal("33446") and any("2027-08-20" in n for n in option.notes)


def test_offer_deadline_before_send_date_costs_interest():
    """優惠期限比最晚匯出日早：要提早付款，少領的利息算進成本；最晚匯出日改成優惠期限。"""
    tuition = {"id": "t", "currency": "USD", "gross_amount": "1000", "due_date": "2027-07-15",
               "allowed_methods": ["wire"]}
    twd = _acct("d", "TWD", "1000000", interest_rate="0.01", bank_id="hncb")
    offer = {"provider": "華南（模擬優惠）", "fx_discount": "0", "fee_discount": "0",
             "base_provider": WIRES[0]["provider"], "valid_until": "2027-01-31"}
    result = compare_options(tuition, [twd], WIRES, [offer], today="2026-12-02")
    by = {o.provider: o for o in result.eligible_options}
    plain, early = by[WIRES[0]["provider"]], by["華南（模擬優惠）"]
    assert early.latest_send_date.isoformat() == "2027-01-31"
    days = (plain.latest_send_date - early.latest_send_date).days
    interest = early.fee_breakdown["early_payment_interest_twd"]
    assert interest == round(early.new_cash_twd * Decimal("0.01") * days / 365)
    assert early.cost_twd == plain.cost_twd + interest


def test_hold_vs_spend_opportunity_cost():
    tuition = {"id": "t", "currency": "USD", "gross_amount": "10000", "due_date": "2027-07-15",
               "allowed_methods": ["wire"]}
    usd = _acct("u", "USD", "3000", type="fx_deposit", interest_rate="0.015")
    twd = _acct("d", "TWD", "1000000", interest_rate="0.006")
    ctx = market_context([tuition], [usd, twd], {"t": Decimal("10000")}, "USD", WIRES, BOARD)
    assert ctx["existing_fx"]["spread"] == "0.1"  # 最低賣出 33.00 − 最高買入 32.90
    hold = compare_options(tuition, [usd, twd], WIRES, today="2026-12-02",
                           existing_fx=ctx["existing_fx"]).existing_fx["hold_vs_spend"]
    # 每年多領 3,000 × 33 × (1.5% − 0.6%) = 891；價差 3,000 × 0.1 = 300 → 約 4 個月回本
    assert hold["annual_extra_interest_twd"] == "891" and hold["spread_cost_twd"] == "300"
    assert hold["breakeven_months"] == "4"


def test_hncb_maintenance_page_is_a_clear_failure():
    with pytest.raises(ValueError, match="maintenance"):
        bank_rates.parse_hncb("<html><body>公告 系統維護中，請您稍後再試</body></html>")


def test_market_rate_for_c_averages_bank_boards(session, monkeypatch):
    monkeypatch.setenv("BANK_RATES_MODE", "live")
    bank_rates.refresh(session, fetch=fake_fetch, force=True)
    market = bank_rates.market_rate(session, "USD", auto_refresh=False)
    boards = [r for r in bank_rates.current_rates(session, auto_refresh=False) if r["currency"] == "USD"]
    mids = [(Decimal(r["spot_buy"]) + Decimal(r["spot_sell"])) / 2 for r in boards]
    assert market["mid"] == fmt_q(sum(mids) / len(mids)) and len(market["banks"]) == len(boards) == 6
    assert market["best_ask"]["ask"] == min((b["ask"] for b in market["banks"]), key=Decimal)
    assert {"currency", "bid", "ask", "provider", "source", "as_of", "is_mock"} <= set(market)  # 相容 C 的 get_rates
    one = market["banks"][0]
    assert Decimal(one["markup_vs_mid"]) == (Decimal(one["ask"]) - Decimal(market["mid"])).quantize(Decimal("0.0001"))
    assert bank_rates.market_rate(session, "XYZ", auto_refresh=False) is None


def fmt_q(value):
    from app.modules.funding.money import fmt
    return fmt(value.quantize(Decimal("0.0001")))


def test_card_reward_expired_by_swipe_date():
    """回饋活動在比較基準日（電匯最晚匯出日）前結束：同一天刷卡就沒有回饋。"""
    tuition = {"id": "t", "currency": "USD", "gross_amount": "1000", "due_date": "2027-07-15",
               "allowed_methods": ["card"]}
    card = _acct("c", "TWD", "0", type="credit_card", available_amount="100000", card_fee_rate="0.015",
                 card_reward_rate="0.03", card_product_id="p", foreign_txn_enabled=True)
    result = compare_options(tuition, [card], WIRES, today="2026-12-02",
                             card_rate={"mid": "33", "source": "牌告中價", "is_mock": False},
                             card_products={"p": {"id": "p", "name": "P 卡", "valid_until": "2026-12-31"}})
    option = result.eligible_options[0]
    assert option.fee_breakdown["card_reward_twd"] == Decimal("0")
    assert any("已沒有回饋" in n for n in option.notes)
