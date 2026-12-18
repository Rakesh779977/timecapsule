from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.deps import get_current_admin
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_session_token,
    decode_session_token,
    verify_admin_credentials,
)
from app.schemas.dto import LoginRequest, LoginResponse, SessionRead

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    client_host = request.client.host if request.client else "unknown"
    allowed, retry_after = rate_limiter.allow(
        f"login:{client_host}",
        limit=settings.rate_limit_login_per_min,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please retry shortly.",
            headers={"Retry-After": str(retry_after)},
        )

    if not verify_admin_credentials(
        payload.email,
        payload.password,
        settings.admin_email,
        settings.admin_password,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token, csrf_token = create_session_token(payload.email.strip().lower(), settings.secret_key)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    return LoginResponse(email=payload.email.strip().lower(), csrf_token=csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def logout(
    _admin: dict[str, str] = Depends(get_current_admin),
) -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    return response


@router.get("/session", response_model=SessionRead)
def get_session(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> SessionRead:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return SessionRead(authenticated=False)
    data = decode_session_token(
        token,
        secret_key=settings.secret_key,
        max_age=settings.session_ttl_seconds,
    )
    if not data:
        return SessionRead(authenticated=False)
    return SessionRead(
        authenticated=True,
        email=str(data["sub"]),
        csrf_token=str(data["csrf"]),
    )
