"""Celery background tasks for Phase 3 Truth Sync & Drift Detection (Module B)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from celery import Task
from celery.schedules import crontab
from sqlalchemy import select

from core.db import get_session_factory, set_tenant_rls_context
from core.identity.models import Tenant
from core.logging import correlation_id_var, get_logger, job_id_var, tenant_id_var
from core.metering.models import JobRun
from core.metering.outbox import (
    create_or_get_job_run,
    mark_job_failed,
    mark_job_running,
    mark_job_succeeded,
)
from core.truth_sync.agents import MasterOrchestrator
from core.truth_sync.models import MonitoringSchedule
from workers.celery_app import celery_app

logger = get_logger(__name__)

celery_app.conf.beat_schedule = {
    **(celery_app.conf.beat_schedule or {}),
    "dispatch-due-truth-monitoring": {
        "task": "workers.tasks.truth_sync_tasks.dispatch_due_truth_monitoring",
        "schedule": crontab(minute="*/15"),
    },
}


@celery_app.task(bind=True, name="workers.tasks.truth_sync_tasks.dispatch_due_truth_monitoring")
def dispatch_due_truth_monitoring(self: Task) -> dict[str, int]:
    """Dispatch due MonitoringSchedules to workers while preventing duplicate concurrent runs."""
    now = datetime.now(UTC)
    session = get_session_factory()()
    dispatched = 0
    try:
        tenant_ids = list(session.scalars(select(Tenant.id).where(Tenant.status == "active")).all())
        for tid in tenant_ids:
            set_tenant_rls_context(session, tid)
            due_schedules = list(
                session.scalars(
                    select(MonitoringSchedule).where(
                        MonitoringSchedule.tenant_id == tid,
                        MonitoringSchedule.is_active.is_(True),
                        MonitoringSchedule.next_run_at.is_not(None),
                        MonitoringSchedule.next_run_at <= now,
                    )
                ).all()
            )
            for sched in due_schedules:
                workflow_id = f"business:{sched.business_id}"
                in_flight = session.scalar(
                    select(JobRun.id)
                    .where(
                        JobRun.tenant_id == tid,
                        JobRun.job_type == "truth_sync.run_business",
                        JobRun.workflow_id == workflow_id,
                        JobRun.status.in_(("queued", "running")),
                    )
                    .limit(1)
                )
                if in_flight is not None:
                    continue

                due_ts = sched.next_run_at.isoformat() if sched.next_run_at else now.isoformat()
                idem = f"truth-sync:{sched.id}:{due_ts}"
                sched.next_run_at = now + timedelta(hours=max(1, sched.default_frequency_hours))
                sched.updated_at = now
                session.commit()

                run_business_truth_sync_task.delay(
                    tenant_id=str(tid),
                    business_id=str(sched.business_id),
                    idempotency_key=idem,
                )
                dispatched += 1
        return {"dispatched": dispatched}
    finally:
        session.close()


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
