"""Phase 2 FastAPI router (/v1) for Business Fact Vault, Versioning, Evidence Management & AI Intelligence."""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from browser.policies import FetcherPolicyError, SSRFBlockedError
from core.db import get_db
from core.entities.service import get_business
from core.evidence.service import (
    EvidenceServiceError,
    create_evidence_record,
    download_evidence_file,
    get_evidence_record,
    list_business_evidence,
    review_evidence,
    upload_evidence_file,
)
from core.facts.ai_intelligence import (
    FactExtractionResult,
    compare_vault_and_generate_findings,
    extract_facts_assisted,
)
from core.facts.vault import (
    FactVaultError,
    create_fact,
    get_fact,
    get_fact_history,
    list_fact_evidence,
    list_fact_versions,
    list_facts,
    update_fact,
)
from core.identity.models import IdempotencyKey
from core.identity.rbac import PermissionCode

router = APIRouter(prefix="/v1", tags=["phase2-fact-vault-evidence"])


# --- Schemas ---


class FactCreateRequest(BaseModel):
    category: Literal[
        "identity", "contact", "location", "products_services", "policies", "additional"
    ]
    fact_key: str = Field(min_length=2, max_length=128)
    fact_value: str = Field(min_length=1, max_length=4000)
    structured_value: dict[str, object] | None = None
    location_id: uuid.UUID | None = None
    expires_at: datetime | None = None
    next_review_at: datetime | None = None
    source_notes: str | None = None
    evidence_ids: list[uuid.UUID] = Field(default_factory=list)


class FactUpdateRequest(BaseModel):
    change_reason: str = Field(min_length=3, max_length=1000)
    fact_value: str | None = Field(default=None, min_length=1, max_length=4000)
    structured_value: dict[str, object] | None = None
    category: (
        Literal["identity", "contact", "location", "products_services", "policies", "additional"]
        | None
    ) = None
    location_id: uuid.UUID | None = None
    expires_at: datetime | None = None
    next_review_at: datetime | None = None
    source_notes: str | None = None
    evidence_ids: list[uuid.UUID] | None = None


class FactResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    category: str
    fact_key: str
    fact_value: str
    structured_value: dict[str, object] | None
    location_id: uuid.UUID | None
    verification_status: str
    current_version: int
    expires_at: datetime | None
    next_review_at: datetime | None
    created_by_user_id: uuid.UUID | None
    verified_by_user_id: uuid.UUID | None
    verified_at: datetime | None
    ai_generated: bool
    source_notes: str | None
    created_at: datetime
    updated_at: datetime


class FactVersionResponse(BaseModel):
    id: uuid.UUID
    fact_id: uuid.UUID
    version_number: int
    fact_key: str
    category: str
    previous_value: str | None
    new_value: str
    previous_structured_value: dict[str, object] | None
    new_structured_value: dict[str, object] | None
    verification_status_at_version: str
    change_reason: str
    changed_by_user_id: uuid.UUID | None
    evidence_ids_snapshot: list[str]
    created_at: datetime


class EvidenceCreateRequest(BaseModel):
    evidence_type: Literal[
        "official_website",
        "business_document",
        "license_certification",
        "registration_document",
        "official_profile",
        "authorized_api",
        "user_submitted",
        "uploaded_file",
        "other",
    ] = "official_website"
    source_name: str = Field(min_length=2, max_length=255)
    source_url: str | None = Field(default=None, max_length=2048)
    notes: str | None = None
    expires_at: datetime | None = None
    content_text: str | None = None


class EvidenceUploadRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=3, max_length=128)
    content_base64: str = Field(min_length=1)
    evidence_type: Literal[
        "business_document",
        "license_certification",
        "registration_document",
        "user_submitted",
        "uploaded_file",
        "other",
    ] = "uploaded_file"
    source_name: str | None = None
    notes: str | None = None
    expires_at: datetime | None = None


