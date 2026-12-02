"""Populate baseline organization reference data (AGRC-258).

Revision ID: 20261202_agrc258_catalogs
Revises: 20261130_0015
Create Date: 2026-12-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import insert

revision: str = "20261202_agrc258_catalogs"
down_revision: Union[str, None] = "20261130_0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SECTORS = (
    ("technology", "Technology & IT"),
    ("financial_services", "Financial Services & Banking"),
    ("healthcare", "Healthcare"),
    ("education", "Education"),
    ("government_public", "Government & Public Sector"),
    ("manufacturing", "Manufacturing"),
    ("retail_ecommerce", "Retail & E-commerce"),
    ("energy_utilities", "Energy & Utilities"),
    ("telecommunications", "Telecommunications"),
    ("transport_logistics", "Transportation & Logistics"),
    ("professional_services", "Professional Services"),
    ("media_entertainment", "Media & Entertainment"),
    ("hospitality_tourism", "Hospitality & Tourism"),
)

SIZES = (
    ("micro", "Micro (1–9 employees)"),
    ("small", "Small (10–49 employees)"),
    ("medium", "Medium (50–249 employees)"),
    ("large", "Large (250–999 employees)"),
    ("enterprise", "Enterprise (1,000+ employees)"),
)


def _add_options(table_name: str, options: tuple[tuple[str, str], ...]) -> None:
    table = sa.table(
        table_name,
        sa.column("code", sa.String()),
        sa.column("label", sa.String()),
        schema="public",
    )
    for code, label in options:
        # Preserve legacy codes, labels and organization foreign keys. Avoid creating
        # an identical display label under another code (ignoring case/outer spaces).
        existing_label = sa.exists(
            sa.select(1).select_from(table).where(
                sa.func.lower(sa.func.trim(table.c.label)) == op.inline_literal(label.lower())
            )
        )
        statement = insert(table).from_select(
            ["code", "label"],
            sa.select(op.inline_literal(code), op.inline_literal(label)).where(~existing_label),
        ).on_conflict_do_nothing(index_elements=["code"])
        op.execute(statement)


def upgrade() -> None:
    _add_options("industry_sectors", SECTORS)
    _add_options("organization_sizes", SIZES)


def _remove_unused_options(
    table_name: str, foreign_key: str, options: tuple[tuple[str, str], ...]
) -> None:
    table = sa.table(
        table_name,
        sa.column("code", sa.String()),
        sa.column("label", sa.String()),
        schema="public",
    )
    organizations = sa.table(
        "organizations", sa.column(foreign_key, sa.String()), schema="public"
    )
    referenced = sa.exists(
        sa.select(1).select_from(organizations).where(
            organizations.c[foreign_key] == table.c.code
        )
    )
    for code, label in options:
        # Retain referenced options and any existing code with a customized label.
        op.execute(
            table.delete().where(
                table.c.code == op.inline_literal(code),
                table.c.label == op.inline_literal(label),
                ~referenced,
            )
        )


def downgrade() -> None:
    _remove_unused_options("industry_sectors", "sector_code", SECTORS)
    _remove_unused_options("organization_sizes", "size_code", SIZES)
