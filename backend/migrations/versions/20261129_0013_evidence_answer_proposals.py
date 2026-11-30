"""Add evidence_answer_proposals: answers proposed from uploaded documents (HU-13).

A decided proposal is part of the record, so a trigger refuses to change or delete it.

Revision ID: 20261129_0013
Revises: 20261125_0012
Create Date: 2026-11-29 00:54:55.379197
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '20261129_0013'
down_revision: Union[str, None] = '20261125_0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('evidence_answer_proposals',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('organization_id', sa.Uuid(), nullable=False),
    sa.Column('assessment_id', sa.Uuid(), nullable=False),
    sa.Column('assessment_control_id', sa.Uuid(), nullable=False),
    sa.Column('evidence_file_id', sa.Uuid(), nullable=False),
    sa.Column('locator', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('excerpt', sa.Text(), nullable=False),
    sa.Column('passage_key', sa.String(length=64), nullable=False),
    sa.Column('proposed_text', sa.Text(), nullable=False),
    sa.Column('match_confidence', sa.Numeric(precision=3, scale=2), nullable=False),
    sa.Column('matcher_version', sa.String(length=50), nullable=False),
    sa.Column('prompt_id', sa.String(length=100), nullable=False),
    sa.Column('prompt_version', sa.String(length=50), nullable=False),
    sa.Column('state', sa.String(length=20), server_default='proposed', nullable=False),
    sa.Column('final_text', sa.Text(), nullable=True),
    sa.Column('decided_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(state IN ('confirmed', 'corrected')) = (final_text IS NOT NULL)", name=op.f('ck_evidence_answer_proposals_final_text')),
    sa.CheckConstraint("(state IN ('confirmed', 'corrected', 'rejected')) = (decided_by_user_id IS NOT NULL)", name=op.f('ck_evidence_answer_proposals_decided_by')),
    sa.CheckConstraint("jsonb_typeof(locator) = 'object'", name=op.f('ck_evidence_answer_proposals_locator_object')),
    sa.CheckConstraint("passage_key ~ '^[0-9a-f]{64}$'", name=op.f('ck_evidence_answer_proposals_passage_key_format')),
    sa.CheckConstraint("state IN ('proposed', 'confirmed', 'corrected', 'rejected', 'superseded')", name=op.f('ck_evidence_answer_proposals_state')),
    sa.CheckConstraint('(decided_by_user_id IS NULL) = (decided_at IS NULL)', name=op.f('ck_evidence_answer_proposals_decided_at')),
    sa.CheckConstraint('final_text IS NULL OR (length(btrim(final_text)) > 0 AND length(final_text) <= 2000)', name=op.f('ck_evidence_answer_proposals_final_text_length')),
    sa.CheckConstraint('length(btrim(excerpt)) > 0 AND length(excerpt) <= 300', name=op.f('ck_evidence_answer_proposals_excerpt_length')),
    sa.CheckConstraint('length(btrim(proposed_text)) > 0', name=op.f('ck_evidence_answer_proposals_proposed_text_not_blank')),
    sa.CheckConstraint('match_confidence BETWEEN 0 AND 1', name=op.f('ck_evidence_answer_proposals_match_confidence_range')),
    sa.ForeignKeyConstraint(['decided_by_user_id'], ['users.id'], name=op.f('fk_evidence_answer_proposals_decided_by_user_id_users')),
    sa.ForeignKeyConstraint(['organization_id', 'assessment_id', 'assessment_control_id'], ['assessment_controls.organization_id', 'assessment_controls.assessment_id', 'assessment_controls.id'], name='fk_evidence_answer_proposals_control_same_assessment'),
    sa.ForeignKeyConstraint(['organization_id', 'evidence_file_id'], ['evidence_files.organization_id', 'evidence_files.id'], name='fk_evidence_answer_proposals_evidence_same_org'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_evidence_answer_proposals')),
    sa.UniqueConstraint('assessment_control_id', 'passage_key', name='uq_evidence_answer_proposals_control_passage')
    )
    op.create_index('ix_evidence_answer_proposals_org_assessment', 'evidence_answer_proposals', ['organization_id', 'assessment_id'], unique=False)
    op.create_index('uq_evidence_answer_proposals_one_accepted', 'evidence_answer_proposals', ['assessment_control_id'], unique=True, postgresql_where=sa.text("state IN ('confirmed', 'corrected')"))
    op.execute(sa.text(
        "CREATE FUNCTION public.reject_decided_proposal_change() RETURNS trigger LANGUAGE plpgsql AS $$ "
        "BEGIN "
        "IF OLD.state IN ('confirmed', 'corrected', 'rejected') THEN "
        "RAISE EXCEPTION 'a decided % row cannot be changed: % is not allowed', TG_TABLE_NAME, TG_OP; "
        "END IF; "
        "IF TG_OP = 'DELETE' THEN RETURN OLD; END IF; "
        "RETURN NEW; "
        "END $$"
    ))
    op.execute(sa.text(
        "CREATE TRIGGER trg_evidence_answer_proposals_decided "
        "BEFORE UPDATE OR DELETE ON public.evidence_answer_proposals "
        "FOR EACH ROW EXECUTE FUNCTION public.reject_decided_proposal_change()"
    ))
    op.execute(sa.text('ALTER TABLE public."evidence_answer_proposals" ENABLE ROW LEVEL SECURITY'))


def downgrade() -> None:
    op.execute(sa.text(
        "DROP TRIGGER IF EXISTS trg_evidence_answer_proposals_decided ON public.evidence_answer_proposals"
    ))
    op.execute(sa.text("DROP FUNCTION IF EXISTS public.reject_decided_proposal_change()"))
    op.drop_index('uq_evidence_answer_proposals_one_accepted', table_name='evidence_answer_proposals', postgresql_where=sa.text("state IN ('confirmed', 'corrected')"))
    op.drop_index('ix_evidence_answer_proposals_org_assessment', table_name='evidence_answer_proposals')
    op.drop_table('evidence_answer_proposals')
