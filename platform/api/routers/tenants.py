"""Tenant management endpoints (P0-03)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import AuthenticatedUser, get_current_user
from api.schemas import TenantCreateRequest, TenantMemberResponse, TenantSummary
from core.db import get_db
from core.identity.models import Tenant
from core.identity.service import (
    create_tenant,
    get_membership,
    list_tenant_members,
    list_user_tenants,
)

router = APIRouter(prefix="/api/tenants", tags=["tenants"])


@router.get("", response_model=list[TenantSummary])
def get_tenants(
    auth: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TenantSummary]:
    rows = list_user_tenants(db, auth.user.id)
    return [
        TenantSummary(
            id=t.id,
            slug=t.slug,
            name=t.name,
            status=t.status,
            role=m.role_name,
            created_at=t.created_at,
        )
        for t, m in rows
    ]


@router.post("", response_model=TenantSummary, status_code=status.HTTP_201_CREATED)
def post_tenant(
    payload: TenantCreateRequest,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantSummary:
    tenant = create_tenant(db, name=payload.name, owner=auth.user, slug=payload.slug)
    db.commit()
    return TenantSummary(
        id=tenant.id,
        slug=tenant.slug,
        name=tenant.name,
        status=tenant.status,
        role="owner",
        created_at=tenant.created_at,
    )


@router.get("/{tenant_id}", response_model=TenantSummary)
def get_tenant_detail(
    tenant_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantSummary:
    membership = get_membership(db, tenant_id=tenant_id, user_id=auth.user.id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this tenant.",
        )
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found.")
    return TenantSummary(
        id=tenant.id,
        slug=tenant.slug,
        name=tenant.name,
        status=tenant.status,
        role=membership.role_name,
        created_at=tenant.created_at,
    )


@router.get("/{tenant_id}/members", response_model=list[TenantMemberResponse])
def get_tenant_members(
    tenant_id: uuid.UUID,
    auth: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TenantMemberResponse]:
    membership = get_membership(db, tenant_id=tenant_id, user_id=auth.user.id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view members of this tenant.",
        )
    rows = list_tenant_members(db, tenant_id)
    return [
        TenantMemberResponse(
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=m.role_name,
            status=m.status,
        )
        for u, m in rows
    ]
