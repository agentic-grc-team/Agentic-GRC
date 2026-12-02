"""Contradictions between the evidence sources of an assessment's controls (HU-14, AGRC-188)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.api.v1.endpoints.evidence_items import _require_expert
from app.db.models import User
from app.schemas.contradictions import ContradictionsRead
from app.security.auth import get_current_user
from app.services.contradictions import DETECTOR_VERSION, detect_contradictions

router = APIRouter(prefix="/organizations", tags=["contradictions"])


@router.get(
    "/{organization_id}/assessments/{assessment_id}/contradictions",
    response_model=ContradictionsRead,
)
def read_contradictions(
    organization_id: UUID,
    assessment_id: UUID,
    control_code: str | None = Query(default=None, max_length=20),
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> ContradictionsRead:
    _require_expert(db, organization_id, assessment_id, user)
    report = detect_contradictions(db, organization_id, assessment_id, control_code=control_code)
    return ContradictionsRead(
        organization_id=organization_id,
        assessment_id=assessment_id,
        detector_version=DETECTOR_VERSION,
        controls=report.controls,
        counts=report.counts,
    )
