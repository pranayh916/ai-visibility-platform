"""OIDC authentication endpoints with explicit local dev adapter guard (P0-03)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from api.dependencies import AuthenticatedUser, get_current_user, get_session_manager
from api.schemas import AuthLoginResponse, AuthMeResponse, TenantSummary, UserResponse
from core.config import Settings, get_settings
from core.db import get_db
from core.identity.auth import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    SessionManager,
    build_oidc_login_url,
    exchange_code_for_identity,
)
from core.identity.service import create_tenant, list_user_tenants, upsert_user_from_identity

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/login", response_model=AuthLoginResponse)
def auth_login(settings: Settings = Depends(get_settings)) -> AuthLoginResponse:
    try:
        auth_url, state = build_oidc_login_url(settings)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Authentication provider unavailable: {exc}",
        ) from exc
    return AuthLoginResponse(
        authorization_url=auth_url,
        state=state,
        auth_mode="oidc" if settings.oidc_enabled else "local_dev_adapter",
    )


@router.get("/callback", response_model=AuthMeResponse)
def auth_callback(
    response: Response,
    code: str = Query(..., min_length=1),
    state: str | None = Query(default=None),
    dev_email: str | None = Query(default=None),
    dev_name: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    session_manager: SessionManager = Depends(get_session_manager),
) -> AuthMeResponse:
    _ = state
    try:
        identity = exchange_code_for_identity(
            settings,
            code=code,
            dev_email=dev_email,
            dev_name=dev_name,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"OIDC callback failed: {exc}",
        ) from exc

    user = upsert_user_from_identity(
        db,
        oidc_subject=identity.oidc_subject,
        email=identity.email,
        full_name=identity.full_name,
    )
    tenants = list_user_tenants(db, user.id)
    if not tenants:
        create_tenant(db, name=f"{user.full_name}'s Workspace", owner=user)
        tenants = list_user_tenants(db, user.id)
    db.commit()

    token = session_manager.create_token(str(user.id), identity.auth_mode)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )
    return AuthMeResponse(
        user=UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            auth_mode=identity.auth_mode,
        ),
        tenants=[
            TenantSummary(
                id=t.id,
                slug=t.slug,
                name=t.name,
                status=t.status,
                role=m.role_name,
                created_at=t.created_at,
            )
            for t, m in tenants
        ],
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def auth_logout(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME)


@router.get("/me", response_model=AuthMeResponse)
def auth_me(
    auth: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    tenants = list_user_tenants(db, auth.user.id)
    return AuthMeResponse(
        user=UserResponse(
            id=auth.user.id,
            email=auth.user.email,
            full_name=auth.user.full_name,
            auth_mode=auth.auth_mode,
        ),
        tenants=[
            TenantSummary(
                id=t.id,
                slug=t.slug,
                name=t.name,
                status=t.status,
                role=m.role_name,
                created_at=t.created_at,
            )
            for t, m in tenants
        ],
    )