class EvidenceReviewRequest(BaseModel):
    decision: Literal["verified", "rejected", "expired"]
    notes: str = Field(min_length=3, max_length=2000)


class EvidenceResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID | None
    evidence_object_id: uuid.UUID | None
    evidence_type: str
    source_name: str | None
    source_ref: str
    original_filename: str | None
    content_sha256: str
    verification_status: str
    uploaded_by_user_id: uuid.UUID | None
    reviewed_by_user_id: uuid.UUID | None
    reviewed_at: datetime | None
    expires_at: datetime | None
    last_checked_at: datetime | None
    notes: str | None
    collected_at: datetime


class FactDetailResponse(BaseModel):
    fact: FactResponse
    evidence: list[EvidenceResponse]


class AiExtractRequest(BaseModel):
    source_text: str | None = None
    website_url: str | None = None
    persist_as_drafts: bool = True


def _to_fact_resp(f: Any) -> FactResponse:
    return FactResponse(
        id=f.id,
        tenant_id=f.tenant_id,
        business_id=f.business_id,
        category=f.category,
        fact_key=f.fact_key,
        fact_value=f.fact_value,
        structured_value=f.structured_value,
        location_id=f.location_id,
        verification_status=f.verification_status,
        current_version=f.current_version,
        expires_at=f.expires_at,
        next_review_at=f.next_review_at,
        created_by_user_id=f.created_by_user_id,
        verified_by_user_id=f.verified_by_user_id,
        verified_at=f.verified_at,
        ai_generated=f.ai_generated,
        source_notes=f.source_notes,
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


def _to_ev_resp(e: Any) -> EvidenceResponse:
    return EvidenceResponse(
        id=e.id,
        tenant_id=e.tenant_id,
        business_id=e.business_id,
        evidence_object_id=e.evidence_object_id,
        evidence_type=e.evidence_type,
        source_name=e.source_name,
        source_ref=e.source_ref,
        original_filename=e.original_filename,
        content_sha256=e.content_sha256,
        verification_status=e.verification_status,
        uploaded_by_user_id=e.uploaded_by_user_id,
        reviewed_by_user_id=e.reviewed_by_user_id,
        reviewed_at=e.reviewed_at,
        expires_at=e.expires_at,
        last_checked_at=e.last_checked_at,
        notes=e.notes,
        collected_at=e.collected_at,
    )


def _to_ver_resp(v: Any) -> FactVersionResponse:
    return FactVersionResponse(
        id=v.id,
        fact_id=v.fact_id,
        version_number=v.version_number,
        fact_key=v.fact_key,
        category=v.category,
        previous_value=v.previous_value,
        new_value=v.new_value,
        previous_structured_value=v.previous_structured_value,
        new_structured_value=v.new_structured_value,
        verification_status_at_version=v.verification_status_at_version,
        change_reason=v.change_reason,
        changed_by_user_id=v.changed_by_user_id,
        evidence_ids_snapshot=list(v.evidence_ids_snapshot),
        created_at=v.created_at,
    )


# --- Module A & D: Facts & Versioning ---


@router.get("/businesses/{business_id}/facts", response_model=list[FactResponse])
def list_business_facts_endpoint(
    business_id: uuid.UUID,
    category: str | None = None,
    verification_status: str | None = None,
    location_id: uuid.UUID | None = None,
    search: str | None = None,
    sort_by: Literal["updated_at", "created_at", "fact_key", "category"] = "updated_at",
    sort_dir: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[FactResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    rows = list_facts(
        db,
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        category=category,
        verification_status=verification_status,
        location_id=location_id,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )
    return [_to_fact_resp(f) for f in rows]


@router.post(
    "/businesses/{business_id}/facts",
    response_model=FactResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_business_fact_endpoint(
    business_id: uuid.UUID,
    body: FactCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> FactResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")

    endpoint_sig = f"POST /v1/businesses/{business_id}/facts"
    if idempotency_key:
        existing = db.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.tenant_id == ctx.tenant_id,
                IdempotencyKey.key == idempotency_key,
                IdempotencyKey.endpoint == endpoint_sig,
            )
        )
        if existing is not None:
            return FactResponse.model_validate_json(existing.response_body)

    try:
        fact = create_fact(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            actor_user_id=ctx.user.id,
            category=body.category,
            fact_key=body.fact_key,
            fact_value=body.fact_value,
            structured_value=body.structured_value,
            location_id=body.location_id,
            expires_at=body.expires_at,
            next_review_at=body.next_review_at,
            source_notes=body.source_notes,
            evidence_ids=body.evidence_ids,
        )
    except FactVaultError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    resp = _to_fact_resp(fact)
    if idempotency_key:
        db.add(
            IdempotencyKey(
                tenant_id=ctx.tenant_id,
                key=idempotency_key,
                endpoint=endpoint_sig,
                response_status=status.HTTP_201_CREATED,
                response_body=json.dumps(resp.model_dump(mode="json")),
            )
        )
    db.commit()
    return resp


@router.get("/facts/{fact_id}", response_model=FactDetailResponse)
def get_fact_detail_endpoint(
    fact_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> FactDetailResponse:
    fact = get_fact(db, tenant_id=ctx.tenant_id, fact_id=fact_id)
    if fact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fact not found.")
    ev_list = list_fact_evidence(db, tenant_id=ctx.tenant_id, fact_id=fact.id)
    return FactDetailResponse(fact=_to_fact_resp(fact), evidence=[_to_ev_resp(e) for e in ev_list])


@router.patch("/facts/{fact_id}", response_model=FactResponse)
def update_fact_endpoint(
    fact_id: uuid.UUID,
    body: FactUpdateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> FactResponse:
    try:
        fact = update_fact(
            db,
            tenant_id=ctx.tenant_id,
            fact_id=fact_id,
            actor_user_id=ctx.user.id,
            change_reason=body.change_reason,
            fact_value=body.fact_value,
            structured_value=body.structured_value,
            category=body.category,
            location_id=body.location_id,
            expires_at=body.expires_at,
            next_review_at=body.next_review_at,
            source_notes=body.source_notes,
            evidence_ids=body.evidence_ids,
        )
    except FactVaultError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_fact_resp(fact)


@router.get("/facts/{fact_id}/versions", response_model=list[FactVersionResponse])
def list_fact_versions_endpoint(
    fact_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[FactVersionResponse]:
    if get_fact(db, tenant_id=ctx.tenant_id, fact_id=fact_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fact not found.")
    return [_to_ver_resp(v) for v in list_fact_versions(db, tenant_id=ctx.tenant_id, fact_id=fact_id)]


@router.get("/facts/{fact_id}/history")
def get_fact_history_endpoint(
    fact_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if get_fact(db, tenant_id=ctx.tenant_id, fact_id=fact_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fact not found.")
    hist = get_fact_history(db, tenant_id=ctx.tenant_id, fact_id=fact_id)
    return {
        "versions": [_to_ver_resp(v).model_dump(mode="json") for v in hist["versions"]],
        "verifications": [
            {
                "id": str(r.id),
                "fact_version_number": r.fact_version_number,
                "status": r.status,
                "decision_reason": r.decision_reason,
                "submitted_at": r.submitted_at.isoformat(),
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
            }
            for r in hist["verifications"]
        ],
        "changes": [
            {
                "id": str(c.id),
                "existing_value": c.existing_value,
                "proposed_value": c.proposed_value,
                "status": c.status,
                "reason": c.reason,
                "applied_version_number": c.applied_version_number,
                "created_at": c.created_at.isoformat(),
            }
            for c in hist["changes"]
        ],
        "audit_events": [
            {
                "id": str(a.id),
                "event_type": a.event_type,
                "details": a.details,
                "created_at": a.created_at.isoformat(),
            }
            for a in hist["audit_events"]
        ],
    }


# --- Module B: Evidence Management ---


@router.get("/businesses/{business_id}/evidence", response_model=list[EvidenceResponse])
def list_evidence_endpoint(
    business_id: uuid.UUID,
    verification_status: str | None = None,
    evidence_type: str | None = None,
    search: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> list[EvidenceResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    rows = list_business_evidence(
        db,
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        verification_status=verification_status,
        evidence_type=evidence_type,
        search=search,
        limit=limit,
        offset=offset,
    )
    return [_to_ev_resp(e) for e in rows]


@router.post(
    "/businesses/{business_id}/evidence",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_evidence_endpoint(
    business_id: uuid.UUID,
    body: EvidenceCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    try:
        rec = create_evidence_record(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            actor_user_id=ctx.user.id,
            evidence_type=body.evidence_type,
            source_name=body.source_name,
            source_url=body.source_url,
            notes=body.notes,
            expires_at=body.expires_at,
            content_text=body.content_text,
        )
    except EvidenceServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    return _to_ev_resp(rec)


@router.post(
    "/businesses/{business_id}/evidence/upload",
    response_model=EvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_evidence_endpoint(
    business_id: uuid.UUID,
    body: EvidenceUploadRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_WRITE)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    try:
        raw = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid base64 file content."
        ) from exc

    try:
        rec = upload_evidence_file(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            actor_user_id=ctx.user.id,
            data=raw,
            filename=body.filename,
            content_type=body.content_type,
            evidence_type=body.evidence_type,
            source_name=body.source_name,
            notes=body.notes,
            expires_at=body.expires_at,
        )
    except EvidenceServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    return _to_ev_resp(rec)


@router.get("/evidence/{evidence_id}", response_model=EvidenceResponse)
def get_evidence_endpoint(
    evidence_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    rec = get_evidence_record(db, tenant_id=ctx.tenant_id, evidence_id=evidence_id)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found.")
    return _to_ev_resp(rec)


@router.get("/evidence/{evidence_id}/download")
def download_evidence_endpoint(
    evidence_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.EVIDENCE_READ)),
    db: Session = Depends(get_db),
) -> Response:
    try:
        raw, content_type, filename = download_evidence_file(
            db, tenant_id=ctx.tenant_id, evidence_id=evidence_id
        )
    except EvidenceServiceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(
        content=raw,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/evidence/{evidence_id}/review", response_model=EvidenceResponse)
def review_evidence_endpoint(
    evidence_id: uuid.UUID,
    body: EvidenceReviewRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_VERIFY)),
    db: Session = Depends(get_db),
) -> EvidenceResponse:
    try:
        rec = review_evidence(
            db,
            tenant_id=ctx.tenant_id,
            evidence_id=evidence_id,
            reviewer_user_id=ctx.user.id,
            decision=body.decision,
            notes=body.notes,
        )
    except EvidenceServiceError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_ev_resp(rec)


# --- Module G: AI-Assisted Fact Intelligence ---


@router.post("/businesses/{business_id}/facts/ai-extract", response_model=FactExtractionResult)
def ai_extract_facts_endpoint(
    business_id: uuid.UUID,
    body: AiExtractRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> FactExtractionResult:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    try:
        result = extract_facts_assisted(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            actor_user_id=ctx.user.id,
            source_text=body.source_text,
            website_url=body.website_url,
            persist_as_drafts=body.persist_as_drafts,
        )
    except (ValueError, SSRFBlockedError, FetcherPolicyError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    return result


@router.post("/businesses/{business_id}/facts/compare")
def compare_facts_endpoint(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    findings = compare_vault_and_generate_findings(
        db, tenant_id=ctx.tenant_id, business_id=business_id, actor_user_id=ctx.user.id
    )
    db.commit()
    return {
        "findings_created": len(findings),
        "finding_ids": [str(f.id) for f in findings],
    }
