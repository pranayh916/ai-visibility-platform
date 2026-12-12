"""Human-Reviewed Truth Reconciliation Workflow integrated with Phase 2 Verified Fixes (Module F)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.facts.changes import propose_change
from core.facts.models import FactChange
from core.identity.service import record_audit_event
from core.truth_sync.models import DriftEvidence, DriftRecord, ReconciliationRecord
from core.truth_sync.notifications import emit_truth_sync_notification


class ReconciliationError(ValueError):
    """Domain error for Truth Reconciliation operations."""


def _record_decision(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    drift_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    new_status: str,
    notes: str,
) -> tuple[DriftRecord, ReconciliationRecord]:
    set_tenant_rls_context(db, tenant_id)
    if not notes.strip():
        raise ReconciliationError("Reviewer notes are required.")
    drift = db.scalar(
        select(DriftRecord).where(DriftRecord.tenant_id == tenant_id, DriftRecord.id == drift_id)
    )
    if drift is None:
        raise ReconciliationError("Drift record not found.")

    drift.status = new_status
    rec = ReconciliationRecord(
        tenant_id=tenant_id,
        business_id=drift.business_id,
        drift_id=drift.id,
        decision=new_status,
        reviewer_user_id=reviewer_user_id,
        notes=notes.strip(),
    )
    db.add(rec)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=reviewer_user_id,
        event_type=f"drift.{new_status}",
        resource_type="drift_record",
        resource_id=str(drift.id),
        details={"reconciliation_id": str(rec.id), "notes": notes.strip()},
    )
    if new_status in {"resolved", "dismissed", "false_positive"}:
        emit_truth_sync_notification(
            db,
            tenant_id=tenant_id,
            event_type="drift.resolved",
            idempotency_key=f"drift-resolved:{drift.id}:{new_status}",
            payload={"drift_id": str(drift.id), "status": new_status},
        )
    from core.agent_layer.read_service import invalidate_agent_read_cache

    invalidate_agent_read_cache(tenant_id, drift.business_id)
    return drift, rec


def mark_drift_under_review(
    db: Session, *, tenant_id: uuid.UUID, drift_id: uuid.UUID, reviewer_user_id: uuid.UUID, notes: str
) -> tuple[DriftRecord, ReconciliationRecord]:
    return _record_decision(
        db,
        tenant_id=tenant_id,
        drift_id=drift_id,
        reviewer_user_id=reviewer_user_id,
        new_status="under_review",
        notes=notes,
    )


def confirm_drift(
    db: Session, *, tenant_id: uuid.UUID, drift_id: uuid.UUID, reviewer_user_id: uuid.UUID, notes: str
) -> tuple[DriftRecord, ReconciliationRecord]:
    return _record_decision(
        db,
        tenant_id=tenant_id,
        drift_id=drift_id,
        reviewer_user_id=reviewer_user_id,
        new_status="confirmed_drift",
        notes=notes,
    )


def dismiss_drift(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    drift_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    notes: str,
    false_positive: bool = False,
) -> tuple[DriftRecord, ReconciliationRecord]:
    return _record_decision(
        db,
        tenant_id=tenant_id,
        drift_id=drift_id,
        reviewer_user_id=reviewer_user_id,
        new_status="false_positive" if false_positive else "dismissed",
        notes=notes,
    )


def propose_fix_from_drift(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    drift_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    proposed_value: str | None = None,
    reason: str = "Proposed from reconciled drift record.",
) -> tuple[DriftRecord, ReconciliationRecord, FactChange]:
    """Reuse Phase 2 Verified Fixes (`propose_change`) to create a human-reviewable correction."""
    set_tenant_rls_context(db, tenant_id)
    drift = db.scalar(
        select(DriftRecord).where(DriftRecord.tenant_id == tenant_id, DriftRecord.id == drift_id)
    )
    if drift is None:
        raise ReconciliationError("Drift record not found.")
    if drift.fact_id is None:
        raise ReconciliationError("Drift record is not linked to an existing Fact Vault record.")

    final_val = (proposed_value or drift.newly_observed_value or "").strip()
    if not final_val:
        raise ReconciliationError("A proposed_value is required to create a Verified Fix.")

    ev_ids = list(
        db.scalars(
            select(DriftEvidence.evidence_record_id).where(
                DriftEvidence.tenant_id == tenant_id, DriftEvidence.drift_id == drift.id
            )
        ).all()
    )

    change = propose_change(
        db,
        tenant_id=tenant_id,
        business_id=drift.business_id,
        fact_id=drift.fact_id,
        actor_user_id=actor_user_id,
        proposed_value=final_val,
        reason=reason.strip(),
        evidence_ids=ev_ids,
        ai_suggested=False,
    )

    drift.status = "change_proposed"
    rec = ReconciliationRecord(
        tenant_id=tenant_id,
        business_id=drift.business_id,
        drift_id=drift.id,
        fact_change_id=change.id,
        decision="change_proposed",
        reviewer_user_id=actor_user_id,
        notes=f"Created Phase 2 FactChange {change.id}: {reason.strip()}",
    )
    db.add(rec)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="drift.change_proposed",
        resource_type="drift_record",
        resource_id=str(drift.id),
        details={"fact_change_id": str(change.id), "reconciliation_id": str(rec.id)},
    )
    from core.agent_layer.read_service import invalidate_agent_read_cache

    invalidate_agent_read_cache(tenant_id, drift.business_id)
    return drift, rec, change
