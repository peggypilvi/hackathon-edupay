"""取得目前使用者。

與 A 相同慣例：由 D 的 session 驗證後把 UUID 放進 request.state.user_id，
API 不信任 client 自填的 user_id。D 的共用 dependency 合進 main 後改成直接引用它。
"""

from uuid import UUID

from fastapi import HTTPException, Request


def require_user_id(request: Request) -> UUID:
    user_id = getattr(request.state, "user_id", None)
    if user_id is None:
        raise HTTPException(401, {"code": "AUTHENTICATION_REQUIRED",
                                  "message": "A verified server-side user session is required."})
    try:
        return user_id if isinstance(user_id, UUID) else UUID(str(user_id))
    except ValueError as error:
        raise HTTPException(401, {"code": "INVALID_SESSION",
                                  "message": "The server-side user session is invalid."}) from error
