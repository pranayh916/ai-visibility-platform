"""Phase 1 Milestone D: Technical Website Auditor (P1-08) and Share-of-Answers (P1-09).

Revision ID: 0005_p1_tech_audit_and_soa
Revises: 0004_p1_claims_and_calib
Create Date: 2026-12-08 17:40:00

Rollback Note:
    Running `alembic downgrade 0004_p1_claims_and_calib` drops the RLS policies
    and drops the three Milestone D tables (`share_of_answers_reports`,
    `technical_findings`, `technical_audit_runs`).
    All Phase 0, Milestone A, Milestone B, and Milestone C tables remain untouched.
"""

from __future__ import annotations

from alembic import op

from core.audits.models import ShareOfAnswersReport, TechnicalAuditRun, TechnicalFinding

revision: str = "0005_p1_tech_audit_and_soa"
down_revision: str | None = "0004_p1_claims_and_calib"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

NEW_TABLES = (
    TechnicalAuditRun.__table__,
    TechnicalFinding.__table__,
    ShareOfAnswersReport.__table__,
)

NEW_RLS_TABLE_NAMES = (
    "technical_audit_runs",
    "technical_findings",
    "share_of_answers_reports",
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
