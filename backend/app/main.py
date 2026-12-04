import json

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.config import FIXTURE_PATH
from app.modules.huanan.draft_router import router as huanan_draft_router
from app.modules.huanan.quotes import router as huanan_quotes_router
from app.modules.huanan.session import attach_session_user, router as huanan_session_router
from app.modules.documents.router import router as documents_router
from app.modules.payments.router import router as payments_router
from app.modules.funding.router import router as funding_router
from app.modules.fx.router import router as fx_router
from app.modules.agent.router import router as agent_router
from app.shared.contracts import DemoStatus, Envelope

app = FastAPI(title="EduPay AI Starter", version="0.1.0")
router = APIRouter(prefix="/api/v1")


@app.exception_handler(HTTPException)
async def handle_http_error(request: Request, error: HTTPException):
    detail = error.detail
    if isinstance(detail, dict) and {"code", "message"} <= detail.keys():
        code = detail["code"]
        message = detail["message"]
    else:
        code = {
            400: "BAD_REQUEST",
            401: "AUTHENTICATION_REQUIRED",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "STALE_REVISION",
            413: "PAYLOAD_TOO_LARGE",
            415: "UNSUPPORTED_MEDIA_TYPE",
        }.get(error.status_code, "HTTP_ERROR")
        message = detail
    return JSONResponse(
        status_code=error.status_code,
        content={"error": {"code": code, "message": message}},
        headers=error.headers,
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, error: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "VALIDATION_ERROR", "message": "Invalid request."}},
    )


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/demo/status", tags=["demo"])
def demo_status() -> Envelope[DemoStatus]:
    return Envelope(data=DemoStatus(), revision=1)


@router.get("/dashboard", tags=["demo"])
def dashboard() -> Envelope[dict]:
    # This endpoint serves only the tracked synthetic fixture, without user data.
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return Envelope(data=fixture, revision=fixture["revision"])


router.include_router(huanan_session_router)
router.include_router(huanan_quotes_router)
app.include_router(router)
# 使用者資料端點：先由 D 的 session cookie 解析出使用者，再交給各模組的 require_user_id
session_user = [Depends(attach_session_user)]
app.include_router(documents_router, dependencies=session_user)
app.include_router(payments_router, dependencies=session_user)
app.include_router(funding_router, dependencies=session_user)
app.include_router(fx_router, dependencies=session_user)
app.include_router(agent_router, dependencies=session_user)
app.include_router(huanan_draft_router, prefix="/api/v1")  # D 的 H2 匯款草稿與 H3 交易進度
