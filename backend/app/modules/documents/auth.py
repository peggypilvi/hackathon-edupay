from uuid import UUID

from fastapi import HTTPException, Request


def require_user_id(request: Request) -> UUID:
    user_id = getattr(request.state, "user_id", None)
    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "AUTHENTICATION_REQUIRED",
                "message": "A verified server-side user session is required.",
            },
        )
    try:
        return user_id if isinstance(user_id, UUID) else UUID(str(user_id))
    except ValueError as error:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "INVALID_SESSION",
                "message": "The server-side user session is invalid.",
            },
        ) from error
