"""Phase 1 Milestone A: GSC integration, RE2 query classification, and AI clicks ingestion.

Revision ID: 0002_p1_integrations_and_search
Revises: 0001_phase0_foundation
Create Date: 2026-12-08 16:50:00

Rollback Note:
    Running `alembic downgrade 0001_phase0_foundation` drops the RLS policies,
    drops the six Milestone A tables (`ai_click_rows`, `ai_click_imports`,
    `query_classifications`, `query_label_rules`, `gsc_search_metrics`,
    `integration_connections`), and removes the `integration:write` permission.
    All Phase 0 tables and data remain untouched.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from core.integrations.models import (
    AiClickImport,
    AiClickRow,
    GscSearchMetric,
    IntegrationConnection,
    QueryClassification,
    QueryLabelRule,
)

revision: str = "0002_p1_integrations_and_search"
down_revision: str | None = "0001_phase0_foundation"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

NEW_TABLES = (
    IntegrationConnection.__table__,
    GscSearchMetric.__table__,
    QueryLabelRule.__table__,
    QueryClassification.__table__,
    AiClickImport.__table__,
    AiClickRow.__table__,
)

NEW_RLS_TABLE_NAMES = (
    "integration_connections",
    "gsc_search_metrics",
    "query_label_rules",
    "query_classifications",
    "ai_click_imports",
    "ai_click_rows",
)


def upgrade() -> None:
    bind = op.get_bind()
    for table in NEW_TABLES:
        table.create(bind=bind, checkfirst=True)

    # Seed integration:write permission for owner, admin, member
    op.execute(
        sa.text(
            "INSERT INTO permissions (code, description) VALUES ('integration:write', 'Connect and sync integrations') "
            "ON CONFLICT (code) DO NOTHING"
        )
    )
    for role_name in ("owner", "admin", "member"):
        op.execute(
            sa.text(
                "INSERT INTO role_permissions (role_name, permission_code) "
                "VALUES (:role_name, 'integration:write') ON CONFLICT DO NOTHING"
            ).bindparams(role_name=role_name)
        )

    if bind.dialect.name == "postgresql":
        for table_name in NEW_RLS_TABLE_NAMES:
            op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY;")
            op.execute(
                f"""
                CREATE POLICY {table_name}_tenant_isolation ON {table_name}
                USING (tenant_id = app_current_tenant_id())
                WITH CHECK (tenant_id = app_current_tenant_id());
                """
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table_name in reversed(NEW_RLS_TABLE_NAMES):
            op.execute(f"DROP POLICY IF EXISTS {table_name}_tenant_isolation ON {table_name};")
            op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY;")

    for table in reversed(NEW_TABLES):
        table.drop(bind=bind, checkfirst=True)

    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_code = 'integration:write'"))
    op.execute(sa.text("DELETE FROM permissions WHERE code = 'integration:write'"))
