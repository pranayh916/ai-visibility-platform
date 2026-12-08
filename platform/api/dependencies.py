"""FastAPI dependencies for authentication, tenant context (RLS), and RBAC."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from core.config import Settings, get_settings
from core.db import get_db, set_tenant_rls_context
from core.identity.auth import SESSION_COOKIE_NAME, SessionManager
from core.identity.models import Membership, User
from core.identity.rbac import PermissionCode, has_permission
from core.identity.service import get_membership
from core.logging import tenant_id_var


@dataclass(frozen=True)
class AuthenticatedUser:
    user: User
    auth_mode: str


@dataclass(frozen=True)
class TenantContext:
    user: User
    tenant_id: uuid.UUID
    membership: Membership
    auth_mode: str


def get_session_manager(settings: Settings = Depends(get_settings)) -> SessionManager:
    return SessionManager(settings.session_secret_key.get_secret_value())


def get_current_user(
    db: Session = Depends(get_db),
    session_manager: SessionManager = Depends(get_session_manager),
    avp_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: str | None = Header(default=None),
) -> AuthenticatedUser:
    token: str | None = avp_session
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    payload = session_manager.verify_token(token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token.",
        )

    try:
        user_id = uuid.UUID(payload["uid"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed session subject.",
        ) from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user is not active.",
        )
    return AuthenticatedUser(user=user, auth_mode=payload["mode"])


def get_tenant_context(
    auth: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> TenantContext:
    if not x_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required X-Tenant-ID header.",
        )
    try:
        tenant_id = uuid.UUID(x_tenant_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Tenant-ID header format (expected UUID).",
        ) from exc

    membership = get_membership(db, tenant_id=tenant_id, user_id=auth.user.id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not an active member of the requested tenant.",
        )

    # Bind PostgreSQL RLS tenant context for this transaction
    set_tenant_rls_context(db, tenant_id)
    tenant_id_var.set(str(tenant_id))
    return TenantContext(
        user=auth.user,
        tenant_id=tenant_id,
        membership=membership,
        auth_mode=auth.auth_mode,
    )


def require_permission(permission: PermissionCode):
    def _checker(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if not has_permission(ctx.membership.role_name, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{ctx.membership.role_name}' lacks permission '{permission.value}'.",
            )
        return ctx

    return _checker
