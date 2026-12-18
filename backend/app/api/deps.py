from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.rate_limit import rate_limiter
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    decode_session_token,
)
from app.models.entities import APIKey
from app.repositories.project_repo import ProjectRepository


def get_current_admin(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Authenticate dashboard administrator via signed HttpOnly session cookie + CSRF validation."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    session_data = decode_session_token(
        token,
        secret_key=settings.secret_key,
        max_age=settings.session_ttl_seconds,
    )
    if session_data is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
        )

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        header_csrf = request.headers.get("x-csrf-token", "")
        cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME, "")
        session_csrf = str(session_data.get("csrf", ""))
        if (
            not header_csrf
            or header_csrf != session_csrf
            or (cookie_csrf and cookie_csrf != header_csrf)
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF validation failed.",
            )

    return {
        "email": str(session_data["sub"]),
        "csrf_token": str(session_data["csrf"]),
    }


def authenticate_ingestion_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> APIKey:
    """Authenticate SDK trace ingestion requests via hashed project API key."""
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header.",
        )

    client_host = request.client.host if request.client else "unknown"
    allowed, retry_after = rate_limiter.allow(
        f"ingest:{client_host}:{x_api_key[:12]}",
        limit=settings.rate_limit_ingest_per_min,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Ingestion rate limit exceeded.",
            headers={"Retry-After": str(retry_after)},
        )

    repo = ProjectRepository(db)
    api_key = repo.authenticate_api_key(x_api_key)
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked API key.",
        )
    return api_key
