"""Phase 4 FastAPI router (/v1) for Agent Read Layer, Credentials, Discovery & Access Logs."""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.agent_layer.credentials import (
    AgentAuthError,
    AgentCredentialError,
    AgentRateLimitError,
    authenticate_agent_key,
    create_agent_credential,
    list_agent_credentials,
    revoke_agent_credential,
)
from core.agent_layer.models import AgentAccessLog
from core.agent_layer.read_service import (
    AgentBusinessFactsResponse,
    get_verified_business_facts_for_agent,
    record_agent_access_log,
)
from core.db import get_db, set_tenant_rls_context
from core.identity.rbac import PermissionCode
from core.logging import correlation_id_var

router = APIRouter(prefix="/v1", tags=["phase4-agent-read-layer"])


class AgentCredentialCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    business_id: uuid.UUID | None = None
    scopes: list[str] = Field(default_factory=lambda: ["agent:read"])
    rate_limit_per_minute: int = Field(default=60, ge=1, le=6000)
    expires_in_days: int | None = Field(default=90, ge=1, le=3650)


class AgentCredentialResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID | None
    name: str
    key_prefix: str
    scopes: list[str]
    rate_limit_per_minute: int
    status: str
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime


class AgentCredentialCreateResponse(AgentCredentialResponse):
    plaintext_key: str


class AgentAccessLogResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID | None
    credential_id: uuid.UUID | None
    endpoint: str
    http_method: str
    status_code: int
    fact_count_returned: int
    requested_categories: list[str]
    latency_ms: int
    created_at: datetime


def _to_cred(c: Any) -> AgentCredentialResponse:
    return AgentCredentialResponse(
        id=c.id,
        tenant_id=c.tenant_id,
        business_id=c.business_id,
        name=c.name,
        key_prefix=c.key_prefix,
        scopes=list(c.scopes or []),
        rate_limit_per_minute=c.rate_limit_per_minute,
        status=c.status,
        expires_at=c.expires_at,
        revoked_at=c.revoked_at,
        last_used_at=c.last_used_at,
        created_at=c.created_at,
    )


@router.get("/agent-credentials", response_model=list[AgentCredentialResponse])
def list_agent_credentials_endpoint(
    business_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[AgentCredentialResponse]:
    rows = list_agent_credentials(db, tenant_id=ctx.tenant_id, business_id=business_id)
    return [_to_cred(r) for r in rows]


@router.post(
    "/agent-credentials",
    response_model=AgentCredentialCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_agent_credential_endpoint(
    body: AgentCredentialCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
) -> AgentCredentialCreateResponse:
    try:
        cred, plaintext = create_agent_credential(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            name=body.name,
            business_id=body.business_id,
            scopes=body.scopes,
            rate_limit_per_minute=body.rate_limit_per_minute,
            expires_in_days=body.expires_in_days,
        )
    except AgentCredentialError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    base = _to_cred(cred)
    return AgentCredentialCreateResponse(**base.model_dump(), plaintext_key=plaintext)


@router.post("/agent-credentials/{credential_id}/revoke", response_model=AgentCredentialResponse)
def revoke_agent_credential_endpoint(
    credential_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.INTEGRATION_WRITE)),
    db: Session = Depends(get_db),
) -> AgentCredentialResponse:
    try:
        cred = revoke_agent_credential(
            db, tenant_id=ctx.tenant_id, credential_id=credential_id, actor_user_id=ctx.user.id
        )
    except AgentCredentialError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    db.commit()
    return _to_cred(cred)


@router.get("/agent-access-logs", response_model=list[AgentAccessLogResponse])
def list_agent_access_logs_endpoint(
    business_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[AgentAccessLogResponse]:
    set_tenant_rls_context(db, ctx.tenant_id)
    stmt = select(AgentAccessLog).where(AgentAccessLog.tenant_id == ctx.tenant_id)
    if business_id is not None:
        stmt = stmt.where(AgentAccessLog.business_id == business_id)
    rows = list(
        db.scalars(stmt.order_by(AgentAccessLog.created_at.desc()).limit(limit).offset(offset)).all()
    )
    return [
        AgentAccessLogResponse(
            id=r.id,
            tenant_id=r.tenant_id,
            business_id=r.business_id,
            credential_id=r.credential_id,
            endpoint=r.endpoint,
            http_method=r.http_method,
            status_code=r.status_code,
            fact_count_returned=r.fact_count_returned,
            requested_categories=list(r.requested_categories or []),
            latency_ms=r.latency_ms,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/agent/discovery")
def agent_discovery_endpoint() -> dict[str, Any]:
    """Machine-readable discovery manifest for the Controlled Agent Read Layer."""
    return {
        "protocol": "ai-visibility-agent-read",
        "schema_version": "2026-12-01",
        "auth": {
            "schemes": ["Bearer <avp_ag_...>", "X-Agent-Key: <avp_ag_...>"],
            "tenant_isolation": "enforced_by_credential_and_postgresql_rls",
        },
        "trust_policy": {
            "only_verified_non_expired_facts": True,
            "excludes_draft_ai_generated_rejected_expired": True,
            "surfaces_conflicts_explicitly": True,
        },
        "endpoints": [
            {
                "name": "get_business_verified_facts",
                "method": "GET",
                "path": "/v1/agent/businesses/{business_id}/facts",
                "query_params": ["category", "location_id", "limit", "offset"],
            }
        ],
    }


def _extract_agent_key(authorization: str | None, x_agent_key: str | None) -> str:
    if x_agent_key:
        return x_agent_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    raise AgentAuthError("Missing agent API key (provide Authorization: Bearer or X-Agent-Key).")


@router.get("/agent/businesses/{business_id}/facts", response_model=AgentBusinessFactsResponse)
def agent_read_business_facts_endpoint(
    business_id: uuid.UUID,
    request: Request,
    category: str | None = None,
    location_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    authorization: str | None = Header(default=None),
    x_agent_key: str | None = Header(default=None, alias="X-Agent-Key"),
    db: Session = Depends(get_db),
) -> AgentBusinessFactsResponse:
    t0 = time.monotonic()
    try:
        raw_key = _extract_agent_key(authorization, x_agent_key)
        auth = authenticate_agent_key(db, raw_key=raw_key, requested_business_id=business_id)
    except AgentRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except AgentAuthError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    payload = get_verified_business_facts_for_agent(
        db,
        tenant_id=auth.tenant_id,
        business_id=business_id,
        category=category,
        location_id=location_id,
        limit=limit,
        offset=offset,
    )
    latency_ms = int((time.monotonic() - t0) * 1000)
    status_code = status.HTTP_200_OK if payload is not None else status.HTTP_404_NOT_FOUND
    record_agent_access_log(
        db,
        tenant_id=auth.tenant_id,
        business_id=business_id,
        credential_id=auth.credential_id,
        endpoint=str(request.url.path),
        http_method="GET",
        status_code=status_code,
        fact_count_returned=payload.returned_count if payload is not None else 0,
        requested_categories=[category] if category else [],
        correlation_id=correlation_id_var.get(),
        latency_ms=latency_ms,
    )
    db.commit()

    if payload is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return payload
