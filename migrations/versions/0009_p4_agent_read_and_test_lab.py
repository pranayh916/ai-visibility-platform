"""Phase 4: Agent Read Layer (Credentials & Access Logs) and Test Lab (Configs, Runs, Results).

Revision ID: 0009_p4_agent_read_and_test_lab
Revises: 0008_p3_truth_sync
Create Date: 2026-12-10 10:35:00

Rollback Note:
    Running `alembic downgrade 0008_p3_truth_sync` drops RLS policies and all 5
    Phase 4 tables (`test_lab_results`, `test_lab_runs`, `test_lab_configs`,
    `agent_access_logs`, `agent_credentials`). Phase 0–3 tables and data remain untouched.
"""

from __future__ import annotations

from alembic import op

from core.agent_layer.models import (
    AgentAccessLog,
    AgentCredential,
    TestLabConfig,
    TestLabResult,
    TestLabRun,
)

revision: str = "0009_p4_agent_read_and_test_lab"
down_revision: str | None = "0008_p3_truth_sync"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

NEW_TABLES = (
    AgentCredential.__table__,
    AgentAccessLog.__table__,
    TestLabConfig.__table__,
    TestLabRun.__table__,
    TestLabResult.__table__,
)

NEW_RLS_TABLE_NAMES = (
    "agent_credentials",
    "agent_access_logs",
    "test_lab_configs",
    "test_lab_runs",
    "test_lab_results",
)


def upgrade() -> None:
    bind = op.get_bind()
    for table in NEW_TABLES:
        table.create(bind=bind, checkfirst=True)

    if bind.dialect.name == "postgresql":
        for table_name in NEW_RLS_TABLE_NAMES:
            op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY;")
            op.execute(f"DROP POLICY IF EXISTS {table_name}_tenant_isolation ON {table_name};")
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
