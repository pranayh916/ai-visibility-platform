"""Phase 3: Truth Sync Registry, Automated Monitoring, Observations, Drift Detection, Scoring & Reconciliation.

Revision ID: 0008_p3_truth_sync
Revises: 0007_p2_fact_vault
Create Date: 2026-12-09 16:30:00

Rollback Note:
    Running `alembic downgrade 0007_p2_fact_vault` drops RLS policies and all 9
    Phase 3 tables (`reconciliation_records`, `drift_scores`, `drift_evidence`,
    `drift_records`, `fact_observations`, `monitoring_schedules`, `source_check_runs`,
    `source_snapshots`, `truth_sources`). Phase 0, Phase 1, and Phase 2 data remain untouched.
"""

from __future__ import annotations

from alembic import op

from core.truth_sync.models import (
    DriftEvidence,
    DriftRecord,
    DriftScore,
    FactObservation,
    MonitoringSchedule,
    ReconciliationRecord,
    SourceCheckRun,
    SourceSnapshot,
    TruthSource,
)

revision: str = "0008_p3_truth_sync"
down_revision: str | None = "0007_p2_fact_vault"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

NEW_TABLES = (
    TruthSource.__table__,
    SourceSnapshot.__table__,
    SourceCheckRun.__table__,
    MonitoringSchedule.__table__,
    FactObservation.__table__,
    DriftRecord.__table__,
    DriftEvidence.__table__,
    DriftScore.__table__,
    ReconciliationRecord.__table__,
)

NEW_RLS_TABLE_NAMES = (
    "truth_sources",
    "source_snapshots",
    "source_check_runs",
    "monitoring_schedules",
    "fact_observations",
    "drift_records",
    "drift_evidence",
    "drift_scores",
    "reconciliation_records",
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
