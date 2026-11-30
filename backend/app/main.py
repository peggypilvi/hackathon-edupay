import json

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.config import FIXTURE_PATH
from app.modules.funding.router import router as funding_router
from app.shared.contracts import DemoStatus, Envelope

app = FastAPI(title="EduPay AI Starter", version="0.1.0")
router = APIRouter(prefix="/api/v1")


@app.exception_handler(HTTPException)
async def handle_http_error(request: Request, error: HTTPException):
    return JSONResponse(
        status_code=error.status_code,
        content={"error": {"code": {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(
            error.status_code, "HTTP_ERROR"
        ), "message": error.detail}},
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


# Add owner routers here once their authenticated service contracts are ready.
app.include_router(router)
app.include_router(funding_router)
