"""B｜F3–F5 API：帳戶 CRUD、模擬跨行連結、資金總覽、資金分配、現金流、付款比較。"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.modules.funding import service
from app.modules.funding.auth import require_user_id
from app.modules.funding.schemas import (
    AccountCreate, AccountUpdate, AllocateRequest, MockConnectionRequest,
)
from app.shared.contracts import Envelope

router = APIRouter(prefix="/api/v1", tags=["funding"])
REVISION = 1  # B 尚未有自己的 revision 表；整合時改用共同 revision


@router.get("/accounts")
def get_accounts(user_id: UUID = Depends(require_user_id),
                 session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    return Envelope(data=service.list_accounts(session, user_id), revision=REVISION)


@router.post("/accounts", status_code=201)
def post_account(payload: AccountCreate, user_id: UUID = Depends(require_user_id),
                 session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.create_account(session, user_id, payload), revision=REVISION)


@router.patch("/accounts/{account_id}")
def patch_account(account_id: UUID, payload: AccountUpdate,
                  user_id: UUID = Depends(require_user_id),
                  session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.update_account(session, user_id, account_id, payload),
                    revision=REVISION)


@router.delete("/accounts/{account_id}")
def remove_account(account_id: UUID, user_id: UUID = Depends(require_user_id),
                   session: Session = Depends(database_session)) -> Envelope[dict]:
    service.delete_account(session, user_id, account_id)
    return Envelope(data={"id": str(account_id), "removed": True}, revision=REVISION)


@router.get("/connections")
def get_connections(user_id: UUID = Depends(require_user_id),
                    session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    return Envelope(data=service.list_connections(session, user_id), revision=REVISION)


@router.post("/connections/mock", status_code=201)
def post_mock_connection(payload: MockConnectionRequest,
                         user_id: UUID = Depends(require_user_id),
                         session: Session = Depends(database_session)) -> Envelope[dict]:
    data = service.connect_mock_bank(session, user_id, payload.bank_code, payload.consent)
    return Envelope(data=data, revision=REVISION)


@router.delete("/connections/{connection_id}")
def post_revoke(connection_id: UUID, user_id: UUID = Depends(require_user_id),
                session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.revoke_connection(session, user_id, connection_id),
                    revision=REVISION)


@router.get("/funding/summary")
def get_summary(user_id: UUID = Depends(require_user_id),
                session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.funding_summary(session, user_id), revision=REVISION)


@router.post("/funding/allocate")
def post_allocate(payload: AllocateRequest, user_id: UUID = Depends(require_user_id),
                  session: Session = Depends(database_session)) -> Envelope[dict]:
    """款項與帳戶一律從伺服器讀，不信任 client 傳入；只接受使用者勾選的帳戶。"""
    data = service.allocate(session, user_id, payload.selected_account_ids)
    return Envelope(data=data, revision=data["revision"])


@router.get("/cashflow")
def get_cashflow(months: int = Query(12, ge=1, le=24),
                 user_id: UUID = Depends(require_user_id),
                 session: Session = Depends(database_session)) -> Envelope[dict]:
    data = service.cashflow(session, user_id, months=months)
    return Envelope(data=data, revision=data["revision"])


@router.get("/obligations/{obligation_id}/options")
def get_options(obligation_id: UUID, user_id: UUID = Depends(require_user_id),
                session: Session = Depends(database_session)) -> Envelope[dict]:
    data = service.options(session, user_id, str(obligation_id))
    return Envelope(data=data, revision=data["revision"])
