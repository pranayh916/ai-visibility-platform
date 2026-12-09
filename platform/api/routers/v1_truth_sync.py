"""Phase 3 FastAPI router (/v1) for Truth Sources, Monitoring, Observations, Drifts & Reconciliation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from browser.policies import SSRFBlockedError
from core.db import get_db
from core.entities.service import get_business
from core.identity.rbac import PermissionCode
from core.truth_sync.agents import MasterOrchestrator, TruthSyncOrchestrationReport
from core.truth_sync.models import (
    DriftRecord,
    DriftScore,
    FactObservation,
    ReconciliationRecord,
    SourceCheckRun,
)
from core.truth_sync.monitoring import check_truth_source
from core.truth_sync.reconciliation import (
    ReconciliationError,
    confirm_drift,
    dismiss_drift,
    mark_drift_under_review,
    propose_fix_from_drift,
)
from core.truth_sync.registry import (
    TruthSourceError,
    get_or_create_monitoring_schedule,
    get_truth_source,
    list_truth_sources,
    register_truth_source,
    set_monitoring_active,
    update_truth_source,
)

router = APIRouter(prefix="/v1", tags=["phase3-truth-sync-drift"])


# --- Schemas ---


class TruthSourceCreateRequest(BaseModel):
    source_type: Literal[
        "official_website",
        "location_page",
        "uploaded_document",
        "authorized_api",
        "approved_profile",
        "other",
    ] = "official_website"
    source_name: str = Field(min_length=2, max_length=255)
    source_url: str | None = Field(default=None, max_length=2048)
    source_ownership: Literal["business_owned", "third_party_approved", "regulator"] = "business_owned"
    trust_classification: Literal["primary", "high", "medium", "advisory"] = "high"
    authority_scopes: list[str] = Field(default_factory=list)
    monitoring_frequency_hours: int = Field(default=24, ge=1, le=720)


class TruthSourceUpdateRequest(BaseModel):
    source_name: str | None = Field(default=None, min_length=2, max_length=255)
    trust_classification: Literal["primary", "high", "medium", "advisory"] | None = None
    authority_scopes: list[str] | None = None
    monitoring_frequency_hours: int | None = Field(default=None, ge=1, le=720)
    is_enabled: bool | None = None


class TruthSourceResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    source_type: str
    source_name: str
    source_url: str | None
    source_ownership: str
    trust_classification: str
    authority_scopes: list[str]
    monitoring_frequency_hours: int
    is_enabled: bool
    status: str
    http_etag: str | None
    http_last_modified: str | None
    last_content_hash: str | None
    last_checked_at: datetime | None
    last_successful_check_at: datetime | None
    last_error: str | None
    created_at: datetime


class MonitoringSettingsRequest(BaseModel):
    default_frequency_hours: int | None = Field(default=None, ge=1, le=720)
    stale_review_days: int | None = Field(default=None, ge=1, le=730)
    min_confidence_for_drift: float | None = Field(default=None, ge=0.0, le=1.0)
    critical_threshold: int | None = Field(default=None, ge=1, le=100)
    high_threshold: int | None = Field(default=None, ge=1, le=100)
    medium_threshold: int | None = Field(default=None, ge=1, le=100)
    notify_on_critical: bool | None = None
    notify_on_high: bool | None = None
    notify_on_source_failure: bool | None = None


class MonitoringScheduleResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    is_active: bool
    default_frequency_hours: int
    stale_review_days: int
    min_confidence_for_drift: float
    critical_threshold: int
    high_threshold: int
    medium_threshold: int
    notify_on_critical: bool
    notify_on_high: bool
    notify_on_source_failure: bool
    next_run_at: datetime | None


class CheckRunResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    truth_source_id: uuid.UUID
    snapshot_id: uuid.UUID | None
    status: str
    http_status_code: int | None
    observations_created: int
    drifts_detected: int
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


class FactObservationResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    related_fact_id: uuid.UUID | None
    truth_source_id: uuid.UUID | None
    snapshot_id: uuid.UUID | None
    fact_category: str
    fact_key: str
    observed_value: str | None
    observation_type: str
    extraction_method: str
    ai_provider: str | None
    ai_model: str | None
    confidence_score: float
    review_status: str
    observed_at: datetime


class DriftRecordResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    fact_id: uuid.UUID | None
    observation_id: uuid.UUID | None
    fact_key: str
    previous_value: str | None
    newly_observed_value: str | None
    source_references: list[dict[str, object]]
    drift_category: str
    severity: str
    confidence: float
    status: str
    recommended_action: str | None
    ai_explanation: str | None
    first_detected_at: datetime
    last_detected_at: datetime


class DriftReviewRequest(BaseModel):
    notes: str = Field(min_length=3, max_length=2000)
    false_positive: bool = False


class ProposeFixFromDriftRequest(BaseModel):
    proposed_value: str | None = Field(default=None, max_length=4000)
    reason: str = Field(default="Proposed from reconciled drift record.", min_length=3, max_length=2000)


class ReconciliationResponse(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    drift_id: uuid.UUID
    fact_change_id: uuid.UUID | None
    decision: str
    reviewer_user_id: uuid.UUID | None
    notes: str
    created_at: datetime


def _to_src(s: Any) -> TruthSourceResponse:
    return TruthSourceResponse(
        id=s.id,
        tenant_id=s.tenant_id,
        business_id=s.business_id,
        source_type=s.source_type,
        source_name=s.source_name,
        source_url=s.source_url,
        source_ownership=s.source_ownership,
        trust_classification=s.trust_classification,
        authority_scopes=list(s.authority_scopes or []),
        monitoring_frequency_hours=s.monitoring_frequency_hours,
        is_enabled=s.is_enabled,
        status=s.status,
        http_etag=s.http_etag,
        http_last_modified=s.http_last_modified,
        last_content_hash=s.last_content_hash,
        last_checked_at=s.last_checked_at,
        last_successful_check_at=s.last_successful_check_at,
        last_error=s.last_error,
        created_at=s.created_at,
    )


def _to_sched(s: Any) -> MonitoringScheduleResponse:
    return MonitoringScheduleResponse(
        id=s.id,
        business_id=s.business_id,
        is_active=s.is_active,
        default_frequency_hours=s.default_frequency_hours,
        stale_review_days=s.stale_review_days,
        min_confidence_for_drift=s.min_confidence_for_drift,
        critical_threshold=s.critical_threshold,
        high_threshold=s.high_threshold,
        medium_threshold=s.medium_threshold,
        notify_on_critical=s.notify_on_critical,
        notify_on_high=s.notify_on_high,
        notify_on_source_failure=s.notify_on_source_failure,
        next_run_at=s.next_run_at,
    )


def _to_run(r: Any) -> CheckRunResponse:
    return CheckRunResponse(
        id=r.id,
        business_id=r.business_id,
        truth_source_id=r.truth_source_id,
        snapshot_id=r.snapshot_id,
        status=r.status,
        http_status_code=r.http_status_code,
        observations_created=r.observations_created,
        drifts_detected=r.drifts_detected,
        error_message=r.error_message,
        started_at=r.started_at,
        completed_at=r.completed_at,
    )


def _to_obs(o: Any) -> FactObservationResponse:
    return FactObservationResponse(
        id=o.id,
        business_id=o.business_id,
        related_fact_id=o.related_fact_id,
        truth_source_id=o.truth_source_id,
        snapshot_id=o.snapshot_id,
        fact_category=o.fact_category,
        fact_key=o.fact_key,
        observed_value=o.observed_value,
        observation_type=o.observation_type,
        extraction_method=o.extraction_method,
        ai_provider=o.ai_provider,
        ai_model=o.ai_model,
        confidence_score=o.confidence_score,
        review_status=o.review_status,
        observed_at=o.observed_at,
    )


def _to_drift(d: Any) -> DriftRecordResponse:
    return DriftRecordResponse(
        id=d.id,
        business_id=d.business_id,
        fact_id=d.fact_id,
        observation_id=d.observation_id,
        fact_key=d.fact_key,
        previous_value=d.previous_value,
        newly_observed_value=d.newly_observed_value,
        source_references=list(d.source_references or []),
        drift_category=d.drift_category,
        severity=d.severity,
        confidence=d.confidence,
        status=d.status,
        recommended_action=d.recommended_action,
        ai_explanation=d.ai_explanation,
        first_detected_at=d.first_detected_at,
        last_detected_at=d.last_detected_at,
    )


def _to_rec(r: Any) -> ReconciliationResponse:
    return ReconciliationResponse(
        id=r.id,
        business_id=r.business_id,
        drift_id=r.drift_id,
        fact_change_id=r.fact_change_id,
        decision=r.decision,
        reviewer_user_id=r.reviewer_user_id,
        notes=r.notes,
        created_at=r.created_at,
    )


# --- Truth Sources ---


@router.get("/businesses/{business_id}/truth-sources", response_model=list[TruthSourceResponse])
def list_truth_sources_endpoint(
    business_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[TruthSourceResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return [
        _to_src(s)
        for s in list_truth_sources(
            db, tenant_id=ctx.tenant_id, business_id=business_id, limit=limit, offset=offset
        )
    ]


@router.post(
    "/businesses/{business_id}/truth-sources",
    response_model=TruthSourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_truth_source_endpoint(
    business_id: uuid.UUID,
    body: TruthSourceCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> TruthSourceResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    try:
        src = register_truth_source(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            actor_user_id=ctx.user.id,
            source_type=body.source_type,
            source_name=body.source_name,
            source_url=body.source_url,
            source_ownership=body.source_ownership,
            trust_classification=body.trust_classification,
            authority_scopes=body.authority_scopes,
            monitoring_frequency_hours=body.monitoring_frequency_hours,
        )
    except (TruthSourceError, SSRFBlockedError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    return _to_src(src)


@router.get("/truth-sources/{source_id}", response_model=TruthSourceResponse)
def get_truth_source_endpoint(
    source_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> TruthSourceResponse:
    src = get_truth_source(db, tenant_id=ctx.tenant_id, source_id=source_id)
    if src is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Truth source not found.")
    return _to_src(src)


@router.patch("/truth-sources/{source_id}", response_model=TruthSourceResponse)
def update_truth_source_endpoint(
    source_id: uuid.UUID,
    body: TruthSourceUpdateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> TruthSourceResponse:
    try:
        src = update_truth_source(
            db,
            tenant_id=ctx.tenant_id,
            source_id=source_id,
            actor_user_id=ctx.user.id,
            source_name=body.source_name,
            trust_classification=body.trust_classification,
            authority_scopes=body.authority_scopes,
            monitoring_frequency_hours=body.monitoring_frequency_hours,
            is_enabled=body.is_enabled,
        )
    except TruthSourceError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_src(src)


@router.post("/truth-sources/{source_id}/check", response_model=CheckRunResponse)
def check_truth_source_endpoint(
    source_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> CheckRunResponse:
    try:
        run = check_truth_source(
            db, tenant_id=ctx.tenant_id, source_id=source_id, actor_user_id=ctx.user.id
        )
    except ValueError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_run(run)


# --- Monitoring ---


@router.get("/businesses/{business_id}/monitoring", response_model=MonitoringScheduleResponse)
def get_monitoring_endpoint(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> MonitoringScheduleResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    sched = get_or_create_monitoring_schedule(db, tenant_id=ctx.tenant_id, business_id=business_id)
    db.commit()
    return _to_sched(sched)


@router.post("/businesses/{business_id}/monitoring/start", response_model=MonitoringScheduleResponse)
def start_monitoring_endpoint(
    business_id: uuid.UUID,
    body: MonitoringSettingsRequest | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> MonitoringScheduleResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    sched = set_monitoring_active(
        db,
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        actor_user_id=ctx.user.id,
        is_active=True,
        **(body.model_dump() if body else {}),
    )
    db.commit()
    return _to_sched(sched)


@router.post("/businesses/{business_id}/monitoring/pause", response_model=MonitoringScheduleResponse)
def pause_monitoring_endpoint(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> MonitoringScheduleResponse:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    sched = set_monitoring_active(
        db,
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        actor_user_id=ctx.user.id,
        is_active=False,
    )
    db.commit()
    return _to_sched(sched)


@router.post(
    "/businesses/{business_id}/monitoring/run-orchestrator",
    response_model=TruthSyncOrchestrationReport,
)
def run_orchestrator_endpoint(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> TruthSyncOrchestrationReport:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    report = MasterOrchestrator().run_business_truth_sync(
        db, tenant_id=ctx.tenant_id, business_id=business_id, actor_user_id=ctx.user.id
    )
    db.commit()
    return report


@router.get("/monitoring/runs", response_model=list[CheckRunResponse])
def list_monitoring_runs_endpoint(
    business_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[CheckRunResponse]:
    stmt = select(SourceCheckRun).where(SourceCheckRun.tenant_id == ctx.tenant_id)
    if business_id is not None:
        stmt = stmt.where(SourceCheckRun.business_id == business_id)
    rows = list(db.scalars(stmt.order_by(SourceCheckRun.started_at.desc()).limit(limit).offset(offset)).all())
    return [_to_run(r) for r in rows]


# --- Observations ---


@router.get("/businesses/{business_id}/observations", response_model=list[FactObservationResponse])
def list_observations_endpoint(
    business_id: uuid.UUID,
    observation_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[FactObservationResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    stmt = select(FactObservation).where(
        FactObservation.tenant_id == ctx.tenant_id, FactObservation.business_id == business_id
    )
    if observation_type:
        stmt = stmt.where(FactObservation.observation_type == observation_type)
    rows = list(db.scalars(stmt.order_by(FactObservation.observed_at.desc()).limit(limit).offset(offset)).all())
    return [_to_obs(o) for o in rows]


@router.get("/observations/{observation_id}", response_model=FactObservationResponse)
def get_observation_endpoint(
    observation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> FactObservationResponse:
    obs = db.scalar(
        select(FactObservation).where(
            FactObservation.tenant_id == ctx.tenant_id, FactObservation.id == observation_id
        )
    )
    if obs is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Observation not found.")
    return _to_obs(obs)


# --- Drifts & Reconciliation ---


@router.get("/businesses/{business_id}/drifts", response_model=list[DriftRecordResponse])
def list_drifts_endpoint(
    business_id: uuid.UUID,
    severity: str | None = None,
    drift_category: str | None = None,
    drift_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[DriftRecordResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    stmt = select(DriftRecord).where(
        DriftRecord.tenant_id == ctx.tenant_id, DriftRecord.business_id == business_id
    )
    if severity:
        stmt = stmt.where(DriftRecord.severity == severity)
    if drift_category:
        stmt = stmt.where(DriftRecord.drift_category == drift_category)
    if drift_status:
        stmt = stmt.where(DriftRecord.status == drift_status)
    rows = list(db.scalars(stmt.order_by(DriftRecord.first_detected_at.desc()).limit(limit).offset(offset)).all())
    return [_to_drift(d) for d in rows]


@router.get("/drifts/{drift_id}")
def get_drift_detail_endpoint(
    drift_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    drift = db.scalar(
        select(DriftRecord).where(DriftRecord.tenant_id == ctx.tenant_id, DriftRecord.id == drift_id)
    )
    if drift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Drift record not found.")
    score = db.scalar(
        select(DriftScore).where(DriftScore.tenant_id == ctx.tenant_id, DriftScore.drift_id == drift.id)
    )
    recs = list(
        db.scalars(
            select(ReconciliationRecord)
            .where(ReconciliationRecord.tenant_id == ctx.tenant_id, ReconciliationRecord.drift_id == drift.id)
            .order_by(ReconciliationRecord.created_at.desc())
        ).all()
    )
    return {
        "drift": _to_drift(drift).model_dump(mode="json"),
        "score": (
            {
                "total_score": score.total_score,
                "computed_severity": score.computed_severity,
                "factors": score.factors_json,
                "formula_version": score.formula_version,
            }
            if score
            else None
        ),
        "reconciliations": [_to_rec(r).model_dump(mode="json") for r in recs],
    }


@router.post("/drifts/{drift_id}/review", response_model=ReconciliationResponse)
def review_drift_endpoint(
    drift_id: uuid.UUID,
    body: DriftReviewRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_VERIFY)),
    db: Session = Depends(get_db),
) -> ReconciliationResponse:
    try:
        _d, rec = mark_drift_under_review(
            db, tenant_id=ctx.tenant_id, drift_id=drift_id, reviewer_user_id=ctx.user.id, notes=body.notes
        )
    except ReconciliationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_rec(rec)


@router.post("/drifts/{drift_id}/confirm", response_model=ReconciliationResponse)
def confirm_drift_endpoint(
    drift_id: uuid.UUID,
    body: DriftReviewRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_VERIFY)),
    db: Session = Depends(get_db),
) -> ReconciliationResponse:
    try:
        _d, rec = confirm_drift(
            db, tenant_id=ctx.tenant_id, drift_id=drift_id, reviewer_user_id=ctx.user.id, notes=body.notes
        )
    except ReconciliationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_rec(rec)


@router.post("/drifts/{drift_id}/dismiss", response_model=ReconciliationResponse)
def dismiss_drift_endpoint(
    drift_id: uuid.UUID,
    body: DriftReviewRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_VERIFY)),
    db: Session = Depends(get_db),
) -> ReconciliationResponse:
    try:
        _d, rec = dismiss_drift(
            db,
            tenant_id=ctx.tenant_id,
            drift_id=drift_id,
            reviewer_user_id=ctx.user.id,
            notes=body.notes,
            false_positive=body.false_positive,
        )
    except ReconciliationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_rec(rec)


@router.post("/drifts/{drift_id}/propose-fix", response_model=ReconciliationResponse, status_code=status.HTTP_201_CREATED)
def propose_fix_from_drift_endpoint(
    drift_id: uuid.UUID,
    body: ProposeFixFromDriftRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_WRITE)),
    db: Session = Depends(get_db),
) -> ReconciliationResponse:
    try:
        _d, rec, _chg = propose_fix_from_drift(
            db,
            tenant_id=ctx.tenant_id,
            drift_id=drift_id,
            actor_user_id=ctx.user.id,
            proposed_value=body.proposed_value,
            reason=body.reason,
        )
    except ReconciliationError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_rec(rec)


@router.get("/businesses/{business_id}/reconciliation", response_model=list[ReconciliationResponse])
def list_business_reconciliation_endpoint(
    business_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[ReconciliationResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    rows = list(
        db.scalars(
            select(ReconciliationRecord)
            .where(
                ReconciliationRecord.tenant_id == ctx.tenant_id,
                ReconciliationRecord.business_id == business_id,
            )
            .order_by(ReconciliationRecord.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [_to_rec(r) for r in rows]


@router.get("/reconciliation", response_model=list[ReconciliationResponse])
def list_tenant_reconciliation_endpoint(
    decision: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[ReconciliationResponse]:
    stmt = select(ReconciliationRecord).where(ReconciliationRecord.tenant_id == ctx.tenant_id)
    if decision:
        stmt = stmt.where(ReconciliationRecord.decision == decision)
    rows = list(
        db.scalars(stmt.order_by(ReconciliationRecord.created_at.desc()).limit(limit).offset(offset)).all()
    )
    return [_to_rec(r) for r in rows]


@router.get("/reconciliation/{reconciliation_id}", response_model=ReconciliationResponse)
def get_reconciliation_endpoint(
    reconciliation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> ReconciliationResponse:
    rec = db.scalar(
        select(ReconciliationRecord).where(
            ReconciliationRecord.tenant_id == ctx.tenant_id,
            ReconciliationRecord.id == reconciliation_id,
        )
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reconciliation record not found.")
    return _to_rec(rec)
