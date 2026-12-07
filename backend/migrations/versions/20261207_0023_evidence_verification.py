"""Let a consultant verify a file linked to a control (AGRC-269).

Linking a file attaches it; it never verifies it. A consultant or administrator can now
verify a linked file in expert review: the link records who verified it, when, and an
optional note. The evidence items report it as `expert_verified`, and the maturity rule
counts it as independent verification for level 3. Each verification and each withdrawal
is also an `evidence_validated` decision trace.

Revision ID: 20261207_0023
Revises: 20261207_0022
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0023"
down_revision: Union[str, None] = "20261207_0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "evidence_control_links"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("verified_by_user_id", sa.Uuid(), nullable=True))
    op.add_column(TABLE, sa.Column("verification_note", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_evidence_control_links_verified_by_user_id_users"),
        TABLE,
        "users",
        ["verified_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # The verifier and the note only exist on a verified link; the verifier can be deleted later (SET NULL).
    op.create_check_constraint(
        op.f("ck_evidence_control_links_verifier_when_verified"),
        TABLE,
        "verified_by_user_id IS NULL OR verified_at IS NOT NULL",
    )
    op.create_check_constraint(
        op.f("ck_evidence_control_links_note_when_verified"),
        TABLE,
        "verification_note IS NULL OR (verified_at IS NOT NULL AND char_length(verification_note) <= 500)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_evidence_control_links_note_when_verified"), TABLE, type_="check")
    op.drop_constraint(op.f("ck_evidence_control_links_verifier_when_verified"), TABLE, type_="check")
    op.drop_constraint(op.f("fk_evidence_control_links_verified_by_user_id_users"), TABLE, type_="foreignkey")
    op.drop_column(TABLE, "verification_note")
    op.drop_column(TABLE, "verified_by_user_id")
    op.drop_column(TABLE, "verified_at")
