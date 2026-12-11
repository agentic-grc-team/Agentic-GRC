"""Allow the MFA registration check in tenant_check_results (AGRC-162).

Revision ID: 20261208_0024
Revises: 20261207_0023
"""

from typing import Sequence, Union

from alembic import op

revision: str = "20261208_0024"
down_revision: Union[str, None] = "20261207_0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD = "check_id IN ('mfa_required', 'global_admin_count', 'inactive_accounts')"
_NEW = "check_id IN ('mfa_required', 'global_admin_count', 'inactive_accounts', 'mfa_registration')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_tenant_check_results_check_id"), "tenant_check_results", type_="check")
    op.create_check_constraint(op.f("ck_tenant_check_results_check_id"), "tenant_check_results", _NEW)


def downgrade() -> None:
    # Results of the new check cannot satisfy the old constraint.
    op.execute("DELETE FROM public.tenant_check_results WHERE check_id = 'mfa_registration'")
    op.drop_constraint(op.f("ck_tenant_check_results_check_id"), "tenant_check_results", type_="check")
    op.create_check_constraint(op.f("ck_tenant_check_results_check_id"), "tenant_check_results", _OLD)
