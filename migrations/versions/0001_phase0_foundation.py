"""Phase 0 Foundation Schema, Seed RBAC Roles/Permissions, and PostgreSQL RLS Policies.

Revision ID: 0001_phase0_foundation
Revises: None
Create Date: 2026-12-08

Rollback Notes:
- `alembic downgrade base` drops all RLS policies, disables RLS, drops all Phase 0 tables
  in reverse dependency order, and drops the `app_current_tenant_id()` helper function.
- WARNING: Downgrading destroys all data in Phase 0 tables. Take a logical backup
  (`pg_dump`) before running downgrade in staging or production.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

from core.db import Base
import core.models  # noqa: F401

revision = "0001_phase0_foundation"
down_revision = None
branch_labels = None
depends_on = None

# Tables with strict tenant_id isolation enforced via PostgreSQL RLS
RLS_TENANT_TABLES = (
    "audit_events",
    "idempotency_keys",
    "businesses",
    "business_locations",
    "business_websites",
    "evidence_objects",
    "evidence_records",
    "facts",
    "fact_sources",
    "outbox_events",
    "job_runs",
    "cost_records",
)

SEED_ROLES = [
    {"name": "owner", "description": "Full tenant control including membership and billing management"},
    {"name": "admin", "description": "Manage businesses, integrations, audits, and members"},
    {"name": "member", "description": "Create and manage businesses and run audits"},
    {"name": "viewer", "description": "Read-only access to tenant resources"},
]

SEED_PERMISSIONS = [
    {"code": "tenant:read", "description": "Read tenant profile and settings"},
    {"code": "tenant:manage", "description": "Update tenant settings and manage members"},
    {"code": "business:read", "description": "View businesses, locations, and websites"},
    {"code": "business:write", "description": "Create and update businesses"},
    {"code": "evidence:read", "description": "View evidence records and objects"},
    {"code": "evidence:write", "description": "Upload and record evidence"},
    {"code": "job:read", "description": "View background job runs"},
    {"code": "job:write", "description": "Trigger background jobs"},
    {"code": "integration:read", "description": "View integration connection status"},
]

SEED_ROLE_PERMISSIONS = [
    # Owner: all permissions
    ("owner", "tenant:read"),
    ("owner", "tenant:manage"),
    ("owner", "business:read"),
    ("owner", "business:write"),
    ("owner", "evidence:read"),
    ("owner", "evidence:write"),
    ("owner", "job:read"),
    ("owner", "job:write"),
    ("owner", "integration:read"),
    # Admin
    ("admin", "tenant:read"),
    ("admin", "tenant:manage"),
    ("admin", "business:read"),
    ("admin", "business:write"),
    ("admin", "evidence:read"),
    ("admin", "evidence:write"),
    ("admin", "job:read"),
    ("admin", "job:write"),
    ("admin", "integration:read"),
    # Member
    ("member", "tenant:read"),
    ("member", "business:read"),
    ("member", "business:write"),
    ("member", "evidence:read"),
    ("member", "evidence:write"),
    ("member", "job:read"),
    ("member", "job:write"),
    ("member", "integration:read"),
    # Viewer
    ("viewer", "tenant:read"),
    ("viewer", "business:read"),
    ("viewer", "evidence:read"),
    ("viewer", "job:read"),
    ("viewer", "integration:read"),
]


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    # Seed standard RBAC roles and permissions
    roles_table = sa.table(
        "roles",
        sa.column("name", sa.String),
        sa.column("description", sa.String),
    )
    permissions_table = sa.table(
        "permissions",
        sa.column("code", sa.String),
        sa.column("description", sa.String),
    )
    role_permissions_table = sa.table(
        "role_permissions",
        sa.column("role_name", sa.String),
        sa.column("permission_code", sa.String),
    )
    op.bulk_insert(roles_table, SEED_ROLES)
    op.bulk_insert(permissions_table, SEED_PERMISSIONS)
    op.bulk_insert(
        role_permissions_table,
        [{"role_name": r, "permission_code": p} for r, p in SEED_ROLE_PERMISSIONS],
    )

    # PostgreSQL Row-Level Security (P0-05)
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION app_current_tenant_id() RETURNS uuid AS $$
            DECLARE
                raw_val text;
            BEGIN
                raw_val := current_setting('app.current_tenant_id', true);
                IF raw_val IS NULL OR btrim(raw_val) = '' THEN
                    RETURN NULL;
                END IF;
                RETURN raw_val::uuid;
            END;
            $$ LANGUAGE plpgsql STABLE;
            """
        )

        for table_name in RLS_TENANT_TABLES:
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
        for table_name in reversed(RLS_TENANT_TABLES):
            op.execute(f"DROP POLICY IF EXISTS {table_name}_tenant_isolation ON {table_name};")
            op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY;")
        op.execute("DROP FUNCTION IF EXISTS app_current_tenant_id();")

    Base.metadata.drop_all(bind=bind)
