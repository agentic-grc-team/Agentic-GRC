"""All evidence of an assessment in one representation (AGRC-182)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.api.v1.endpoints.assessments import ASSESSMENT_CREATOR_ROLES
from app.api.v1.endpoints.organizations import _active_membership
from app.db.models import User
from app.schemas.evidence_items import EvidenceItemsRead
from app.security.auth import get_current_user
from app.services.assessments import get_assessment
from app.services.evidence_items import collect_evidence

router = APIRouter(prefix="/organizations", tags=["evidence-items"])


def _require_expert(db: Session, organization_id: UUID, assessment_id: UUID, user: User) -> None:
    """The items include tenant check details and proposals, so only administrators and consultants see them."""
    if not user.is_platform_admin:
        membership = _active_membership(db, organization_id, user.id)
        if membership is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found.")
        if membership.role not in ASSESSMENT_CREATOR_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only administrators and consultants can read the evidence of an assessment.",
            )
    if get_assessment(db, organization_id, assessment_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found.")


@router.get(
    "/{organization_id}/assessments/{assessment_id}/evidence-items",
    response_model=EvidenceItemsRead,
)
def read_evidence_items(
    organization_id: UUID,
    assessment_id: UUID,
    control_code: str | None = Query(default=None, max_length=20),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> EvidenceItemsRead:
    _require_expert(db, organization_id, assessment_id, user)
    collection = collect_evidence(db, organization_id, assessment_id, control_code=control_code)
    return EvidenceItemsRead(
        organization_id=organization_id,
        assessment_id=assessment_id,
        items=collection.items,
        counts=collection.counts,
        controls_without_terms=collection.controls_without_terms,
    )
