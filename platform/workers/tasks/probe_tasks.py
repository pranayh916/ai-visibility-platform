"""Celery tasks for AI Probe Scheduling & Audit Orchestration (P1-05)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from celery import Task
from celery.schedules import crontab
from sqlalchemy import select

from core.audits.models import AuditRun, ProbeSchedule
from core.audits.scheduler import create_audit_run, execute_audit_run
from core.config import get_settings
from core.db import get_session_factory, set_tenant_rls_context
from core.identity.models import Tenant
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

celery_app.conf.beat_schedule = {
    **(celery_app.conf.beat_schedule or {}),
    "dispatch-due-probe-schedules": {
        "task": "workers.tasks.dispatch_due_probe_schedules",
        "schedule": crontab(minute="*/15"),
    },
}


@celery_app.task(
    bind=True,
    name="workers.tasks.run_audit_orchestrator",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=300,
    max_retries=3,
)
def run_audit_orchestrator(
    self: Task,
    *,
    tenant_id: str,
    audit_id: str,
    idempotency_key: str,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Execute a queued AuditRun in the background within strict tenant RLS context."""
    tid = uuid.UUID(tenant_id)
    aid = uuid.UUID(audit_id)
    tenant_id_var.set(str(tid))
    workflow_id_var.set(str(aid))
    correlation_id_var.set(correlation_id or str(self.request.id or uuid.uuid4()))

    settings = get_settings()
    session = get_session_factory()()
    try:
        set_tenant_rls_context(session, tid)
        job, _ = create_or_get_job_run(
            session,
            tenant_id=tid,
            job_type="audit_probe_run",
            idempotency_key=idempotency_key,
            workflow_id=str(aid),
            correlation_id=correlation_id_var.get(),
        )
        job_id_var.set(str(job.id))
        if job.status == "succeeded":
            session.commit()
            return {"job_id": str(job.id), "audit_id": str(aid), "deduplicated": True}

        mark_job_running(session, job)
        session.commit()

        set_tenant_rls_context(session, tid)
        audit = session.scalar(
            select(AuditRun).where(AuditRun.tenant_id == tid, AuditRun.id == aid)
        )
        if audit is None:
            raise ValueError(f"AuditRun {aid} not found for tenant {tid}.")

        execute_audit_run(session, audit=audit, settings=settings)
        summary = {
            "audit_status": audit.status,
            "completed_probes": audit.completed_probes,
            "failed_probes": audit.failed_probes,
            "skipped_probes": audit.skipped_probes,
            "spent_minor": audit.spent_minor,
        }
        refreshed_job = session.get(JobRun, job.id)
        assert refreshed_job is not None
        mark_job_succeeded(session, refreshed_job, result_summary=summary)
        session.commit()
        logger.info("Audit probe run completed", extra={"event_type": "audit.completed"})
        return {"job_id": str(job.id), "audit_id": str(aid), "summary": summary}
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
        logger.error("Audit probe run failed", extra={"event_type": "audit.failed"})
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="workers.tasks.dispatch_due_probe_schedules")
def dispatch_due_probe_schedules(self: Task) -> dict[str, int]:
    """Dispatch due ProbeSchedules while preventing overlapping/duplicate executions."""
    now = datetime.now(UTC)
    session = get_session_factory()()
    dispatched = 0
    try:
        tenant_ids = list(session.scalars(select(Tenant.id).where(Tenant.status == "active")).all())
        for tid in tenant_ids:
            set_tenant_rls_context(session, tid)
            due = list(
                session.scalars(
                    select(ProbeSchedule).where(
                        ProbeSchedule.tenant_id == tid,
                        ProbeSchedule.enabled.is_(True),
                        ProbeSchedule.status == "active",
                        ProbeSchedule.active_lock_run_id.is_(None),
                        ProbeSchedule.next_run_at.is_not(None),
                        ProbeSchedule.next_run_at <= now,
                    )
                ).all()
            )
            for sched in due:
                idem = f"sched-{sched.id}-{sched.next_run_at.isoformat() if sched.next_run_at else now.isoformat()}"
                audit, created = create_audit_run(
                    session,
                    tenant_id=tid,
                    business_id=sched.business_id,
                    panel_id=sched.panel_id,
                    providers=list(sched.providers),
                    repeated_runs=sched.repeated_runs,
                    execution_mode=sched.execution_mode,
                    budget_limit_minor=sched.monthly_budget_minor,
                    idempotency_key=idem,
                    schedule_id=sched.id,
                )
                if created:
                    sched.active_lock_run_id = audit.id
                    session.commit()
                    run_audit_orchestrator.delay(
                        tenant_id=str(tid),
                        audit_id=str(audit.id),
                        idempotency_key=idem,
                    )
                    dispatched += 1
        return {"dispatched": dispatched}
    finally:
        session.close()
