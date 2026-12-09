"""Phase 3 Truth Sync & Drift Detection SQLAlchemy 2 models (all tenant-owned with PostgreSQL RLS)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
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


class TruthSource(Base):
    """Registered source monitored for business fact changes (Module A)."""

    __tablename__ = "truth_sources"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_truth_sources_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_truth_sources_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_truth_sources_tenant_business", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_ownership: Mapped[str] = mapped_column(String(64), nullable=False, default="business_owned")
    trust_classification: Mapped[str] = mapped_column(String(32), nullable=False, default="high")
    authority_scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    monitoring_frequency_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    http_etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    http_last_modified: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_successful_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SourceSnapshot(Base):
    """Immutable snapshot of normalized content fetched from a TruthSource (Module B)."""

    __tablename__ = "source_snapshots"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_source_snapshots_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "truth_source_id"],
            ["truth_sources.tenant_id", "truth_sources.id"],
            name="fk_source_snapshots_tenant_source",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_record_id"],
            ["evidence_records.tenant_id", "evidence_records.id"],
            name="fk_source_snapshots_tenant_evidence",
            ondelete="SET NULL",
        ),
        Index("ix_source_snapshots_tenant_source", "tenant_id", "truth_source_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    truth_source_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_record_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    http_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    http_etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    http_last_modified: Mapped[str | None] = mapped_column(String(255), nullable=True)
    changed_from_previous: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    extracted_facts_json: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SourceCheckRun(Base):
    """Execution log of a monitoring check against a TruthSource (Module B)."""

    __tablename__ = "source_check_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_source_check_runs_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "truth_source_id"],
            ["truth_sources.tenant_id", "truth_sources.id"],
            name="fk_source_check_runs_tenant_source",
            ondelete="CASCADE",
        ),
        Index("ix_source_check_runs_tenant_business", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    truth_source_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    http_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    observations_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    drifts_detected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MonitoringSchedule(Base):
    """Business-level monitoring configuration, pause/resume state, and drift thresholds."""

    __tablename__ = "monitoring_schedules"
    __table_args__ = (
        UniqueConstraint("tenant_id", "business_id", name="uq_monitoring_schedules_tenant_biz"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_monitoring_schedules_tenant_business",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    default_frequency_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    stale_review_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    min_confidence_for_drift: Mapped[float] = mapped_column(Float, nullable=False, default=0.65)
    critical_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    high_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    medium_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=40)
    notify_on_critical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_on_high: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_on_source_failure: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class FactObservation(Base):
    """Unverified observation discovered from a TruthSource or AI answer at a point in time (Module C)."""

    __tablename__ = "fact_observations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_fact_observations_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_fact_observations_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "related_fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_fact_observations_tenant_fact",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "truth_source_id"],
            ["truth_sources.tenant_id", "truth_sources.id"],
            name="fk_fact_observations_tenant_source",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "snapshot_id"],
            ["source_snapshots.tenant_id", "source_snapshots.id"],
            name="fk_fact_observations_tenant_snapshot",
            ondelete="SET NULL",
        ),
        Index("ix_fact_observations_tenant_business", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    related_fact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    truth_source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    fact_category: Mapped[str] = mapped_column(String(64), nullable=False, default="identity")
    fact_key: Mapped[str] = mapped_column(String(128), nullable=False)
    observed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    observation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False, default="deterministic_jsonld")
    ai_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unreviewed")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DriftRecord(Base):
    """Detected discrepancy between verified business truth and new source/AI observations (Module D)."""

    __tablename__ = "drift_records"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_drift_records_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_drift_records_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "fact_id"],
            ["facts.tenant_id", "facts.id"],
            name="fk_drift_records_tenant_fact",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "observation_id"],
            ["fact_observations.tenant_id", "fact_observations.id"],
            name="fk_drift_records_tenant_obs",
            ondelete="SET NULL",
        ),
        Index("ix_drift_records_tenant_business_status", "tenant_id", "business_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    observation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    fact_key: Mapped[str] = mapped_column(String(128), nullable=False)
    previous_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    newly_observed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_references: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    drift_category: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="medium")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="detected")
    recommended_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DriftEvidence(Base):
    """Links a DriftRecord to supporting EvidenceRecord(s)."""

    __tablename__ = "drift_evidence"
    __table_args__ = (
        UniqueConstraint("tenant_id", "drift_id", "evidence_record_id", name="uq_drift_evidence"),
        ForeignKeyConstraint(
            ["tenant_id", "drift_id"],
            ["drift_records.tenant_id", "drift_records.id"],
            name="fk_drift_evidence_tenant_drift",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_record_id"],
            ["evidence_records.tenant_id", "evidence_records.id"],
            name="fk_drift_evidence_tenant_evidence",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    drift_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    evidence_record_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class DriftScore(Base):
    """Transparent factor-by-factor explainable priority score for a DriftRecord (Module E)."""

    __tablename__ = "drift_scores"
    __table_args__ = (
        UniqueConstraint("tenant_id", "drift_id", name="uq_drift_scores_tenant_drift"),
        ForeignKeyConstraint(
            ["tenant_id", "drift_id"],
            ["drift_records.tenant_id", "drift_records.id"],
            name="fk_drift_scores_tenant_drift",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    drift_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    total_score: Mapped[int] = mapped_column(Integer, nullable=False)
    computed_severity: Mapped[str] = mapped_column(String(24), nullable=False)
    factors_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    formula_version: Mapped[str] = mapped_column(String(32), nullable=False, default="drift-score-v1")
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ReconciliationRecord(Base):
    """Human-reviewed reconciliation decision linking a DriftRecord to Phase 2 FactChange (Module F)."""

    __tablename__ = "reconciliation_records"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_reconciliation_records_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_reconciliation_records_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "drift_id"],
            ["drift_records.tenant_id", "drift_records.id"],
            name="fk_reconciliation_records_tenant_drift",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "fact_change_id"],
            ["fact_changes.tenant_id", "fact_changes.id"],
            name="fk_reconciliation_records_tenant_change",
            ondelete="SET NULL",
        ),
        Index("ix_reconciliation_records_tenant_business", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    drift_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    fact_change_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    reviewer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
