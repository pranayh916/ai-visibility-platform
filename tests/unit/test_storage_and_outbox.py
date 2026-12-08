"""Unit tests for tenant-scoped object storage (P0-07), outbox, and Celery jobs (P0-06)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from core.evidence.storage import (
    LocalObjectStorage,
    StorageAccessDeniedError,
    StorageValidationError,
)
from core.identity.service import create_tenant, upsert_user_from_identity
from core.metering.models import JobRun, OutboxEvent
from core.metering.outbox import enqueue_outbox_event
from workers.celery_app import celery_app
from workers.tasks.outbox_tasks import execute_tenant_job, publish_pending_outbox


def test_object_storage_tenant_isolation_and_validation(tmp_path: Path) -> None:
    storage = LocalObjectStorage(root_dir=tmp_path / "obj", max_upload_bytes=1024)
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()

    meta = storage.put_object(
        tenant_id=tenant_a,
        data=b'{"answer":"hello"}',
        content_type="application/json",
    )
    assert meta.object_key.startswith(f"tenant/{tenant_a}/evidence/")
    assert storage.get_object(tenant_id=tenant_a, object_key=meta.object_key) == b'{"answer":"hello"}'

    # Tenant B must be blocked from reading or deleting Tenant A's object
    with pytest.raises(StorageAccessDeniedError):
        storage.get_object(tenant_id=tenant_b, object_key=meta.object_key)
    with pytest.raises(StorageAccessDeniedError):
        storage.delete_object(tenant_id=tenant_b, object_key=meta.object_key)

    # Disallowed content type and oversized payload must fail validation
    with pytest.raises(StorageValidationError):
        storage.put_object(tenant_id=tenant_a, data=b"exe", content_type="application/x-msdownload")
    with pytest.raises(StorageValidationError):
        storage.put_object(tenant_id=tenant_a, data=b"x" * 2048, content_type="text/plain")

    storage.delete_object(tenant_id=tenant_a, object_key=meta.object_key)


def test_outbox_and_celery_job_idempotency_and_failure(db_session: Session) -> None:
    celery_app.conf.task_always_eager = True
    user = upsert_user_from_identity(
        db_session, oidc_subject="sub-job", email="job@example.com", full_name="Job Owner"
    )
    tenant = create_tenant(db_session, name="Job Tenant", owner=user)
    db_session.commit()

    ev1, created1 = enqueue_outbox_event(
        db_session,
        tenant_id=tenant.id,
        event_type="audit.ping",
        idempotency_key="idem-001",
        payload={"hello": "world"},
    )
    ev2, created2 = enqueue_outbox_event(
        db_session,
        tenant_id=tenant.id,
        event_type="audit.ping",
        idempotency_key="idem-001",
        payload={"hello": "world"},
    )
    db_session.commit()
    assert created1 is True
    assert created2 is False
    assert ev1.id == ev2.id

    pub_res = publish_pending_outbox.apply(kwargs={"tenant_id": str(tenant.id)}).get()
    assert pub_res == {"published": 1, "failed": 0}

    db_session.expire_all()
    refreshed_ev = db_session.get(OutboxEvent, ev1.id)
    assert refreshed_ev is not None and refreshed_ev.status == "published"

    # Re-running the same job idempotency_key deduplicates without side effects
    dedup = execute_tenant_job.apply(
        kwargs={
            "tenant_id": str(tenant.id),
            "job_type": "audit.ping",
            "idempotency_key": "idem-001",
            "payload": {"hello": "world"},
        }
    ).get()
    assert dedup["deduplicated"] is True

    # Failure records job_run with failed status and error_details
    with pytest.raises(RuntimeError, match="boom"):
        execute_tenant_job.apply(
            kwargs={
                "tenant_id": str(tenant.id),
                "job_type": "audit.fail",
                "idempotency_key": "idem-fail-001",
                "payload": {"simulate_error": "boom"},
            }
        ).get()

    failed_job = db_session.query(JobRun).filter_by(idempotency_key="idem-fail-001").one()
    assert failed_job.status == "failed"
    assert failed_job.retry_count == 1
    assert "boom" in (failed_job.error_details or "")
