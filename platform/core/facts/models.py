"""Phase 2 Business Fact Vault, Versioning, Verification, Claims Link, Findings, and Verified Fixes models."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base
from core.identity.models import utcnow


class Fact(Base):
    """Canonical business fact stored in the Fact Vault (extended from Phase 0)."""

    __tablename__ = "facts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_facts_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_facts_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_facts_tenant_business", "tenant_id", "business_id"),
        Index("ix_facts_tenant_category_status", "tenant_id", "category", "verification_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_key: Mapped[str] = mapped_column(String(128), nullable=False)
    fact_value: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="draft"
    )  # draft | pending_verification | verified | rejected | needs_review | expired | disputed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    # Phase 2 additive columns
    category: Mapped[str] = mapped_column(
        String(64), nullable=False, default="identity"
    )  # identity | contact | location | products_services | policies | additional
    location_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("business_locations.id", ondelete="SET NULL"), nullable=True
    )
    structured_value: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ai_generated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FactSource(Base):
    """Links a Fact to supporting EvidenceRecord(s)."""

    __tablename__ = "fact_sources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_fact_sources_tenant_fact",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_record_id"],
            ["evidence_records.tenant_id", "evidence_records.id"],
            name="fk_fact_sources_tenant_evidence",
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "fact_id", "evidence_record_id", name="uq_fact_source_link"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_record_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FactVersion(Base):
    """Immutable historical snapshot of a Fact on every creation, edit, or applied fix (Module D)."""

    __tablename__ = "fact_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "fact_id", "version_number", name="uq_fact_versions_num"),
        ForeignKeyConstraint(
            ["tenant_id", "fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_fact_versions_tenant_fact",
            ondelete="CASCADE",
        ),
        Index("ix_fact_versions_tenant_fact", "tenant_id", "fact_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    fact_key: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str] = mapped_column(Text, nullable=False)
    previous_structured_value: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    new_structured_value: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    verification_status_at_version: Mapped[str] = mapped_column(String(32), nullable=False)
    change_reason: Mapped[str] = mapped_column(Text, nullable=False)
    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    evidence_ids_snapshot: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class VerificationReview(Base):
    """Human verification workflow request and decision record for a Fact (Module C)."""

    __tablename__ = "verification_reviews"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_verification_reviews_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_verification_reviews_tenant_fact",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_verification_reviews_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_verification_reviews_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending"
    )  # pending | approved | rejected | changes_requested
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ClaimFactLink(Base):
    """Connects Phase 1 ExtractedClaim to Phase 2 Fact and supporting EvidenceRecord (Module E)."""

    __tablename__ = "claim_fact_links"
    __table_args__ = (
        UniqueConstraint("tenant_id", "extracted_claim_id", "fact_id", name="uq_claim_fact_link"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_claim_fact_links_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "extracted_claim_id"],
            ["extracted_claims.tenant_id", "extracted_claims.id"],
            name="fk_claim_fact_links_tenant_claim",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_claim_fact_links_tenant_fact",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_record_id"],
            ["evidence_records.tenant_id", "evidence_records.id"],
            name="fk_claim_fact_links_tenant_evidence",
            ondelete="SET NULL",
        ),
        Index("ix_claim_fact_links_tenant_business", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    extracted_claim_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_record_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    claim_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="under_review"
    )  # draft | submitted | under_review | supported | unsupported | rejected | archived
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class BusinessFinding(Base):
    """Evidence-backed discrepancy, staleness, or missing-fact finding (Module E)."""

    __tablename__ = "business_findings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_business_findings_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_business_findings_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "related_fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_business_findings_tenant_fact",
            ondelete="SET NULL",
        ),
        Index("ix_business_findings_tenant_business_status", "tenant_id", "business_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    related_fact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    finding_type: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(
        String(16), nullable=False, default="medium"
    )  # low | medium | high | critical
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="open"
    )  # open | in_progress | awaiting_review | resolved | dismissed
    detection_source: Mapped[str] = mapped_column(String(64), nullable=False, default="manual")
    recommended_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class FindingEvidence(Base):
    """Links a BusinessFinding to supporting EvidenceRecord(s)."""

    __tablename__ = "finding_evidence"
    __table_args__ = (
        UniqueConstraint("tenant_id", "finding_id", "evidence_record_id", name="uq_finding_evidence"),
        ForeignKeyConstraint(
            ["tenant_id", "finding_id"],
            ["business_findings.tenant_id", "business_findings.id"],
            name="fk_finding_evidence_tenant_finding",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_record_id"],
            ["evidence_records.tenant_id", "evidence_records.id"],
            name="fk_finding_evidence_tenant_evidence",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_record_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FactChange(Base):
    """Verified Fix / Change Management proposal for an existing business fact (Module F)."""

    __tablename__ = "fact_changes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_fact_changes_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_fact_changes_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_fact_changes_tenant_fact",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "related_finding_id"],
            ["business_findings.tenant_id", "business_findings.id"],
            name="fk_fact_changes_tenant_finding",
            ondelete="SET NULL",
        ),
        Index("ix_fact_changes_tenant_business_status", "tenant_id", "business_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    related_finding_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    existing_value: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_value: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_structured_value: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_review"
    )  # draft | pending_review | approved | rejected | applied | cancelled
    ai_suggested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approval_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    applied_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ChangeEvidence(Base):
    """Links a FactChange proposal to supporting EvidenceRecord(s)."""

    __tablename__ = "change_evidence"
    __table_args__ = (
        UniqueConstraint("tenant_id", "change_id", "evidence_record_id", name="uq_change_evidence"),
        ForeignKeyConstraint(
            ["tenant_id", "change_id"],
            ["fact_changes.tenant_id", "fact_changes.id"],
            name="fk_change_evidence_tenant_change",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_record_id"],
            ["evidence_records.tenant_id", "evidence_records.id"],
            name="fk_change_evidence_tenant_evidence",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    change_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_record_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
