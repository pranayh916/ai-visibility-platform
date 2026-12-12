"""Verified Fixes & Change Management workflow (Phase 2 Module F).

Strict guardrails:
- Human approval (`change:approve`) is mandatory before a change can be applied.
- AI-suggested corrections can NEVER be auto-approved or auto-applied.
- Applying a change updates the canonical Fact Vault with a new immutable FactVersion
  and NEVER automatically publishes changes to external websites or third-party profiles.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.evidence.models import EvidenceRecord
from core.facts.models import (
    BusinessFinding,
    ChangeEvidence,
    Fact,
    FactChange,
    FactSource,
    FactVersion,
)
from core.identity.service import record_audit_event


class ChangeManagementError(ValueError):
    """Domain error for Verified Fixes / Change Management."""


def propose_change(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    fact_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    proposed_value: str,
    reason: str,
    proposed_structured_value: dict[str, object] | None = None,
    related_finding_id: uuid.UUID | None = None,
    evidence_ids: list[uuid.UUID] | None = None,
    ai_suggested: bool = False,
) -> FactChange:
    set_tenant_rls_context(db, tenant_id)
    if not proposed_value.strip() or not reason.strip():
        raise ChangeManagementError("proposed_value and reason are required.")

    fact = db.scalar(
        select(Fact).where(
            Fact.tenant_id == tenant_id,
            Fact.business_id == business_id,
            Fact.id == fact_id,
        )
    )
    if fact is None:
        raise ChangeManagementError("Target fact not found for this business.")

    change = FactChange(
        tenant_id=tenant_id,
        business_id=business_id,
        fact_id=fact.id,
        related_finding_id=related_finding_id,
        existing_value=fact.fact_value,
        proposed_value=proposed_value.strip(),
        proposed_structured_value=proposed_structured_value,
        reason=reason.strip(),
        status="pending_review",
        ai_suggested=ai_suggested,
        created_by_user_id=actor_user_id,
    )
    db.add(change)
    db.flush()

    for eid in evidence_ids or []:
        ev = db.scalar(
            select(EvidenceRecord).where(
                EvidenceRecord.tenant_id == tenant_id, EvidenceRecord.id == eid
            )
        )
        if ev is None:
            raise ChangeManagementError(f"Evidence record '{eid}' not found in tenant.")
        db.add(ChangeEvidence(tenant_id=tenant_id, change_id=change.id, evidence_record_id=eid))
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="change.proposed",
        resource_type="fact_change",
        resource_id=str(change.id),
        details={"fact_id": str(fact.id), "ai_suggested": ai_suggested},
    )
    return change


def list_changes(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[FactChange]:
    set_tenant_rls_context(db, tenant_id)
    stmt = select(FactChange).where(
        FactChange.tenant_id == tenant_id,
        FactChange.business_id == business_id,
    )
    if status:
        stmt = stmt.where(FactChange.status == status)
    stmt = stmt.order_by(FactChange.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


def get_change(
    db: Session, *, tenant_id: uuid.UUID, change_id: uuid.UUID
) -> FactChange | None:
    set_tenant_rls_context(db, tenant_id)
    return db.scalar(
        select(FactChange).where(FactChange.tenant_id == tenant_id, FactChange.id == change_id)
    )


def approve_change(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    change_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    approval_reason: str,
) -> FactChange:
    set_tenant_rls_context(db, tenant_id)
    if not approval_reason.strip():
        raise ChangeManagementError("approval_reason is required.")

    change = get_change(db, tenant_id=tenant_id, change_id=change_id)
    if change is None:
        raise ChangeManagementError("Change proposal not found.")
    if change.status not in {"draft", "pending_review"}:
        raise ChangeManagementError(f"Cannot approve change in status '{change.status}'.")

    change.status = "approved"
    change.reviewed_by_user_id = reviewer_user_id
    change.approval_reason = approval_reason.strip()
    change.reviewed_at = datetime.now(UTC)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=reviewer_user_id,
        event_type="change.approved",
        resource_type="fact_change",
        resource_id=str(change.id),
        details={"fact_id": str(change.fact_id), "approval_reason": approval_reason.strip()},
    )
    return change


def reject_change(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    change_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    rejection_reason: str,
) -> FactChange:
    set_tenant_rls_context(db, tenant_id)
    if not rejection_reason.strip():
        raise ChangeManagementError("rejection_reason is required.")

    change = get_change(db, tenant_id=tenant_id, change_id=change_id)
    if change is None:
        raise ChangeManagementError("Change proposal not found.")
    if change.status not in {"draft", "pending_review"}:
        raise ChangeManagementError(f"Cannot reject change in status '{change.status}'.")

    change.status = "rejected"
    change.reviewed_by_user_id = reviewer_user_id
    change.rejection_reason = rejection_reason.strip()
    change.reviewed_at = datetime.now(UTC)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=reviewer_user_id,
        event_type="change.rejected",
        resource_type="fact_change",
        resource_id=str(change.id),
        details={"fact_id": str(change.fact_id), "rejection_reason": rejection_reason.strip()},
    )
    return change


def apply_change(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    change_id: uuid.UUID,
    actor_user_id: uuid.UUID,
) -> tuple[FactChange, Fact, FactVersion]:
    """Apply an APPROVED change proposal: creates a new immutable FactVersion and resolves linked finding."""
    set_tenant_rls_context(db, tenant_id)
    change = get_change(db, tenant_id=tenant_id, change_id=change_id)
    if change is None:
        raise ChangeManagementError("Change proposal not found.")
    if change.status != "approved":
        raise ChangeManagementError(
            f"Only 'approved' changes can be applied (current status: '{change.status}')."
        )

    fact = db.scalar(
        select(Fact).where(Fact.tenant_id == tenant_id, Fact.id == change.fact_id)
    )
    if fact is None:
        raise ChangeManagementError("Target fact not found.")

    prev_val = fact.fact_value
    prev_struct = fact.structured_value
    now = datetime.now(UTC)

    fact.fact_value = change.proposed_value
    if change.proposed_structured_value is not None:
        fact.structured_value = change.proposed_structured_value
    fact.current_version += 1
    fact.verification_status = "verified"
    fact.verified_by_user_id = change.reviewed_by_user_id or actor_user_id
    fact.verified_at = now

    # Copy any change-level supporting evidence onto the FactSource table
    change_ev_ids = list(
        db.scalars(
            select(ChangeEvidence.evidence_record_id).where(
                ChangeEvidence.tenant_id == tenant_id,
                ChangeEvidence.change_id == change.id,
            )
        ).all()
    )
    for eid in change_ev_ids:
        existing_link = db.scalar(
            select(FactSource).where(
                FactSource.tenant_id == tenant_id,
                FactSource.fact_id == fact.id,
                FactSource.evidence_record_id == eid,
            )
        )
        if existing_link is None:
            db.add(FactSource(tenant_id=tenant_id, fact_id=fact.id, evidence_record_id=eid))
    db.flush()

    all_ev_ids = [
        str(eid)
        for eid in db.scalars(
            select(FactSource.evidence_record_id).where(
                FactSource.tenant_id == tenant_id,
                FactSource.fact_id == fact.id,
            )
        ).all()
    ]

    version = FactVersion(
        tenant_id=tenant_id,
        fact_id=fact.id,
        version_number=fact.current_version,
        fact_key=fact.fact_key,
        category=fact.category,
        previous_value=prev_val,
        new_value=fact.fact_value,
        previous_structured_value=prev_struct,
        new_structured_value=fact.structured_value,
        verification_status_at_version=fact.verification_status,
        change_reason=f"Applied verified fix {change.id}: {change.reason}",
        changed_by_user_id=actor_user_id,
        evidence_ids_snapshot=all_ev_ids,
    )
    db.add(version)

    change.status = "applied"
    change.applied_at = now
    change.applied_version_number = fact.current_version

    # Update related finding if linked
    if change.related_finding_id is not None:
        finding = db.scalar(
            select(BusinessFinding).where(
                BusinessFinding.tenant_id == tenant_id,
                BusinessFinding.id == change.related_finding_id,
            )
        )
        if finding is not None and finding.status not in {"resolved", "dismissed"}:
            finding.status = "resolved"
            finding.resolution_notes = f"Resolved by applying verified fix {change.id} (v{fact.current_version})."
            finding.resolved_by_user_id = actor_user_id
            finding.resolved_at = now

    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="change.applied",
        resource_type="fact_change",
        resource_id=str(change.id),
        details={
            "fact_id": str(fact.id),
            "new_version": fact.current_version,
            "related_finding_id": str(change.related_finding_id) if change.related_finding_id else None,
        },
    )
    from core.agent_layer.read_service import invalidate_agent_read_cache

    invalidate_agent_read_cache(tenant_id, fact.business_id)
    return change, fact, version
