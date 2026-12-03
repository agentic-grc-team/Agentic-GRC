"""Store immutable signed report versions.

Revision ID: 20261201_0016
Revises: 20261130_0015
Create Date: 2026-12-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261201_0016"
down_revision: Union[str, None] = "20261130_0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "signed_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("assessment_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default="active", nullable=False
        ),
        sa.Column("finalized_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("finalized_by_email", sa.String(length=320), nullable=False),
        sa.Column(
            "report_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("snapshot_sha256", sa.String(length=64), nullable=False),
        sa.Column("pdf_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("pdf_sha256", sa.String(length=64), nullable=False),
        sa.Column("signature", sa.LargeBinary(), nullable=False),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("key_id", sa.String(length=64), nullable=False),
        sa.Column("verification_url", sa.String(length=1000), nullable=False),
        sa.Column(
            "signed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "version_no >= 1", name=op.f("ck_signed_reports_version_positive")
        ),
        sa.CheckConstraint(
            "status IN ('active', 'revoked')",
            name=op.f("ck_signed_reports_status_allowed"),
        ),
        sa.CheckConstraint(
            "length(pdf_sha256) = 64", name=op.f("ck_signed_reports_pdf_sha256_length")
        ),
        sa.CheckConstraint(
            "length(snapshot_sha256) = 64",
            name=op.f("ck_signed_reports_snapshot_sha256_length"),
        ),
        sa.CheckConstraint(
            "(status = 'revoked') = (revoked_at IS NOT NULL)",
            name=op.f("ck_signed_reports_revocation_complete"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assessment_id"],
            ["assessments.organization_id", "assessments.id"],
            name="fk_signed_reports_assessment_same_org",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["finalized_by_user_id"],
            ["users.id"],
            name=op.f("fk_signed_reports_finalized_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_signed_reports_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_signed_reports")),
        sa.UniqueConstraint(
            "assessment_id", "version_no", name="uq_signed_reports_assessment_version"
        ),
        sa.UniqueConstraint(
            "organization_id",
            "assessment_id",
            "id",
            name="uq_signed_reports_org_assessment_id",
        ),
    )
    op.create_index(
        "ix_signed_reports_assessment_signed",
        "signed_reports",
        ["assessment_id", "signed_at"],
        unique=False,
    )

    op.execute("ALTER TABLE public.signed_reports ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_signed_reports_assessment_signed", table_name="signed_reports")
    op.drop_table("signed_reports")
