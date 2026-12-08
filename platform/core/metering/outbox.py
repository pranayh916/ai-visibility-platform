"""Transactional outbox and job_run lifecycle service (P0-06)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.logging import correlation_id_var, get_logger
from core.metering.models import JobRun, OutboxEvent

logger = get_logger(__name__)


def enqueue_outbox_event(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    event_type: str,
    idempotency_key: str,
    payload: dict[str, Any],
) -> tuple[OutboxEvent, bool]:
    """Insert an outbox event idempotently. Returns (event, created)."""
    set_tenant_rls_context(db, tenant_id)
    existing = db.scalar(
        select(OutboxEvent).where(
            OutboxEvent.tenant_id == tenant_id,
            OutboxEvent.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return existing, False

    event = OutboxEvent(
        tenant_id=tenant_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        payload=payload,
        status="pending",
    )
    db.add(event)
    db.flush()
    return event, True


def mark_outbox_published(db: Session, event: OutboxEvent) -> OutboxEvent:
    set_tenant_rls_context(db, event.tenant_id)
    event.status = "published"
    event.published_at = datetime.now(UTC)
    event.last_error = None
    db.flush()
    return event


def mark_outbox_failed(db: Session, event: OutboxEvent, error: str) -> OutboxEvent:
    set_tenant_rls_context(db, event.tenant_id)
    event.retry_count += 1
    event.status = "failed"
    event.last_error = error[:2000]
    db.flush()
    return event


def create_or_get_job_run(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    job_type: str,
    idempotency_key: str,
    workflow_id: str | None = None,
    correlation_id: str | None = None,
) -> tuple[JobRun, bool]:
    """Create a job_run record idempotently. Returns (job_run, created)."""
    set_tenant_rls_context(db, tenant_id)
    existing = db.scalar(
        select(JobRun).where(
            JobRun.tenant_id == tenant_id,
            JobRun.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return existing, False

    job = JobRun(
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        job_type=job_type,
        idempotency_key=idempotency_key,
        status="queued",
        correlation_id=correlation_id or correlation_id_var.get(),
    )
    db.add(job)
    db.flush()
    return job, True


def mark_job_running(db: Session, job: JobRun) -> JobRun:
    set_tenant_rls_context(db, job.tenant_id)
    job.status = "running"
    if job.started_at is None:
        job.started_at = datetime.now(UTC)
    db.flush()
    return job


def mark_job_succeeded(
    db: Session, job: JobRun, result_summary: dict[str, Any] | None = None
) -> JobRun:
    set_tenant_rls_context(db, job.tenant_id)
    job.status = "succeeded"
    job.completed_at = datetime.now(UTC)
    job.result_summary = result_summary or {}
    job.error_details = None
    db.flush()
    return job


def mark_job_failed(db: Session, job: JobRun, error: str, *, will_retry: bool = False) -> JobRun:
    set_tenant_rls_context(db, job.tenant_id)
    job.retry_count += 1
    job.status = "retrying" if will_retry else "failed"
    job.error_details = error[:4000]
    if not will_retry:
        job.completed_at = datetime.now(UTC)
    db.flush()
    return job
