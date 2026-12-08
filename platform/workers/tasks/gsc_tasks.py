"""Celery tasks for Google Search Console 90-day synchronization (P1-01)."""

from __future__ import annotations

import uuid
from typing import Any

from celery import Task
from celery.schedules import crontab
from sqlalchemy import select

from core.config import get_settings
from core.db import get_session_factory, set_tenant_rls_context
from core.integrations.gsc import GscIntegrationError, sync_gsc_90_days
from core.integrations.models import IntegrationConnection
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

# Register daily GSC sync schedule
celery_app.conf.beat_schedule = {
    **(celery_app.conf.beat_schedule or {}),
    "daily-gsc-sync": {
        "task": "workers.tasks.sync_all_gsc_connections",
        "schedule": crontab(hour=3, minute=15),
    },
}


@celery_app.task(
    bind=True,
    name="workers.tasks.sync_gsc_property",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=300,
    max_retries=3,
)
def sync_gsc_property(
    self: Task,
    *,
    tenant_id: str,
    connection_id: str,
    idempotency_key: str,
    workflow_id: str | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Sync 90 days of GSC data for a single tenant-scoped connection."""
    tid = uuid.UUID(tenant_id)
    cid = uuid.UUID(connection_id)
    tenant_id_var.set(str(tid))
    workflow_id_var.set(workflow_id or f"gsc-sync-{cid}")
    correlation_id_var.set(correlation_id or str(self.request.id or uuid.uuid4()))

    settings = get_settings()
    session = get_session_factory()()
    try:
        set_tenant_rls_context(session, tid)
        job, _ = create_or_get_job_run(
            session,
            tenant_id=tid,
            job_type="gsc_sync_90d",
            idempotency_key=idempotency_key,
            workflow_id=workflow_id_var.get(),
            correlation_id=correlation_id_var.get(),
        )
        job_id_var.set(str(job.id))
        if job.status == "succeeded":
            session.commit()
            return {"job_id": str(job.id), "status": "succeeded", "deduplicated": True}

        mark_job_running(session, job)
        session.commit()

        set_tenant_rls_context(session, tid)
        conn = session.scalar(
            select(IntegrationConnection).where(
                IntegrationConnection.tenant_id == tid,
                IntegrationConnection.id == cid,
            )
        )
        if conn is None:
            raise GscIntegrationError("GSC connection not found.")

        summary = sync_gsc_90_days(session, conn=conn, settings=settings)
        refreshed_job = session.get(JobRun, job.id)
        assert refreshed_job is not None
        mark_job_succeeded(session, refreshed_job, result_summary=summary)
        session.commit()
        logger.info("GSC sync succeeded", extra={"event_type": "gsc.sync_succeeded"})
        return {"job_id": str(job.id), "status": "succeeded", "summary": summary}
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
        logger.error("GSC sync failed", extra={"event_type": "gsc.sync_failed"})
        raise
    finally:
        session.close()


@celery_app.task(bind=True, name="workers.tasks.sync_all_gsc_connections")
def sync_all_gsc_connections(self: Task) -> dict[str, int]:
    """Scheduled daily task to enqueue GSC syncs for active connections."""
    # Note: In RLS-enforced runtime, connections are enumerated per-tenant via outbox/scheduler
    # or a dedicated tenant list. Here we query tenants first and set RLS context per tenant.
    from core.identity.models import Tenant

    session = get_session_factory()()
    enqueued = 0
    try:
        tenant_ids = list(session.scalars(select(Tenant.id).where(Tenant.status == "active")).all())
        for tid in tenant_ids:
            set_tenant_rls_context(session, tid)
            conns = list(
                session.scalars(
                    select(IntegrationConnection).where(
                        IntegrationConnection.tenant_id == tid,
                        IntegrationConnection.kind == "gsc",
                        IntegrationConnection.status.in_(["connected", "mock_connected"]),
                    )
                ).all()
            )
            for conn in conns:
                sync_gsc_property.delay(
                    tenant_id=str(tid),
                    connection_id=str(conn.id),
                    idempotency_key=f"daily-gsc-{conn.id}-{self.request.id or 'manual'}",
                )
                enqueued += 1
        return {"enqueued": enqueued}
    finally:
        session.close()
