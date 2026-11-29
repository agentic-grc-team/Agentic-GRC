"""Add tenant_check_results: evidence from the Microsoft 365 identity checks of a snapshot.

Revision ID: 20261129_0013
Revises: 20261128_0012
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '20261129_0013'
down_revision: Union[str, None] = '20261128_0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint('uq_tenant_configuration_snapshots_org_assessment_id', 'tenant_configuration_snapshots', ['organization_id', 'assessment_id', 'id'])
    op.create_table('tenant_check_results',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('assessment_id', sa.Uuid(), nullable=False),
        sa.Column('snapshot_id', sa.Uuid(), nullable=False),
        sa.Column('assessment_control_id', sa.Uuid(), nullable=True),
        sa.Column('check_id', sa.String(length=64), nullable=False),
        sa.Column('check_version', sa.String(length=20), nullable=False),
        sa.Column('control_code', sa.String(length=20), nullable=False),
        sa.Column('outcome', sa.String(length=20), nullable=False),
        sa.Column('summary', sa.Text(), nullable=False),
        sa.Column('observed', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('sources', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('evaluated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("check_id IN ('mfa_required', 'global_admin_count', 'inactive_accounts')", name=op.f('ck_tenant_check_results_check_id')),
        sa.CheckConstraint("outcome IN ('pass', 'fail', 'not_available')", name=op.f('ck_tenant_check_results_outcome')),
        sa.CheckConstraint("jsonb_typeof(sources) = 'array'", name=op.f('ck_tenant_check_results_sources_is_array')),
        sa.ForeignKeyConstraint(['organization_id', 'assessment_id', 'snapshot_id'], ['tenant_configuration_snapshots.organization_id', 'tenant_configuration_snapshots.assessment_id', 'tenant_configuration_snapshots.id'], name='fk_tenant_check_results_snapshot_same_assessment', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id', 'assessment_id', 'assessment_control_id'], ['assessment_controls.organization_id', 'assessment_controls.assessment_id', 'assessment_controls.id'], name='fk_tenant_check_results_control_same_assessment'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_tenant_check_results')),
        sa.UniqueConstraint('snapshot_id', 'check_id', name='uq_tenant_check_results_snapshot_check')
    )
    op.create_index('ix_tenant_check_results_org_assessment', 'tenant_check_results', ['organization_id', 'assessment_id'], unique=False)
    op.execute(sa.text('ALTER TABLE public."tenant_check_results" ENABLE ROW LEVEL SECURITY'))


def downgrade() -> None:
    op.drop_index('ix_tenant_check_results_org_assessment', table_name='tenant_check_results')
    op.drop_table('tenant_check_results')
    op.drop_constraint('uq_tenant_configuration_snapshots_org_assessment_id', 'tenant_configuration_snapshots', type_='unique')
