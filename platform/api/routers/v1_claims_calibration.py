"""Phase 1 Milestone C API router (/v1) for Claim Extraction (P1-06) and Calibration (P1-07)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.audits.calibration import (
    CalibrationError,
    create_calibration_dataset,
    evaluate_calibration_dataset,
    load_sample_calibration_dataset,
)
from core.audits.claim_extractor import (
    BrandRole,
    ClaimExtractionError,
    adjudicate_claim,
    extract_claims_for_audit,
)
from core.audits.models import AuditRun, CalibrationDataset, CalibrationPair, ExtractedClaim
from core.db import get_db
from core.identity.rbac import PermissionCode
from core.identity.service import record_audit_event

router = APIRouter(prefix="/v1", tags=["phase1-claims-calibration"])


# --- Schemas ---


class ExtractedClaimResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    audit_run_id: uuid.UUID
    observation_id: uuid.UUID
    provider: str
    model: str
    extraction_model: str
    parser_version: str
    target_brand_mentioned: bool
    brand_role: str
    competitor_mentions: list[str]
    services_claimed: list[str]
    commercial_claims: list[str]
    factual_claims: list[str]
    citations: list[dict[str, str | None]]
    source_spans: list[dict[str, Any]]
    extraction_status: str
    error_message: str | None
    adjudication_status: str
    adjudicated_at: datetime | None
    created_at: datetime


class AdjudicateClaimRequest(BaseModel):
    target_brand_mentioned: bool
    brand_role: BrandRole
    competitor_mentions: list[str] = Field(default_factory=list)
    services_claimed: list[str] = Field(default_factory=list)
    commercial_claims: list[str] = Field(default_factory=list)
    factual_claims: list[str] = Field(default_factory=list)


class CalibrationPairInput(BaseModel):
    provider: str
    model: str
    prompt_text: str = Field(min_length=5)
    panel_version: int = 1
    observed_on: date
    api_brand_mentioned: bool
    consumer_brand_mentioned: bool
    api_brand_role: str
    consumer_brand_role: str
    notes: str | None = None


class CreateCalibrationDatasetRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    version: str = Field(default="v1", min_length=1, max_length=32)
    provenance: Literal["synthetic_sample", "permitted_consumer_sample", "human_reviewed"] = (
        "permitted_consumer_sample"
    )
    independently_human_reviewed: bool = False
    methodology: str = Field(min_length=10)
    limitations: str = Field(min_length=10)
    pairs: list[CalibrationPairInput] = Field(min_length=1)


class CalibrationPairResponse(BaseModel):
    id: uuid.UUID
    provider: str
    model: str
    prompt_text: str
    panel_version: int
    observed_on: date
    api_brand_mentioned: bool
    consumer_brand_mentioned: bool
    api_brand_role: str
    consumer_brand_role: str
    agreement_match: bool
    review_status: str
    notes: str | None


class CalibrationDatasetSummaryResponse(BaseModel):
    id: uuid.UUID
    name: str
    version: str
    provenance: str
    independently_human_reviewed: bool
    methodology: str
    limitations: str
    created_at: datetime


class CalibrationEvaluationResponse(BaseModel):
    dataset: CalibrationDatasetSummaryResponse
    sample_size: int
    mention_agreement_count: int
    mention_agreement_rate: float | None
    role_agreement_count: int
    role_agreement_rate: float | None
    per_provider: dict[str, dict[str, Any]]
    pairs: list[CalibrationPairResponse]


def _to_claim_response(c: ExtractedClaim) -> ExtractedClaimResponse:
    return ExtractedClaimResponse(
        id=c.id,
        business_id=c.business_id,
        audit_run_id=c.audit_run_id,
        observation_id=c.observation_id,
        provider=c.provider,
        model=c.model,
        extraction_model=c.extraction_model,
        parser_version=c.parser_version,
        target_brand_mentioned=c.target_brand_mentioned,
        brand_role=c.brand_role,
        competitor_mentions=list(c.competitor_mentions),
        services_claimed=list(c.services_claimed),
        commercial_claims=list(c.commercial_claims),
        factual_claims=list(c.factual_claims),
        citations=list(c.citations),
        source_spans=list(c.source_spans),
        extraction_status=c.extraction_status,
        error_message=c.error_message,
        adjudication_status=c.adjudication_status,
        adjudicated_at=c.adjudicated_at,
        created_at=c.created_at,
    )


# --- P1-06: AI Claim Extractor ---


@router.post("/audits/{audit_id}/extract-claims", response_model=list[ExtractedClaimResponse])
def extract_audit_claims_endpoint(
    audit_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> list[ExtractedClaimResponse]:
    audit = db.scalar(
        select(AuditRun).where(AuditRun.tenant_id == ctx.tenant_id, AuditRun.id == audit_id)
    )
    if audit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit run not found.")

    claims = extract_claims_for_audit(db, tenant_id=ctx.tenant_id, audit_run_id=audit.id)
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id,
        event_type="claims.extracted",
        resource_type="audit_run",
        resource_id=str(audit.id),
        details={"claim_count": len(claims)},
    )
    db.commit()
    return [_to_claim_response(c) for c in claims]


@router.get("/claims", response_model=list[ExtractedClaimResponse])
def list_claims_endpoint(
    audit_id: uuid.UUID | None = None,
    business_id: uuid.UUID | None = None,
    provider: str | None = None,
    brand_role: str | None = None,
    target_brand_mentioned: bool | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[ExtractedClaimResponse]:
    stmt = select(ExtractedClaim).where(ExtractedClaim.tenant_id == ctx.tenant_id)
    if audit_id is not None:
        stmt = stmt.where(ExtractedClaim.audit_run_id == audit_id)
    if business_id is not None:
        stmt = stmt.where(ExtractedClaim.business_id == business_id)
    if provider is not None:
        stmt = stmt.where(ExtractedClaim.provider == provider)
    if brand_role is not None:
        stmt = stmt.where(ExtractedClaim.brand_role == brand_role)
    if target_brand_mentioned is not None:
        stmt = stmt.where(ExtractedClaim.target_brand_mentioned == target_brand_mentioned)
    rows = list(db.scalars(stmt.order_by(ExtractedClaim.created_at.desc())).all())
    return [_to_claim_response(c) for c in rows]


@router.patch("/claims/{claim_id}/adjudicate", response_model=ExtractedClaimResponse)
def adjudicate_claim_endpoint(
    claim_id: uuid.UUID,
    body: AdjudicateClaimRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> ExtractedClaimResponse:
    try:
        claim = adjudicate_claim(
            db,
            tenant_id=ctx.tenant_id,
            claim_id=claim_id,
            actor_user_id=ctx.user.id,
            target_brand_mentioned=body.target_brand_mentioned,
            brand_role=body.brand_role,
            competitor_mentions=body.competitor_mentions,
            services_claimed=body.services_claimed,
            commercial_claims=body.commercial_claims,
            factual_claims=body.factual_claims,
        )
        db.commit()
        return _to_claim_response(claim)
    except ClaimExtractionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# --- P1-07: Consumer-Surface Calibration ---


@router.post(
    "/calibration/datasets",
    response_model=CalibrationDatasetSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_calibration_dataset_endpoint(
    body: CreateCalibrationDatasetRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> CalibrationDatasetSummaryResponse:
    try:
        ds = create_calibration_dataset(
            db,
            tenant_id=ctx.tenant_id,
            name=body.name,
            version=body.version,
            provenance=body.provenance,
            independently_human_reviewed=body.independently_human_reviewed,
            methodology=body.methodology,
            limitations=body.limitations,
            pairs=[p.model_dump() for p in body.pairs],
            actor_user_id=ctx.user.id,
        )
        db.commit()
        return CalibrationDatasetSummaryResponse(
            id=ds.id,
            name=ds.name,
            version=ds.version,
            provenance=ds.provenance,
            independently_human_reviewed=ds.independently_human_reviewed,
            methodology=ds.methodology,
            limitations=ds.limitations,
            created_at=ds.created_at,
        )
    except CalibrationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/calibration/datasets/load-sample",
    response_model=CalibrationDatasetSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def load_sample_calibration_endpoint(
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> CalibrationDatasetSummaryResponse:
    try:
        ds = load_sample_calibration_dataset(
            db, tenant_id=ctx.tenant_id, actor_user_id=ctx.user.id
        )
        db.commit()
        return CalibrationDatasetSummaryResponse(
            id=ds.id,
            name=ds.name,
            version=ds.version,
            provenance=ds.provenance,
            independently_human_reviewed=ds.independently_human_reviewed,
            methodology=ds.methodology,
            limitations=ds.limitations,
            created_at=ds.created_at,
        )
    except CalibrationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/calibration/datasets", response_model=list[CalibrationDatasetSummaryResponse])
def list_calibration_datasets_endpoint(
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[CalibrationDatasetSummaryResponse]:
    rows = list(
        db.scalars(
            select(CalibrationDataset)
            .where(CalibrationDataset.tenant_id == ctx.tenant_id)
            .order_by(CalibrationDataset.created_at.desc())
        ).all()
    )
    return [
        CalibrationDatasetSummaryResponse(
            id=ds.id,
            name=ds.name,
            version=ds.version,
            provenance=ds.provenance,
            independently_human_reviewed=ds.independently_human_reviewed,
            methodology=ds.methodology,
            limitations=ds.limitations,
            created_at=ds.created_at,
        )
        for ds in rows
    ]


@router.get("/calibration/datasets/{dataset_id}", response_model=CalibrationEvaluationResponse)
def get_calibration_evaluation_endpoint(
    dataset_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> CalibrationEvaluationResponse:
    try:
        ev = evaluate_calibration_dataset(db, tenant_id=ctx.tenant_id, dataset_id=dataset_id)
    except CalibrationError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    ds = db.scalar(
        select(CalibrationDataset).where(
            CalibrationDataset.tenant_id == ctx.tenant_id,
            CalibrationDataset.id == dataset_id,
        )
    )
    assert ds is not None
    pairs = list(
        db.scalars(
            select(CalibrationPair).where(
                CalibrationPair.tenant_id == ctx.tenant_id,
                CalibrationPair.dataset_id == ds.id,
            )
        ).all()
    )
    return CalibrationEvaluationResponse(
        dataset=CalibrationDatasetSummaryResponse(
            id=ds.id,
            name=ds.name,
            version=ds.version,
            provenance=ds.provenance,
            independently_human_reviewed=ds.independently_human_reviewed,
            methodology=ds.methodology,
            limitations=ds.limitations,
            created_at=ds.created_at,
        ),
        sample_size=ev.sample_size,
        mention_agreement_count=ev.mention_agreement_count,
        mention_agreement_rate=ev.mention_agreement_rate,
        role_agreement_count=ev.role_agreement_count,
        role_agreement_rate=ev.role_agreement_rate,
        per_provider=ev.per_provider,
        pairs=[
            CalibrationPairResponse(
                id=p.id,
                provider=p.provider,
                model=p.model,
                prompt_text=p.prompt_text,
                panel_version=p.panel_version,
                observed_on=p.observed_on,
                api_brand_mentioned=p.api_brand_mentioned,
                consumer_brand_mentioned=p.consumer_brand_mentioned,
                api_brand_role=p.api_brand_role,
                consumer_brand_role=p.consumer_brand_role,
                agreement_match=p.agreement_match,
                review_status=p.review_status,
                notes=p.notes,
            )
            for p in pairs
        ],
    )
