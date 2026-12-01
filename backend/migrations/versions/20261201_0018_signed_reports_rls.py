"""Ensure row-level security on previously migrated signed reports.

Revision ID: 20261201_0018
Revises: 20261201_0017
"""

from alembic import op

revision = "20261201_0018"
down_revision = "20261201_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.signed_reports ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # RLS is also enabled by revision 0016.
    # Preserve the security invariant when reverting this repair.
    pass
