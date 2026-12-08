"""Phase 1 Milestone E API router (/v1) for Scorecards (P1-10), Share Links (P1-11), and Costs (P1-12)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.audits.cost_meter import aggregate_tenant_costs
from core.audits.models import Scorecard, ShareLink
from core.audits.scorecard import generate_scorecard, get_scorecard_pdf_bytes
from core.audits.share_links import (
    ShareLinkError,
    ShareLinkGoneError,
    ShareLinkNotFoundError,
    compute_link_status,
    create_share_link,
    resolve_public_share_scorecard,
    revoke_share_link,
)
from core.config import Settings, get_settings
from core.db import get_db
from core.identity.rbac import PermissionCode
from core.identity.service import record_audit_event

router = APIRouter(prefix="/v1", tags=["phase1-scorecards-sharing-costs"])


# --- Schemas ---


class GenerateScorecardRequest(BaseModel):
    business_id: uuid.UUID
    audit_run_id: uuid.UUID | None = None
    reporting_period: str | None = Field(default=None, max_length=32)


class ScorecardResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    audit_run_id: uuid.UUID | None
    soa_report_id: uuid.UUID | None
    technical_audit_id: uuid.UUID | None
    business_name: str
    reporting_period: str
    overall_summary: dict[str, Any]
    scorecard_payload: dict[str, Any]
    pdf_byte_size: int | None
    generated_at: datetime


class CreateShareLinkRequest(BaseModel):
    scorecard_id: uuid.UUID
    expires_in_hours: int = Field(default=72, ge=1, le=2160)


class ShareLinkResponse(BaseModel):
    id: uuid.UUID
    scorecard_id: uuid.UUID
    token_prefix: str
    status: str
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime
    token: str | None = None


class PublicScorecardResponse(BaseModel):
    business_name: str
    trade_category: str | None = None
    city: str | None = None
    state: str | None = None
    reporting_period: str
    generated_at: str | None = None
    share_of_answers: dict[str, Any]
    competitor_comparisons: list[dict[str, Any]]
    provider_comparisons: dict[str, Any]
    recommendations: list[dict[str, Any]]
    methodology: str
    limitations: str


def _to_scorecard_resp(sc: Scorecard) -> ScorecardResponse:
    return ScorecardResponse(
        id=sc.id,
        business_id=sc.business_id,
        audit_run_id=sc.audit_run_id,
        soa_report_id=sc.soa_report_id,
        technical_audit_id=sc.technical_audit_id,
        business_name=sc.business_name,
        reporting_period=sc.reporting_period,
        overall_summary=dict(sc.overall_summary),
        scorecard_payload=dict(sc.scorecard_payload),
        pdf_byte_size=sc.pdf_byte_size,
        generated_at=sc.generated_at,
    )


def _to_share_link_resp(link: ShareLink, *, plaintext_token: str | None = None) -> ShareLinkResponse:
    return ShareLinkResponse(
        id=link.id,
        scorecard_id=link.scorecard_id,
        token_prefix=link.token_prefix,
        status=compute_link_status(link),
        expires_at=link.expires_at,
        revoked_at=link.revoked_at,
        created_at=link.created_at,
        token=plaintext_token,
    )


# --- P1-10: Scorecards & PDF Report ---


@router.post("/scorecards", response_model=ScorecardResponse, status_code=status.HTTP_201_CREATED)
def generate_scorecard_endpoint(
    body: GenerateScorecardRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ScorecardResponse:
    try:
        sc = generate_scorecard(
            db,
            tenant_id=ctx.tenant_id,
            business_id=body.business_id,
            audit_run_id=body.audit_run_id,
            reporting_period=body.reporting_period,
            actor_user_id=ctx.user.id,
            settings=settings,
        )
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="scorecard.generated",
            resource_type="scorecard",
            resource_id=str(sc.id),
        )
        db.commit()
        return _to_scorecard_resp(sc)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/scorecards", response_model=list[ScorecardResponse])
def list_scorecards_endpoint(
    business_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[ScorecardResponse]:
    stmt = select(Scorecard).where(Scorecard.tenant_id == ctx.tenant_id)
    if business_id is not None:
        stmt = stmt.where(Scorecard.business_id == business_id)
    rows = list(db.scalars(stmt.order_by(Scorecard.generated_at.desc())).all())
    return [_to_scorecard_resp(sc) for sc in rows]


@router.get("/scorecards/{scorecard_id}", response_model=ScorecardResponse)
def get_scorecard_endpoint(
    scorecard_id: uuid.UUID,
    format: str | None = Query(default=None),
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Any:
    sc = db.scalar(
        select(Scorecard).where(Scorecard.tenant_id == ctx.tenant_id, Scorecard.id == scorecard_id)
    )
    if sc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scorecard not found.")
    if format == "pdf":
        pdf_bytes = get_scorecard_pdf_bytes(db, scorecard=sc, settings=settings)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="scorecard-{sc.id}.pdf"'},
        )
    return _to_scorecard_resp(sc)


# --- P1-11: Revocable Share Links ---


@router.post("/share-links", response_model=ShareLinkResponse, status_code=status.HTTP_201_CREATED)
def create_share_link_endpoint(
    body: CreateShareLinkRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> ShareLinkResponse:
    try:
        link, plaintext_token = create_share_link(
            db,
            tenant_id=ctx.tenant_id,
            scorecard_id=body.scorecard_id,
            expires_in_hours=body.expires_in_hours,
            actor_user_id=ctx.user.id,
        )
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="share_link.created",
            resource_type="share_link",
            resource_id=str(link.id),
        )
        db.commit()
        return _to_share_link_resp(link, plaintext_token=plaintext_token)
    except ShareLinkNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ShareLinkError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/share-links", response_model=list[ShareLinkResponse])
def list_share_links_endpoint(
    scorecard_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[ShareLinkResponse]:
    stmt = select(ShareLink).where(ShareLink.tenant_id == ctx.tenant_id)
    if scorecard_id is not None:
        stmt = stmt.where(ShareLink.scorecard_id == scorecard_id)
    rows = list(db.scalars(stmt.order_by(ShareLink.created_at.desc())).all())
    return [_to_share_link_resp(link) for link in rows]


@router.delete("/share-links/{share_link_id}", response_model=ShareLinkResponse)
def revoke_share_link_endpoint(
    share_link_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> ShareLinkResponse:
    try:
        link = revoke_share_link(db, tenant_id=ctx.tenant_id, share_link_id=share_link_id)
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="share_link.revoked",
            resource_type="share_link",
            resource_id=str(link.id),
        )
        db.commit()
        return _to_share_link_resp(link)
    except ShareLinkNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/public/share/{token}", response_model=PublicScorecardResponse)
def get_public_shared_scorecard_endpoint(
    token: str,
    db: Session = Depends(get_db),
) -> PublicScorecardResponse:
    try:
        dto = resolve_public_share_scorecard(db, token=token)
        return PublicScorecardResponse(**dto)
    except ShareLinkGoneError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    except ShareLinkNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# --- P1-12: Audit Cost Meter ---


@router.get("/costs")
def get_costs_endpoint(
    audit_id: uuid.UUID | None = None,
    business_id: uuid.UUID | None = None,
    provider: str | None = None,
    model: str | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_READ)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return aggregate_tenant_costs(
        db,
        tenant_id=ctx.tenant_id,
        audit_id=audit_id,
        business_id=business_id,
        provider=provider,
        model=model,
    )
