"""Celery background tasks for Phase 4 Test Lab execution."""

from __future__ import annotations

import uuid
from typing import Any

from celery import Task

from core.agent_layer.test_lab import execute_test_lab_run
from core.config import get_settings
from core.db import get_session_factory, set_tenant_rls_context
from core.logging import correlation_id_var, get_logger, job_id_var, tenant_id_var, workflow_id_var
from core.metering.models import JobRun
from core.metering.outbox import (
    create_or_get_job_run,
    mark_job_failed,
    mark_job_running,
    mark_job_succeeded,
)
from workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(
    bind=True,
    name="workers.tasks.agent_lab_tasks.run_test_lab",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=300,
    max_retries=3,
)
def run_test_lab_task(
    self: Task,
    *,
    tenant_id: str,
    run_id: str,
    idempotency_key: str,
) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id)
    rid = uuid.UUID(run_id)
    tenant_id_var.set(str(tid))
    workflow_id_var.set(f"test_lab:{rid}")
    correlation_id_var.set(str(self.request.id or uuid.uuid4()))

    settings = get_settings()
    session = get_session_factory()()
    try:
        set_tenant_rls_context(session, tid)
        job, _ = create_or_get_job_run(
            session,
            tenant_id=tid,
            job_type="test_lab.execute_run",
            idempotency_key=idempotency_key,
            workflow_id=f"test_lab:{rid}",
            correlation_id=correlation_id_var.get(),
        )
        job_id_var.set(str(job.id))
        if job.status == "succeeded":
            session.commit()
            return {"job_id": str(job.id), "deduplicated": True, **(job.result_summary or {})}

        mark_job_running(session, job)
        session.commit()

        set_tenant_rls_context(session, tid)
        run = execute_test_lab_run(session, tenant_id=tid, run_id=rid, settings=settings)
        summary = {
            "run_id": str(run.id),
            "status": run.status,
            "completed_questions": run.completed_questions,
            "failed_questions": run.failed_questions,
            "overall_accuracy_score": run.overall_accuracy_score,
            "fact_coverage_score": run.fact_coverage_score,
        }
        refreshed = session.get(JobRun, job.id)
        assert refreshed is not None
        mark_job_succeeded(session, refreshed, result_summary=summary)
        session.commit()
        logger.info("Test Lab run completed", extra={"event_type": "test_lab.completed"})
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
