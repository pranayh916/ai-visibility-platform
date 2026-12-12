"""Add optional business description for Gemini prompt context.

Revision ID: 0013_business_description
Revises: 0012_dynamic_gsc_prompt
Create Date: 2026-12-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0013_business_description"
down_revision: str | None = "0012_dynamic_gsc_prompt"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("description", sa.Text(), nullable=True))


def downgrade() -> None:
    has_descriptions = op.get_bind().execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM businesses WHERE description IS NOT NULL)")
    ).scalar_one()
    if has_descriptions:
        raise RuntimeError(
            "Cannot remove businesses.description while business descriptions exist; export or clear them first."
        )
    op.drop_column("businesses", "description")
