"""Add prompt generation metadata for dynamic GSC and question workflows.

Revision ID: 0012_dynamic_gsc_prompt
Revises: 0011_p4_biz_profile_ctx
Create Date: 2026-12-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0012_dynamic_gsc_prompt"
down_revision: str | None = "0011_p4_biz_profile_ctx"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column(
        "prompt_panels",
        sa.Column("generation_metadata", sa.JSON(), nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_column("prompt_panels", "generation_metadata")
