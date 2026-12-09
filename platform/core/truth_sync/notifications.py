"""Idempotent Outbox Notifications for Truth Sync & Drift Detection (Phase 3 Module L)."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from core.metering.models import OutboxEvent
from core.metering.outbox import enqueue_outbox_event


def emit_truth_sync_notification(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    event_type: str,
    idempotency_key: str,
    payload: dict[str, object],
) -> tuple[OutboxEvent, bool]:
    """Queue an idempotent notification event in the transactional outbox.

    Prevents duplicate notifications and never transmits externally without configured delivery.
    """
    return enqueue_outbox_event(
        db,
        tenant_id=tenant_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        payload=payload,
    )
