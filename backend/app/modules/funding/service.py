"""F3 帳戶與模擬跨行連結（DB 存取）。計算交給 allocation/cashflow 的純函式。

模擬連結只產生合成帳戶（is_mock），不連任何真實銀行。
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.funding.allocation import summarize_funding
from app.modules.funding.models import (
    BankConnection, FinancialAccount, FundingRevision, PaymentSelection,
)
from app.modules.funding import huanan_mock
from app.modules.funding.money import fmt
from app.modules.funding.schemas import AccountCreate, AccountUpdate

logger = logging.getLogger("edupay.funding")

CONSENT_DAYS = 90
MOCK_SCOPE = ["accounts:read", "balances:read"]

# 模擬銀行目錄：連結後產生的合成帳戶（external_id 固定，重複連結不會重複建立）
# HNCB：假設華南銀行導入 EduPay、提供帳戶 API 時會回傳的資料（模擬；欄位比手動輸入完整）
MOCK_BANKS: dict[str, list[dict]] = {
    "HNCB": huanan_mock.ACCOUNTS,
    "MOCK_BANK_A": [
        {"external_id": "A-TWD-01", "type": "deposit", "currency": "TWD", "balance": "320000",
         "nickname": "元大 台幣活存（模擬）"},
        {"external_id": "A-USD-01", "type": "fx_deposit", "currency": "USD", "balance": "3000",
         "nickname": "元大 美元活存（模擬）"},
    ],
    "MOCK_BANK_B": [
        {"external_id": "B-TWD-01", "type": "deposit", "currency": "TWD", "balance": "180000",
         "nickname": "玉山 台幣活存（模擬）"},
        {"external_id": "B-CARD-01", "type": "credit_card", "currency": "TWD", "balance": "0",
         "available_amount": "150000", "card_fee_rate": "0.015", "card_reward_rate": "0.01",
         "nickname": "玉山 信用卡（模擬）"},
    ],
}
# 跨行模擬帳戶對應到有官網牌告的真實銀行，付款比較才會列出該行電匯、既有外幣也用得上
MOCK_BANK_IDS = {"HNCB": "hncb", "MOCK_BANK_A": "yuanta", "MOCK_BANK_B": "esun"}


def funding_revision(session: Session, user_id: UUID) -> int:
    row = session.get(FundingRevision, user_id)
    return row.revision if row else 1


def _bump(session: Session, user_id: UUID) -> None:
    """在同一個交易裡把資金版本 +1（呼叫端負責 commit）。"""
    row = session.get(FundingRevision, user_id)
    if row is None:
        session.add(FundingRevision(user_id=user_id, revision=2))
    else:
        row.revision += 1


def funding_snapshot(session: Session, user_id: UUID) -> dict:
    """給 D（H2 草稿／確認）與 C：目前可用台幣與資金版本。

    available_twd 只算有效授權的存款帳戶，不含信用卡額度；版本不同代表帳戶或連結已變動。
    """
    from app.modules.funding.allocation import usable_asset_accounts
    from app.modules.funding.money import dec
    accounts, connections = funding_inputs(session, user_id)
    twd = sum((dec(a["available_amount"]) for a in usable_asset_accounts(accounts, connections)
               if a["currency"] == "TWD"), Decimal("0"))
    return {"available_twd": twd, "funding_revision": funding_revision(session, user_id)}


def lock_funding_snapshot(session: Session, user_id: UUID) -> dict:
    """給 D 的 H2 確認：在呼叫端的交易內鎖住此使用者的資金版本列，再回傳快照。

    B 的所有帳戶／連結變更都會更新同一列（_bump），所以 D 交易 commit 前，B 的變更會等待；
    D 驗證完到寫入確認之間，資金不會被改掉。呼叫端負責 commit／rollback。
    PostgreSQL 用 SELECT ... FOR UPDATE；SQLite 測試環境會忽略鎖，但邏輯相同。
    """
    from sqlalchemy.exc import IntegrityError
    row = session.get(FundingRevision, user_id, with_for_update=True)
    if row is None:
        try:
            with session.begin_nested():
                session.add(FundingRevision(user_id=user_id, revision=1))
        except IntegrityError:
            pass  # 同時有人建立了這一列，下面重新鎖定即可
        session.get(FundingRevision, user_id, with_for_update=True, populate_existing=True)
    return funding_snapshot(session, user_id)


def _not_found(what: str) -> HTTPException:
    return HTTPException(404, {"code": "NOT_FOUND", "message": f"{what} not found."})


def _money(value: Decimal | None) -> str | None:
    return None if value is None else fmt(value)


def serialize_connection(row: BankConnection) -> dict:
    return {"id": str(row.id), "bank_code": row.bank_code, "scope": row.scope,
            "status": effective_status(row),
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
            "is_mock": row.is_mock}


def effective_status(row: BankConnection, now: datetime | None = None) -> str:
    if row.status != "active" or row.expires_at is None:
        return row.status
    expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    return "expired" if expires <= (now or datetime.now(timezone.utc)) else "active"


def serialize_account(row: FinancialAccount, connection: BankConnection | None = None) -> dict:
    available = row.available_amount if row.available_amount is not None else row.balance
    status = effective_status(connection) if connection else "active"
    return {"id": str(row.id), "bank_code": row.bank_code, "type": row.type,
            "currency": row.currency, "balance": fmt(row.balance),
            "available_amount": fmt(available),
            "connection_id": str(row.connection_id) if row.connection_id else None,
            "source": row.source, "nickname": row.nickname,
            "as_of": row.as_of.isoformat() if row.as_of else None,
            "card_fee_rate": _money(row.card_fee_rate),
            "card_reward_rate": _money(row.card_reward_rate),
            "bank_id": row.bank_id, "card_product_id": row.card_product_id,
            "statement_day": row.statement_day, "payment_due_day": row.payment_due_day,
            "start_date": row.start_date.isoformat() if row.start_date else None,
            "maturity_date": row.maturity_date.isoformat() if row.maturity_date else None,
            "interest_rate": _money(row.interest_rate), "auto_renew": row.auto_renew,
            "reserved_amount": _money(row.reserved_amount), "note": row.note,
            "foreign_txn_enabled": row.foreign_txn_enabled, "avg_cost_rate": _money(row.avg_cost_rate),
            "status": status, "is_mock": row.source == "mock"}


def _connections(session: Session, user_id: UUID) -> dict[UUID, BankConnection]:
    rows = session.scalars(select(BankConnection).where(BankConnection.user_id == user_id)).all()
    return {row.id: row for row in rows}


def list_accounts(session: Session, user_id: UUID) -> list[dict]:
    connections = _connections(session, user_id)
    rows = session.scalars(
        select(FinancialAccount).where(FinancialAccount.user_id == user_id)
        .order_by(FinancialAccount.created_at, FinancialAccount.id)).all()
    return [serialize_account(r, connections.get(r.connection_id)) for r in rows]


def list_connections(session: Session, user_id: UUID) -> list[dict]:
    return [serialize_connection(c) for c in _connections(session, user_id).values()]


def funding_inputs(session: Session, user_id: UUID) -> tuple[list[dict], list[dict]]:
    """給 allocate_funds / compare_options / calculate_cashflow 用的 accounts、connections。"""
    return list_accounts(session, user_id), list_connections(session, user_id)


def funding_summary(session: Session, user_id: UUID) -> dict:
    accounts, connections = funding_inputs(session, user_id)
    summary = summarize_funding(accounts, connections, today=_today())
    summary["accounts"] = accounts
    summary["connections"] = connections
    summary["excluded_account_ids"] = [a["id"] for a in accounts if a["status"] != "active"]
    summary["funding_revision"] = funding_revision(session, user_id)
    return summary


def _own_account(session: Session, user_id: UUID, account_id: UUID) -> FinancialAccount:
    row = session.get(FinancialAccount, account_id)
    if row is None or row.user_id != user_id:
        raise _not_found("Account")
    return row


CARD_FIELDS = ("card_product_id", "card_fee_rate", "card_reward_rate", "statement_day", "payment_due_day",
               "foreign_txn_enabled")
DEPOSIT_FIELDS = ("start_date", "maturity_date", "interest_rate", "auto_renew")


def _apply_reference(values: dict, account_type: str) -> dict:
    """依類型清掉不相關欄位；選了參考卡片時，沒自己填的費率與回饋由卡片資料帶入。"""
    from app.modules.optimizer import bank_rates
    if values.get("bank_id") and bank_rates.bank(values["bank_id"]) is None:
        raise HTTPException(422, {"code": "UNKNOWN_BANK", "message": "找不到這家銀行的參考資料。"})
    if account_type != "credit_card":
        for key in CARD_FIELDS:
            values[key] = None
    if account_type != "savings":
        for key in DEPOSIT_FIELDS:
            if key == "interest_rate" and account_type in {"deposit", "fx_deposit"}:
                continue  # 活存也有利率（估機會成本用）
            values[key] = None
    if account_type in {"credit_card", "deposit"} or values.get("currency") == "TWD":
        values["avg_cost_rate"] = None  # 只有外幣帳戶／外幣定存有平均成本
    if account_type == "credit_card" and values.get("card_product_id"):
        product = bank_rates.card(values["card_product_id"])
        if product is None:
            raise HTTPException(422, {"code": "UNKNOWN_CARD", "message": "找不到這張卡的參考資料。"})
        if values.get("card_fee_rate") is None and product.get("overseas_fee_rate"):
            values["card_fee_rate"] = Decimal(product["overseas_fee_rate"])
        if values.get("card_reward_rate") is None and product.get("reward_rate"):
            values["card_reward_rate"] = Decimal(product["reward_rate"])
        values["bank_id"] = values.get("bank_id") or product["bank_id"]
    return values


def create_account(session: Session, user_id: UUID, payload: AccountCreate) -> dict:
    values = _apply_reference(payload.model_dump(), payload.type)
    row = FinancialAccount(id=uuid4(), user_id=user_id, source="manual",
                           as_of=datetime.now(timezone.utc), **values)
    session.add(row)
    _bump(session, user_id)
    session.commit()
    return serialize_account(row) | {"plan_update": notify_funding_changed(session, user_id)}


def update_account(session: Session, user_id: UUID, account_id: UUID,
                   payload: AccountUpdate) -> dict:
    row = _own_account(session, user_id, account_id)
    if row.source != "manual":
        raise HTTPException(409, {"code": "READ_ONLY_ACCOUNT",
                                  "message": "Linked accounts are updated by syncing, not edited."})
    changes = payload.model_dump(exclude_unset=True)
    if "card_product_id" in changes and changes["card_product_id"] != row.card_product_id:
        # 換卡：沒一起指定的費率改用新卡片的參考值
        changes.setdefault("card_fee_rate", None)
        changes.setdefault("card_reward_rate", None)
    keys = CARD_FIELDS + DEPOSIT_FIELDS + ("bank_id", "avg_cost_rate")
    merged = {key: getattr(row, key) for key in keys} | changes | {"currency": row.currency}
    merged = _apply_reference(merged, row.type)
    for key, value in (changes | {k: merged[k] for k in keys}).items():
        setattr(row, key, value)
    if row.start_date and row.maturity_date and row.maturity_date < row.start_date:
        raise HTTPException(422, {"code": "INVALID_DATES", "message": "到期日不能早於起存日。"})
    row.as_of = datetime.now(timezone.utc)
    _bump(session, user_id)
    session.commit()
    return serialize_account(row) | {"plan_update": notify_funding_changed(session, user_id)}


def delete_account(session: Session, user_id: UUID, account_id: UUID) -> dict:
    row = _own_account(session, user_id, account_id)
    if row.source != "manual":
        raise HTTPException(409, {"code": "READ_ONLY_ACCOUNT",
                                  "message": "Revoke the connection to remove linked accounts."})
    session.delete(row)
    _bump(session, user_id)
    session.commit()
    return notify_funding_changed(session, user_id)


def connect_mock_bank(session: Session, user_id: UUID, bank_code: str, consent: bool) -> dict:
    if not consent:
        raise HTTPException(400, {"code": "CONSENT_REQUIRED", "message": "Consent is required."})
    catalog = MOCK_BANKS.get(bank_code)
    if catalog is None:
        raise _not_found("Mock bank")
    now = datetime.now(timezone.utc)
    connection = session.scalar(select(BankConnection).where(
        BankConnection.user_id == user_id, BankConnection.bank_code == bank_code))
    if connection is None:
        connection = BankConnection(id=uuid4(), user_id=user_id, bank_code=bank_code,
                                    scope=huanan_mock.SCOPES if bank_code == huanan_mock.BANK_CODE else MOCK_SCOPE,
                                    is_mock=True)
        session.add(connection)
    connection.status = "active"  # 重新授權
    connection.expires_at = now + timedelta(days=CONSENT_DAYS)
    connection.last_synced_at = now
    session.flush()
    existing = {a.external_id: a for a in session.scalars(select(FinancialAccount).where(
        FinancialAccount.connection_id == connection.id)).all()}
    for spec in catalog:
        row = existing.get(spec["external_id"])
        if row is None:
            row = FinancialAccount(id=uuid4(), user_id=user_id, bank_code=bank_code,
                                   connection_id=connection.id, source="mock",
                                   external_id=spec["external_id"])
            session.add(row)
        row.type = spec["type"]
        row.currency = spec["currency"]
        row.balance = Decimal(spec["balance"])
        row.available_amount = Decimal(spec["available_amount"]) if "available_amount" in spec else None
        row.card_fee_rate = Decimal(spec["card_fee_rate"]) if "card_fee_rate" in spec else None
        row.card_reward_rate = Decimal(spec["card_reward_rate"]) if "card_reward_rate" in spec else None
        row.nickname = spec.get("nickname")
        row.bank_id = MOCK_BANK_IDS.get(bank_code)
        row.statement_day = spec.get("statement_day")
        row.payment_due_day = spec.get("payment_due_day")
        row.start_date = date.fromisoformat(spec["start_date"]) if "start_date" in spec else None
        row.maturity_date = date.fromisoformat(spec["maturity_date"]) if "maturity_date" in spec else None
        row.interest_rate = Decimal(spec["interest_rate"]) if "interest_rate" in spec else None
        row.auto_renew = spec.get("auto_renew")
        row.reserved_amount = Decimal(spec["reserved_amount"]) if "reserved_amount" in spec else None
        row.avg_cost_rate = Decimal(spec["avg_cost_rate"]) if "avg_cost_rate" in spec else None
        row.foreign_txn_enabled = spec.get("foreign_txn_enabled")
        row.as_of = now
    _bump(session, user_id)
    session.commit()
    accounts = session.scalars(select(FinancialAccount).where(
        FinancialAccount.connection_id == connection.id).order_by(FinancialAccount.external_id)).all()
    return {"connection": serialize_connection(connection),
            "accounts": [serialize_account(a, connection) for a in accounts],
            "profile": huanan_mock.profile() if bank_code == huanan_mock.BANK_CODE else None,
            "plan_update": notify_funding_changed(session, user_id)}


def account_transactions(session: Session, user_id: UUID, account_id: UUID) -> dict:
    """連結帳戶的交易明細（華南模擬 API）；手動帳戶沒有明細。"""
    row = _own_account(session, user_id, account_id)
    items = huanan_mock.transactions(row.external_id) if row.bank_code == huanan_mock.BANK_CODE else []
    return {"account_id": str(row.id), "transactions": items, "is_mock": True,
            "source": huanan_mock.PROVIDER if items else None,
            "note": None if items else "手動帳戶或這家模擬銀行沒有交易明細。"}


def revoke_connection(session: Session, user_id: UUID, connection_id: UUID) -> dict:
    row = session.get(BankConnection, connection_id)
    if row is None or row.user_id != user_id:
        raise _not_found("Connection")
    row.status = "revoked"  # 帳戶保留紀錄，但之後不算可用資金
    _bump(session, user_id)
    session.commit()
    return serialize_connection(row) | {"plan_update": notify_funding_changed(session, user_id)}


def notify_funding_changed(session: Session, user_id: UUID) -> dict:
    """資金已 commit 後通知 C 重新規劃（ARCHITECTURE：B 修改帳戶後提交 DB，再呼叫 C 的 replan）。

    重規劃失敗不回滾帳戶變更，只回 status=failed，畫面顯示「計畫待更新」並可到 AI 通知頁重試。
    """
    selections = refresh_selections(session, user_id)
    return _replan(session, user_id, "funding_changed") | {"selections": selections}


def notify_selection_changed(session: Session, user_id: UUID) -> dict:
    """選定或取消付款方案（已 commit）後通知 C：換匯銀行、要不要換匯都可能跟著變（DECISIONS「C 回覆」）。"""
    return _replan(session, user_id, "selection_changed")


def _replan(session: Session, user_id: UUID, event_type: str) -> dict:
    from app.modules.agent.orchestrator import replan
    from app.modules.payments.service import current_user_revision, get_obligations

    # 還沒有待付款項時沒有計畫可重算；不送事件，避免產生空的計畫與通知
    if not any(o["status"] not in DONE_STATUSES for o in get_obligations(user_id, session)):
        return {"status": "skipped", "reason": "NO_OPEN_OBLIGATIONS"}
    event = {"event_id": str(uuid4()), "type": event_type,
             "expected_revision": current_user_revision(session, user_id)}
    try:
        result = replan(session, user_id, event)
    except Exception as error:  # noqa: BLE001 B 的變更已生效，重規劃失敗只回報
        session.rollback()
        code = error.detail.get("code") if isinstance(error, HTTPException) \
            and isinstance(error.detail, dict) else type(error).__name__
        logger.warning("%s replan failed user=%s code=%s", event_type, user_id, code)
        return {"status": "failed", "event_id": event["event_id"], "error_code": code}
    return {"status": "updated", "event_id": event["event_id"], "run_id": result.get("run_id"),
            "changed_fields": result.get("changed_fields", [])}


# --- F3/F4/F5 計算 API 的輸入組裝 ---------------------------------------------

DONE_STATUSES = {"sent", "received"}  # 已匯出／已收款的款項不再需要資金


def _today():
    """以台灣日期計算（容器時區是 UTC，跨日前後會差一天）。"""
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def market_inputs(session: Session | None = None, user_id: UUID | None = None) -> tuple[list[dict], dict]:
    """匯率用 C 的 get_rates（含該使用者的示範匯率事件），付款規則仍讀 fixtures/demo.json。

    和 C 的換匯計畫、AI 通知用同一份報價，避免頁面之間匯率不一致。
    """
    import json

    from app.core.config import FIXTURE_PATH
    from app.modules.fx.rates import get_rates
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return get_rates(session=session, user_id=user_id), fixture.get("payment_rules", {})


def plan_inputs(session: Session, user_id: UUID) -> dict:
    from app.modules.payments.service import current_user_revision, get_incomes, get_obligations
    accounts, connections = funding_inputs(session, user_id)
    rates, rules = market_inputs(session, user_id)
    obligations = [o for o in get_obligations(user_id, session) if o["status"] not in DONE_STATUSES]
    return {"obligations": obligations, "incomes": get_incomes(user_id, session),
            "accounts": accounts, "connections": connections, "rates": rates, "rules": rules,
            "revision": current_user_revision(session, user_id)}


def allocation_for(session: Session, user_id: UUID, selected_account_ids=None) -> tuple[dict, object]:
    from app.modules.funding.allocation import allocate_funds
    inputs = plan_inputs(session, user_id)
    result = allocate_funds(inputs["obligations"], inputs["accounts"], inputs["rates"],
                            connections=inputs["connections"],
                            selected_account_ids=selected_account_ids,
                            revision=inputs["revision"])
    return inputs, result


def allocate(session: Session, user_id: UUID, selected_account_ids=None) -> dict:
    inputs, result = allocation_for(session, user_id, selected_account_ids)
    data = result.to_dict()
    data["net_amounts"] = {k: fmt(v) for k, v in result.net_amounts.items()}
    data["revision"] = inputs["revision"]
    data["funding_revision"] = funding_revision(session, user_id)
    return data


def cashflow(session: Session, user_id: UUID, chosen_methods: dict | None = None,
             months: int = 12) -> dict:
    from app.modules.funding.cashflow import calculate_cashflow
    inputs, result = allocation_for(session, user_id)
    if chosen_methods is None:  # 預設用使用者在付款比較選定的方式（信用卡會落在還款月）
        chosen_methods = {oid: sel["method"] for oid, sel in get_selections(session, user_id).items()}
    fx_plan = _saved_fx_plan(session, user_id, inputs["revision"])
    from app.modules.optimizer.costs import card_label
    cards_by_name = {card_label(a): a for a in inputs["accounts"] if a["type"] == "credit_card"}
    card_schedules = {oid: {"statement_day": card.get("statement_day"),
                            "payment_due_day": card.get("payment_due_day")}
                      for oid, sel in get_selections(session, user_id).items()
                      if sel["method"] == "card" and (card := cards_by_name.get(sel["provider"]))}
    snapshot = {**inputs, "allocation": result, "chosen_methods": chosen_methods,
                "wire_business_days": inputs["rules"].get("wire_business_days", 5),
                "today": _today(), "fx_steps": fx_plan.pop("steps"), "card_schedules": card_schedules}
    data = calculate_cashflow(snapshot, _fx_ranges(inputs["rates"]), months=months).to_dict()
    if fx_plan["used"]:
        data["assumptions"].append("換匯依 C 已儲存的換匯計畫分批付出台幣；未排入步驟的部分仍在匯出月換")
    elif fx_plan["stale"]:
        data["assumptions"].append("換匯計畫已過期（款項有更新），暫以匯出月一次換匯估算；請到 AI 通知頁重新規劃")
    return data | {"funding_revision": funding_revision(session, user_id), "fx_plan": fx_plan,
                   "rates": [{k: r.get(k) for k in ("currency", "bid", "ask", "provider", "source",
                                                     "as_of", "is_mock")} for r in inputs["rates"]]}


def _fx_ranges(rates: list[dict]) -> dict[str, dict]:
    """C 的歷史波動區間（含目前報價），給現金流換台幣上下限；和 C 的資金檢查用同一個區間。"""
    from app.modules.fx.service import ranges_for
    return {c: {"low": r["low"], "high": r["high"]}
            for c, r in ranges_for(rates).items() if r.get("low") and r.get("high")}


def _saved_fx_plan(session: Session, user_id: UUID, revision: int) -> dict:
    """C 已儲存的換匯步驟。計畫的款項版本和目前不同就不採用（避免依舊款項排換匯）。"""
    from app.modules.fx.service import get_fx_steps, latest_plan_rows
    rows = latest_plan_rows(session, user_id)
    if not rows:
        return {"used": False, "stale": False, "steps": [], "revision": None, "risk_profile": None}
    stale = any(r.revision != revision for r in rows)
    steps = [] if stale else get_fx_steps(session, user_id)
    return {"used": bool(steps), "stale": stale, "steps": steps, "revision": rows[0].revision,
            "risk_profile": rows[0].risk_profile, "step_count": len(steps)}


def _partner_offers(session: Session, user_id: UUID, obligation: dict) -> tuple[list[dict], bool]:
    """D 的華南模擬優惠（與 /huanan/quotes 同一來源），及使用者是否已連結華南。

    優惠只作為比較項目、照成本排名，不置頂；未連結者也看得到，但標示需連結才能使用。
    """
    from app.modules.huanan import quotes  # 用 D 模組的時鐘與優惠規則，避免兩邊不一致
    from app.shared.models import User
    user = session.get(User, user_id)
    linked = bool(user and user.customer_status == "huanan_linked")
    offers = quotes.mock_offers(quotes.datetime.now(quotes.TAIPEI)) \
        if obligation["currency"] == "USD" else []
    return offers, linked


def options(session: Session, user_id: UUID, obligation_id: str, offers=None, *,
            partner_offers: bool = False) -> dict:
    """offers 由呼叫端（D 的 quote）帶入；partner_offers=True 時改由 B 自己向 D 取華南優惠。

    partner_offers 的顯示規則（DECISIONS「付款比較的華南方案顯示規則」）：
    - 已連結華南：華南方案和其他方案一起依成本排名。
    - 未連結：排名只含目前能用的方案；華南比其中最便宜的還便宜時，另放在 partner_offer 當作誘因。
    """
    from app.modules.funding.money import dec
    from app.modules.optimizer import compare_options
    inputs, result = allocation_for(session, user_id)
    obligation = next((o for o in inputs["obligations"] if o["id"] == obligation_id), None)
    if obligation is None:
        raise _not_found("Obligation")

    from app.modules.optimizer import bank_rates
    rates, wire_fees, boards = _comparison_rates(session, inputs["rates"], obligation["currency"])
    market = market_context(inputs["obligations"], inputs["accounts"], result.net_amounts,
                            obligation["currency"], [r for r in rates if r.get("source") == "bank_board"], boards)
    products = {c["id"]: c for c in bank_rates.cards()}
    hncb = next((r for r in rates if r.get("bank_id") == "hncb"), None)

    def rebase(items):
        """D 的華南優惠原本以示範匯率為基準；抓得到華南官網牌告時改以華南牌告為基準。"""
        if not items or hncb is None:
            return items
        return [{**o, "base_provider": hncb["provider"]} for o in items]

    def compare(with_offers):
        return compare_options(obligation, inputs["accounts"], rates, rebase(with_offers),
                               allocation=result, connections=inputs["connections"],
                               rules=inputs["rules"], wire_fees=wire_fees, today=_today(),
                               revision=inputs["revision"], existing_fx=market["existing_fx"],
                               card_rate=market["card_rate"], card_products=products).to_dict()

    meta = {"revision": inputs["revision"], "funding_revision": funding_revision(session, user_id)}
    if not partner_offers or offers is not None:
        return compare(offers) | meta

    offers, linked = _partner_offers(session, user_id, obligation)
    meta["huanan_linked"] = linked
    meta["selection"] = get_selection(session, user_id, obligation_id)
    if linked or not offers:
        return _mark_stale(compare(offers or None) | meta | {"partner_offer": None})

    usable = compare(None)
    with_partner = compare(offers)
    partner = next((o for o in with_partner["eligible_options"] if o["offer_applied"]), None)
    best = usable["eligible_options"][0] if usable["eligible_options"] else None
    upsell = None
    if partner and (best is None or dec(partner["cost_twd"]) < dec(best["cost_twd"])):
        partner = {**partner, "rank": None, "delta_vs_best_twd": None}
        savings = dec(best["cost_twd"]) - dec(partner["cost_twd"]) if best else None
        upsell = {"option": partner, "savings_twd": fmt(savings) if savings is not None else None,
                  "requires_link": True}
    return _mark_stale(usable | meta | {"partner_offer": upsell})


def _comparison_rates(session: Session, base_rates: list[dict], currency: str) -> tuple[list[dict], dict, list[dict]]:
    """電匯用的報價與各行收費，以及所有抓得到的官網牌告（含沒有收費資料的郵局，用來估中價）。

    有官網牌告時只用真實銀行報價比較電匯，不再列 C 的示範匯率（避免示範價比真實便宜而排第一）；
    完全抓不到（離線、測試）才退回 C 的報價。
    """
    from app.modules.optimizer import bank_rates
    real = bank_rates.rates_for_comparison(session, currency)
    boards = [r for r in bank_rates.current_rates(session, auto_refresh=False) if r["currency"] == currency]
    wire_fees = {}
    for rate in real:
        schedule = bank_rates.wire_fee_schedule(rate["bank_id"])
        if schedule is not None:
            wire_fees[rate["provider"]] = schedule
    base = [r for r in base_rates if r.get("currency") == currency]
    return (real if real else base), wire_fees, boards


def market_context(obligations: list[dict], accounts: list[dict], net_amounts: dict, currency: str,
                   wire_rates: list[dict], boards: list[dict]) -> dict:
    """既有外幣估值、信用卡估算匯率（純函式，方便測試）。

    - 既有外幣：之後還要付的這個幣別總額＞目前持有（活存＋已到期定存）→ 用「買回成本」（最低銀行賣出價）；
      否則用「賣回台幣」（最高銀行買入價）。所有方案用同一個值。
    - 信用卡：用各銀行牌告中價的平均估國際組織清算匯率。
    """
    from app.modules.funding.money import dec
    asks = [dec(r["ask"]) for r in wire_rates if r.get("ask")] + \
        [dec(r["spot_sell"]) for r in boards if r.get("spot_sell")]
    bids = [dec(r["bid"]) for r in wire_rates if r.get("bid")] + \
        [dec(r["spot_buy"]) for r in boards if r.get("spot_buy")]
    need = sum((dec(net_amounts.get(o["id"], o.get("gross_amount", 0))) for o in obligations
                if o.get("currency") == currency), Decimal("0"))
    holding = sum((dec(a.get("available_amount") or a.get("balance")) - dec(a.get("reserved_amount") or 0)
                   for a in accounts if a.get("currency") == currency and a.get("type") == "fx_deposit"
                   and a.get("status") in (None, "active")), Decimal("0"))
    existing = None
    spread = fmt(min(asks) - max(bids)) if asks and bids else None
    if asks and bids:
        if need > holding:
            existing = {"rate": fmt(min(asks)), "basis": "replacement", "spread": spread,
                        "source": "之後還要再買這個幣別，所以用「重新買回」的成本估：各銀行最低賣出價"}
        else:
            existing = {"rate": fmt(max(bids)), "basis": "sell_back", "spread": spread,
                        "source": "外幣用不完，所以用「賣回台幣」能拿到的錢估：各銀行最高買入價"}
    card_rate = None
    mids = [(dec(r["spot_buy"]) + dec(r["spot_sell"])) / 2 for r in boards if r.get("spot_buy") and r.get("spot_sell")]
    if mids:
        mid = (sum(mids) / len(mids)).quantize(Decimal("0.0001"))
        card_rate = {"mid": fmt(mid), "source": f"{len(mids)} 家銀行牌告中價平均（估國際組織清算匯率）",
                     "as_of": max((r.get("board_time") or r.get("fetched_at") or "") for r in boards) or None,
                     "is_mock": False}
    return {"existing_fx": existing, "card_rate": card_rate}


def _mark_stale(data: dict) -> dict:
    """已選方案若不在目前可行清單（費率、資金或資格變了），標示需重新選擇。"""
    selection = data.get("selection")
    if selection is not None:
        current = {o["id"]: o for o in data["eligible_options"]}
        option = current.get(selection["option_id"])
        selection["stale"] = option is None or option["cost_twd"] != selection["cost_twd"]
    return data


# --- 選定付款方案（給 A 的最晚匯出日、D 的 H2 草稿、B 的現金流） --------------

def serialize_selection(row: PaymentSelection) -> dict:
    return {"obligation_id": str(row.obligation_id), "option_id": row.option_id,
            "method": row.method, "provider": row.provider,
            "cost_twd": fmt(row.cost_twd), "new_cash_twd": fmt(row.new_cash_twd),
            "arrival_business_days": row.arrival_business_days,
            "latest_send_date": row.latest_send_date, "offer_applied": row.offer_applied,
            "option": row.option, "bank_id": (row.option or {}).get("bank_id"),
            "plan_revision": row.plan_revision,
            "funding_revision": row.funding_revision,
            "selected_at": row.selected_at.isoformat() if row.selected_at else None}


def get_selections(session: Session, user_id: UUID) -> dict[str, dict]:
    rows = session.scalars(select(PaymentSelection).where(PaymentSelection.user_id == user_id)).all()
    return {str(r.obligation_id): serialize_selection(r) for r in rows}


def get_selection(session: Session, user_id: UUID, obligation_id) -> dict | None:
    """A／D 用：取得某筆款項選定的方案；沒選過回 None。"""
    row = session.get(PaymentSelection, (user_id, UUID(str(obligation_id))))
    return serialize_selection(row) if row else None


def exchange_bank(session: Session, user_id: UUID, obligation_id: str) -> dict:
    """給 C：這筆款項的外幣要在哪家銀行換（C 的換匯批次都在這家買，最後也從這家匯出）。

    - 使用者選了電匯且選擇仍有效 → 那家銀行（source="selected"）。
    - 選了信用卡／第三方支付 → needs_fx=False：刷卡以清算日匯率計價，不需要事先換匯。
    - 沒選或選擇已過期 → 目前比較中最便宜、使用者有帳戶的電匯銀行（source="cheapest"）。
    回傳該行目前的牌告與相對市場中價的加碼，C 可用「市場價 + 加碼」估每一批的成本。
    """
    from app.modules.optimizer import bank_rates
    data = options(session, user_id, obligation_id, partner_offers=True)
    selection = data.get("selection")
    chosen, source = None, None
    if selection and not selection.get("stale"):
        if selection["method"] != "wire":
            return {"obligation_id": obligation_id, "needs_fx": False, "method": selection["method"],
                    "bank_id": None, "source": "selected",
                    "reason": "選定的付款方式不需要事先換匯（刷卡以清算日匯率計價）。"}
        chosen = next((o for o in data["eligible_options"] if o["id"] == selection["option_id"]), None)
        source = "selected"
    if chosen is None:
        chosen = next((o for o in data["eligible_options"] if o["method"] == "wire" and o.get("bank_id")), None)
        source = "cheapest"
    if chosen is None or not chosen.get("bank_id"):
        return {"obligation_id": obligation_id, "needs_fx": True, "method": "wire", "bank_id": None,
                "source": None, "reason": "沒有可用的電匯銀行牌告（離線或使用者在有牌告的銀行都沒有帳戶）。"}
    currency = next(o["currency"] for o in plan_inputs(session, user_id)["obligations"] if o["id"] == obligation_id)
    market = bank_rates.market_rate(session, currency, auto_refresh=False)
    board = next((b for b in (market or {}).get("banks", []) if b["bank_id"] == chosen["bank_id"]), None)
    return {"obligation_id": obligation_id, "needs_fx": True, "method": "wire", "source": source,
            "bank_id": chosen["bank_id"], "name": (bank_rates.bank(chosen["bank_id"]) or {}).get("short_name"),
            "option_id": chosen["id"], "offer_applied": chosen.get("offer_applied", False),
            "ask": board["ask"] if board else None, "bid": board["bid"] if board else None,
            "markup_vs_mid": board["markup_vs_mid"] if board else None,
            "market_mid": market["mid"] if market else None, "as_of": board["as_of"] if board else None}


def select_option(session: Session, user_id: UUID, obligation_id: str, option_id: str,
                  expected_revision: int) -> dict:
    """伺服器重算方案後才存：client 只能指定 option_id，金額與到帳日一律以重算結果為準。"""
    data = options(session, user_id, obligation_id, partner_offers=True)
    if data["revision"] != expected_revision:
        raise HTTPException(409, {"code": "STALE_REVISION",
                                  "message": "款項已更新，請重新整理付款方案後再選擇。"})
    option = next((o for o in data["eligible_options"] if o["id"] == option_id), None)
    if option is None:
        raise HTTPException(409, {"code": "OPTION_UNAVAILABLE",
                                  "message": "這個方案目前不可用，請重新整理後再選擇。"})
    key = (user_id, UUID(obligation_id))
    row = session.get(PaymentSelection, key)
    if row is None:
        row = PaymentSelection(user_id=user_id, obligation_id=key[1])
        session.add(row)
    _write_selection(row, option, data)
    row.selected_at = datetime.now(timezone.utc)
    session.commit()
    return serialize_selection(row) | {"plan_update": notify_selection_changed(session, user_id)}


def _write_selection(row: PaymentSelection, option: dict, data: dict) -> None:
    row.option_id = option["id"]
    row.method = option["method"]
    row.provider = option["provider"]
    row.cost_twd = Decimal(option["cost_twd"])
    row.new_cash_twd = Decimal(option["new_cash_twd"])
    row.arrival_business_days = int(option["arrival_business_days"])
    row.latest_send_date = option["latest_send_date"]
    row.offer_applied = bool(option["offer_applied"])
    row.option = option
    row.plan_revision = data["revision"]
    row.funding_revision = data["funding_revision"]


def refresh_selections(session: Session, user_id: UUID) -> dict:
    """資金變動後重新驗證已選方案（呼叫端已 commit 資金變更）。

    同一方案仍可用、款項版本沒變：更新快照的成本與 funding_revision，讓 A 的最晚匯出日和
    D 的草稿繼續沿用；不再可用或款項已變：保留舊快照，A／B 都會視為過期、請使用者重選。
    """
    rows = session.scalars(select(PaymentSelection).where(PaymentSelection.user_id == user_id)).all()
    kept, expired = 0, 0
    for row in rows:
        try:
            data = options(session, user_id, str(row.obligation_id), partner_offers=True)
        except HTTPException:  # 款項已不存在或已匯出
            expired += 1
            continue
        option = next((o for o in data["eligible_options"] if o["id"] == row.option_id), None)
        if option is None or data["revision"] != row.plan_revision:
            expired += 1
            continue
        _write_selection(row, option, data)
        kept += 1
    if kept:
        session.commit()
    return {"kept": kept, "expired": expired}


def clear_selection(session: Session, user_id: UUID, obligation_id: str, *,
                    notify: bool = True) -> dict | None:
    """取消選定方案。預設 commit 並送 `selection_changed` 給 C。

    notify=False：只刪除並 flush，不 commit、不通知，由呼叫端在自己的交易裡 commit 並負責重規劃
    （A 刪除款項時用，讓刪除在同一個交易內完成、只重規劃一次）。
    """
    row = session.get(PaymentSelection, (user_id, UUID(obligation_id)))
    if row is None:
        return None
    session.delete(row)
    if not notify:
        session.flush()
        return None
    session.commit()
    return notify_selection_changed(session, user_id)


# ---------------------------------------------------------------- 使用者確認已付款

def mark_paid(session: Session, user_id: UUID, obligation_id: str) -> dict:
    """使用者確認這筆已付款：依選定的付款方式扣帳戶餘額，款項改為已匯出（sent）。

    - 既有外幣：扣分配給這筆款項的同幣別帳戶（最多到方案用掉的 existing_fx_used）。
    - 這次要拿出的台幣（new_cash_twd）：信用卡扣該卡可用額度；其他方式扣付款銀行的台幣帳戶，
      不夠再扣其他台幣帳戶。
    扣款、改狀態、資金版本 +1 在同一個交易，commit 後通知 C 重新規劃。
    """
    from app.modules.documents.models import PaymentObligation
    from app.modules.funding.allocation import usable_asset_accounts
    from app.modules.funding.money import dec
    from app.modules.optimizer.costs import card_label

    row = session.scalar(select(PaymentObligation).where(
        PaymentObligation.id == UUID(obligation_id), PaymentObligation.user_id == user_id).with_for_update())
    if row is None:
        raise _not_found("Obligation")
    if row.status in DONE_STATUSES:
        raise HTTPException(409, {"code": "ALREADY_PAID", "message": "這筆已標記為已付款。"})
    selection = get_selection(session, user_id, obligation_id)
    if selection is None:
        raise HTTPException(409, {"code": "SELECTION_REQUIRED", "message": "請先在付款方案選定付款方式。"})

    option = selection.get("option") or {}
    inputs, result = allocation_for(session, user_id)
    accounts_by_id = {str(a.id): a for a in session.scalars(
        select(FinancialAccount).where(FinancialAccount.user_id == user_id)).all()}
    deductions: list[dict] = []

    def take(account: FinancialAccount, amount: Decimal) -> None:
        account.balance = dec(account.balance) - amount
        if account.available_amount is not None:
            account.available_amount = dec(account.available_amount) - amount
        account.as_of = datetime.now(timezone.utc)
        deductions.append({"account_id": str(account.id), "name": account.nickname or account.bank_code,
                           "currency": account.currency, "amount": fmt(amount)})

    # 1. 既有外幣
    fx_left = dec((option.get("fee_breakdown") or {}).get("existing_fx_used") or 0)
    for alloc in result.allocations:
        if fx_left <= 0:
            break
        if alloc.obligation_id != obligation_id or alloc.account_id not in accounts_by_id:
            continue
        amount = min(alloc.amount, fx_left)
        take(accounts_by_id[alloc.account_id], amount)
        fx_left -= amount

    # 2. 這次要拿出的台幣
    twd_left = dec(selection.get("new_cash_twd") or 0)
    if twd_left > 0 and selection.get("method") == "card":
        card = next((a for a in accounts_by_id.values() if a.type == "credit_card"
                     and card_label({"nickname": a.nickname, "bank_code": a.bank_code}) == selection.get("provider")),
                    None)
        if card is not None:
            card.available_amount = dec(card.available_amount if card.available_amount is not None
                                        else card.balance) - twd_left
            card.as_of = datetime.now(timezone.utc)
            deductions.append({"account_id": str(card.id), "name": card.nickname or card.bank_code,
                               "currency": card.currency, "amount": fmt(twd_left), "credit": True})
            twd_left = Decimal("0")
    elif twd_left > 0:
        usable = [a for a in usable_asset_accounts(inputs["accounts"], inputs["connections"])
                  if a["currency"] == "TWD" and a["id"] in accounts_by_id]
        bank = option.get("bank_id")
        usable.sort(key=lambda a: (a.get("bank_id") != bank, -dec(a.get("available_amount") or a["balance"])))
        for item in usable:
            if twd_left <= 0:
                break
            account = accounts_by_id[item["id"]]
            spendable = dec(account.available_amount if account.available_amount is not None else account.balance) \
                - dec(account.reserved_amount or 0)
            amount = min(max(spendable, Decimal("0")), twd_left)
            if amount > 0:
                take(account, amount)
                twd_left -= amount

    row.status = "sent"
    row.revision += 1
    _bump(session, user_id)
    session.commit()
    return {"obligation_id": obligation_id, "status": "sent", "deductions": deductions,
            "unfunded_twd": fmt(twd_left) if twd_left > 0 else None,
            "plan_update": notify_funding_changed(session, user_id)}
