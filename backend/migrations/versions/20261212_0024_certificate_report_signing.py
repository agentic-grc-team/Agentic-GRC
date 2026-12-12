"""Persist immutable certificate-signed JSON artifacts (AGRC-279)."""

from alembic import op
import sqlalchemy as sa

revision = "20261212_0024"
down_revision = "20261207_0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("signed_reports", sa.Column("signed_json_bytes", sa.LargeBinary()))
    op.add_column("signed_reports", sa.Column("json_cms_signature", sa.LargeBinary()))
    op.add_column("signed_reports", sa.Column("certificate_sha256", sa.String(64)))
    op.create_check_constraint(
        op.f("ck_signed_reports_certificate_artifacts_complete"),
        "signed_reports",
        "(signed_json_bytes IS NULL AND json_cms_signature IS NULL AND certificate_sha256 IS NULL) OR "
        "(signed_json_bytes IS NOT NULL AND json_cms_signature IS NOT NULL AND "
        "certificate_sha256 IS NOT NULL AND length(certificate_sha256) = 64)",
    )
    op.execute("""
        CREATE FUNCTION public.guard_signed_report_certificate_artifacts()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.signed_json_bytes IS DISTINCT FROM OLD.signed_json_bytes
               OR NEW.json_cms_signature IS DISTINCT FROM OLD.json_cms_signature
               OR NEW.certificate_sha256 IS DISTINCT FROM OLD.certificate_sha256 THEN
                RAISE EXCEPTION 'Signed report certificate artifacts are immutable';
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER guard_signed_report_certificate_artifacts
        BEFORE UPDATE ON public.signed_reports FOR EACH ROW
        EXECUTE FUNCTION public.guard_signed_report_certificate_artifacts();
    """)


def downgrade() -> None:
    # Avoid silently discarding signed artifacts on downgrade.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM public.signed_reports WHERE certificate_sha256 IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot downgrade while certificate-signed reports exist';
            END IF;
        END $$;
    """)
    op.execute("DROP TRIGGER guard_signed_report_certificate_artifacts ON public.signed_reports")
    op.execute("DROP FUNCTION public.guard_signed_report_certificate_artifacts()")
    op.drop_constraint(op.f("ck_signed_reports_certificate_artifacts_complete"), "signed_reports", type_="check")
    op.drop_column("signed_reports", "certificate_sha256")
    op.drop_column("signed_reports", "json_cms_signature")
    op.drop_column("signed_reports", "signed_json_bytes")
