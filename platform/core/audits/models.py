"""SQLAlchemy 2 models for P1-04 (Prompt Panels) and P1-05 (Probe Schedules & Audit Runs)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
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


class PromptPanel(Base):
    """Versioned 20-prompt panel per business per reporting period (P1-04)."""

    __tablename__ = "prompt_panels"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_prompt_panels_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "business_id",
            "reporting_period",
            "panel_version",
            name="uq_prompt_panels_biz_period_ver",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_prompt_panels_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_prompt_panels_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    panel_name: Mapped[str] = mapped_column(String(255), nullable=False)
    reporting_period: Mapped[str] = mapped_column(String(32), nullable=False)
    panel_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="draft"
    )  # draft | frozen | superseded
    trade_category: Mapped[str] = mapped_column(String(100), nullable=False)
    template_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    generation_metadata: Mapped[dict[str, object]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    parent_panel_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    frozen_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class PromptPanelItem(Base):
    """Individual prompt item inside a PromptPanel (positions 1..20)."""

    __tablename__ = "prompt_panel_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_prompt_panel_items_tenant_id"),
        UniqueConstraint("tenant_id", "panel_id", "position", name="uq_prompt_panel_items_pos"),
        ForeignKeyConstraint(
            ["tenant_id", "panel_id"],
            ["prompt_panels.tenant_id", "prompt_panels.id"],
            name="fk_prompt_panel_items_tenant_panel",
            ondelete="CASCADE",
        ),
        Index("ix_prompt_panel_items_tenant_panel", "tenant_id", "panel_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    panel_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_code: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # question | commercial | problem | long_tail
    journey_stage: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # awareness | consideration | decision | retention
    intent: Mapped[str] = mapped_column(String(64), nullable=False)
    location_context: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    is_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ProbeSchedule(Base):
    """Configurable recurring or one-shot AI probe schedule (P1-05)."""

    __tablename__ = "probe_schedules"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_probe_schedules_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_probe_schedules_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "panel_id"],
            ["prompt_panels.tenant_id", "prompt_panels.id"],
            name="fk_probe_schedules_tenant_panel",
            ondelete="CASCADE",
        ),
        Index("ix_probe_schedules_tenant_biz", "tenant_id", "business_id"),
        Index("ix_probe_schedules_due", "enabled", "status", "next_run_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    panel_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    providers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    frequency: Mapped[str] = mapped_column(
        String(32), nullable=False, default="daily"
    )  # once | daily | weekly | interval_hours
    interval_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    repeated_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    execution_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="live")
    monthly_budget_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="active"
    )  # active | paused | cancelled
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    active_lock_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AuditRun(Base):
    """Execution record for a prompt-panel AI visibility audit (P1-05)."""

    __tablename__ = "audit_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_audit_runs_tenant_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_audit_runs_tenant_idempotency"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_audit_runs_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "panel_id"],
            ["prompt_panels.tenant_id", "prompt_panels.id"],
            name="fk_audit_runs_tenant_panel",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "schedule_id"],
            ["probe_schedules.tenant_id", "probe_schedules.id"],
            name="fk_audit_runs_tenant_schedule",
            ondelete="SET NULL",
        ),
        Index("ix_audit_runs_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    panel_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    panel_version: Mapped[int] = mapped_column(Integer, nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="live")
    providers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    repeated_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    budget_limit_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    spent_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="queued"
    )  # queued | running | completed | completed_with_errors | failed | budget_exceeded
    total_probes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_probes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_probes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_probes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    config_snapshot: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AiObservation(Base):
    """Individual AI probe observation linked to raw evidence and config snapshot (P1-05)."""

    __tablename__ = "ai_observations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_ai_observations_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "audit_run_id",
            "panel_item_id",
            "provider",
            "run_index",
            name="uq_ai_observations_dedup",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "audit_run_id"],
            ["audit_runs.tenant_id", "audit_runs.id"],
            name="fk_ai_observations_tenant_audit",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_ai_observations_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "panel_item_id"],
            ["prompt_panel_items.tenant_id", "prompt_panel_items.id"],
            name="fk_ai_observations_tenant_item",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_record_id"],
            ["evidence_records.tenant_id", "evidence_records.id"],
            name="fk_ai_observations_tenant_evidence",
            ondelete="SET NULL",
        ),
        Index("ix_ai_observations_tenant_audit", "tenant_id", "audit_run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    panel_item_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    panel_version: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    run_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    surface: Mapped[str] = mapped_column(String(32), nullable=False, default="api")
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # succeeded | failed | not_configured | budget_skipped
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    citations: Mapped[list[dict[str, str | None]]] = mapped_column(JSON, nullable=False, default=list)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_minor: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cost_basis: Mapped[str] = mapped_column(String(32), nullable=False, default="unavailable")
    config_snapshot: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    evidence_record_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ExtractedClaim(Base):
    """Structured brand, competitor, service, and factual claims extracted from AiObservation (P1-06)."""

    __tablename__ = "extracted_claims"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_extracted_claims_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "observation_id",
            "parser_version",
            name="uq_extracted_claims_obs_parser",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_extracted_claims_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "audit_run_id"],
            ["audit_runs.tenant_id", "audit_runs.id"],
            name="fk_extracted_claims_tenant_audit",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "observation_id"],
            ["ai_observations.tenant_id", "ai_observations.id"],
            name="fk_extracted_claims_tenant_obs",
            ondelete="CASCADE",
        ),
        Index("ix_extracted_claims_tenant_audit", "tenant_id", "audit_run_id"),
        Index("ix_extracted_claims_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    observation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    extraction_model: Mapped[str] = mapped_column(String(128), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False, default="claim_v1")
    target_brand_mentioned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    brand_role: Mapped[str] = mapped_column(
        String(64), nullable=False, default="not_mentioned"
    )  # recommended_provider | alternative_provider | comparison_option | mentioned_without_recommendation | not_mentioned
    competitor_mentions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    services_claimed: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    commercial_claims: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    factual_claims: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    citations: Mapped[list[dict[str, str | None]]] = mapped_column(JSON, nullable=False, default=list)
    source_spans: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    extraction_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="succeeded"
    )  # succeeded | failed | skipped_empty
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    adjudication_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="auto"
    )  # auto | reviewed | corrected
    adjudicated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    adjudicated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class CalibrationDataset(Base):
    """Versioned API-vs-consumer-surface calibration dataset (P1-07)."""

    __tablename__ = "calibration_datasets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_calibration_datasets_tenant_id"),
        UniqueConstraint("tenant_id", "name", "version", name="uq_calibration_datasets_name_ver"),
        Index("ix_calibration_datasets_tenant", "tenant_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    provenance: Mapped[str] = mapped_column(
        String(64), nullable=False, default="synthetic_sample"
    )  # synthetic_sample | permitted_consumer_sample | human_reviewed
    independently_human_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class CalibrationPair(Base):
    """Paired API vs consumer-surface observation record inside a CalibrationDataset (P1-07)."""

    __tablename__ = "calibration_pairs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_calibration_pairs_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "dataset_id"],
            ["calibration_datasets.tenant_id", "calibration_datasets.id"],
            name="fk_calibration_pairs_tenant_dataset",
            ondelete="CASCADE",
        ),
        Index("ix_calibration_pairs_tenant_dataset", "tenant_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    panel_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    observed_on: Mapped[date] = mapped_column(Date, nullable=False)
    api_observation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    consumer_observation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    api_brand_mentioned: Mapped[bool] = mapped_column(Boolean, nullable=False)
    consumer_brand_mentioned: Mapped[bool] = mapped_column(Boolean, nullable=False)
    api_brand_role: Mapped[str] = mapped_column(String(64), nullable=False)
    consumer_brand_role: Mapped[str] = mapped_column(String(64), nullable=False)
    agreement_match: Mapped[bool] = mapped_column(Boolean, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="synthetic_unreviewed"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class TechnicalAuditRun(Base):
    """Technical website audit run (P1-08) using SSRF-safe SecureWebsiteFetcher."""

    __tablename__ = "technical_audit_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_technical_audit_runs_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_technical_audit_runs_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_technical_audit_runs_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    website_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="completed"
    )  # completed | completed_with_errors | failed
    pages_scanned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    robots_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    robots_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bot_policies: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    sitemap_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    json_ld_types: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    visible_qa_present: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    important_pages: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    summary_json: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    evidence_record_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    crawled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class TechnicalFinding(Base):
    """Individual technical finding from a TechnicalAuditRun (P1-08)."""

    __tablename__ = "technical_findings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_technical_findings_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "technical_audit_id"],
            ["technical_audit_runs.tenant_id", "technical_audit_runs.id"],
            name="fk_technical_findings_tenant_audit",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_technical_findings_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_technical_findings_tenant_state", "tenant_id", "state"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    technical_audit_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    affected_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    check_name: Mapped[str] = mapped_column(String(128), nullable=False)
    result_status: Mapped[str] = mapped_column(String(16), nullable=False)  # pass | warning | fail
    severity: Mapped[str] = mapped_column(String(16), nullable=False)  # info | warning | error
    state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open"
    )  # open | resolved | dismissed
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_record_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ShareOfAnswersReport(Base):
    """Persisted deterministic Share-of-Answers report with clustered intervals (P1-09)."""

    __tablename__ = "share_of_answers_reports"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_soa_reports_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_soa_reports_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_soa_reports_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reporting_period: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    target_brand_name: Mapped[str] = mapped_column(String(255), nullable=False)
    total_observations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    eligible_observations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_prompts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    repeated_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exclusions_json: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)
    brand_mention_share: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    recommendation_share: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    competitor_shares: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    provider_breakdown: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    methodology: Mapped[str] = mapped_column(Text, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Scorecard(Base):
    """Persisted AI Visibility Scorecard & PDF artifact metadata (P1-10)."""

    __tablename__ = "scorecards"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_scorecards_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_scorecards_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "pdf_evidence_object_id"],
            ["evidence_objects.tenant_id", "evidence_objects.id"],
            name="fk_scorecards_tenant_pdf_obj",
            ondelete="SET NULL",
        ),
        Index("ix_scorecards_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    audit_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    soa_report_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    technical_audit_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    business_name: Mapped[str] = mapped_column(String(255), nullable=False)
    reporting_period: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    overall_summary: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    scorecard_payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    pdf_evidence_object_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    pdf_byte_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ShareLink(Base):
    """Revocable, expiring public share link storing only SHA-256 token_hash (P1-11)."""

    __tablename__ = "share_links"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_share_links_tenant_id"),
        UniqueConstraint("token_hash", name="uq_share_links_token_hash"),
        ForeignKeyConstraint(
            ["tenant_id", "scorecard_id"],
            ["scorecards.tenant_id", "scorecards.id"],
            name="fk_share_links_tenant_scorecard",
            ondelete="CASCADE",
        ),
        Index("ix_share_links_tenant_scorecard", "tenant_id", "scorecard_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    scorecard_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
