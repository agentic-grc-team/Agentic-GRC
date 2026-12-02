"""Protect signed report content from updates.

Revision ID: 20261201_0017
Revises: 20261201_0016
"""
from alembic import op

revision = "20261201_0017"
down_revision = "20261201_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION guard_signed_report_update() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF (to_jsonb(NEW) - ARRAY['status', 'revoked_at', 'revocation_reason', 'finalized_by_user_id'])
                IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['status', 'revoked_at', 'revocation_reason', 'finalized_by_user_id'])
            THEN
                RAISE EXCEPTION 'Signed report content is immutable';
            END IF;
            IF NEW.finalized_by_user_id IS DISTINCT FROM OLD.finalized_by_user_id
                AND NEW.finalized_by_user_id IS NOT NULL THEN
                RAISE EXCEPTION 'Signed report signer is immutable';
            END IF;
            IF ROW(NEW.status, NEW.revoked_at, NEW.revocation_reason)
                IS DISTINCT FROM ROW(OLD.status, OLD.revoked_at, OLD.revocation_reason)
                AND NOT (OLD.status = 'active' AND NEW.status = 'revoked'
                    AND NEW.revoked_at IS NOT NULL AND NEW.revocation_reason IS NOT NULL)
            THEN
                RAISE EXCEPTION 'Invalid signed report revocation transition';
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER signed_report_immutable_update
        BEFORE UPDATE ON signed_reports FOR EACH ROW
        EXECUTE FUNCTION guard_signed_report_update();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER signed_report_immutable_update ON signed_reports")
    op.execute("DROP FUNCTION guard_signed_report_update()")
