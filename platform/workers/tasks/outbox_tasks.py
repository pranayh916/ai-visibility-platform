"""Thin Celery tasks wrapping core outbox & job_run services (P0-06)."""

from __future__ import annotations

import uuid
from typing import Any

from celery import Task
from sqlalchemy import select

from core.db import get_session_factory, set_tenant_rls_context
from core.logging import correlation_id_var, get_logger, job_id_var, tenant_id_var, workflow_id_var
from core.metering.models import JobRun, OutboxEvent
from core.metering.outbox import (
    create_or_get_job_run,
    mark_job_failed,
    mark_job_running,
    mark_job_succeeded,
    mark_outbox_failed,
    mark_outbox_published,
)
from workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(
    bind=True,
    name="workers.tasks.execute_tenant_job",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def execute_tenant_job(
    self: Task,
    *,
    tenant_id: str,
    job_type: str,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
    workflow_id: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Idempotent tenant-scoped background job runner with job_run lifecycle tracking."""
    tid = uuid.UUID(tenant_id)
    tenant_id_var.set(str(tid))
    workflow_id_var.set(workflow_id)
    correlation_id_var.set(correlation_id or str(self.request.id or uuid.uuid4()))

    session = get_session_factory()()
    try:
        set_tenant_rls_context(session, tid)
        job, _created = create_or_get_job_run(
            session,
            tenant_id=tid,
            job_type=job_type,
            idempotency_key=idempotency_key,
            workflow_id=workflow_id,
            correlation_id=correlation_id_var.get(),
        )
        job_id_var.set(str(job.id))

        # Prevent duplicate side effects if job already completed
        if job.status == "succeeded":
            session.commit()
            return {
                "job_id": str(job.id),
                "status": "succeeded",
                "deduplicated": True,
                "result": job.result_summary or {},
            }

        mark_job_running(session, job)
        session.commit()

        # Execute registered job behavior (Phase 0 supports ping/echo and outbox publish)
        result: dict[str, Any] = {
            "job_type": job_type,
            "processed_payload_keys": sorted((payload or {}).keys()),
        }
        if payload and payload.get("simulate_error"):
            raise RuntimeError(str(payload["simulate_error"]))

        set_tenant_rls_context(session, tid)
        refreshed_job = session.get(JobRun, job.id)
        assert refreshed_job is not None
        mark_job_succeeded(session, refreshed_job, result_summary=result)
        session.commit()
        logger.info("Background job succeeded", extra={"event_type": "job.succeeded"})
        return {
            "job_id": str(job.id),
            "status": "succeeded",
            "deduplicated": False,
            "result": result,
        }
    except Exception as exc:
        session.rollback()
        set_tenant_rls_context(session, tid)
        existing = session.scalar(
            select(JobRun).where(
                JobRun.tenant_id == tid,
                JobRun.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            mark_job_failed(session, existing, str(exc), will_retry=False)
            session.commit()
        logger.error("Background job failed", extra={"event_type": "job.failed"})
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="workers.tasks.publish_pending_outbox")
def publish_pending_outbox(self: Task, *, tenant_id: str, limit: int = 50) -> dict[str, int]:
    """Publish pending outbox events for a single tenant (respecting tenant boundaries)."""
    tid = uuid.UUID(tenant_id)
    tenant_id_var.set(str(tid))
    session = get_session_factory()()
    published = 0
    failed = 0
    try:
        set_tenant_rls_context(session, tid)
        events = list(
            session.scalars(
                select(OutboxEvent)
                .where(OutboxEvent.tenant_id == tid, OutboxEvent.status == "pending")
                .order_by(OutboxEvent.created_at.asc())
                .limit(limit)
            ).all()
        )
        for event in events:
            try:
                execute_tenant_job.apply(
                    kwargs={
                        "tenant_id": str(tid),
                        "job_type": event.event_type,
                        "idempotency_key": event.idempotency_key,
                        "payload": event.payload,
                    }
                )
                mark_outbox_published(session, event)
                published += 1
            except Exception as exc:
                mark_outbox_failed(session, event, str(exc))
                failed += 1
        session.commit()
        return {"published": published, "failed": failed}
    finally:
        session.close()
