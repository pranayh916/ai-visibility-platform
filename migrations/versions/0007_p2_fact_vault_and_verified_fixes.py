"""Phase 2: Business Fact Vault, Versioning, Evidence Review, Verification, Findings, and Verified Fixes.

Revision ID: 0007_p2_fact_vault
Revises: 0006_p1_scorecards_and_share
Create Date: 2026-12-09 15:00:00

Rollback Note:
    Running `alembic downgrade 0006_p1_scorecards_and_share` drops RLS policies
    and the 7 Phase 2 tables (`change_evidence`, `fact_changes`, `finding_evidence`,
    `business_findings`, `claim_fact_links`, `verification_reviews`, `fact_versions`),
    removes the additive Phase 2 columns on `facts` and `evidence_records`, and
    removes the 4 Phase 2 RBAC permissions. All Phase 0 and Phase 1 tables and data
    remain untouched.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from core.facts.models import (
    BusinessFinding,
    ChangeEvidence,
    ClaimFactLink,
    FactChange,
    FactVersion,
    FindingEvidence,
    VerificationReview,
)

revision: str = "0007_p2_fact_vault"
down_revision: str | None = "0006_p1_scorecards_and_share"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

NEW_TABLES = (
    FactVersion.__table__,
    VerificationReview.__table__,
    ClaimFactLink.__table__,
    BusinessFinding.__table__,
    FindingEvidence.__table__,
    FactChange.__table__,
    ChangeEvidence.__table__,
)

NEW_RLS_TABLE_NAMES = (
    "fact_versions",
    "verification_reviews",
    "claim_fact_links",
    "business_findings",
    "finding_evidence",
    "fact_changes",
    "change_evidence",
)

PHASE2_PERMISSIONS = [
    ("fact:read", "View business facts, versions, findings, and changes"),
    ("fact:write", "Create and edit draft facts, submit verification requests, and propose changes"),
    ("fact:verify", "Approve or reject fact verification requests and evidence reviews"),
    ("change:approve", "Approve, reject, and apply proposed fact corrections"),
]

PHASE2_ROLE_PERMISSIONS = [
    ("owner", "fact:read"),
    ("owner", "fact:write"),
    ("owner", "fact:verify"),
    ("owner", "change:approve"),
    ("admin", "fact:read"),
    ("admin", "fact:write"),
    ("admin", "fact:verify"),
    ("admin", "change:approve"),
    ("member", "fact:read"),
    ("member", "fact:write"),
    ("viewer", "fact:read"),
]


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Additive columns on `facts`
    op.add_column("facts", sa.Column("category", sa.String(64), nullable=False, server_default="identity"))
    op.add_column(
        "facts",
        sa.Column("location_id", sa.Uuid(), sa.ForeignKey("business_locations.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("facts", sa.Column("structured_value", sa.JSON(), nullable=True))
    op.add_column("facts", sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("facts", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("facts", sa.Column("next_review_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "facts",
        sa.Column("created_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column(
        "facts",
        sa.Column("verified_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("facts", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("facts", sa.Column("ai_generated", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("facts", sa.Column("source_notes", sa.Text(), nullable=True))
    op.create_index("ix_facts_tenant_category_status", "facts", ["tenant_id", "category", "verification_status"])

    # 2. Additive columns on `evidence_records`
    op.add_column(
        "evidence_records",
        sa.Column("evidence_type", sa.String(64), nullable=False, server_default="document"),
    )
    op.add_column("evidence_records", sa.Column("source_name", sa.String(255), nullable=True))
    op.add_column("evidence_records", sa.Column("original_filename", sa.String(255), nullable=True))
    op.add_column(
        "evidence_records",
        sa.Column("uploaded_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("evidence_records", sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "evidence_records",
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="unverified"),
    )
    op.add_column(
        "evidence_records",
        sa.Column("reviewed_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column("evidence_records", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("evidence_records", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("evidence_records", sa.Column("notes", sa.Text(), nullable=True))

    # 3. Create 7 new Phase 2 tables
    for table in NEW_TABLES:
        table.create(bind=bind, checkfirst=True)

    # 4. Seed new RBAC permissions idempotently
    for code, desc in PHASE2_PERMISSIONS:
        op.execute(
            sa.text(
                "INSERT INTO permissions (code, description) VALUES (:code, :desc) "
                "ON CONFLICT (code) DO NOTHING"
            ).bindparams(code=code, desc=desc)
        )
    for role_name, perm_code in PHASE2_ROLE_PERMISSIONS:
        op.execute(
            sa.text(
                "INSERT INTO role_permissions (role_name, permission_code) VALUES (:r, :p) "
                "ON CONFLICT (role_name, permission_code) DO NOTHING"
            ).bindparams(r=role_name, p=perm_code)
        )

    # 5. Enforce PostgreSQL ENABLE + FORCE ROW LEVEL SECURITY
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

    for code, _ in PHASE2_PERMISSIONS:
        op.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_code = :code").bindparams(code=code)
        )
        op.execute(sa.text("DELETE FROM permissions WHERE code = :code").bindparams(code=code))

    for col in (
        "notes",
        "expires_at",
        "reviewed_at",
        "reviewed_by_user_id",
        "verification_status",
        "last_checked_at",
        "uploaded_by_user_id",
        "original_filename",
        "source_name",
        "evidence_type",
    ):
        op.drop_column("evidence_records", col)

    op.drop_index("ix_facts_tenant_category_status", table_name="facts")
    for col in (
        "source_notes",
        "ai_generated",
        "verified_at",
        "verified_by_user_id",
        "created_by_user_id",
        "next_review_at",
        "expires_at",
        "current_version",
        "structured_value",
        "location_id",
        "category",
    ):
        op.drop_column("facts", col)
