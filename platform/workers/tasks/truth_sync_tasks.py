"""Celery background tasks for Phase 3 Truth Sync & Drift Detection (Module B)."""

from __future__ import annotations

import uuid
from typing import Any

from celery import Task

from core.db import get_session_factory, set_tenant_rls_context
from core.logging import correlation_id_var, get_logger, job_id_var, tenant_id_var
from core.metering.models import JobRun
from core.metering.outbox import (
    create_or_get_job_run,
    mark_job_failed,
    mark_job_running,
    mark_job_succeeded,
)
from core.truth_sync.agents import MasterOrchestrator
from workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(
    bind=True,
    name="workers.tasks.truth_sync_tasks.run_business_truth_sync",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=300,
    max_retries=3,
)
def run_business_truth_sync_task(
    self: Task,
    *,
    tenant_id: str,
    business_id: str,
    idempotency_key: str,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id)
    bid = uuid.UUID(business_id)
    uid = uuid.UUID(actor_user_id) if actor_user_id else None
    tenant_id_var.set(str(tid))
    correlation_id_var.set(str(self.request.id or uuid.uuid4()))

    session = get_session_factory()()
    try:
        set_tenant_rls_context(session, tid)
        job, _ = create_or_get_job_run(
            session,
            tenant_id=tid,
            job_type="truth_sync.run_business",
            idempotency_key=idempotency_key,
            workflow_id=f"business:{bid}",
            correlation_id=correlation_id_var.get(),
        )
        job_id_var.set(str(job.id))
        if job.status == "succeeded":
            session.commit()
            return {"job_id": str(job.id), "deduplicated": True, **(job.result_summary or {})}

        mark_job_running(session, job)
        session.commit()

        set_tenant_rls_context(session, tid)
        report = MasterOrchestrator().run_business_truth_sync(
            session,
            tenant_id=tid,
            business_id=bid,
            actor_user_id=uid,
        )
        summary = report.model_dump(mode="json")
        refreshed = session.get(JobRun, job.id)
        assert refreshed is not None
        mark_job_succeeded(session, refreshed, result_summary=summary)
        session.commit()
        logger.info("Truth sync completed", extra={"event_type": "truth_sync.completed"})
        return {"job_id": str(job.id), "deduplicated": False, **summary}
    except Exception as exc:
        session.rollback()
        set_tenant_rls_context(session, tid)
        existing = session.get(JobRun, uuid.UUID(job_id_var.get())) if job_id_var.get() else None
        if existing is not None:
            mark_job_failed(session, existing, str(exc), will_retry=False)
            session.commit()
        raise
    finally:
        session.close()
