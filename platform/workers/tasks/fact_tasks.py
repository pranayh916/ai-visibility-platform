"""Celery background tasks for Phase 2 Fact Vault (extraction, expirations, finding generation)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from celery import Task
from celery.schedules import crontab
from sqlalchemy import select

from core.db import get_session_factory, set_tenant_rls_context
from core.evidence.models import EvidenceRecord
from core.facts.ai_intelligence import (
    compare_vault_and_generate_findings,
    extract_facts_assisted,
)
from core.facts.models import Fact
from core.facts.verification import check_and_flag_expirations
from core.identity.models import Tenant
from core.logging import correlation_id_var, get_logger, job_id_var, tenant_id_var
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
    "daily-fact-expiration-check": {
        "task": "workers.tasks.fact_tasks.dispatch_fact_expirations",
        "schedule": crontab(hour=2, minute=30),
    },
}


@celery_app.task(bind=True, name="workers.tasks.fact_tasks.dispatch_fact_expirations")
def dispatch_fact_expirations(self: Task) -> dict[str, int]:
    """Dispatch daily idempotent fact/evidence expiration checks for tenants with due expirations."""
    now = datetime.now(UTC)
    today_key = now.date().isoformat()
    session = get_session_factory()()
    dispatched = 0
    try:
        tenant_ids = list(session.scalars(select(Tenant.id).where(Tenant.status == "active")).all())
        for tid in tenant_ids:
            set_tenant_rls_context(session, tid)
            has_expired_fact = session.scalar(
                select(Fact.id)
                .where(
                    Fact.tenant_id == tid,
                    Fact.expires_at.is_not(None),
                    Fact.expires_at <= now,
                    Fact.verification_status != "expired",
                )
                .limit(1)
            )
            has_expired_ev = session.scalar(
                select(EvidenceRecord.id)
                .where(
                    EvidenceRecord.tenant_id == tid,
                    EvidenceRecord.expires_at.is_not(None),
                    EvidenceRecord.expires_at <= now,
                    EvidenceRecord.verification_status != "expired",
                )
                .limit(1)
            )
            if has_expired_fact is None and has_expired_ev is None:
                continue
            idem = f"fact-expirations:{tid}:{today_key}"
            check_fact_expirations_task.delay(tenant_id=str(tid), idempotency_key=idem)
            dispatched += 1
        return {"dispatched": dispatched}
    finally:
        session.close()


@celery_app.task(
    bind=True,
    name="workers.tasks.fact_tasks.check_fact_expirations",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    max_retries=3,
)
def check_fact_expirations_task(
    self: Task, *, tenant_id: str, idempotency_key: str
) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id)
    tenant_id_var.set(str(tid))
    correlation_id_var.set(str(self.request.id or uuid.uuid4()))

    session = get_session_factory()()
    try:
        set_tenant_rls_context(session, tid)
        job, _ = create_or_get_job_run(
            session,
            tenant_id=tid,
            job_type="facts.check_expirations",
            idempotency_key=idempotency_key,
            correlation_id=correlation_id_var.get(),
        )
        job_id_var.set(str(job.id))
        if job.status == "succeeded":
            session.commit()
            return {"job_id": str(job.id), "deduplicated": True, **(job.result_summary or {})}

        mark_job_running(session, job)
        session.commit()

        set_tenant_rls_context(session, tid)
        counts = check_and_flag_expirations(session, tenant_id=tid)
        refreshed = session.get(JobRun, job.id)
        assert refreshed is not None
        mark_job_succeeded(session, refreshed, result_summary=counts)
        session.commit()
        logger.info("Fact expiration check completed", extra={"event_type": "facts.expirations_checked"})
        return {"job_id": str(job.id), "deduplicated": False, **counts}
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


@celery_app.task(
    bind=True,
    name="workers.tasks.fact_tasks.generate_discrepancy_findings",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    max_retries=3,
)
def generate_discrepancy_findings_task(
    self: Task,
    *,
    tenant_id: str,
    business_id: str,
    actor_user_id: str | None,
    idempotency_key: str,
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
            job_type="facts.generate_findings",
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
        findings = compare_vault_and_generate_findings(
            session, tenant_id=tid, business_id=bid, actor_user_id=uid
        )
        summary = {"findings_created": len(findings)}
        refreshed = session.get(JobRun, job.id)
        assert refreshed is not None
        mark_job_succeeded(session, refreshed, result_summary=summary)
        session.commit()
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


@celery_app.task(
    bind=True,
    name="workers.tasks.fact_tasks.extract_website_facts",
    autoretry_for=(ConnectionError, TimeoutError),
    retry_backoff=True,
    max_retries=3,
)
def extract_website_facts_task(
    self: Task,
    *,
    tenant_id: str,
    business_id: str,
    actor_user_id: str,
    website_url: str,
    idempotency_key: str,
) -> dict[str, Any]:
    tid = uuid.UUID(tenant_id)
    bid = uuid.UUID(business_id)
    uid = uuid.UUID(actor_user_id)
    tenant_id_var.set(str(tid))
    correlation_id_var.set(str(self.request.id or uuid.uuid4()))

    session = get_session_factory()()
    try:
        set_tenant_rls_context(session, tid)
        job, _ = create_or_get_job_run(
            session,
            tenant_id=tid,
            job_type="facts.extract_website",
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
        result = extract_facts_assisted(
            session,
            tenant_id=tid,
            business_id=bid,
            actor_user_id=uid,
            website_url=website_url,
            persist_as_drafts=True,
        )
        summary = {
            "provider": result.provider,
            "model": result.model,
            "candidates_found": len(result.candidates),
            "created_fact_ids": [str(fid) for fid in result.created_fact_ids],
        }
        refreshed = session.get(JobRun, job.id)
        assert refreshed is not None
        mark_job_succeeded(session, refreshed, result_summary=summary)
        session.commit()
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
