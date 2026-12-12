"""Tenant-scoped business management endpoints with RBAC & idempotency support."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from api.schemas import BusinessCreateRequest, BusinessResponse, BusinessUpdateRequest
from core.db import get_db
from core.entities.service import (
    create_business,
    get_business,
    list_businesses,
    update_business,
)
from core.identity.models import IdempotencyKey
from core.identity.rbac import PermissionCode

router = APIRouter(prefix="/api/businesses", tags=["businesses"])


def _to_response(b) -> BusinessResponse:
    return BusinessResponse(
        id=b.id,
        tenant_id=b.tenant_id,
        name=b.name,
        trade_category=b.trade_category,
        description=b.description,
        primary_website_url=b.primary_website_url,
        city=b.city,
        state=b.state,
        country=b.country,
        branches=list(b.branches or []),
        products=list(b.products or []),
        services=list(b.services or []),
        target_audience=b.target_audience,
        service_areas=list(b.service_areas or []),
        profile_version=b.profile_version or 1,
        status=b.status,
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


@router.get("", response_model=list[BusinessResponse])
def get_businesses(
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_READ)),
    db: Session = Depends(get_db),
) -> list[BusinessResponse]:
    items = list_businesses(db, tenant_id=ctx.tenant_id)
    return [_to_response(b) for b in items]


@router.post("", response_model=BusinessResponse, status_code=status.HTTP_201_CREATED)
def post_business(
    payload: BusinessCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_WRITE)),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> BusinessResponse:
    if idempotency_key:
        existing_key = db.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.tenant_id == ctx.tenant_id,
                IdempotencyKey.key == idempotency_key,
                IdempotencyKey.endpoint == "POST /api/businesses",
            )
        )
        if existing_key is not None:
            return BusinessResponse.model_validate_json(existing_key.response_body)

    try:
        business = create_business(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            name=payload.name,
            trade_category=payload.trade_category,
            description=payload.description,
            primary_website_url=payload.primary_website_url,
            city=payload.city,
            state=payload.state,
            country=payload.country,
            branches=payload.branches,
            products=payload.products,
            services=payload.services,
            target_audience=payload.target_audience,
            service_areas=payload.service_areas,
        )
        resp = _to_response(business)
        if idempotency_key:
            db.add(
                IdempotencyKey(
                    tenant_id=ctx.tenant_id,
                    key=idempotency_key,
                    endpoint="POST /api/businesses",
                    response_status=status.HTTP_201_CREATED,
                    response_body=json.dumps(resp.model_dump(mode="json")),
                )
            )
        db.commit()
        return resp
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A business with this name already exists in the current tenant.",
        ) from exc


@router.get("/{business_id}", response_model=BusinessResponse)
def get_business_detail(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_READ)),
    db: Session = Depends(get_db),
) -> BusinessResponse:
    business = get_business(db, tenant_id=ctx.tenant_id, business_id=business_id)
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return _to_response(business)


@router.patch("/{business_id}", response_model=BusinessResponse)
def patch_business(
    business_id: uuid.UUID,
    payload: BusinessUpdateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_WRITE)),
    db: Session = Depends(get_db),
) -> BusinessResponse:
    business = get_business(db, tenant_id=ctx.tenant_id, business_id=business_id)
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    updated = update_business(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id,
        business=business,
        name=payload.name,
        trade_category=payload.trade_category,
        description=payload.description,
        primary_website_url=payload.primary_website_url,
        city=payload.city,
        state=payload.state,
        country=payload.country,
        branches=payload.branches,
        products=payload.products,
        services=payload.services,
        target_audience=payload.target_audience,
        service_areas=payload.service_areas,
        status=payload.status,
    )
    db.commit()
    return _to_response(updated)
