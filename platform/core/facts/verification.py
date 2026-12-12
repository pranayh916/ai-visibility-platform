"""Human-in-the-loop Fact Verification Engine (Phase 2 Module C)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.evidence.models import EvidenceRecord
from core.facts.models import Fact, FactSource, VerificationReview
from core.identity.service import record_audit_event


class VerificationError(ValueError):
    """Domain error for verification workflow operations."""


def submit_fact_for_verification(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    fact_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    ai_recommendation: str | None = None,
) -> VerificationReview:
    """Validate fact completeness (must have supporting evidence) and enqueue human review."""
    set_tenant_rls_context(db, tenant_id)
    fact = db.scalar(select(Fact).where(Fact.tenant_id == tenant_id, Fact.id == fact_id))
    if fact is None:
        raise VerificationError("Fact not found.")
    if not fact.fact_value.strip():
        raise VerificationError("Cannot submit an empty fact for verification.")

    evidence_count = len(
        list(
            db.scalars(
                select(FactSource.id).where(
                    FactSource.tenant_id == tenant_id, FactSource.fact_id == fact.id
                )
            ).all()
        )
    )
    if evidence_count == 0:
        raise VerificationError(
            "At least one supporting evidence record must be attached before submitting for verification."
        )

    fact.verification_status = "pending_verification"
    review = VerificationReview(
        tenant_id=tenant_id,
        business_id=fact.business_id,
        fact_id=fact.id,
        fact_version_number=fact.current_version,
        status="pending",
        submitted_by_user_id=actor_user_id,
        ai_recommendation=ai_recommendation,
    )
    db.add(review)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="verification.submitted",
        resource_type="fact",
        resource_id=str(fact.id),
        details={"verification_id": str(review.id), "fact_version": fact.current_version},
    )
    return review


def list_verifications(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    status: str | None = None,
    business_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[VerificationReview]:
    set_tenant_rls_context(db, tenant_id)
    stmt = select(VerificationReview).where(VerificationReview.tenant_id == tenant_id)
    if status:
        stmt = stmt.where(VerificationReview.status == status)
    if business_id:
        stmt = stmt.where(VerificationReview.business_id == business_id)
    stmt = stmt.order_by(VerificationReview.submitted_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


def _decide_verification(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    verification_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    review_status: str,
    fact_status: str,
    reason: str,
) -> VerificationReview:
    set_tenant_rls_context(db, tenant_id)
    if not reason.strip():
        raise VerificationError("A decision reason is required.")

    review = db.scalar(
        select(VerificationReview).where(
            VerificationReview.tenant_id == tenant_id,
            VerificationReview.id == verification_id,
        )
    )
    if review is None:
        raise VerificationError("Verification request not found.")
    if review.status != "pending":
        raise VerificationError(f"Verification request is already '{review.status}'.")

    fact = db.scalar(
        select(Fact).where(Fact.tenant_id == tenant_id, Fact.id == review.fact_id)
    )
    if fact is None:
        raise VerificationError("Associated fact not found.")

    now = datetime.now(UTC)
    review.status = review_status
    review.reviewer_user_id = reviewer_user_id
    review.decision_reason = reason.strip()
    review.reviewed_at = now

    fact.verification_status = fact_status
    if fact_status == "verified":
        fact.verified_by_user_id = reviewer_user_id
        fact.verified_at = now
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=reviewer_user_id,
        event_type=f"verification.{review_status}",
        resource_type="fact",
        resource_id=str(fact.id),
        details={
            "verification_id": str(review.id),
            "fact_status": fact_status,
            "reason": reason.strip(),
        },
    )
    from core.agent_layer.read_service import invalidate_agent_read_cache

    invalidate_agent_read_cache(tenant_id, fact.business_id)
    return review


def approve_verification(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    verification_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    reason: str,
) -> VerificationReview:
    """Authorized human approval of a Fact verification request."""
    return _decide_verification(
        db,
        tenant_id=tenant_id,
        verification_id=verification_id,
        reviewer_user_id=reviewer_user_id,
        review_status="approved",
        fact_status="verified",
        reason=reason,
    )


def reject_verification(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    verification_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    reason: str,
) -> VerificationReview:
    return _decide_verification(
        db,
        tenant_id=tenant_id,
        verification_id=verification_id,
        reviewer_user_id=reviewer_user_id,
        review_status="rejected",
        fact_status="rejected",
        reason=reason,
    )


def request_verification_changes(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    verification_id: uuid.UUID,
    reviewer_user_id: uuid.UUID,
    reason: str,
) -> VerificationReview:
    return _decide_verification(
        db,
        tenant_id=tenant_id,
        verification_id=verification_id,
        reviewer_user_id=reviewer_user_id,
        review_status="changes_requested",
        fact_status="needs_review",
        reason=reason,
    )


def check_and_flag_expirations(db: Session, *, tenant_id: uuid.UUID) -> dict[str, int]:
    """Mark expired evidence & facts and transition verified facts backed by expired evidence to needs_review."""
    set_tenant_rls_context(db, tenant_id)
    now = datetime.now(UTC)
    expired_evidence = 0
    expired_facts = 0
    facts_needing_review = 0

    ev_rows = list(
        db.scalars(
            select(EvidenceRecord).where(
                EvidenceRecord.tenant_id == tenant_id,
                EvidenceRecord.expires_at.is_not(None),
                EvidenceRecord.expires_at <= now,
                EvidenceRecord.verification_status != "expired",
            )
        ).all()
    )
    for ev in ev_rows:
        ev.verification_status = "expired"
        expired_evidence += 1
        linked_fact_ids = list(
            db.scalars(
                select(FactSource.fact_id).where(
                    FactSource.tenant_id == tenant_id,
                    FactSource.evidence_record_id == ev.id,
                )
            ).all()
        )
        for fid in linked_fact_ids:
            f = db.scalar(select(Fact).where(Fact.tenant_id == tenant_id, Fact.id == fid))
            if f is not None and f.verification_status == "verified":
                f.verification_status = "needs_review"
                facts_needing_review += 1

    fact_rows = list(
        db.scalars(
            select(Fact).where(
                Fact.tenant_id == tenant_id,
                Fact.expires_at.is_not(None),
                Fact.expires_at <= now,
                Fact.verification_status != "expired",
            )
        ).all()
    )
    for f in fact_rows:
        f.verification_status = "expired"
        expired_facts += 1

    db.flush()
    if expired_facts or facts_needing_review:
        from core.agent_layer.read_service import invalidate_agent_read_cache

        invalidate_agent_read_cache(tenant_id)
    return {
        "expired_evidence": expired_evidence,
        "expired_facts": expired_facts,
        "facts_needing_review": facts_needing_review,
    }
