"""Phase 1 Milestone D API router (/v1) for Technical Auditor (P1-08) & Share-of-Answers (P1-09)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.audits.models import ShareOfAnswersReport, TechnicalAuditRun, TechnicalFinding
from core.audits.share_of_answers import compute_and_store_share_of_answers
from core.audits.technical_auditor import run_technical_website_audit
from core.config import Settings, get_settings
from core.db import get_db
from core.entities.models import Business
from core.identity.rbac import PermissionCode
from core.identity.service import record_audit_event

router = APIRouter(prefix="/v1", tags=["phase1-technical-soa"])


# --- Schemas ---


class LaunchTechnicalAuditRequest(BaseModel):
    business_id: uuid.UUID
    website_url: str | None = Field(default=None, max_length=2048)
    max_pages: int = Field(default=5, ge=1, le=20)


class TechnicalFindingResponse(BaseModel):
    id: uuid.UUID
    technical_audit_id: uuid.UUID
    business_id: uuid.UUID
    affected_url: str
    check_name: str
    result_status: str
    severity: str
    state: str
    title: str
    detail: str
    evidence_excerpt: str | None
    evidence_record_id: uuid.UUID | None
    checked_at: datetime


class UpdateFindingStateRequest(BaseModel):
    state: Literal["open", "resolved", "dismissed"]


class TechnicalAuditResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    website_url: str
    status: str
    pages_scanned: int
    robots_present: bool
    robots_status_code: int | None
    bot_policies: dict[str, str]
    sitemap_present: bool
    json_ld_types: list[str]
    visible_qa_present: bool
    important_pages: list[str]
    summary_json: dict[str, Any]
    evidence_record_id: uuid.UUID | None
    crawled_at: datetime
    findings: list[TechnicalFindingResponse] = Field(default_factory=list)


class ComputeSoaRequest(BaseModel):
    business_id: uuid.UUID
    audit_run_id: uuid.UUID | None = None
    reporting_period: str | None = Field(default=None, max_length=32)
    execution_mode: Literal["live", "mock"] | None = None
    provider: str | None = Field(default=None, max_length=32)


class ShareOfAnswersResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    audit_run_id: uuid.UUID | None
    reporting_period: str
    execution_mode: Literal["live", "mock"] = "live"
    target_brand_name: str
    total_observations: int
    eligible_observations: int
    unique_prompts: int
    repeated_runs: int
    exclusions_json: dict[str, int]
    brand_mention_share: dict[str, Any]
    recommendation_share: dict[str, Any]
    competitor_shares: list[dict[str, Any]]
    provider_breakdown: dict[str, Any]
    methodology: str
    computed_at: datetime


def _require_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> Business:
    biz = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    if biz is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return biz


def _to_finding_resp(f: TechnicalFinding) -> TechnicalFindingResponse:
    return TechnicalFindingResponse(
        id=f.id,
        technical_audit_id=f.technical_audit_id,
        business_id=f.business_id,
        affected_url=f.affected_url,
        check_name=f.check_name,
        result_status=f.result_status,
        severity=f.severity,
        state=f.state,
        title=f.title,
        detail=f.detail,
        evidence_excerpt=f.evidence_excerpt,
        evidence_record_id=f.evidence_record_id,
        checked_at=f.checked_at,
    )


def _to_tech_audit_resp(
    run: TechnicalAuditRun, findings: list[TechnicalFinding] | None = None
) -> TechnicalAuditResponse:
    return TechnicalAuditResponse(
        id=run.id,
        business_id=run.business_id,
        website_url=run.website_url,
        status=run.status,
        pages_scanned=run.pages_scanned,
        robots_present=run.robots_present,
        robots_status_code=run.robots_status_code,
        bot_policies=dict(run.bot_policies),
        sitemap_present=run.sitemap_present,
        json_ld_types=list(run.json_ld_types),
        visible_qa_present=run.visible_qa_present,
        important_pages=list(run.important_pages),
        summary_json=dict(run.summary_json),
        evidence_record_id=run.evidence_record_id,
        crawled_at=run.crawled_at,
        findings=[_to_finding_resp(f) for f in (findings or [])],
    )


def _extract_mode(methodology: str) -> Literal["live", "mock"]:
    return "mock" if "[MODE: MOCK]" in methodology else "live"


def _to_soa_resp(r: ShareOfAnswersReport) -> ShareOfAnswersResponse:
    return ShareOfAnswersResponse(
        id=r.id,
        business_id=r.business_id,
        audit_run_id=r.audit_run_id,
        reporting_period=r.reporting_period,
        execution_mode=_extract_mode(r.methodology),
        target_brand_name=r.target_brand_name,
        total_observations=r.total_observations,
        eligible_observations=r.eligible_observations,
        unique_prompts=r.unique_prompts,
        repeated_runs=r.repeated_runs,
        exclusions_json=dict(r.exclusions_json),
        brand_mention_share=dict(r.brand_mention_share),
        recommendation_share=dict(r.recommendation_share),
        competitor_shares=list(r.competitor_shares),
        provider_breakdown=dict(r.provider_breakdown),
        methodology=r.methodology,
        computed_at=r.computed_at,
    )


# --- P1-08: Technical Website Auditor ---


@router.post("/technical-audits", response_model=TechnicalAuditResponse, status_code=status.HTTP_201_CREATED)
def launch_technical_audit_endpoint(
    body: LaunchTechnicalAuditRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TechnicalAuditResponse:
    biz = _require_business(db, ctx.tenant_id, body.business_id)
    target_url = (body.website_url or biz.primary_website_url or "").strip()
    if not target_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Business has no primary_website_url and no website_url was provided.",
        )

    try:
        run = run_technical_website_audit(
            db,
            tenant_id=ctx.tenant_id,
            business_id=biz.id,
            website_url=target_url,
            settings=settings,
            max_pages=body.max_pages,
        )
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="technical_audit.completed",
            resource_type="technical_audit_run",
            resource_id=str(run.id),
        )
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    findings = list(
        db.scalars(
            select(TechnicalFinding).where(
                TechnicalFinding.tenant_id == ctx.tenant_id,
                TechnicalFinding.technical_audit_id == run.id,
            )
        ).all()
    )
    return _to_tech_audit_resp(run, findings)


@router.get("/technical-audits", response_model=list[TechnicalAuditResponse])
def list_technical_audits_endpoint(
    business_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[TechnicalAuditResponse]:
    stmt = select(TechnicalAuditRun).where(TechnicalAuditRun.tenant_id == ctx.tenant_id)
    if business_id is not None:
        stmt = stmt.where(TechnicalAuditRun.business_id == business_id)
    runs = list(db.scalars(stmt.order_by(TechnicalAuditRun.crawled_at.desc())).all())
    return [_to_tech_audit_resp(r) for r in runs]


@router.get("/technical-audits/{audit_id}", response_model=TechnicalAuditResponse)
def get_technical_audit_endpoint(
    audit_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> TechnicalAuditResponse:
    run = db.scalar(
        select(TechnicalAuditRun).where(
            TechnicalAuditRun.tenant_id == ctx.tenant_id, TechnicalAuditRun.id == audit_id
        )
    )
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Technical audit not found.")
    findings = list(
        db.scalars(
            select(TechnicalFinding).where(
                TechnicalFinding.tenant_id == ctx.tenant_id,
                TechnicalFinding.technical_audit_id == run.id,
            )
        ).all()
    )
    return _to_tech_audit_resp(run, findings)


@router.get("/findings", response_model=list[TechnicalFindingResponse])
def list_findings_endpoint(
    state: str | None = Query(default="open"),
    severity: str | None = None,
    business_id: uuid.UUID | None = None,
    technical_audit_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[TechnicalFindingResponse]:
    stmt = select(TechnicalFinding).where(TechnicalFinding.tenant_id == ctx.tenant_id)
    if state:
        stmt = stmt.where(TechnicalFinding.state == state)
    if severity:
        stmt = stmt.where(TechnicalFinding.severity == severity)
    if business_id is not None:
        stmt = stmt.where(TechnicalFinding.business_id == business_id)
    if technical_audit_id is not None:
        stmt = stmt.where(TechnicalFinding.technical_audit_id == technical_audit_id)
    rows = list(db.scalars(stmt.order_by(TechnicalFinding.checked_at.desc())).all())
    return [_to_finding_resp(f) for f in rows]


@router.patch("/findings/{finding_id}", response_model=TechnicalFindingResponse)
def update_finding_state_endpoint(
    finding_id: uuid.UUID,
    body: UpdateFindingStateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> TechnicalFindingResponse:
    finding = db.scalar(
        select(TechnicalFinding).where(
            TechnicalFinding.tenant_id == ctx.tenant_id, TechnicalFinding.id == finding_id
        )
    )
    if finding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Finding not found.")
    finding.state = body.state
    db.commit()
    return _to_finding_resp(finding)


# --- P1-09: Share-of-Answers ---


@router.post("/share-of-answers", response_model=ShareOfAnswersResponse, status_code=status.HTTP_201_CREATED)
def compute_soa_endpoint(
    body: ComputeSoaRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> ShareOfAnswersResponse:
    _require_business(db, ctx.tenant_id, body.business_id)
    report = compute_and_store_share_of_answers(
        db,
        tenant_id=ctx.tenant_id,
        business_id=body.business_id,
        audit_run_id=body.audit_run_id,
        reporting_period=body.reporting_period,
        execution_mode=body.execution_mode,
        provider=body.provider,
    )
    db.commit()
    return _to_soa_resp(report)


@router.get("/share-of-answers", response_model=list[ShareOfAnswersResponse])
def list_soa_reports_endpoint(
    business_id: uuid.UUID | None = None,
    reporting_period: str | None = None,
    execution_mode: Literal["live", "mock"] | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[ShareOfAnswersResponse]:
    stmt = select(ShareOfAnswersReport).where(ShareOfAnswersReport.tenant_id == ctx.tenant_id)
    if business_id is not None:
        stmt = stmt.where(ShareOfAnswersReport.business_id == business_id)
    if reporting_period is not None:
        stmt = stmt.where(ShareOfAnswersReport.reporting_period == reporting_period)
    rows = list(db.scalars(stmt.order_by(ShareOfAnswersReport.computed_at.desc())).all())
    if execution_mode is not None:
        rows = [r for r in rows if _extract_mode(r.methodology) == execution_mode]
    return [_to_soa_resp(r) for r in rows]


@router.get("/share-of-answers/{report_id}", response_model=ShareOfAnswersResponse)
def get_soa_report_endpoint(
    report_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> ShareOfAnswersResponse:
    report = db.scalar(
        select(ShareOfAnswersReport).where(
            ShareOfAnswersReport.tenant_id == ctx.tenant_id, ShareOfAnswersReport.id == report_id
        )
    )
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share-of-Answers report not found.")
    return _to_soa_resp(report)
