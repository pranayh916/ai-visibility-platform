"""Tenant-scoped background job_run status endpoint."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import TenantContext, require_permission
from api.schemas import JobRunResponse
from core.db import get_db
from core.identity.rbac import PermissionCode
from core.metering.models import JobRun

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobRunResponse)
def get_job_status(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(PermissionCode.JOB_READ)),
    db: Session = Depends(get_db),
) -> JobRunResponse:
    job = db.scalar(
        select(JobRun).where(JobRun.tenant_id == ctx.tenant_id, JobRun.id == job_id)
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job run not found.")
    return JobRunResponse(
        id=job.id,
        tenant_id=job.tenant_id,
        workflow_id=job.workflow_id,
        job_type=job.job_type,
        status=job.status,
        retry_count=job.retry_count,
        started_at=job.started_at,
        completed_at=job.completed_at,
        error_details=job.error_details,
        correlation_id=job.correlation_id,
        result_summary=job.result_summary,
        created_at=job.created_at,
    )
