"""B｜F3–F5 API：帳戶 CRUD、模擬跨行連結、資金總覽、資金分配、現金流、付款比較。"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.modules.funding import service
from app.modules.funding.auth import require_user_id
from app.modules.funding.schemas import (
    AccountCreate, AccountUpdate, AllocateRequest, MockConnectionRequest, SelectOptionRequest,
)
from app.shared.contracts import Envelope

router = APIRouter(prefix="/api/v1", tags=["funding"])


def _rev(session: Session, user_id: UUID) -> int:
    """帳戶／連結端點回傳 B 的資金版本；計算端點的 revision 沿用 A 的款項版本，另附 funding_revision。"""
    return service.funding_revision(session, user_id)


@router.get("/accounts")
def get_accounts(user_id: UUID = Depends(require_user_id),
                 session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    return Envelope(data=service.list_accounts(session, user_id), revision=_rev(session, user_id))


@router.post("/accounts", status_code=201)
def post_account(payload: AccountCreate, user_id: UUID = Depends(require_user_id),
                 session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.create_account(session, user_id, payload), revision=_rev(session, user_id))


@router.patch("/accounts/{account_id}")
def patch_account(account_id: UUID, payload: AccountUpdate,
                  user_id: UUID = Depends(require_user_id),
                  session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.update_account(session, user_id, account_id, payload),
                    revision=_rev(session, user_id))


@router.delete("/accounts/{account_id}")
def remove_account(account_id: UUID, user_id: UUID = Depends(require_user_id),
                   session: Session = Depends(database_session)) -> Envelope[dict]:
    plan_update = service.delete_account(session, user_id, account_id)
    return Envelope(data={"id": str(account_id), "removed": True, "plan_update": plan_update},
                    revision=_rev(session, user_id))


@router.get("/accounts/{account_id}/transactions")
def get_account_transactions(account_id: UUID, user_id: UUID = Depends(require_user_id),
                             session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.account_transactions(session, user_id, account_id),
                    revision=_rev(session, user_id))


@router.get("/connections")
def get_connections(user_id: UUID = Depends(require_user_id),
                    session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    return Envelope(data=service.list_connections(session, user_id), revision=_rev(session, user_id))


@router.post("/connections/mock", status_code=201)
def post_mock_connection(payload: MockConnectionRequest,
                         user_id: UUID = Depends(require_user_id),
                         session: Session = Depends(database_session)) -> Envelope[dict]:
    data = service.connect_mock_bank(session, user_id, payload.bank_code, payload.consent)
    return Envelope(data=data, revision=_rev(session, user_id))


@router.delete("/connections/{connection_id}")
def post_revoke(connection_id: UUID, user_id: UUID = Depends(require_user_id),
                session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.revoke_connection(session, user_id, connection_id),
                    revision=_rev(session, user_id))


@router.get("/funding/summary")
def get_summary(user_id: UUID = Depends(require_user_id),
                session: Session = Depends(database_session)) -> Envelope[dict]:
    return Envelope(data=service.funding_summary(session, user_id), revision=_rev(session, user_id))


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
    # 華南模擬優惠一起排名（不置頂）；回應帶 huanan_linked 讓前端標示是否可用
    data = service.options(session, user_id, str(obligation_id), partner_offers=True)
    return Envelope(data=data, revision=data["revision"])


@router.get("/obligations/{obligation_id}/exchange-bank")
def get_exchange_bank(obligation_id: UUID, user_id: UUID = Depends(require_user_id),
                      session: Session = Depends(database_session)) -> Envelope[dict]:
    """C 用：這筆款項的外幣在哪家銀行換（選定電匯 → 該行；沒選 → 最便宜且有帳戶的電匯銀行）。"""
    data = service.exchange_bank(session, user_id, str(obligation_id))
    return Envelope(data=data, revision=_rev(session, user_id))


@router.get("/reference/market-rate")
def get_market_rate(currency: str = "USD", user_id: UUID = Depends(require_user_id),
                    session: Session = Depends(database_session)) -> Envelope[dict | None]:
    """各銀行官網即期牌告的平均（中價、平均買賣價、最好的買賣價與各行加碼）；抓不到時 data 為 null。"""
    from app.modules.optimizer import bank_rates
    return Envelope(data=bank_rates.market_rate(session, currency.upper()), revision=_rev(session, user_id))


@router.put("/obligations/{obligation_id}/selected-option")
def put_selected_option(obligation_id: UUID, payload: SelectOptionRequest,
                        user_id: UUID = Depends(require_user_id),
                        session: Session = Depends(database_session)) -> Envelope[dict]:
    data = service.select_option(session, user_id, str(obligation_id), payload.option_id,
                                 payload.expected_revision)
    return Envelope(data=data, revision=data["plan_revision"])


@router.delete("/obligations/{obligation_id}/selected-option")
def delete_selected_option(obligation_id: UUID, user_id: UUID = Depends(require_user_id),
                           session: Session = Depends(database_session)) -> Envelope[dict]:
    plan_update = service.clear_selection(session, user_id, str(obligation_id))
    return Envelope(data={"obligation_id": str(obligation_id), "removed": True, "plan_update": plan_update},
                    revision=service.funding_revision(session, user_id))


# --- 公開參考資料：銀行牌告、電匯收費、信用卡（B：F5 的真實資料來源） ---------------

@router.get("/reference/banks")
def get_reference_banks(user_id: UUID = Depends(require_user_id),
                        session: Session = Depends(database_session)) -> Envelope[dict]:
    """銀行清單＋最新官網牌告（超過 TTL 會先自動更新）＋電匯收費與來源核對狀態。"""
    from app.modules.optimizer import bank_rates
    data = bank_rates.catalog(session)
    return Envelope(data={k: v for k, v in data.items() if k != "cards"}, revision=_rev(session, user_id))


@router.get("/reference/cards")
def get_reference_cards(user_id: UUID = Depends(require_user_id),
                        session: Session = Depends(database_session)) -> Envelope[list[dict]]:
    from app.modules.optimizer import bank_rates
    return Envelope(data=bank_rates.catalog(session)["cards"], revision=_rev(session, user_id))


@router.post("/reference/refresh")
def post_reference_refresh(user_id: UUID = Depends(require_user_id),
                           session: Session = Depends(database_session)) -> Envelope[dict]:
    """手動更新牌告（仍受 TTL 限制，避免頻繁抓取銀行網站）。"""
    from app.modules.optimizer import bank_rates
    return Envelope(data=bank_rates.refresh(session), revision=_rev(session, user_id))


@router.post("/obligations/{obligation_id}/paid")
def post_paid(obligation_id: UUID, user_id: UUID = Depends(require_user_id),
              session: Session = Depends(database_session)) -> Envelope[dict]:
    """使用者確認已付款：依選定的付款方式扣帳戶餘額，款項改為已匯出，並重新規劃其他款項。"""
    data = service.mark_paid(session, user_id, str(obligation_id))
    return Envelope(data=data, revision=_rev(session, user_id))
