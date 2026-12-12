"""Add dynamic business profile & context columns to businesses.

Revision ID: 0011_p4_biz_profile_ctx
Revises: 0010_p4_agent_cred_resolver
Create Date: 2026-12-10 16:45:00

Rollback Note:
    Running `alembic downgrade 0010_p4_agent_cred_resolver` drops the 7 additive
    profile columns (`profile_version`, `service_areas`, `target_audience`,
    `services`, `products`, `branches`, `country`) on `businesses`. All existing
    Phase 0–4 tables and data remain untouched.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0011_p4_biz_profile_ctx"
down_revision: str | None = "0010_p4_agent_cred_resolver"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("country", sa.String(100), nullable=True))
    op.add_column(
        "businesses", sa.Column("branches", sa.JSON(), nullable=False, server_default="[]")
    )
    op.add_column(
        "businesses", sa.Column("products", sa.JSON(), nullable=False, server_default="[]")
    )
    op.add_column(
        "businesses", sa.Column("services", sa.JSON(), nullable=False, server_default="[]")
    )
    op.add_column("businesses", sa.Column("target_audience", sa.String(255), nullable=True))
    op.add_column(
        "businesses", sa.Column("service_areas", sa.JSON(), nullable=False, server_default="[]")
    )
    op.add_column(
        "businesses", sa.Column("profile_version", sa.Integer(), nullable=False, server_default="1")
    )


def downgrade() -> None:
    for col in (
        "profile_version",
        "service_areas",
        "target_audience",
        "services",
        "products",
        "branches",
        "country",
    ):
        op.drop_column("businesses", col)
