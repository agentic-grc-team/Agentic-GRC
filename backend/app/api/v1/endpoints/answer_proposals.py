from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.api.v1.endpoints.organizations import _active_membership
from app.db.models import User
from app.schemas.answer_proposals import AnswerProposalDecision, AnswerProposalRead
from app.security.auth import get_current_user
from app.services.answer_proposals import (
    AnswerProposalError,
    AssessmentNotFoundError,
    KnowledgeBaseUnavailableError,
    ProposalConflictError,
    ProposalNotFoundError,
    decide_proposal,
    generate_proposals,
    list_proposals,
)
from app.services.assessments import get_assessment

router = APIRouter(prefix="/organizations", tags=["answer-proposals"])

GENERATE_ROLES = ("representative", "consultant")
# Only the organization can say what is true about it: nobody decides on its behalf.
DECISION_ROLES = ("representative",)

_STATUS_BY_ERROR = {
    AssessmentNotFoundError: status.HTTP_404_NOT_FOUND,
    ProposalNotFoundError: status.HTTP_404_NOT_FOUND,
    ProposalConflictError: status.HTTP_409_CONFLICT,
    KnowledgeBaseUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
}


def _require_access(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    user: User,
    roles: tuple[str, ...] | None = None,
) -> None:
    """Proposals quote documents, so the rule is the one for evidence: an active membership.

    Anyone else, platform administrators included, gets the same 404 as for a missing assessment.
    """
    membership = _active_membership(db, organization_id, user.id)
    if membership is None or get_assessment(db, organization_id, assessment_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assessment not found.")
    if roles is not None and membership.role not in roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This action requires one of these roles: {', '.join(roles)}.",
        )


def _http_error(error: AnswerProposalError) -> HTTPException:
    return HTTPException(status_code=_STATUS_BY_ERROR[type(error)], detail=str(error))


@router.post(
    "/{organization_id}/assessments/{assessment_id}/answer-proposals:generate",
    response_model=list[AnswerProposalRead],
)
def generate_answer_proposals(
    organization_id: UUID,
    assessment_id: UUID,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> list[AnswerProposalRead]:
    """Propose answers from the uploaded documents. Safe to call again: it adds no duplicates."""
    _require_access(db, organization_id, assessment_id, user, GENERATE_ROLES)
    try:
        return generate_proposals(db, organization_id, assessment_id)
    except AnswerProposalError as error:
        db.rollback()
        raise _http_error(error) from error


@router.get(
    "/{organization_id}/assessments/{assessment_id}/answer-proposals",
    response_model=list[AnswerProposalRead],
)
def read_answer_proposals(
    organization_id: UUID,
    assessment_id: UUID,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> list[AnswerProposalRead]:
    """Every proposal of the assessment, whatever its state, with its file and passage."""
    _require_access(db, organization_id, assessment_id, user)
    return list_proposals(db, organization_id, assessment_id)


@router.post(
    "/{organization_id}/assessments/{assessment_id}/answer-proposals/{proposal_id}/decision",
    response_model=AnswerProposalRead,
)
def decide_answer_proposal(
    organization_id: UUID,
    assessment_id: UUID,
    proposal_id: UUID,
    data: AnswerProposalDecision,
    db: Session = Depends(get_db_session),
    user: User = Depends(get_current_user),
) -> AnswerProposalRead:
    """Confirm, correct or reject a proposal, as a representative of the organization."""
    _require_access(db, organization_id, assessment_id, user, DECISION_ROLES)
    try:
        return decide_proposal(db, organization_id, assessment_id, proposal_id, user.id, data)
    except AnswerProposalError as error:
        db.rollback()
        raise _http_error(error) from error
