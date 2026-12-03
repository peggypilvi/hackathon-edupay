"""H2 HTTP adapter. Mount only after the draft migration is approved and applied."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from sqlalchemy.orm import sessionmaker

from app.core.database import engine
from app.shared.contracts import Envelope
from app.shared.models import User

from .confirmation import ConfirmationRequest
from .draft_policy import DraftRejected, RemittanceSnapshot
from .draft_service import confirm_huanan_draft, create_huanan_draft
from .draft_store import PostgresDraftStore
from .session import require_demo_user
from .transactions import TransactionProgress, transaction_progress

router = APIRouter(prefix="/huanan", tags=["huanan"])
Revision = Annotated[int, Field(strict=True, ge=1)]
OptionId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
IdempotencyKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    obligation_id: UUID
    option_id: OptionId
    expected_revision: Revision


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewed: StrictBool
    extra_confirmed: StrictBool
    idempotency_key: IdempotencyKey
    expected_revision: Revision


class DraftView(BaseModel):
    id: UUID
    obligation_id: UUID
    option_id: str
    plan_revision: int
    kind: Literal["wire"] = "wire"
    currency: str
    amount: Decimal
    new_cash_twd: Decimal
    valid_until: datetime
    recipient_name: str
    recipient_bank_code: str
    payment_reference: str
    source_document_ids: tuple[str, ...]
    status: Literal["draft", "confirmed_mock"] = "draft"
    is_mock: Literal[True] = True


class DraftResponse(BaseModel):
    draft: DraftView
    requires_extra_confirmation: bool


class ConfirmResponse(BaseModel):
    transaction: DraftView
    status: Literal["confirmed_mock"] = "confirmed_mock"
    is_mock: Literal[True] = True
    confirmed_at: datetime


def get_draft_store() -> PostgresDraftStore:
    return PostgresDraftStore(sessionmaker(engine()))


Store = Annotated[PostgresDraftStore, Depends(get_draft_store)]
DemoUser = Annotated[User, Depends(require_demo_user)]

_ERRORS = {
    "HUANAN_NOT_LINKED": (403, "請先連結模擬華南帳戶。"),
    "OBLIGATION_NOT_FOUND": (404, "找不到可用的繳費項目。"),
    "DRAFT_NOT_FOUND": (404, "找不到交易草稿。"),
    "REVIEW_REQUIRED": (400, "請完成草稿核對與額外確認。"),
    "IDEMPOTENCY_KEY_REQUIRED": (400, "缺少確認請求識別碼。"),
    "QUOTE_EXPIRED": (409, "報價已過期，請重新取得報價。"),
    "STALE_REVISION": (409, "資料版本已更新，請重新建立草稿。"),
    "STALE_SELECTION": (409, "付款方案或資金已更新，請重新選擇方案。"),
    "DRAFT_CHANGED": (409, "付款資料已更新，請重新建立草稿。"),
    "IDEMPOTENCY_CONFLICT": (409, "這個確認請求識別碼已用於不同請求。"),
    "DRAFT_ALREADY_CONFIRMED": (409, "這筆草稿已確認。"),
    "OBLIGATION_ALREADY_CONFIRMED": (409, "這筆款項已有模擬確認紀錄。"),
    "HUANAN_OPTION_NOT_SELECTED": (409, "請先選定華南付款方案。"),
    "OPTION_UNAVAILABLE": (409, "這個付款方案目前不可用。"),
    "RECIPIENT_UNVERIFIED": (409, "缺少已確認的收款資訊或文件來源。"),
    "FX_PLAN_REQUIRED": (409, "請先更新換匯計畫。"),
    "INSUFFICIENT_FUNDS": (409, "目前可用台幣不足。"),
}


def _http_error(code: str) -> HTTPException:
    status, message = _ERRORS.get(code, (409, "目前無法處理這筆草稿。"))
    return HTTPException(status, {"code": code, "message": message},
                         headers={"Cache-Control": "no-store"})


def _require_linked(user: User) -> None:
    if not user.is_mock or user.customer_status != "huanan_linked":
        raise _http_error("HUANAN_NOT_LINKED")


@router.get("/transactions")
def get_transactions(
    response: Response, user: DemoUser, store: Store,
) -> Envelope[list[TransactionProgress]]:
    _require_linked(user)
    response.headers["Cache-Control"] = "no-store"
    with store.sessions() as session:
        return Envelope(data=transaction_progress(session, user.id), revision=1)


def _view(draft_id: UUID, snapshot: RemittanceSnapshot,
          status: Literal["draft", "confirmed_mock"] = "draft") -> DraftView:
    return DraftView(
        id=draft_id, obligation_id=UUID(snapshot.obligation_id), option_id=snapshot.option_id,
        plan_revision=snapshot.revision, currency=snapshot.currency, amount=snapshot.amount,
        new_cash_twd=snapshot.new_cash_twd, valid_until=snapshot.valid_until,
        recipient_name=snapshot.recipient_name, recipient_bank_code=snapshot.recipient_bank_code,
        payment_reference=snapshot.payment_reference, source_document_ids=snapshot.source_document_ids,
        status=status,
    )


@router.post("/drafts")
def post_draft(
    payload: DraftRequest, response: Response, user: DemoUser, store: Store,
) -> Envelope[DraftResponse]:
    _require_linked(user)
    try:
        draft_id, draft = create_huanan_draft(
            store, user.id, payload.obligation_id, payload.option_id,
            expected_revision=payload.expected_revision, requires_extra_confirmation=True,
        )
    except DraftRejected as error:
        raise _http_error(error.code) from None
    response.headers["Cache-Control"] = "no-store"
    return Envelope(data=DraftResponse(
        draft=_view(draft_id, draft.snapshot),
        requires_extra_confirmation=draft.requires_extra_confirmation,
    ), revision=draft.snapshot.revision)


@router.post("/drafts/{draft_id}/confirm")
def post_confirmation(
    draft_id: UUID, payload: ConfirmRequest, response: Response, user: DemoUser, store: Store,
) -> Envelope[ConfirmResponse]:
    _require_linked(user)
    try:
        confirmed = confirm_huanan_draft(
            store, user.id, ConfirmationRequest(draft_id=draft_id, **payload.model_dump()),
        )
    except DraftRejected as error:
        raise _http_error(error.code) from None
    response.headers["Cache-Control"] = "no-store"
    return Envelope(data=ConfirmResponse(
        transaction=_view(draft_id, confirmed.snapshot, confirmed.status),
        confirmed_at=confirmed.confirmed_at,
    ), revision=confirmed.snapshot.revision)
