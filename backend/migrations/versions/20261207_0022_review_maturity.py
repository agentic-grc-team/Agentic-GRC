"""Let an accepting review carry the consultant's maturity levels (AGRC-270).

Accepting keeps the agent's result version, which never has a level, so the levels a
consultant sets while accepting are stored on the review. A modified result keeps its
levels on the consultant's version, as before (AGRC-192).

Revision ID: 20261207_0022
Revises: 20261202_0021
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0022"
down_revision: Union[str, None] = "20261202_0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("control_result_reviews", sa.Column("maturity_current", sa.SmallInteger(), nullable=True))
    op.add_column("control_result_reviews", sa.Column("maturity_target", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        op.f("ck_control_result_reviews_maturity_current_range"),
        "control_result_reviews",
        "maturity_current IS NULL OR maturity_current BETWEEN 1 AND 5",
    )
    op.create_check_constraint(
        op.f("ck_control_result_reviews_maturity_target_range"),
        "control_result_reviews",
        "maturity_target IS NULL OR maturity_target BETWEEN 1 AND 5",
    )
    op.create_check_constraint(
        op.f("ck_control_result_reviews_maturity_only_when_accepted"),
        "control_result_reviews",
        "outcome = 'accepted' OR (maturity_current IS NULL AND maturity_target IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_control_result_reviews_maturity_only_when_accepted"), "control_result_reviews", type_="check"
    )
    op.drop_constraint(op.f("ck_control_result_reviews_maturity_target_range"), "control_result_reviews", type_="check")
    op.drop_constraint(op.f("ck_control_result_reviews_maturity_current_range"), "control_result_reviews", type_="check")
    op.drop_column("control_result_reviews", "maturity_target")
    op.drop_column("control_result_reviews", "maturity_current")
