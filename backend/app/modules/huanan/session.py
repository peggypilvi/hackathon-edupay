"""Cookie-backed demo identities for the mock banking workspace."""

from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StrictBool
from sqlalchemy.orm import Session

from app.core.database import database_session
from app.shared.contracts import Envelope
from app.shared.models import User

from .funding_zone import FundingZone, funding_zone

router = APIRouter(tags=["huanan"])
COOKIE = "edupay_demo_session"
Database = Annotated[Session, Depends(database_session)]
CookieToken = Annotated[str | None, Cookie(alias=COOKIE)]


class DemoSession(BaseModel):
    customer_status: Literal["guest", "huanan_linked"]
    is_mock: Literal[True] = True


class Consent(BaseModel):
    consent: StrictBool


def user_key(token: str) -> UUID:
    return UUID(bytes=sha256(token.encode()).digest()[:16])


def find_demo_user(database: Session, token: str | None) -> User | None:
    if token is None or len(token) != 43:
        return None
    user = database.get(User, user_key(token))
    return user if user and user.is_mock else None


def require_demo_user(database: Database, token: CookieToken = None) -> User:
    user = find_demo_user(database, token)
    if user is None:
        raise HTTPException(401, "Start a demo session first.")
    return user


def session_response(user: User, response: Response) -> Envelope[DemoSession]:
    response.headers["Cache-Control"] = "no-store"
    data = DemoSession(customer_status=user.customer_status)
    return Envelope(data=data, revision=2 if data.customer_status == "huanan_linked" else 1)


@router.get("/session")
def get_session(
    request: Request, response: Response, database: Database, token: CookieToken = None,
) -> Envelope[DemoSession]:
    user = find_demo_user(database, token)
    if user is None:
        token = token_urlsafe(32)
        user = User(id=user_key(token), customer_status="guest", is_mock=True)
        database.add(user)
        database.commit()
        response.set_cookie(
            COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https",
        )
    return session_response(user, response)


@router.post("/demo/link-huanan")
def link_huanan(
    payload: Consent, response: Response, database: Database,
    user: Annotated[User, Depends(require_demo_user)],
) -> Envelope[DemoSession]:
    if not payload.consent:
        raise HTTPException(400, "Consent is required.")
    user.customer_status = "huanan_linked"
    database.commit()
    # 同一次同意也授權 B 讀取華南帳戶（模擬 API），使用者不用再到資金頁連結一次
    from app.modules.funding.service import connect_mock_bank
    connect_mock_bank(database, user.id, "HNCB", True)
    return session_response(user, response)


def attach_session_user(request: Request, token: CookieToken = None) -> None:
    """把 cookie 對應的模擬使用者寫進 request.state.user_id，供 A/B 的 require_user_id 使用。

    沒有 cookie 時不碰資料庫、不寫入，由各模組的 require_user_id 回 401；不會自動建立使用者。
    """
    if token is None or len(token) != 43:
        return
    # 只有帶 cookie 才開 DB session；沿用 dependency override，測試可換成 SQLite
    provider = request.app.dependency_overrides.get(database_session, database_session)
    sessions = provider()
    try:
        user = find_demo_user(next(sessions), token)
    finally:
        sessions.close()
    if user is not None:
        request.state.user_id = user.id


@router.get("/huanan/funding-zone")
def get_funding_zone(
    response: Response, database: Database, user: Annotated[User, Depends(require_demo_user)],
) -> Envelope[FundingZone]:
    if user.customer_status != "huanan_linked":
        raise HTTPException(403, {"code": "HUANAN_NOT_LINKED", "message": "請先連結模擬華南帳戶。"})
    response.headers["Cache-Control"] = "no-store"
    return funding_zone(database, user.id)
