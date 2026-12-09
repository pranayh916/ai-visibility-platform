"""Phase 2 FastAPI router (/v1) for Verification Workflow, Claims Integration, Findings & Verified Fixes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.db import get_db
from core.entities.service import get_business
from core.facts.changes import (
    ChangeManagementError,
    apply_change,
    approve_change,
    get_change,
    list_changes,
    propose_change,
    reject_change,
)
from core.facts.claims_findings import (
    ClaimsFindingsError,
    create_finding,
    link_claim_to_fact,
    list_business_claims_with_links,
    list_findings,
    resolve_or_dismiss_finding,
)
from core.facts.verification import (
    VerificationError,
    approve_verification,
    list_verifications,
    reject_verification,
    request_verification_changes,
    submit_fact_for_verification,
)
from core.identity.rbac import PermissionCode

router = APIRouter(prefix="/v1", tags=["phase2-verification-findings-fixes"])


# --- Schemas ---


class VerificationSubmitRequest(BaseModel):
    ai_recommendation: str | None = None


class VerificationDecisionRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class VerificationReviewResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    fact_id: uuid.UUID
    fact_version_number: int
    status: str
    submitted_by_user_id: uuid.UUID | None
    reviewer_user_id: uuid.UUID | None
    decision_reason: str | None
    ai_recommendation: str | None
    submitted_at: datetime
    reviewed_at: datetime | None


class ClaimLinkRequest(BaseModel):
    fact_id: uuid.UUID
    claim_status: Literal[
        "draft", "submitted", "under_review", "supported", "unsupported", "rejected", "archived"
    ] = "under_review"
    evidence_record_id: uuid.UUID | None = None
    notes: str | None = None


class FindingCreateRequest(BaseModel):
    finding_type: str = Field(min_length=2, max_length=64)
    description: str = Field(min_length=5, max_length=3000)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    detection_source: str = "manual"
    related_fact_id: uuid.UUID | None = None
    recommended_action: str | None = None
    evidence_ids: list[uuid.UUID] = Field(default_factory=list)


class FindingResolutionRequest(BaseModel):
    resolution_notes: str = Field(min_length=3, max_length=2000)


class FindingResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    related_fact_id: uuid.UUID | None
    finding_type: str
    description: str
    severity: str
    status: str
    detection_source: str
    recommended_action: str | None
    resolution_notes: str | None
    resolved_by_user_id: uuid.UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ChangeCreateRequest(BaseModel):
    fact_id: uuid.UUID
    proposed_value: str = Field(min_length=1, max_length=4000)
    proposed_structured_value: dict[str, object] | None = None
    reason: str = Field(min_length=3, max_length=2000)
    related_finding_id: uuid.UUID | None = None
    evidence_ids: list[uuid.UUID] = Field(default_factory=list)
    ai_suggested: bool = False


class ChangeDecisionRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class ChangeResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    fact_id: uuid.UUID
    related_finding_id: uuid.UUID | None
    existing_value: str
    proposed_value: str
    proposed_structured_value: dict[str, object] | None
    reason: str
    status: str
    ai_suggested: bool
    created_by_user_id: uuid.UUID | None
    reviewed_by_user_id: uuid.UUID | None
    approval_reason: str | None
    rejection_reason: str | None
    applied_version_number: int | None
    created_at: datetime
    reviewed_at: datetime | None
    applied_at: datetime | None


def _to_v_resp(r: Any) -> VerificationReviewResponse:
    return VerificationReviewResponse(
        id=r.id,
        tenant_id=r.tenant_id,
        business_id=r.business_id,
        fact_id=r.fact_id,
        fact_version_number=r.fact_version_number,
        status=r.status,
        submitted_by_user_id=r.submitted_by_user_id,
        reviewer_user_id=r.reviewer_user_id,
        decision_reason=r.decision_reason,
        ai_recommendation=r.ai_recommendation,
        submitted_at=r.submitted_at,
        reviewed_at=r.reviewed_at,
    )


def _to_f_resp(f: Any) -> FindingResponse:
    return FindingResponse(
        id=f.id,
        tenant_id=f.tenant_id,
        business_id=f.business_id,
        related_fact_id=f.related_fact_id,
        finding_type=f.finding_type,
        description=f.description,
        severity=f.severity,
        status=f.status,
        detection_source=f.detection_source,
        recommended_action=f.recommended_action,
        resolution_notes=f.resolution_notes,
        resolved_by_user_id=f.resolved_by_user_id,
        resolved_at=f.resolved_at,
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


def _to_c_resp(c: Any) -> ChangeResponse:
    return ChangeResponse(
        id=c.id,
        tenant_id=c.tenant_id,
        business_id=c.business_id,
        fact_id=c.fact_id,
        related_finding_id=c.related_finding_id,
        existing_value=c.existing_value,
        proposed_value=c.proposed_value,
        proposed_structured_value=c.proposed_structured_value,
        reason=c.reason,
        status=c.status,
        ai_suggested=c.ai_suggested,
        created_by_user_id=c.created_by_user_id,
        reviewed_by_user_id=c.reviewed_by_user_id,
        approval_reason=c.approval_reason,
        rejection_reason=c.rejection_reason,
        applied_version_number=c.applied_version_number,
        created_at=c.created_at,
        reviewed_at=c.reviewed_at,
        applied_at=c.applied_at,
    )


# --- Module C: Verification Workflow ---


@router.post(
    "/facts/{fact_id}/submit-verification",
    response_model=VerificationReviewResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_verification_endpoint(
    fact_id: uuid.UUID,
    body: VerificationSubmitRequest | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> VerificationReviewResponse:
    try:
        review = submit_fact_for_verification(
            db,
            tenant_id=ctx.tenant_id,
            fact_id=fact_id,
            actor_user_id=ctx.user.id,
            ai_recommendation=body.ai_recommendation if body else None,
        )
    except VerificationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_v_resp(review)


@router.get("/verifications", response_model=list[VerificationReviewResponse])
def list_verifications_endpoint(
    review_status: str | None = Query(default=None, alias="status"),
    business_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[VerificationReviewResponse]:
    rows = list_verifications(
        db,
        tenant_id=ctx.tenant_id,
        status=review_status,
        business_id=business_id,
        limit=limit,
        offset=offset,
    )
    return [_to_v_resp(r) for r in rows]


@router.post("/verifications/{verification_id}/approve", response_model=VerificationReviewResponse)
def approve_verification_endpoint(
    verification_id: uuid.UUID,
    body: VerificationDecisionRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_VERIFY)),
    db: Session = Depends(get_db),
) -> VerificationReviewResponse:
    try:
        review = approve_verification(
            db,
            tenant_id=ctx.tenant_id,
            verification_id=verification_id,
            reviewer_user_id=ctx.user.id,
            reason=body.reason,
        )
    except VerificationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_v_resp(review)


@router.post("/verifications/{verification_id}/reject", response_model=VerificationReviewResponse)
def reject_verification_endpoint(
    verification_id: uuid.UUID,
    body: VerificationDecisionRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_VERIFY)),
    db: Session = Depends(get_db),
) -> VerificationReviewResponse:
    try:
        review = reject_verification(
            db,
            tenant_id=ctx.tenant_id,
            verification_id=verification_id,
            reviewer_user_id=ctx.user.id,
            reason=body.reason,
        )
    except VerificationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_v_resp(review)


@router.post(
    "/verifications/{verification_id}/request-changes",
    response_model=VerificationReviewResponse,
)
def request_changes_verification_endpoint(
    verification_id: uuid.UUID,
    body: VerificationDecisionRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_VERIFY)),
    db: Session = Depends(get_db),
) -> VerificationReviewResponse:
    try:
        review = request_verification_changes(
            db,
            tenant_id=ctx.tenant_id,
            verification_id=verification_id,
            reviewer_user_id=ctx.user.id,
            reason=body.reason,
        )
    except VerificationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_v_resp(review)


# --- Module E: Claims Integration & Findings ---


@router.get("/businesses/{business_id}/claims")
def list_business_claims_endpoint(
    business_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    rows = list_business_claims_with_links(
        db, tenant_id=ctx.tenant_id, business_id=business_id, limit=limit, offset=offset
    )
    return [
        {
            "id": str(claim.id),
            "provider": claim.provider,
            "model": claim.model,
            "brand_role": claim.brand_role,
            "factual_claims": list(claim.factual_claims),
            "services_claimed": list(claim.services_claimed),
            "citations": list(claim.citations),
            "adjudication_status": claim.adjudication_status,
            "created_at": claim.created_at.isoformat(),
            "fact_links": [
                {
                    "id": str(lnk.id),
                    "fact_id": str(lnk.fact_id),
                    "evidence_record_id": str(lnk.evidence_record_id) if lnk.evidence_record_id else None,
                    "claim_status": lnk.claim_status,
                    "notes": lnk.notes,
                }
                for lnk in links
            ],
        }
        for claim, links in rows
    ]


@router.post("/businesses/{business_id}/claims/{claim_id}/link-fact", status_code=status.HTTP_201_CREATED)
def link_claim_fact_endpoint(
    business_id: uuid.UUID,
    claim_id: uuid.UUID,
    body: ClaimLinkRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        lnk = link_claim_to_fact(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            extracted_claim_id=claim_id,
            fact_id=body.fact_id,
            actor_user_id=ctx.user.id,
            claim_status=body.claim_status,
            evidence_record_id=body.evidence_record_id,
            notes=body.notes,
        )
    except ClaimsFindingsError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return {
        "id": str(lnk.id),
        "extracted_claim_id": str(lnk.extracted_claim_id),
        "fact_id": str(lnk.fact_id),
        "claim_status": lnk.claim_status,
    }


@router.get("/businesses/{business_id}/findings", response_model=list[FindingResponse])
def list_findings_endpoint(
    business_id: uuid.UUID,
    severity: str | None = None,
    finding_status: str | None = Query(default=None, alias="status"),
    finding_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[FindingResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    rows = list_findings(
        db,
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        severity=severity,
        status=finding_status,
        finding_type=finding_type,
        limit=limit,
        offset=offset,
    )
    return [_to_f_resp(f) for f in rows]


@router.post(
    "/businesses/{business_id}/findings",
    response_model=FindingResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_finding_endpoint(
    business_id: uuid.UUID,
    body: FindingCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> FindingResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    try:
        finding = create_finding(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            actor_user_id=ctx.user.id,
            finding_type=body.finding_type,
            description=body.description,
            severity=body.severity,
            detection_source=body.detection_source,
            related_fact_id=body.related_fact_id,
            recommended_action=body.recommended_action,
            evidence_ids=body.evidence_ids,
        )
    except ClaimsFindingsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    return _to_f_resp(finding)


@router.post("/findings/{finding_id}/resolve", response_model=FindingResponse)
def resolve_finding_endpoint(
    finding_id: uuid.UUID,
    body: FindingResolutionRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> FindingResponse:
    try:
        finding = resolve_or_dismiss_finding(
            db,
            tenant_id=ctx.tenant_id,
            finding_id=finding_id,
            actor_user_id=ctx.user.id,
            target_status="resolved",
            resolution_notes=body.resolution_notes,
        )
    except ClaimsFindingsError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_f_resp(finding)


@router.post("/findings/{finding_id}/dismiss", response_model=FindingResponse)
def dismiss_finding_endpoint(
    finding_id: uuid.UUID,
    body: FindingResolutionRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> FindingResponse:
    try:
        finding = resolve_or_dismiss_finding(
            db,
            tenant_id=ctx.tenant_id,
            finding_id=finding_id,
            actor_user_id=ctx.user.id,
            target_status="dismissed",
            resolution_notes=body.resolution_notes,
        )
    except ClaimsFindingsError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_f_resp(finding)


# --- Module F: Verified Fixes & Change Management ---


@router.get("/businesses/{business_id}/changes", response_model=list[ChangeResponse])
def list_changes_endpoint(
    business_id: uuid.UUID,
    change_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[ChangeResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    rows = list_changes(
        db,
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        status=change_status,
        limit=limit,
        offset=offset,
    )
    return [_to_c_resp(c) for c in rows]


@router.post(
    "/businesses/{business_id}/changes",
    response_model=ChangeResponse,
    status_code=status.HTTP_201_CREATED,
)
def propose_change_endpoint(
    business_id: uuid.UUID,
    body: ChangeCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> ChangeResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    try:
        change = propose_change(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            fact_id=body.fact_id,
            actor_user_id=ctx.user.id,
            proposed_value=body.proposed_value,
            proposed_structured_value=body.proposed_structured_value,
            reason=body.reason,
            related_finding_id=body.related_finding_id,
            evidence_ids=body.evidence_ids,
            ai_suggested=body.ai_suggested,
        )
    except ChangeManagementError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_c_resp(change)


@router.get("/changes/{change_id}", response_model=ChangeResponse)
def get_change_endpoint(
    change_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> ChangeResponse:
    change = get_change(db, tenant_id=ctx.tenant_id, change_id=change_id)
    if change is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change not found.")
    return _to_c_resp(change)


@router.post("/changes/{change_id}/approve", response_model=ChangeResponse)
def approve_change_endpoint(
    change_id: uuid.UUID,
    body: ChangeDecisionRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.CHANGE_APPROVE)),
    db: Session = Depends(get_db),
) -> ChangeResponse:
    try:
        change = approve_change(
            db,
            tenant_id=ctx.tenant_id,
            change_id=change_id,
            reviewer_user_id=ctx.user.id,
            approval_reason=body.reason,
        )
    except ChangeManagementError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_c_resp(change)


@router.post("/changes/{change_id}/reject", response_model=ChangeResponse)
def reject_change_endpoint(
    change_id: uuid.UUID,
    body: ChangeDecisionRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.CHANGE_APPROVE)),
    db: Session = Depends(get_db),
) -> ChangeResponse:
    try:
        change = reject_change(
            db,
            tenant_id=ctx.tenant_id,
            change_id=change_id,
            reviewer_user_id=ctx.user.id,
            rejection_reason=body.reason,
        )
    except ChangeManagementError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_c_resp(change)


@router.post("/changes/{change_id}/apply", response_model=ChangeResponse)
def apply_change_endpoint(
    change_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.CHANGE_APPROVE)),
    db: Session = Depends(get_db),
) -> ChangeResponse:
    try:
        change, _fact, _version = apply_change(
            db,
            tenant_id=ctx.tenant_id,
            change_id=change_id,
            actor_user_id=ctx.user.id,
        )
    except ChangeManagementError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_c_resp(change)
