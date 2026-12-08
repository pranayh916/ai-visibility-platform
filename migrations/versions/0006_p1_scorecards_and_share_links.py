"""Phase 1 Milestone E: Scorecards & PDF Reports (P1-10) and Revocable Share Links (P1-11).

Revision ID: 0006_p1_scorecards_and_share
Revises: 0005_p1_tech_audit_and_soa
Create Date: 2026-12-08 17:55:00

Rollback Note:
    Running `alembic downgrade 0005_p1_tech_audit_and_soa` drops the
    `resolve_public_share_link` function, drops RLS policies, and drops
    `share_links` and `scorecards`. All Phase 0 and Milestones A-D tables
    and data remain untouched.
"""

from __future__ import annotations

from alembic import op

from core.audits.models import Scorecard, ShareLink

revision: str = "0006_p1_scorecards_and_share"
down_revision: str | None = "0005_p1_tech_audit_and_soa"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

NEW_TABLES = (
    Scorecard.__table__,
    ShareLink.__table__,
)

NEW_RLS_TABLE_NAMES = (
    "scorecards",
    "share_links",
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

        # Allow exact-hash lookup only when app.share_lookup_hash is set by resolve_public_share_link
        op.execute("DROP POLICY IF EXISTS share_links_public_token_lookup ON share_links;")
        op.execute(
            """
            CREATE POLICY share_links_public_token_lookup ON share_links
            FOR SELECT
            USING (
                NULLIF(current_setting('app.share_lookup_hash', true), '') IS NOT NULL
                AND token_hash = current_setting('app.share_lookup_hash', true)
            );
            """
        )

        # Security-definer lookup by SHA-256 token_hash for unauthenticated public share endpoint
        op.execute(
            """
            CREATE OR REPLACE FUNCTION resolve_public_share_link(p_token_hash text)
            RETURNS TABLE (
                id uuid,
                tenant_id uuid,
                scorecard_id uuid,
                expires_at timestamptz,
                revoked_at timestamptz
            ) AS $$
            BEGIN
                PERFORM set_config('app.share_lookup_hash', p_token_hash, true);
                RETURN QUERY
                SELECT s.id, s.tenant_id, s.scorecard_id, s.expires_at, s.revoked_at
                FROM share_links s
                WHERE s.token_hash = p_token_hash
                LIMIT 1;
                PERFORM set_config('app.share_lookup_hash', '', true);
            END;
            $$ LANGUAGE plpgsql SECURITY DEFINER VOLATILE;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS resolve_public_share_link(text);")
        op.execute("DROP POLICY IF EXISTS share_links_public_token_lookup ON share_links;")
        for table_name in reversed(NEW_RLS_TABLE_NAMES):
            op.execute(f"DROP POLICY IF EXISTS {table_name}_tenant_isolation ON {table_name};")
            op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY;")

    for table in reversed(NEW_TABLES):
        table.drop(bind=bind, checkfirst=True)
