"""Add framework_elements: the NIST CSF 2.0 Core catalog (functions, categories, subcategories).

Revision ID: 20261201_0018
Revises: 20261130_0015
Create Date: 2026-12-01

The rows are loaded by `python -m app.cli import-csf` from app/data/nist_csf_2_0/core.csv (AGRC-173).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261201_0018"
down_revision: Union[str, None] = "20261130_0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "framework_elements",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("framework_version_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("parent_code", sa.String(length=20), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "level IN ('function', 'category', 'subcategory')",
            name=op.f("ck_framework_elements_level"),
        ),
        sa.CheckConstraint(
            "(level = 'function') = (parent_code IS NULL)",
            name=op.f("ck_framework_elements_parent_matches_level"),
        ),
        sa.CheckConstraint(
            "length(btrim(description)) > 0",
            name=op.f("ck_framework_elements_description_not_blank"),
        ),
        sa.ForeignKeyConstraint(
            ["framework_version_id"],
            ["framework_versions.id"],
            name=op.f("fk_framework_elements_framework_version_id_framework_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_framework_elements")),
        sa.UniqueConstraint("framework_version_id", "code", name="uq_framework_elements_version_code"),
    )
    op.execute(sa.text('ALTER TABLE public."framework_elements" ENABLE ROW LEVEL SECURITY'))


def downgrade() -> None:
    op.drop_table("framework_elements")
