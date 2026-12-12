"""Phase 1 Milestone B API router (/v1) for Prompt Panels (P1-04) and Probe Scheduler (P1-05)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.audits.models import AiObservation, AuditRun, ProbeSchedule, PromptPanel
from core.audits.panels import (
    FrozenPanelError,
    PanelError,
    PanelGenerationError,
    create_new_panel_version,
    create_prompt_panel_for_business,
    freeze_panel,
    get_panel_with_items,
    reject_panel,
    update_panel_item,
)
from core.audits.scheduler import (
    SchedulerError,
    compute_next_run_at,
    create_audit_run,
    create_probe_schedule,
    execute_audit_run,
    validate_providers,
    validate_timezone_name,
)
from core.config import Settings, get_settings
from core.db import get_db
from core.entities.models import Business
from core.identity.rbac import PermissionCode
from core.identity.service import record_audit_event

router = APIRouter(prefix="/v1", tags=["phase1-audits"])


# --- Schemas ---


class CreatePromptPanelRequest(BaseModel):
    reporting_period: str = Field(default="2026-12", min_length=4, max_length=32)
    panel_name: str | None = Field(default=None, max_length=255)


class PromptPanelItemResponse(BaseModel):
    id: uuid.UUID
    position: int
    prompt_code: str
    prompt_text: str
    prompt_type: str
    journey_stage: str
    intent: str
    location_context: str
    tags: list[str]
    prompt_version: str
    is_edited: bool


class PromptPanelResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    panel_name: str
    reporting_period: str
    panel_version: int
    status: str
    trade_category: str
    template_version: str
    generation_metadata: dict[str, Any]
    parent_panel_id: uuid.UUID | None
    frozen_at: datetime | None
    created_at: datetime
    items: list[PromptPanelItemResponse] = Field(default_factory=list)


class UpdatePromptItemRequest(BaseModel):
    prompt_text: str | None = Field(default=None, min_length=10, max_length=2000)
    prompt_type: Literal["question", "commercial", "problem", "long_tail"] | None = None
    journey_stage: Literal["awareness", "consideration", "decision", "retention"] | None = None
    intent: str | None = Field(default=None, max_length=64)
    tags: list[str] | None = None


class CreateAuditRequest(BaseModel):
    business_id: uuid.UUID
    panel_id: uuid.UUID
    providers: list[str] = Field(default_factory=lambda: ["gemini", "openai", "perplexity"])
    repeated_runs: int = Field(default=1, ge=1, le=10)
    execution_mode: Literal["live", "mock"] = "live"
    budget_limit_minor: int | None = Field(default=None, ge=0)
    run_async: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class AiObservationResponse(BaseModel):
    id: uuid.UUID
    panel_item_id: uuid.UUID | None
    panel_version: int
    prompt_version: str
    prompt_text: str
    run_index: int
    surface: str
    provider: str
    model: str
    status: str
    answer_text: str | None
    citations: list[dict[str, str | None]]
    latency_ms: int | None
    cost_minor: int | None
    cost_basis: str
    evidence_record_id: uuid.UUID | None
    error_message: str | None
    observed_at: datetime


class AuditRunResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    panel_id: uuid.UUID
    schedule_id: uuid.UUID | None
    panel_version: int
    execution_mode: str
    providers: list[str]
    repeated_runs: int
    budget_limit_minor: int | None
    spent_minor: int
    status: str
    total_probes: int
    completed_probes: int
    failed_probes: int
    skipped_probes: int
    config_snapshot: dict[str, Any]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    observations: list[AiObservationResponse] = Field(default_factory=list)


class CreateProbeScheduleRequest(BaseModel):
    business_id: uuid.UUID
    panel_id: uuid.UUID
    name: str = Field(min_length=2, max_length=255)
    providers: list[str] = Field(default_factory=lambda: ["gemini"])
    frequency: Literal["once", "daily", "weekly", "interval_hours"] = "daily"
    interval_hours: int | None = Field(default=None, ge=1, le=720)
    repeated_runs: int = Field(default=1, ge=1, le=10)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    execution_mode: Literal["live", "mock"] = "live"
    monthly_budget_minor: int | None = Field(default=None, ge=0)
    enabled: bool = True


class UpdateProbeScheduleRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    providers: list[str] | None = None
    frequency: Literal["once", "daily", "weekly", "interval_hours"] | None = None
    interval_hours: int | None = Field(default=None, ge=1, le=720)
    repeated_runs: int | None = Field(default=None, ge=1, le=10)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    execution_mode: Literal["live", "mock"] | None = None
    monthly_budget_minor: int | None = Field(default=None, ge=0)
    enabled: bool | None = None


class ProbeScheduleResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    panel_id: uuid.UUID
    name: str
    providers: list[str]
    frequency: str
    interval_hours: int | None
    repeated_runs: int
    timezone: str
    execution_mode: str
    monthly_budget_minor: int | None
    enabled: bool
    status: str
    next_run_at: datetime | None
    last_run_at: datetime | None
    active_lock_run_id: uuid.UUID | None
    created_at: datetime


def _require_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> Business:
    biz = db.scalar(
        select(Business).where(Business.tenant_id == tenant_id, Business.id == business_id)
    )
    if biz is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return biz


def _to_panel_response(panel: PromptPanel, items: list[Any]) -> PromptPanelResponse:
    return PromptPanelResponse(
        id=panel.id,
        tenant_id=panel.tenant_id,
        business_id=panel.business_id,
        panel_name=panel.panel_name,
        reporting_period=panel.reporting_period,
        panel_version=panel.panel_version,
        status=panel.status,
        trade_category=panel.trade_category,
        template_version=panel.template_version,
        generation_metadata=dict(panel.generation_metadata),
        parent_panel_id=panel.parent_panel_id,
        frozen_at=panel.frozen_at,
        created_at=panel.created_at,
        items=[
            PromptPanelItemResponse(
                id=i.id,
                position=i.position,
                prompt_code=i.prompt_code,
                prompt_text=i.prompt_text,
                prompt_type=i.prompt_type,
                journey_stage=i.journey_stage,
                intent=i.intent,
                location_context=i.location_context,
                tags=list(i.tags),
                prompt_version=i.prompt_version,
                is_edited=i.is_edited,
            )
            for i in items
        ],
    )


def _to_audit_response(
    audit: AuditRun, observations: list[AiObservation] | None = None
) -> AuditRunResponse:
    return AuditRunResponse(
        id=audit.id,
        tenant_id=audit.tenant_id,
        business_id=audit.business_id,
        panel_id=audit.panel_id,
        schedule_id=audit.schedule_id,
        panel_version=audit.panel_version,
        execution_mode=audit.execution_mode,
        providers=list(audit.providers),
        repeated_runs=audit.repeated_runs,
        budget_limit_minor=audit.budget_limit_minor,
        spent_minor=audit.spent_minor,
        status=audit.status,
        total_probes=audit.total_probes,
        completed_probes=audit.completed_probes,
        failed_probes=audit.failed_probes,
        skipped_probes=audit.skipped_probes,
        config_snapshot=dict(audit.config_snapshot),
        started_at=audit.started_at,
        completed_at=audit.completed_at,
        created_at=audit.created_at,
        observations=[
            AiObservationResponse(
                id=o.id,
                panel_item_id=o.panel_item_id,
                panel_version=o.panel_version,
                prompt_version=o.prompt_version,
                prompt_text=o.prompt_text,
                run_index=o.run_index,
                surface=o.surface,
                provider=o.provider,
                model=o.model,
                status=o.status,
                answer_text=o.answer_text,
                citations=list(o.citations),
                latency_ms=o.latency_ms,
                cost_minor=o.cost_minor,
                cost_basis=o.cost_basis,
                evidence_record_id=o.evidence_record_id,
                error_message=o.error_message,
                observed_at=o.observed_at,
            )
            for o in (observations or [])
        ],
    )


def _to_schedule_response(s: ProbeSchedule) -> ProbeScheduleResponse:
    return ProbeScheduleResponse(
        id=s.id,
        tenant_id=s.tenant_id,
        business_id=s.business_id,
        panel_id=s.panel_id,
        name=s.name,
        providers=list(s.providers),
        frequency=s.frequency,
        interval_hours=s.interval_hours,
        repeated_runs=s.repeated_runs,
        timezone=s.timezone,
        execution_mode=s.execution_mode,
        monthly_budget_minor=s.monthly_budget_minor,
        enabled=s.enabled,
        status=s.status,
        next_run_at=s.next_run_at,
        last_run_at=s.last_run_at,
        active_lock_run_id=s.active_lock_run_id,
        created_at=s.created_at,
    )


# --- P1-04: Prompt Panel Builder ---


@router.post(
    "/businesses/{business_id}/prompt-panels",
    response_model=PromptPanelResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_business_prompt_panel(
    business_id: uuid.UUID,
    body: CreatePromptPanelRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PromptPanelResponse:
    biz = _require_business(db, ctx.tenant_id, business_id)
    try:
        panel = create_prompt_panel_for_business(
            db,
            tenant_id=ctx.tenant_id,
            business=biz,
            actor_user_id=ctx.user.id,
            reporting_period=body.reporting_period,
            panel_name=body.panel_name,
            settings=settings,
        )
    except PanelGenerationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_user_id=ctx.user.id,
        event_type="prompt_panel.created",
        resource_type="prompt_panel",
        resource_id=str(panel.id),
    )
    _, items = get_panel_with_items(db, tenant_id=ctx.tenant_id, panel_id=panel.id)
    db.commit()
    return _to_panel_response(panel, items)


@router.get("/businesses/{business_id}/prompt-panels", response_model=list[PromptPanelResponse])
def list_business_prompt_panels(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_READ)),
    db: Session = Depends(get_db),
) -> list[PromptPanelResponse]:
    _require_business(db, ctx.tenant_id, business_id)
    panels = list(
        db.scalars(
            select(PromptPanel)
            .where(PromptPanel.tenant_id == ctx.tenant_id, PromptPanel.business_id == business_id)
            .order_by(PromptPanel.reporting_period.desc(), PromptPanel.panel_version.desc())
        ).all()
    )
    out: list[PromptPanelResponse] = []
    for p in panels:
        _, items = get_panel_with_items(db, tenant_id=ctx.tenant_id, panel_id=p.id)
        out.append(_to_panel_response(p, items))
    return out


@router.get("/prompt-panels/{panel_id}", response_model=PromptPanelResponse)
def get_prompt_panel(
    panel_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_READ)),
    db: Session = Depends(get_db),
) -> PromptPanelResponse:
    try:
        panel, items = get_panel_with_items(db, tenant_id=ctx.tenant_id, panel_id=panel_id)
    except PanelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_panel_response(panel, items)


@router.patch("/prompt-panels/{panel_id}/items/{item_id}", response_model=PromptPanelItemResponse)
def edit_prompt_panel_item(
    panel_id: uuid.UUID,
    item_id: uuid.UUID,
    body: UpdatePromptItemRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_WRITE)),
    db: Session = Depends(get_db),
) -> PromptPanelItemResponse:
    try:
        item = update_panel_item(
            db,
            tenant_id=ctx.tenant_id,
            panel_id=panel_id,
            item_id=item_id,
            prompt_text=body.prompt_text,
            prompt_type=body.prompt_type,
            journey_stage=body.journey_stage,
            intent=body.intent,
            tags=body.tags,
        )
        db.commit()
    except FrozenPanelError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PanelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return PromptPanelItemResponse(
        id=item.id,
        position=item.position,
        prompt_code=item.prompt_code,
        prompt_text=item.prompt_text,
        prompt_type=item.prompt_type,
        journey_stage=item.journey_stage,
        intent=item.intent,
        location_context=item.location_context,
        tags=list(item.tags),
        prompt_version=item.prompt_version,
        is_edited=item.is_edited,
    )


@router.post("/prompt-panels/{panel_id}/freeze", response_model=PromptPanelResponse)
def freeze_prompt_panel_endpoint(
    panel_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_WRITE)),
    db: Session = Depends(get_db),
) -> PromptPanelResponse:
    try:
        panel = freeze_panel(
            db, tenant_id=ctx.tenant_id, panel_id=panel_id, actor_user_id=ctx.user.id
        )
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="prompt_panel.frozen",
            resource_type="prompt_panel",
            resource_id=str(panel.id),
        )
        _, items = get_panel_with_items(db, tenant_id=ctx.tenant_id, panel_id=panel.id)
        db.commit()
        return _to_panel_response(panel, items)
    except FrozenPanelError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PanelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/prompt-panels/{panel_id}/new-version",
    response_model=PromptPanelResponse,
    status_code=status.HTTP_201_CREATED,
)
def new_prompt_panel_version_endpoint(
    panel_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PromptPanelResponse:
    try:
        new_panel = create_new_panel_version(
            db,
            tenant_id=ctx.tenant_id,
            panel_id=panel_id,
            actor_user_id=ctx.user.id,
            settings=settings,
        )
        _, items = get_panel_with_items(db, tenant_id=ctx.tenant_id, panel_id=new_panel.id)
        db.commit()
        return _to_panel_response(new_panel, items)
    except PanelGenerationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except PanelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/prompt-panels/{panel_id}/reject", response_model=PromptPanelResponse)
def reject_prompt_panel_endpoint(
    panel_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.BUSINESS_WRITE)),
    db: Session = Depends(get_db),
) -> PromptPanelResponse:
    try:
        panel = reject_panel(db, tenant_id=ctx.tenant_id, panel_id=panel_id)
        _, items = get_panel_with_items(db, tenant_id=ctx.tenant_id, panel_id=panel.id)
        db.commit()
        return _to_panel_response(panel, items)
    except FrozenPanelError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PanelError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# --- P1-05: Audits & Probe Scheduler ---


@router.post("/audits", response_model=AuditRunResponse, status_code=status.HTTP_201_CREATED)
def launch_audit_endpoint(
    body: CreateAuditRequest,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuditRunResponse:
    _require_business(db, ctx.tenant_id, body.business_id)
    idem = (idempotency_key_header or body.idempotency_key or str(uuid.uuid4())).strip()
    try:
        audit, created = create_audit_run(
            db,
            tenant_id=ctx.tenant_id,
            business_id=body.business_id,
            panel_id=body.panel_id,
            providers=body.providers,
            repeated_runs=body.repeated_runs,
            execution_mode=body.execution_mode,
            budget_limit_minor=body.budget_limit_minor,
            idempotency_key=idem,
        )
        if created and not body.run_async:
            execute_audit_run(db, audit=audit, settings=settings)
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_user_id=ctx.user.id,
            event_type="audit.launched",
            resource_type="audit_run",
            resource_id=str(audit.id),
        )
        db.commit()
    except (PanelError, SchedulerError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if created and body.run_async:
        from workers.tasks.probe_tasks import run_audit_orchestrator

        run_audit_orchestrator.delay(
            tenant_id=str(ctx.tenant_id),
            audit_id=str(audit.id),
            idempotency_key=idem,
        )

    obs = list(
        db.scalars(
            select(AiObservation).where(
                AiObservation.tenant_id == ctx.tenant_id, AiObservation.audit_run_id == audit.id
            )
        ).all()
    )
    return _to_audit_response(audit, obs)


@router.get("/audits/{audit_id}", response_model=AuditRunResponse)
def get_audit_endpoint(
    audit_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_READ)),
    db: Session = Depends(get_db),
) -> AuditRunResponse:
    audit = db.scalar(
        select(AuditRun).where(AuditRun.tenant_id == ctx.tenant_id, AuditRun.id == audit_id)
    )
    if audit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit run not found.")
    obs = list(
        db.scalars(
            select(AiObservation)
            .where(AiObservation.tenant_id == ctx.tenant_id, AiObservation.audit_run_id == audit.id)
            .order_by(AiObservation.run_index.asc(), AiObservation.provider.asc())
        ).all()
    )
    return _to_audit_response(audit, obs)


@router.get("/businesses/{business_id}/audits", response_model=list[AuditRunResponse])
def list_business_audits_endpoint(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_READ)),
    db: Session = Depends(get_db),
) -> list[AuditRunResponse]:
    _require_business(db, ctx.tenant_id, business_id)
    audits = list(
        db.scalars(
            select(AuditRun)
            .where(AuditRun.tenant_id == ctx.tenant_id, AuditRun.business_id == business_id)
            .order_by(AuditRun.created_at.desc())
        ).all()
    )
    return [_to_audit_response(a) for a in audits]


@router.post(
    "/probe-schedules",
    response_model=ProbeScheduleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_probe_schedule_endpoint(
    body: CreateProbeScheduleRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> ProbeScheduleResponse:
    _require_business(db, ctx.tenant_id, body.business_id)
    try:
        sched = create_probe_schedule(
            db,
            tenant_id=ctx.tenant_id,
            business_id=body.business_id,
            panel_id=body.panel_id,
            name=body.name,
            providers=body.providers,
            frequency=body.frequency,
            interval_hours=body.interval_hours,
            repeated_runs=body.repeated_runs,
            timezone_name=body.timezone,
            execution_mode=body.execution_mode,
            monthly_budget_minor=body.monthly_budget_minor,
            enabled=body.enabled,
            actor_user_id=ctx.user.id,
        )
        db.commit()
        return _to_schedule_response(sched)
    except (PanelError, SchedulerError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/probe-schedules", response_model=list[ProbeScheduleResponse])
def list_probe_schedules_endpoint(
    business_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_READ)),
    db: Session = Depends(get_db),
) -> list[ProbeScheduleResponse]:
    stmt = select(ProbeSchedule).where(ProbeSchedule.tenant_id == ctx.tenant_id)
    if business_id is not None:
        stmt = stmt.where(ProbeSchedule.business_id == business_id)
    rows = list(db.scalars(stmt.order_by(ProbeSchedule.created_at.desc())).all())
    return [_to_schedule_response(s) for s in rows]


@router.patch("/probe-schedules/{schedule_id}", response_model=ProbeScheduleResponse)
def update_probe_schedule_endpoint(
    schedule_id: uuid.UUID,
    body: UpdateProbeScheduleRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> ProbeScheduleResponse:
    sched = db.scalar(
        select(ProbeSchedule).where(
            ProbeSchedule.tenant_id == ctx.tenant_id, ProbeSchedule.id == schedule_id
        )
    )
    if sched is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Probe schedule not found.")
    if sched.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cancelled schedule cannot be modified."
        )
    try:
        if body.name is not None:
            sched.name = body.name.strip()
        if body.providers is not None:
            sched.providers = validate_providers(body.providers)
        if body.frequency is not None:
            sched.frequency = body.frequency
        if body.interval_hours is not None:
            sched.interval_hours = body.interval_hours
        if body.repeated_runs is not None:
            sched.repeated_runs = body.repeated_runs
        if body.timezone is not None:
            validate_timezone_name(body.timezone)
            sched.timezone = body.timezone
        if body.execution_mode is not None:
            sched.execution_mode = body.execution_mode
        if body.monthly_budget_minor is not None:
            sched.monthly_budget_minor = body.monthly_budget_minor
        if body.enabled is not None:
            sched.enabled = body.enabled
            sched.status = "active" if body.enabled else "paused"
        sched.next_run_at = (
            compute_next_run_at(
                frequency=sched.frequency,
                interval_hours=sched.interval_hours,
                timezone_name=sched.timezone,
            )
            if sched.enabled
            else None
        )
        db.commit()
        return _to_schedule_response(sched)
    except SchedulerError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/probe-schedules/{schedule_id}", response_model=ProbeScheduleResponse)
def cancel_probe_schedule_endpoint(
    schedule_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> ProbeScheduleResponse:
    sched = db.scalar(
        select(ProbeSchedule).where(
            ProbeSchedule.tenant_id == ctx.tenant_id, ProbeSchedule.id == schedule_id
        )
    )
    if sched is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Probe schedule not found.")
    sched.enabled = False
    sched.status = "cancelled"
    sched.next_run_at = None
    db.commit()
    return _to_schedule_response(sched)


@router.post("/probe-schedules/{schedule_id}/run-now", response_model=AuditRunResponse)
def run_schedule_now_endpoint(
    schedule_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuditRunResponse:
    sched = db.scalar(
        select(ProbeSchedule).where(
            ProbeSchedule.tenant_id == ctx.tenant_id, ProbeSchedule.id == schedule_id
        )
    )
    if sched is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Probe schedule not found.")
    if sched.status == "cancelled":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Schedule is cancelled.")
    if sched.active_lock_run_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A probe run for this schedule is already active.",
        )

    idem = f"manual-{sched.id}-{uuid.uuid4()}"
    audit, _ = create_audit_run(
        db,
        tenant_id=ctx.tenant_id,
        business_id=sched.business_id,
        panel_id=sched.panel_id,
        providers=list(sched.providers),
        repeated_runs=sched.repeated_runs,
        execution_mode=sched.execution_mode,
        budget_limit_minor=sched.monthly_budget_minor,
        idempotency_key=idem,
        schedule_id=sched.id,
    )
    sched.active_lock_run_id = audit.id
    execute_audit_run(db, audit=audit, settings=settings)
    db.commit()
    return _to_audit_response(audit)
