"""Phase 4: Add SECURITY DEFINER resolver for agent API key authentication under PostgreSQL RLS.

Revision ID: 0010_p4_agent_cred_resolver
Revises: 0009_p4_agent_read_and_test_lab
Create Date: 2026-12-10 10:42:00

Rollback Note:
    Running `alembic downgrade 0009_p4_agent_read_and_test_lab` drops the
    `resolve_agent_credential(TEXT)` PostgreSQL function and lookup policy.
    All Phase 0–4 tables remain untouched.
"""

from __future__ import annotations

from alembic import op

revision: str = "0010_p4_agent_cred_resolver"
down_revision: str | None = "0009_p4_agent_read_and_test_lab"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS agent_credentials_key_hash_lookup ON agent_credentials;")
        op.execute(
            """
            CREATE POLICY agent_credentials_key_hash_lookup ON agent_credentials
            FOR SELECT
            USING (
                NULLIF(current_setting('app.agent_key_lookup_hash', true), '') IS NOT NULL
                AND key_hash = current_setting('app.agent_key_lookup_hash', true)
            );
            """
        )
        op.execute(
            """
            CREATE OR REPLACE FUNCTION resolve_agent_credential(p_key_hash TEXT)
            RETURNS TABLE (
                id UUID,
                tenant_id UUID,
                business_id UUID,
                rate_limit_per_minute INTEGER,
                status VARCHAR,
                expires_at TIMESTAMPTZ,
                revoked_at TIMESTAMPTZ
            )
            LANGUAGE plpgsql
            SECURITY DEFINER
            VOLATILE
            SET search_path = public
            AS $$
            BEGIN
                PERFORM set_config('app.agent_key_lookup_hash', p_key_hash, true);
                RETURN QUERY
                SELECT a.id, a.tenant_id, a.business_id, a.rate_limit_per_minute, a.status, a.expires_at, a.revoked_at
                FROM agent_credentials a
                WHERE a.key_hash = p_key_hash
                LIMIT 1;
                PERFORM set_config('app.agent_key_lookup_hash', '', true);
            END;
            $$;
            """
        )
        op.execute("REVOKE ALL ON FUNCTION resolve_agent_credential(TEXT) FROM PUBLIC;")
        op.execute("GRANT EXECUTE ON FUNCTION resolve_agent_credential(TEXT) TO avp_app;")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS resolve_agent_credential(TEXT);")
        op.execute("DROP POLICY IF EXISTS agent_credentials_key_hash_lookup ON agent_credentials;")
