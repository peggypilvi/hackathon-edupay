"""F3 帳戶與模擬跨行連結（DB 存取）。計算交給 allocation/cashflow 的純函式。

模擬連結只產生合成帳戶（is_mock），不連任何真實銀行。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.funding.allocation import summarize_funding
from app.modules.funding.models import BankConnection, FinancialAccount
from app.modules.funding.money import fmt
from app.modules.funding.schemas import AccountCreate, AccountUpdate

CONSENT_DAYS = 90
MOCK_SCOPE = ["accounts:read", "balances:read"]

# 模擬銀行目錄：連結後產生的合成帳戶（external_id 固定，重複連結不會重複建立）
MOCK_BANKS: dict[str, list[dict]] = {
    "MOCK_BANK_A": [
        {"external_id": "A-TWD-01", "type": "deposit", "currency": "TWD", "balance": "320000"},
        {"external_id": "A-USD-01", "type": "fx_deposit", "currency": "USD", "balance": "3000"},
    ],
    "MOCK_BANK_B": [
        {"external_id": "B-TWD-01", "type": "deposit", "currency": "TWD", "balance": "180000"},
        {"external_id": "B-CARD-01", "type": "credit_card", "currency": "TWD", "balance": "0",
         "available_amount": "150000", "card_fee_rate": "0.015", "card_reward_rate": "0.01"},
    ],
}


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
    summary = summarize_funding(accounts, connections)
    summary["accounts"] = accounts
    summary["connections"] = connections
    summary["excluded_account_ids"] = [a["id"] for a in accounts if a["status"] != "active"]
    return summary


def _own_account(session: Session, user_id: UUID, account_id: UUID) -> FinancialAccount:
    row = session.get(FinancialAccount, account_id)
    if row is None or row.user_id != user_id:
        raise _not_found("Account")
    return row


def create_account(session: Session, user_id: UUID, payload: AccountCreate) -> dict:
    row = FinancialAccount(id=uuid4(), user_id=user_id, source="manual",
                           as_of=datetime.now(timezone.utc), **payload.model_dump())
    session.add(row)
    session.commit()
    return serialize_account(row)


def update_account(session: Session, user_id: UUID, account_id: UUID,
                   payload: AccountUpdate) -> dict:
    row = _own_account(session, user_id, account_id)
    if row.source != "manual":
        raise HTTPException(409, {"code": "READ_ONLY_ACCOUNT",
                                  "message": "Linked accounts are updated by syncing, not edited."})
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    row.as_of = datetime.now(timezone.utc)
    session.commit()
    return serialize_account(row)


def delete_account(session: Session, user_id: UUID, account_id: UUID) -> None:
    row = _own_account(session, user_id, account_id)
    if row.source != "manual":
        raise HTTPException(409, {"code": "READ_ONLY_ACCOUNT",
                                  "message": "Revoke the connection to remove linked accounts."})
    session.delete(row)
    session.commit()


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
                                    scope=MOCK_SCOPE, is_mock=True)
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
        row.as_of = now
    session.commit()
    accounts = session.scalars(select(FinancialAccount).where(
        FinancialAccount.connection_id == connection.id).order_by(FinancialAccount.external_id)).all()
    return {"connection": serialize_connection(connection),
            "accounts": [serialize_account(a, connection) for a in accounts]}


def revoke_connection(session: Session, user_id: UUID, connection_id: UUID) -> dict:
    row = session.get(BankConnection, connection_id)
    if row is None or row.user_id != user_id:
        raise _not_found("Connection")
    row.status = "revoked"  # 帳戶保留紀錄，但之後不算可用資金
    session.commit()
    return serialize_connection(row)


# --- F3/F4/F5 計算 API 的輸入組裝 ---------------------------------------------

DONE_STATUSES = {"sent", "received"}  # 已匯出／已收款的款項不再需要資金


def _today():
    """以台灣日期計算（容器時區是 UTC，跨日前後會差一天）。"""
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def market_inputs() -> tuple[list[dict], dict]:
    """匯率與付款規則。C 的 get_rates 尚未提供前，先用 fixtures/demo.json（is_mock）。"""
    import json

    from app.core.config import FIXTURE_PATH
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return fixture.get("rates", []), fixture.get("payment_rules", {})


def plan_inputs(session: Session, user_id: UUID) -> dict:
    from app.modules.payments.service import current_user_revision, get_incomes, get_obligations
    accounts, connections = funding_inputs(session, user_id)
    rates, rules = market_inputs()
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
    return data


def cashflow(session: Session, user_id: UUID, chosen_methods: dict | None = None,
             months: int = 12) -> dict:
    from app.modules.funding.cashflow import calculate_cashflow
    inputs, result = allocation_for(session, user_id)
    snapshot = {**inputs, "allocation": result, "chosen_methods": chosen_methods or {},
                "wire_business_days": inputs["rules"].get("wire_business_days", 5),
                "today": _today()}
    return calculate_cashflow(snapshot, months=months).to_dict()


def options(session: Session, user_id: UUID, obligation_id: str, offers=None) -> dict:
    from app.modules.optimizer import compare_options
    inputs, result = allocation_for(session, user_id)
    obligation = next((o for o in inputs["obligations"] if o["id"] == obligation_id), None)
    if obligation is None:
        raise _not_found("Obligation")
    return compare_options(obligation, inputs["accounts"], inputs["rates"], offers,
                           allocation=result, connections=inputs["connections"],
                           rules=inputs["rules"], today=_today(),
                           revision=inputs["revision"]).to_dict() | {"revision": inputs["revision"]}
