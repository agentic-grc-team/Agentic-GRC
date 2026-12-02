"""Order employee size bands independently of their display labels.

Revision ID: 20261202_0021
Revises: 20261202_0020
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_0021"
down_revision: Union[str, None] = "20261202_0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organization_sizes", sa.Column("sort_order", sa.Integer(), nullable=True))
    # Legacy catalogs may have different codes for an equivalent seeded label.
    # Assign their order once; subsequent edits or translations do not reorder them.
    op.execute(
        sa.text(
            "UPDATE public.organization_sizes SET sort_order = CASE "
            "WHEN code = 'micro' OR lower(btrim(label)) = 'micro (1–9 employees)' THEN 0 "
            "WHEN code = 'small' OR lower(btrim(label)) = 'small (10–49 employees)' THEN 10 "
            "WHEN code = 'medium' OR lower(btrim(label)) = 'medium (50–249 employees)' THEN 20 "
            "WHEN code = 'large' OR lower(btrim(label)) = 'large (250–999 employees)' THEN 30 "
            "WHEN code = 'enterprise' OR lower(btrim(label)) = 'enterprise (1,000+ employees)' THEN 40 "
            "WHEN code = 'unknown' THEN 100 "
            "ELSE 50 END"
        )
    )
    op.alter_column("organization_sizes", "sort_order", nullable=False, server_default="50")


def downgrade() -> None:
    op.drop_column("organization_sizes", "sort_order")
