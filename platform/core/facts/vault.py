"""Business Fact Vault & Immutable Versioning domain service (Phase 2 Modules A & D)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db import set_tenant_rls_context
from core.evidence.models import EvidenceRecord
from core.facts.models import Fact, FactChange, FactSource, FactVersion, VerificationReview
from core.identity.models import AuditEvent
from core.identity.service import record_audit_event

VALID_FACT_CATEGORIES = frozenset(
    {
        "identity",
        "contact",
        "location",
        "products",
        "services",
        "products_services",
        "opening_hours",
        "pricing",
        "service_areas",
        "policies",
        "credentials",
        "additional",
    }
)

_CUSTOM_CATEGORY_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


def normalize_fact_category(raw: str) -> str:
    """Normalize and validate standard or custom fact categories."""
    cleaned = re.sub(r"[\s-]+", "_", raw.strip().lower())
    if cleaned in VALID_FACT_CATEGORIES or _CUSTOM_CATEGORY_RE.match(cleaned):
        return cleaned
    raise FactVaultError(
        f"Invalid fact category '{raw}'. Use letters, digits, and underscores (2-64 chars)."
    )

VALID_FACT_STATUSES = frozenset(
    {
        "draft",
        "pending_verification",
        "verified",
        "rejected",
        "needs_review",
        "expired",
        "disputed",
    }
)


class FactVaultError(ValueError):
    """Domain error for Fact Vault operations."""


def _attach_evidence_links(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    fact_id: uuid.UUID,
    evidence_ids: list[uuid.UUID],
) -> list[str]:
    attached: list[str] = []
    for eid in evidence_ids:
        ev = db.scalar(
            select(EvidenceRecord).where(
                EvidenceRecord.tenant_id == tenant_id,
                EvidenceRecord.id == eid,
            )
        )
        if ev is None:
            raise FactVaultError(f"Evidence record '{eid}' not found in current tenant.")
        existing = db.scalar(
            select(FactSource).where(
                FactSource.tenant_id == tenant_id,
                FactSource.fact_id == fact_id,
                FactSource.evidence_record_id == eid,
            )
        )
        if existing is None:
            db.add(FactSource(tenant_id=tenant_id, fact_id=fact_id, evidence_record_id=eid))
        attached.append(str(eid))
    db.flush()
    return attached


def create_fact(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    category: str,
    fact_key: str,
    fact_value: str,
    structured_value: dict[str, object] | None = None,
    location_id: uuid.UUID | None = None,
    expires_at: datetime | None = None,
    next_review_at: datetime | None = None,
    source_notes: str | None = None,
    evidence_ids: list[uuid.UUID] | None = None,
    ai_generated: bool = False,
) -> Fact:
    """Create a new draft Fact and record immutable FactVersion #1. Never auto-verifies."""
    set_tenant_rls_context(db, tenant_id)
    normalized_cat = normalize_fact_category(category)
    if not fact_key.strip() or not fact_value.strip():
        raise FactVaultError("fact_key and fact_value are required.")

    fact = Fact(
        tenant_id=tenant_id,
        business_id=business_id,
        category=normalized_cat,
        fact_key=fact_key.strip(),
        fact_value=fact_value.strip(),
        structured_value=structured_value,
        location_id=location_id,
        verification_status="draft",
        current_version=1,
        expires_at=expires_at,
        next_review_at=next_review_at,
        created_by_user_id=actor_user_id,
        ai_generated=ai_generated,
        source_notes=source_notes,
    )
    db.add(fact)
    db.flush()

    ev_snapshot = _attach_evidence_links(
        db, tenant_id=tenant_id, fact_id=fact.id, evidence_ids=evidence_ids or []
    )

    version = FactVersion(
        tenant_id=tenant_id,
        fact_id=fact.id,
        version_number=1,
        fact_key=fact.fact_key,
        category=fact.category,
        previous_value=None,
        new_value=fact.fact_value,
        previous_structured_value=None,
        new_structured_value=fact.structured_value,
        verification_status_at_version=fact.verification_status,
        change_reason="Initial fact creation" + (" (AI-assisted draft)" if ai_generated else ""),
        changed_by_user_id=actor_user_id,
        evidence_ids_snapshot=ev_snapshot,
    )
    db.add(version)
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="fact.created",
        resource_type="fact",
        resource_id=str(fact.id),
        details={
            "business_id": str(business_id),
            "category": category,
            "fact_key": fact.fact_key,
            "version": 1,
            "ai_generated": ai_generated,
        },
    )
    return fact


