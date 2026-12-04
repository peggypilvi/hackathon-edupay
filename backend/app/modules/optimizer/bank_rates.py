"""各銀行公開牌告匯率與收費參考資料（B：F5 付款比較的真實費率來源）。

- 匯率：從銀行官網公開頁面讀取即期／現鈔牌告，存進 `bank_rate_snapshots`。讀取時若最新一筆超過
  `BANK_RATES_TTL_SECONDS`（預設 900 秒）就重新抓取；也可用 `python -m app.modules.optimizer.bank_rates`
  排程更新。抓不到時沿用上一筆並標示時間，不捏造數字。
- 收費表與信用卡：`reference_data.json` 由人工整理並標示來源與核對等級；`check_sources` 會讀取來源頁
  計算內容 hash，頁面有變動就標示需要重新核對（不自動改數字）。
- 只低頻讀取公開頁面，使用可辨識的 User-Agent；遇到機器人驗證或拒絕程式化讀取的網站就不抓。
- `BANK_RATES_MODE=off` 時完全不連網（測試預設）。
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import sys
import threading
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.funding.models import BankRateSnapshot, ReferenceSourceCheck
from app.modules.optimizer.fees import DEFAULT_FEES, FeeSchedule

logger = logging.getLogger("edupay.bank_rates")

DATA_PATH = Path(__file__).with_name("reference_data.json")
USER_AGENT = "EduPay-hackathon-demo/0.1 (low-frequency public rate reader)"
TAIPEI = ZoneInfo("Asia/Taipei")
CURRENCIES = ("USD", "EUR", "JPY", "GBP", "AUD", "CAD", "HKD", "CNY", "SGD", "CHF", "NZD")
_refresh_lock = threading.Lock()


@lru_cache(maxsize=1)
def reference_data() -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def banks() -> list[dict]:
    return reference_data()["banks"]


def bank(bank_id: str | None) -> dict | None:
    return next((b for b in banks() if b["id"] == bank_id), None)


def cards() -> list[dict]:
    return reference_data()["cards"]


def card(card_id: str | None) -> dict | None:
    return next((c for c in cards() if c["id"] == card_id), None)


def mode() -> str:
    return os.getenv("BANK_RATES_MODE", "live").strip().lower()


def ttl_seconds() -> int:
    return int(os.getenv("BANK_RATES_TTL_SECONDS", "900") or 900)


# ------------------------------------------------------------------ 解析（純函式，可用存下的頁面測試）

def _text(page: str) -> str:
    page = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page))


def _num(value: str) -> Decimal | None:
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError):
        return None
    return number if number > 0 else None


def parse_yuanta(page: str) -> tuple[list[dict], str | None]:
    """元大：表格依序為 即期買入、即期賣出、現鈔買入、現鈔賣出；日期為民國年。"""
    text = _text(page)
    rows = []
    for m in re.finditer(r"\(\s*([A-Z]{3})\s*\)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)", text):
        currency = m.group(1)
        if currency not in CURRENCIES or any(r["currency"] == currency for r in rows):
            continue
        rows.append({"currency": currency, "spot_buy": _num(m.group(2)), "spot_sell": _num(m.group(3)),
                     "cash_buy": _num(m.group(4)), "cash_sell": _num(m.group(5))})
    board_time = None
    if (d := re.search(r"掛牌日期[:：]\s*(\d{2,3})/(\d{1,2})/(\d{1,2})", text)) and \
            (t := re.search(r"更新時間[:：]\s*(\d{1,2}:\d{2}:\d{2})", text)):
        year = int(d.group(1)) + 1911
        board_time = f"{year:04d}-{int(d.group(2)):02d}-{int(d.group(3)):02d} {t.group(1)}"
    return rows, board_time


def parse_esun(page: str) -> tuple[list[dict], str | None]:
    """玉山：每列為 即期買入／賣出、網銀優惠買入／賣出、現金買入／賣出。"""
    text = _text(page)
    rows = []
    pattern = r"\b([A-Z]{3}) 銀行買入 銀行賣出 (\S+) (\S+) (\S+) (\S+)(?: (\S+) (\S+))?"
    for m in re.finditer(pattern, text):
        currency = m.group(1)
        if currency not in CURRENCIES or any(r["currency"] == currency for r in rows):
            continue
        rows.append({"currency": currency, "spot_buy": _num(m.group(2)), "spot_sell": _num(m.group(3)),
                     "cash_buy": _num(m.group(6) or ""), "cash_sell": _num(m.group(7) or "")})
    board_time = None
    if d := re.search(r"資料日期[:：]\s*(\d{4})年(\d{2})月(\d{2})日\s*(\d{2}:\d{2}:\d{2})", text):
        board_time = f"{d.group(1)}-{d.group(2)}-{d.group(3)} {d.group(4)}"
    return rows, board_time


POST_CODES = {"US": "USD", "HK": "HKD", "FR": "EUR", "CN": "CNY"}


def parse_post(page: str) -> tuple[list[dict], str | None]:
    """中華郵政：網路郵局「外匯匯率查詢」頁面自己呼叫的公開查詢（JSON）。

    ISSUE_RATE_* 為郵局賣出、PAY_RATE_* 為郵局買入，CASH 為現鈔；FR 欄位是歐元。日圓只有現鈔，不收。
    """
    host = next((item["body"]["host_rs"] for item in json.loads(page)
                 if isinstance(item.get("body"), dict) and item["body"].get("host_rs")), None)
    if not host:
        return [], None
    rows = []
    for code, currency in POST_CODES.items():
        rows.append({"currency": currency,
                     "spot_buy": _num(host.get(f"PAY_RATE_{code}", "")),
                     "spot_sell": _num(host.get(f"ISSUE_RATE_{code}", "")),
                     "cash_buy": _num(host.get(f"PAY_RATE_CASH_{code}", "")),
                     "cash_sell": _num(host.get(f"ISSUE_RATE_CASH_{code}", ""))})
    day = str(host.get("DATE", ""))
    board_time = f"{day[:4]}-{day[4:6]}-{day[6:8]}" if re.fullmatch(r"\d{8}", day) else None
    return rows, board_time


def parse_hncb(page: str) -> tuple[list[dict], str | None]:
    """華南：官網匯率頁自己呼叫的 `/hncb/rest/exRate/all`（JSON）。

    DESC_ENG 為三碼幣別的是即期，`XXX (CASH)` 是現鈔，TYPE=forward 是遠期（不收）。
    """
    spot: dict[str, dict] = {}
    cash: dict[str, dict] = {}
    board_time = None
    if "系統維護中" in page[:40000] and not page.lstrip().startswith("["):
        raise ValueError("bank site under maintenance")  # 華南網銀定期維護時回維護公告頁，沿用上次牌告
    for item in json.loads(page):
        if item.get("TYPE") == "forward":
            continue
        name = str(item.get("DESC_ENG", "")).strip()
        if m := re.fullmatch(r"([A-Z]{3})", name):
            spot[m.group(1)] = item
            if not board_time and item.get("DATE") and item.get("TIME"):
                board_time = f"{item['DATE']} {item['TIME']}"
        elif m := re.fullmatch(r"([A-Z]{3}) \(CASH\)", name):
            cash[m.group(1)] = item
    rows = []
    for currency in CURRENCIES:
        if currency not in spot:
            continue
        c = cash.get(currency, {})
        rows.append({"currency": currency,
                     "spot_buy": _num(spot[currency].get("BUY_AMT_BOARD", "")),
                     "spot_sell": _num(spot[currency].get("SELL_AMT_BOARD", "")),
                     "cash_buy": _num(c.get("BUY_AMT_BOARD", "")), "cash_sell": _num(c.get("SELL_AMT_BOARD", ""))})
    return rows, board_time


def parse_sinopac(page: str) -> tuple[list[dict], str | None]:
    """永豐：官網匯率頁使用的即期匯率查詢（JSONP，exchangeType=REMIT）。"""
    data = json.loads(page[page.index("(") + 1:page.rindex(")")])
    data = data[0] if isinstance(data, list) else data
    rows = []
    for item in data.get("SubInfo", []):
        currency = str(item.get("DataValue4", "")).strip()
        if currency in CURRENCIES and not any(r["currency"] == currency for r in rows):
            rows.append({"currency": currency, "spot_buy": _num(item.get("DataValue2", "")),
                         "spot_sell": _num(item.get("DataValue3", "")), "cash_buy": None, "cash_sell": None})
    m = re.search(r"報價時間[:：]\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", data.get("TitleInfo", ""))
    return rows, m.group(1) if m else None


def parse_dbs(page: str) -> tuple[list[dict], str | None]:
    """星展：官網匯率頁使用的 `latestForexRates`（JSON）。回應沒有掛牌時間，以抓取時間為準。"""
    data = json.loads(page)
    rows = []
    for asset in data.get("results", {}).get("assets", []):
        for item in asset.get("recData", []):
            currency = str(item.get("currency", "")).strip()
            if currency in CURRENCIES and not any(r["currency"] == currency for r in rows):
                rows.append({"currency": currency, "spot_buy": _num(item.get("ttBuy") or ""),
                             "spot_sell": _num(item.get("ttSell") or ""),
                             "cash_buy": _num(item.get("cashBuy") or ""), "cash_sell": _num(item.get("cashSell") or "")})
    return rows, None


PARSERS: dict[str, Callable[[str], tuple[list[dict], str | None]]] = {
    "yuanta": parse_yuanta,
    "esun": parse_esun,
    "post": parse_post,
    "hncb": parse_hncb,
    "sinopac": parse_sinopac,
    "dbs": parse_dbs,
}


def _http_get(url: str, body: dict | None = None, timeout: float = 10.0) -> str:
    """GET 公開頁面；有 body 時以 JSON POST（只用於該頁面本身就會送出的公開查詢）。"""
    from urllib.parse import quote
    url = quote(url, safe=":/?&=%#+,;@")  # 中文路徑要先編碼
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "zh-TW"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json;charset=utf-8"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 固定 https 來源
        return response.read().decode("utf-8", errors="replace")


Fetcher = Callable[..., str]


def _fetch_source(fetch: Fetcher, source: dict) -> str:
    return fetch(source["url"], source["post_json"]) if source.get("post_json") else fetch(source["url"])


# ------------------------------------------------------------------ 抓取與儲存

def latest_fetch(session: Session) -> datetime | None:
    value = session.scalar(select(func.max(BankRateSnapshot.fetched_at)))
    if value is not None and value.tzinfo is None:  # SQLite 不存時區
        value = value.replace(tzinfo=timezone.utc)
    return value


def refresh(session: Session, *, fetch: Fetcher | None = None, force: bool = False,
            now: datetime | None = None) -> dict:
    """抓取所有有公開來源的銀行。成功的銀行各寫一批快照；失敗的保留上一筆。呼叫端不需 commit。"""
    if mode() == "off" and fetch is None:
        return {"status": "off", "banks": {}}
    now = now or datetime.now(timezone.utc)
    if not _refresh_lock.acquire(blocking=False):
        return {"status": "busy", "banks": {}}
    try:
        last = latest_fetch(session)
        if not force and last is not None and now - last < timedelta(seconds=ttl_seconds()):
            return {"status": "fresh", "banks": {}}
        fetch = fetch or _http_get
        results: dict[str, str] = {}
        for item in banks():
            source = item.get("rate_source")
            if not source:
                continue
            parser = PARSERS.get(source["parser"])
            try:
                rows, board_time = parser(_fetch_source(fetch, source))
            except Exception as error:  # noqa: BLE001 網路／版面變動：記錄後沿用上一筆
                logger.warning("bank rate fetch failed bank=%s error=%s %s", item["id"], type(error).__name__,
                               str(error)[:80] if isinstance(error, ValueError) and "maintenance" in str(error) else "")
                results[item["id"]] = f"failed:{type(error).__name__}"
                continue
            rows = [r for r in rows if r["spot_sell"] and r["spot_buy"]]
            if not rows:
                results[item["id"]] = "failed:NO_RATES"
                continue
            for row in rows:
                session.add(BankRateSnapshot(id=uuid4(), bank_id=item["id"], board_time=board_time,
                                             source_url=source["url"], fetched_at=now, **row))
            results[item["id"]] = f"ok:{len(rows)}"
        session.commit()
        return {"status": "refreshed", "banks": results}
    finally:
        _refresh_lock.release()


def _fmt(value: Decimal | None) -> str | None:
    return None if value is None else format(value.normalize(), "f")


def current_rates(session: Session, *, auto_refresh: bool = True) -> list[dict]:
    """每家銀行每個幣別最新一筆牌告。需要時先自動更新（TTL 內不重抓）。"""
    if auto_refresh and mode() != "off":
        # 用獨立 session 更新，不 commit／rollback 呼叫端的交易（D 確認匯款時在 sessions.begin() 內呼叫）
        try:
            with Session(bind=session.get_bind()) as own:
                refresh(own)
        except Exception as error:  # noqa: BLE001 更新失敗不影響讀取舊資料
            logger.warning("bank rate refresh failed: %s", type(error).__name__)
    newest = (select(BankRateSnapshot.bank_id, BankRateSnapshot.currency,
                     func.max(BankRateSnapshot.fetched_at).label("fetched_at"))
              .group_by(BankRateSnapshot.bank_id, BankRateSnapshot.currency).subquery())
    rows = session.scalars(select(BankRateSnapshot).join(newest, (BankRateSnapshot.bank_id == newest.c.bank_id)
                                                         & (BankRateSnapshot.currency == newest.c.currency)
                                                         & (BankRateSnapshot.fetched_at == newest.c.fetched_at))
                           .order_by(BankRateSnapshot.bank_id, BankRateSnapshot.currency)).all()
    out = []
    for row in rows:
        fetched = row.fetched_at if row.fetched_at.tzinfo else row.fetched_at.replace(tzinfo=timezone.utc)
        out.append({"bank_id": row.bank_id, "currency": row.currency,
                    "spot_buy": _fmt(row.spot_buy), "spot_sell": _fmt(row.spot_sell),
                    "cash_buy": _fmt(row.cash_buy), "cash_sell": _fmt(row.cash_sell),
                    "board_time": row.board_time, "fetched_at": fetched.isoformat(),
                    "source_url": row.source_url, "is_mock": False})
    return out


def _taipei(iso: str) -> str:
    """沒有掛牌時間的來源（星展）以抓取時間顯示，轉成台北時間。"""
    return datetime.fromisoformat(iso).astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M:%S") + "（抓取時間）"


def rates_for_comparison(session: Session, currency: str) -> list[dict]:
    """轉成 compare_options 的 rate 格式：每家銀行一筆，provider 為銀行簡稱。

    只收有電匯收費資料的銀行，避免真實匯率配上模擬手續費（例如郵局只有牌告、沒有匯出收費資料）。
    """
    out = []
    for row in current_rates(session):
        info = bank(row["bank_id"]) or {}
        if row["currency"] != currency or not info.get("wire"):
            continue
        out.append({"currency": currency, "bid": row["spot_buy"], "ask": row["spot_sell"],
                    "provider": info.get("short_name", row["bank_id"]), "bank_id": row["bank_id"],
                    "source": "bank_board", "as_of": row["board_time"] or _taipei(row["fetched_at"]),
                    "fetched_at": row["fetched_at"], "is_mock": False})
    return out


def market_rate(session: Session, currency: str, *, auto_refresh: bool = True) -> dict | None:
    """給 C 的「目前市場匯率」：各銀行官網即期牌告的平均（C 決定何時換，用來看趨勢與觸發價）。

    格式相容 C 的 get_rates（currency、bid、ask、provider、source、as_of、is_mock），另外附：
    - mid：各行中價平均；best_bid／best_ask：最好的買入／賣出價與銀行；
    - banks：每家的牌告與相對中價的加碼（markup_vs_mid，賣出價 − 中價），B 用它決定在哪家換。
    抓不到任何牌告回 None（C 應退回自己的報價並標示）。
    """
    rows = [r for r in current_rates(session, auto_refresh=auto_refresh)
            if r["currency"] == currency and r.get("spot_buy") and r.get("spot_sell")]
    if not rows:
        return None
    q = Decimal("0.0001")
    buys = [Decimal(r["spot_buy"]) for r in rows]
    sells = [Decimal(r["spot_sell"]) for r in rows]
    mid = (sum(b + s for b, s in zip(buys, sells)) / (2 * len(rows))).quantize(q)
    banks_out = []
    for r, b, s in zip(rows, buys, sells):
        info = bank(r["bank_id"]) or {}
        banks_out.append({"bank_id": r["bank_id"], "name": info.get("short_name", r["bank_id"]),
                          "bid": _fmt(b), "ask": _fmt(s), "markup_vs_mid": _fmt((s - mid).quantize(q)),
                          "as_of": r["board_time"] or _taipei(r["fetched_at"])})
    best_ask = min(banks_out, key=lambda x: Decimal(x["ask"]))
    best_bid = max(banks_out, key=lambda x: Decimal(x["bid"]))
    return {"currency": currency, "bid": _fmt((sum(buys) / len(buys)).quantize(q)),
            "ask": _fmt((sum(sells) / len(sells)).quantize(q)), "mid": _fmt(mid),
            "best_ask": {"bank_id": best_ask["bank_id"], "name": best_ask["name"], "ask": best_ask["ask"]},
            "best_bid": {"bank_id": best_bid["bank_id"], "name": best_bid["name"], "bid": best_bid["bid"]},
            "provider": f"{len(rows)} 家銀行官網牌告平均", "source": "bank_board_average",
            "as_of": max(x["as_of"] for x in banks_out), "is_mock": False, "banks": banks_out}


def wire_fee_schedule(bank_id: str) -> FeeSchedule | None:
    """銀行的電匯收費（reference_data.json）轉成 FeeSchedule；沒有資料回 None（沿用模擬值）。"""
    info = bank(bank_id)
    wire = info and info.get("wire")
    if not wire:
        return None
    from dataclasses import replace
    return replace(DEFAULT_FEES, wire_fee_rate=Decimal(wire["fee_rate"]),
                   wire_fee_min_twd=Decimal(wire["fee_min_twd"]),
                   wire_fee_max_twd=Decimal(wire["fee_max_twd"]),
                   wire_cable_fee_twd=Decimal(wire["cable_fee_twd"]), is_mock=False)


# ------------------------------------------------------------------ 來源頁變動偵測

def source_urls() -> list[str]:
    urls = [b["wire"]["source_url"] for b in banks() if b.get("wire")]
    urls += [u for c in cards() for u in c.get("source_urls", [])]
    return sorted(set(urls))


def _fingerprint(url: str, page: str) -> str:
    """來源頁的比對值。有設定佐證文字（`source_evidence`）時只看那些文字是否還在頁面上，
    新聞／部落格頁的廣告與相關文章每次都不同，整頁 hash 會一直誤報；缺任何一句就視為內容變動。"""
    text = _text(page)
    evidence = reference_data().get("source_evidence", {}).get(url)
    if evidence:
        missing = [phrase for phrase in evidence if phrase not in text]
        return "evidence-ok" if not missing else "missing:" + hashlib.sha256("|".join(missing).encode()).hexdigest()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_sources(session: Session, *, fetch: Fetcher | None = None, now: datetime | None = None) -> dict:
    """讀取收費表／卡片來源頁，內容有變就標 changed（需人工重新核對 reference_data.json，不自動改數字）。"""
    fetch = fetch or _http_get
    now = now or datetime.now(timezone.utc)
    summary: dict[str, str] = {}
    for url in source_urls():
        row = session.get(ReferenceSourceCheck, url)
        try:
            digest = _fingerprint(url, fetch(url))
        except Exception:  # noqa: BLE001
            digest = None
        if digest is not None and digest.startswith("missing:"):  # 佐證文字不見了：直接標示待核對
            if row is None:
                row = ReferenceSourceCheck(source_url=url, checked_at=now)
                session.add(row)
            row.status, row.content_hash, row.checked_at, row.changed_at = "changed", digest, now, now
            summary[url] = row.status
            continue
        if row is None:
            row = ReferenceSourceCheck(source_url=url, content_hash=digest,
                                       status="first_seen" if digest else "unreachable", checked_at=now)
            session.add(row)
        elif digest is None:
            row.status, row.checked_at = "unreachable", now
        elif row.content_hash is None:  # 之前讀不到，這次第一次取得內容
            row.status, row.content_hash, row.checked_at = "first_seen", digest, now
        elif row.content_hash and digest != row.content_hash:
            row.status, row.content_hash, row.checked_at, row.changed_at = "changed", digest, now, now
        else:
            row.status = "changed" if row.status == "changed" else "unchanged"
            row.content_hash, row.checked_at = digest, now
        summary[url] = row.status
    session.commit()
    return summary


def source_status(session: Session) -> dict[str, dict]:
    out = {}
    for row in session.scalars(select(ReferenceSourceCheck)).all():
        checked = row.checked_at if row.checked_at.tzinfo else row.checked_at.replace(tzinfo=timezone.utc)
        out[row.source_url] = {"status": row.status, "checked_at": checked.isoformat()}
    return out


def catalog(session: Session) -> dict:
    """GET /reference/banks、/reference/cards 的資料：銀行、收費、最新牌告、來源狀態。"""
    rates = current_rates(session)
    checks = source_status(session)
    data = reference_data()
    bank_items = []
    for item in data["banks"]:
        wire = dict(item["wire"]) if item.get("wire") else None
        if wire:
            wire["source_check"] = checks.get(wire["source_url"])
        bank_items.append({
            "id": item["id"], "name": item["name"], "short_name": item["short_name"],
            "rates": [r for r in rates if r["bank_id"] == item["id"]],
            "rate_source_url": item.get("rate_page_url") or (item.get("rate_source") or {}).get("url"),
            "rate_auto_update": bool(item.get("rate_source")),
            "rate_unavailable_reason": item.get("rate_unavailable_reason"),
            "wire": wire,
            "wire_unavailable_reason": item.get("wire_unavailable_reason"),
        })
    card_items = [{**c, "source_checks": {u: checks.get(u) for u in c.get("source_urls", [])}}
                  for c in data["cards"]]
    last = latest_fetch(session)
    return {"checked_at": data["checked_at"], "disclaimer": data["disclaimer"],
            "verification_levels": data["verification_levels"], "banks": bank_items, "cards": card_items,
            "card_note": data.get("card_note"),
            "rates_fetched_at": last.isoformat() if last else None,
            "rates_mode": mode(), "rates_ttl_seconds": ttl_seconds()}


def main() -> int:
    """排程用：python -m app.modules.optimizer.bank_rates [--sources]"""
    from app.core.database import engine
    with Session(engine()) as session:
        print(json.dumps(refresh(session, force=True), ensure_ascii=False))
        if "--sources" in sys.argv:
            print(json.dumps(check_sources(session), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
