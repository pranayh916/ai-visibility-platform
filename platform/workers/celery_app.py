"""Celery application configured for Redis with retries and structured logging (P0-06)."""

from __future__ import annotations

from celery import Celery

from core.config import get_settings


def create_celery_app() -> Celery:
    settings = get_settings()
    app = Celery(
        "ai_visibility_platform",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
        include=[
            "workers.tasks.outbox_tasks",
            "workers.tasks.gsc_tasks",
            "workers.tasks.probe_tasks",
            "workers.tasks.fact_tasks",
            "workers.tasks.truth_sync_tasks",
            "workers.tasks.agent_lab_tasks",
        ],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        task_always_eager=settings.celery_task_always_eager,
        task_eager_propagates=True,
        broker_connection_retry_on_startup=True,
        worker_prefetch_multiplier=1,
    )
    return app


celery_app = create_celery_app()