def update_fact(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    fact_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    change_reason: str,
    fact_value: str | None = None,
    structured_value: dict[str, object] | None = None,
    category: str | None = None,
    location_id: uuid.UUID | None = None,
    expires_at: datetime | None = None,
    next_review_at: datetime | None = None,
    source_notes: str | None = None,
    evidence_ids: list[uuid.UUID] | None = None,
) -> Fact:
    """Update a Fact while preserving immutable FactVersion history."""
    set_tenant_rls_context(db, tenant_id)
    if not change_reason.strip():
        raise FactVaultError("change_reason is required when updating a fact.")

    fact = get_fact(db, tenant_id=tenant_id, fact_id=fact_id)
    if fact is None:
        raise FactVaultError("Fact not found.")

    prev_val = fact.fact_value
    prev_struct = fact.structured_value
    value_changed = False

    if category is not None:
        fact.category = normalize_fact_category(category)
    if fact_value is not None and fact_value.strip() != fact.fact_value:
        fact.fact_value = fact_value.strip()
        value_changed = True
    if structured_value is not None and structured_value != fact.structured_value:
        fact.structured_value = structured_value
        value_changed = True
    if location_id is not None:
        fact.location_id = location_id
    if expires_at is not None:
        fact.expires_at = expires_at
    if next_review_at is not None:
        fact.next_review_at = next_review_at
    if source_notes is not None:
        fact.source_notes = source_notes

    if evidence_ids:
        _attach_evidence_links(db, tenant_id=tenant_id, fact_id=fact.id, evidence_ids=evidence_ids)

    # Editing a verified fact's value requires re-verification; never silently keep verified status
    if value_changed and fact.verification_status == "verified":
        fact.verification_status = "needs_review"

    fact.current_version += 1
    db.flush()

    from core.agent_layer.read_service import invalidate_agent_read_cache

    invalidate_agent_read_cache(tenant_id, fact.business_id)

    all_ev_ids = [
        str(eid)
        for eid in db.scalars(
            select(FactSource.evidence_record_id).where(
                FactSource.tenant_id == tenant_id,
                FactSource.fact_id == fact.id,
            )
        ).all()
    ]

    db.add(
        FactVersion(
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
            change_reason=change_reason.strip(),
            changed_by_user_id=actor_user_id,
            evidence_ids_snapshot=all_ev_ids,
        )
    )
    db.flush()

    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        event_type="fact.updated",
        resource_type="fact",
        resource_id=str(fact.id),
        details={
            "version": fact.current_version,
            "change_reason": change_reason.strip(),
            "verification_status": fact.verification_status,
        },
    )
    return fact


def list_facts(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    business_id: uuid.UUID,
    category: str | None = None,
    verification_status: str | None = None,
    location_id: uuid.UUID | None = None,
    search: str | None = None,
    sort_by: str = "updated_at",
    sort_dir: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> list[Fact]:
    set_tenant_rls_context(db, tenant_id)
    stmt = select(Fact).where(Fact.tenant_id == tenant_id, Fact.business_id == business_id)
    if category:
        stmt = stmt.where(Fact.category == category)
    if verification_status:
        stmt = stmt.where(Fact.verification_status == verification_status)
    if location_id:
        stmt = stmt.where(Fact.location_id == location_id)
    if search:
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(Fact.fact_key.ilike(pattern) | Fact.fact_value.ilike(pattern))

    order_col = {
        "updated_at": Fact.updated_at,
        "created_at": Fact.created_at,
        "fact_key": Fact.fact_key,
        "category": Fact.category,
    }.get(sort_by, Fact.updated_at)
    stmt = stmt.order_by(order_col.asc() if sort_dir == "asc" else order_col.desc())
    stmt = stmt.limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


def get_fact(db: Session, *, tenant_id: uuid.UUID, fact_id: uuid.UUID) -> Fact | None:
    set_tenant_rls_context(db, tenant_id)
    return db.scalar(select(Fact).where(Fact.tenant_id == tenant_id, Fact.id == fact_id))


def list_fact_evidence(
    db: Session, *, tenant_id: uuid.UUID, fact_id: uuid.UUID
) -> list[EvidenceRecord]:
    set_tenant_rls_context(db, tenant_id)
    stmt = (
        select(EvidenceRecord)
        .join(FactSource, FactSource.evidence_record_id == EvidenceRecord.id)
        .where(FactSource.tenant_id == tenant_id, FactSource.fact_id == fact_id)
        .order_by(EvidenceRecord.collected_at.desc())
    )
    return list(db.scalars(stmt).all())


def list_fact_versions(
    db: Session, *, tenant_id: uuid.UUID, fact_id: uuid.UUID
) -> list[FactVersion]:
    set_tenant_rls_context(db, tenant_id)
    stmt = (
        select(FactVersion)
        .where(FactVersion.tenant_id == tenant_id, FactVersion.fact_id == fact_id)
        .order_by(FactVersion.version_number.desc())
    )
    return list(db.scalars(stmt).all())


def get_fact_history(
    db: Session, *, tenant_id: uuid.UUID, fact_id: uuid.UUID
) -> dict[str, Any]:
    """Return complete versions, verification reviews, change proposals, and audit events."""
    set_tenant_rls_context(db, tenant_id)
    versions = list_fact_versions(db, tenant_id=tenant_id, fact_id=fact_id)
    reviews = list(
        db.scalars(
            select(VerificationReview)
            .where(VerificationReview.tenant_id == tenant_id, VerificationReview.fact_id == fact_id)
            .order_by(VerificationReview.submitted_at.desc())
        ).all()
    )
    changes = list(
        db.scalars(
            select(FactChange)
            .where(FactChange.tenant_id == tenant_id, FactChange.fact_id == fact_id)
            .order_by(FactChange.created_at.desc())
        ).all()
    )
    audits = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.tenant_id == tenant_id, AuditEvent.resource_id == str(fact_id))
            .order_by(AuditEvent.created_at.desc())
        ).all()
    )
    return {
        "versions": versions,
        "verifications": reviews,
        "changes": changes,
        "audit_events": audits,
    }
