"""Phase 4 FastAPI router (/v1) for the Agent Test Lab."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from core.agent_layer.test_lab import (
    TestLabError,
    compare_test_lab_runs,
    create_test_lab_config,
    create_test_lab_run,
    execute_test_lab_run,
    generate_dynamic_test_questions,
    get_test_lab_run_detail,
    list_test_lab_configs,
    list_test_lab_runs,
)
from core.config import get_settings
from core.db import get_db
from core.entities.service import get_business
from core.identity.rbac import PermissionCode
from workers.tasks.agent_lab_tasks import run_test_lab_task

router = APIRouter(prefix="/v1", tags=["phase4-test-lab"])


class TestLabQuestionInput(BaseModel):
    id: str | None = None
    question_text: str = Field(min_length=3, max_length=1000)
    expected_fact_keys: list[str] = Field(default_factory=list)


class TestLabConfigCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    fact_categories: list[str] = Field(default_factory=list)
    questions: list[TestLabQuestionInput] = Field(min_length=1, max_length=50)
    provider: Literal["openai", "gemini", "perplexity", "mock"] = "mock"
    model_name: str | None = None
    execution_mode: Literal["live", "mock"] = "mock"
    max_questions: int = Field(default=20, ge=1, le=50)


class TestLabConfigResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    name: str
    description: str | None
    fact_categories: list[str]
    questions: list[dict[str, object]]
    provider: str
    model_name: str | None
    execution_mode: str
    max_questions: int
    created_at: datetime


class TestLabRunCreateRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=160)
    execute_async: bool = False


class TestLabRunResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    business_id: uuid.UUID
    config_id: uuid.UUID
    status: str
    provider: str
    model_name: str | None
    execution_mode: str
    total_questions: int
    completed_questions: int
    failed_questions: int
    overall_accuracy_score: float | None
    fact_coverage_score: float | None
    total_cost_minor: int | None
    cost_basis: str
    error_summary: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class TestLabResultResponse(BaseModel):
    id: uuid.UUID
    question_id: str
    question_text: str
    expected_fact_ids: list[str]
    expected_facts_snapshot: list[dict[str, object]]
    agent_response_text: str | None
    status: str
    correctness_score: float | None
    coverage_score: float | None
    matched_facts: list[dict[str, object]]
    missing_facts: list[dict[str, object]]
    contradictions: list[dict[str, object]]
    evaluation_notes: str | None
    evaluator_type: str
    provider_latency_ms: int | None
    cost_minor: int | None
    error_message: str | None


class TestLabRunDetailResponse(BaseModel):
    run: TestLabRunResponse
    results: list[TestLabResultResponse]


def _to_cfg(c: Any) -> TestLabConfigResponse:
    return TestLabConfigResponse(
        id=c.id,
        tenant_id=c.tenant_id,
        business_id=c.business_id,
        name=c.name,
        description=c.description,
        fact_categories=list(c.fact_categories or []),
        questions=list(c.questions or []),
        provider=c.provider,
        model_name=c.model_name,
        execution_mode=c.execution_mode,
        max_questions=c.max_questions,
        created_at=c.created_at,
    )


def _to_run(r: Any) -> TestLabRunResponse:
    return TestLabRunResponse(
        id=r.id,
        tenant_id=r.tenant_id,
        business_id=r.business_id,
        config_id=r.config_id,
        status=r.status,
        provider=r.provider,
        model_name=r.model_name,
        execution_mode=r.execution_mode,
        total_questions=r.total_questions,
        completed_questions=r.completed_questions,
        failed_questions=r.failed_questions,
        overall_accuracy_score=r.overall_accuracy_score,
        fact_coverage_score=r.fact_coverage_score,
        total_cost_minor=r.total_cost_minor,
        cost_basis=r.cost_basis,
        error_summary=r.error_summary,
        started_at=r.started_at,
        completed_at=r.completed_at,
        created_at=r.created_at,
    )


@router.post("/businesses/{business_id}/test-lab/generate-questions")
def generate_test_lab_questions_endpoint(
    business_id: uuid.UUID,
    max_questions: int = Query(default=10, ge=1, le=20),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return generate_dynamic_test_questions(
        db,
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        max_questions=max_questions,
    )


@router.get("/businesses/{business_id}/test-lab/configs", response_model=list[TestLabConfigResponse])
def list_test_lab_configs_endpoint(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[TestLabConfigResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return [_to_cfg(c) for c in list_test_lab_configs(db, tenant_id=ctx.tenant_id, business_id=business_id)]


@router.post(
    "/businesses/{business_id}/test-lab/configs",
    response_model=TestLabConfigResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_test_lab_config_endpoint(
    business_id: uuid.UUID,
    body: TestLabConfigCreateRequest,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> TestLabConfigResponse:
    try:
        cfg = create_test_lab_config(
            db,
            tenant_id=ctx.tenant_id,
            business_id=business_id,
            actor_user_id=ctx.user.id,
            name=body.name,
            description=body.description,
            fact_categories=body.fact_categories,
            questions=[q.model_dump() for q in body.questions],
            provider=body.provider,
            model_name=body.model_name,
            execution_mode=body.execution_mode,
            max_questions=body.max_questions,
        )
    except TestLabError as exc:
        code = status.HTTP_404_NOT_FOUND if "not found" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    db.commit()
    return _to_cfg(cfg)


@router.post(
    "/test-lab/configs/{config_id}/runs",
    response_model=TestLabRunResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_test_lab_run_endpoint(
    config_id: uuid.UUID,
    body: TestLabRunCreateRequest | None = None,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_WRITE)),
    db: Session = Depends(get_db),
) -> TestLabRunResponse:
    idem = (body.idempotency_key if body and body.idempotency_key else None) or f"tl-{uuid.uuid4()}"
    try:
        run, created = create_test_lab_run(
            db,
            tenant_id=ctx.tenant_id,
            config_id=config_id,
            actor_user_id=ctx.user.id,
            idempotency_key=idem,
        )
    except TestLabError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if created:
        if body and body.execute_async:
            db.commit()
            run_test_lab_task.delay(
                tenant_id=str(ctx.tenant_id), run_id=str(run.id), idempotency_key=idem
            )
            return _to_run(run)
        run = execute_test_lab_run(
            db, tenant_id=ctx.tenant_id, run_id=run.id, settings=get_settings()
        )
    db.commit()
    return _to_run(run)


@router.get("/businesses/{business_id}/test-lab/runs", response_model=list[TestLabRunResponse])
def list_test_lab_runs_endpoint(
    business_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> list[TestLabRunResponse]:
    if get_business(db, tenant_id=ctx.tenant_id, business_id=business_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found.")
    return [_to_run(r) for r in list_test_lab_runs(db, tenant_id=ctx.tenant_id, business_id=business_id)]


@router.get("/test-lab/runs/compare")
def compare_test_lab_runs_endpoint(
    run_a: uuid.UUID = Query(...),
    run_b: uuid.UUID = Query(...),
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return compare_test_lab_runs(db, tenant_id=ctx.tenant_id, run_a_id=run_a, run_b_id=run_b)
    except TestLabError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/test-lab/runs/{run_id}", response_model=TestLabRunDetailResponse)
def get_test_lab_run_detail_endpoint(
    run_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.FACT_READ)),
    db: Session = Depends(get_db),
) -> TestLabRunDetailResponse:
    det = get_test_lab_run_detail(db, tenant_id=ctx.tenant_id, run_id=run_id)
    if det is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test Lab run not found.")
    run, results = det
    return TestLabRunDetailResponse(
        run=_to_run(run),
        results=[
            TestLabResultResponse(
                id=r.id,
                question_id=r.question_id,
                question_text=r.question_text,
                expected_fact_ids=list(r.expected_fact_ids or []),
                expected_facts_snapshot=list(r.expected_facts_snapshot or []),
                agent_response_text=r.agent_response_text,
                status=r.status,
                correctness_score=r.correctness_score,
                coverage_score=r.coverage_score,
                matched_facts=list(r.matched_facts or []),
                missing_facts=list(r.missing_facts or []),
                contradictions=list(r.contradictions or []),
                evaluation_notes=r.evaluation_notes,
                evaluator_type=r.evaluator_type,
                provider_latency_ms=r.provider_latency_ms,
                cost_minor=r.cost_minor,
                error_message=r.error_message,
            )
            for r in results
        ],
    )
