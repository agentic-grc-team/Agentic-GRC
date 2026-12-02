from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import OrganizationMembership


def active_membership(
    db: Session, organization_id: UUID, user_id: UUID
) -> OrganizationMembership | None:
    return db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "active",
        )
    )
