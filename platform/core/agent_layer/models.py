"""Phase 4 ORM models: Agent Read Layer credentials/logs and Test Lab configs/runs/results."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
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


def utcnow() -> datetime:
    return datetime.now(UTC)


class AgentCredential(Base):
    """Hashed API credential for external AI agents reading verified facts."""

    __tablename__ = "agent_credentials"
    __table_args__ = (
        UniqueConstraint("key_hash", name="uq_agent_credentials_key_hash"),
        UniqueConstraint("tenant_id", "id", name="uq_agent_credentials_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_agent_credentials_tenant", ondelete="CASCADE"
        ),
        Index("ix_agent_credentials_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(24), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AgentAccessLog(Base):
    """Audit log of external agent read requests."""

    __tablename__ = "agent_access_logs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name="fk_agent_access_logs_tenant", ondelete="CASCADE"
        ),
        Index("ix_agent_access_logs_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    credential_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    endpoint: Mapped[str] = mapped_column(String(255), nullable=False)
    http_method: Mapped[str] = mapped_column(String(16), nullable=False, default="GET")
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    fact_count_returned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    requested_categories: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class TestLabConfig(Base):
    """Reusable Test Lab scenario configuration for evaluating agent accuracy against verified facts."""

    __tablename__ = "test_lab_configs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_test_lab_configs_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_test_lab_configs_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_test_lab_configs_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    fact_categories: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    questions: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    max_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class TestLabRun(Base):
    """Persistent execution record of a Test Lab configuration."""

    __tablename__ = "test_lab_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_test_lab_runs_tenant_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_test_lab_runs_tenant_idem"),
        ForeignKeyConstraint(
            ["tenant_id", "config_id"],
            ["test_lab_configs.tenant_id", "test_lab_configs.id"],
            name="fk_test_lab_runs_tenant_config",
            ondelete="CASCADE",
        ),
        Index("ix_test_lab_runs_tenant_biz_created", "tenant_id", "business_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    config_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overall_accuracy_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    fact_coverage_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_cost_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_basis: Mapped[str] = mapped_column(String(32), nullable=False, default="unavailable")
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class TestLabResult(Base):
    """Per-question evaluation result traceable to verified facts and raw agent output."""

    __tablename__ = "test_lab_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            ["test_lab_runs.tenant_id", "test_lab_runs.id"],
            name="fk_test_lab_results_tenant_run",
            ondelete="CASCADE",
        ),
        Index("ix_test_lab_results_tenant_run", "tenant_id", "run_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    question_id: Mapped[str] = mapped_column(String(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    expected_fact_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    expected_facts_snapshot: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    agent_response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="failed")
    correctness_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    coverage_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    matched_facts: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    missing_facts: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    contradictions: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    unsupported_claims: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    evaluation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluator_type: Mapped[str] = mapped_column(
        String(64), nullable=False, default="deterministic_fact_matcher"
    )
    provider_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
