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
    return session_response(user, response)
