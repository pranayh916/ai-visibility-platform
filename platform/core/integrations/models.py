"""SQLAlchemy 2 models for P1-01 (GSC), P1-02 (RE2 labels), and P1-03 (AI clicks)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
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


class IntegrationConnection(Base):
    """Tenant-scoped external integration connection (e.g., Google Search Console)."""

    __tablename__ = "integration_connections"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_integration_connections_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "business_id",
            "kind",
            name="uq_integration_connections_tenant_biz_kind",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_integration_connections_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_integration_connections_tenant_kind", "tenant_id", "kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # gsc
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="disconnected"
    )  # connected | mock_connected | expired | error | disconnected
    auth_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")  # oauth | mock
    scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    selected_property_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    available_properties: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_cursor: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    data_completeness: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unavailable"
    )  # complete | partial | unavailable
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class GscSearchMetric(Base):
    """90-day Google Search Console Search Analytics rows (query + landing page)."""

    __tablename__ = "gsc_search_metrics"
    __table_args__ = (
        UniqueConstraint("tenant_id", "connection_id", "row_hash", name="uq_gsc_metrics_row"),
        ForeignKeyConstraint(
            ["tenant_id", "connection_id"],
            ["integration_connections.tenant_id", "integration_connections.id"],
            name="fk_gsc_metrics_tenant_connection",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_gsc_metrics_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_gsc_metrics_tenant_biz_date", "tenant_id", "business_id", "metric_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    connection_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    property_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    metric_date: Mapped[date] = mapped_column(Date, nullable=False)
    query: Mapped[str] = mapped_column(String(1024), nullable=False)
    landing_page: Mapped[str] = mapped_column(String(2048), nullable=False)
    row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    clicks: Mapped[int] = mapped_column(Integer, nullable=False)
    impressions: Mapped[int] = mapped_column(Integer, nullable=False)
    ctr: Mapped[float] = mapped_column(Float, nullable=False)
    position: Mapped[float] = mapped_column(Float, nullable=False)
    data_completeness: Mapped[str] = mapped_column(String(32), nullable=False, default="complete")
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class QueryLabelRule(Base):
    """Configurable RE2-compatible classification rule per tenant."""

    __tablename__ = "query_label_rules"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "rule_version",
            "label_name",
            name="uq_query_label_rules_version_label",
        ),
        Index("ix_query_label_rules_tenant_version", "tenant_id", "rule_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False)
    label_name: Mapped[str] = mapped_column(String(32), nullable=False)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    excluding_regex: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class QueryClassification(Base):
    """Stored RE2 query classification results with review/correction support."""

    __tablename__ = "query_classifications"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "business_id",
            "query_hash",
            "rule_version",
            name="uq_query_classifications_biz_query_ver",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_query_classifications_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_query_classifications_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    query_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    labels: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    excluded_by_brand: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="auto"
    )  # auto | reviewed | corrected
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AiClickImport(Base):
    """Versioned AI clicks / AI query group ingestion batch (CSV or official API)."""

    __tablename__ = "ai_click_imports"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_ai_click_imports_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "business_id",
            "content_sha256",
            "import_version",
            name="uq_ai_click_imports_dedup",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_ai_click_imports_tenant_business",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "evidence_object_id"],
            ["evidence_objects.tenant_id", "evidence_objects.id"],
            name="fk_ai_click_imports_tenant_evidence",
            ondelete="SET NULL",
        ),
        Index("ix_ai_click_imports_tenant_biz", "tenant_id", "business_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="csv_upload"
    )  # csv_upload | official_api
    import_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    column_mapping: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_object_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AiClickRow(Base):
    """Ingested AI click/query-group row preserving missing/unavailable/suppressed states."""

    __tablename__ = "ai_click_rows"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["ai_click_imports.tenant_id", "ai_click_imports.id"],
            name="fk_ai_click_rows_tenant_import",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "business_id"],
            ["businesses.tenant_id", "businesses.id"],
            name="fk_ai_click_rows_tenant_business",
            ondelete="CASCADE",
        ),
        Index("ix_ai_click_rows_tenant_import", "tenant_id", "import_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    import_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    query_group: Mapped[str] = mapped_column(String(512), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metric_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ai_clicks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_clicks_state: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # present | missing | unavailable | suppressed
    impressions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    impressions_state: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # present | missing | unavailable | suppressed
    raw_row: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
