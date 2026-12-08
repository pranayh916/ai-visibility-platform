"""Phase 1 Milestone B: Prompt Panel Builder (P1-04) and AI Probe Scheduler (P1-05).

Revision ID: 0003_p1_panels_and_probes
Revises: 0002_p1_integrations_and_search
Create Date: 2026-12-08 17:20:00

Rollback Note:
    Running `alembic downgrade 0002_p1_integrations_and_search` drops the RLS
    policies and drops the five Milestone B tables (`ai_observations`,
    `audit_runs`, `probe_schedules`, `prompt_panel_items`, `prompt_panels`).
    All Phase 0 and Milestone A tables and data remain untouched.
"""

from __future__ import annotations

from alembic import op

from core.audits.models import (
    AiObservation,
    AuditRun,
    ProbeSchedule,
    PromptPanel,
    PromptPanelItem,
)

revision: str = "0003_p1_panels_and_probes"
down_revision: str | None = "0002_p1_integrations_and_search"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

NEW_TABLES = (
    PromptPanel.__table__,
    PromptPanelItem.__table__,
    ProbeSchedule.__table__,
    AuditRun.__table__,
    AiObservation.__table__,
)

NEW_RLS_TABLE_NAMES = (
    "prompt_panels",
    "prompt_panel_items",
    "probe_schedules",
    "audit_runs",
    "ai_observations",
)


def upgrade() -> None:
    bind = op.get_bind()
    for table in NEW_TABLES:
        table.create(bind=bind, checkfirst=True)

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
